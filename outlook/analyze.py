#!/usr/bin/env python3
"""Sample Outlook inbox messages, cluster by sender, output a report."""
from __future__ import annotations
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from outlook_rebuild import get_token, graph_get, list_folders

PROFILE = sys.argv[1] if len(sys.argv) > 1 else "personal"
SAMPLE = int(sys.argv[2]) if len(sys.argv) > 2 else 800

OUT = Path("snapshots") / f"analysis_{PROFILE}_{int(time.time())}"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    token = get_token(PROFILE)
    # find inbox by name
    folders = list_folders(token)
    inbox = next(f for f in folders if f["displayName"] == "Inbox")
    print(f"fetching up to {SAMPLE} inbox messages…")

    rows = []
    url = f"/me/mailFolders/{inbox['id']}/messages"
    params = {"$top": 100, "$select": "id,from,subject,receivedDateTime,hasAttachments,categories"}
    while url and len(rows) < SAMPLE:
        resp = graph_get(token, url, **(params if "?" not in url else {}))
        for m in resp.get("value", []):
            sender = (m.get("from") or {}).get("emailAddress") or {}
            rows.append({
                "id": m["id"],
                "addr": (sender.get("address") or "").lower(),
                "name": sender.get("name") or "",
                "subj": m.get("subject") or "",
                "date": m.get("receivedDateTime"),
            })
            if len(rows) >= SAMPLE:
                break
        url = resp.get("@odata.nextLink")
        params = {}  # only first call uses params
        if url:
            print(f"  fetched {len(rows)}…")

    (OUT / "messages.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))

    by_addr = Counter(r["addr"] for r in rows)
    sub_by_addr = defaultdict(list)
    for r in rows:
        sub_by_addr[r["addr"]].append(r["subj"])

    with (OUT / "report.md").open("w") as f:
        f.write(f"# Outlook inbox analysis — {len(rows)} recent messages\n\n")
        f.write("count | sender | sample subjects\n---|---|---\n")
        for addr, c in by_addr.most_common(60):
            subs = list(dict.fromkeys(sub_by_addr[addr]))[:3]
            sub_str = " ¶ ".join(s[:60].replace("|", "/") for s in subs)
            f.write(f"{c} | `{addr}` | {sub_str}\n")

    print(f"unique senders: {len(by_addr)}")
    print(f"report: {OUT}/report.md")


if __name__ == "__main__":
    main()
