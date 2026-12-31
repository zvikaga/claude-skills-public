#!/usr/bin/env python3
"""Trip itinerary, expenses and change history built from booking emails in one or more Gmail
mailboxes. Only new emails are processed each run; state is synced to a Drive folder.

Commands (run with $GOOGLE_API_HOME/venv/bin/python):
  init     --account A [--account B] [--currency USD] [--since YYYY-MM-DD] [--folder-id ID]
  fetch    [--limit N] [--account A]   pull state from Drive, save new travel emails to pending/
  known                                 list known bookings (key | dates | title) to reuse keys
  ingest                                merge pending/*.json extractions, rebuild, push to Drive
  rebuild  [--offline]                  rebuild bookings/changes/page from extracted.json only
  pull | push | status
  add-items FILE                        copy items saved on the page into config.json
  add-plan FILE                         add/replace researched stops (from an itinerary image or text)
  page-doc                              out/index.html: the page as a whole HTML document, for publish_files
  pages                                 write every page to publish (the Trip Book + one per upcoming trip)
                                        and print the list as JSON: kind, title, file, url
  share TRIP [--with codes,prices,notes] [--url URL]
                                        settings of one trip's page: extra details, its address
  demo                                  build a sample Trip Book from made-up bookings: no sign-in, no network,
                                        kept apart from the real data (<data dir>-demo)
  listener [--account A]                write the Apps Script for each mailbox to out/

Data dir: $TRIPS_HOME (default ~/Library/Application Support/trips).
  synced to Drive:  config.json, state.json, extracted.json (+ derived bookings.json,
                    changes.json, itinerary.html)
  local only:       sync.json, pending/, out/
"""
import argparse
import base64
import html
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta
from email.utils import parseaddr
from html.parser import HTMLParser
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
HOME = Path(os.environ.get("TRIPS_HOME", Path.home() / "Library" / "Application Support" / "trips"))
PENDING, OUT = HOME / "pending", HOME / "out"
SYNCED = ["config.json", "state.json", "extracted.json"]
DERIVED = ["bookings.json", "changes.json", "itinerary.html"]
R = 8  # API retries with backoff
TYPES = {"flight", "hotel", "apartment", "camping", "car", "train", "bus", "ferry", "transfer", "activity",
         "insurance", "esim", "parking", "other"}
ANCHORS = {"flight", "hotel", "apartment", "camping", "car", "train", "bus", "ferry", "transfer", "activity"}
STAYS = {"hotel", "apartment", "camping"}
KINDS = {"booking", "change", "cancellation", "receipt", "reminder", "irrelevant"}
MAX_TEXT = 60000


# ---------- files ----------
def rj(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def wj(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False), encoding="utf-8")
    tmp.replace(path)


def load_config():
    cfg = rj(HOME / "config.json", None)
    if cfg is None:
        sys.exit(f"No config. Run: trips.py init --account <gmail address>  (data dir {HOME})")
    base = rj(SKILL / "config.example.json", {})
    for k, v in base.items():
        cfg.setdefault(k, v)
    for k, v in base.get("listener", {}).items():
        cfg["listener"].setdefault(k, v)
    return cfg


def load_state():
    st = rj(HOME / "state.json", {})
    st.setdefault("processed", {})
    st.setdefault("fx", {})
    return st


# ---------- Google ----------
def gsvc(api, ver, scopes, account=None):
    try:
        from skills_gauth import get_service
    except ModuleNotFoundError as e:
        sys.exit(f"Missing Python package {e.name}. Run: {sys.executable} -m pip install -r '{SKILL / 'requirements.txt'}'")
    return get_service(api, ver, scopes, account=account)


def drive():
    return gsvc("drive", "v3", ["drive.file"])


def remote_files(svc, folder):
    res = svc.files().list(q=f"'{folder}' in parents and trashed=false", spaces="drive",
                           fields="files(id,name,modifiedTime)", pageSize=100,
                           supportsAllDrives=True, includeItemsFromAllDrives=True).execute(num_retries=R)
    return {f["name"]: f for f in res.get("files", [])}


def pull(force=False, quiet=False):
    cfg = rj(HOME / "config.json", {})
    folder = cfg.get("drive_folder_id")
    if not folder:
        return
    from googleapiclient.http import MediaIoBaseDownload
    svc, sync = drive(), rj(HOME / "sync.json", {"files": {}})
    rf = remote_files(svc, folder)
    for name in SYNCED:
        r = rf.get(name)
        if not r:
            continue
        known = sync["files"].get(name, {})
        if r["modifiedTime"] == known.get("modifiedTime") and not force:
            continue
        local = HOME / name
        buf = io.BytesIO()
        dl = MediaIoBaseDownload(buf, svc.files().get_media(fileId=r["id"]))
        done = False
        while not done:
            _, done = dl.next_chunk(num_retries=R)
        same = local.exists() and local.read_bytes() == buf.getvalue()  # e.g. a push that was cut short
        if (not same and not force and local.exists() and known
                and local.stat().st_mtime > sync.get("synced_at", 0) + 2):
            sys.exit(f"Conflict: {name} changed both here and on Drive since the last sync. "
                     f"Run `push` to keep this copy or `pull --force` to take Drive's.")
        if not same:
            local.write_bytes(buf.getvalue())
        sync["files"][name] = {"id": r["id"], "modifiedTime": r["modifiedTime"]}
        if not quiet:
            print(f"pulled {name} from Drive")
    sync["synced_at"] = time.time()
    wj(HOME / "sync.json", sync)


def push():
    cfg = load_config()
    from googleapiclient.http import MediaIoBaseUpload
    svc, sync = drive(), rj(HOME / "sync.json", {"files": {}})
    folder = cfg.get("drive_folder_id")
    if not folder:
        folder = svc.files().create(body={"name": "Trips data", "mimeType": "application/vnd.google-apps.folder"},
                                    fields="id").execute(num_retries=R)["id"]
        cfg["drive_folder_id"] = folder
        wj(HOME / "config.json", cfg)
        print(f"created Drive folder 'Trips data': https://drive.google.com/drive/folders/{folder}")
    rf = remote_files(svc, folder)
    for name in SYNCED + DERIVED:
        p = HOME / name
        if not p.exists():
            continue
        mime = "text/html" if name.endswith(".html") else "application/json"
        media = MediaIoBaseUpload(io.BytesIO(p.read_bytes()), mimetype=mime, resumable=False)
        fid = (rf.get(name) or {}).get("id")
        if fid:
            f = svc.files().update(fileId=fid, media_body=media, fields="id,modifiedTime",
                                   supportsAllDrives=True).execute(num_retries=R)
        else:
            f = svc.files().create(body={"name": name, "parents": [folder]}, media_body=media,
                                   fields="id,modifiedTime", supportsAllDrives=True).execute(num_retries=R)
        sync["files"][name] = {"id": f["id"], "modifiedTime": f["modifiedTime"]}
    sync["synced_at"] = time.time() + 3  # local files written before this point count as synced
    wj(HOME / "sync.json", sync)
    print(f"pushed to Drive: https://drive.google.com/drive/folders/{folder}")


# ---------- Gmail ----------
def travel_query(cfg):
    parts = [f"from:{d}" for d in cfg["senders"]] + [f'subject:"{k}"' for k in cfg["subject_keywords"]]
    return "(" + " OR ".join(parts) + ")"


def gmail_query(cfg):
    since = (cfg.get("since") or str(date.today() - timedelta(days=365))).replace("-", "/")
    label = cfg.get("label") or "Trips"
    return (f'(label:"{label}" OR ({travel_query(cfg)} {cfg.get("exclude", "")})) '
            f"after:{since} -in:spam -in:trash -in:drafts")


