#!/usr/bin/env python3
"""Apply a classification manifest to a Drive folder: create year folders, move/rename Drive files,
upload local files, and move everything that doesn't belong to Drive's trash. Every change is
logged so it can be undone (trash is recoverable for 30 days; nothing is deleted permanently).

Usage:
  apply.py --folder <ID> --manifest manifest.json [--dry-run]
  apply.py --undo last [--dry-run]      # or the path of a log in ~/.config/tax-refund-docs/runs/

manifest.json:
  {"country": "israel",      # file name in countries/
   "years": ["2024", "2025"], # the tax years of this run; folders of other years are never touched
   "files": [
     {"src": "drive:<fileId>", "dest": "2024", "org": "<organization as in rows>", "reason": "..."},
     {"src": "local:/abs/path.html", "dest": "2025", "org": "<organization>", "reason": "..."},
     {"src": "drive:<fileId>", "dest": "root", "name": "Form 106 2024 <employer>", "reason": "..."},
     {"src": "drive:<folderId>", "dest": "trash", "reason": "old helper folder"}],
   "rows": [...]}            # rows are used by build_excel.py and for the file numbering here
dest is a tax year ("2024", or "2024-25"), "root", or "trash". Year folders are created under --folder when missing.
"trash" moves a Drive file/folder to Drive's trash; one the signed-in account may not trash
(someone else's upload) is taken out of the folder instead and stays in its owner's Drive.

Everything kept (year folders and root) ends up as a PDF with a short name:
  - year folders: "<NN> <org>.pdf", NN = the organization's line within that year in the Excel
    (several files of one organization: "<NN> <org> 1.pdf", "<NN> <org> 2.pdf" in manifest order);
  - root, or a year file without "org": "<name>.pdf" ("name" from the manifest, else the old name).
HTML emails, HTML pages named .doc, Word files and images are converted to PDF. A non-PDF that is
already in Drive is replaced by its PDF and the original goes to the trash.
Uploads are skipped when a file with the same name is already in the destination.

Safety: nothing runs unless this exact manifest had a --dry-run first; Drive files must be inside
--folder, local files inside the manifest's folder; My Drive or a whole shared drive is refused.
The folder of a year that is not in "years" is protected: nothing in it is trashed or renamed.
"""
import argparse
import hashlib
import io
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import FOLDER_MIME, YEAR, check_rows, get_service, load_country, report_order, to_pdf, year_span  # noqa: E402
from googleapiclient.errors import HttpError  # noqa: E402
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload  # noqa: E402

PDF = "application/pdf"
GOOGLE_NATIVE = "application/vnd.google-apps"
RUNS = Path.home() / ".config" / "tax-refund-docs" / "runs"  # one log per run, for undo


def clean(name, maxlen=40):
    """Short file-name-safe label."""
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\n\r\t]+', " ", name)).strip()[:maxlen].strip()


def plan_names(files, rows, country):
    """Base name (no extension) for every manifest file that is kept; None = keep the source name.
    Returns (list parallel to files, warnings)."""
    order = report_order(rows, country)
    bases, warns = [], []
    for it in files:
        d = it["dest"]
        if d == "trash":
            bases.append(None)
            continue
        org, n = it.get("org"), None
        if YEAR.fullmatch(d) and org:
            n = order.get((d, org))
            if n is None:
                warns.append(f"'{org}' has no {d} row in the Excel - file left unnumbered: {it['src']}")
        if n is not None:
            bases.append(f"{n:02d} {clean(org)}")
        else:
            bases.append(clean(it["name"]) if it.get("name") else (clean(org) if org else None))
    # several files with one name in one folder -> " 1", " 2", ...
    total = Counter((it["dest"], b) for it, b in zip(files, bases) if b)
    seen = Counter()
    for i, (it, b) in enumerate(zip(files, bases)):
        if b and total[(it["dest"], b)] > 1:
            seen[(it["dest"], b)] += 1
            width = len(str(total[(it["dest"], b)]))  # 01..12 so names sort in order
            bases[i] = f"{b} {seen[(it['dest'], b)]:0{width}d}"
    return bases, warns


