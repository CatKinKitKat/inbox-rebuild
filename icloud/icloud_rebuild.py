#!/usr/bin/env python3
"""iCloud Mail rebuild via IMAP. Dry-run by default.

iCloud has no rule API. This tool handles bulk historical cleanup:
folder CRUD, message moves, trash sweeps. After running, you'll get an
icloud_rules.md with rules to paste into iCloud.com web UI manually.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

from imap_tools import MailBox, AND, OR

ROOT = Path(__file__).resolve().parent
CRED_PATH = ROOT / "credentials.json"
SNAPSHOT_DIR = ROOT / "snapshots"

IMAP_HOST = "imap.mail.me.com"
IMAP_PORT = 993

# iCloud system mailboxes — never delete
SYSTEM_FOLDERS = {
    "INBOX", "Sent Messages", "Drafts", "Junk", "Deleted Messages",
    "Archive", "Notes",
}
# iCloud trash folder name (varies by client; standard is "Deleted Messages")
TRASH_FOLDER = "Deleted Messages"


def load_creds():
    if not CRED_PATH.exists():
        sys.exit(f"Missing {CRED_PATH}. Copy credentials.example.json and fill it in.")
    c = json.loads(CRED_PATH.read_text())
    if c.get("password", "").startswith("REPLACE_WITH"):
        sys.exit(f"Edit {CRED_PATH} with real values.")
    return c


def mailbox():
    c = load_creds()
    return MailBox(IMAP_HOST, port=IMAP_PORT).login(c["email"], c["password"])


class Run:
    def __init__(self, name, dry_run):
        ts = datetime.now().strftime("%Y%m%dT%H%M%S")
        self.dir = SNAPSHOT_DIR / f"{ts}_{name}_{'dry' if dry_run else 'live'}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.actions = open(self.dir / "actions.jsonl", "w")
        self.dry_run = dry_run
        self.log(event="run_start", name=name, dry_run=dry_run)

    def log(self, **kw):
        kw["t"] = time.time()
        self.actions.write(json.dumps(kw, default=str, ensure_ascii=False) + "\n")
        self.actions.flush()

    def dump(self, fname, data):
        (self.dir / fname).write_text(json.dumps(data, indent=2, default=str, ensure_ascii=False))

    def close(self):
        self.log(event="run_end")
        self.actions.close()
        print(f"\n→ snapshot: {self.dir}")


def list_all_folders(mb):
    """Return list of (full_name, flags, count) tuples."""
    out = []
    for folder in mb.folder.list():
        try:
            mb.folder.set(folder.name)
            count = len(mb.uids())
        except Exception:
            count = -1
        out.append({"name": folder.name, "flags": list(folder.flags) if hasattr(folder, 'flags') else [], "count": count})
    return out


# ---------- commands ----------

def cmd_auth(args):
    with mailbox() as mb:
        folders = mb.folder.list()
        print(f"Authorized as {load_creds()['email']}")
        print(f"  folders: {len(folders)}")


def cmd_snapshot(args):
    run = Run("snapshot", dry_run=True)
    with mailbox() as mb:
        folders = list_all_folders(mb)
    run.dump("folders.json", folders)
    print(f"folders: {len(folders)}")
    for f in sorted(folders, key=lambda x: -x["count"]):
        print(f"  {f['count']:>6}  {f['name']}")
    run.close()


def cmd_apply(args):
    """Create folders from config. Folders are top-level under INBOX."""
    run = Run("apply", dry_run=not args.yes_nuke)
    cfg = json.loads(Path(args.config).read_text())
    with mailbox() as mb:
        existing = {f.name for f in mb.folder.list()}
        for spec in cfg.get("folders", []):
            name = spec["name"]
            if name in existing:
                print(f"  skip folder (exists)  {name}")
                continue
            run.log(event="create_folder", name=name)
            if args.yes_nuke:
                try:
                    mb.folder.create(name)
                    print(f"  created folder  {name}")
                except Exception as e:
                    print(f"  ERROR creating {name}: {e}")
                    run.log(event="create_folder_error", name=name, err=str(e))
            else:
                print(f"  [dry] would create folder  {name}")
    run.close()


def cmd_remap(args):
    """Move all messages from old folder X to new folder Y per config."""
    run = Run("remap", dry_run=not args.yes_nuke)
    cfg = json.loads(Path(args.config).read_text())
    with mailbox() as mb:
        existing = {f.name for f in mb.folder.list()}
        for rule in cfg.get("remap", []):
            src = rule["from"]
            dst = rule["to"]
            if src not in existing:
                print(f"  skip (source missing): {src}")
                continue
            if dst not in existing:
                print(f"  WARN: dest missing: {dst}")
                continue
            mb.folder.set(src)
            uids = mb.uids()
            run.log(event="remap", src=src, dst=dst, count=len(uids))
            if args.yes_nuke:
                if uids:
                    mb.move(uids, dst)
                print(f"  moved {len(uids):>4} msgs   {src}  →  {dst}")
            else:
                print(f"  [dry] would move {len(uids):>4} msgs   {src}  →  {dst}")
    run.close()


def cmd_nuke_folders(args):
    """Delete user folders that aren't protected. Caller responsible for emptying first."""
    run = Run("nuke-folders", dry_run=not args.yes_nuke)
    keep = set(args.keep or [])
    keep |= SYSTEM_FOLDERS
    if args.config:
        cfg = json.loads(Path(args.config).read_text())
        keep |= {f["name"] for f in cfg.get("folders", [])}
    with mailbox() as mb:
        folders = mb.folder.list()
        targets = [f for f in folders if f.name not in keep]
        print(f"{len(targets)} folders to delete (keep: {sorted(keep)[:10]}…)")
        for f in targets:
            mb.folder.set(f.name)
            count = len(mb.uids())
            run.log(event="delete_folder", name=f.name, count=count)
            if args.yes_nuke:
                try:
                    mb.folder.delete(f.name)
                    print(f"  deleted  {f.name} ({count} msgs)")
                except Exception as e:
                    print(f"  ERROR {f.name}: {e}")
                    run.log(event="delete_folder_error", name=f.name, err=str(e))
            else:
                print(f"  [dry] would delete  {f.name} ({count} msgs)")
    run.close()


def cmd_validate(args):
    cmd_snapshot(args)


def main():
    p = argparse.ArgumentParser(prog="icloud_rebuild")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("auth", help="Verify credentials").set_defaults(func=cmd_auth)
    sub.add_parser("snapshot", help="Dump folder list + counts").set_defaults(func=cmd_snapshot)

    ap = sub.add_parser("apply", help="Create folders from config")
    ap.add_argument("config")
    ap.add_argument("--yes-nuke", action="store_true")
    ap.set_defaults(func=cmd_apply)

    rm = sub.add_parser("remap", help="Move messages between folders per config")
    rm.add_argument("config")
    rm.add_argument("--yes-nuke", action="store_true")
    rm.set_defaults(func=cmd_remap)

    nf = sub.add_parser("nuke-folders", help="Delete user folders not in keep list")
    nf.add_argument("--yes-nuke", action="store_true")
    nf.add_argument("--config", help="Preserve folders listed in this config")
    nf.add_argument("--keep", nargs="*", default=[])
    nf.set_defaults(func=cmd_nuke_folders)

    sub.add_parser("validate", help="Final snapshot").set_defaults(func=cmd_validate)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
