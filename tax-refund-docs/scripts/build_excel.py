#!/usr/bin/env python3
"""Build the summary Excel from the manifest rows and put it in the Drive folder (replacing the
contents of a same-named file there, so the link stays the same).

Usage: build_excel.py --manifest manifest.json --out "DIR/<name>.xlsx" [--folder <ID>]
                      [--title SHEET="..." ...] [--rtl]
                      [--headers YEAR ORG SUM] [--total-label "..."] [--unknown-note "..."]

manifest: {"country": "israel", "rows": [{"sheet": "<sheet key>", "year": 2024, "org": "...",
           "sum": 180.0 | null, "note": "optional cell comment"}, ...]}
Sheets, their order, default titles and the currency come from the country file.
Rows with the same sheet/year/org are summed (monthly receipts -> one line); notes are joined.
A null sum stays blank (amount unknown). Sheets marked "totals" get a total per year.
Lines are ordered by year, then largest sum first; apply.py numbers the files in the same order.
"""
import argparse
import json
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font

sys.path.insert(0, str(Path(__file__).parent))
from common import aggregate, check_rows, get_service, load_country  # noqa: E402

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--folder", help="Drive folder to put the Excel in (top level)")
    ap.add_argument("--title", action="append", default=[], metavar="SHEET=TITLE", help="sheet title in the user's language")
    ap.add_argument("--rtl", action="store_true", help="right-to-left sheets (Hebrew/Arabic)")
    ap.add_argument("--headers", nargs=3, default=["Year", "Organization", "Sum"], metavar=("YEAR", "ORG", "SUM"),
                    help="column headers, in the user's language")
    ap.add_argument("--total-label", default="Total", help='label of the per-year total lines, e.g. סה"כ')
    ap.add_argument("--unknown-note", default="Amount unknown.", help="cell comment for a blank sum without a note")
    a = ap.parse_args()
    man = json.loads(a.manifest.read_text(encoding="utf-8"))
    rows, country = man["rows"], load_country(man.get("country"))
    check_rows(rows, country)
    fmt, titles = country["currency_format"], dict(t.split("=", 1) for t in a.title)
    if set(titles) - {s["key"] for s in country["sheets"]}:
        sys.exit(f"--title: unknown sheet in {', '.join(titles)}")

    wb = Workbook()
    wb.remove(wb.active)
    for sheet in country["sheets"]:
        agg = aggregate(rows, sheet["key"])
        if not agg:
            continue
        ws = wb.create_sheet(titles.get(sheet["key"], sheet["title"]))
        ws.sheet_view.rightToLeft = a.rtl
        ws.append(a.headers)
        for c in ws[1]:
            c.font = Font(bold=True)
        for (year, org), (s, notes) in agg:
            ws.append([int(year) if year.isdigit() else year, org, s])
            ws.cell(ws.max_row, 2).data_type = "s"  # text, even if a sender's name starts like a formula
            ws.cell(ws.max_row, 3).number_format = fmt
            if notes or s is None:
                ws.cell(ws.max_row, 3).comment = Comment("\n".join(notes) or a.unknown_note, "tax-refund-docs")
        if sheet.get("totals"):
            lines = [k[0] for k, _ in agg]
            ws.append([])
            for y in sorted(set(lines)):  # lines are sorted by year, so each year is one block
                top = lines.index(y) + 2
                ws.append([int(y) if y.isdigit() else y, f"{a.total_label} {y}", f"=SUM(C{top}:C{top + lines.count(y) - 1})"])
                for c in ws[ws.max_row]:
                    c.font = Font(bold=True)
                ws.cell(ws.max_row, 3).number_format = fmt
        ws.column_dimensions["A"].width = 8
        ws.column_dimensions["B"].width = 60
        ws.column_dimensions["C"].width = 14
    a.out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(a.out)
    print("saved", a.out)

    if a.folder:
        from googleapiclient.http import MediaFileUpload
        svc = get_service("drive", "v3", ["drive"])
        name = a.out.name.replace("\\", "\\\\").replace("'", "\\'")
        q = f"'{a.folder}' in parents and name='{name}' and trashed=false"
        hit = svc.files().list(q=q, fields="files(id)", supportsAllDrives=True,
                               includeItemsFromAllDrives=True).execute(num_retries=8)["files"]
        media = MediaFileUpload(str(a.out), mimetype=XLSX)
        if hit:
            svc.files().update(fileId=hit[0]["id"], media_body=media, fields="id",
                               supportsAllDrives=True).execute(num_retries=8)
            print("updated in Drive", hit[0]["id"])
        else:
            f = svc.files().create(body={"name": a.out.name, "parents": [a.folder]}, media_body=media,
                                   fields="id", supportsAllDrives=True).execute(num_retries=8)
            print("created in Drive", f["id"])


if __name__ == "__main__":
    main()
