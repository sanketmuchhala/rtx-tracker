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

    def test_string_false_never_reads_in_stock(self):
        import json
        from api import stock
        body = json.dumps(dict(sku=6614151, salePrice=1999.99, onlineAvailability="false", orderable="Available"))
        self.assertEqual(stock.best_buy_api_status(body), ("sold_out", None))

    def test_rate_limit_pauses_the_poll(self):
        app._fast_poll.update(paused_until=0.0)
        self.addCleanup(app._fast_poll.update, paused_until=0.0)
        returned, calls = self.run_poll("sold_out", "rate_limited")
        self.assertEqual((returned["status"], calls), ("rate_limited", 1))
        returned, calls = self.run_poll("sold_out", "in_stock")
        self.assertEqual((returned, calls), (None, 0))
        self.assertEqual((len(self.writes), len(self.commits)), (0, 0))

    def test_first_sold_out_poll_is_logged_once(self):
        app._fast_poll.update(confirmed_for=None)
        before = len(app._ops_events)
        self.run_poll("sold_out", "sold_out")
        app._fast_poll["paused_until"] = 0.0
        item = {**snapshot("x")["best_buy"], "status": "sold_out"}
        with patch.object(app, "check_retailer", return_value=item):
            app.fast_poll_best_buy()
        notes = [e for e in list(app._ops_events)[:len(app._ops_events) - before] if e["action"] == "fast_poll_ok"]
        self.assertEqual(len(notes), 1)

    def test_jitter_stays_in_range(self):
        delays = [app._next_delay() for _ in range(500)]
        self.assertTrue(all(255 <= d <= 345 for d in delays))


if __name__ == "__main__":
    unittest.main()


class ShutdownFlushTests(unittest.TestCase):
    def test_pending_checks_are_written_on_shutdown(self):
        calls = []
        rec = {"event_id": "e", "observation_checked_at": "2026-12-15T10:00:00+00:00"}
        app._dataset_pending, app._dataset_pending_record = 4, rec
        with patch.object(app, "append_record", lambda r, t, skipped=0, skipped_last_seen=None, force=False:
                          calls.append((r, skipped, force)) or {"commit": "c"}):
            app.flush_pending_dataset()
        self.assertEqual(calls, [(rec, 3, True)])
        self.assertEqual((app._dataset_pending, app._dataset_pending_record), (0, None))

    def test_nothing_pending_writes_nothing(self):
        app._dataset_pending, app._dataset_pending_record = 0, None
        with patch.object(app, "append_record", side_effect=AssertionError("should not write")):
            self.assertIsNone(app.flush_pending_dataset())
