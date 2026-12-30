#!/usr/bin/env python3
"""Build the summary Excel from the manifest rows and put it in the Drive folder (replacing the
contents of a same-named file there, so the link stays the same).

Usage: build_excel.py --manifest manifest.json --out "DIR/<name>.xlsx" [--folder <ID>]
                      [--donations-title "..."] [--insurance-title "..."] [--rtl]
                      [--headers YEAR ORG SUM] [--total-label "..."] [--unknown-note "..."]

manifest rows: [{"sheet": "donations"|"insurance", "year": 2024, "org": "...", "sum": 180.0 | null,
                 "note": "optional cell comment"}, ...]
Rows with the same sheet/year/org are summed (monthly receipts -> one line); notes are joined.
A null sum stays blank (amount unknown). Donations get per-year SUMIF totals.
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
from common import aggregate, get_service  # noqa: E402

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FMT = '#,##0.##" ₪"'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--folder", help="Drive folder to put the Excel in (top level)")
    ap.add_argument("--donations-title", default="Donations")
    ap.add_argument("--insurance-title", default="Insurance & Pension")
    ap.add_argument("--rtl", action="store_true", help="right-to-left sheets (Hebrew/Arabic)")
    ap.add_argument("--headers", nargs=3, default=["Year", "Organization", "Sum"], metavar=("YEAR", "ORG", "SUM"),
                    help="column headers, in the user's language")
    ap.add_argument("--total-label", default="Total", help='label of the per-year total lines, e.g. סה"כ')
    ap.add_argument("--unknown-note", default="Amount unknown.", help="cell comment for a blank sum without a note")
    a = ap.parse_args()
    rows = json.loads(a.manifest.read_text(encoding="utf-8"))["rows"]

    wb = Workbook()
    wb.remove(wb.active)
    for key, title in {"donations": a.donations_title, "insurance": a.insurance_title}.items():
        agg = aggregate(rows, key)
        if not agg:
            continue
        ws = wb.create_sheet(title)
        ws.sheet_view.rightToLeft = a.rtl
        ws.append(a.headers)
        for c in ws[1]:
            c.font = Font(bold=True)
        for (year, org), (s, notes) in agg:
            ws.append([year, org, s])
            ws.cell(ws.max_row, 2).data_type = "s"  # text, even if a sender's name starts like a formula
            ws.cell(ws.max_row, 3).number_format = FMT
            if notes or s is None:
                ws.cell(ws.max_row, 3).comment = Comment("\n".join(notes) or a.unknown_note, "tax-receipts")
        if key == "donations":
            n = ws.max_row
            ws.append([])
            for y in sorted({k[0] for k, _ in agg}):
                ws.append([y, f"{a.total_label} {y}", f"=SUMIF(A2:A{n},{y},C2:C{n})"])
                for c in ws[ws.max_row]:
                    c.font = Font(bold=True)
                ws.cell(ws.max_row, 3).number_format = FMT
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
