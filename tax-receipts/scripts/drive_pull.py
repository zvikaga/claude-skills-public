#!/usr/bin/env python3
"""List and download everything in a Drive folder (recursively) so it can be classified.

Usage: drive_pull.py --folder <ID> --work DIR

Writes DIR/drive/<id>_<name> (Drive allows slashes and twin names, a disk does not), DIR/drive_tree.json (id, name, path, mimeType, owner, parents,
local file), DIR/drive_text/<id>.txt and DIR/drive_img/ for files whose text is unusable.
Needs the full `drive` scope (files other people uploaded are invisible to drive.file).
"""
import argparse
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import FOLDER_MIME, extract_text, get_service, looks_garbled, render_page, safe_name  # noqa: E402
from googleapiclient.http import MediaIoBaseDownload  # noqa: E402

FIELDS = "nextPageToken, files(id,name,mimeType,size,owners(emailAddress),parents,createdTime)"


def children(svc, fid):
    out, tok = [], None
    while True:
        r = svc.files().list(q=f"'{fid}' in parents and trashed=false", fields=FIELDS, pageSize=1000,
                             pageToken=tok, supportsAllDrives=True,
                             includeItemsFromAllDrives=True).execute(num_retries=8)
        out += r["files"]
        tok = r.get("nextPageToken")
        if not tok:
            return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", required=True)
    ap.add_argument("--work", type=Path, required=True)
    a = ap.parse_args()
    svc = get_service("drive", "v3", ["drive"])
    root = a.work / "drive"
    tree = []

    def walk(fid, rel):
        for f in children(svc, fid):
            f["path"] = f"{rel}/{f['name']}"
            f["owner"] = (f.pop("owners", None) or [{}])[0].get("emailAddress")
            tree.append(f)
            if f["mimeType"] == FOLDER_MIME:
                walk(f["id"], f["path"])
            elif not f["mimeType"].startswith("application/vnd.google-apps"):
                root.mkdir(parents=True, exist_ok=True)
                dest = root / f"{f['id']}_{safe_name(f['name'])}"
                with io.FileIO(dest, "wb") as fh:
                    d = MediaIoBaseDownload(fh, svc.files().get_media(fileId=f["id"], supportsAllDrives=True))
                    done = False
                    while not done:
                        _, done = d.next_chunk()
                f["local"] = str(dest)

    walk(a.folder, "")
    (a.work / "drive_text").mkdir(parents=True, exist_ok=True)
    for f in tree:
        if "local" in f:
            p = Path(f["local"])
            t = extract_text(p)
            (a.work / "drive_text" / f"{f['id']}.txt").write_text(t, encoding="utf-8")
            f["garbled"] = p.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png", "") and looks_garbled(t)
            if f["garbled"]:
                img = render_page(p, a.work / "drive_img")
                f["image"] = str(img) if img else None
    (a.work / "drive_tree.json").write_text(json.dumps(tree, ensure_ascii=False, indent=1), encoding="utf-8")
    files = [f for f in tree if f["mimeType"] != FOLDER_MIME]
    print(f"Done. {len(files)} files in {len(tree) - len(files)} folders; "
          f"{sum(bool(f.get('garbled')) for f in files)} need the rendered image. Tree: {a.work / 'drive_tree.json'}")


if __name__ == "__main__":
    main()