BLOCK = {"p", "div", "br", "tr", "li", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6",
         "section", "header", "footer", "article", "hr", "center"}
LINK_RE = re.compile(r"manage|view|my booking|my trip|check.?in|itinerary|reservation|"
                     r"הזמנ|צ'ק|ניהול", re.I)


class HtmlText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.ld, self.lds = [], 0, None, []
        self.href, self.atext, self.links = None, [], []

    def handle_starttag(self, tag, attrs):
        at = dict(attrs)
        if tag == "script" and (at.get("type") or "").lower() == "application/ld+json":
            self.ld = []
            return
        if tag in ("style", "script", "title"):
            self.skip += 1
            return
        if tag in BLOCK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        if tag == "a":
            self.href, self.atext = at.get("href"), []

    def handle_endtag(self, tag):
        if tag == "script" and self.ld is not None:
            self.lds.append("".join(self.ld).strip())
            self.ld = None
            return
        if tag in ("style", "script", "title"):
            self.skip = max(0, self.skip - 1)
            return
        if tag in BLOCK:
            self.out.append("\n")
        if tag == "a" and self.href:
            t = " ".join("".join(self.atext).split())
            if t and LINK_RE.search(t) and self.href.startswith("http") and len(self.links) < 8:
                self.links.append(f"{t}: {self.href}")
            self.href = None

    def handle_data(self, d):
        if self.ld is not None:
            self.ld.append(d)
        elif not self.skip:
            self.out.append(d)
            if self.href is not None:
                self.atext.append(d)


def clean_text(s):
    lines, prev = [], None
    for ln in s.replace("\r", "").split("\n"):
        ln = re.sub(r"[ \t ​‌‍‎‏]+", " ", ln).strip(" |")
        ln = re.sub(r"(\s*\|\s*)+", " | ", ln).strip()
        if ln == prev or (not ln and not prev):
            continue
        lines.append(ln)
        prev = ln
    return "\n".join(lines).strip()


def walk(part):
    yield part
    for p in part.get("parts", []) or []:
        yield from walk(p)


def part_data(svc, mid, part):
    body = part.get("body", {})
    if "data" in body:
        data = body["data"]
    elif "attachmentId" in body:
        data = svc.users().messages().attachments().get(
            userId="me", messageId=mid, id=body["attachmentId"]).execute(num_retries=R)["data"]
    else:
        return b""
    return base64.urlsafe_b64decode(data)


def decode(b, part):
    m = re.search(r'charset="?([\w-]+)', json.dumps(part.get("headers", [])), re.I)
    for enc in ([m.group(1)] if m else []) + ["utf-8", "windows-1255", "latin-1"]:
        try:
            return b.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return b.decode("utf-8", "replace")


def pdf_text(data):
    try:
        from pypdf import PdfReader
        rd = PdfReader(io.BytesIO(data))
        return "\n".join((p.extract_text() or "") for p in rd.pages[:10])
    except Exception as e:  # noqa: BLE001 - a broken PDF must not stop the run
        return f"[could not read PDF: {e}]"


def email_to_text(svc, mid, msg):
    parts = list(walk(msg["payload"]))
    htmlp = next((p for p in parts if p.get("mimeType") == "text/html" and not p.get("filename")), None)
    plain = next((p for p in parts if p.get("mimeType") == "text/plain" and not p.get("filename")), None)
    sections, links, lds = [], [], []
    if htmlp:
        hp = HtmlText()
        hp.feed(decode(part_data(svc, mid, htmlp), htmlp))
        sections.append(clean_text("".join(hp.out)))
        links, lds = hp.links, [x for x in hp.lds if x]
    elif plain:
        sections.append(clean_text(decode(part_data(svc, mid, plain), plain)))
    atts = []
    for p in parts:
        fn = p.get("filename")
        if not fn:
            continue
        atts.append(fn)
        mt = p.get("mimeType", "")
        if mt == "application/pdf" or fn.lower().endswith(".pdf"):
            sections.append(f"=== Attachment {fn} (PDF text) ===\n" + clean_text(pdf_text(part_data(svc, mid, p))))
        elif mt == "text/calendar" or fn.lower().endswith(".ics"):
            sections.append(f"=== Attachment {fn} (calendar) ===\n" + decode(part_data(svc, mid, p), p))
    if lds:
        sections.append("=== Structured data (JSON-LD) ===\n" + "\n".join(lds))
    if links:
        sections.append("=== Links ===\n" + "\n".join(links))
    text = "\n\n".join(s for s in sections if s)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + f"\n[... truncated, {len(text) - MAX_TEXT} more characters]"
    return text, atts


def pending_name(acct, mid):
    return f"{acct}__{mid}"


def cmd_fetch(a):
    pull()
    cfg, st = load_config(), load_state()
    accounts = [a.account] if a.account else cfg["accounts"]
    if not accounts:
        sys.exit("No accounts in config. Add with: trips.py init --account <address>")
    PENDING.mkdir(parents=True, exist_ok=True)
    q = gmail_query(cfg)
    total = 0
    for acct in accounts:
        svc = gsvc("gmail", "v1", ["gmail.readonly"], account=acct)
        me = svc.users().getProfile(userId="me").execute(num_retries=R)["emailAddress"]
        if me.lower() != acct.lower():
            sys.exit(f"Signed in as {me}, not {acct}: delete that token in ~/.config/google-api and retry.")
        ids, tok = [], None
        while True:
            resp = svc.users().messages().list(userId="me", q=q, pageToken=tok, maxResults=500).execute(num_retries=R)
            ids += [m["id"] for m in resp.get("messages", [])]
            tok = resp.get("nextPageToken")
            if not tok:
                break
        done = st["processed"].get(acct, {})
        new = [i for i in ids if i not in done and not (PENDING / (pending_name(acct, i) + ".txt")).exists()]
        new.reverse()  # oldest first
        if a.limit:
            new = new[:a.limit]
        print(f"{acct}: {len(ids)} travel emails since {cfg.get('since')}, {len(done)} done, {len(new)} new")
        for i, mid in enumerate(new, 1):
            msg = svc.users().messages().get(userId="me", id=mid, format="full").execute(num_retries=R)
            hdr = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
            when = datetime.fromtimestamp(int(msg["internalDate"]) / 1000)
            text, atts = email_to_text(svc, mid, msg)
            meta = {"account": acct, "id": mid, "date": when.isoformat(timespec="minutes"),
                    "from": hdr.get("from", ""), "subject": hdr.get("subject", ""),
                    "attachments": atts,
                    "link": f"https://mail.google.com/mail/?authuser={acct}#all/{mid}"}
            head = "\n".join(f"{k}: {v}" for k, v in meta.items() if k != "attachments")
            (PENDING / (pending_name(acct, mid) + ".txt")).write_text(
                f"{head}\nattachments: {', '.join(atts) or '-'}\n\n{text}\n", encoding="utf-8")
            wj(PENDING / (pending_name(acct, mid) + ".meta.json"), meta)
            print(f"  [{i}/{len(new)}] {when:%Y-%m-%d} {parseaddr(meta['from'])[1]} | {meta['subject'][:70]}")
        total += len(new)
    waiting = [p.name for p in PENDING.glob("*.txt") if not (PENDING / (p.name[:-4] + ".json")).exists()]
    print(f"\n{total} fetched now; {len(waiting)} pending extraction in {PENDING}")


