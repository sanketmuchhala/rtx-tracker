"""RTX 5090 Founders Edition tracker — Railway FastAPI backend.

Serves the repo's data (restock history, TimesFM forecast, daily series,
latest stock check) and coordinates the five-minute Railway checker with
GitHub Actions and website requests.

Data parsing is stdlib csv/json only — no pandas, no torch, no timesfm
import at startup. TimesFM is heavy (200M weights, torch) and is NOT a
runtime dependency here; the forecast CSV in the repo is the output of a
scheduled offline TimesFM 2.5 run. POST /api/forecast/refresh
recomputes the forecast-v3 model in pure Python (Beta-smoothed weekday
rate over a trailing 90-day window x holiday factor — see
docs/forecast.md), and GET /api/forecast/evaluate returns the v1/v2/v3
walk-forward backtest. TimesFM is kept as a component in the repo script,
not run live.

No payment data, no buying, and no checkout anywhere in this app. It reads
public retailer pages. An optional GitHub token only appends check-history rows.
"""
import csv
import datetime as dt
import json
import math
import os
import random
import threading
import time
from collections import Counter, deque
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

from api.check_history import HEARTBEAT_SECONDS, append_record, make_record
from api.stock import (MAX_AGE_SECONDS, NAMES, URLS, best_buy_api_key, check_all, check_retailer,
                       verified_snapshot)

from fastapi import FastAPI, Query
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

MSRP_USD = 1999
# --- data dir: api/ is one level below the repo root; DATA_DIR overrides ---
_env_data = os.environ.get("DATA_DIR")
if _env_data:
    DATA_DIR = Path(_env_data)
else:
    _candidate = Path(__file__).resolve().parent.parent / "data"
    DATA_DIR = _candidate if _candidate.is_dir() else Path("data")

