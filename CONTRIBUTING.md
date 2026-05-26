# Contributing

## Quickstart

```sh
git clone https://github.com/CatKinKitKat/inbox-rebuild
cd inbox-rebuild
# pick a subdir
cd gmail   # or outlook, or icloud
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## What kinds of PRs are welcome

1. **New sender patterns** — if you see a service everyone uses (Netflix
   receipts, Klarna, Wise, Doordash, …) that isn't covered in the default
   ROUTES, send a PR. Keep it to services with broad audiences, not your
   local credit union.

2. **New providers** — ProtonMail (Bridge / IMAP), FastMail (JMAP),
   Tutanota… same playbook, new file. The architecture is intentionally
   self-contained per provider; copy `icloud/` as a starting point and adapt.

3. **Bug fixes** — pattern bugs (especially edge cases like Hide My Email
   aliases, BIMI-modified senders, etc.), Python compat, doc errors.

4. **Doc fixes** — typos, missing setup steps, broken example commands.

## What kinds of PRs are NOT welcome

- Defaults that only make sense in one country / language / niche. Edit
  your own config, that's what it's there for.
- "Make it a SaaS." No.
- Adding telemetry / "anonymous usage" / phone-home anything.
- New providers without a working dry-run snapshot of your own (otherwise
  it can't be reviewed sanely).

## Style

- **No comments narrating obvious code.** Naming carries weight.
  Only comment where the *why* isn't obvious (workaround, non-obvious
  constraint, surprising behavior).
- **Dry-run by default for any mutating command.** Always.
- **Snapshot before any destructive op.** Always.
- **No secrets in code.** Configs go in `*.example.json`, real configs
  are gitignored.
- **No third-party deps you can replace with stdlib.** Justify additions
  in the PR.

## Testing

There's no automated test suite — this software talks to live providers'
production mailboxes. Test plan for any PR touching script behavior:

1. Dry-run the affected command on your own inbox
2. Paste the dry-run output (with PII scrubbed) into the PR
3. If it's destructive, also test live and confirm the snapshot looks right

## PII / secrets

**Never commit:** real email addresses, tokens, message subjects,
client_secret values, app passwords. The `.gitignore` excludes the
usual offenders but check `git status` before pushing.

If you accidentally commit secrets, **rotate them immediately** — don't
just rewrite history.

## Branches

- `main` — always works. PRs target this.
- Feature branches — name however, just keep them short-lived.

## License

By contributing, you agree your contribution is dedicated to the public
domain (Unlicense). Same terms as the rest of the repo.
