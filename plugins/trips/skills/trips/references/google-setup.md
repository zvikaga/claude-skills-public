# Google setup for trips (once, about 15-30 minutes)

The user does the Google console steps and every sign-in themselves. Everything stays in `$GOOGLE_API_HOME` (default
`~/.config/google-api`), which other skills may share: the sign-in file `credentials.json`, one token file per permission,
and the Python environment `venv`. Never commit or share them, or use someone else's.

If `credentials.json` is already there, only step 4 is needed.

1. In https://console.cloud.google.com create a project, and enable the **Gmail API** and the **Google Drive API** in it.
2. In Google Auth Platform, set up the consent screen as **External**, in **Testing**. Under Audience → Test users, add
   every Gmail address that trips will read.
3. Create an OAuth client of type **Desktop app** and download its JSON file.
4. Install the packages, with exact versions and checksums (Python 3.10 or newer):
   ```bash
   H=${GOOGLE_API_HOME:-~/.config/google-api}
   mkdir -p "$H" && chmod 700 "$H"
   [ -d "$H/venv" ] || python3 -m venv "$H/venv"
   "$H/venv/bin/python" -m pip install -r <this skill dir>/requirements.txt
   ```
5. `mv <downloaded JSON> "$H/credentials.json" && chmod 600 "$H/credentials.json"`

## Signing in
- The first run opens Google's page in the browser, once for Gmail (read-only) and once for Drive (only files trips made).
  Tell the user it is coming, and to click **Continue** on the "unverified app" screen: the app is their own project.
- Run a command that may need sign-in in the background, so the user has time for it.
- In Testing mode Google asks again about once a week.

## Another Gmail account
Its owner completes the sign-in. If `$H/accounts.json` has `{"default": "<address>"}`, that address uses the plain token
files; any other gets its own, `token_<permission>__<address>.json`.

## If something fails
- `access_denied`: the address isn't a test user (step 2).
- `accessNotConfigured`: the API isn't enabled in the project that owns the OAuth client (step 1).
- `credentials.json` is lost: add a new secret to the client in the console, or create a new client.
