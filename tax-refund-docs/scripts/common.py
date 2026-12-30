"""Shared helpers for the tax-refund-docs scripts: Google services, country settings, text extraction,
page rendering.

common.py <country>   checks a country file and prints what the scripts will use
"""
import html
import ipaddress
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
from collections import OrderedDict
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "google-api"))
from gauth import get_service  # noqa: E402,F401

os.umask(0o077)  # everything written here is private tax paperwork: readable by this user only

FOLDER_MIME = "application/vnd.google-apps.folder"
# The user's own country files come first, so updating the skill never overwrites them
COUNTRY_DIRS = [Path.home() / ".config" / "tax-refund-docs" / "countries", Path(__file__).resolve().parents[1] / "countries"]
YEAR = re.compile(r"\d{4}(-\d{2})?")  # "2025", or "2024-25" where the tax year spans two calendar years
BROWSERS = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff", ".gif", ".bmp", ".webp"}


def load_country(name):
    """Settings of one country (countries/<name>.json), checked so a mistake stops here and not halfway."""
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name or ""):
        sys.exit("Say which country, by its file name in countries/, e.g. israel")
    path = next((d / f"{name}.json" for d in COUNTRY_DIRS if (d / f"{name}.json").exists()), None)
    if not path:
        sys.exit(f"No country file for '{name}'. Create {COUNTRY_DIRS[0] / name}.json from countries/_template.json")
    try:
        c = json.loads(path.read_text(encoding="utf-8"))
        assert c["status"] in ("used", "draft"), 'status must be "used" or "draft"'
        date.fromisoformat(f"2024-{c['tax_year_start']}")
        assert 0 <= int(c["late_months"]) <= 12, "late_months must be 0-12"
        assert c["keywords"] and all(isinstance(k, str) and k and '"' not in k for k in c["keywords"]), "keywords"
        assert c["sheets"] and all(s["key"] and s["title"] for s in c["sheets"]), "sheets need key and title"
        assert isinstance(c["currency_format"], str), "currency_format"
        "".encode(c.get("legacy_encoding", "cp1252"))
        for l in c.get("links", []):
            assert re.fullmatch(r"([a-z0-9-]+\.)+[a-z]{2,}", l["domain"]), f"bad link domain {l['domain']!r}"
            assert l["path"].startswith("/"), f"link path must start with / ({l['domain']})"
        for r in c.get("rewrites", []):
            re.compile(r["match"])
            assert r["url"].startswith("https://"), "rewrites must give an https address"
    except (AssertionError, KeyError, ValueError, TypeError, LookupError, re.error) as e:
        sys.exit(f"{path}: {type(e).__name__} {e}")
    c["file"] = str(path)
    return c


def year_span(label, country):
    """(first day, first day after) of a tax year written "2025" or "2024-25"."""
    m = YEAR.fullmatch(label)
    split = country["tax_year_start"] != "01-01"
    if not m or bool(m[1]) != split or (split and int(label[5:]) != (int(label[:4]) + 1) % 100):
        sys.exit(f"Tax year '{label}': write it as {'2024-25' if split else '2025'} for this country")
    y = int(label[:4])
    return tuple(date.fromisoformat(f"{n}-{country['tax_year_start']}") for n in (y, y + 1))


def add_months(d, n):
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, min(d.day, 28)) if n else d


def extract_text(path: Path) -> str:
    """Best-effort text of a PDF or HTML file. Hebrew PDFs often come out reversed or garbled -
    render_page() then gives an image to read instead."""
    suf = path.suffix.lower()
    try:
        if suf == ".pdf":
            from pypdf import PdfReader
            return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)
        if suf in (".html", ".htm", ".txt"):
            s = path.read_text(encoding="utf-8", errors="ignore")
            s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
            return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s)))
    except Exception as e:  # corrupt or encrypted files
        return f"[extract error: {e}]"
    return ""


