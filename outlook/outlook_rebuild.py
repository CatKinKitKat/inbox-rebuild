#!/usr/bin/env python3
"""Outlook inbox rebuild tool (Microsoft Graph). Dry-run by default.

Supports multiple profiles (personal, work). Each profile caches its token
in token_<profile>.json. The Azure app must be multi-tenant + personal MSAs
("Accounts in any organizational directory and personal Microsoft accounts").
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import requests
from msal import PublicClientApplication, SerializableTokenCache

ROOT = Path(__file__).resolve().parent
SNAPSHOT_DIR = ROOT / "snapshots"

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES = ["Mail.ReadWrite", "MailboxSettings.ReadWrite", "User.Read"]
BATCH_SIZE = 20  # Graph $batch hard limit

# System folders that must never be deleted / renamed
SYSTEM_FOLDERS = {
    "inbox", "drafts", "sentitems", "deleteditems", "junkemail",
    "outbox", "archive", "conversationhistory",
}


# ---------- auth ----------

def _config_path() -> Path:
    return ROOT / "azure_config.json"

def load_config() -> dict:
    p = _config_path()
    if not p.exists():
        sys.exit(f"Missing {p}. Run with `setup` first or copy azure_config.example.json.")
    return json.loads(p.read_text())

def get_token(profile: str) -> str:
    cfg = load_config()
    client_id = cfg["client_id"]
    authority = cfg.get("authority", "https://login.microsoftonline.com/common")
    cache_file = ROOT / f"token_{profile}.json"
    cache = SerializableTokenCache()
    if cache_file.exists():
        cache.deserialize(cache_file.read_text())
    app = PublicClientApplication(client_id, authority=authority, token_cache=cache)
    result = None
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(SCOPES, account=accounts[0])
    if not result:
        print(f"Browser auth required for profile '{profile}'…")
        result = app.acquire_token_interactive(scopes=SCOPES, prompt="select_account")
    if "access_token" not in result:
        sys.exit(f"Auth failed: {result.get('error_description', result)}")
    if cache.has_state_changed:
        cache_file.write_text(cache.serialize())
        os.chmod(cache_file, 0o600)
    return result["access_token"]


# ---------- graph helpers ----------

def _headers(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

def graph_get(token, path, **params):
    url = path if path.startswith("http") else f"{GRAPH}{path}"
    r = requests.get(url, headers=_headers(token), params=params, timeout=60)
    if not r.ok:
        raise RuntimeError(f"GET {url} → {r.status_code} {r.text[:300]}")
    return r.json()

def graph_get_all(token, path, **params):
    """Follow @odata.nextLink across pages."""
    out, url = [], None
    resp = graph_get(token, path, **params)
    out.extend(resp.get("value", []))
    url = resp.get("@odata.nextLink")
    while url:
        resp = graph_get(token, url)
        out.extend(resp.get("value", []))
        url = resp.get("@odata.nextLink")
    return out

def graph_post(token, path, body):
    r = requests.post(f"{GRAPH}{path}", headers=_headers(token), json=body, timeout=60)
    if not r.ok:
        raise RuntimeError(f"POST {path} → {r.status_code} {r.text[:300]}")
    return r.json() if r.text else {}

def graph_patch(token, path, body):
    r = requests.patch(f"{GRAPH}{path}", headers=_headers(token), json=body, timeout=60)
    if not r.ok:
        raise RuntimeError(f"PATCH {path} → {r.status_code} {r.text[:300]}")
    return r.json() if r.text else {}

def graph_delete(token, path):
    r = requests.delete(f"{GRAPH}{path}", headers=_headers(token), timeout=60)
    if not r.ok:
        raise RuntimeError(f"DELETE {path} → {r.status_code} {r.text[:300]}")

def graph_batch(token, requests_):
    """Submit up to 20 sub-requests as a single $batch call."""
    results = []
    for i in range(0, len(requests_), BATCH_SIZE):
        chunk = requests_[i:i + BATCH_SIZE]
        body = {"requests": [{"id": str(n), **req} for n, req in enumerate(chunk)]}
        r = requests.post(f"{GRAPH}/$batch", headers=_headers(token), json=body, timeout=120)
        if not r.ok:
            raise RuntimeError(f"$batch → {r.status_code} {r.text[:300]}")
        results.extend(r.json().get("responses", []))
    return results


# ---------- domain wrappers ----------

def list_folders(token):
    """Flat list of all folders, recursing into childFolders."""
    out = []
    def recurse(parent_path):
        for f in graph_get_all(token, parent_path):
            out.append(f)
            if f.get("childFolderCount", 0) > 0:
                recurse(f"/me/mailFolders/{f['id']}/childFolders")
    recurse("/me/mailFolders?$top=200")
    return out

def list_rules(token):
    return graph_get_all(token, "/me/mailFolders/inbox/messageRules?$top=200")

def list_message_ids(token, folder_id=None, filter_=None, top_per_page=200):
    base = f"/me/mailFolders/{folder_id}/messages" if folder_id else "/me/messages"
    params = {"$select": "id", "$top": top_per_page}
    if filter_:
        params["$filter"] = filter_
    out, url = [], None
    resp = graph_get(token, base, **params)
    out.extend(m["id"] for m in resp.get("value", []))
    url = resp.get("@odata.nextLink")
    while url:
        resp = graph_get(token, url)
        out.extend(m["id"] for m in resp.get("value", []))
        url = resp.get("@odata.nextLink")
    return out


# ---------- snapshot/log ----------

class Run:
    def __init__(self, profile, name, dry_run):
        self.profile = profile
        self.name = name
        self.dry_run = dry_run
        ts = datetime.now().strftime("%Y%m%dT%H%M%S")
        self.dir = SNAPSHOT_DIR / f"{ts}_{profile}_{name}_{'dry' if dry_run else 'live'}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.actions = open(self.dir / "actions.jsonl", "w")
        self.log(event="run_start", profile=profile, name=name, dry_run=dry_run)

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


# ---------- commands ----------

def cmd_setup(args):
    """One-shot helper that writes azure_config.json template."""
    p = _config_path()
    if p.exists():
        print(f"{p} already exists; not overwriting. Edit it manually.")
        return
    p.write_text(json.dumps({
        "_comment": "Get client_id from Azure Portal → App registrations → Your app → Overview",
        "client_id": "REPLACE_WITH_AZURE_APP_CLIENT_ID",
        "authority": "https://login.microsoftonline.com/common"
    }, indent=2))
    print(f"wrote {p} — edit client_id and re-run.")

def cmd_auth(args):
    token = get_token(args.profile)
    me = graph_get(token, "/me")
    print(f"Authorized profile '{args.profile}' as {me.get('userPrincipalName') or me.get('mail')}")
    print(f"  displayName: {me.get('displayName')}")
    print(f"  id: {me.get('id')}")

def cmd_snapshot(args):
    token = get_token(args.profile)
    run = Run(args.profile, "snapshot", dry_run=True)
    folders = list_folders(token)
    rules = list_rules(token)
    run.dump("folders.json", folders)
    run.dump("rules.json", rules)
    print(f"folders: {len(folders)}  rules: {len(rules)}")

    # quick per-folder counts (already returned in totalItemCount)
    user_folders = [f for f in folders if f.get("displayName", "").lower() not in SYSTEM_FOLDERS
                    and not f.get("wellKnownName")]
    print(f"\nuser-created folders: {len(user_folders)}")
    by_count = sorted(folders, key=lambda f: -(f.get("totalItemCount") or 0))
    for f in by_count[:30]:
        nm = f.get("displayName") or "(unnamed)"
        wk = f.get("wellKnownName") or ""
        tag = f" [{wk}]" if wk else ""
        print(f"  {f.get('totalItemCount') or 0:>6}  {nm}{tag}")
    run.close()

def cmd_inventory(args):
    """Snapshot + rule summary."""
    cmd_snapshot(args)
    token = get_token(args.profile)
    rules = list_rules(token)
    print(f"\nrules ({len(rules)}):")
    for r in rules[:50]:
        cond = r.get("conditions", {}) or {}
        act = r.get("actions", {}) or {}
        from_ = [a["emailAddress"]["address"] for a in (cond.get("fromAddresses") or [])
                 if a.get("emailAddress", {}).get("address")]
        sc = cond.get("senderContains")
        move = act.get("moveToFolder")
        delete = act.get("delete")
        print(f"  {r.get('displayName')!r}  from={from_ or sc}  move={move}  delete={delete}")
    if len(rules) > 50:
        print(f"  … and {len(rules)-50} more (full list in snapshot)")


# Folder displayNames Outlook treats as system / IMAP-managed. Never delete.
PROTECTED_FOLDER_NAMES = {
    "Inbox", "Sent Items", "Drafts", "Deleted Items", "Junk Email", "Outbox",
    "Archive", "Conversation History", "Feeds RSS", "RSS Feeds",
    "Sync Issues", "Local Failures", "Server Failures", "Conflicts",
}


def _folder_by_name(folders, name):
    for f in folders:
        if f.get("displayName") == name:
            return f
    return None


def _build_name_map(token):
    folders = list_folders(token)
    return folders, {f.get("displayName"): f for f in folders}


# ---------- destructive commands ----------

def cmd_nuke_rules(args):
    token = get_token(args.profile)
    run = Run(args.profile, "nuke-rules", dry_run=not args.yes_nuke)
    rules = list_rules(token)
    run.dump("rules_before.json", rules)
    print(f"{len(rules)} rules to delete")
    for r in rules:
        run.log(event="delete_rule", id=r["id"], name=r.get("displayName"),
                conditions=r.get("conditions"), actions=r.get("actions"))
        if args.yes_nuke:
            graph_delete(token, f"/me/mailFolders/inbox/messageRules/{r['id']}")
            print(f"  deleted  {r.get('displayName')!r}")
        else:
            print(f"  [dry] would delete  {r.get('displayName')!r}")
    run.close()


def cmd_apply(args):
    """Create new folders, then create new rules using their IDs."""
    token = get_token(args.profile)
    run = Run(args.profile, "apply", dry_run=not args.yes_nuke)
    cfg = json.loads(Path(args.config).read_text())
    _, existing = _build_name_map(token)
    name_to_id = {n: f["id"] for n, f in existing.items()}

    # 1. folders (top-level only here; nesting not used)
    for spec in cfg.get("folders", []):
        name = spec["name"]
        if name in existing:
            print(f"  skip folder (exists)  {name}")
            run.log(event="folder_skip_exists", name=name)
            continue
        body = {"displayName": name}
        run.log(event="create_folder", body=body)
        if args.yes_nuke:
            created = graph_post(token, "/me/mailFolders", body)
            name_to_id[name] = created["id"]
            print(f"  created folder  {name}  → {created['id'][:30]}…")
        else:
            print(f"  [dry] would create folder  {name}")
            name_to_id[name] = f"<new:{name}>"

    # 2. rules — resolve destination folder by name
    for rspec in cfg.get("rules", []):
        dest_name = rspec.get("moveToFolderName")
        dest_id = name_to_id.get(dest_name)
        if not dest_id:
            print(f"  WARN: rule destination missing: {dest_name!r}")
            run.log(event="rule_missing_dest", name=dest_name, rule=rspec)
            continue
        cond = dict(rspec.get("conditions", {}))
        acts = dict(rspec.get("actions", {}))
        acts["moveToFolder"] = dest_id
        body = {
            "displayName": rspec["displayName"],
            "sequence": rspec.get("sequence", 100),
            "isEnabled": True,
            "conditions": cond,
            "actions": acts,
        }
        run.log(event="create_rule", body=body)
        if args.yes_nuke and not (isinstance(dest_id, str) and dest_id.startswith("<new:")):
            try:
                created = graph_post(token, "/me/mailFolders/inbox/messageRules", body)
                print(f"  created rule  {body['displayName']!r}  → {dest_name}")
            except Exception as e:
                print(f"  ERROR creating rule {body['displayName']!r}: {e}")
                run.log(event="create_rule_error", err=str(e))
        else:
            print(f"  [dry] would create rule  {body['displayName']!r}  → {dest_name}")
    run.close()


def _bulk_move(token, msg_ids, dest_id, dry_run, run):
    if not msg_ids:
        return 0
    if dry_run:
        run.log(event="move_dry", count=len(msg_ids), dest=dest_id)
        return len(msg_ids)
    # batch: each sub-request POSTs /me/messages/{id}/move
    requests_ = []
    for mid in msg_ids:
        requests_.append({
            "method": "POST",
            "url": f"/me/messages/{mid}/move",
            "headers": {"Content-Type": "application/json"},
            "body": {"destinationId": dest_id},
        })
    moved = 0
    failed = 0
    for chunk_start in range(0, len(requests_), BATCH_SIZE):
        results = graph_batch(token, requests_[chunk_start:chunk_start + BATCH_SIZE])
        for res in results:
            if 200 <= res.get("status", 0) < 300:
                moved += 1
            else:
                failed += 1
                if failed < 5:
                    run.log(event="move_fail", status=res.get("status"),
                            body=str(res.get("body"))[:200])
    return moved


def cmd_remap(args):
    """Move messages from old folders into new folders per config mapping.

    Config format:
      {"remap": [{"from": "OldName", "to": "NewName"}, ...]}
    """
    token = get_token(args.profile)
    run = Run(args.profile, "remap", dry_run=not args.yes_nuke)
    cfg = json.loads(Path(args.config).read_text())
    _, existing = _build_name_map(token)
    name_to_id = {n: f["id"] for n, f in existing.items()}

    for rule in cfg.get("remap", []):
        src_name = rule["from"]
        dst_name = rule["to"]
        src = existing.get(src_name)
        if not src:
            print(f"  skip remap (source missing): {src_name}")
            continue
        dst_id = name_to_id.get(dst_name)
        if not dst_id:
            print(f"  WARN: dest folder missing: {dst_name}")
            continue
        ids = list_message_ids(token, folder_id=src["id"])
        run.log(event="remap_folder", src=src_name, dst=dst_name, count=len(ids))
        if args.yes_nuke:
            moved = _bulk_move(token, ids, dst_id, False, run)
            print(f"  moved  {moved:>4} msgs   {src_name}  →  {dst_name}")
        else:
            print(f"  [dry] would move  {len(ids):>4} msgs   {src_name}  →  {dst_name}")
    run.close()


def cmd_nuke_folders(args):
    """Delete user-created folders that are not protected and not in --keep."""
    token = get_token(args.profile)
    run = Run(args.profile, "nuke-folders", dry_run=not args.yes_nuke)
    keep = set(args.keep or [])
    keep |= PROTECTED_FOLDER_NAMES
    if args.config:
        cfg = json.loads(Path(args.config).read_text())
        # never delete the *new* folders we just created
        keep |= {f["name"] for f in cfg.get("folders", [])}
    folders = list_folders(token)
    targets = [f for f in folders
               if f.get("displayName") not in keep
               and not f.get("wellKnownName")]
    run.dump("targets.json", targets)
    print(f"{len(targets)} folders to delete (keep: {sorted(keep)[:10]}…)")
    for f in targets:
        name = f.get("displayName")
        count = f.get("totalItemCount") or 0
        run.log(event="delete_folder", id=f["id"], name=name, count=count)
        if args.yes_nuke:
            try:
                graph_delete(token, f"/me/mailFolders/{f['id']}")
                print(f"  deleted  {name} ({count} msgs went to Deleted Items)")
            except Exception as e:
                print(f"  ERROR  {name}: {e}")
                run.log(event="delete_folder_error", name=name, err=str(e))
        else:
            print(f"  [dry] would delete  {name} ({count} msgs)")
    run.close()


def cmd_catchup(args):
    """Catchup queries: search messages by criteria, move to destination folder.

    Config format:
      {"catchupQueries": [{"search": "from:X", "to": "Receipts"}, ...]}
    Uses Graph $search (full-text). Limited to inbox by default; pass scope=all to widen.
    """
    token = get_token(args.profile)
    run = Run(args.profile, "catchup", dry_run=not args.yes_nuke)
    cfg = json.loads(Path(args.config).read_text())
    _, existing = _build_name_map(token)
    name_to_id = {n: f["id"] for n, f in existing.items()}

    scope_folder = "inbox" if cfg.get("scope", "inbox") == "inbox" else None

    for q in cfg.get("catchupQueries", []):
        search = q["search"]
        dst_name = q["to"]
        dst_id = name_to_id.get(dst_name)
        if not dst_id:
            print(f"  WARN: dest folder missing: {dst_name!r}")
            continue
        # Graph $search uses keyword-style queries: "from:foo@bar.com"
        base = f"/me/mailFolders/{scope_folder}/messages" if scope_folder else "/me/messages"
        params = {"$select": "id", "$top": 200, "$search": f'"{search}"'}
        # Note: $search requires no $orderby and uses POST-like headers; let's try GET first
        ids = []
        try:
            url = base
            resp = graph_get(token, url, **params)
            ids.extend(m["id"] for m in resp.get("value", []))
            while resp.get("@odata.nextLink"):
                resp = graph_get(token, resp["@odata.nextLink"])
                ids.extend(m["id"] for m in resp.get("value", []))
        except Exception as e:
            print(f"  search failed {search!r}: {e}")
            run.log(event="catchup_search_error", search=search, err=str(e))
            continue
        run.log(event="catchup_rule", search=search, dst=dst_name, count=len(ids))
        if args.yes_nuke:
            moved = _bulk_move(token, ids, dst_id, False, run)
            print(f"  moved  {moved:>4} msgs   search={search!r}  →  {dst_name}")
        else:
            print(f"  [dry] would move  {len(ids):>4} msgs   search={search!r}  →  {dst_name}")
    run.close()


def cmd_validate(args):
    cmd_snapshot(args)


# ---------- cli ----------

def main():
    p = argparse.ArgumentParser(prog="outlook_rebuild")
    p.add_argument("--profile", default="personal",
                   help="Auth profile name (token_<profile>.json). e.g. 'personal', 'work'.")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("setup", help="Write azure_config.json template").set_defaults(func=cmd_setup)
    sub.add_parser("auth", help="OAuth + identity check").set_defaults(func=cmd_auth)
    sub.add_parser("snapshot", help="Phase 0: dump folders+rules+counts").set_defaults(func=cmd_snapshot)
    sub.add_parser("inventory", help="Phase 1: snapshot + rule details").set_defaults(func=cmd_inventory)

    nr = sub.add_parser("nuke-rules", help="Phase 2: delete ALL inbox rules")
    nr.add_argument("--yes-nuke", action="store_true")
    nr.set_defaults(func=cmd_nuke_rules)

    ap = sub.add_parser("apply", help="Phase 5+6: create new folders and rules")
    ap.add_argument("config")
    ap.add_argument("--yes-nuke", action="store_true")
    ap.set_defaults(func=cmd_apply)

    rm = sub.add_parser("remap", help="Phase 3: move messages from old folders into new folders")
    rm.add_argument("config")
    rm.add_argument("--yes-nuke", action="store_true")
    rm.set_defaults(func=cmd_remap)

    nf = sub.add_parser("nuke-folders", help="Phase 4: delete leftover user folders")
    nf.add_argument("--yes-nuke", action="store_true")
    nf.add_argument("--config", help="Read folders[].name from this config to preserve")
    nf.add_argument("--keep", nargs="*", default=[], help="extra folder names to keep")
    nf.set_defaults(func=cmd_nuke_folders)

    cu = sub.add_parser("catchup", help="Phase 7: move messages matching search → destination folder")
    cu.add_argument("config")
    cu.add_argument("--yes-nuke", action="store_true")
    cu.set_defaults(func=cmd_catchup)

    sub.add_parser("validate", help="Phase 8: dump current state").set_defaults(func=cmd_validate)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
