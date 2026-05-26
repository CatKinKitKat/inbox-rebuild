# outlook — inbox-rebuild

Outlook / Microsoft 365 inbox rebuild via the Microsoft Graph API.

## What this gives you

- Folder CRUD, message rules CRUD, bulk message moves via `$batch`
- Multi-account support — one Azure app, multiple `--profile` tokens
- Same destructive playbook as gmail/, adapted to folder semantics

## Setup

See [SETUP.md](SETUP.md). Short version:

1. Register a multi-tenant + personal MSA Azure app — either via the
   Portal (slow but pointy-clicky) or via the `az` CLI (fast, headless).
2. Grant `Mail.ReadWrite`, `MailboxSettings.ReadWrite`, `offline_access`.
3. Enable public client flows.
4. Copy `azure_config.example.json` → `azure_config.json`, paste client_id.
5. `python outlook_rebuild.py --profile personal auth`

## The `az` CLI fast path

If you have the Azure CLI installed and logged in (`az login`), the whole
app registration takes one shell snippet — no Portal clicks:

```sh
PERMS='[{"resourceAppId":"00000003-0000-0000-c000-000000000000","resourceAccess":[
{"id":"024d486e-b451-40bb-833d-3e66d98c5c73","type":"Scope"},
{"id":"818c620a-27a9-40bd-a6a5-d96f7d610b4b","type":"Scope"},
{"id":"7427e0e9-2fba-42fe-b0c0-848c9e6a8182","type":"Scope"},
{"id":"e1fe6dd8-ba31-4d61-89e7-88639da4683d","type":"Scope"}]}]'

az ad app create \
  --display-name "Outlook Inbox Rebuild" \
  --sign-in-audience AzureADandPersonalMicrosoftAccount \
  --public-client-redirect-uris http://localhost \
  --required-resource-accesses "$PERMS"

APP_ID=$(az ad app list --display-name "Outlook Inbox Rebuild" --query "[0].appId" -o tsv)
az ad app update --id "$APP_ID" --set isFallbackPublicClient=true
echo "Client ID: $APP_ID"
```

Paste the printed `Client ID` into `azure_config.json`.

## Multi-account

Each account gets its own profile name — tokens are cached as `token_<profile>.json`.

```sh
python outlook_rebuild.py --profile personal auth
python outlook_rebuild.py --profile work auth     # if your tenant allows it
python outlook_rebuild.py --profile other auth
```

Work tenants often block user-consent for unverified third-party apps. If you
see `access_denied`, your IT has disabled user consent. Either ask them to
grant tenant consent on your app reg, or skip that account.

## Subcommands

```sh
python outlook_rebuild.py --profile X auth          # OAuth + identity check
python outlook_rebuild.py --profile X snapshot      # phase 0
python outlook_rebuild.py --profile X inventory     # phase 1
python outlook_rebuild.py --profile X nuke-rules [--yes-nuke]                 # phase 2
python outlook_rebuild.py --profile X apply config.json [--yes-nuke]          # phase 5+6
python outlook_rebuild.py --profile X remap config.json [--yes-nuke]          # phase 3
python outlook_rebuild.py --profile X nuke-folders --config config.json [--yes-nuke]  # phase 4
python outlook_rebuild.py --profile X catchup config.json [--yes-nuke]        # phase 7
python outlook_rebuild.py --profile X validate                                # phase 8
```

Plus standalone scripts:

- `analyze.py <profile>` — sample inbox, dump senders to markdown
- `inbox_route.py <profile> [--yes-nuke]` — pattern-match inbox by sender, route to folders
- `trash_sweep.py <profile> [--yes-nuke]` — auth codes / scam patterns >180d to Deleted Items
- `dead_mail_sweep.py <profile> [--yes-nuke]` — anything in disposable folders >2y to Deleted Items

## The configs

- `azure_config.json` — `{"client_id": "...", "authority": "..."}`. From the app reg.
- `config.json` — folders to create, rules to attach, optional `remap` (old folder → new folder).
- The patterns in `inbox_route.py` are the **default ROUTES list** — edit
  the Personal and Self address lists at the top to add your own contacts.

## Recommended sequence

```sh
# read-only first
python outlook_rebuild.py --profile personal snapshot
python analyze.py personal

# nuke + rebuild
python outlook_rebuild.py --profile personal nuke-rules --yes-nuke
python outlook_rebuild.py --profile personal apply config.json --yes-nuke
python outlook_rebuild.py --profile personal remap config.json --yes-nuke
python outlook_rebuild.py --profile personal nuke-folders --config config.json --yes-nuke

# triage inbox + cleanup
python inbox_route.py personal --yes-nuke
python trash_sweep.py personal --yes-nuke
python dead_mail_sweep.py personal --yes-nuke

python outlook_rebuild.py --profile personal validate
```

## Files

- `outlook_rebuild.py` — main CLI with auth + structural ops
- `analyze.py` — sender breakdown of inbox
- `inbox_route.py` — pattern-based inbox triage
- `trash_sweep.py` — junk older than 180d → Deleted Items
- `dead_mail_sweep.py` — ancient disposables → Deleted Items
- `SETUP.md` — Azure app registration walkthrough
- `azure_config.example.json` — Azure config template
- `config.example.json` — structural config template

## Notes

- **Messages live in exactly one folder.** Unlike Gmail labels, you can't
  have a message in `Self` AND `Personal`. Pick one via rule ordering
  (lower `sequence` wins).
- **`$batch` is capped at 20 requests.** The script chunks automatically.
- **Outlook rules apply to INCOMING mail only**, not historical mail. Use
  `inbox_route.py` for one-shot historical triage. Rules handle the future.
- **Sent Items is shared with rules.** Same Gmail caveat: a `from:me` rule
  will tag every outgoing message. Always pair with a recipient condition
  (`sentToMe: true`) for self-mail detection.
