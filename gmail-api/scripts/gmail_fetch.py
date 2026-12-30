#!/usr/bin/env python3
"""Search Gmail and save matching emails' attachments (or the body when there are none).

Usage:
  gmail_fetch.py --query 'after:2024/01/01 has:attachment from:foo.com' --out DIR [--dry-run]
                 [--exclude-from noisy.example --exclude-from ...] [--no-body] [--limit N]
                 [--account other@example.com]

Output: DIR/<year>/<date>_<sender>_<filename> and DIR/index.csv
(date, from, subject, attachments, saved_files, gmail_link). --dry-run writes only the index.
Read-only (gmail.readonly scope).
"""
import argparse
import base64
import csv
import re
import sys
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "google-api"))
from gauth import CONFIG, get_service  # noqa: E402

R = 8  # retries with exponential backoff; Gmail's per-user rate limit is hit quickly


def safe(name, maxlen=80):
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", name).strip("._")
    stem, dot, ext = name.rpartition(".")
    if dot and len(ext) <= 5:  # a shortened name keeps its extension
        return stem[:maxlen - len(ext) - 1] + "." + ext
    return name[:maxlen] or "file"


def unique(path, used):
    """Two emails can carry the same sender, date and file name: the second becomes name_2."""
    p, n = path, 1
    while str(p).lower() in used:
        n += 1
        p = path.with_name(f"{path.stem}_{n}{path.suffix}")
    used.add(str(p).lower())
    return p


def cell(v):
    """Text that a spreadsheet won't run as a formula."""
    return "'" + v if v[:1] in "=+-@\t\r" and v else v


def walk_parts(part):
    yield part
    for p in part.get("parts", []) or []:
        yield from walk_parts(p)


def get_data(svc, msg_id, part):
    body = part.get("body", {})
    if "data" in body:
        data = body["data"]
    elif "attachmentId" in body:
        data = svc.users().messages().attachments().get(
            userId="me", messageId=msg_id, id=body["attachmentId"]).execute(num_retries=R)["data"]
    else:
        return None
    return base64.urlsafe_b64decode(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", required=True, help="Gmail search syntax")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--exclude-from", action="append", default=[])
    ap.add_argument("--no-body", action="store_true", help="don't save body for emails without attachments")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--account", help="mailbox to read (default: the account in accounts.json); others need a one-time consent")
    a = ap.parse_args()

    query = " ".join([a.query, "-in:spam -in:trash"] + [f"-from:{s}" for s in a.exclude_from])
    svc = get_service("gmail", "v1", ["gmail.readonly"], account=a.account)
    me = svc.users().getProfile(userId="me").execute(num_retries=R)["emailAddress"]
    if a.account and me.lower() != a.account.lower():
        sys.exit(f"Signed in as {me}, not {a.account}. Delete its token in {CONFIG} and retry.")
    ids, token = [], None
    while True:
        resp = svc.users().messages().list(userId="me", q=query, pageToken=token,
                                           maxResults=500).execute(num_retries=R)
        ids += [m["id"] for m in resp.get("messages", [])]
        token = resp.get("nextPageToken")
        if not token or (a.limit and len(ids) >= a.limit):
            break
    ids = ids[:a.limit] if a.limit else ids
    print(f"Found {len(ids)} matching emails for: {query}")

    a.out.mkdir(parents=True, exist_ok=True)
    rows, used = [], set()
    for i, mid in enumerate(ids, 1):
        msg = svc.users().messages().get(userId="me", id=mid, format="full").execute(num_retries=R)
        hdr = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
        date = datetime.fromtimestamp(int(msg["internalDate"]) / 1000)
        sender_name, sender_addr = parseaddr(hdr.get("from", ""))
        sender = safe(sender_name or sender_addr.split("@")[0], 30)
        subject = hdr.get("subject", "")
        parts = list(walk_parts(msg["payload"]))
        atts = [p for p in parts if p.get("filename")]
        prefix = f"{date:%Y-%m-%d}_{sender}"
        outdir = a.out / str(date.year)
        saved = []

        if not a.dry_run:
            outdir.mkdir(exist_ok=True)
            if atts:
                for p in atts:
                    data = get_data(svc, mid, p)
                    if data:
                        f = unique(outdir / f"{prefix}_{safe(p['filename'])}", used)
                        f.write_bytes(data)
                        saved.append(f.name)
            elif not a.no_body:
                body = next((p for p in parts if p.get("mimeType") == "text/html"), None) \
                    or next((p for p in parts if p.get("mimeType") == "text/plain"), None)
                data = body and get_data(svc, mid, body)
                if data:
                    ext = "html" if body["mimeType"] == "text/html" else "txt"
                    f = unique(outdir / f"{prefix}_{safe(subject, 50)}.{ext}", used)
                    f.write_bytes(data)
                    saved.append(f.name)

        rows.append({
            "date": f"{date:%Y-%m-%d}", "from": cell(f"{sender_name} <{sender_addr}>"),
            "subject": cell(subject), "attachments": cell("; ".join(p["filename"] for p in atts)),
            "saved_files": "; ".join(saved),
            "gmail_link": f"https://mail.google.com/mail/u/0/#all/{mid}",
        })
        print(f"[{i}/{len(ids)}] {date:%Y-%m-%d} {sender_addr} | {subject[:60]}")

    fields = ["date", "from", "subject", "attachments", "saved_files", "gmail_link"]
    with open(a.out / "index.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["date"]))
    print(f"Done. Index: {a.out / 'index.csv'}")


if __name__ == "__main__":
    main()