# ---------- merge ----------
def slug(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", s)


def booking_key(b):
    if b.get("key"):
        return b["key"]
    conf = re.sub(r"\s+", "", str(b.get("confirmation") or "")).upper()
    prov = slug(b.get("provider")) or "unknown"
    if conf:
        return f"{prov}:{conf}"
    ident = slug(b.get("title")) + ":" + str(b.get("start") or "")[:10]
    return f"{prov}:{ident}"


def d10(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def prune(v):
    if isinstance(v, dict):
        v = {k: prune(x) for k, x in v.items()}
        return {k: x for k, x in v.items() if x not in (None, "", [], {})}
    if isinstance(v, list):
        return [prune(x) for x in v if x not in (None, "", [], {})]
    return v


def fill_span(b):
    segs = b.get("segments") or []
    if segs:
        b.setdefault("start", segs[0].get("depart"))
        b.setdefault("end", segs[-1].get("arrive") or segs[-1].get("depart"))


def place(loc):
    if not isinstance(loc, dict):
        return str(loc or "")
    return ", ".join(x for x in (loc.get("name"), loc.get("city")) if x)


def same_place(a, b):
    """Same venue written longer or shorter ("Hotel X - All Suites" vs "Hotel X")."""
    name = lambda v: v.get("name") or place(v) if isinstance(v, dict) else str(v or "")  # noqa: E731
    x, y = slug(name(a)), slug(name(b))
    return bool(x and y) and (x in y or y in x)


def fmt_seg(s):
    return f"{s.get('flight_no', '')} {s.get('from', '')}→{s.get('to', '')} {str(s.get('depart', '')).replace('T', ' ')}".strip()


def diff(old, new):
    out = []
    labels = {"start": "Start", "end": "End", "status": "Status", "title": "Name"}
    for f in ("status", "start", "end", "title"):
        if f in ("start", "end") and "segments" in new:
            continue  # flight times are reported per segment below
        if f in new and new[f] != old.get(f) and old.get(f):
            out.append(f"{labels[f]}: {str(old.get(f)).replace('T', ' ')} → {str(new[f]).replace('T', ' ')}")
    for f, lab in (("location", "Place"), ("end_location", "Drop-off/arrival")):
        if f in new and old.get(f) and place(new[f]) and not same_place(old[f], new[f]):
            out.append(f"{lab}: {place(old[f])} → {place(new[f])}")
    if "segments" in new and old.get("segments") and new["segments"] != old["segments"]:
        a, b = old["segments"], new["segments"]
        if len(a) != len(b):
            out.append(f"Flights: {'; '.join(map(fmt_seg, a))} → {'; '.join(map(fmt_seg, b))}")
        else:
            for x, y in zip(a, b):
                for k in ("flight_no", "from", "to", "depart", "arrive", "terminal"):
                    if y.get(k) and x.get(k) and y[k] != x[k]:
                        out.append(f"{y.get('flight_no') or x.get('flight_no', '')} {k.replace('_', ' ')}: "
                                   f"{str(x[k]).replace('T', ' ')} → {str(y[k]).replace('T', ' ')}")
    po, pn = old.get("price") or {}, new.get("price") or {}
    for k in ("total", "paid", "due"):
        if k in pn and po.get(k) is not None and pn[k] != po[k]:
            out.append(f"Price {k}: {po[k]} → {pn[k]} {pn.get('currency') or po.get('currency', '')}")
    return out


def match_existing(bookings, item):
    """An email without a confirmation (boarding pass, check-in notice) joins the booking that has
    the same flight number and date, or the same provider and start date."""
    if item.get("key") or item.get("confirmation"):
        return None
    for s in item.get("segments") or []:
        for k, b in bookings.items():
            for t in b.get("segments") or []:
                if (s.get("flight_no") and slug(s["flight_no"]) == slug(t.get("flight_no"))
                        and str(s.get("depart", ""))[:10] == str(t.get("depart", ""))[:10]):
                    return k
    if item.get("start"):
        for k, b in bookings.items():
            if slug(b.get("provider")) == slug(item.get("provider")) and str(b.get("start", ""))[:10] == str(item["start"])[:10]:
                return k
    return None


def per_traveler_price(b, item):
    """Airlines send one email per passenger, each with that passenger's fare: a flight email naming a
    single traveler adds its price as that traveler's part; the booking price is the sum of parts."""
    p, trav = item.get("price"), item.get("travelers") or []
    if item.get("type") != "flight" or not p or len(trav) != 1 or p.get("total") is None:
        return item
    parts = dict((b or {}).get("price_parts") or {})
    parts[slug(trav[0])] = p
    item = dict(item)
    item["price_parts"] = parts
    tot = {"currency": p.get("currency")}
    for f in ("total", "paid", "due", "home_amount"):
        vals = [x.get(f) for x in parts.values() if x.get(f) is not None]
        if vals:
            tot[f] = round(sum(vals), 2)
    item["price"] = tot
    return item


def merge_segments(old, new, kind):
    """A full itinerary (booking/change listing at least as many flights) replaces the old one; a
    partial one (boarding pass, single-flight notice) updates the matching flights by number."""
    old = [dict(x) for x in old or []]
    if not old or (kind in ("booking", "change") and len(new) >= len(old)):
        return new
    for sg in new:
        m = next((o for o in old if sg.get("flight_no") and slug(o.get("flight_no")) == slug(sg["flight_no"])), None)
        if m:
            m.update(sg)
        else:
            old.append(sg)
    old.sort(key=lambda x: str(x.get("depart", "")))
    return old


def collapse(changes):
    """One provider notice per passenger -> one history entry: changes to the same booking within two
    days merge, keeping the first old value and the last new value of each field."""
    out = []
    for c in changes:
        p = next((x for x in reversed(out[-8:]) if x["key"] == c["key"]), None)
        if (p and p["kind"] == c["kind"] == "changed"
                and c["date"][:10] <= str(d10(p["date"]) + timedelta(days=2))):
            fields = {}
            for line in p["details"] + c["details"]:
                lab, _, rest = line.partition(": ")
                old_v, _, new_v = rest.partition(" → ")
                fields[lab] = (fields[lab][0], new_v) if lab in fields else (old_v, new_v)
            p["details"] = [f"{k}: {a} → {b}" for k, (a, b) in fields.items() if a != b]
            continue
        out.append(c)
    return [c for c in out if c["kind"] != "changed" or c["details"]]


def replay(extracted):
    bookings, changes = {}, []
    recs = sorted(extracted.values(), key=lambda r: r.get("date", ""))
    for rec in recs:
        if rec.get("kind") == "irrelevant":
            continue
        src = {"date": rec["date"], "subject": rec.get("subject", ""), "link": rec.get("link", ""),
               "account": rec.get("account", "")}
        for raw in rec.get("bookings") or []:
            item = prune(dict(raw))
            fill_span(item)
            k = match_existing(bookings, item) or booking_key(item)
            item.pop("key", None)
            item = per_traveler_price(bookings.get(k), item)
            if k not in bookings:
                b = {"key": k, "status": "confirmed", **item, "booked_on": rec["date"][:10], "sources": [src]}
                bookings[k] = b
                kind = "cancelled" if b.get("status") == "cancelled" else "booked"
                changes.append({"date": rec["date"], "key": k, "kind": kind, "source": src,
                                "title": b.get("title") or b.get("provider", ""), "details": []})
                continue
            b = bookings[k]
            nb = json.loads(json.dumps(b))
            for f, v in item.items():
                if f == "price" and "price_parts" in item:
                    nb["price"] = v
                elif f == "price":
                    nb["price"] = {**(nb.get("price") or {}), **v}
                elif f == "travelers":  # airlines send one email per passenger for the same PNR
                    nb[f] = list(dict.fromkeys((nb.get(f) or []) + list(v)))
                elif f == "segments":
                    nb[f] = merge_segments(nb.get(f), v, rec.get("kind"))
                elif f in ("start", "end") and item.get("segments") and b.get("segments"):
                    continue  # derived from the merged segments below
                elif f in ("start", "end") and str(nb.get(f) or "").startswith(str(v)):
                    continue  # a date-only mention doesn't erase a known time
                elif f in ("location", "end_location") and same_place(nb.get(f), v):
                    nb[f] = {**(nb.get(f) or {}), **{a: x for a, x in v.items() if a != "name"}} if isinstance(v, dict) else nb.get(f)
                else:
                    nb[f] = v
            if nb.get("segments") and item.get("segments"):
                nb["start"] = nb["segments"][0].get("depart") or nb.get("start")
                nb["end"] = nb["segments"][-1].get("arrive") or nb["segments"][-1].get("depart") or nb.get("end")
            d = diff(b, nb)
            if "price_parts" in item and len(item["price_parts"]) > len(b.get("price_parts") or {}):
                d = [x for x in d if not x.startswith("Price")]  # another passenger's fare, not a change
            nb["sources"] = b["sources"] + [src]
            bookings[k] = nb
            if d:
                kind = "cancelled" if item.get("status") == "cancelled" and len(d) <= 2 else "changed"
                changes.append({"date": rec["date"], "key": k, "kind": kind, "source": src,
                                "title": nb.get("title") or nb.get("provider", ""), "details": d})
    return bookings, collapse(changes)


# ---------- money ----------
def fx(st, cur, day, home, offline=False):
    cur = (cur or home).upper()
    if cur == home:
        return 1.0
    day = min(day or date.today(), date.today())
    k = f"{day}:{cur}:{home}"
    for kk in (k, k + "~"):
        if kk in st["fx"]:
            return st["fx"][kk]
    if offline:
        return None
    url = f"https://api.frankfurter.dev/v1/{day}?from={cur}&to={home}"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "trips-skill"}), timeout=20) as r:
            rate = json.load(r)["rates"][home]
    except Exception:  # noqa: BLE001 - not an ECB currency (e.g. GEL): fall back to today's rate
        rate = fx_latest(st, cur, home)
        if rate is None:
            return None
        k = f"{day}:{cur}:{home}~"  # "~" marks an approximate (current-rate) conversion
    st["fx"][k] = rate
    return rate


