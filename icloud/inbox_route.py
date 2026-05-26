#!/usr/bin/env python3
"""Route iCloud INBOX messages into folders by sender pattern. Dry-run by default.

iCloud-specific: a lot of senders use Apple's Hide My Email relay, which mangles
the original sender into `localpart_at_<domain>_<id>@privaterelay.appleid.com`
(or `@icloud.com`). So both substrings — direct domain match AND `_at_<domain>_`
form — are checked.
"""
from __future__ import annotations
import sys
from collections import Counter, defaultdict
from icloud_rebuild import mailbox, Run

LIVE = "--yes-nuke" in sys.argv

# Each: (folder_name, exact_addresses, substring_patterns)
# Substring patterns are matched against the sender's full address (case-insensitive).
# To catch Hide My Email aliases, use both `<domain>` and `_at_<keyword>_`.
ROUTES = [
    ("Self", [
        # all your own email addresses — icloud, gmail, outlook, work, aliases, etc.
        # "you@icloud.com",
        # "you@gmail.com",
    ], []),
    ("Personal", [
        # friends + family
        # "friend1@gmail.com",
        # "mom@example.com",
    ], []),
    ("Receipts", [], [
        "amazon.", "ebay.", "paypal.com", "stripe.com",
        "aliexpress.", "swappie.com", "worten.pt",
        "uber_com", "bambulab_com", "aromafero_co_uk",
        "cults3d_com", "glp1forum_com",
        "no_reply@email.apple.com",
        "lojaonline@istore.pt",
    ]),
    ("Shipping", [], [
        "cttexpresso.pt", "ctt.pt", "inpost.pt",
        "dhl.com", "gls-portugal.com", "dpd.pt", "ups.com",
    ]),
    ("Travel", [], [
        "rne.pt", "flixbus.com", "booking.com", "thefork",
    ]),
    ("Jobs", [], [
        "jobalerts-noreply@linkedin.com",
        "jobs-listings@linkedin.com",
        "jobs-noreply@linkedin.com",
    ]),
    ("Crypto", [], [
        "coinbase.com", "blockchain.com", "coinify.com", "uphold.com",
        "etoro.com", "kalshi_com", "mail.xtb.com", "xtb_com",
    ]),
    ("Finance", [], [
        "unicre.pt", "maxfinance.pt", "revolut.com", "santander.pt",
        "communications.paypal.com", "moloni.pt",
        "at.gov.pt", "ama.pt", "mbway.pt",
    ]),
    ("Newsletters", [], [
        "eufylife_com", "eufymega_com",
        "perplexity_ai", "tria_so",
        "insideapple.apple.com", "notice@email.anthropic.com",
        "noreply@email.openai.com",
        "jimmyjoy.com", "leonardo.ai", "keychron.com", "eufylife.com",
        "wetransfer.com", "audible.es", "newsletter.continente.pt",
    ]),
    ("Notifications", [], [
        "noreply@email.apple.com",
        "appleid@id.apple.com",
        "donotreply@apple.com",
        "steampowered_com", "reddit_com", "redditmail_com",
        "redgifs_com", "ea_com", "chrono24_com",
        "epicgames_com", "x_ai",
        "ggpeps_com", "replica-watch_info",
        "vinted.", "youtube.com", "messages-noreply@linkedin.com",
        "noreply@x.ai", "noreply@tm.openai.com",
        "accountprotection.microsoft.com",
        "standvirtual.com", "beinshape", "ggpeps_com",
        "esport.com.pt",
    ]),
    ("Read Later", [], [
        "github.com", "substack.com", "openwrt.org",
        "scholaralerts-noreply@google.com", "ipbeja.pt",
    ]),
]


def matches(addr, exact, subs):
    a = (addr or "").lower()
    if a in {x.lower() for x in exact}:
        return True
    return any(s.lower() in a for s in subs)


def main():
    run = Run("inbox-route", dry_run=not LIVE)
    plan = defaultdict(list)
    unmatched = []

    with mailbox() as mb:
        mb.folder.set("INBOX")
        print("scanning INBOX…")
        msgs = list(mb.fetch(mark_seen=False, bulk=True, headers_only=True))
        print(f"got {len(msgs)} messages")

        for m in msgs:
            sender = (m.from_ or "").lower()
            matched = False
            for folder, exact, subs in ROUTES:
                if matches(sender, exact, subs):
                    plan[folder].append(m.uid)
                    matched = True
                    break
            if not matched:
                unmatched.append((m.uid, sender, (m.subject or "")[:60]))

        # plan summary
        total = sum(len(v) for v in plan.values())
        print(f"\nplanned moves: {total} / {len(msgs)}")
        for folder, ids in sorted(plan.items(), key=lambda x: -len(x[1])):
            print(f"  → {folder:<14} {len(ids):>4}")
        print(f"unmatched (stays in INBOX): {len(unmatched)}")

        if LIVE:
            existing = {f.name for f in mb.folder.list()}
            for folder, uids in plan.items():
                if folder not in existing:
                    print(f"  SKIP {folder}: folder doesn't exist (run apply first)")
                    continue
                if uids:
                    mb.move(uids, folder)
                    print(f"  moved {len(uids):>4} → {folder}")
        else:
            print("\n(dry-run; pass --yes-nuke to execute)")

    unm_counter = Counter(s for _, s, _ in unmatched)
    run.dump("unmatched_senders.json", dict(unm_counter.most_common()))
    run.dump("plan_counts.json", {k: len(v) for k, v in plan.items()})
    run.close()


if __name__ == "__main__":
    main()