def find_or_create(svc, parent, name, dry):
    q = f"'{parent}' in parents and name='{name}' and mimeType='{FOLDER_MIME}' and trashed=false"
    hit = svc.files().list(q=q, fields="files(id)", supportsAllDrives=True,
                           includeItemsFromAllDrives=True).execute(num_retries=8)["files"]
    if hit:
        return hit[0]["id"]
    if dry:
        return f"<new {name}>"
    return svc.files().create(body={"name": name, "mimeType": FOLDER_MIME, "parents": [parent]},
                              fields="id", supportsAllDrives=True).execute(num_retries=8)["id"]


def names_in(svc, folder):
    if folder.startswith("<new"):
        return set()
    r = svc.files().list(q=f"'{folder}' in parents and trashed=false", fields="files(name)", pageSize=1000,
                         supportsAllDrives=True, includeItemsFromAllDrives=True).execute(num_retries=8)
    return {f["name"] for f in r["files"]}


def download(svc, meta, outdir: Path) -> Path:
    """Local copy of a Drive file; Google Docs/Sheets/Slides are exported as PDF."""
    outdir.mkdir(parents=True, exist_ok=True)
    if meta["mimeType"].startswith(GOOGLE_NATIVE):
        req, dest = svc.files().export_media(fileId=meta["id"], mimeType=PDF), outdir / f"{meta['id']}.pdf"
    else:
        req = svc.files().get_media(fileId=meta["id"], supportsAllDrives=True)
        dest = outdir / f"{meta['id']}{Path(meta['name']).suffix}"
    with io.FileIO(dest, "wb") as fh:
        d = MediaIoBaseDownload(fh, req)
        done = False
        while not done:
            _, done = d.next_chunk()
    return dest


def check_scope(svc, folder, work, files, years):
    """Stop before any change if the manifest reaches outside the folder or the work dir, or would
    trash something from the folder of a year this run is not about."""
    top = svc.files().get(fileId=folder, fields="id,name,mimeType,driveId", supportsAllDrives=True).execute(num_retries=8)
    my_drive = svc.files().get(fileId="root", fields="id").execute(num_retries=8)["id"]
    if top["mimeType"] != FOLDER_MIME or top["id"] in (my_drive, top.get("driveId")):
        sys.exit("--folder must be a folder of its own for the tax documents, not My Drive or a whole shared drive")
    parents, page = {}, None
    other_years = {}
    while True:
        r = svc.files().list(q=f"'{top['id']}' in parents and trashed=false and mimeType='{FOLDER_MIME}'",
                             fields="nextPageToken, files(id,name,mimeType)", pageSize=1000, pageToken=page,
                             supportsAllDrives=True, includeItemsFromAllDrives=True).execute(num_retries=8)
        other_years.update({f["id"]: f["name"] for f in r["files"] if f["mimeType"] == FOLDER_MIME
                            and YEAR.fullmatch(f["name"].strip()) and f["name"].strip() not in years})
        page = r.get("nextPageToken")
        if not page:
            break

    def inside(fid, dest):
        for _ in range(50):
            if fid in other_years and dest not in years:
                sys.exit(f"{other_years[fid]} is not one of this run's years ({', '.join(years)}): leave its folder "
                         "out of the manifest - nothing was changed")
            if fid not in parents:
                m = svc.files().get(fileId=fid, fields="parents", supportsAllDrives=True).execute(num_retries=8)
                parents[fid] = (m.get("parents") or [None])[0]
            fid = parents[fid]
            if fid in (None, top["id"]):
                return fid is not None
        return False

    for it in files:
        kind, ref = it["src"].split(":", 1)
        if kind == "drive":
            ok = inside(ref, it["dest"])
        else:
            ok = kind == "local" and Path(ref).resolve().is_relative_to(work.resolve())
        if not ok:
            sys.exit(f"{it['src']} is outside the tax folder / work folder - nothing was changed")


