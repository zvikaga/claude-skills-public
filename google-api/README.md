# Google API core

Shared by the skills in this repository, which find it as a sibling directory: keep them together. This directory is not a skill itself.

- `gauth.py` - `get_service(api, version, scopes, account=None)`; refreshes tokens or opens a browser consent.
- `requirements.txt` - Python dependencies of the skills that have no `requirements.txt` of their own.
- `accounts.example.json` - template for the optional `accounts.json`.

Private files live outside the repo, in `$GOOGLE_API_HOME` (default `~/.config/google-api`):
`credentials.json` (OAuth client), `token_<scope>.json` (one per scope set), `accounts.json`
(optional), `venv/`, and an optional `README.md` with notes on the user's own project.
Never commit them.

## Setup
1. Create a Google Cloud project and enable the APIs you need:
   `gcloud services enable gmail.googleapis.com drive.googleapis.com --project=<project>`
2. In Google Auth Platform, configure the consent screen (External, Testing) and add your
   address under Audience → Test users.
3. Create an OAuth client of type **Desktop app** and download its JSON.
4. Install (Python 3.10+):
```bash
H=${GOOGLE_API_HOME:-~/.config/google-api}
mkdir -p "$H" && chmod 700 "$H"
python3 -m venv "$H/venv"
"$H/venv/bin/pip" install -r <requirements file>
mv <downloaded client JSON> "$H/credentials.json" && chmod 600 "$H/credentials.json"
```
   `<requirements file>`: the skill's own `requirements.txt` if it has one (trips does, with exact versions and
   checksums), otherwise the one in this directory.
5. Optional, only with several Google accounts: `cp -n <this dir>/accounts.example.json "$H/accounts.json"` and edit it.

## Using it in a new script
```python
import sys
sys.path.insert(0, "<absolute path of this dir>")
from gauth import get_service
svc = get_service("gmail", "v1", ["gmail.readonly"])   # or ("drive", "v3", ["drive.file"])
# always .execute(num_retries=8) - backoff on rate limits
```
Run with `$GOOGLE_API_HOME/venv/bin/python`.

## Scopes & consent
- Default to the narrowest scope. A broader one creates another token and opens a browser consent:
  tell the user a sign-in is coming and to click **Continue** on the "unverified app" screen.
- Run anything that may need consent in the background so the user can sign in; log to a file.

## Other Google accounts
- `accounts.json` (`{"default": "<address>"}`) names the account the plain token files belong to.
- `account="<other address>"` uses `token_<scope>__<account>.json`.
- In Testing mode each account must be a test user, otherwise sign-in fails with `access_denied`.
  The browser consent must be completed by that account's owner.

## Troubleshooting
- `accessNotConfigured`: the API isn't enabled in the project that owns the OAuth client.
- Testing-mode refresh tokens expire after 7 days; `gauth` falls back to browser consent.
- Lost `credentials.json`: add a new secret to the client in the console, or create a new client.
