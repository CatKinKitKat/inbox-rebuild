#!/usr/bin/env python3
"""Trash ancient mail in folders where age = uselessness. Dry-run by default.

Folders treated as 'disposable after 2 years': Notifications, Read Later, Jobs, Shipping.
Other folders (Receipts/Travel/Personal/Finance/Self/Crypto/Newsletters) are kept regardless of age.
"""
from __future__ import annotations
import sys, json
from datetime import datetime, timezone, timedelta
from outlook_rebuild import get_token, graph_get, list_folders, _bulk_move, Run

PROFILE = sys.argv[1] if len(sys.argv) > 1 else "personal"
LIVE = "--yes-nuke" in sys.argv
MIN_AGE_DAYS = 730  # 2 years

DISPOSABLE_FOLDERS = ["Notifications", "Read Later", "Jobs", "Shipping"]


def main():
    token = get_token(PROFILE)
    folders = list_folders(token)
    name_to_id = {f["displayName"]: f["id"] for f in folders}
    name_to_count = {f["displayName"]: (f.get("totalItemCount") or 0) for f in folders}
    deleted_id = name_to_id["Deleted Items"]
    run = Run(PROFILE, "dead-mail-sweep", dry_run=not LIVE)

    cutoff = (datetime.now(timezone.utc) - timedelta(days=MIN_AGE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"cutoff: {cutoff}  ({MIN_AGE_DAYS} days)")

    plan = {}
    for folder in DISPOSABLE_FOLDERS:
        fid = name_to_id.get(folder)
        if not fid:
            print(f"  skip {folder} (not found)")
            continue
        # Use $filter for server-side age filter
        params = {"$top": 200, "$select": "id,from,subject,receivedDateTime",
                  "$filter": f"receivedDateTime lt {cutoff}"}
        url = f"/me/mailFolders/{fid}/messages"
        ids = []
        while url:
            resp = graph_get(token, url, **(params if "?" not in url else {}))
            for m in resp.get("value", []):
                ids.append(m["id"])
            url = resp.get("@odata.nextLink")
            params = {}
        plan[folder] = ids
        total = name_to_count.get(folder, 0)
        print(f"  {folder:<14} {len(ids):>4} ancient / {total} total")

    grand_total = sum(len(v) for v in plan.values())
    print(f"\nwould trash: {grand_total} messages")

    if LIVE:
        for folder, ids in plan.items():
            if not ids:
                continue
            moved = _bulk_move(token, ids, deleted_id, False, run)
            print(f"  trashed {moved:>4} from {folder}")
    else:
        print("\n(dry-run; pass --yes-nuke to execute)")

    run.dump("plan.json", {k: len(v) for k, v in plan.items()})
    run.close()


if __name__ == "__main__":
    main()