def render_page(path: Path, outdir: Path, size=1400) -> Path | None:
    """First page of a PDF/image as PNG via macOS Quick Look, for receipts whose text layer is unusable."""
    outdir.mkdir(parents=True, exist_ok=True)
    try:  # Quick Look can hang forever on some files
        subprocess.run(["qlmanage", "-t", "-s", str(size), "-o", str(outdir), str(path)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except subprocess.TimeoutExpired:
        return None
    png = outdir / (path.name + ".png")
    return png if png.exists() else None


def looks_garbled(text: str) -> bool:
    """True when the text layer is too short or mostly junk to classify a receipt from."""
    t = text.strip()
    if len(t) < 150:
        return True
    words = re.findall(r"[^\W\d_]{2,}", t)
    return len(words) < 20 or t.count("0") > len(t) * 0.15


def aggregate(rows, sheet):
    """Manifest rows of one sheet as the Excel lists them: [((year, org), (sum, notes)), ...],
    same year/org summed, sorted by year then largest sum first."""
    agg = OrderedDict()
    for r in (r for r in rows if r["sheet"] == sheet):
        k = (str(r["year"]), r["org"])
        s, notes = agg.get(k, (0.0, []))
        s = None if (s is None or r.get("sum") is None) else s + float(r["sum"])
        agg[k] = (s, notes + ([r["note"]] if r.get("note") else []))
    return sorted(agg.items(), key=lambda kv: (kv[0][0], -(kv[1][0] or 0)))


def check_rows(rows, country):
    keys = [s["key"] for s in country["sheets"]]
    for r in rows:
        if r.get("sheet") not in keys:
            sys.exit(f"row '{r.get('org')}': sheet must be one of {', '.join(keys)}")
        year_span(str(r["year"]), country)


def report_order(rows, country):
    """{(year, org): n} - the organization's line number within its year in the Excel
    (sheets in the country file's order). Used to number the files in the year folders."""
    pos, count = {}, {}
    for sheet in country["sheets"]:
        for (year, org), _ in aggregate(rows, sheet["key"]):
            if (year, org) not in pos:
                count[year] = count.get(year, 0) + 1
                pos[(year, org)] = count[year]
    return pos


def _is_pdf(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 500 and path.read_bytes()[:5] == b"%PDF-"


def safe_name(name, maxlen=80):
    """One path component from an untrusted file name: no separators, no leading dots, extension kept."""
    name = re.sub(r'[\\/:*?"<>|\s\x00-\x1f]+', "_", name).strip("._") or "file"
    stem, dot, ext = name.rpartition(".")
    if dot and len(ext) <= 5:
        return stem[:maxlen - len(ext) - 1] + "." + ext
    return name[:maxlen]


def host_in(url, domains):
    """True when the URL is http(s) and its host is one of the domains or a subdomain of one."""
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower().rstrip(".")
        return p.scheme in ("http", "https") and any(host == d or host.endswith("." + d) for d in domains)
    except ValueError:
        return False


def _public_url(url):
    """http(s) on a normal port, to a host that resolves only to public addresses (not this computer or network)."""
    try:
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.port not in (None, 80, 443):
            return False
        ips = {a[4][0].split("%")[0] for a in socket.getaddrinfo(p.hostname, p.port or 443, type=socket.SOCK_STREAM)}
        return bool(ips) and all(ipaddress.ip_address(i).is_global for i in ips)
    except (ValueError, OSError):
        return False


def fetch_pdf(url, max_mb=25):
    """Bytes of the PDF behind a link from an email, or None. Checks every redirect, limits the size."""
    import requests
    for _ in range(6):
        if not _public_url(url):
            raise ValueError("link leads to an address that is not allowed")
        with requests.get(url, timeout=40, allow_redirects=False, stream=True) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers["location"])
                continue
            data = b""
            for chunk in r.iter_content(65536):
                data += chunk
                if data[:4] != b"%PDF"[:len(data[:4])]:
                    return None
                if len(data) > max_mb * 1_000_000:
                    raise ValueError(f"larger than {max_mb} MB")
            return data if data[:4] == b"%PDF" else None
    raise ValueError("too many redirects")


# Emails are untrusted: no scripts, frames, forms or local files. Remote images still load (logos, scanned receipts).
CSP = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; img-src data: https: http:; "
       "style-src 'unsafe-inline' https:; font-src data: https:\">")


def _lock_html(text):
    """Untrusted HTML made safe to print. Existing <meta> tags go: a refresh could open a local file, and
    the charset is ours. Repeated until stable, so removing one can't assemble another."""
    prev = None
    while prev != text:
        prev, text = text, re.sub(r"(?is)<(?:meta|base)\b[^>]*(?:>|$)", "", text)
    return '<!doctype html><meta charset="utf-8">' + CSP + text


def _html_to_pdf(src: Path, out: Path) -> bool:
    browser = next((b for b in BROWSERS if Path(b).exists()), None)
    if not browser:
        print("!! No Chrome/Chromium/Edge/Brave found - cannot convert HTML to PDF")
        return False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:  # never the user's own browser profile
        subprocess.run([browser, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--no-first-run",
                        f"--user-data-dir={profile}",
                        f"--print-to-pdf={out.resolve()}", src.resolve().as_uri()],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    return _is_pdf(out)


def to_pdf(src: Path, outdir: Path, legacy="cp1252") -> Path | None:
    """A PDF version of a receipt file, or None when it can't be converted.
    Goes by content, not extension: receipt systems send HTML pages named .doc/.xls, which Google
    Docs and Drive preview refuse to open."""
    outdir.mkdir(parents=True, exist_ok=True)
    data = src.read_bytes()
    head, suf = data[:4096].lstrip().lower(), src.suffix.lower()
    if data[:5] == b"%PDF-":
        return src
    out = outdir / (src.stem + ".pdf")
    tmp = outdir / (src.stem + ".tmp.html")
    out.unlink(missing_ok=True)  # a leftover from another file of this name must not pass as this one's PDF
    try:
        if suf in IMAGE_EXT or data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n":
            subprocess.run(["sips", "-s", "format", "pdf", str(src), "--out", str(out)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
            return out if _is_pdf(out) else None
        is_html = suf in (".html", ".htm") or any(
            t in head for t in (b"<html", b"<!doctype html", b"<body", b"<table", b"<div", b"<meta"))
        if is_html or suf == ".txt":
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode(legacy, errors="replace")  # old receipt systems
            if not is_html:
                text = f'<pre dir="auto" style="white-space:pre-wrap;font:13px sans-serif">{html.escape(text)}</pre>'
            tmp.write_text(_lock_html(text), encoding="utf-8")
            return out if _html_to_pdf(tmp, out) else None
        if suf in (".doc", ".docx", ".rtf", ".odt"):  # real word-processor files
            subprocess.run(["textutil", "-convert", "html", "-output", str(tmp), str(src)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
            if not tmp.exists():
                return None
            tmp.write_text(_lock_html(tmp.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
            return out if _html_to_pdf(tmp, out) else None
    except Exception as e:
        print(f"!! convert failed {src.name}: {e}")
    finally:
        tmp.unlink(missing_ok=True)
    return None


if __name__ == "__main__":
    conf = load_country(sys.argv[1] if len(sys.argv) > 1 else "")
    print(json.dumps(conf, ensure_ascii=False, indent=1))
