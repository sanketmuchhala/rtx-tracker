"""Run the checker against real Best Buy API answers saved by scripts/capture_bestbuy_fixtures.py.

These skip, saying so, until the fixtures are captured. Once they are committed,
they are the evidence that the field names and value types are what the code assumes.
"""
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from api import stock

FIXTURES = Path(__file__).parent / "fixtures" / "bestbuy"


def fixture(name):
    path = FIXTURES / name
    if not path.exists():
        raise unittest.SkipTest(f"{name} not captured yet: run scripts/capture_bestbuy_fixtures.py")
    return json.loads(path.read_text(encoding="utf-8"))


class RealBestBuyAnswers(unittest.TestCase):
    def test_founders_edition_answer_is_read_conclusively(self):
        record = fixture("fe_5090.json")
        self.assertEqual(record["status"], 200, record["body"][:200])
        # Captured while the card is sold out; recapture if it was taken during a drop.
        status, _ = stock.best_buy_api_status(record["body"])
        self.assertEqual(status, "sold_out", record["body"][:200])

    def test_real_in_stock_item_reads_in_stock(self):
        record = fixture("in_stock.json")
        self.assertEqual(record["status"], 200, record["body"][:200])
        sku = str(json.loads(record["body"])["sku"])
        status, price = stock.best_buy_api_status(record["body"], sku=sku)
        self.assertEqual(status, "in_stock", record["body"][:200])
        self.assertIsInstance(price, float)

    def test_invalid_key_reads_as_a_key_problem_not_a_block(self):
        record = fixture("bad_key.json")
        error = HTTPError(stock.BEST_BUY_API_URL, record["status"], "x", {},
                          io.BytesIO(record["body"].encode()))
        with patch.dict("os.environ", {"BESTBUY_API_KEY": "k"}), patch.object(stock, "fetch", side_effect=error):
            result = stock.check_retailer("best_buy")
        self.assertIn(record["status"], (401, 403), record["body"][:200])
        self.assertEqual(result["status"], "unknown", result["detail"])
        self.assertIn("rejected the key", result["detail"])


if __name__ == "__main__":
    unittest.main()
