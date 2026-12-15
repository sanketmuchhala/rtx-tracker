# Check history

One CSV per UTC day, written by the tracker's own checks (Railway every ~5 minutes,
GitHub Actions as a fallback).

**From 2026-12-15:** one row per unchanged state of all four stores. A row covers
`observation_checked_at` to `last_seen_at`, and `repeat_count` is how many checks it
covers. Any change in a store's status or price starts a new row. An unchanged state is
committed at most every 30 minutes, so the newest check may be up to 30 minutes ahead
of the file; `/api/ops/status` shows it live. The last check of each UTC day always
commits, and Railway writes any held checks when it shuts down (each deploy or
restart). A crash, or a shutdown that runs past Railway's grace period, can still
leave up to 30 minutes of checks uncounted; status changes are always written.

**Before 2026-12-15 (Dec 9-14):** one row per check, without `repeat_count`,
`last_seen_at` or `last_event_id`. Read them as `repeat_count = 1` (`read_history()` in
`api/check_history.py` does). Row counts from the two formats are not comparable; sum
`repeat_count` instead.

Statuses: `in_stock`, `sold_out`, `blocked` (the store refused or never answered),
`rate_limited` (we checked too often), `delisted` (the store says the item is gone),
`unknown` (an answer that could not be read). Rows before the status change on this
branch only use `in_stock`, `sold_out` and `unknown`.
