# gmail — inbox-rebuild

Gmail inbox rebuild via the official Gmail API.

## What this gives you

- Full filter and label CRUD (the actual mutation surface, not just read)
- `batchModify` for up to 1000 messages per call — fast bulk relabeling
- Multi-label semantics work (a message can be in `Receipts` AND `Self`)
- OAuth refresh tokens cache locally; reauth ~once a year

## Setup

### 1. Make your own Google OAuth client

Gmail won't let you do this with someone else's credentials. You need
your own Google Cloud project + OAuth client. This is free.

1. Go to https://console.cloud.google.com — sign in with the Gmail account
   you want to rebuild (or any account you're OK linking).
2. **Create a new project** (any name).
3. **APIs & Services → Library** → search "Gmail API" → **Enable**.
4. **APIs & Services → OAuth consent screen**:
   - User type: **External**
   - Fill the required fields (app name = anything, support email = you)
   - Add yourself as a **Test user**
   - Add scopes: `gmail.modify`, `gmail.labels`, `gmail.settings.basic`
5. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   - Application type: **Desktop app**
   - Download the JSON, save it to `~/.config/gcloud-oauth/gmail-client.json`
     (or anywhere, edit `CRED_PATH` in `gmail_rebuild.py` to match).
   - `chmod 600` that file.

### 2. Install

```sh
cd gmail
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

### 3. Auth (one time)

```sh
.venv/bin/python gmail_rebuild.py auth
```

Browser opens, you grant consent. Token caches in `gmail/token.json`
(chmod 600, refresh token lasts about a year of inactivity).

## Subcommands

```sh
python gmail_rebuild.py auth                           # OAuth + profile check
python gmail_rebuild.py snapshot                       # phase 0
python gmail_rebuild.py inventory                      # phase 1 (alias)
python gmail_rebuild.py nuke-filters [--yes-nuke]      # phase 2
python gmail_rebuild.py flatten --config config.json \
    [--restore-inbox] [--yes-nuke]                     # phase 3
python gmail_rebuild.py nuke-labels --config config.json [--yes-nuke]   # phase 4
python gmail_rebuild.py apply config.json [--yes-nuke] # phase 5+6
python gmail_rebuild.py catchup config.json [--yes-nuke]   # phase 7
python gmail_rebuild.py validate                       # phase 8
```

Plus `analyze.py` for sampling your inbox to discover senders worth filtering.

## The config

`config.json` defines:

- `preserveLabels` — system labels never to delete (`STARRED`, `IMPORTANT`)
- `labels[]` — new labels to create (with optional visibility settings)
- `filters[]` — new filter rules (`criteria` → `action` with `addLabelNames`)
- `catchupQueries[]` — one-time Gmail search queries to bulk-label historical mail

Start from `config.example.json`. There's no built-in default — the
"right" taxonomy is personal.

## Recommended sequence

1. `snapshot` — eyeball current state, count messages per label
2. Export filters via Gmail UI Settings → Filters → "Export" (human-readable backup)
3. `nuke-filters --yes-nuke`
4. `flatten --config config.json --restore-inbox --yes-nuke`
5. `nuke-labels --config config.json --yes-nuke`
6. `apply config.json --yes-nuke`
7. `catchup config.json` (dry) → review → `--yes-nuke`
8. `validate`
9. 7-day observation window before adding more filters

## Files

- `gmail_rebuild.py` — main CLI
- `analyze.py` — sample inbox, dump senders + sample subjects to a markdown report
- `config.example.json` — minimal config to copy and edit
- `trash_targets.example.json` — sender list for an external trash sweep script
- `requirements.txt` — Python deps (google-api-python-client + auth libs)

## Notes

- Uses `gmail.modify` scope which *cannot* permanently delete messages. The
  worst the script can do is move to Trash (auto-empties after 30 days).
- Gmail filters apply to **incoming mail and the Sent folder both** — so a
  `from:me` filter without `to:me` will tag every reply you ever send. Always
  pair "from yourself" patterns with `to:me`.
- The `$search` operator returns relevance-ranked results, not necessarily all
  matches. For bulk catchup, prefer `$filter` style queries (`from:X`) which
  are exact.