def fx_latest(st, cur, home):
    k = f"latest:{date.today()}:{cur}:{home}"
    if k in st["fx"]:
        return st["fx"][k]
    try:
        url = f"https://open.er-api.com/v6/latest/{cur}"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "trips-skill"}), timeout=20) as r:
            rate = json.load(r)["rates"][home]
    except Exception:  # noqa: BLE001
        return None
    st["fx"][k] = rate
    return rate


def money(b, st, home, trip_start, offline):
    p = b.get("price") or {}
    if not p:
        return None
    cur = (p.get("currency") or home).upper()
    total = p.get("total")
    paid, due = p.get("paid"), p.get("due")
    if total is None and paid is None and due is None:
        return None
    if paid is None and due is None:
        paid, due = total, 0
    elif paid is None:
        paid = max((total or 0) - (due or 0), 0)
    elif due is None:
        due = max((total or paid) - paid, 0)
    home_amount, no_charge = p.get("home_amount"), False
    if b.get("status") == "cancelled":  # costs only what an email says was kept, never the assumed full price
        before, due = paid, 0
        if p.get("cancel_fee") is not None:
            paid = p["cancel_fee"]
        elif p.get("paid") is None and p.get("due") is None:
            paid, no_charge = 0, p.get("refunded") is None
        else:
            paid = max(paid - (p.get("refunded") or 0), 0)
        if home_amount is not None:
            home_amount = round(home_amount * paid / before, 2) if before else None
    r_paid = fx(st, cur, d10(b.get("booked_on")), home, offline)
    r_due = fx(st, cur, trip_start, home, offline)
    out = {"currency": cur, "paid": paid, "due": due, "due_note": p.get("due_note", ""),
           "converted": r_paid is not None and r_due is not None}
    if no_charge:
        out["no_charge"] = True
    if home_amount is not None and not due:
        out.update(paid_home=home_amount, due_home=0, converted=True)
    elif out["converted"]:
        out.update(paid_home=round(paid * r_paid, 2), due_home=round(due * r_due, 2),
                   rate=r_paid if cur != home else None)
    return out


# ---------- weather ----------
WX_DAYS = 15  # how far ahead the forecast goes; later dates show what is typical
WX_CODES = ((0, "clear"), (2, "partly cloudy"), (3, "overcast"), (48, "fog"), (57, "drizzle"), (67, "rain"),
            (77, "snow"), (82, "showers"), (86, "snow showers"), (99, "thunderstorms"))


def get_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "trips-skill"}), timeout=30) as r:
        return json.load(r)


def weather(st, geo, day, offline=False):
    """Weather for one stop on its day: the forecast when it is close enough, otherwise what the same
    week was like in the last 5 years. Sends only coordinates and dates to open-meteo.com."""
    try:
        lat, lon = round(float(geo["lat"]), 3), round(float(geo["lon"]), 3)
    except (KeyError, TypeError, ValueError):
        return None
    today, cache = date.today(), st.setdefault("wx", {})
    fk, tk = f"f:{lat},{lon}:{day}", f"t:{lat},{lon}:{day}"
    old = cache.get(fk) or cache.get(tk)
    if offline or day < today:
        return old
    where = f"latitude={lat}&longitude={lon}&timezone=auto"
    try:
        if (day - today).days <= WX_DAYS:
            f = cache.get(fk)
            if f and datetime.now() - datetime.fromisoformat(f["at"]) < timedelta(hours=3):
                return f
            d = get_json(f"https://api.open-meteo.com/v1/forecast?{where}&start_date={day}&end_date={day}&daily="
                         "temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,"
                         "weather_code")["daily"]
            hi, lo = d["temperature_2m_max"][0], d["temperature_2m_min"][0]
            if hi is not None and lo is not None:
                code = d["weather_code"][0]
                cache[fk] = {"kind": "forecast", "at": datetime.now().isoformat(timespec="minutes"),
                             "hi": round(hi), "lo": round(lo), "rain": d["precipitation_probability_max"][0],
                             "wind": round(d["wind_speed_10m_max"][0] or 0),
                             "sky": next((w for c, w in WX_CODES if code is not None and code <= c), "")}
                return cache[fk]
        if tk not in cache:
            y1 = today.year - 1 if (day.month, day.day) > (today.month, max(today.day - 10, 1)) else today.year
            a, b = date(y1 - 4, 1, 1), min(date(y1, 12, 31), today - timedelta(days=7))
            d = get_json(f"https://archive-api.open-meteo.com/v1/archive?{where}&start_date={a}&end_date={b}"
                         "&daily=temperature_2m_max,temperature_2m_min,precipitation_sum")["daily"]
            rows = []
            for t, hi, lo, mm in zip(d["time"], d["temperature_2m_max"], d["temperature_2m_min"], d["precipitation_sum"]):
                gap = abs(date.fromisoformat(t).timetuple().tm_yday - day.timetuple().tm_yday)
                if min(gap, 365 - gap) <= 3 and None not in (hi, lo, mm):
                    rows.append((hi, lo, mm))
            if not rows:
                return old
            n = len(rows)
            cache[tk] = {"kind": "typical", "years": f"{y1 - 4}-{y1}", "hi": round(sum(r[0] for r in rows) / n),
                         "lo": round(sum(r[1] for r in rows) / n), "rain": round(100 * sum(r[2] >= 1 for r in rows) / n)}
        return cache[tk]
    except Exception as e:  # noqa: BLE001 - weather is a bonus: never stop a build for it
        print(f"weather unavailable for {day}: {e}")
        return old


