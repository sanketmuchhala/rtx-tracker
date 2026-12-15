"""Daily check history committed through GitHub's Contents API.

A check whose statuses and prices match the file's last row does not add a row: it
updates that row's repeat_count, last_seen_at and last_event_id. One row is one
unchanged state of all four stores, from observation_checked_at to last_seen_at.

An unchanged state is committed at most every HEARTBEAT_SECONDS, so git gains a commit
per state change plus a heartbeat, not one per check. Between heartbeats the newest
check lives in /api/ops/status, not in git.

Files written before 2026-12-15 have one row per check and no repeat_count column;
read them with read_history(), which counts such a row as one check.
"""
import base64
import csv
import io
import json
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPOSITORY = "sanketmuchhala/rtx-tracker"
BRANCH = "main"
ROOT = f"https://api.github.com/repos/{REPOSITORY}/contents"
FIELDS = [
    "event_id", "event_at", "observation_checked_at", "requested_by", "check_source", "action",
    "nvidia_status", "nvidia_price_usd", "best_buy_status", "best_buy_price_usd",
    "newegg_status", "newegg_price_usd", "walmart_status", "walmart_price_usd",
    "repeat_count", "last_seen_at", "last_event_id",
]
HEARTBEAT_SECONDS = 1800
# Checks run at most 345 s apart, so the last check of every UTC day falls inside this
# window and commits, carrying any pending count into that day's file before it closes.
MIDNIGHT_FLUSH_SECONDS = 360
STATE_FIELDS = [f"{r}_{f}" for r in ("nvidia", "best_buy", "newegg", "walmart") for f in ("status", "price_usd")]


def read_history(text):
    """Rows of a check-history file, with old one-row-per-check files read as repeat_count 1."""
    rows = list(csv.DictReader(io.StringIO(text)))
    for row in rows:
        row["repeat_count"] = int(row.get("repeat_count") or 1)
        row["last_seen_at"] = row.get("last_seen_at") or row.get("observation_checked_at")
    return rows


def _seen_at(row):
    try:
        return datetime.fromisoformat(row.get("last_seen_at") or row.get("observation_checked_at"))
    except (TypeError, ValueError):
        return None


def needs_commit(previous, record):
    """False when this check repeats the last row and the last commit is under the heartbeat old."""
    rows = list(csv.DictReader(io.StringIO(previous))) if previous else []
    if not rows or not all(str(rows[-1].get(f) or "") == str(record.get(f) or "") for f in STATE_FIELDS):
        return True
    committed, now = _seen_at(rows[-1]), _seen_at({"last_seen_at": record["observation_checked_at"]})
    if committed is None or now is None:
        return True
    next_midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if next_midnight - now <= timedelta(seconds=MIDNIGHT_FLUSH_SECONDS):
        return True
    return now - committed >= timedelta(seconds=HEARTBEAT_SECONDS)


def merge_into(previous, record, skipped=0, skipped_last_seen=None):
    """Return the file's new text with this record merged in, or None if it is already recorded.

    skipped: checks repeating the last row since its last write that were not committed,
    and skipped_last_seen the newest of them. They are added to the last row, so
    repeat_count counts every check, not every commit, and a change closes the previous
    state at the last time it was actually seen.
    """
    rows = list(csv.DictReader(io.StringIO(previous))) if previous else []
    seen = {row.get("event_id") for row in rows} | {row.get("last_event_id") for row in rows}
    if record["event_id"] in seen:
        return None
    last = rows[-1] if rows else None
    if last and all(str(last.get(f) or "") == str(record.get(f) or "") for f in STATE_FIELDS):
        last["repeat_count"] = str(int(last.get("repeat_count") or 1) + 1 + skipped)
        last["last_seen_at"] = record["observation_checked_at"]
        last["last_event_id"] = record["event_id"]
    else:
        if last and skipped:
            last["repeat_count"] = str(int(last.get("repeat_count") or 1) + skipped)
            last["last_seen_at"] = skipped_last_seen or last.get("last_seen_at")
        rows.append({**record, "repeat_count": "1", "last_seen_at": record["observation_checked_at"],
                     "last_event_id": record["event_id"]})
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def make_record(result, *, requested_by, cached=False):
    now = datetime.now(timezone.utc).isoformat()
    checked_at = result.get("checked_at", "")
    action = "reused_recent_result" if cached else "retailer_check"
    record = {
        "event_id": f"{checked_at}|{requested_by}|{action}",
        "event_at": now,
        "observation_checked_at": checked_at,
        "requested_by": requested_by,
        "check_source": result.get("check_source", requested_by),
        "action": action,
    }
    for retailer in ("nvidia", "best_buy", "newegg", "walmart"):
        item = result.get(retailer) or {}
        record[f"{retailer}_status"] = item.get("status", "unknown")
        record[f"{retailer}_price_usd"] = item.get("price_usd") or ""
    return record


def _request(method, url, token, body=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "rtx-5090-tracker-check-history",
    }
    data = json.dumps(body).encode("utf-8") if body is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method=method)
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def append_record(record, token, skipped=0, skipped_last_seen=None, force=False):
    """Commit exactly one daily dataset file; retry optimistic update conflicts."""
    if not token:
        raise RuntimeError("TRACKER_GITHUB_TOKEN is not configured")
    date = datetime.fromisoformat(record["event_at"]).astimezone(timezone.utc).date().isoformat()
    path = f"data/check-history/{date}.csv"
    url = f"{ROOT}/{path}"
    for attempt in range(5):
        sha = None
        try:
            file_info = _request("GET", f"{url}?ref={BRANCH}", token)
            sha = file_info["sha"]
            previous = base64.b64decode(file_info["content"]).decode("utf-8")
        except HTTPError as exc:
            if exc.code != 404:
                raise
            previous = ""

        content = merge_into(previous, record, skipped, skipped_last_seen)
        if content is None:
            return {"path": path, "commit": None, "duplicate": True}
        if not force and not needs_commit(previous, record):
            return {"path": path, "commit": None, "duplicate": False, "unchanged": True}
        payload = {
            "message": f"data: record retailer check {record['event_at']}",
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": BRANCH,
            "committer": {"name": "rtx-5090-tracker-bot", "email": "rtx-5090-tracker-bot@users.noreply.github.com"},
        }
        if sha:
            payload["sha"] = sha
        try:
            result = _request("PUT", url, token, payload)
            return {"path": path, "commit": (result.get("commit") or {}).get("sha"), "duplicate": False}
        except HTTPError as exc:
            if exc.code not in (409, 422) or attempt == 4:
                raise
            time.sleep(0.25 * (attempt + 1))
    raise RuntimeError("Could not append the check record after retrying GitHub update conflicts")
