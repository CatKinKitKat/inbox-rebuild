# Azure app registration — one-time, ~5 min

You're the developer/owner of one Azure app; it works for both your personal Microsoft account and your work tenant because we use the multi-tenant + personal MSAs configuration.

## Step 1 — Register the app

1. Sign in at https://portal.azure.com/ with your personal Microsoft account. It's fine to register an app with a personal MSA; you don't need an Azure subscription. Use any other account only later, at sign-in time.
2. Top search → **App registrations** → **New registration**.
3. Form:
   - **Name:** `Outlook Inbox Rebuild` (anything, only you see it)
   - **Supported account types:** `Accounts in any organizational directory (Any Microsoft Entra ID tenant - Multitenant) and personal Microsoft accounts (e.g. Skype, Xbox)` — the bottom radio button.
   - **Redirect URI:** dropdown `Public client/native (mobile & desktop)` → value `http://localhost`
4. Register.
5. On the overview page, **copy the Application (client) ID** — looks like `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`.

## Step 2 — Configure API permissions

1. Left sidebar → **API permissions**.
2. The default `User.Read` is fine.
3. Click **Add a permission** → **Microsoft Graph** → **Delegated permissions** → add:
   - `Mail.ReadWrite`
   - `MailboxSettings.ReadWrite`
   - `offline_access` (under "OpenId permissions" — for refresh tokens)
4. Click the blue **Add permissions** button.

You do **not** need admin consent for these scopes on your personal account.
On the work account, you may be prompted to grant consent at sign-in. If your IT blocks user-consent, you'll need to ask admin to grant — flag this if it happens.

## Step 3 — Enable public client flows

1. Left sidebar → **Authentication**.
2. Scroll down to **Advanced settings** → **Allow public client flows** → switch to **Yes**.
3. Save.

## Step 4 — Configure this tool

1. Copy `azure_config.example.json` to `azure_config.json`.
2. Edit `client_id` to the value you copied from the overview page.

```sh
cp azure_config.example.json azure_config.json
# edit client_id
```

## Step 5 — Auth each account

```sh
.venv/bin/python outlook_rebuild.py --profile personal auth
.venv/bin/python outlook_rebuild.py --profile work auth
```

Each opens a browser, you sign in once, token is cached in `token_<profile>.json` (chmod 600).

Refresh tokens last ~90 days; after that, re-run `auth`.

## Troubleshooting

- **"Need admin approval" at work account sign-in** — your IT tenant has user-consent disabled for unverified publishers. You'll need to either ask admin to grant tenant-wide consent for the Mail.ReadWrite scope on this app, or skip the work account.
- **"AADSTS50011: redirect URI mismatch"** — the redirect URI in the Azure app must be exactly `http://localhost` (no port, no path). msal will pick a port at runtime.
- **"interaction_required"** — your refresh token expired; re-run `auth`.