# ---------- trips ----------
def city_of(b, home_airports):
    if b.get("type") in STAYS:
        return (b.get("location") or {}).get("city")
    if b.get("type") == "flight":
        for s in b.get("segments") or []:
            if s.get("to") not in home_airports:
                return s.get("to_city") or s.get("to")
    return None


def group_trips(bookings, cfg):
    gap = timedelta(days=int(cfg.get("trip_gap_days", 1)))
    home_air = set(cfg.get("home_airports") or [])
    dated = [b for b in bookings if d10(b.get("start"))]
    undated = [b for b in bookings if not d10(b.get("start"))]
    trips = []
    for t in cfg.get("trips") or []:
        s, e = d10(t.get("start")), d10(t.get("end"))
        if s and e:
            trips.append({"name": t.get("name"), "start": s, "end": e, "bookings": [], "manual": True})

    def span(b):
        s = d10(b["start"])
        return s, max(d10(b.get("end")) or s, s)

    rest = []
    for b in sorted(dated, key=lambda b: b["start"]):
        s, _ = span(b)
        t = next((t for t in trips if t.get("manual") and t["start"] <= s <= t["end"]), None)
        (t["bookings"].append(b) if t else rest.append(b))
    anchors = [b for b in rest if b.get("type") in ANCHORS and b.get("status") != "cancelled"]
    others = [b for b in rest if b not in anchors]
    cur = None
    for b in anchors:
        s, e = span(b)
        if cur and s <= cur["end"] + gap:
            cur["bookings"].append(b)
            cur["end"] = max(cur["end"], e)
        else:
            cur = {"start": s, "end": e, "bookings": [b]}
            trips.append(cur)
    for b in others:
        s, e = span(b)
        t = next((t for t in trips if t["start"] - gap <= s <= t["end"] + gap), None)
        if t:
            t["bookings"].append(b)
        else:
            trips.append({"start": s, "end": e, "bookings": [b]})
    trips.sort(key=lambda t: t["start"])
    if undated:
        trips.append({"start": None, "end": None, "bookings": undated, "name": "Undated bookings"})
    today = date.today()
    for t in trips:
        t["bookings"].sort(key=lambda b: b.get("start") or "")
        cities = []
        live = [b for b in t["bookings"] if b.get("status") != "cancelled"] or t["bookings"]
        for b in live:
            c = city_of(b, home_air)
            if c and c not in cities:
                cities.append(c)
        t["cities"] = cities
        if not t.get("name"):
            when = t["start"].strftime("%b %Y") if t["start"] else ""
            t["name"] = f"{' · '.join(cities[:3]) or t['bookings'][0].get('title', 'Trip')} {when}".strip()
        if all(b.get("status") == "cancelled" for b in t["bookings"]):
            t["status"] = "cancelled"
        elif not t["start"]:
            t["status"] = "undated"
        elif t["end"] < today:
            t["status"] = "past"
        elif t["start"] <= today:
            t["status"] = "current"
        else:
            t["status"] = "upcoming"
        t["id"] = (f"{t['start']:%Y-%m-%d}-" if t["start"] else "") + (slug(cities[0]) if cities else "trip")
    return trips


def build(offline=False):
    cfg, st = load_config(), load_state()
    ex = rj(HOME / "extracted.json", {})
    home = cfg.get("home_currency", "USD").upper()
    bmap, changes = replay(ex)
    for k, ov in (cfg.get("overrides") or {}).items():  # user corrections, e.g. {"elal:ABC123": {"status": "cancelled"}}
        if k in bmap:
            ov = dict(ov)
            if isinstance(ov.get("price"), dict):
                ov["price"] = {**(bmap[k].get("price") or {}), **ov["price"]}
            bmap[k].update(ov)
    for it in cfg.get("items") or []:  # the user's own entries: day trips, notes, links (no email behind them)
        if not it.get("title") or not d10(it.get("start") or it.get("date")):
            print(f"item skipped (needs title and start): {it}")
            continue
        start = it.get("start") or it["date"]
        k = "mine:" + (it.get("id") or f"{d10(start)}-{slug(it['title'])[:40]}")
        bmap[k] = {"type": "activity", "provider": "Added by you", "status": "confirmed", "sources": [],
                   **{f: v for f, v in it.items() if f not in ("date", "id")}, "key": k, "start": start, "mine": True}
    for b in bmap.values():
        if b.get("geo") and d10(b.get("start")) and b.get("status") != "cancelled":
            b["weather"] = weather(st, b["geo"], d10(b["start"]), offline)
    trips = group_trips(list(bmap.values()), cfg)
    for rec in cfg.get("shares") or []:  # the Trip Book links to the trip's own page (shown to the owner only)
        t = find_shared_trip(trips, rec) if rec.get("url") else None
        if t:
            t["share_url"] = rec["url"]
    unconverted, key_trip = [], {}
    for t in trips:
        tot = {"paid": 0.0, "due": 0.0, "by_type": {}}
        for b in t["bookings"]:
            key_trip[b["key"]] = t["id"]
            m = money(b, st, home, t["start"], offline)
            if m and t["status"] == "past" and m.get("due") and b.get("status") != "cancelled":
                m.update(paid=m["paid"] + m["due"], due=0, paid_on_site=True)
                if m.get("converted"):
                    m.update(paid_home=round(m["paid_home"] + m["due_home"], 2), due_home=0)
            b["money"] = m
            if not m:
                continue
            if not m["converted"]:
                unconverted.append(f"{b.get('title')} ({m['currency']})")
                continue
            tot["paid"] += m["paid_home"]
            tot["due"] += m["due_home"]
            tot["by_type"][b.get("type", "other")] = tot["by_type"].get(b.get("type", "other"), 0) + m["paid_home"] + m["due_home"]
        tot = {k: (round(v, 2) if isinstance(v, float) else {kk: round(vv, 2) for kk, vv in v.items()}) for k, v in tot.items()}
        t["totals"] = tot
    for c in changes:
        c["trip"] = key_trip.get(c["key"])
    out_trips = [{**t, "start": str(t["start"]) if t["start"] else None, "end": str(t["end"]) if t["end"] else None}
                 for t in trips]
    data = {"generated": datetime.now().isoformat(timespec="minutes"), "today": str(date.today()),
            "home_currency": home, "accounts": cfg["accounts"], "trips": out_trips,
            "changes": sorted(changes, key=lambda c: c["date"], reverse=True), "unconverted": unconverted,
            "emails": len(ex)}
    wj(HOME / "bookings.json", {"generated": data["generated"], "bookings": list(bmap.values())})
    wj(HOME / "changes.json", data["changes"])
    wj(HOME / "state.json", st)
    tpl = (SKILL / "scripts" / "page.html").read_text(encoding="utf-8")
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    (HOME / "itinerary.html").write_text(tpl.replace("__TRIPS_DATA__", blob), encoding="utf-8")
    st_counts = {}
    for t in trips:
        st_counts[t["status"]] = st_counts.get(t["status"], 0) + 1
    print(f"{len(bmap)} bookings in {len(trips)} trips {st_counts}; {len(changes)} history entries")
    if unconverted:
        print("not converted to " + home + ": " + "; ".join(unconverted))
    print(f"page: {HOME / 'itinerary.html'}")
    return data