def undo(svc, which, dry):
    """Reverse one run, newest change first. Entries that fail stay in the log, so undo can be run again."""
    if which == "last":
        logs = sorted(RUNS.glob("*.log"))
        if not logs:
            sys.exit("Nothing to undo: no earlier run is recorded on this computer")
        log = logs[-1]
    else:
        log = Path(which)
    entries = [json.loads(l) for l in log.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(f"{'DRY RUN - ' if dry else ''}undo {len(entries)} changes from {log.stem}")
    failed = []
    for e in reversed(entries):
        old = e.get("old_name") or e["name"]
        if e["op"] == "move":
            what, kw = f"move back   {e.get('new_name') or e['name']}  ->  {old}", {}
            if e.get("old_name"):
                kw["body"] = {"name": e["old_name"]}
            if e["old_parent"] != e["new_parent"]:
                kw.update(addParents=e["old_parent"], removeParents=e["new_parent"])
        elif e["op"] == "trash":
            what, kw = f"restore     {old}", {"body": {"trashed": False}}
        elif e["op"] == "unlink":
            what, kw = f"put back    {old}", {"addParents": e["old_parent"]}
        else:  # a copy this skill uploaded
            what, kw = f"trash copy  {old}", {"body": {"trashed": True}}
        print(what)
        if dry:
            continue
        try:
            svc.files().update(fileId=e["id"], fields="id", supportsAllDrives=True, **kw).execute(num_retries=8)
        except HttpError as err:
            print(f"!! failed: {old} ({err.status_code})")
            failed.insert(0, e)
    if dry:
        return
    if failed:
        log.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in failed), encoding="utf-8")
        sys.exit(f"{len(failed)} of {len(entries)} changes could not be undone; run undo again to retry them")
    log.rename(log.with_suffix(".undone"))
    print("Done. Empty year folders and the Excel are left in place.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder")
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--undo", metavar="last|LOG")
    a = ap.parse_args()
    svc = get_service("drive", "v3", ["drive"])
    if a.undo:
        return undo(svc, a.undo, a.dry_run)

    raw = a.manifest.read_bytes()
    man = json.loads(raw)
    seen = a.manifest.parent / "dry_run.sha256"
    digest = hashlib.sha256(a.folder.encode() + b"\0" + raw).hexdigest()
    if not a.dry_run and (not seen.exists() or seen.read_text() != digest):
        sys.exit("Run --dry-run on this manifest first and show the user the result")
    country = load_country(man.get("country"))
    years = [str(y) for y in man.get("years") or []]
    if not years:
        sys.exit('manifest needs "years": the tax years of this run')
    for y in years:
        year_span(y, country)
    for it in man["files"]:
        if it["dest"] not in ("root", "trash") and it["dest"] not in years:
            sys.exit(f"{it['src']}: dest '{it['dest']}' must be root, trash or one of this run's years")
    check_scope(svc, a.folder, a.manifest.parent, man["files"], years)
    check_rows(man.get("rows", []), country)
    encoding = country.get("legacy_encoding", "cp1252")
    bases, warns = plan_names(man["files"], man.get("rows", []), country)
    tmp = a.manifest.parent / "pdf"
    dests, existing = {}, {}
    n = Counter()

    def dest_id(d):
        if d == "root":
            return a.folder
        if d not in dests:
            dests[d] = find_or_create(svc, a.folder, d, a.dry_run)
        return dests[d]

    def taken(target, name):
        if target not in existing:
            existing[target] = names_in(svc, target)
        return name in existing[target]

    log_file = RUNS / f"{datetime.now():%Y-%m-%d_%H%M%S}.log"

    def write_log(line):  # created on the first change, so a run that changes nothing isn't "the last run"
        RUNS.mkdir(parents=True, exist_ok=True)
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(line)

    def record(**e):
        write_log(json.dumps(e, ensure_ascii=False) + "\n")

    def move(meta, target, label, new_name=None):
        old = meta["parents"][0]
        rename = bool(new_name) and new_name != meta["name"]
        if old == target and not rename:
            n["skipped"] += 1
            return
        print(f"move   {meta['name']}  ->  {label}" + (f"/{new_name}" if rename else ""))
        if not a.dry_run:
            kw = {"body": {"name": new_name}} if rename else {}
            if old != target:
                kw.update(addParents=target, removeParents=old)
            svc.files().update(fileId=meta["id"], fields="id", supportsAllDrives=True, **kw).execute(num_retries=8)
            record(op="move", id=meta["id"], name=meta["name"], old_parent=old, new_parent=target,
                   **({"old_name": meta["name"], "new_name": new_name} if rename else {}))
        n["moved"] += 1

    def trash(meta, why=""):
        print(f"trash  {meta['name']}" + (f"  ({why})" if why else ""))
        n["trashed"] += 1
        if a.dry_run:
            return
        try:
            svc.files().update(fileId=meta["id"], body={"trashed": True}, fields="id",
                               supportsAllDrives=True).execute(num_retries=3)
            record(op="trash", id=meta["id"], name=meta["name"])
        except HttpError:  # not ours to trash: take it out of the folder, it stays with its owner
            old = meta["parents"][0]
            svc.files().update(fileId=meta["id"], removeParents=old, fields="id",
                               supportsAllDrives=True).execute(num_retries=8)
            record(op="unlink", id=meta["id"], name=meta["name"], old_parent=old)
            print(f"       not owned by this account - removed from the folder only: {meta['name']}")

    def upload(path, target, label, name):
        if taken(target, name):
            print(f"exists {name}  ({label})")
            n["skipped"] += 1
            return
        print(f"upload {name}  ->  {label}")
        if not a.dry_run:
            f = svc.files().create(body={"name": name, "parents": [target]},
                                   media_body=MediaFileUpload(str(path), resumable=True),
                                   fields="id", supportsAllDrives=True).execute(num_retries=8)
            record(op="upload", id=f["id"], name=name, new_parent=target)
        existing[target].add(name)
        n["uploaded"] += 1

    for item, base in zip(man["files"], bases):
        kind, ref = item["src"].split(":", 1)
        label = item["dest"]
        if label not in ("root", "trash") and not YEAR.fullmatch(label):
            sys.exit(f"unknown dest '{label}' for {item['src']} - use a year, root or trash")
        keep = label != "trash"
        if not keep and kind == "local":
            continue  # nothing to do: it was never uploaded
        target = dest_id(label) if keep else None
        if kind == "drive":
            meta = svc.files().get(fileId=ref, fields="id,name,mimeType,parents",
                                   supportsAllDrives=True).execute(num_retries=8)
            stem = base or clean(Path(meta["name"]).stem, 80)
            if not keep:
                trash(meta, item.get("reason", ""))
            elif meta["mimeType"] == FOLDER_MIME:
                move(meta, target, label)
            elif meta["mimeType"] == PDF:
                move(meta, target, label, stem + ".pdf")
            elif a.dry_run:
                print(f"to PDF {meta['name']}  ->  {label}/{stem}.pdf  (original -> trash)")
                n["converted"] += 1
            else:  # not a PDF: put a PDF copy in place, trash the original
                pdf = to_pdf(download(svc, meta, tmp), tmp, encoding)
                if pdf:
                    upload(pdf, target, label, stem + ".pdf")
                    trash(meta, "replaced by its PDF")
                    n["converted"] += 1
                else:
                    print(f"!! could not convert {meta['name']} - moved as it is")
                    move(meta, target, label, (base + Path(meta["name"]).suffix) if base else None)
                    n["unconverted"] += 1
        else:
            path = Path(ref)
            stem = base or clean(path.stem, 80)
            pdf = path if a.dry_run else to_pdf(path, tmp, encoding)
            if pdf:
                n["converted"] += path.suffix.lower() != ".pdf"
                upload(pdf, target, label, stem + ".pdf")
            else:
                print(f"!! could not convert {path.name} - uploaded as it is")
                n["unconverted"] += 1
                upload(path, target, label, stem + path.suffix)
    for w in warns:
        print("!!", w)
    print(f"{'DRY RUN - ' if a.dry_run else ''}moved={n['moved']} uploaded={n['uploaded']} "
          f"converted_to_pdf={n['converted']} not_converted={n['unconverted']} trashed={n['trashed']} "
          f"skipped={n['skipped']}")
    if a.dry_run:
        seen.write_text(digest)


if __name__ == "__main__":
    main()
