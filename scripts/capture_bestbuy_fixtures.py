"""Save real Best Buy API answers as test fixtures. Run once with BESTBUY_API_KEY set.

Saves three files to tests/fixtures/bestbuy/:
  fe_5090.json   the Founders Edition, with the exact show= fields the checker asks for
  in_stock.json  a cheap SKU Best Buy reports orderable online right now (the positive case)
  bad_key.json   what Best Buy answers to an invalid key (status, content type, body)

The key is never written: every saved URL has it removed, and the script refuses to
save a file that contains it.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from urllib.error import HTTPError

SHOW = "sku,salePrice,onlineAvailability,orderable"
OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "bestbuy"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "rtx-tracker-fixture-capture"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8", "replace")
    except HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read().decode("utf-8", "replace")


def save(name, url, key, status, content_type, body):
    public_url = url.replace(key, "REDACTED") if key else url
    record = {"url": public_url, "status": status, "content_type": content_type, "body": body,
              "captured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    text = json.dumps(record, indent=2) + "\n"
    if key and key in text:
        sys.exit(f"refusing to save {name}: it contains the API key")
    (OUT / name).write_text(text, encoding="utf-8")
    print(f"{name}: HTTP {status} {content_type} {body[:160]}")


def main():
    key = os.environ.get("BESTBUY_API_KEY", "").strip()
    if not key:
        sys.exit("set BESTBUY_API_KEY first")
    OUT.mkdir(parents=True, exist_ok=True)
    base = "https://api.bestbuy.com/v1"

    url = f"{base}/products/6614151.json?show={SHOW}&apiKey={key}"
    save("fe_5090.json", url, key, *get(url))
    time.sleep(1)

    query = urllib.parse.quote("onlineAvailability=true&orderable=Available&salePrice<30", safe="=&<")
    url = f"{base}/products({query})?show=sku&pageSize=1&format=json&apiKey={key}"
    status, _, body = get(url)
    try:
        sku = json.loads(body)["products"][0]["sku"]
    except (ValueError, KeyError, IndexError, TypeError):
        sys.exit(f"could not find an in-stock SKU (HTTP {status}): {body[:200]}")
    time.sleep(1)
    url = f"{base}/products/{sku}.json?show={SHOW}&apiKey={key}"
    save("in_stock.json", url, key, *get(url))
    time.sleep(1)

    url = f"{base}/products/6614151.json?show={SHOW}&apiKey=not-a-real-key"
    save("bad_key.json", url, None, *get(url))


if __name__ == "__main__":
    main()
