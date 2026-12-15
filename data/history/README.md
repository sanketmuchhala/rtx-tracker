# Continuous availability history (US, Founders Edition at MSRP)

Every day from Jan 7, 2025 through Dec 15, 2026, with each day labelled in stock or sold out at
**Best Buy** ($1,999.99) and the **NVIDIA Store** ($1,999.00). Built Dec 15, 2026.

| File | What it holds |
|---|---|
| `nowinstock-events.csv` | Every in-stock and out-of-stock change NowInStock logged, with its time in US Eastern time. The raw source. |
| `stock-windows.csv` | Each in-stock change paired with the next sold-out change: when stock appeared, when it went, minutes in stock, weekday, hour, price. 183 windows. |
| `daily-availability.csv` | One row per day, no gaps: per store `in_stock` / `out_of_stock` / `not_tracked` / `pre_launch`, windows, minutes in stock, first in-stock time, price; plus `any_in_stock`, `days_since_last_drop`, news-reported events from `../rtx-5090-fe-restocks.csv`, and which trackers covered the day. |
| `PATTERNS.md` | The analysis: by month, weekday, hour, gaps, restock waves and window length. |

## How a day is labelled

NowInStock logs a change each time a listing flips, and checks every few minutes while it
tracks a product. Between two logged changes the state is the last one logged. So a day with no
change after a sold-out entry is a **known sold-out day**, not missing data.

- `in_stock`: at least one in-stock window started that day.
- `out_of_stock`: the tracker was running and logged no in-stock window that day.
- `not_tracked`: before that store's tracker existed.
- `pre_launch`: before Jan 30, 2025, when the card went on sale.

Sources:
- Best Buy, SKU 6614151: <https://www.nowinstock.net/full_historydetails/1694/80141/> (first entry Jan 7, 2025; last change Feb 2, 2026).
- NVIDIA Store: <https://www.nowinstock.net/full_historydetails/1694/79988/> (first entry Jan 30, 2025; last change Jan 20, 2026).

## Limits

- **Invite-only sales are invisible.** From roughly spring to autumn 2025, NVIDIA sold US
  Founders Editions through Verified Priority Access invite links. No public tracker sees those, so
  the NVIDIA Store column only covers public listings (its first one was Oct 22, 2025).
- **Windows shorter than a check interval** show as 1 to 3 minutes, or may be missed entirely.
  Treat window counts as a floor.
- **Quantities are unknown.** A window says stock was buyable, not how many cards there were.
- **Newegg and Walmart are not included.** NowInStock lists a Newegg FE tracker, but its history
  page could not be found, and Newegg's FE prices were well above MSRP.
- **In-person sales are not online drops.** NVIDIA's PAX and QuakeCon sales in 2026 appear in
  `news_reported_events` only; they never count toward `any_in_stock`.
- **The last 7 days** (Dec 9 to 15, 2026) rest on NowInStock alone: this tracker's own checks
  in `../check-history/` returned `unknown` for every store on every check.

## Rebuilding

The pages were fetched with a normal browser user agent and parsed from their HTML table.
Re-run the same steps to extend the history; append new changes to `nowinstock-events.csv` and
regenerate the other files from it.