# ---------- ingest ----------
def validate(x, name):
    errs = []
    if x.get("kind") not in KINDS:
        errs.append(f"kind must be one of {sorted(KINDS)}")
    for i, b in enumerate(x.get("bookings") or []):
        if b.get("type") not in TYPES:
            errs.append(f"bookings[{i}].type must be one of {sorted(TYPES)}")
        if not b.get("provider"):
            errs.append(f"bookings[{i}].provider is required")
        for f in ("start", "end"):
            if b.get(f) and not d10(b[f]):
                errs.append(f"bookings[{i}].{f} must be YYYY-MM-DD or YYYY-MM-DDTHH:MM")
        p = b.get("price")
        if p is not None and not isinstance(p, dict):
            errs.append(f"bookings[{i}].price must be an object")
    if x.get("kind") != "irrelevant" and not x.get("bookings"):
        errs.append("bookings is empty: use kind 'irrelevant' if the email holds no booking data")
    return [f"{name}: {e}" for e in errs]


def cmd_ingest(a):
    pull()
    st, ex = load_state(), rj(HOME / "extracted.json", {})
    done, errors, waiting = 0, [], []
    for txt in sorted(PENDING.glob("*.txt")):
        stem = txt.name[:-4]
        meta = rj(PENDING / f"{stem}.meta.json", None)
        xf = PENDING / f"{stem}.json"
        if not xf.exists():
            waiting.append(stem)
            continue
        try:
            x = json.loads(xf.read_text(encoding="utf-8"))
        except ValueError as e:
            errors.append(f"{stem}: invalid JSON: {e}")
            continue
        errs = validate(x, stem)
        if errs:
            errors += errs
            continue
        ex[f"{meta['account']}:{meta['id']}"] = {**meta, "kind": x["kind"], "summary": x.get("summary", ""),
                                                  "bookings": x.get("bookings") or []}
        st["processed"].setdefault(meta["account"], {})[meta["id"]] = meta["date"][:10]
        for f in (txt, xf, PENDING / f"{stem}.meta.json"):
            f.unlink(missing_ok=True)
        done += 1
    wj(HOME / "extracted.json", ex)
    wj(HOME / "state.json", st)
    print(f"ingested {done}; waiting for extraction {len(waiting)}; errors {len(errors)}")
    for e in errors:
        print("  " + e)
    build()
    if not a.no_push:
        push()
    if errors:
        sys.exit(1)


def cmd_known(a):
    bk = rj(HOME / "bookings.json", {}).get("bookings", [])
    for b in sorted(bk, key=lambda b: b.get("start") or ""):
        print(f"{b['key']} | {str(b.get('start', ''))[:16]} → {str(b.get('end', ''))[:16]} | "
              f"{b.get('type')} | {b.get('status')} | {b.get('title', '')}")
    if not bk:
        print("(no bookings yet)")


def cmd_init(a):
    HOME.mkdir(parents=True, exist_ok=True)
    if a.folder_id and not (HOME / "config.json").exists():
        wj(HOME / "config.json", {"drive_folder_id": a.folder_id})
        pull(force=True)
    cfg = rj(HOME / "config.json", None) or json.loads((SKILL / "config.example.json").read_text())
    base = json.loads((SKILL / "config.example.json").read_text())
    for k, v in base.items():
        cfg.setdefault(k, v)
    for acct in a.account or []:
        if acct.lower() not in [x.lower() for x in cfg["accounts"]]:
            cfg["accounts"].append(acct)
    if a.currency:
        cfg["home_currency"] = a.currency.upper()
    if a.since:
        cfg["since"] = a.since
    cfg["since"] = cfg.get("since") or str(date.today() - timedelta(days=365))
    if a.alert_to:
        cfg["alert_to"] = a.alert_to
    cfg["alert_to"] = cfg.get("alert_to") or (cfg["accounts"][0] if cfg["accounts"] else "")
    if a.folder_id:
        cfg["drive_folder_id"] = a.folder_id
    if a.page_url:
        cfg["page_url"] = a.page_url
    wj(HOME / "config.json", cfg)
    for f, d in (("state.json", {"processed": {}, "fx": {}}), ("extracted.json", {})):
        if not (HOME / f).exists():
            wj(HOME / f, d)
    print(json.dumps({k: cfg[k] for k in ("accounts", "home_currency", "since", "alert_to",
                                           "drive_folder_id", "page_url")}, indent=1))
    print(f"data dir: {HOME}")


def cmd_demo(a):
    """A sample Trip Book from made-up emails, for trying the skill without a Google setup."""
    global HOME, PENDING, OUT
    HOME = HOME.with_name(HOME.name + "-demo")
    PENDING, OUT = HOME / "pending", HOME / "out"
    acct, start, booked = "traveler@example.com", date.today() + timedelta(days=30), date.today() - timedelta(days=20)
    day = lambda n, t="": str(start + timedelta(days=n)) + (f"T{t}" if t else "")  # noqa: E731
    flight = {"type": "flight", "provider": "Example Air", "confirmation": "DEMO01"}

    def segments(back):
        return [{"flight_no": "XX100", "from": "JFK", "from_city": "New York", "to": "LIS", "to_city": "Lisbon",
                 "depart": day(0, "09:00"), "arrive": day(0, "21:00")},
                {"flight_no": "XX101", "from": "LIS", "from_city": "Lisbon", "to": "JFK", "to_city": "New York",
                 "depart": day(5, back[0]), "arrive": day(5, back[1])}]

    emails = [
        ("booking", "Your flight to Lisbon is confirmed",
         {**flight, "status": "confirmed", "title": "New York → Lisbon (return)", "segments": segments(("11:00", "14:00")),
          "travelers": ["Sam Example"], "price": {"total": 640, "currency": "USD", "paid": 640, "due": 0}}),
        ("booking", "Reservation confirmed: Example Hotel Lisbon",
         {"type": "hotel", "provider": "Example Hotels", "confirmation": "DEMO02", "status": "confirmed",
          "title": "Example Hotel Lisbon", "start": day(0, "15:00"), "end": day(5, "11:00"),
          "location": {"name": "Example Hotel Lisbon", "city": "Lisbon", "country": "Portugal"},
          "price": {"total": 700, "currency": "USD", "paid": 0, "due": 700, "due_note": "at the property"}}),
        ("booking", "Your walking tour",
         {"type": "activity", "provider": "Example Tours", "confirmation": "DEMO03", "status": "confirmed",
          "title": "Old town walking tour", "start": day(2, "10:00"), "end": day(2, "13:00"),
          "location": {"name": "Old town", "city": "Lisbon", "country": "Portugal"},
          "price": {"total": 45, "currency": "USD", "paid": 45, "due": 0}}),
        ("change", "Schedule change: your flight from Lisbon", {**flight, "segments": segments(("13:30", "16:30"))}),
        ("cancellation", "Your walking tour was cancelled",
         {"type": "activity", "provider": "Example Tours", "confirmation": "DEMO03", "status": "cancelled",
          "price": {"currency": "USD", "refunded": 45}}),
    ]
    ex = {}
    for i, (kind, subject, b) in enumerate(emails):
        x = {"kind": kind, "bookings": [b]}
        errs = validate(x, f"demo{i}")
        if errs:
            sys.exit("\n".join(errs))
        ex[f"{acct}:demo{i}"] = {"account": acct, "id": f"demo{i}", "date": f"{booked + timedelta(days=i)}T09:00",
                                 "from": "bookings@example.com", "subject": subject, "attachments": [],
                                 "link": "https://example.com/", "summary": subject, **x}
    cfg = json.loads((SKILL / "config.example.json").read_text(encoding="utf-8"))
    cfg.update(accounts=[acct], home_airports=["JFK"], since=str(booked), trip_pages=False)
    wj(HOME / "config.json", cfg)
    wj(HOME / "state.json", {"processed": {}, "fx": {}})
    wj(HOME / "extracted.json", ex)
    build(offline=True)
    cmd_page_doc(a)


