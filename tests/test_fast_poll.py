import unittest
from unittest.mock import patch

from api import app


def snapshot(best_buy_status):
    base = {"status": "unknown", "sku": "x", "url": "u", "price_usd": None, "verified": False, "detail": ""}
    result = {"checked_at": "2026-12-15T00:00:00+00:00"}
    for key in app.URLS:
        result[key] = dict(base)
    result["best_buy"]["status"] = best_buy_status
    return result


class FastPollTests(unittest.TestCase):
    def setUp(self):
        self.saved = dict(app._check_cache)
        self.writes, self.commits = [], []
        patches = [patch.object(app, "_write_snapshot", lambda r, s: self.writes.append(r)),
                   patch.object(app, "_commit_dataset_row", lambda rec: self.commits.append(rec)),
                   patch.dict("os.environ", {"BESTBUY_API_KEY": "k"})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        app._check_cache.clear()
        app._check_cache.update(self.saved)

    def run_poll(self, last_status, new_status):
        app._check_cache.update(at=0.0, result=snapshot(last_status), source="test")
        item = {**snapshot("x")["best_buy"], "status": new_status}
        with patch.object(app, "check_retailer", return_value=item) as check:
            returned = app.fast_poll_best_buy()
        return returned, check.call_count

    def test_records_a_change_from_sold_out(self):
        returned, calls = self.run_poll("sold_out", "in_stock")
        self.assertEqual((returned["status"], calls), ("in_stock", 1))
        self.assertEqual(app._check_cache["result"]["best_buy"]["status"], "in_stock")
        self.assertEqual((len(self.writes), len(self.commits)), (1, 1))

    def test_unchanged_sold_out_records_nothing(self):
        self.run_poll("sold_out", "sold_out")
        self.assertEqual((len(self.writes), len(self.commits)), (0, 0))

    def test_skipped_unless_sold_out(self):
        for status in ("in_stock", "unknown", "blocked", "delisted"):
            with self.subTest(status=status):
                returned, calls = self.run_poll(status, "in_stock")
                self.assertEqual((returned, calls), (None, 0))

    def test_skipped_without_a_key(self):
        with patch.dict("os.environ", {"BESTBUY_API_KEY": ""}):
            returned, calls = self.run_poll("sold_out", "in_stock")
        self.assertEqual((returned, calls), (None, 0))

    def test_jitter_stays_in_range(self):
        delays = [app._next_delay() for _ in range(500)]
        self.assertTrue(all(255 <= d <= 345 for d in delays))


if __name__ == "__main__":
    unittest.main()
