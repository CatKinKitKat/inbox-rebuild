# iCloud Mail rebuild — setup

## Step 1 — Generate an app-specific password

1. Open https://appleid.apple.com → sign in.
2. **Sign-In and Security** → **App-Specific Passwords** → **+ Generate an app-specific password**.
3. Label it `icloud-rebuild` (or anything).
4. Copy the 19-char password (looks like `abcd-efgh-ijkl-mnop`). You can only see it once — if you lose it, revoke and regen.

Requires 2FA on your Apple ID. If 2FA isn't on, Apple won't give you app-specific passwords.

## Step 2 — Save credentials

```sh
cd ~/icloud-rebuild
cp credentials.example.json credentials.json
chmod 600 credentials.json
# edit credentials.json: set "email" to your full iCloud address, "password" to the app-specific password
```

## Step 3 — Verify

```sh
.venv/bin/python icloud_rebuild.py auth
```

Should print `Authorized as your@email.com — N folders`.

## Step 4 — The plan

Same as Gmail/Outlook rebuilds, but with one big caveat: **iCloud has no rule API.** I can do the historical cleanup (folders, bulk moves, trash sweeps) but the "auto-route incoming mail" rules must be created manually in iCloud web UI.

After the rebuild, I'll generate `icloud_rules.md` with the exact rules you should paste into iCloud.com → Mail → Settings → Rules.
