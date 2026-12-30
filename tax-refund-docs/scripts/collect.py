#!/usr/bin/env python3
"""Collect tax-refund documents from one or more Gmail mailboxes into a work folder.

Usage: collect.py --country israel --years 2024 2025 --work DIR --accounts a@example.com [b@example.com ...]
                  [--exclude-from noisy.example ...] [--keywords "extra phrase" ...]
                  [--extra-query '...'] [--dry-run]

1. Gmail search with the country's keywords, from the first day of the first tax year until
   `late_months` after the last one ends (annual documents arrive late), in every --accounts mailbox.
2. Saves attachments, or the email body when there are none, under DIR/gmail/<account>/<year>/
   (via the gmail-api skill's gmail_fetch.py).
3. Follows receipt links in link-only emails, for the services listed in the country file only, and
   saves the documents next to the email as <email>__linkN.pdf.
4. Writes DIR/text/<account>__<year>__<file>.txt for every file, DIR/img/<account>/<year>/<file>.png for files
   whose text is unusable, and DIR/inventory.json.
"""
import argparse
import base64
import html as H
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).parent))
from common import add_months, extract_text, fetch_pdf, host_in, load_country, looks_garbled, render_page, year_span  # noqa: E402

GMAIL_FETCH = Path(__file__).resolve().parents[2] / "gmail-api" / "scripts" / "gmail_fetch.py"
GOOGLE_API_HOME = Path(os.environ.get("GOOGLE_API_HOME", Path.home() / ".config" / "google-api"))
PY = str(GOOGLE_API_HOME / "venv" / "bin" / "python")


def candidate_links(raw: str, country: dict) -> list[str]:
    """Receipt links in an email. Only the services in the country file are ever opened."""
    out = []
    for u in re.findall(r"""href=["']?([^"'\s>]+)""", raw, re.I):
        u = H.unescape(u)
        if host_in(u, ["customeriomail.com"]) and "/e/c/" in u:  # customer.io wraps links in base64 JSON
            try:
                tok = u.split("/e/c/")[1].split("/")[0]
                u = json.loads(base64.urlsafe_b64decode(tok + "=" * (-len(tok) % 4)))["href"]
            except Exception:
                continue
        for r in country.get("rewrites", []):  # pages that only embed the PDF: fetch it directly
            m = re.search(r["match"], u)
            if m:
                u = re.sub(r"\{(\d)\}", lambda g: m.group(int(g[1])), r["url"])
        if any(host_in(u, [l["domain"]]) and l["path"] in urlsplit(u).path for l in country.get("links", [])) and "unsubscribe" not in u.lower():
            out.append(u)
    return list(dict.fromkeys(out))


def follow_links(gmail_dir: Path, country: dict):
    for f in sorted(gmail_dir.rglob("*.html")):
        if "__link" in f.name:
            continue
        for i, u in enumerate(candidate_links(f.read_text(encoding="utf-8", errors="ignore"), country)):
            try:
                data = fetch_pdf(u)
            except Exception as e:
                print(f"  link failed {f.name}: {e}")
                continue
            if data:
                dest = f.with_name(f"{f.stem}__link{i}.pdf")
                dest.write_bytes(data)
                print(f"  link ok  {dest.name}")
            else:
                print(f"  link not a PDF (expired or needs login): {f.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", nargs="+", required=True, help="2025, or 2024-25 where the tax year spans two years")
    ap.add_argument("--country", required=True, help="file name in countries/, e.g. israel")
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--accounts", nargs="+", required=True, help="Gmail mailboxes to search")
    ap.add_argument("--exclude-from", nargs="*", default=[], help="sender domains/addresses to skip")
    ap.add_argument("--keywords", nargs="*", default=[], help="extra search phrases")
    ap.add_argument("--extra-query", default="", help="appended to the Gmail query, e.g. a specific sender")
    ap.add_argument("--dry-run", action="store_true", help="only list matching emails")
    a = ap.parse_args()

    country = load_country(a.country)
    if country["status"] == "draft":
        print(f"!! {a.country} is a draft that nobody has used for real yet: check its rules with the user")
    spans = [year_span(y, country) for y in a.years]
    first, until = min(s[0] for s in spans), add_months(max(s[1] for s in spans), int(country["late_months"]))
    kw = " OR ".join(f'"{k}"' for k in country["keywords"] + a.keywords)
    query = f"after:{first:%Y/%m/%d} before:{until:%Y/%m/%d} ({kw}) {a.extra_query}".strip()
    gmail_dir = a.work / "gmail"
    a.work.mkdir(parents=True, exist_ok=True)
    failed = []
    for acct in a.accounts:
        print(f"=== {acct}")
        cmd = [PY, str(GMAIL_FETCH), "--account", acct, "--query", query, "--out", str(gmail_dir / acct)]
        for s in a.exclude_from:
            cmd += ["--exclude-from", s]
        if a.dry_run:
            cmd.append("--dry-run")
        if subprocess.run(cmd).returncode:
            failed.append(acct)  # e.g. consent refused or account not a test user; carry on with the rest
    if failed:
        print(f"!! Could not read: {', '.join(failed)} (add as OAuth test user, then consent as that account)")
    if a.dry_run:
        return

    follow_links(gmail_dir, country)

    text_dir, img_dir = a.work / "text", a.work / "img"
    text_dir.mkdir(parents=True, exist_ok=True)
    inv = []
    for f in sorted(p for p in gmail_dir.rglob("*") if p.is_file() and p.name != "index.csv"):
        t = extract_text(f)
        acct = f.relative_to(gmail_dir).parts[0]
        txt = text_dir / f"{acct}__{f.parent.name}__{f.name}.txt"
        txt.write_text(t, encoding="utf-8")
        bad = f.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png") and looks_garbled(t)
        img = render_page(f, img_dir / acct / f.parent.name) if bad else None
        inv.append({"account": acct, "path": str(f), "name": f.name, "size": f.stat().st_size, "text": str(txt),
                    "text_chars": len(t), "garbled": bad, "image": str(img) if img else None})
    (a.work / "inventory.json").write_text(json.dumps(inv, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Done. {len(inv)} files; {sum(i['garbled'] for i in inv)} need the rendered image. "
          f"Inventory: {a.work / 'inventory.json'}")


if __name__ == "__main__":
    main()
