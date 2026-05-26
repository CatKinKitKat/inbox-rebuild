# inbox-rebuild

**Scriptable inbox rebuilds for Gmail, Outlook, and iCloud.** Tear down a decade
of accumulated labels/folders/filters/rules, rebuild with a sane 13-folder
taxonomy, bulk-relabel the historical mess, trash the obvious junk, archive
the ancient stuff. Same playbook across all three providers so your mental
model stays consistent.

[![License: Unlicense](https://img.shields.io/badge/license-Unlicense-blue.svg)](https://unlicense.org/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue?logo=python&logoColor=white)](https://www.python.org/)

<a href="https://ko-fi.com/catkinkitkat">
  <img src="https://img.shields.io/badge/Ko--fi-Support-FFDD00?style=for-the-badge&logo=ko-fi&logoColor=black" alt="Ko-fi" />
</a>
<a href="https://www.buymeacoffee.com/catkinkitkat">
  <img src="https://img.shields.io/badge/Buy%20me%20a%20coffee-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=black" alt="Buy Me A Coffee" />
</a>

---

## Why

Your inbox is a graveyard. Twelve years of "I'll sort this later" labels,
three competing taxonomies from each time you tried to fix it, 400 sender-block
filters you forgot existed, and an Inbox with 9,000 messages where actual
human correspondence is buried under shipping notifications from 2017.

You can't search your way out. You can't drag-drop your way out. You need
to **rebuild from a blueprint**, in bulk, with dry-runs and snapshots so you
don't lose anything you cared about.

That's what this is.

## What's in the box

Three tools, one per provider. Each is a self-contained Python script with
the same phased playbook:

| Provider | Subdir | Auth | Highlights |
|---|---|---|---|
| Gmail | [`gmail/`](gmail/) | Google OAuth (your own GCP OAuth client) | Best surface — full filter/label CRUD, batchModify up to 1000 IDs |
| Outlook | [`outlook/`](outlook/) | Microsoft Graph (Azure app, `Mail.ReadWrite`) | Folder-based, rules via Graph API, supports multiple profiles for multi-account |
| iCloud | [`icloud/`](icloud/) | IMAP + app-specific password | No rules API — script handles bulk historical cleanup, you paste rules into web UI |

Each one ships with snapshots, dry-run defaults, and brutally opinionated
trash sweeps. **Nothing destructive happens without `--yes-nuke` on the command line.**

## The phased playbook

Same shape everywhere. Adapt to provider semantics (labels vs folders, etc.):

```
0. snapshot      — dump everything (folders/labels, rules/filters, counts) as JSON
1. inventory     — same as snapshot + rule details
2. nuke-rules    — delete all existing filters/rules
3. flatten       — strip old labels off messages (Gmail) OR
   remap        — move messages from old folders into new folders (Outlook/iCloud)
4. nuke-folders  — delete the now-empty old folders/labels
5. apply         — create new folders/labels + new filters/rules from config
6. catchup       — bulk-tag/move historical mail per search queries
7. inbox-route   — pattern-match the inbox by sender, route into folders
8. trash-sweep   — auth codes, scam patterns, dead-service nags >180d → Trash
9. dead-mail     — anything in disposable folders >2y → Trash
10. validate     — final state dump
```

Every command **dry-runs by default**. Add `--yes-nuke` to commit. Every run
writes a `snapshots/<ts>_<cmd>/` directory with `actions.jsonl` + before/after
JSON dumps — receipts for your receipts.

## The 13-folder taxonomy

The defaults across all three tools. Pick what you want, the rest stays empty:

| Folder | What goes there | Auto-archive? |
|---|---|---|
| Action | Things you need to do | manual (GTD) |
| Waiting | Stuff you're waiting on a reply for | manual (GTD) |
| Personal | Actual humans writing to you | no |
| Self | Mail you sent yourself (notes, drafts) | no |
| Finance | Banks, mortgage, tax authority | no |
| Receipts | Amazon, PayPal, store confirmations | yes |
| Shipping | CTT, DHL, USPS, package tracking | yes |
| Travel | Bus/flights/hotels | yes |
| Jobs | LinkedIn job alerts | yes |
| Crypto | Coinbase, exchanges (tax records) | yes |
| Newsletters | Brand marketing you opted into | yes |
| Notifications | Platform noise (YouTube/Steam/LinkedIn social) | yes |
| Read Later | Long-form, forums, GitHub digests | yes |

Six are essentially **disposable** (Notifications, Read Later, Jobs, Shipping,
Newsletters, plus Crypto-after-tax-deadline). Personal/Finance/Self stay forever.

## Quick start (Gmail)

```sh
git clone https://github.com/CatKinKitKat/inbox-rebuild
cd inbox-rebuild/gmail
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
# follow gmail/README.md to register a Google OAuth client
.venv/bin/python gmail_rebuild.py auth
.venv/bin/python gmail_rebuild.py snapshot              # phase 0
.venv/bin/python gmail_rebuild.py apply config.json     # dry
.venv/bin/python gmail_rebuild.py apply config.json --yes-nuke
```

Then read `gmail/README.md` for the full phase walkthrough. Same shape for
`outlook/` and `icloud/`.

## What you should know before you run this

- **Dry-run everything first.** I mean it. The default is dry-run for a reason.
- **Filter deletion is permanent.** Snapshots save them as JSON so you can recreate
  via API, but Gmail/Outlook UIs don't restore from those automatically.
- **"Trash" is recoverable for 30 days** (Gmail/Outlook). After that it's gone.
- **The defaults are mine.** The sender patterns are a personal-life starting
  point (lots of Portuguese services in there because that's where I live).
  Edit `*/inbox_route.py` ROUTES to match your senders. Or replace wholesale.
- **No telemetry. No accounts. No cloud.** Everything runs locally. The
  scripts only talk to the provider you're rebuilding.

## What's not here

- **No GUI.** Read terminal output, write JSON configs. If you want a GUI,
  Gmail/Outlook/iCloud all have one — that's how you got here in the first place.
- **No automated rules for iCloud.** Apple doesn't expose a rules API.
  The script handles historical cleanup and outputs a `rules.md` you paste
  into iCloud.com web UI manually (~5 min of clicking).
- **No support for Exchange / corporate tenants** that block Graph user-consent
  for unverified third-party apps. If your IT does, ask admin to grant consent
  on the app reg, or skip that account.
- **No retention guarantees, no SLA, no warranty.** This is a public-domain
  utility, run at your own risk.

## License

[Unlicense](LICENSE). Public domain. Do whatever you want with it.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). PRs welcome for new sender patterns,
new providers (ProtonMail / FastMail?), bug fixes, doc fixes.
