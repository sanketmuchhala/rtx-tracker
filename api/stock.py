"""Read-only checks of the US Founders Edition offers."""
import json
import logging
import os
import re
import urllib.request
from urllib.error import HTTPError
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urljoin, urlsplit

BEST_BUY_URL = ("https://www.bestbuy.com/product/nvidia-geforce-rtx-5090-founders-edition-"
                "32gb-gddr7-pci-express-5-0-graphics-card-dark-gun-metal/6614151")
NVIDIA_URL = ("https://marketplace.nvidia.com/en-us/consumer/graphics-cards/"
              "geforce-rtx-5090-founders-edition/")
INVENTORY_URL = "https://api.store.nvidia.com/partner/v1/feinventory?status=1&skus=NVGFT590&locale=US"
NEWEGG_URL = ("https://www.newegg.com/nvidia-founder-edition-900-1g144-2530-000-"
              "geforce-rtx-5090-32gb-graphics-card-double-fans/p/1FT-0004-008V4")
WALMART_URL = "https://www.walmart.com/ip/15176552726"
# Best Buy's official Products API (free key from developer.bestbuy.com). Its product
# pages block automated requests, so this is the only reliable Best Buy source.
BEST_BUY_API_URL = ("https://api.bestbuy.com/v1/products/6614151.json"
                    "?show=sku,salePrice,onlineAvailability,orderable&apiKey={key}")
FE_MODEL = "900-1G144-2530-000"
URLS = {"nvidia": NVIDIA_URL, "best_buy": BEST_BUY_URL, "newegg": NEWEGG_URL, "walmart": WALMART_URL}
NAMES = {"nvidia": "NVIDIA Marketplace", "best_buy": "Best Buy", "newegg": "Newegg", "walmart": "Walmart"}
SKUS = {"nvidia": "NVGFT590", "best_buy": "6614151", "newegg": "1FT-0004-008V4", "walmart": "15176552726"}
MSRP = {"nvidia": (1999.00,), "best_buy": (1999.99,), "newegg": (1999.00, 1999.99), "walmart": (1999.00, 1999.99)}
DIRECT_SELLERS = {"newegg": {"newegg", "newegg.com"}, "walmart": {"walmart", "walmart.com"}}
MAX_AGE_SECONDS = 120
# Statuses: in_stock, sold_out, delisted (the store says the item is gone),
# blocked (the store refused or never answered), rate_limited (HTTP 429: our request
# rate is the problem), unknown (an answer we could not read).
BLOCK_MARKERS = ("px-captcha", "Robot or human?", "Access Denied", "Pardon Our Interruption")


class Blocked(Exception):
    """The store answered with a bot challenge instead of the product."""


class Delisted(Exception):
    """The store answered, and the tracked item is not in its catalogue."""


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=8) as response:
        target = urlsplit(response.url)
        if (response.status != 200 or target.scheme != "https"
                or target.netloc != urlsplit(url).netloc
                or (url == BEST_BUY_URL and not re.search(r"(?:^|/)6614151(?:\.p)?/?$", target.path)
                    and not target.path.rstrip("/").endswith("/J3GWYHGPCP"))
                or (url in (NEWEGG_URL, WALMART_URL)
                    and target.path.rstrip("/").split("/")[-1] != urlsplit(url).path.split("/")[-1])
                or int(response.headers.get("Age", 0)) >= MAX_AGE_SECONDS):
            raise ValueError("unexpected or stale retailer response")
        body = response.read().decode("utf-8")
    if any(marker in body for marker in BLOCK_MARKERS):
        raise Blocked("bot challenge page")
    return body


def at_msrp(key, value):
    try:
        return any(Decimal(str(value)) == Decimal(str(price)) for price in MSRP[key])
    except InvalidOperation:
        return False


def nvidia_status(body):
    data = json.loads(body)
    # No baseline exists for a healthy answer, so only the documented envelope can
    # say "delisted". A bare list or a missing wrapper looks like a soft block.
    if not isinstance(data, dict) or not isinstance(data.get("listMap"), list):
        raise Blocked("NVIDIA's feed answered without its expected envelope")
    if data.get("success") is not True:
        return "unknown"
    matches = [row for row in data.get("listMap", []) if isinstance(row, dict)
               and row.get("fe_sku") in ("NVGFT590", "NVGFT590_US")
               and str(row.get("locale")).lower() in ("us", "en-us")]
    if data["listMap"] == []:
        # A well-formed, successful answer with zero rows for the FE SKU.
        raise Delisted("NVIDIA's inventory feed lists no Founders Edition 5090")
    if len(matches) != 1:
        return "unknown"
    row = matches[0]
    active = str(row.get("is_active")).lower()
    if active == "false":
        return "sold_out"
    link = urlsplit(row.get("product_url") or "")
    direct_offer = (link.netloc == "store.nvidia.com" and bool(link.path.strip("/"))
                    or link.netloc == "marketplace.nvidia.com" and link.path.rstrip("/") in (
                        urlsplit(NVIDIA_URL).path.rstrip("/"),
                        "/en-us/consumer/graphics-cards/nvidia-geforce-rtx-5090"))
    if (active == "true" and at_msrp("nvidia", row.get("price"))
            and str(row.get("currency", "USD")).upper() == "USD"
            and link.scheme == "https" and direct_offer):
        return "in_stock"
    return "unknown"


