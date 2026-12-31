"""No network, no browser. Run: python3 google-api/tests/test_gauth.py
GAUTH_MODULE=skills_gauth tests the installed package instead of gauth.py."""
import importlib
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HOME = Path(tempfile.mkdtemp())
os.environ["GOOGLE_API_HOME"] = str(HOME)
NAME = os.environ.get("GAUTH_MODULE", "gauth")
if NAME == "gauth":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
G = importlib.import_module(NAME)
GMAIL = ["gmail.readonly"]


def token(hours, refresh="r"):
    d = {"token": "t", "client_id": "c", "client_secret": "s",
         "expiry": (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    G.token_path(GMAIL).write_text(json.dumps(d | {"refresh_token": refresh}))


class Test(unittest.TestCase):
    def setUp(self):
        for f in HOME.iterdir():
            f.unlink()
        self.flow = mock.patch.object(G, "InstalledAppFlow").start()
        self.build = mock.patch.object(G, "build").start()
        self.signin = self.flow.from_client_secrets_file.return_value.run_local_server
        self.signin.return_value.to_json.return_value = '{"new": 1}'
        self.addCleanup(mock.patch.stopall)

    def test_token_names(self):
        self.assertEqual(G.token_path(GMAIL).name, "token_gmail.readonly.json")
        self.assertEqual(G.token_path([G.SCOPE_PREFIX + GMAIL[0]]), G.token_path(GMAIL))
        self.assertEqual(G.token_path(["a", "b"]), G.token_path(["b", "a"]))
        self.assertNotEqual(G.token_path(["a", "b"]), G.token_path(["a"]))

    def test_accounts(self):
        self.assertIsNone(G.default_account())
        (HOME / "accounts.json").write_text('{"default": "Me@example.com"}')
        self.assertEqual(G.token_path(GMAIL, "me@example.com"), G.token_path(GMAIL))
        self.assertEqual(G.token_path(GMAIL, "You@example.com").name, "token_gmail.readonly__you@example.com.json")

    def test_valid_token_needs_no_browser(self):
        token(1)
        G.get_service("gmail", "v1", GMAIL)
        self.assertEqual(self.build.call_args.kwargs["credentials"].token, "t")
        self.flow.from_client_secrets_file.assert_not_called()

    def test_expired_token_is_refreshed(self):
        token(-1)

        def refresh(creds, _):
            creds.token = "fresh"
        with mock.patch.object(G.Credentials, "refresh", refresh):
            G.get_service("gmail", "v1", GMAIL)
        self.assertEqual(json.loads(G.token_path(GMAIL).read_text())["token"], "fresh")
        self.flow.from_client_secrets_file.assert_not_called()

    def test_dead_refresh_token_asks_for_sign_in(self):
        token(-1)
        G.CREDS_FILE.write_text("{}")
        with mock.patch.object(G.Credentials, "refresh", side_effect=ValueError):
            G.get_service("gmail", "v1", GMAIL, account="you@example.com")
            G.get_service("gmail", "v1", GMAIL)
        self.assertEqual(self.signin.call_count, 2)
        self.assertEqual(self.signin.call_args_list[0].kwargs["login_hint"], "you@example.com")
        self.assertEqual(G.token_path(GMAIL).stat().st_mode & 0o777, 0o600)

    def test_missing_setup_points_to_the_guide(self):
        with self.assertRaises(SystemExit) as e:
            G.get_service("gmail", "v1", GMAIL)
        guide = Path(str(e.exception).split("Follow ")[1])
        self.assertIn("## Setup", guide.read_text())


if __name__ == "__main__":
    unittest.main()
