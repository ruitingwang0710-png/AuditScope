"""
ingest/reader.py - Read client spreadsheets as raw grids
========================================================
Reads .xlsx / .xls / .csv exactly as the client sent them - every sheet, every
row, before any header is recognised - so the parser can show a faithful
preview and keep the original sheet and row of every value.

  .xlsx  openpyxl: cached formula results, merged cells filled with their
         top-left value, hidden rows / columns reported (not dropped)
  .xls   xlrd: values and merged cells
  .csv   UTF-8, UTF-8 with BOM, GBK / GB18030 tried in turn; every cell kept
         as text, so account codes keep their leading zeros

Row numbers are 1-based, as Excel shows them.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
from dataclasses import dataclass, field
from datetime import date, datetime

ENCODINGS = ["utf-8-sig", "gb18030"]          # gb18030 is a superset of GBK
SUPPORTED = (".xlsx", ".xlsm", ".xls", ".csv", ".txt")
MAX_ROWS = 200_000


@dataclass
class Sheet:
    name: str
    rows: list[list]                              # rows[i] is Excel row i + 1
    hidden_rows: set[int] = field(default_factory=set)     # 1-based
    hidden_cols: set[int] = field(default_factory=set)     # 0-based
    merged: int = 0                               # merged ranges filled
    formulas_without_value: int = 0               # formulas never calculated
    encoding: str | None = None                   # csv only

    @property
    def width(self) -> int:
        return max((len(r) for r in self.rows), default=0)


@dataclass
class Workbook:
    file_name: str
    file_hash: str
    file_type: str
    sheets: list[Sheet]

    def sheet(self, name: str) -> Sheet:
        return next(s for s in self.sheets if s.name == name)


def file_hash(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _cell(v):
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == datetime.min.time() else v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    return v


def _trim(rows: list[list]) -> list[list]:
    while rows and all(v in (None, "") for v in rows[-1]):
        rows.pop()
    return rows


def _read_xlsx(content: bytes) -> list[Sheet]:
    from openpyxl import load_workbook
    values = load_workbook(io.BytesIO(content), data_only=True, read_only=False)
    formulas = load_workbook(io.BytesIO(content), data_only=False, read_only=False)
    out = []
    for ws in values.worksheets:
        fws = formulas[ws.title]
        n_rows = min(ws.max_row or 0, MAX_ROWS)
        n_cols = ws.max_column or 0
        rows = [[_cell(v) for v in r] + [None] * (n_cols - len(r)) for r in
                ws.iter_rows(min_row=1, max_row=n_rows, max_col=n_cols, values_only=True)]
        no_value = 0
        for i, r in enumerate(fws.iter_rows(min_row=1, max_row=n_rows, max_col=n_cols,
                                            values_only=True)):
            for j, f in enumerate(r):
                if isinstance(f, str) and f.startswith("=") and rows[i][j] is None:
                    no_value += 1
        merged = 0
        for rng in ws.merged_cells.ranges:
            top = rows[rng.min_row - 1][rng.min_col - 1] if rng.min_row <= n_rows else None
            for r in range(rng.min_row, min(rng.max_row, n_rows) + 1):
                for c in range(rng.min_col, min(rng.max_col, n_cols) + 1):
                    rows[r - 1][c - 1] = top
            merged += 1
        hidden_rows = {r for r, d in ws.row_dimensions.items() if d.hidden and r <= n_rows}
        hidden_cols = set()
        from openpyxl.utils import column_index_from_string
        for letter, d in ws.column_dimensions.items():
            if d.hidden:
                lo, hi = d.min or column_index_from_string(letter), d.max or \
                    column_index_from_string(letter)
                hidden_cols.update(range(lo - 1, hi))
        out.append(Sheet(ws.title, _trim(rows), hidden_rows, hidden_cols, merged, no_value))
    return out


def _read_xls(content: bytes) -> list[Sheet]:
    import xlrd
    book = xlrd.open_workbook(file_contents=content, formatting_info=False)
    out = []
    for sh in book.sheets():
        rows = []
        for r in range(min(sh.nrows, MAX_ROWS)):
            row = []
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                v = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    v = xlrd.xldate_as_datetime(v, book.datemode)
                elif cell.ctype == xlrd.XL_CELL_EMPTY:
                    v = None
                row.append(_cell(v))
            rows.append(row)
        merged = 0
        for r0, r1, c0, c1 in getattr(sh, "merged_cells", []):
            top = rows[r0][c0] if r0 < len(rows) else None
            for r in range(r0, min(r1, len(rows))):
                for c in range(c0, c1):
                    rows[r][c] = top
            merged += 1
        out.append(Sheet(sh.name, _trim(rows), merged=merged))
    return out


def decode_text(content: bytes) -> tuple[str, str]:
    """(text, encoding): UTF-8 (with or without BOM), then GB18030 / GBK."""
    for enc in ENCODINGS:
        try:
            return content.decode(enc), ("utf-8" if enc == "utf-8-sig" and not
                                         content.startswith(b"\xef\xbb\xbf") else enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Unrecognised text encoding (tried UTF-8, UTF-8 BOM, GBK/GB18030)")


def _read_csv(content: bytes, name: str) -> list[Sheet]:
    text, enc = decode_text(content)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel
    rows = [[None if v == "" else v for v in r]
            for r in csv.reader(io.StringIO(text), dialect)][:MAX_ROWS]
    return [Sheet(os.path.splitext(name)[0], _trim(rows), encoding=enc)]


def read_workbook(content: bytes, file_name: str) -> Workbook:
    ext = os.path.splitext(file_name)[1].lower()
    if ext not in SUPPORTED:
        raise ValueError(f"Unsupported file type {ext or '(none)'}: use .xlsx, .xls or .csv")
    if ext in (".xlsx", ".xlsm"):
        if not content.startswith(b"PK"):
            raise ValueError("The file is not a valid .xlsx workbook")
        sheets = _read_xlsx(content)
    elif ext == ".xls":
        if not content.startswith(b"\xd0\xcf\x11\xe0"):
            raise ValueError("The file is not a valid .xls workbook")
        sheets = _read_xls(content)
    else:
        sheets = _read_csv(content, file_name)
    return Workbook(file_name, file_hash(content), ext.lstrip("."), sheets)
