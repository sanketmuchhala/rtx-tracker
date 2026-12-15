"""Pattern analysis of data/history/*.csv, written as data/history/PATTERNS.md."""

from __future__ import annotations

import csv
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from statistics import median

H = Path(sys.argv[1]) / "data" / "history"
days = list(csv.DictReader(open(H / "daily-availability.csv")))
wins = list(csv.DictReader(open(H / "stock-windows.csv")))
WD = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
out: list[str] = []
p = out.append


def table(head, rows):
    p("| " + " | ".join(head) + " |")
    p("|" + "|".join("---" for _ in head) + "|")
    for r in rows:
        p("| " + " | ".join(str(x) for x in r) + " |")
    p("")


tracked = [d for d in days if d["coverage"] != "none" and d["date"] >= "2025-01-30"]
drop_days = [d for d in tracked if d["any_in_stock"] == "1"]
p("# RTX 5090 Founders Edition: availability patterns (US, at MSRP)")
p("")
p(f"Built from NowInStock change logs for Best Buy and the NVIDIA Store, {tracked[0]['date']} "
  f"(launch) to {tracked[-1]['date']}: {len(tracked)} days, every one labelled in stock or sold out. "
  f"See README.md for sources and limits.")
p("")
p("## Headline numbers")
p("")
bb = [w for w in wins if w["retailer"] == "Best Buy"]
nv = [w for w in wins if w["retailer"] == "NVIDIA Store"]
mins = [int(w["minutes_in_stock"]) for w in wins if w["minutes_in_stock"]]
last = max(d["date"] for d in drop_days)
p(f"- **{len(drop_days)} days** out of {len(tracked)} had stock at MSRP somewhere "
  f"({len(drop_days) / len(tracked):.1%} of days).")
p(f"- **{len(wins)} stock windows**: {len(bb)} at Best Buy, {len(nv)} at the NVIDIA Store.")
p(f"- A window lasted **{median(mins):g} minutes** at the median; {sum(m <= 5 for m in mins)} of {len(mins)} "
  f"were 5 minutes or less; the longest was {max(mins)} minutes.")
p(f"- **Last public online drop: {last}.** Since then, {(date.fromisoformat(tracked[-1]['date']) - date.fromisoformat(last)).days} "
  f"days with no MSRP stock at either store.")
p("")

p("## By month")
p("")
by_m = defaultdict(lambda: [0, 0, 0, 0])
for d in tracked:
    m = by_m[d["date"][:7]]
    m[0] += d["any_in_stock"] == "1"
for w in wins:
    m = by_m[w["in_stock_et"][:7]]
    m[1 if w["retailer"] == "Best Buy" else 2] += 1
    m[3] += int(w["minutes_in_stock"] or 0)
table(["Month", "Days with stock", "Best Buy windows", "NVIDIA windows", "Minutes in stock"],
      [[k, *v] for k, v in sorted(by_m.items())])

p("## By weekday")
p("")
p("Share of each weekday that had a drop, so weekdays with more calendar days don't look busier.")
p("")
wd_total = Counter(d["weekday"] for d in tracked)
wd_drop = Counter(d["weekday"] for d in drop_days)
wd_win = Counter(w["weekday"] for w in wins)
table(["Weekday", "Drop days", "Of all such days", "Windows"],
      [[w, wd_drop[w], f"{wd_drop[w] / wd_total[w]:.1%}", wd_win[w]] for w in WD])

p("## By hour (Eastern time, window start)")
p("")
hrs = Counter(int(w["hour_et"]) for w in wins)
bands = [("12am-6am", range(0, 6)), ("6am-9am", range(6, 9)), ("9am-12pm", range(9, 12)),
         ("12pm-3pm", range(12, 15)), ("3pm-6pm", range(15, 18)), ("6pm-9pm", range(18, 21)),
         ("9pm-12am", range(21, 24))]
for name, ret in (("Best Buy", bb), ("NVIDIA Store", nv)):
    c = Counter(int(w["hour_et"]) for w in ret)
    p(f"**{name}:** " + ", ".join(f"{b} {sum(c[h] for h in r)}" for b, r in bands))
    p("")
top = hrs.most_common(5)
p("Busiest single hours overall: " + ", ".join(f"{h}:00 ET ({n})" for h, n in top) + ".")
p("")

p("## Gaps between drop days")
p("")
dd = sorted(date.fromisoformat(d["date"]) for d in drop_days)
gaps = [(b - a).days for a, b in zip(dd, dd[1:])]
p(f"- Median gap between drop days: **{median(gaps):g} days**; "
  f"{sum(g == 1 for g in gaps)} of {len(gaps)} gaps were back-to-back days (drops cluster).")
longest = sorted(zip(gaps, dd, dd[1:]), reverse=True)[:5]
p("- Longest dry spells while tracked (before the current one):")
for g, a, b in longest:
    p(f"  - {g} days: {a} to {b}")
p("")

p("## Clusters")
p("")
p("Runs of drop days no more than 3 days apart, so a restock wave counts once.")
p("")
runs, cur = [], [dd[0]]
for a, b in zip(dd, dd[1:]):
    if (b - a).days <= 3:
        cur.append(b)
    else:
        runs.append(cur)
        cur = [b]
runs.append(cur)
win_by_day = Counter(w["in_stock_et"][:10] for w in wins)
table(["Start", "End", "Drop days", "Windows"],
      [[r[0], r[-1], len(r), sum(win_by_day[d.isoformat()] for d in r)] for r in runs])
gaps_runs = [(b[0] - a[-1]).days for a, b in zip(runs, runs[1:])]
p(f"{len(runs)} waves. Median time from the end of one wave to the start of the next: "
  f"**{median(gaps_runs):g} days**.")
p("")

p("## Window length")
p("")
buckets = [("1-2 min", 1, 2), ("3-5 min", 3, 5), ("6-15 min", 6, 15), ("16-30 min", 16, 30), ("31+ min", 31, 10**6)]
table(["Length", "Best Buy", "NVIDIA Store"],
      [[n, sum(lo <= int(w["minutes_in_stock"]) <= hi for w in bb if w["minutes_in_stock"]),
        sum(lo <= int(w["minutes_in_stock"]) <= hi for w in nv if w["minutes_in_stock"])] for n, lo, hi in buckets])
p("NowInStock checks every few minutes, so a 1-3 minute window means \"gone by the next check\".")
p("")
(H / "PATTERNS.md").write_text("\n".join(out))
print("\n".join(out[:16]))