def cmd_status(a):
    cfg, st = load_config(), load_state()
    ex = rj(HOME / "extracted.json", {})
    for acct in cfg["accounts"]:
        print(f"{acct}: {len(st['processed'].get(acct, {}))} emails processed")
    print(f"extracted records: {len(ex)}; pending: {len(list(PENDING.glob('*.txt')))}")
    print(f"drive folder: {cfg.get('drive_folder_id') or '-'}; page: {cfg.get('page_url') or '-'}")


def cmd_listener(a):
    cfg = load_config()
    tpl = (SKILL / "listener" / "Code.gs").read_text(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    lis = cfg["listener"]
    for acct in ([a.account] if a.account else cfg["accounts"]):
        conf = {"ACCOUNT": acct, "ALERT_TO": cfg.get("alert_to") or acct, "LABEL": cfg.get("label", "Trips"),
                "QUERY": f'({travel_query(cfg)} {cfg.get("exclude", "")})'.replace(" )", ")"),
                "CHANGE_WORDS": lis["change_words"], "CANCEL_WORDS": lis["cancel_words"],
                "ALERT_NEW": lis["alert_new"], "EVERY_HOURS": lis["every_hours"],
                "PAGE_URL": cfg.get("page_url", "")}
        code = tpl.replace("/*__CONFIG__*/{}", json.dumps(conf, ensure_ascii=False, indent=2))
        p = OUT / f"listener-{acct}.gs"
        p.write_text(code, encoding="utf-8")
        print(p)


def cmd_add_items(a):
    """Copy items saved with the page's form (db collection "items") into config.json `items`."""
    raw = json.loads(Path(a.file).read_text(encoding="utf-8"))
    raw = raw.get("docs") or raw.get("items") or raw.get("documents") or [] if isinstance(raw, dict) else raw
    cfg = rj(HOME / "config.json", None)
    if cfg is None:
        sys.exit("No config.json")
    items = cfg.setdefault("items", [])
    have = {i.get("id") for i in items}
    added = []
    for r in raw:
        doc_id = r.get("id") or str(r.get("path", "")).rsplit("/", 1)[-1]
        d = r.get("data") if isinstance(r.get("data"), dict) else r
        if not doc_id or not d.get("title") or not d10(d.get("date")):
            print(f"skipped (needs id, title, date): {r}")
            continue
        iid = f"page-{doc_id}"
        if iid not in have:
            it = {"id": iid, "title": d["title"], "type": d.get("type") or "activity",
                  "start": d["date"] + (f"T{d['time']}" if d.get("time") else "")}
            if d.get("end_time"):
                it["end"] = f"{d['date']}T{d['end_time']}"
            if d.get("place"):
                it["location"] = {"name": d["place"]}
            if d.get("notes"):
                it["notes"] = d["notes"]
            if str(d.get("link", "")).startswith(("https://", "http://")):
                it["links"] = [{"title": d.get("link_title") or "Link", "url": d["link"]}]
            if d.get("cost"):
                it["price"] = {"total": d["cost"], "paid": d["cost"], "due": 0, "currency": d.get("currency") or cfg.get("home_currency", "USD")}
            it["booked_on"] = str(d.get("created") or "")[:10] or None
            items.append(it)
            have.add(iid)
        added.append(doc_id)
    wj(HOME / "config.json", cfg)
    print("in config, safe to delete from the page: " + (" ".join(added) or "-"))


VISIT = {"order", "of", "optional", "why", "reach", "time_needed", "hours", "fees", "access", "booking", "bring",
         "tips", "warning", "checked", "sources"}

DOC_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<style>:root{box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}body{margin:0}img{max-width:100%}</style>
"""


def whole_doc(page):
    head, sep, body = page.partition("</style>")
    return DOC_HEAD + head + sep + "</head><body>" + body + "</body></html>\n"


def cmd_page_doc(a, quiet=False):
    """The Artifact tool wraps itinerary.html in a document itself; publish_files needs it whole."""
    OUT.mkdir(parents=True, exist_ok=True)
    p = OUT / "index.html"
    p.write_text(whole_doc((HOME / "itinerary.html").read_text(encoding="utf-8")), encoding="utf-8")
    if not quiet:
        print(p)


# ---------- share one trip ----------
# Allow-lists: a field not named here never reaches a shared page.
SHARE_WITH = {"codes", "prices", "notes"}
SHARE_FIELDS = ("type", "provider", "status", "title", "start", "end", "location", "end_location", "travelers",
                "check_in_from", "check_out_until", "contact", "links", "weather", "plan", "mine")
SHARE_SEG = ("flight_no", "from", "from_city", "to", "to_city", "depart", "arrive", "terminal")
SHARE_VISIT = VISIT - {"access"}


def share_booking(b, n, extra):
    pick = lambda d, ks: {k: d[k] for k in ks if d.get(k) not in (None, "", [], {})}  # noqa: E731
    out = {"key": f"s{n}", "sources": [], **pick(b, SHARE_FIELDS)}
    if b.get("segments"):
        out["segments"] = [pick(x, SHARE_SEG + (("seat", "baggage") if "codes" in extra else ())) for x in b["segments"]]
    if b.get("visit"):
        out["visit"] = pick(b["visit"], VISIT if "codes" in extra else SHARE_VISIT)
    if "codes" in extra:
        out.update(pick(b, ("confirmation",)))
    if "notes" in extra:
        out.update(pick(b, ("notes",)))
    if "prices" in extra:
        out.update(pick(b, ("money", "cancellation")))
    return out


def find_shared_trip(trips, rec):
    """The trip a share belongs to, even after its dates (and so its id) changed."""
    keys = set(rec.get("keys") or [])
    best = max(trips, key=lambda t: len(keys & {b["key"] for b in t["bookings"]}), default=None)
    if best and keys & {b["key"] for b in best["bookings"]}:
        return best
    return next((t for t in trips if t["id"] == rec["id"]), None)


def write_share(data, t, rec):
    extra = set(rec.get("with") or [])
    live = [b for b in t["bookings"] if b.get("status") != "cancelled"]
    trip = {k: t.get(k) for k in ("id", "name", "start", "end", "cities", "status")}
    trip["bookings"] = [share_booking(b, i, extra) for i, b in enumerate(live)]
    if "prices" in extra:
        trip["totals"] = t.get("totals")
    d = {"shared": True, "prices": "prices" in extra, "generated": data["generated"], "today": data["today"],
         "home_currency": data["home_currency"], "trips": [trip], "changes": []}
    tpl = (SKILL / "scripts" / "page.html").read_text(encoding="utf-8")
    tpl = re.sub(r'<meta name="claude:search"[^>]*>', '<meta name="claude:search" content="A day-by-day itinerary for one '
                 'trip: flights, stays and planned stops with directions, hours, fees and weather. Read-only, dark '
                 'night-flight look with a boarding-pass header. Also: travel itinerary, trip plan.">', tpl, count=1)
    tpl = tpl.replace("<title>Trip Book</title>", f"<title>{html.escape(t['name'])}</title>", 1)
    p = OUT / f"share-{rec['id']}" / "index.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    blob = json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
    p.write_text(whole_doc(tpl.replace("__TRIPS_DATA__", blob)), encoding="utf-8")
    return p


def page_data():
    page = (HOME / "itinerary.html").read_text(encoding="utf-8")
    return json.loads(page.split('id="trips-data">', 1)[1].split("</script>", 1)[0])


def cmd_pages(a):
    """Everything there is to publish. Upcoming trips get a page record by themselves (config `trip_pages`)."""
    load_config()
    build(offline=True)  # so that addresses saved since the last build are linked from the Trip Book
    cfg, data = load_config(), page_data()
    trips, shares = data["trips"], cfg.setdefault("shares", [])
    out = []
    for t in trips:
        rec = next((r for r in shares if find_shared_trip(trips, r) is t), None)
        if rec is None and t["status"] == "upcoming" and cfg.get("trip_pages", True):
            rec = {"id": t["id"], "with": []}
            shares.append(rec)
        if rec is None or t["status"] not in ("upcoming", "current"):
            continue
        rec["keys"] = [b["key"] for b in t["bookings"]]
        out.append({"kind": "trip", "trip": rec["id"], "title": t["name"], "file": str(write_share(data, t, rec)),
                    "url": rec.get("url")})
    wj(HOME / "config.json", cfg)
    cmd_page_doc(a, quiet=True)
    out.append({"kind": "book", "title": "Trip Book", "file": str(OUT / "index.html"), "url": cfg.get("page_url") or None})
    print(json.dumps(out, ensure_ascii=False, indent=1))


def cmd_share(a):
    cfg = rj(HOME / "config.json", None)
    if cfg is None:
        sys.exit("No config.json")
    data = page_data()
    trips, shares = data["trips"], cfg.setdefault("shares", [])
    want = slug(a.trip)
    hits = [t for r in shares if r["id"] == a.trip for t in [find_shared_trip(trips, r)] if t] or [
        t for t in trips if t["id"] == a.trip] or [t for t in trips if want and want in slug(t["name"])]
    ahead = [t for t in trips if t["status"] == "upcoming"]
    if len(hits) > 1:
        hits = [t for t in hits if t in ahead] or hits
    if len(hits) != 1:
        sys.exit("Name one upcoming trip:\n" + "\n".join(f"  {t['id']} | {t['name']}" for t in ahead))
    t = hits[0]
    rec = next((r for r in shares if find_shared_trip(trips, r) is t), None)
    if t["status"] != "upcoming" and not (rec and t["status"] == "current"):
        sys.exit(f"{t['name']} is {t['status']}: only upcoming trips get a page of their own")
    if rec is None:
        rec = {"id": t["id"], "with": []}
        shares.append(rec)
    if a.extra is not None:
        extra = {x for x in a.extra.split(",") if x and x != "none"}
        if extra - SHARE_WITH:
            sys.exit(f"--with takes: {', '.join(sorted(SHARE_WITH))} or none")
        rec["with"] = sorted(extra)
    if a.url:
        rec["url"] = a.url
    rec["keys"] = [b["key"] for b in t["bookings"]]
    wj(HOME / "config.json", cfg)
    print(f"{t['name']}: {write_share(data, t, rec)}\nextra details: {', '.join(rec['with']) or 'none'}; page: {rec.get('url') or '-'}")


def cmd_add_plan(a):
    """Add researched stops to config.json `items` (references/plan-schema.md). Running it again with the
    same `plan` id replaces that plan's stops."""
    x = json.loads(Path(a.file).read_text(encoding="utf-8"))
    errs, pid = [], str(x.get("plan") or "")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", pid):
        errs.append("plan: a short lowercase-with-dashes id is required")
    if not x.get("stops"):
        errs.append("stops is empty")
    items, seen = [], {}
    for i, s in enumerate(x.get("stops") or []):
        w, v = f"stops[{i}]", s.get("visit") or {}
        if not s.get("title"):
            errs.append(f"{w}.title is required")
        for f in ("start", "end"):
            val = s.get(f)
            try:
                if val or f == "start":
                    datetime.fromisoformat(val)
            except (TypeError, ValueError):
                errs.append(f"{w}.{f} must be YYYY-MM-DD or YYYY-MM-DDTHH:MM")
        if not (s.get("location") or {}).get("name"):
            errs.append(f"{w}.location.name is required")
        g = s.get("geo")
        if g is not None and not (isinstance(g, dict) and all(isinstance(g.get(k), (int, float)) for k in ("lat", "lon"))):
            errs.append(f"{w}.geo must be {{lat, lon}} numbers")
        if set(v) - VISIT:
            errs.append(f"{w}.visit has unknown fields: {sorted(set(v) - VISIT)}")
        if not d10(v.get("checked")):
            errs.append(f"{w}.visit.checked (date the facts were looked up) is required")
        if not all(str(u.get("url", "")).startswith("https://") for u in v.get("sources") or []):
            errs.append(f"{w}.visit.sources need https:// urls")
        day = str(s.get("start"))[:10]
        seen[day] = seen.get(day, 0) + 1
        items.append(prune({**s, "id": f"plan-{pid}-{i + 1}", "plan": pid, "type": s.get("type") or "activity",
                            "provider": x.get("title") or "Your plan", "image": x.get("image"),
                            "visit": {**v, "order": v.get("order") or seen[day]}}))
    if errs:
        sys.exit("\n".join(errs))
    for it in items:
        it["visit"]["of"] = seen[it["start"][:10]]
    cfg = rj(HOME / "config.json", None)
    if cfg is None:
        sys.exit("No config.json")
    kept = [i for i in cfg.get("items") or [] if i.get("plan") != pid]
    replaced = len(cfg.get("items") or []) - len(kept)
    cfg["items"] = kept + items
    wj(HOME / "config.json", cfg)
    print(f"plan {pid}: {len(items)} stops on {len(seen)} days" + (f" (replaced {replaced})" if replaced else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--account", action="append")
    p.add_argument("--currency")
    p.add_argument("--since")
    p.add_argument("--alert-to")
    p.add_argument("--folder-id")
    p.add_argument("--page-url")
    p = sub.add_parser("fetch")
    p.add_argument("--limit", type=int)
    p.add_argument("--account")
    sub.add_parser("known")
    p = sub.add_parser("ingest")
    p.add_argument("--no-push", action="store_true")
    p = sub.add_parser("rebuild")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--push", action="store_true")
    p = sub.add_parser("pull")
    p.add_argument("--force", action="store_true")
    sub.add_parser("push")
    sub.add_parser("status")
    sub.add_parser("demo")
    p = sub.add_parser("listener")
    p.add_argument("--account")
    p = sub.add_parser("add-items")
    p.add_argument("file", help="JSON list of the page's saved items: [{id, title, date, ...}] or [{id, data: {...}}]")
    sub.add_parser("page-doc")
    sub.add_parser("pages")
    p = sub.add_parser("share")
    p.add_argument("trip", help="trip id or part of its name")
    p.add_argument("--with", dest="extra", help="extra details: codes,prices,notes, or none")
    p.add_argument("--url", help="save the address of the page made for this trip")
    p = sub.add_parser("add-plan")
    p.add_argument("file", help="plan JSON, see references/plan-schema.md")
    a = ap.parse_args()
    if a.cmd == "init":
        cmd_init(a)
    elif a.cmd == "fetch":
        cmd_fetch(a)
    elif a.cmd == "known":
        cmd_known(a)
    elif a.cmd == "ingest":
        cmd_ingest(a)
    elif a.cmd == "rebuild":
        build(a.offline)
        if a.push:
            push()
    elif a.cmd == "pull":
        pull(force=a.force)
    elif a.cmd == "push":
        push()
    elif a.cmd == "status":
        cmd_status(a)
    elif a.cmd == "demo":
        cmd_demo(a)
    elif a.cmd == "listener":
        cmd_listener(a)
    elif a.cmd == "add-items":
        cmd_add_items(a)
    elif a.cmd == "add-plan":
        cmd_add_plan(a)
    elif a.cmd == "page-doc":
        cmd_page_doc(a)
    elif a.cmd == "pages":
        cmd_pages(a)
    elif a.cmd == "share":
        cmd_share(a)


if __name__ == "__main__":
    main()
