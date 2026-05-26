#!/usr/bin/env python3
"""Trash mail >2y in folders where age = uselessness."""
from __future__ import annotations
import sys
from datetime import date, timedelta
from imap_tools import AND
from icloud_rebuild import mailbox, Run, TRASH_FOLDER

LIVE = "--yes-nuke" in sys.argv
MIN_AGE_DAYS = 730

DISPOSABLE_FOLDERS = ["Notifications", "Read Later", "Jobs", "Shipping"]


def main():
    run = Run("dead-mail-sweep", dry_run=not LIVE)
    cutoff = date.today() - timedelta(days=MIN_AGE_DAYS)
    print(f"cutoff: before {cutoff} ({MIN_AGE_DAYS}d)")

    with mailbox() as mb:
        existing = {f.name for f in mb.folder.list()}
        total = 0
        for folder in DISPOSABLE_FOLDERS:
            if folder not in existing:
                print(f"  skip {folder} (missing)")
                continue
            mb.folder.set(folder)
            uids = mb.uids(AND(date_lt=cutoff))
            print(f"  {folder:<14} {len(uids):>4} ancient")
            run.log(event="sweep", folder=folder, count=len(uids))
            if LIVE and uids:
                mb.move(uids, TRASH_FOLDER)
                print(f"    moved {len(uids)} to {TRASH_FOLDER}")
            total += len(uids)
        print(f"\ntotal: {total}")
    if not LIVE:
        print("\n(dry-run; pass --yes-nuke to execute)")
    run.close()


if __name__ == "__main__":
    main()
