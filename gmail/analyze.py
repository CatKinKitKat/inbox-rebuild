#!/usr/bin/env python3
"""Sample recent messages, cluster by sender, dump a report we can read."""
from __future__ import annotations
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

from gmail_rebuild import get_service, list_message_ids

SAMPLE_SIZE = int(sys.argv[1]) if len(sys.argv) > 1 else 2500
OUT = Path("snapshots") / f"analysis_{int(time.time())}"
OUT.mkdir(parents=True, exist_ok=True)

EMAIL_RE = re.compile(r"<([^>]+)>|([^\s<>]+@[^\s<>]+)")

def parse_from(value: str) -> tuple[str, str]:
    """Return (addr, name)."""
    m = EMAIL_RE.search(value or "")
    addr = ((m.group(1) or m.group(2)) if m else (value or "")).strip().lower()
    name = re.sub(r"\s*<.*$", "", value or "").strip().strip('"')
    return addr, name

def domain_of(addr: str) -> str:
    parts = addr.rsplit("@", 1)
    if len(parts) != 2: return addr
    d = parts[1]
    # collapse subdomains for grouping (e.g. mail.foo.com → foo.com)
    bits = d.split(".")
    if len(bits) >= 2:
        return ".".join(bits[-2:])
    return d

def main():
    svc = get_service()
    print(f"listing recent {SAMPLE_SIZE} message IDs…")
    ids, page = [], None
    while len(ids) < SAMPLE_SIZE:
        req = {"userId": "me", "maxResults": min(500, SAMPLE_SIZE - len(ids))}
        if page: req["pageToken"] = page
        resp = svc.users().messages().list(**req).execute()
        ids.extend(m["id"] for m in resp.get("messages", []))
        page = resp.get("nextPageToken")
        if not page: break
    print(f"got {len(ids)} ids; fetching metadata…")

    rows = []
    t0 = time.time()
    for i, mid in enumerate(ids):
        if i and i % 200 == 0:
            print(f"  {i}/{len(ids)}  ({(i)/(time.time()-t0):.1f}/s)")
        try:
            m = svc.users().messages().get(
                userId="me", id=mid, format="metadata",
                metadataHeaders=["From", "Subject", "List-Id", "List-Unsubscribe", "Date"]
            ).execute()
        except Exception as e:
            print(f"  err {mid}: {e}")
            continue
        h = {x["name"]: x["value"] for x in m.get("payload", {}).get("headers", [])}
        addr, name = parse_from(h.get("From", ""))
        rows.append({
            "id": mid,
            "from_addr": addr,
            "from_name": name,
            "domain": domain_of(addr),
            "subject": h.get("Subject", ""),
            "list_id": h.get("List-Id", ""),
            "has_unsub": bool(h.get("List-Unsubscribe")),
            "labels": m.get("labelIds", []),
            "date": h.get("Date", ""),
        })

    (OUT / "messages.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))

    # aggregate
    by_addr = Counter(r["from_addr"] for r in rows)
    by_domain = Counter(r["domain"] for r in rows)
    subjects_by_addr = defaultdict(list)
    has_unsub = Counter()
    for r in rows:
        subjects_by_addr[r["from_addr"]].append(r["subject"])
        if r["has_unsub"]:
            has_unsub[r["from_addr"]] += 1

    report = OUT / "report.md"
    with report.open("w") as f:
        f.write(f"# Inbox analysis — {len(rows)} recent messages\n\n")
        f.write("## Top 60 senders\n\n")
        f.write("count | unsub? | sender | sample subjects\n---|---|---|---\n")
        for addr, c in by_addr.most_common(60):
            subs = list(dict.fromkeys(subjects_by_addr[addr]))[:3]
            unsub_pct = has_unsub[addr] / max(c, 1)
            sub_str = " ¶ ".join(s[:60].replace("|", "/") for s in subs)
            f.write(f"{c} | {'BULK' if unsub_pct > 0.5 else ''} | `{addr}` | {sub_str}\n")
        f.write("\n## Top 40 domains\n\n")
        f.write("count | domain\n---|---\n")
        for dom, c in by_domain.most_common(40):
            f.write(f"{c} | `{dom}`\n")

    print(f"\nreport: {report}")
    print(f"unique senders: {len(by_addr)}  unique domains: {len(by_domain)}")
    print(f"bulk/marketing senders (has unsubscribe): {sum(1 for a in by_addr if has_unsub[a] / by_addr[a] > 0.5)}")

if __name__ == "__main__":
    main()
