import csv
import io
import unittest

from api.check_history import FIELDS, make_record, merge_into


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


if __name__ == "__main__":
    unittest.main()
