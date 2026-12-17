"""Profile the raw SEC Registered Investment Adviser files.

For every monthly file in the raw folder, record the file format, sheet name,
row count, column count and the full list of column headers. Output is a JSON
file used to plan the column mapping in the parse step.

Usage: python pipeline/profile_raw.py <raw_dir> <output_json>
"""
import csv
import io
import json
import sys
import zipfile
from pathlib import Path

import openpyxl


def profile_csv(fh):
    text = io.TextIOWrapper(fh, encoding="latin-1", newline="")
    reader = csv.reader(text)
    header = next(reader)
    n_rows = sum(1 for _ in reader)
    return [{"sheet": None, "columns": header, "n_rows": n_rows}]


def profile_xlsx(fh):
    wb = openpyxl.load_workbook(fh, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = ws.iter_rows(values_only=True)
        header = [("" if c is None else str(c)) for c in next(rows, [])]
        n_rows = sum(1 for r in rows if any(v is not None for v in r))
        out.append({"sheet": ws.title, "columns": header, "n_rows": n_rows})
    wb.close()
    return out


def profile_file(path: Path):
    inner = None
    if path.suffix.lower() == ".zip":
        zf = zipfile.ZipFile(path)
        inner = zf.namelist()[0]
        fh = zf.open(inner)
        kind = Path(inner).suffix.lower()
        if kind == ".xlsx":
            fh = io.BytesIO(fh.read())
    else:
        fh = open(path, "rb")
        kind = path.suffix.lower()
    sheets = profile_csv(fh) if kind == ".csv" else profile_xlsx(fh)
    return {"file": path.name, "month": path.name[:7], "inner_file": inner,
            "format": kind.lstrip("."), "sheets": sheets}


def main():
    raw_dir, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    results = []
    for path in sorted(raw_dir.iterdir()):
        if path.suffix.lower() not in (".zip", ".xlsx"):
            continue
        r = profile_file(path)
        s = r["sheets"][0]
        print(f"{r['month']}  {r['format']:4}  rows={s['n_rows']:>6}  cols={len(s['columns']):>4}  sheets={len(r['sheets'])}", flush=True)
        results.append(r)
    out_path.write_text(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
