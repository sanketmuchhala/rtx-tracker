"""Build a continuous RTX 5090 Founders Edition availability history.

Inputs (JSON lists from parse_nis.py, oldest first):
  bb_events.json  NowInStock Best Buy FE tracker (1694/80141)
  nv_events.json  NowInStock NVIDIA Store FE tracker (1694/79988)
plus the repo's news-sourced restock log, for context only.

A NowInStock history logs every change while the tracker runs. Between two
logged changes the state is the last one logged, so a day with no change is a
known sold-out day, not a gap. Days before a tracker's first entry are
"not_tracked".

Usage: build.py <scratch build dir> <repo dir> <through date YYYY-MM-DD>
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

BUILD, REPO, THROUGH = Path(sys.argv[1]), Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
OUT = REPO / "data" / "history"
TRACKERS = {
    "best_buy": ("Best Buy", "bb_events.json", "https://www.nowinstock.net/full_historydetails/1694/80141/"),
    "nvidia": ("NVIDIA Store", "nv_events.json", "https://www.nowinstock.net/full_historydetails/1694/79988/"),
}
START = date(2025, 1, 7)  # the earliest tracker entry (Best Buy listing appeared)
LAUNCH = date(2025, 1, 30)


def windows_for(events):
    """Pair each in_stock entry with the next out_of_stock entry."""
    out, open_at, price = [], None, None
    for e in events:
        t = datetime.fromisoformat(e["time_et"])
        if e["status"] == "in_stock" and open_at is None:
            open_at, price = t, e["price_usd"]
        elif e["status"] == "out_of_stock" and open_at is not None:
            out.append((open_at, t, price))
            open_at = None
    if open_at is not None:
        out.append((open_at, None, price))
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    events, windows, first_seen = {}, {}, {}
    for key, (name, file, url) in TRACKERS.items():
        events[key] = json.load(open(BUILD / file))
        windows[key] = windows_for(events[key])
        first_seen[key] = datetime.fromisoformat(events[key][0]["time_et"]).date()

    # 1. Raw change log
    with open(OUT / "nowinstock-events.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["retailer", "time_et", "status", "price_usd", "source_url"])
        for key, (name, _, url) in TRACKERS.items():
            for e in events[key]:
                w.writerow([name, e["time_et"], e["status"], e["price_usd"] or "", url])

    # 2. Stock windows
    rows = []
    for key, (name, _, url) in TRACKERS.items():
        for start, end, price in windows[key]:
            minutes = round((end - start).total_seconds() / 60) if end else ""
            rows.append([name, start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes") if end else "",
                         minutes, start.strftime("%A"), start.hour, price or "", url])
    rows.sort(key=lambda r: r[1])
    with open(OUT / "stock-windows.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["retailer", "in_stock_et", "sold_out_et", "minutes_in_stock", "weekday", "hour_et",
                    "price_usd", "source_url"])
        w.writerows(rows)

    # 3. Continuous daily table
    per_day = defaultdict(lambda: {"n": 0, "minutes": 0, "first": None, "price": None})
    for key in TRACKERS:
        for start, end, price in windows[key]:
            d = per_day[(key, start.date())]
            d["n"] += 1
            d["minutes"] += round(((end or start) - start).total_seconds() / 60)
            d["first"] = d["first"] or start.strftime("%H:%M")
            d["price"] = price
    news = {}
    restocks = REPO / "data" / "rtx-5090-fe-restocks.csv"
    if restocks.exists():
        for r in csv.DictReader(open(restocks)):
            news.setdefault(r["date"], []).append(f'{r["retailer"]} ({r["confidence"]}, {r["event_type"]})')
    header = ["date", "weekday", "days_since_launch"]
    for key in TRACKERS:
        header += [f"{key}_status", f"{key}_windows", f"{key}_minutes_in_stock", f"{key}_first_in_stock_et",
                   f"{key}_price_usd"]
    header += ["any_in_stock", "days_since_last_drop", "news_reported_events", "coverage"]
    last_drop = None
    with open(OUT / "daily-availability.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        day = START
        while day <= THROUGH:
            row = [day.isoformat(), day.strftime("%A"), (day - LAUNCH).days]
            any_in = False
            tracked = []
            for key in TRACKERS:
                d = per_day.get((key, day))
                if day < LAUNCH and not d:
                    status = "pre_launch"
                elif day < first_seen[key]:
                    status = "not_tracked"
                elif d:
                    status, any_in = "in_stock", True
                else:
                    status = "out_of_stock"
                if status not in ("not_tracked", "pre_launch"):
                    tracked.append(key)
                row += [status, d["n"] if d else 0, d["minutes"] if d else 0,
                        d["first"] if d else "", d["price"] if d else ""]
            if any_in:
                last_drop = day
            row += [int(any_in), (day - last_drop).days if last_drop else "",
                    "; ".join(news.get(day.isoformat(), [])),
                    "nowinstock:" + "+".join(tracked) if tracked else "none"]
            w.writerow(row)
            day += timedelta(days=1)
    print("windows", Counter(r[0] for r in rows), "days", (THROUGH - START).days + 1)


if __name__ == "__main__":
    main()