log = logging.getLogger("rtx.stock")
_seen_field_types = set()


def _note_type(field, value):
    """Log each field's observed type once per process, so the real shape is on record."""
    marker = (field, type(value).__name__)
    if marker not in _seen_field_types:
        _seen_field_types.add(marker)
        log.warning("Best Buy API field %s arrived as %s: %r", field, marker[1], value)


def _as_bool(value):
    """A real bool, or exactly "true"/"false" in any case. Anything else is None."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in ("true", "false"):
        return value.strip().lower() == "true"
    return None


def best_buy_api_status(body, sku=SKUS["best_buy"]):
    """Read Best Buy's API answer for one SKU. Returns (status, price).

    In stock means orderable online now (Available or PreOrder). The price is
    recorded as Best Buy reports it, never used to decide availability.
    """
    data = json.loads(body)
    if not isinstance(data, dict) or str(data.get("sku")) != sku:
        return "unknown", None
    _note_type("onlineAvailability", data.get("onlineAvailability"))
    _note_type("orderable", data.get("orderable"))
    online = _as_bool(data.get("onlineAvailability"))
    orderable = data.get("orderable")
    orderable = orderable.strip().lower() if isinstance(orderable, str) else None
    try:
        price = float(data["salePrice"]) if data.get("salePrice") is not None else None
    except (TypeError, ValueError):
        price = None
    if online is True and orderable in ("available", "preorder"):
        return "in_stock", price
    if online is False or orderable in ("soldout", "notavailable"):
        return "sold_out", None
    return "unknown", None


class ProductMarkup(HTMLParser):
    """Read product offers and the purchase button bound to the tracked SKU."""
    def __init__(self, *, walmart=False):
        super().__init__()
        self.blocks = []
        self.walmart = walmart
        self.page_state = None
        self.collect_state = False
        self.collect = False
        self.button_states = set()
        self.button_text = None
        self.button_enabled = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.collect = attrs.get("type") == "application/ld+json"
            self.collect_state = self.walmart and attrs.get("id") == "__NEXT_DATA__"
        if tag == "button" and attrs.get("data-sku-id") == SKUS["best_buy"]:
            self.button_text = []
            self.button_enabled = ("disabled" not in attrs and "hidden" not in attrs
                                   and attrs.get("aria-disabled") != "true" and attrs.get("aria-hidden") != "true")

    def handle_endtag(self, tag):
        if tag == "button" and self.button_text is not None:
            label = " ".join("".join(self.button_text).lower().split())
            if label in ("sold out", "out of stock"):
                self.button_states.add("sold_out")
            elif label == "add to cart":
                self.button_states.add("in_stock" if self.button_enabled else "unknown")
            self.button_text = None
        if tag == "script":
            self.collect = False
            self.collect_state = False

    def handle_data(self, data):
        if self.button_text is not None:
            self.button_text.append(data)
        if self.collect:
            self.blocks.append(json.loads(data))
        if self.collect_state:
            self.page_state = json.loads(data)


def products(node, sku):
    if isinstance(node, list):
        for item in node:
            yield from products(item, sku)
    elif isinstance(node, dict):
        if node.get("@type") == "Product" and str(node.get("sku")) == sku:
            yield node
        yield from products(node.get("@graph"), sku)


def best_buy_status(body):
    parser = ProductMarkup()
    parser.feed(body)
    parser.close()
    states = set()
    for product in products(parser.blocks, SKUS["best_buy"]):
        offers = product.get("offers", [])
        for offer in offers if isinstance(offers, list) else [offers]:
            if not isinstance(offer, dict) or offer.get("@type") != "Offer":
                states.add("unknown")
                continue
            seller = offer.get("seller")
            if isinstance(seller, dict):
                seller = seller.get("name")
            availability = str(offer.get("availability")).removeprefix("https://schema.org/").removeprefix("http://schema.org/")
            if seller in ("Best Buy", "BestBuy.com") and availability == "OutOfStock":
                states.add("sold_out")
            elif (seller in ("Best Buy", "BestBuy.com") and availability == "InStock"
                  and str(offer.get("sku", SKUS["best_buy"])) == SKUS["best_buy"]
                  and offer.get("itemCondition") in ("https://schema.org/NewCondition", "http://schema.org/NewCondition")
                  and offer.get("priceCurrency") == "USD" and at_msrp("best_buy", offer.get("price"))):
                states.add("in_stock")
            else:
                states.add("unknown")
    if states == {"in_stock"} and parser.button_states == {"in_stock"}:
        return "in_stock"
    if (states or parser.button_states) and states | parser.button_states == {"sold_out"}:
        return "sold_out"
    return "unknown"


def walmart_buy_box(page):
    """Follow only the selected offer, never recommendations or alternative sellers."""
    record = page
    for field in ("props", "pageProps", "initialData", "data", "product"):
        if not isinstance(record, dict) or field not in record:
            return "unknown", None
        record = record[field]
    if not isinstance(record, dict) or str(record.get("usItemId")) != SKUS["walmart"]:
        return "unknown", None
    if (str(record.get("sellerDisplayName")).casefold() not in DIRECT_SELLERS["walmart"]
            or record.get("sellerType") != "INTERNAL" or record.get("conditionType") != "New"):
        return "unknown", None
    if record.get("availabilityStatus") == "OUT_OF_STOCK":
        return "sold_out", None
    info = record.get("priceInfo")
    price = info.get("currentPrice") if isinstance(info, dict) else None
    if (record.get("availabilityStatus") == "IN_STOCK" and record.get("orderable") is True
            and isinstance(price, dict) and price.get("currencyUnit") == "USD"
            and at_msrp("walmart", price.get("price"))):
        return "in_stock", float(price["price"])
    return "unknown", None


def direct_store_offer(key, body):
    """A single first-party Offer on the exact catalog item, at its observed price."""
    parser = ProductMarkup(walmart=key == "walmart")
    parser.feed(body)
    parser.close()
    observations = set()
    for product in products(parser.blocks, SKUS[key]):
        if FE_MODEL not in (product.get("mpn"), product.get("model")):
            continue
        offers = product.get("offers", [])
        for offer in offers if isinstance(offers, list) else [offers]:
            if not isinstance(offer, dict) or offer.get("@type") != "Offer":
                continue
            seller = offer.get("seller")
            if isinstance(seller, dict):
                seller = seller.get("name")
            if not isinstance(seller, str) or seller.casefold() not in DIRECT_SELLERS[key]:
                continue
            if str(offer.get("sku", SKUS[key])) != SKUS[key]:
                continue
            condition = offer.get("itemCondition")
            if condition not in ("https://schema.org/NewCondition", "http://schema.org/NewCondition"):
                continue
            # Marketplace pages can contain several prices or links. Never borrow
            # a price from an aggregate, a different offer, or a seller's list price.
            link = offer.get("url")
            if link:
                target = urlsplit(urljoin(URLS[key], link))
                if (target.scheme != "https" or target.netloc != urlsplit(URLS[key]).netloc
                        or target.path.rstrip("/").split("/")[-1] != SKUS[key]):
                    continue
            availability = offer.get("availability")
            price = offer.get("price")
            if availability in ("https://schema.org/OutOfStock", "http://schema.org/OutOfStock"):
                observations.add(("sold_out", None))
            elif (availability in ("https://schema.org/InStock", "http://schema.org/InStock")
                  and offer.get("priceCurrency") == "USD" and at_msrp(key, price)):
                observations.add(("in_stock", float(price)))
            else:
                observations.add(("unknown", None))
    # Walmart's selected buy box can differ from the SEO offer. Require agreement
    # whenever the page supplies both, including when the selected seller is a reseller.
    if parser.page_state is not None:
        observations.add(walmart_buy_box(parser.page_state))
        if not any(FE_MODEL in (row.get("mpn"), row.get("model"))
                   for row in products(parser.blocks, SKUS[key])):
            return "unknown", None
    return observations.pop() if len(observations) == 1 else ("unknown", None)


QUOTA_WORDS = ("quota", "limit", "too many", "per second", "exceeded")


def best_buy_api_refusal(exc):
    """Tell a key problem, an exhausted quota and an edge block apart by the body.

    Best Buy's own JSON error (error.message, or errorMessage) is a key or quota
    problem; HTML or any other body came from something in front of the API.
    """
    try:
        raw = exc.read().decode("utf-8", "replace")[:4000]
    except Exception:
        raw = ""
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    message = None
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            message = error["message"]
        elif isinstance(data.get("errorMessage"), str):
            message = data["errorMessage"]
    if message is None:
        return {"status": "blocked",
                "detail": f"HTTP {exc.code} without Best Buy's JSON error: blocked in front of the API"}
    if any(word in message.lower() for word in QUOTA_WORDS):
        return {"status": "rate_limited",
                "detail": f"Best Buy API quota or rate limit; slow down (HTTP {exc.code}: {message[:160]})"}
    return {"status": "unknown", "detail": f"Best Buy API rejected the key (HTTP {exc.code}: {message[:160]})"}


def best_buy_api_key():
    return os.environ.get("BESTBUY_API_KEY", "").strip()


def read_offer(key):
    if key == "nvidia":
        status = nvidia_status(fetch(INVENTORY_URL))
    elif key == "best_buy":
        if best_buy_api_key():
            return best_buy_api_status(fetch(BEST_BUY_API_URL.format(key=best_buy_api_key())))
        status = best_buy_status(fetch(BEST_BUY_URL))
    else:
        return direct_store_offer(key, fetch(URLS[key]))
    return status, MSRP[key][0] if status == "in_stock" else None


def check_retailer(key):
    result = {"status": "unknown", "sku": SKUS[key], "url": URLS[key], "price_usd": None,
              "verified": False, "detail": "No conclusive first-party offer"}
    try:
        status, price = read_offer(key)
        if status == "in_stock":
            if read_offer(key) != (status, price):
                result["detail"] = "Retailer did not confirm the offer on recheck"
                return result
            at_msrp_price = price is not None and at_msrp(key, price)
            result.update(verified=True, price_usd=price, currency="USD", seller=NAMES[key], at_msrp=at_msrp_price,
                          evidence_url=INVENTORY_URL if key == "nvidia" else URLS[key],
                          detail="First-party offer confirmed twice" + (" at US MSRP" if at_msrp_price else ""))
        elif status == "sold_out":
            result["detail"] = "Retailer reports this SKU is out of stock"
        result["status"] = status
    except Delisted as exc:
        result.update(status="delisted", detail=f"Item not listed: {exc}")
    except Blocked:
        result.update(status="blocked", detail="Retailer answered with a bot challenge instead of the product")
    except HTTPError as exc:
        if exc.code in (404, 410):
            result.update(status="delisted", detail=f"Retailer says the item does not exist (HTTP {exc.code})")
        elif key == "best_buy" and best_buy_api_key() and exc.code in (401, 403):
            result.update(best_buy_api_refusal(exc))
        elif exc.code == 429:
            result.update(status="rate_limited",
                          detail="HTTP 429: we are checking too often; slow down (not a store refusal)")
        elif exc.code in (403, 503):
            result.update(status="blocked", detail=f"Retailer refused the request (HTTP {exc.code})")
        else:
            result["detail"] = f"Retailer returned HTTP {exc.code}"
    except TimeoutError:
        result.update(status="blocked", detail="Retailer never answered (timed out)")
    except (OSError, HTTPException, ValueError, TypeError, RecursionError) as exc:
        result["detail"] = f"Retailer check unavailable ({type(exc).__name__})"
    return result


def check_all():
    checked_at = datetime.now(timezone.utc).isoformat()
    with ThreadPoolExecutor(max_workers=len(URLS)) as pool:
        offers = dict(zip(URLS, pool.map(check_retailer, URLS)))
    return {"checked_at": checked_at, **offers}


def price_accepted(key, price):
    """Best Buy's API price is recorded as reported; the page checks still require MSRP."""
    if key == "best_buy" and isinstance(price, (int, float)) and price > 0:
        return True
    return price in MSRP[key]


def verified_snapshot(snapshot, key):
    evidence = snapshot.get("evidence")
    item = evidence.get(key) if isinstance(evidence, dict) else None
    try:
        checked = datetime.fromisoformat(snapshot["last_checked"])
        age = (datetime.now(timezone.utc) - checked).total_seconds()
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    return (0 <= age < MAX_AGE_SECONDS and snapshot.get(key) == "in_stock"
            and isinstance(item, dict) and item.get("verified") is True and item.get("status") == "in_stock"
            and item.get("sku") == SKUS[key] and item.get("currency") == "USD"
            and item.get("price_usd") == snapshot.get(f"price_{key}_usd")
            and price_accepted(key, item.get("price_usd"))
            and (key not in DIRECT_SELLERS or item.get("seller") == NAMES[key])
            and item.get("evidence_url") == (INVENTORY_URL if key == "nvidia" else URLS[key]))
