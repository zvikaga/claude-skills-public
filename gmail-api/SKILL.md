---
name: gmail-api
description: Gmail tasks for the user's Google account through their own Google API project and local Python — search mail, bulk-download attachments/receipts/invoices with an index, and custom work like labeling, archiving or analyzing many emails. Use when a task touches more than a handful of emails or needs the actual attachment files.
argument-hint: "<what to find or do in Gmail> | help"
---

# Gmail via the user's Google API project

## help
Argument `help`, or the user asks what this skill can do: show `references/help.md` as it is, in the user's language,
then the default account from `$GOOGLE_API_HOME/accounts.json`, or "no default account saved". Stop there: no
sign-in, no network, no changes.

Shared setup, auth helper and troubleshooting: read `../google-api/README.md` (relative to this skill) first.
If `$GOOGLE_API_HOME/README.md` (default `~/.config/google-api/README.md`) exists, read it too for this user's project details.

```bash
PY=${GOOGLE_API_HOME:-~/.config/google-api}/venv/bin/python; S=<this skill dir>/scripts
$PY $S/gmail_fetch.py --query '<gmail search>' --out DIR --dry-run       # index only
$PY $S/gmail_fetch.py --query '<gmail search>' --out DIR --exclude-from noisy.example
```
- Output: `DIR/<year>/<date>_<sender>_<file>`; emails without attachments saved as `.html` (`--no-body` to skip); `DIR/index.csv` (UTF-8 BOM, opens correctly in Excel) with date/from/subject/attachments/saved_files/gmail_link. `--limit N` for quick tests.
- Always add `-in:spam -in:trash` (the script does). Gmail search syntax: `after:2024/01/01 before:2025/01/01`, `from:`, `has:attachment`, `filename:pdf`, `"exact phrase"`, `OR`, `-from:`.
- Anything else (labels, archive, read bodies, stats): write a task script with `get_service("gmail", "v1", [scope])`.

## Scopes
- `gmail.readonly` (default).
- `gmail.modify` for labels/archive/mark read; `gmail.send` to send. **Ask the user before sending mail or bulk-modifying/trashing.**

## Gotchas
- Per-user rate limit ("Total Query Cost … per minute") trips after ~80 `messages.get` full fetches — keep `execute(num_retries=8)`.
- Broad keyword searches are noisy. Dry run → review senders + subjects → then download.
- Cleaning up downloaded files: move to `~/.Trash/<name>/`, don't `rm`.
- Gmail links (`#all/<id>`) in the index only open in the user's own mailbox.
