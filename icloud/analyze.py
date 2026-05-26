#!/usr/bin/env python3
"""Sample iCloud INBOX, dump sender breakdown."""
from __future__ import annotations
import sys, time
from collections import Counter, defaultdict
from pathlib import Path
from icloud_rebuild import mailbox

OUT = Path("snapshots") / f"analysis_{int(time.time())}"
OUT.mkdir(parents=True, exist_ok=True)


def main():
    rows = []
    with mailbox() as mb:
        mb.folder.set("INBOX")
        for m in mb.fetch(mark_seen=False, bulk=True):
            addr = (m.from_ or "").lower()
            rows.append({
                "addr": addr,
                "subj": (m.subject or "")[:80],
                "date": str(m.date),
            })

    by_addr = Counter(r["addr"] for r in rows)
    sub_by_addr = defaultdict(list)
    for r in rows:
        sub_by_addr[r["addr"]].append(r["subj"])

    with (OUT / "report.md").open("w") as f:
        f.write(f"# iCloud INBOX analysis — {len(rows)} messages\n\n")
        f.write("count | sender | sample subjects\n---|---|---\n")
        for addr, c in by_addr.most_common(80):
            subs = list(dict.fromkeys(sub_by_addr[addr]))[:3]
            sub_str = " ¶ ".join(s.replace("|", "/") for s in subs)
            f.write(f"{c} | `{addr}` | {sub_str}\n")

    print(f"messages: {len(rows)}  unique senders: {len(by_addr)}")
    print(f"report: {OUT}/report.md")


if __name__ == "__main__":
    main()