app = FastAPI(title="RTX 5090 FE Tracker", version="1.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://sanketmuchhala.github.io",
        "https://sanketmuchhala.com",
        "https://www.sanketmuchhala.com",
        "http://localhost:8000",
        "http://localhost:3000",
        "http://127.0.0.1:8000",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def _coerce(value):
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        pass
    try:
        return float(value)
    except (ValueError, TypeError):
        return value


def read_csv_rows(filename):
    path = DATA_DIR / filename
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [{k: _coerce(v) for k, v in row.items()} for row in csv.DictReader(f)]


def read_json_file(filename):
    path = DATA_DIR / filename
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@app.get("/")
def health():
    return {"service": "rtx-tracker", "status": "ok", "msrp_usd": MSRP_USD}


@app.get("/api/status")
def status():
    data = read_json_file("last-check.json")
    if data is None:
        data = {
            "last_checked": None,
            **dict.fromkeys(URLS, "unknown"),
            **{f"price_{key}_usd": None for key in URLS},
            "source": "none",
        }
    for key in URLS:
        data.setdefault(key, "unknown")
        data.setdefault(f"price_{key}_usd", None)
        if data.get(key) == "in_stock" and not verified_snapshot(data, key):
            data[key] = "unknown"
            data[f"price_{key}_usd"] = None
    return {**data, "repo": "sanketmuchhala/rtx-tracker"}


@app.get("/api/restocks")
def restocks():
    rows = read_csv_rows("rtx-5090-fe-restocks.csv")
    return {"count": len(rows), "rows": rows}


@app.get("/api/partner")
def partner_availability():
    """Partner-card availability — a SEPARATE series, never mixed into
    the FE series. Tested as a predictor and rejected: partner cards were
    in stock at 1.7-3.9x MSRP through Nov 2025-Dec 2026 with zero FE
    drops following. Context for the buyer, not a model input."""
    rows = read_csv_rows("partner-availability.csv")
    return {
        "count": len(rows),
        "rows": rows,
        "note": (
            "Partner cards in stock at 1.7-3.9x MSRP while the FE is sold "
            "out. Zero FE drops followed any partner restock in this "
            "series, so partner availability does NOT predict FE drops."
        ),
    }


@app.get("/api/forecast")
def forecast():
    rows = read_csv_rows("timesfm-forecast.csv")
    return {"kind": "prediction", "count": len(rows), "rows": rows, "model": "forecast-v3 + timesfm-2.5-200m-pytorch",
            "run": read_json_file("forecast-run.json")}


@app.get("/api/daily")
def daily(limit: int = Query(30, ge=1, le=677)):
    rows = read_csv_rows("rtx-5090-fe-daily-availability.csv")
    return {"count": len(rows), "returned": len(rows[-limit:]), "rows": rows[-limit:]}


_check_cache = {"at": 0.0, "result": None, "source": None}
_check_lock = Lock()
CHECK_INTERVAL_SECONDS = 300
CHECK_JITTER_SECONDS = 45
# Best Buy's API is the one store that answers, and its data can lag a few minutes,
# so while it reads sold out it is also checked every 30-60 seconds on its own.
FAST_POLL_SECONDS = (30, 60)
FAST_POLL_BACKOFF_SECONDS = 600  # pause after a 429 from Best Buy
_fast_poll = {"paused_until": 0.0, "confirmed_for": None}
CHECK_CACHE_SECONDS = 285
MIN_FORCE_GAP_SECONDS = 240
_last_force_at = 0.0
_started_at = dt.datetime.now(dt.timezone.utc).isoformat()
_ops_lock = Lock()
_ops_events = deque(maxlen=250)
_ops_checks = Counter()
_ops_requests = Counter()
_ops_reused = Counter()
_ops_dataset_commits = 0
_ops_dataset_commit_errors = 0
_ops_dataset_last_commit = None
_ops_dataset_unchanged = 0
_dataset_pending = 0  # identical checks not yet committed; folded into the next write
_dataset_pending_last_seen = None
_dataset_pending_record = None  # the newest uncommitted check, written on shutdown


def _write_snapshot(result, source):
    snapshot = {"last_checked": result["checked_at"], "source": source, "evidence": {}}
    for key in URLS:
        item = result[key]
        snapshot[key] = item["status"]
        snapshot[f"price_{key}_usd"] = item["price_usd"]
        snapshot["evidence"][key] = item
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp_path = DATA_DIR / "last-check.json.tmp"
    temp_path.write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    temp_path.replace(DATA_DIR / "last-check.json")


def _record_activity(source, checked, result=None):
    event = {"at": dt.datetime.now(dt.timezone.utc).isoformat(), "source": source,
             "action": "checked" if checked else "reused_recent_check"}
    if result:
        event["checked_at"] = result.get("checked_at")
        event["statuses"] = {key: result.get(key, {}).get("status", "unknown") for key in URLS}
    with _ops_lock:
        _ops_requests[source] += 1
        if checked:
            _ops_checks[source] += 1
        else:
            _ops_reused[source] += 1
        _ops_events.appendleft(event)


def _check_is_fresh():
    result = _check_cache["result"]
    return result is not None and time.monotonic() - _check_cache["at"] < CHECK_CACHE_SECONDS


def coordinated_check(source="website", force=False):
    """One process-wide check path shared by Railway, GitHub, and the site."""
    global _last_force_at
    with _check_lock:
        force_allowed = force and time.monotonic() - _last_force_at >= MIN_FORCE_GAP_SECONDS
        if (not force or not force_allowed) and _check_is_fresh():
            result = _check_cache["result"]
            _record_activity(source, False, result)
            return {**result, "cached": True, "check_source": _check_cache["source"]}
        result = check_all()
        if force_allowed:
            _last_force_at = time.monotonic()
        _check_cache.update(at=time.monotonic(), result=result, source=source)
        _write_snapshot(result, source)
        _record_activity(source, True, result)
    # Append outside the check lock so GitHub's commit latency cannot block
    # other callers from reusing the completed retailer result.
    history = _commit_dataset_row(make_record({**result, "check_source": source}, requested_by=source))
    response = {**result, "cached": False, "check_source": source}
    if history:
        response["dataset"] = history
    return response


def _commit_dataset_row(record):
    global _ops_dataset_commits, _ops_dataset_commit_errors, _ops_dataset_last_commit, _ops_dataset_unchanged
    global _dataset_pending, _dataset_pending_last_seen, _dataset_pending_record
    try:
        saved = append_record(record, os.environ.get("TRACKER_GITHUB_TOKEN"),
                              skipped=_dataset_pending, skipped_last_seen=_dataset_pending_last_seen)
        with _ops_lock:
            if saved.get("unchanged"):
                _ops_dataset_unchanged += 1
                _dataset_pending += 1
                _dataset_pending_last_seen = record["observation_checked_at"]
                _dataset_pending_record = record
            elif not saved.get("duplicate"):
                _dataset_pending, _dataset_pending_last_seen, _dataset_pending_record = 0, None, None
                _ops_dataset_commits += 1
                _ops_dataset_last_commit = {"path": saved["path"], "commit": saved.get("commit"),
                                            "at": dt.datetime.now(dt.timezone.utc).isoformat()}
                _ops_events.appendleft({"at": _ops_dataset_last_commit["at"], "source": record["requested_by"],
                                        "action": "dataset_commit", "path": saved["path"],
                                        "commit": saved.get("commit")})
        return saved
    except Exception as exc:
        with _ops_lock:
            _ops_dataset_commit_errors += 1
            _ops_events.appendleft({"at": dt.datetime.now(dt.timezone.utc).isoformat(),
                                    "source": record["requested_by"], "action": "dataset_commit_error",
                                    "detail": str(exc)[:240]})
        return {"error": str(exc)[:240]}


def _next_delay():
    return CHECK_INTERVAL_SECONDS + random.uniform(-CHECK_JITTER_SECONDS, CHECK_JITTER_SECONDS)


def fast_poll_best_buy(source="best-buy-fast-poll"):
    """One Best Buy API check between full checks. Returns the new item, or None when skipped.

    Runs only with an API key and while the last result says sold out. A changed status
    updates the snapshot and records one dataset row; an unchanged one records nothing.
    """
    if not best_buy_api_key():
        return None
    with _check_lock:
        last = _check_cache["result"]
        if not last or last.get("best_buy", {}).get("status") != "sold_out":
            return None
    if time.monotonic() < _fast_poll["paused_until"]:
        return None
    item = check_retailer("best_buy")
    if item["status"] == "rate_limited":
        _fast_poll["paused_until"] = time.monotonic() + FAST_POLL_BACKOFF_SECONDS
        _ops_note("fast_poll_rate_limited", f"Best Buy answered 429; pausing {FAST_POLL_BACKOFF_SECONDS}s")
        return item
    with _check_lock:
        last = _check_cache["result"]
        if not last or last.get("best_buy", {}).get("status") != "sold_out":
            return None  # a full check ran meanwhile; it is newer
        if item["status"] == "sold_out" and _fast_poll["confirmed_for"] != last.get("checked_at"):
            # Evidence the poll runs: one note per sold-out state, not one per poll.
            _fast_poll["confirmed_for"] = last.get("checked_at")
            _ops_note("fast_poll_ok", "Best Buy fast poll running; still sold out")
        if item["status"] in ("sold_out", "blocked", "unknown"):
            return item  # nothing new worth recording between full checks
        result = {**last, "checked_at": dt.datetime.now(dt.timezone.utc).isoformat(), "best_buy": item}
        _check_cache.update(at=time.monotonic(), result=result, source=source)
        _write_snapshot(result, source)
        _record_activity(source, True, result)
    _commit_dataset_row(make_record({**result, "check_source": source}, requested_by=source))
    return item


def _ops_note(action, detail):
    with _ops_lock:
        _ops_events.appendleft({"at": dt.datetime.now(dt.timezone.utc).isoformat(),
                                "source": "best-buy-fast-poll", "action": action, "detail": detail})


def _best_buy_fast_poller():
    while True:
        time.sleep(random.uniform(*FAST_POLL_SECONDS))
        try:
            fast_poll_best_buy()
        except Exception as exc:  # never let one failed poll stop the loop
            with _ops_lock:
                _ops_events.appendleft({"at": dt.datetime.now(dt.timezone.utc).isoformat(),
                                        "source": "best-buy-fast-poll", "action": "check_error",
                                        "detail": str(exc)[:240]})


def _railway_scheduler():
    # Check once at process start, then every five minutes give or take 45 seconds.
    # GitHub calls the same coordinated endpoint, so an overlapping run reuses this result.
    next_run = time.monotonic()
    while True:
        try:
            coordinated_check("railway-scheduler")
        except Exception as exc:  # keep the watchdog alive after retailer/network failures
            with _ops_lock:
                _ops_requests["railway-scheduler"] += 1
                _ops_events.appendleft({"at": dt.datetime.now(dt.timezone.utc).isoformat(),
                                        "source": "railway-scheduler", "action": "check_error",
                                        "detail": str(exc)[:240]})
        next_run += _next_delay()
        time.sleep(max(1, next_run - time.monotonic()))


def flush_pending_dataset():
    """Write checks still held in memory. Railway sends SIGTERM on every deploy and restart."""
    global _dataset_pending, _dataset_pending_last_seen, _dataset_pending_record
    record, pending = _dataset_pending_record, _dataset_pending
    if not record or not pending:
        return None
    # The record itself is one of the pending checks; the rest are folded in as skipped.
    saved = append_record(record, os.environ.get("TRACKER_GITHUB_TOKEN"), skipped=pending - 1, force=True)
    _dataset_pending, _dataset_pending_last_seen, _dataset_pending_record = 0, None, None
    return saved


@app.on_event("shutdown")
def flush_on_shutdown():
    try:
        flush_pending_dataset()
    except Exception as exc:  # best effort inside Railway's shutdown grace period
        print(f"[dataset] shutdown flush failed: {exc}")


@app.on_event("startup")
def start_railway_scheduler():
    threading.Thread(target=_railway_scheduler, name="retailer-check-scheduler", daemon=True).start()
    threading.Thread(target=_best_buy_fast_poller, name="best-buy-fast-poll", daemon=True).start()


@app.get("/api/check")
def live_check(source: str = Query("website", max_length=40), force: bool = False):
    """Reuse any check from the last 285s; all callers share the same check lock."""
    if source not in {"website", "website-manual", "github-actions"}:
        source = "website"
    return coordinated_check(source=source, force=force)


@app.get("/api/ops/status")
def ops_status():
    """Runtime monitoring counters; counts are explicitly scoped to this process lifetime."""
    with _ops_lock:
        return {"started_at": _started_at, "check_interval_seconds": CHECK_INTERVAL_SECONDS,
                "check_jitter_seconds": CHECK_JITTER_SECONDS,
                "best_buy_fast_poll": {"enabled": bool(best_buy_api_key()), "seconds": list(FAST_POLL_SECONDS)},
                "checked_at": _check_cache["result"].get("checked_at") if _check_cache["result"] else None,
                "checks_by_source": dict(_ops_checks), "requests_by_source": dict(_ops_requests),
                "reused_by_source": dict(_ops_reused),
                "dataset_logging_enabled": bool(os.environ.get("TRACKER_GITHUB_TOKEN")),
                "dataset_commits": _ops_dataset_commits,
                "dataset_commit_errors": _ops_dataset_commit_errors,
                "dataset_last_commit": _ops_dataset_last_commit,
                "dataset_unchanged_not_committed": _ops_dataset_unchanged,
                "dataset_heartbeat_seconds": HEARTBEAT_SECONDS,
                "events": list(_ops_events)}


@app.get("/api/stock-windows")
def stock_windows():
    rows = read_csv_rows("stock-windows.csv")
    return {"kind": "historical_observation", "count": len(rows), "rows": rows}


@app.get("/api/v1/tracker")
def tracker_feed():
    """Public read-only JSON for polling clients. Timestamps are ISO 8601."""
    check = live_check()
    expires = dt.datetime.fromisoformat(check["checked_at"]) + dt.timedelta(seconds=MAX_AGE_SECONDS)
    payload = {"schema_version": 1, "product": "NVIDIA GeForce RTX 5090 Founders Edition",
               "region": "US", "currency": "USD", "poll_after_seconds": 60,
               "availability": {"kind": "retailer_observation", "checked_at": check["checked_at"],
                                "expires_at": expires.isoformat(),
                                "retailers": {k: {**check[k], "name": NAMES[k]} for k in URLS}},
               "predictions": forecast(), "history_url": "/api/stock-windows"}
    return JSONResponse(payload, headers={"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"})


def _wilson_ci(events, total, z=1.96):
    """Wilson 95% confidence interval for a binomial rate. With 0-3 events
    per weekday the intervals are wide — that width IS the honest answer."""
    if total == 0:
        return (0.0, 0.0)
    p = events / total
    denom = 1 + z * z / total
    centre = p + z * z / (2 * total)
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return (round(max(0.0, (centre - margin) / denom), 4),
            round(min(1.0, (centre + margin) / denom), 4))


# --- forecast v2: Beta-smoothed weekday rate x cooldown x holiday ---
_V2_ALPHA = 0.1
_V2_COOLDOWN_DAYS = 30
_V2_COOLDOWN_FACTOR = 0.2
_V2_HOLIDAYS = {(12, 24), (12, 25), (12, 31), (1, 1)}
_V2_P_CAP = 0.10
_QUAKECON = {dt.date(2026, 8, 6), dt.date(2026, 8, 7),
             dt.date(2026, 8, 8), dt.date(2026, 8, 9)}
_PAX_WEST = {dt.date(2026, 9, 4), dt.date(2026, 9, 5),
             dt.date(2026, 9, 6), dt.date(2026, 9, 7)}
_IN_PERSON = _QUAKECON | _PAX_WEST
_V3_WINDOW = 90
_V3_ALPHA = 0.1


def _v1_prob(day, prior):
    by_wd = defaultdict(lambda: [0, 0])
    for d, v in prior:
        by_wd[d.strftime("%A")][1] += 1
        by_wd[d.strftime("%A")][0] += v
    e, n = by_wd[day.strftime("%A")]
    return e / n if n else 0.0


def _v2_prob(day, prior):
    by_wd = defaultdict(lambda: [0, 0])
    for d, v in prior:
        by_wd[d.strftime("%A")][1] += 1
        by_wd[d.strftime("%A")][0] += v
    e, n = by_wd[day.strftime("%A")]
    p = (e + _V2_ALPHA) / (n + 2 * _V2_ALPHA)
    last = [d for d, v in prior if v]
    ds = (day - max(last)).days if last else 999
    if ds < _V2_COOLDOWN_DAYS:
        p *= _V2_COOLDOWN_FACTOR
    if (day.month, day.day) in _V2_HOLIDAYS:
        p *= 0.5
    return min(p, _V2_P_CAP)


def _v3_prob(day, prior):
    """Forecast-v3: Beta-smoothed weekday rate over the trailing 90 days,
    x holiday factor. No cooldown — the rebuilt series shows drops days
    apart. Prior must be the ONLINE series (in-person days zeroed)."""
    window = prior[-_V3_WINDOW:] if len(prior) > _V3_WINDOW else prior
    by_wd = defaultdict(lambda: [0, 0])
    for d, v in window:
        by_wd[d.strftime("%A")][1] += 1
        by_wd[d.strftime("%A")][0] += v
    e, n = by_wd[day.strftime("%A")]
    p = (e + _V3_ALPHA) / (n + 2 * _V3_ALPHA)
    if (day.month, day.day) in _V2_HOLIDAYS:
        p *= 0.5
    return min(p, _V2_P_CAP)


def _daily_series():
    rows = read_csv_rows("rtx-5090-fe-daily-availability.csv")
    series = []
    for r in rows:
        try:
            series.append((dt.date.fromisoformat(str(r["date"])),
                           1 if r.get("event_flag") == 1 else 0))
        except (ValueError, TypeError, KeyError):
            continue
    return series


def _backtest_one(series, model, warmup_days=30, thresh=0.02):
    if len(series) <= warmup_days:
        return None
    brier_sum = logloss_sum = 0.0
    n_pred = hits = false_alarms = missed = 0
    for i in range(warmup_days, len(series)):
        p = model(series[i][0], series[:i])
        y = series[i][1]
        brier_sum += (p - y) ** 2
        pc = min(max(p, 1e-6), 1 - 1e-6)
        logloss_sum += -(y * math.log(pc) + (1 - y) * math.log(1 - pc))
        n_pred += 1
        if p > thresh:
            if y:
                hits += 1
            else:
                false_alarms += 1
        elif y:
            missed += 1
    az = sum(v * v for _, v in series[warmup_days:]) / n_pred
    return {
        "days_evaluated": n_pred,
        "event_days_total": sum(v for _, v in series),
        "brier_score": round(brier_sum / n_pred, 4),
        "always_zero_brier_score": round(az, 4),
        "brier_improvement_over_always_zero": round(az - brier_sum / n_pred, 4),
        "log_loss": round(logloss_sum / n_pred, 3),
        "threshold": "p > 0.02 flags a predicted restock day",
        "hits": hits,
        "false_alarms": false_alarms,
        "missed_events": missed,
        "precision": round(hits / (hits + false_alarms), 3) if hits + false_alarms else 0.0,
        "recall": round(hits / (hits + missed), 3) if hits + missed else 0.0,
    }


def _walkforward_backtest():
    """v1/v2/v3 walk-forward backtest, on both targets.

    Walk-forward: for each day after a 30-day warmup, the predicted
    probability is computed from PRIOR days only (no peeking).
    Targets: all 64 event days, and online-only (QuakeCon Aug 6-9 and
    PAX West Sep 4-7, 2026 removed — in-person sales you cannot buy
    online). v2's cooldown assumption is false on the rebuilt series
    (drops clustered days apart), so v2 now scores worse than v1.
    """
    series = _daily_series()
    if not series:
        return None
    online = [(d, v if d not in _IN_PERSON else 0) for d, v in series]
    return {
        "method": "walk-forward, prior days only, 30-day warmup, p > 0.02 flags a day",
        "model": "forecast-v3",
        "event_dates": [str(d) for d, v in series if v],
        "all_64_event_days": {
            "v1": _backtest_one(series, _v1_prob),
            "v2": _backtest_one(series, _v2_prob),
            "v3": _backtest_one(series, _v3_prob),
        },
        "online_only": {
            "v1": _backtest_one(online, _v1_prob),
            "v2": _backtest_one(online, _v2_prob),
            "v3": _backtest_one(online, _v3_prob),
        },
        "verdict": "Compare the computed scores below. Unknown days count as zero recorded sightings.",
    }


@app.get("/api/forecast/evaluate")
def evaluate_forecast():
    result = _walkforward_backtest()
    if result is None:
        return {"error": "daily CSV too short to backtest", "rows": []}
    result["published_model_evaluation"] = (read_json_file("forecast-run.json") or {}).get("evaluation")
    return result


def _forecast_v3():
    """Forecast-v3: Beta-smoothed weekday rate over the trailing 90 days
    x holiday factor, on the ONLINE series (QuakeCon + PAX West in-person
    days zeroed). Pure Python, from the daily CSV. Returns v3 rows plus
    the v1 baseline for comparison, and the top 3 action windows."""
    series = _daily_series()
    if not series:
        return None
    online = [(d, v if d not in _IN_PERSON else 0) for d, v in series]
    dates = [d for d, _ in series]
    by_wd = defaultdict(lambda: [0, 0])
    for d, v in online:
        by_wd[d.strftime("%A")][0] += v
        by_wd[d.strftime("%A")][1] += 1
    start = dates[-1] + dt.timedelta(days=1)
    fc_dates = [start + dt.timedelta(days=i) for i in range(30)]
    out_rows = []
    for i, d in enumerate(fc_dates):
        prior = online + [(start + dt.timedelta(days=j), 0) for j in range(i)]
        p = _v3_prob(d, prior)
        win = prior[-_V3_WINDOW:]
        we, wn = _trailing_weekday_counts(win, d.strftime("%A"))
        ci_low, ci_high = _wilson_ci(we, wn)
        out_rows.append(
            {"date": d.isoformat(), "weekday": d.strftime("%A"),
             "v3_daily_prob": round(p, 4),
             "baseline_daily_prob": round(_v1_prob(d, series), 4),
             "ci_low_95": ci_low, "ci_high_95": ci_high}
        )
    wd_rank = {"Thursday": 0, "Friday": 1, "Wednesday": 2, "Saturday": 3,
               "Sunday": 4, "Monday": 5, "Tuesday": 6}
    ranked = sorted(out_rows,
                    key=lambda r: (-r["v3_daily_prob"], wd_rank[r["weekday"]],
                                   r["date"]))
    best = ranked[0]
    action_windows = [
        {"rank": i + 1, "date": ranked[i]["date"], "weekday": ranked[i]["weekday"],
         "window_pt": "08:30-09:15 PT", "prob": ranked[i]["v3_daily_prob"],
         "ci_low_95": ranked[i]["ci_low_95"], "ci_high_95": ranked[i]["ci_high_95"],
         "action": ("Watch Best Buy first (SKU 6614151), then NVIDIA "
                    "Marketplace. Alerts on, auto-buy armed if approved."
                    if i == 0 else "Same routine as window 1.")}
        for i in range(3)
    ]
    return {
        "rows": out_rows,
        "window": f"{fc_dates[0]} to {fc_dates[-1]}",
        "expected_events_30d": round(sum(r["v3_daily_prob"] for r in out_rows), 2),
        "expected_events_30d_ci_high": round(
            sum(r["ci_high_95"] for r in out_rows), 2),
        "best_day": best,
        "action_windows": action_windows,
        "weekday_rates": {wd: round(by_wd[wd][0] / by_wd[wd][1], 4) if by_wd[wd][1] else 0.0
                          for wd in ["Monday", "Tuesday", "Wednesday", "Thursday",
                                     "Friday", "Saturday", "Sunday"]},
        "weekday_counts": {wd: f"{by_wd[wd][0]}/{by_wd[wd][1]}"
                           for wd in ["Monday", "Tuesday", "Wednesday", "Thursday",
                                      "Friday", "Saturday", "Sunday"]},
    }


def _trailing_weekday_counts(window, weekday):
    e = sum(v for d, v in window if d.strftime("%A") == weekday)
    n = sum(1 for d, _ in window if d.strftime("%A") == weekday)
    return e, n


def _timesfm_available(timeout=30):
    """Best-effort check whether the timesfm package can even be imported,
    in a thread so a slow import cannot hang the request. This does NOT
    run inference — weights are not in this repo and a 200M download does
    not belong in a request handler."""
    def _import():
        import timesfm  # noqa: F401
        return True

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(_import).result(timeout=timeout)
    except Exception:
        return False


@app.post("/api/forecast/refresh")
def refresh_forecast():
    forecast = _forecast_v3()
    if forecast is None:
        return {"model": "forecast-v3", "error": "daily CSV not available", "rows": []}
    timesfm_here = _timesfm_available()
    backtest = _walkforward_backtest()
    return {
        "model": "forecast-v3",
        "estimate_type": "lower_bound",
        "is_schedule": False,
        "warning": "Estimated daily recorded sighting rate. Monitoring gaps limit coverage.",
        "model_note": "This endpoint recalculates the weekday model. The daily TimesFM run is published at /api/forecast.",
        "timesfm_installed": timesfm_here,
        "timesfm_status": "installed but not run live" if timesfm_here else "not installed",
        "backtest_summary": backtest,
        **forecast,
    }
