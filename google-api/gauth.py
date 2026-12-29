"""Shared OAuth helper for the skills in this repository.

Credentials and tokens live in $GOOGLE_API_HOME (default ~/.config/google-api/). One token file is kept per
scope set, so asking for a broader scope triggers a one-time browser consent
without invalidating the narrower tokens.
"""
import hashlib
import json
import os
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

CONFIG = Path(os.environ.get("GOOGLE_API_HOME", Path.home() / ".config" / "google-api"))
CREDS_FILE = CONFIG / "credentials.json"
SCOPE_PREFIX = "https://www.googleapis.com/auth/"


def default_account():
    """The account whose tokens use the plain, account-less file names ({"default": "..."} in
    accounts.json). Requests for it with an explicit account= reuse those tokens."""
    f = CONFIG / "accounts.json"
    try:
        return (json.loads(f.read_text()).get("default") or "").lower() or None
    except (OSError, ValueError):
        return None


def token_path(scopes, account=None):
    names = sorted(s.removeprefix(SCOPE_PREFIX) for s in scopes)
    if len(names) == 1:
        stem = f"token_{names[0]}"
    else:
        stem = f"token_{hashlib.sha1(' '.join(names).encode()).hexdigest()[:10]}"
    if account and account.lower() != default_account():
        stem += f"__{account.lower()}"
    return CONFIG / f"{stem}.json"


def get_service(api, version, scopes, account=None):
    """api/version e.g. ("gmail", "v1") or ("drive", "v3"); scopes as short names or full URLs.
    account: another Google account (e.g. a spouse's Gmail) gets its own token; the browser
    consent is pre-filled with it. It must be a test user of the OAuth app (see README)."""
    scopes = [s if s.startswith("https://") else SCOPE_PREFIX + s for s in scopes]
    tok = token_path(scopes, account)
    creds = Credentials.from_authorized_user_file(str(tok), scopes) if tok.exists() else None
    if not creds or not creds.valid:
        try:
            if not (creds and creds.expired and creds.refresh_token):
                raise ValueError("no refresh token")
            creds.refresh(Request())
        except Exception:
            # Testing-mode refresh tokens expire after 7 days; fall back to browser consent.
            if not CREDS_FILE.exists():
                raise SystemExit(f"Google setup missing: {CREDS_FILE} not found. "
                                 f"Follow {Path(__file__).resolve().parent / 'README.md'}")
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDS_FILE), scopes)
            extra = {"login_hint": account, "prompt": "select_account consent"} if account else {}
            creds = flow.run_local_server(port=0, **extra)
        tok.write_text(creds.to_json())
        tok.chmod(0o600)
    return build(api, version, credentials=creds)
