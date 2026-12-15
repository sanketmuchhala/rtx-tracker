import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from api import stock


def inventory(**changes):
    row = dict(fe_sku="NVGFT590_US", locale="US", price="1999.00",
               is_active="true", product_url=stock.NVIDIA_URL)
    row.update(changes)
    return json.dumps({"success": True, "listMap": [row]})


def bestbuy(button='<button data-sku-id="6614151">Add to Cart</button>', sku="6614151", **changes):
    offer = dict(price=1999.99, priceCurrency="USD", availability="https://schema.org/InStock",
                 itemCondition="https://schema.org/NewCondition", seller={"name": "Best Buy"})
    offer.update(changes)
    record = {"@type": "Product", "sku": sku, "offers": {"@type": "Offer", **offer}}
    return '<script type="application/ld+json">' + json.dumps(record) + "</script>" + button


class StockTests(unittest.TestCase):
    def test_conflicting_page_text_is_never_positive(self):
        html = "GeForce RTX 5090 Founders Edition $1,999.00 Add to Cart Out of Stock"
        for key in stock.URLS:
            with self.subTest(key=key), patch.object(stock, "fetch", return_value=html):
                self.assertEqual(stock.check_retailer(key)["status"], "unknown")

    def test_nvidia_identity_offer_and_locale(self):
        for changes in [dict(fe_sku="NVGFT580"), dict(locale="GB"), dict(is_active=None),
                        dict(price="1999.99"), dict(price=None), dict(currency="CAD"),
                        dict(product_url="https://shop.example/5090"), dict(product_url="")]:
            with self.subTest(changes=changes):
                self.assertEqual(stock.nvidia_status(inventory(**changes)), "unknown")
        self.assertEqual(stock.nvidia_status(inventory(is_active="false")), "sold_out")
        data = json.loads(inventory())
        data["listMap"] += json.loads(inventory(is_active="false"))["listMap"]
        self.assertEqual(stock.nvidia_status(json.dumps(data)), "unknown")

    def test_bestbuy_product_offer_and_active_control(self):
        self.assertEqual(stock.best_buy_status(bestbuy()), "in_stock")
        for changes in [dict(sku="6614152"), dict(price=1999), dict(priceCurrency="CAD"),
                        dict(seller="Other Seller"), dict(itemCondition="UsedCondition"),
                        dict(button='<button data-sku-id="1234">Add to Cart</button>'),
                        dict(button='<button data-sku-id="6614151" disabled>Add to Cart</button>'),
                        dict(button='<button data-sku-id="6614151">Sold Out</button>')]:
            with self.subTest(changes=changes):
                self.assertEqual(stock.best_buy_status(bestbuy(**changes)), "unknown")
        self.assertEqual(stock.best_buy_status(bestbuy(availability="OutOfStock", button="")), "sold_out")

    def test_marketplace_requires_exact_direct_offer_twice(self):
        for key in stock.DIRECT_SELLERS:
            sku = stock.SKUS[key]
            def listing(price=1999, seller=None, model=stock.FE_MODEL, product_sku=sku, **changes):
                offer = {"@type": "Offer", "seller": {"name": seller or stock.NAMES[key]},
                         "price": price, "priceCurrency": "USD", "availability": "https://schema.org/InStock",
                         "itemCondition": "https://schema.org/NewCondition", **changes}
                product = {"@type": "Product", "sku": product_sku, "mpn": model, "offers": offer}
                return '<script type="application/ld+json">' + json.dumps(product) + "</script>"
            for changes in [dict(price="1999.991"), dict(price=2999), dict(seller="Marketplace Seller"),
                            dict(model="partner SKU"), dict(product_sku="other"), dict(priceCurrency="CAD"),
                            dict(itemCondition="https://schema.org/UsedCondition"), {"@type": "AggregateOffer"},
                            dict(url="https://example.com/other")]:
                with self.subTest(key=key, changes=changes):
                    self.assertEqual(stock.direct_store_offer(key, listing(**changes)), ("unknown", None))
            with patch.object(stock, "fetch", side_effect=[listing(), listing(1999.99)]):
                self.assertFalse(stock.check_retailer(key)["verified"])
            for price in (1999, 1999.99):
                with patch.object(stock, "fetch", return_value=listing(price)):
                    item = stock.check_retailer(key)
                snapshot = {key: "in_stock", "evidence": {key: item}, f"price_{key}_usd": price,
                            "last_checked": datetime.now(timezone.utc).isoformat()}
                self.assertTrue(stock.verified_snapshot(snapshot, key))
                item["seller"] = "Other seller"
                self.assertFalse(stock.verified_snapshot(snapshot, key))

    def test_walmart_selected_offer_must_agree_with_markup(self):
        product = {"@type": "Product", "sku": stock.SKUS["walmart"], "mpn": stock.FE_MODEL,
                   "offers": {"@type": "Offer", "priceCurrency": "USD", "price": 1999,
                              "itemCondition": "https://schema.org/NewCondition",
                              "availability": "https://schema.org/InStock", "seller": {"name": "Walmart"}}}
        markup = '<script type="application/ld+json">' + json.dumps(product) + '</script>'
        selected = {"usItemId": stock.SKUS["walmart"], "sellerDisplayName": "Walmart.com",
                    "sellerType": "INTERNAL", "conditionType": "New", "availabilityStatus": "IN_STOCK",
                    "orderable": True, "priceInfo": {"currentPrice": {"currencyUnit": "USD", "price": 1999}}}
        for changes, expected in [({}, "in_stock"), ({"sellerType": "EXTERNAL"}, "unknown"),
                                  ({"orderable": False}, "unknown"), ({"availabilityStatus": "OUT_OF_STOCK"}, "unknown")]:
            data = {"props": {"pageProps": {"initialData": {"data": {"product": {**selected, **changes}}}}}}
            body = markup + '<script id="__NEXT_DATA__">' + json.dumps(data) + '</script>'
            self.assertEqual(stock.direct_store_offer("walmart", body)[0], expected)

    def test_confirmation_and_alert_gate(self):
        for key, body in [("best_buy", bestbuy()), ("nvidia", inventory())]:
            with self.subTest(key=key), patch.object(stock, "fetch", side_effect=[body, body]) as fetch:
                item = stock.check_retailer(key)
                self.assertEqual(fetch.call_count, 2)
                now = datetime.now(timezone.utc)
                snapshot = {key: "in_stock", "evidence": {key: item}, f"price_{key}_usd": item["price_usd"],
                            "last_checked": now.isoformat()}
                self.assertTrue(stock.verified_snapshot(snapshot, key))
                for stamp in [None, "yesterday", (now - timedelta(minutes=2)).isoformat(),
                              (now + timedelta(minutes=1)).isoformat()]:
                    self.assertFalse(stock.verified_snapshot(dict(snapshot, last_checked=stamp), key))
                self.assertFalse(stock.verified_snapshot(dict(snapshot, evidence={}), key))
        for retry in [TimeoutError(), inventory(is_active="false"), "{"]:
            with patch.object(stock, "fetch", side_effect=[inventory(), retry]):
                self.assertFalse(stock.check_retailer("nvidia")["verified"])


