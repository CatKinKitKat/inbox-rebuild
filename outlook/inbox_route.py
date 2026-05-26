#!/usr/bin/env python3
"""Route inbox messages into folders based on exact rules. Dry-run by default."""
from __future__ import annotations
import json, sys, time
from collections import Counter, defaultdict
from pathlib import Path
from outlook_rebuild import get_token, graph_get, list_folders, _bulk_move, Run

PROFILE = sys.argv[1] if len(sys.argv) > 1 else "personal"
LIVE = "--yes-nuke" in sys.argv

# Move rules: each (folder_name, addresses_exact, sender_contains_substrings)
# EDIT THESE — Personal and Self lists ship empty. Service patterns are universal defaults.
ROUTES = [
    ("Personal", [
        # friends + family — add their email addresses here
        # "friend1@gmail.com",
        # "mom@example.com",
    ], []),
    ("Self", [
        # all your own email addresses — gmail, outlook, work, aliases, etc.
        # "you@gmail.com",
        # "you@outlook.com",
    ], []),
    ("Receipts", [], [
        "amazon.", "ebay.", "paypal.com", "stripe.com",
        "aliexpress.", "swappie.com", "worten.pt",
        "uber.com", "spotify.com", "udemy.com",
        "vultr.com", "bambulab.com", "pcdiga.com",
        "microsoft-noreply@microsoft.com",
    ]),
    ("Shipping", [], [
        "cttexpresso.pt", "ctt.pt", "inpost.pt",
        "dhl.com", "gls-portugal.com", "dpd.pt",
        "ups.com", "members.ebay",
    ]),
    ("Travel", [], [
        "rne.pt", "rnetickets.pt", "redeexpressos.pt",
        "flixbus.com", "booking.com",
    ]),
    ("Jobs", [
        "jobalerts-noreply@linkedin.com",
        "jobs-listings@linkedin.com",
        "jobs-noreply@linkedin.com",
    ], []),
    ("Crypto", [], [
        "coinbase.com", "blockchain.com", "coinify.com", "uphold.com",
        "etoro.com", "connect.etoro.com",
    ]),
    ("Finance", [], [
        "unicre.pt", "maxfinance.pt", "revolut.com", "santander.pt",
        "communications.paypal.com", "moloni.pt",
        "at.gov.pt", "ama.pt", "mbway.pt",
    ]),
    ("Newsletters", [], [
        "tripadvisor.com", "mailer.gab.com", "novedades@amazon.es",
        "jimmyjoy.com", "leonardo.ai", "keychron.com", "eufylife.com",
        "gl-inet.com", "wetransfer.com", "nebula.tv", "audible.es",
        "info.bkportugal.pt", "email.gog.com",
        "mailer.humblebundle.com", "newsletter.continente.pt",
    ]),
    ("Notifications", [], [
        "noreply@olx.pt", "facebookmail.com",
        "vinted.", "youtube.com", "messages-noreply@linkedin.com",
        "steampowered.com", "local-guides@google.com",
        "incogni.com", "standvirtual.com", "fixando.net",
        "gitlab.com", "mega.nz", "reddit.com",
        "accountprotection.microsoft.com",
        "azure-noreply@microsoft.com", "communication.microsoft.com",
        "lenovo.com", "medion.com",
        "trustpilot",  # both trustpilot.com and trustpilotmail.com
        "massdrop", "deezer.com",
    ]),
    ("Read Later", [], [
        "github.com", "substack.com", "openwrt.org",
        "scholaralerts-noreply@google.com", "ipbeja.pt",
        "interviewbit.com",
    ]),
]


def matches(addr: str, exact: list, substrings: list) -> bool:
    addr = (addr or "").lower()
    if addr in {a.lower() for a in exact}:
        return True
    return any(s.lower() in addr for s in substrings)


def main():
    token = get_token(PROFILE)
    folders = list_folders(token)
    name_to_id = {f["displayName"]: f["id"] for f in folders}
    inbox_id = name_to_id["Inbox"]
    run = Run(PROFILE, "inbox-route", dry_run=not LIVE)

    print("listing inbox messages…")
    msgs = []
    params = {"$top": 200, "$select": "id,from"}
    url = f"/me/mailFolders/{inbox_id}/messages"
    while url:
        resp = graph_get(token, url, **(params if "?" not in url else {}))
        msgs.extend(resp.get("value", []))
        url = resp.get("@odata.nextLink")
        params = {}
    print(f"got {len(msgs)} messages")

    # group msgs by which route matches first
    plan = defaultdict(list)
    unmatched = []
    for m in msgs:
        sender = ((m.get("from") or {}).get("emailAddress") or {}).get("address", "")
        matched = False
        for folder_name, exact, subs in ROUTES:
            if matches(sender, exact, subs):
                plan[folder_name].append(m["id"])
                matched = True
                break
        if not matched:
            unmatched.append((m["id"], sender))

    # summary
    total_planned = sum(len(v) for v in plan.values())
    print(f"\nplanned moves: {total_planned} / {len(msgs)}")
    for folder, ids in sorted(plan.items(), key=lambda x: -len(x[1])):
        print(f"  → {folder:<14} {len(ids):>4}")
    print(f"unmatched (stays in inbox): {len(unmatched)}")

    # execute
    if LIVE:
        for folder, ids in plan.items():
            dst = name_to_id.get(folder)
            if not dst:
                print(f"  SKIP {folder}: not found")
                continue
            moved = _bulk_move(token, ids, dst, False, run)
            print(f"  moved {moved:>4} → {folder}")
    else:
        print("\n(dry-run; pass --yes-nuke to execute)")

    # dump unmatched senders for review
    unm_counter = Counter(s for _, s in unmatched)
    run.dump("unmatched_senders.json", dict(unm_counter.most_common()))
    run.dump("plan_counts.json", {k: len(v) for k, v in plan.items()})
    run.close()


if __name__ == "__main__":
    main()
