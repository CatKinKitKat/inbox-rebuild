# icloud — inbox-rebuild

iCloud Mail rebuild via IMAP. The annoying cousin of the three — Apple
doesn't expose a rules API, so this tool only handles historical cleanup.
You set up forward-going rules manually in the web UI after running it.

## What this gives you

- IMAP-based folder CRUD, bulk message moves, trash sweeps
- Hide My Email alias awareness (`localpart_at_<domain>_<id>@privaterelay.appleid.com`)
- Auto-generated `icloud_rules.md` shopping list of rules to paste into
  iCloud.com → Mail → Settings → Rules

## What you don't get

- **No rules API.** Apple's iCloud Mail rules are web-UI-only. ~5 min of
  clicking after the rebuild to set forward-going automation.
- **No batch ops.** IMAP is per-message under the hood. Hundreds of
  messages = fine. Tens of thousands = take a coffee break.
- **One folder per message.** Same as Outlook. No multi-label.

## Setup

See [SETUP.md](SETUP.md). Short version:

1. Generate an app-specific password at https://appleid.apple.com →
   Sign-In and Security → App-Specific Passwords. Requires 2FA on Apple ID.
2. `cp credentials.example.json credentials.json && chmod 600 credentials.json`
3. Edit with your email + the 19-char app password (`abcd-efgh-ijkl-mnop`).
4. `python icloud_rebuild.py auth` to verify.

## Subcommands

```sh
python icloud_rebuild.py auth                              # verify credentials
python icloud_rebuild.py snapshot                          # phase 0
python icloud_rebuild.py apply config.json [--yes-nuke]    # phase 5 (folders only)
python icloud_rebuild.py remap config.json [--yes-nuke]    # phase 3
python icloud_rebuild.py nuke-folders --config config.json [--yes-nuke]  # phase 4
python icloud_rebuild.py validate                          # phase 8
```

Plus standalone scripts:

- `analyze.py` — inbox sender breakdown to markdown
- `inbox_route.py [--yes-nuke]` — pattern-match inbox by sender, route to folders
- `dead_mail_sweep.py [--yes-nuke]` — disposable folders >2y → Deleted Messages

## Hide My Email gotcha

iCloud users likely have lots of `*@privaterelay.appleid.com` aliases (one
per service that uses Apple's Hide My Email). The format encodes the original
domain with underscores:

```
noreply_at_uber_com_qr9gybwmb6_5e903173@privaterelay.appleid.com
noreply_at_bambulab_com_f79v75n5pp_6e4ad635@privaterelay.appleid.com
team_at_mail_perplexity_ai_6jd7kczg49_c970e49e@privaterelay.appleid.com
```

So substring patterns need to match the encoded form. Use `uber_com` (not
`@uber.com`), `bambulab_com`, `perplexity_ai`, etc. The default ROUTES in
`inbox_route.py` already do this.

## Recommended sequence

```sh
python icloud_rebuild.py snapshot
python analyze.py                                # peek at senders

python icloud_rebuild.py apply config.json --yes-nuke     # create 13 folders
python inbox_route.py --yes-nuke                          # triage inbox
python dead_mail_sweep.py --yes-nuke                      # >2y junk

python icloud_rebuild.py validate

# Then manually:
# open iCloud.com → Mail → ⚙️ → Rules → paste from icloud_rules.md (if generated)
```

## Files

- `icloud_rebuild.py` — main CLI
- `analyze.py` — sender breakdown
- `inbox_route.py` — pattern-based routing including Hide My Email
- `dead_mail_sweep.py` — disposable folder cleanup
- `SETUP.md` — app-specific password walkthrough
- `credentials.example.json` — credential template
- `config.example.json` — folders to create

## Notes

- **`Deleted Messages`, `Sent Messages`, `Junk`** are iCloud's non-standard
  names for Trash, Sent, and Spam folders. The script knows.
- **App-specific passwords are revocable** at any time from appleid.apple.com.
  Revoke when you're done — the script can't run again without it.
- **No rules API means no auto-routing of incoming mail** from this side.
  You'll do that step in the web UI manually after the rebuild.
