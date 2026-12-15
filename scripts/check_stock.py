#!/usr/bin/env python3
"""Write the scheduled retailer observations, including evidence used for alerts."""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from api.check_history import append_record, make_record
from api.stock import MAX_AGE_SECONDS, URLS, check_all


def main():
    source = "manual-check"
    check = None
    if os.environ.get("GITHUB_ACTIONS") == "true":
        api_base = os.environ.get(
            "TRACKER_API_URL",
            "https://rtx-5090-founders-edition-tracker-production.up.railway.app",
        ).rstrip("/")
        request = urllib.request.Request(
            f"{api_base}/api/check?source=github-actions",
            headers={"User-Agent": "rtx-5090-tracker-github-action/1.0"},
        )
        try:
            with urllib.request.urlopen(request, timeout=25) as response:
                check = json.loads(response.read().decode("utf-8"))
            checked_at = datetime.fromisoformat(check["checked_at"])
            if checked_at.tzinfo is None:
                checked_at = checked_at.replace(tzinfo=timezone.utc)
            check_age = (datetime.now(timezone.utc) - checked_at).total_seconds()
            if (check.get("cached") and check_age >= MAX_AGE_SECONDS - 30
                    and any(check.get(key, {}).get("status") == "in_stock" for key in URLS)):
                # Reused positives can support display, but alerts require a fresh confirmation.
                fresh_request = urllib.request.Request(
                    f"{api_base}/api/check?source=github-actions&force=true",
                    headers={"User-Agent": "rtx-5090-tracker-github-action/1.0"},
                )
                with urllib.request.urlopen(fresh_request, timeout=25) as response:
                    check = json.loads(response.read().decode("utf-8"))
            source = "github-action-reused-railway" if check.get("cached") else "github-action-checked-via-railway"
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
            print(f"Railway coordinated check unavailable; running local fallback: {exc}")
            check = None
        if check is None:
            check = check_all()
            check["cached"] = False
            check["check_source"] = "github-actions-fallback"
            source = "github-action-fallback"
    else:
        check = check_all()
    snapshot = {"last_checked": check["checked_at"], "source": source, "evidence": {}}
    for key in URLS:
        item = check[key]
        snapshot[key] = item["status"]
        snapshot[f"price_{key}_usd"] = item["price_usd"]
        snapshot["evidence"][key] = item
        print(f"{key}: {item['status']} — {item['detail']}")
    saved_path = REPO / "data/last-check.json"
    previous = json.loads(saved_path.read_text()) if saved_path.exists() else {}
    previous_status = {key: previous.get(key, "unknown") for key in URLS}
    # Keep the committed snapshot stable between availability changes. This
    # avoids restarting Railway and redeploying Pages on every 15-minute run.
    changed = any(previous.get(key) != snapshot.get(key)
                  or previous.get(f"price_{key}_usd") != snapshot.get(f"price_{key}_usd")
                  for key in URLS)
    if changed or not previous:
        saved_path.write_text(json.dumps(snapshot, indent=2) + "\n")
    run_snapshot = {"snapshot": snapshot, "previous_status": previous_status,
                    "changed": changed or not previous, "check_source": source}
    (REPO / "data/current-check.json").write_text(json.dumps(run_snapshot, indent=2) + "\n")
    history = None
    if os.environ.get("GITHUB_ACTIONS") == "true":
        check_source = check.get("check_source", "github-actions-fallback")
        record = make_record(check, requested_by="github-actions", cached=check.get("cached", False))
        existing_history = check.get("dataset") or {}
        if (check.get("cached") or check_source == "github-actions-fallback"
                or existing_history.get("error") or not existing_history.get("commit")):
            # Cached workflow invocations are dataset events too. If Railway
            # could not commit a fresh poll, Actions uses its scoped token.
            history = append_record(record, os.environ.get("GITHUB_TOKEN"))
        else:
            history = existing_history
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        action = "Reused the recent Railway check" if check.get("cached") else "Ran a retailer check"
        if source == "github-action-fallback":
            action = "Railway was unavailable; ran the local fallback checker"
        lines = [f"### Retailer check: {action}", "",
                 f"- Observed at: `{check['checked_at']}`",
                 f"- Check performed by: `{check.get('check_source', source)}`", "",
                 f"- Dataset commit: `{(history.get('commit') or ('unchanged; next heartbeat' if history.get('unchanged') else 'none')) if history else 'not recorded'}`",
                 f"- Dataset path: `data/check-history/{record['event_at'][:10]}.csv`" if history else "",
                 "",
                 "| Retailer | Result | Price |", "|---|---|---:|"]
        for key in URLS:
            item = check[key]
            price = f"${item['price_usd']:,.2f}" if item.get("price_usd") is not None else "—"
            lines.append(f"| {key} | {item['status']} | {price} |")
        with open(summary_path, "a", encoding="utf-8") as summary:
            summary.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
