import csv
import io
import unittest

from api.check_history import FIELDS, make_record, merge_into, needs_commit, read_history


def record(at, newegg="blocked", best_buy="sold_out", source="railway-scheduler"):
    result = {"checked_at": at, "nvidia": {"status": "blocked"}, "best_buy": {"status": best_buy},
              "newegg": {"status": newegg}, "walmart": {"status": "unknown"}}
    return make_record(result, requested_by=source)


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


class CollapseTests(unittest.TestCase):
    def test_identical_checks_collapse_into_one_row(self):
        text = ""
        for minute in range(5):
            text = merge_into(text, record(f"2026-12-15T00:0{minute}:00+00:00"))
        [row] = rows(text)
        self.assertEqual((row["repeat_count"], row["observation_checked_at"], row["last_seen_at"]),
                         ("5", "2026-12-15T00:00:00+00:00", "2026-12-15T00:04:00+00:00"))

    def test_a_change_starts_a_new_row(self):
        text = merge_into("", record("2026-12-15T00:00:00+00:00"))
        text = merge_into(text, record("2026-12-15T00:05:00+00:00"))
        text = merge_into(text, record("2026-12-15T00:10:00+00:00", best_buy="in_stock"))
        text = merge_into(text, record("2026-12-15T00:15:00+00:00"))
        self.assertEqual([(r["best_buy_status"], r["repeat_count"]) for r in rows(text)],
                         [("sold_out", "2"), ("in_stock", "1"), ("sold_out", "1")])

    def test_the_same_event_is_never_counted_twice(self):
        first, second = record("2026-12-15T00:00:00+00:00"), record("2026-12-15T00:05:00+00:00")
        text = merge_into(merge_into("", first), second)
        self.assertIsNone(merge_into(text, first))
        self.assertIsNone(merge_into(text, second))

    def test_old_files_without_the_new_columns_keep_their_rows(self):
        old = io.StringIO(newline="")
        writer = csv.DictWriter(old, fieldnames=FIELDS[:-3], lineterminator="\n")
        writer.writeheader()
        writer.writerow({k: v for k, v in record("2026-12-14T23:55:00+00:00", newegg="unknown").items()})
        text = merge_into(old.getvalue(), record("2026-12-15T00:00:00+00:00"))
        self.assertEqual(len(rows(text)), 2)
        self.assertEqual(text.splitlines()[0].split(","), FIELDS)


class HeartbeatTests(unittest.TestCase):
    def test_unchanged_state_commits_only_on_the_heartbeat(self):
        text = merge_into("", record("2026-12-15T00:00:00+00:00"))
        self.assertFalse(needs_commit(text, record("2026-12-15T00:05:00+00:00")))
        self.assertFalse(needs_commit(text, record("2026-12-15T00:29:59+00:00")))
        self.assertTrue(needs_commit(text, record("2026-12-15T00:30:00+00:00")))

    def test_a_change_always_commits(self):
        text = merge_into("", record("2026-12-15T00:00:00+00:00"))
        self.assertTrue(needs_commit(text, record("2026-12-15T00:05:00+00:00", best_buy="in_stock")))
        self.assertTrue(needs_commit("", record("2026-12-15T00:05:00+00:00")))

    def test_heartbeat_counts_from_the_last_committed_check(self):
        text = merge_into("", record("2026-12-15T00:00:00+00:00"))
        text = merge_into(text, record("2026-12-15T00:30:00+00:00"))
        self.assertFalse(needs_commit(text, record("2026-12-15T00:45:00+00:00")))
        self.assertTrue(needs_commit(text, record("2026-12-15T01:00:00+00:00")))


    def test_skipped_checks_are_counted_on_the_heartbeat(self):
        text = merge_into("", record("2026-12-15T00:00:00+00:00"))
        text = merge_into(text, record("2026-12-15T00:30:00+00:00"), skipped=5)
        [row] = rows(text)
        self.assertEqual((row["repeat_count"], row["last_seen_at"]), ("7", "2026-12-15T00:30:00+00:00"))

    def test_a_change_closes_the_old_state_at_its_last_skipped_check(self):
        text = merge_into("", record("2026-12-15T00:00:00+00:00"))
        text = merge_into(text, record("2026-12-15T00:20:00+00:00", best_buy="in_stock"),
                          skipped=3, skipped_last_seen="2026-12-15T00:15:00+00:00")
        old, new = rows(text)
        self.assertEqual((old["repeat_count"], old["last_seen_at"]), ("4", "2026-12-15T00:15:00+00:00"))
        self.assertEqual((new["best_buy_status"], new["repeat_count"]), ("in_stock", "1"))


    def test_last_check_before_midnight_always_commits(self):
        text = merge_into("", record("2026-12-15T23:40:00+00:00"))
        self.assertFalse(needs_commit(text, record("2026-12-15T23:50:00+00:00")))
        self.assertTrue(needs_commit(text, record("2026-12-15T23:54:01+00:00")))
        self.assertTrue(needs_commit(text, record("2026-12-15T23:59:59+00:00")))


class ReaderTests(unittest.TestCase):
    def test_old_rows_count_as_one_check(self):
        old = io.StringIO(newline="")
        writer = csv.DictWriter(old, fieldnames=FIELDS[:-3], lineterminator="\n")
        writer.writeheader()
        for minute in (0, 5):
            writer.writerow(record(f"2026-12-10T00:0{minute}:00+00:00"))
        result = read_history(old.getvalue())
        self.assertEqual([r["repeat_count"] for r in result], [1, 1])
        self.assertEqual(result[0]["last_seen_at"], "2026-12-10T00:00:00+00:00")
        self.assertEqual(sum(r["repeat_count"] for r in result), 2)

    def test_real_old_file_reads(self):
        from pathlib import Path
        text = (Path(__file__).parent.parent / "data/check-history/2026-12-10.csv").read_text()
        result = read_history(text)
        self.assertTrue(result and all(r["repeat_count"] == 1 for r in result))


if __name__ == "__main__":
    unittest.main()