if __name__ == "__main__":
    unittest.main()


class BestBuyApiTests(unittest.TestCase):
    def answer(self, **changes):
        row = dict(sku=6614151, salePrice=1999.99, onlineAvailability=True, orderable="Available")
        row.update(changes)
        return json.dumps(row)

    def test_in_stock_only_when_online_orderable_and_at_msrp(self):
        self.assertEqual(stock.best_buy_api_status(self.answer()), "in_stock")
        for changes in [dict(salePrice=2199.99), dict(sku=6614152), dict(orderable="ComingSoon"),
                        dict(onlineAvailability=None)]:
            with self.subTest(changes=changes):
                self.assertEqual(stock.best_buy_api_status(self.answer(**changes)), "unknown")

    def test_sold_out(self):
        self.assertEqual(stock.best_buy_api_status(self.answer(onlineAvailability=False)), "sold_out")
        self.assertEqual(stock.best_buy_api_status(self.answer(orderable="SoldOut")), "sold_out")

    def test_key_switches_to_the_api(self):
        seen = []

        def fake_fetch(url):
            seen.append(url)
            return self.answer(onlineAvailability=False)

        with patch.dict("os.environ", {"BESTBUY_API_KEY": "k"}), patch.object(stock, "fetch", fake_fetch):
            self.assertEqual(stock.check_retailer("best_buy")["status"], "sold_out")
        self.assertTrue(seen[0].startswith("https://api.bestbuy.com/v1/products/6614151.json"))
