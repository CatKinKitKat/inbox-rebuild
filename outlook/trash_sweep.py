#!/usr/bin/env python3
"""Move junk older than 180d to Deleted Items. Dry-run by default."""
from __future__ import annotations
import sys, json
from datetime import datetime, timezone, timedelta
from outlook_rebuild import get_token, graph_get, list_folders, _bulk_move, Run

PROFILE = sys.argv[1] if len(sys.argv) > 1 else "personal"
LIVE = "--yes-nuke" in sys.argv
MIN_AGE_DAYS = 180

TRASH_TARGETS = {
    "addresses": {
        "noreply@discord.com", "noreply@discordapp.com",
        "login@meo.pt", "noreply@meocloud.pt",
        "info.customer@paysafecard.com",
        "noreply@cprewritten.net", "noreply@mcdonalds.com",
        "accountsupport@ubi.com",
        "hello@info.grammarly.com",
        "noreply@ibm.com", "info@unicef.ca",
        "newsletter@vodafone.it",
        "store@e.evertondirect.evertonfc.com",
        "noreply@biz.nf", "no-reply@biz.nf",
        "contact@tookanapp.com",
        "noreply@global.passport.xiaomi.com",
        "noreply@myus.com",
        "no-reply@accounts.google.com",
    },
    "substrings": [
        "noreply.invitations@trustpilot",
        "@cprewritten.net",
    ],
}


def main():
    token = get_token(PROFILE)
    folders = list_folders(token)
    inbox_id = next(f["id"] for f in folders if f["displayName"] == "Inbox")
    deleted_id = next(f["id"] for f in folders if f["displayName"] == "Deleted Items")
    run = Run(PROFILE, "trash-sweep", dry_run=not LIVE)

    cutoff = (datetime.now(timezone.utc) - timedelta(days=MIN_AGE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"cutoff: {cutoff}")

    # list inbox
    msgs = []
    params = {"$top": 200, "$select": "id,from,receivedDateTime,subject"}
    url = f"/me/mailFolders/{inbox_id}/messages"
    while url:
        resp = graph_get(token, url, **(params if "?" not in url else {}))
        msgs.extend(resp.get("value", []))
        url = resp.get("@odata.nextLink")
        params = {}
    print(f"scanning {len(msgs)} inbox messages…")

    targets = []
    for m in msgs:
        sender = ((m.get("from") or {}).get("emailAddress") or {}).get("address", "").lower()
        recv = m.get("receivedDateTime", "")
        if recv >= cutoff:
            continue  # too recent
        if sender in TRASH_TARGETS["addresses"]:
            targets.append((m["id"], sender, m.get("subject", "")[:60]))
            continue
        if any(s in sender for s in TRASH_TARGETS["substrings"]):
            targets.append((m["id"], sender, m.get("subject", "")[:60]))

    print(f"would trash: {len(targets)} messages")
    # per-sender summary
    from collections import Counter
    c = Counter(t[1] for t in targets)
    for s, n in c.most_common():
        print(f"  {n:>4}  {s}")

    if LIVE and targets:
        ids = [t[0] for t in targets]
        moved = _bulk_move(token, ids, deleted_id, False, run)
        print(f"\nmoved {moved} to Deleted Items")
    elif not LIVE:
        print("\n(dry-run; pass --yes-nuke to execute)")

    run.dump("targets.json", [{"id": t[0], "from": t[1], "subj": t[2]} for t in targets])
    run.close()


if __name__ == "__main__":
    main()
