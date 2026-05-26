#!/usr/bin/env python3
"""Gmail inbox rebuild tool. Dry-run by default. See README.md."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

ROOT = Path(__file__).resolve().parent
CRED_PATH = Path.home() / ".config/gcloud-oauth/gmail-client.json"
TOKEN_PATH = ROOT / "token.json"
SNAPSHOT_DIR = ROOT / "snapshots"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.labels",
    "https://www.googleapis.com/auth/gmail.settings.basic",
]

SYSTEM_LABEL_IDS = {
    "INBOX", "SENT", "DRAFT", "TRASH", "SPAM", "STARRED", "IMPORTANT", "UNREAD",
    "CHAT", "CATEGORY_PERSONAL", "CATEGORY_SOCIAL", "CATEGORY_PROMOTIONS",
    "CATEGORY_UPDATES", "CATEGORY_FORUMS",
}

BATCH_MODIFY_LIMIT = 1000


# ---------- auth ----------

def get_service():
    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CRED_PATH.exists():
                sys.exit(f"Missing OAuth client at {CRED_PATH}")
            flow = InstalledAppFlow.from_client_secrets_file(str(CRED_PATH), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_PATH.write_text(creds.to_json())
        os.chmod(TOKEN_PATH, 0o600)
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


# ---------- snapshot/log infra ----------

class Run:
    def __init__(self, name: str, dry_run: bool):
        self.name = name
        self.dry_run = dry_run
        ts = datetime.now().strftime("%Y%m%dT%H%M%S")
        mode = "dry" if dry_run else "live"
        self.dir = SNAPSHOT_DIR / f"{ts}_{name}_{mode}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.actions = open(self.dir / "actions.jsonl", "w")
        self.log(event="run_start", name=name, dry_run=dry_run)

    def log(self, **kw):
        kw["t"] = time.time()
        self.actions.write(json.dumps(kw, default=str) + "\n")
        self.actions.flush()

    def dump(self, fname: str, data):
        (self.dir / fname).write_text(json.dumps(data, indent=2, default=str))

    def close(self):
        self.log(event="run_end")
        self.actions.close()
        print(f"\n→ snapshot: {self.dir}")


# ---------- gmail wrappers ----------

def list_labels(svc):
    return svc.users().labels().list(userId="me").execute().get("labels", [])

def get_label(svc, label_id):
    return svc.users().labels().get(userId="me", id=label_id).execute()

def list_filters(svc):
    return svc.users().settings().filters().list(userId="me").execute().get("filter", [])

def list_message_ids(svc, q=None, label_ids=None):
    ids, page = [], None
    while True:
        req = {"userId": "me", "maxResults": 500}
        if q: req["q"] = q
        if label_ids: req["labelIds"] = label_ids
        if page: req["pageToken"] = page
        resp = svc.users().messages().list(**req).execute()
        ids.extend(m["id"] for m in resp.get("messages", []))
        page = resp.get("nextPageToken")
        if not page: break
    return ids

def batch_modify(svc, ids, add=None, remove=None):
    for i in range(0, len(ids), BATCH_MODIFY_LIMIT):
        chunk = ids[i:i + BATCH_MODIFY_LIMIT]
        body = {"ids": chunk}
        if add: body["addLabelIds"] = add
        if remove: body["removeLabelIds"] = remove
        svc.users().messages().batchModify(userId="me", body=body).execute()


# ---------- phases ----------

def cmd_auth(args):
    svc = get_service()
    prof = svc.users().getProfile(userId="me").execute()
    print(f"Authorized as {prof['emailAddress']} ({prof['messagesTotal']} messages)")

def cmd_snapshot(args):
    svc = get_service()
    run = Run("snapshot", dry_run=True)
    labels = list_labels(svc)
    filters = list_filters(svc)
    run.dump("labels.json", labels)
    run.dump("filters.json", filters)
    counts = {}
    for lbl in labels:
        full = get_label(svc, lbl["id"])
        counts[lbl["id"]] = {
            "name": lbl["name"],
            "type": lbl.get("type"),
            "messagesTotal": full.get("messagesTotal"),
            "messagesUnread": full.get("messagesUnread"),
            "threadsTotal": full.get("threadsTotal"),
        }
    run.dump("label_counts.json", counts)
    print(f"labels: {len(labels)}  filters: {len(filters)}")
    user_labels = [l for l in labels if l.get("type") == "user"]
    print(f"user labels: {len(user_labels)}")
    for l in sorted(user_labels, key=lambda x: -(counts[x["id"]]["messagesTotal"] or 0)):
        c = counts[l["id"]]
        print(f"  {c['messagesTotal'] or 0:>6}  {l['name']}")
    run.close()

def cmd_inventory(args):
    cmd_snapshot(args)

def cmd_nuke_filters(args):
    svc = get_service()
    run = Run("nuke-filters", dry_run=not args.yes_nuke)
    filters = list_filters(svc)
    run.dump("filters_before.json", filters)
    print(f"{len(filters)} filters to delete")
    for f in filters:
        run.log(event="delete_filter", id=f["id"], criteria=f.get("criteria"), action=f.get("action"))
        if args.yes_nuke:
            svc.users().settings().filters().delete(userId="me", id=f["id"]).execute()
            print(f"  deleted filter {f['id']}")
        else:
            print(f"  [dry] would delete filter {f['id']} criteria={f.get('criteria')}")
    run.close()

def _load_keep(args):
    keep = set(args.keep or [])
    if args.config:
        cfg = json.loads(Path(args.config).read_text())
        keep |= set(cfg.get("preserveLabels", []))
    return keep

def cmd_flatten(args):
    """Remove old user labels from messages, restore INBOX where requested."""
    svc = get_service()
    run = Run("flatten", dry_run=not args.yes_nuke)
    keep = _load_keep(args)
    labels = list_labels(svc)
    user_labels = [l for l in labels if l.get("type") == "user" and l["name"] not in keep and l["id"] not in keep]
    run.dump("targets.json", user_labels)
    print(f"flattening {len(user_labels)} user labels (keep: {sorted(keep)})")
    for lbl in user_labels:
        ids = list_message_ids(svc, label_ids=[lbl["id"]])
        run.log(event="flatten_label", label=lbl["name"], id=lbl["id"], msg_count=len(ids))
        action = "remove " + lbl["name"]
        if args.restore_inbox:
            action += " + add INBOX"
        print(f"  {len(ids):>6} msgs  {lbl['name']}  → {action}")
        if args.yes_nuke and ids:
            add = ["INBOX"] if args.restore_inbox else None
            batch_modify(svc, ids, add=add, remove=[lbl["id"]])
    run.close()

def cmd_nuke_labels(args):
    svc = get_service()
    run = Run("nuke-labels", dry_run=not args.yes_nuke)
    keep = _load_keep(args)
    labels = list_labels(svc)
    targets = [l for l in labels if l.get("type") == "user" and l["name"] not in keep and l["id"] not in keep]
    run.dump("targets.json", targets)
    print(f"deleting {len(targets)} user labels (keep: {sorted(keep)})")
    for lbl in targets:
        run.log(event="delete_label", id=lbl["id"], name=lbl["name"])
        if args.yes_nuke:
            try:
                svc.users().labels().delete(userId="me", id=lbl["id"]).execute()
                print(f"  deleted  {lbl['name']}")
            except HttpError as e:
                print(f"  ERROR    {lbl['name']}: {e}")
                run.log(event="delete_label_error", name=lbl["name"], err=str(e))
        else:
            print(f"  [dry] would delete {lbl['name']}")
    run.close()

def cmd_apply(args):
    """Create labels then filters from config."""
    svc = get_service()
    run = Run("apply", dry_run=not args.yes_nuke)
    cfg = json.loads(Path(args.config).read_text())
    existing = {l["name"]: l for l in list_labels(svc)}
    name_to_id = {n: l["id"] for n, l in existing.items()}

    # labels
    for spec in cfg.get("labels", []):
        name = spec["name"]
        if name in existing:
            print(f"  skip label (exists)  {name}")
            run.log(event="label_skip_exists", name=name)
            continue
        body = {
            "name": name,
            "labelListVisibility": spec.get("labelListVisibility", "labelShow"),
            "messageListVisibility": spec.get("messageListVisibility", "show"),
        }
        run.log(event="create_label", body=body)
        if args.yes_nuke:
            created = svc.users().labels().create(userId="me", body=body).execute()
            name_to_id[name] = created["id"]
            print(f"  created label  {name}  → {created['id']}")
        else:
            print(f"  [dry] would create label  {name}")
            name_to_id[name] = f"<new:{name}>"

    # filters
    for fspec in cfg.get("filters", []):
        action = dict(fspec.get("action", {}))
        # resolve addLabelNames → addLabelIds
        add_names = action.pop("addLabelNames", [])
        add_ids = list(action.get("addLabelIds", []))
        for n in add_names:
            if n in name_to_id:
                add_ids.append(name_to_id[n])
            else:
                print(f"  WARN: filter references unknown label {n}")
                run.log(event="filter_missing_label", name=n)
        if add_ids: action["addLabelIds"] = add_ids
        body = {"criteria": fspec.get("criteria", {}), "action": action}
        run.log(event="create_filter", body=body)
        if args.yes_nuke and not any(v.startswith("<new:") for v in add_ids if isinstance(v, str)):
            try:
                created = svc.users().settings().filters().create(userId="me", body=body).execute()
                print(f"  created filter  {created['id']}  criteria={body['criteria']}")
            except HttpError as e:
                print(f"  ERROR creating filter: {e}")
                run.log(event="create_filter_error", err=str(e))
        else:
            print(f"  [dry] would create filter  criteria={body['criteria']}  action={action}")
    run.close()

def cmd_catchup(args):
    svc = get_service()
    run = Run("catchup", dry_run=not args.yes_nuke)
    cfg = json.loads(Path(args.config).read_text())
    name_to_id = {l["name"]: l["id"] for l in list_labels(svc)}
    for rule in cfg.get("catchupQueries", []):
        q = rule["q"]
        add_ids = [name_to_id[n] for n in rule.get("addLabelNames", []) if n in name_to_id]
        missing = [n for n in rule.get("addLabelNames", []) if n not in name_to_id]
        if missing:
            print(f"  WARN: missing labels for query {q!r}: {missing}")
            run.log(event="catchup_missing_labels", q=q, missing=missing)
        remove_ids = list(rule.get("removeLabelIds", []))
        ids = list_message_ids(svc, q=q)
        run.log(event="catchup_rule", q=q, add=add_ids, remove=remove_ids, msg_count=len(ids))
        print(f"  {len(ids):>6} msgs  q={q!r}  +{rule.get('addLabelNames')}  -{remove_ids}")
        if args.yes_nuke and ids and (add_ids or remove_ids):
            batch_modify(svc, ids, add=add_ids or None, remove=remove_ids or None)
    run.close()

def cmd_validate(args):
    svc = get_service()
    run = Run("validate", dry_run=True)
    labels = list_labels(svc)
    filters = list_filters(svc)
    user_labels = [l for l in labels if l.get("type") == "user"]
    print(f"user labels: {len(user_labels)}")
    for l in sorted(user_labels, key=lambda x: x["name"]):
        full = get_label(svc, l["id"])
        print(f"  {full.get('messagesTotal') or 0:>6}  {l['name']}")
    print(f"filters: {len(filters)}")
    for f in filters:
        print(f"  {f['id']}  criteria={f.get('criteria')}  action={f.get('action')}")
    run.dump("labels.json", labels)
    run.dump("filters.json", filters)
    run.close()


# ---------- cli ----------

def main():
    p = argparse.ArgumentParser(prog="gmail_rebuild")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("auth", help="One-time OAuth + profile check").set_defaults(func=cmd_auth)
    sub.add_parser("snapshot", help="Phase 0: dump labels+filters+counts").set_defaults(func=cmd_snapshot)
    sub.add_parser("inventory", help="Phase 1: alias of snapshot").set_defaults(func=cmd_inventory)

    nf = sub.add_parser("nuke-filters", help="Phase 2: delete ALL filters")
    nf.add_argument("--yes-nuke", action="store_true")
    nf.set_defaults(func=cmd_nuke_filters)

    fl = sub.add_parser("flatten", help="Phase 3: strip old user labels from messages")
    fl.add_argument("--yes-nuke", action="store_true")
    fl.add_argument("--config", help="config.json with preserveLabels")
    fl.add_argument("--keep", nargs="*", default=[], help="label names to keep")
    fl.add_argument("--restore-inbox", action="store_true", help="add INBOX when removing user label")
    fl.set_defaults(func=cmd_flatten)

    nl = sub.add_parser("nuke-labels", help="Phase 4: delete old user labels")
    nl.add_argument("--yes-nuke", action="store_true")
    nl.add_argument("--config", help="config.json with preserveLabels")
    nl.add_argument("--keep", nargs="*", default=[])
    nl.set_defaults(func=cmd_nuke_labels)

    ap = sub.add_parser("apply", help="Phase 5+6: create new labels and filters")
    ap.add_argument("config")
    ap.add_argument("--yes-nuke", action="store_true")
    ap.set_defaults(func=cmd_apply)

    cu = sub.add_parser("catchup", help="Phase 7: relabel existing mail per catchupQueries")
    cu.add_argument("config")
    cu.add_argument("--yes-nuke", action="store_true")
    cu.set_defaults(func=cmd_catchup)

    sub.add_parser("validate", help="Phase 8: dump current state").set_defaults(func=cmd_validate)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
