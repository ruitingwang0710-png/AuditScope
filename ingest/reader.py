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

V6.1: a file comes from outside, and one of some kilobytes can ask for any
amount of memory: packed text, one cell far away from the table, a merged range
over the whole sheet. So there is a limit on what a file unpacks to and on what
is read from it, and a file above it is refused with the reason, not cut short.
Characters nobody can see are taken out and counted: with one in it, a name no
longer matches the same name elsewhere.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from xml.parsers.expat import ParserCreate

from engines.unseen import UNSEEN

ENCODINGS = ["utf-8-sig", "gb18030"]          # gb18030 is a superset of GBK
SUPPORTED = (".xlsx", ".xlsm", ".xls", ".csv", ".txt")
MAX_ROWS = 200_000
MAX_CELLS = 8_000_000                         # 200,000 rows of 39 columns
MAX_BYTES = 300 * 1024 * 1024                 # unpacked, and the texts of all cells
MAX_MARKS = 36_000_000                        # "<" in all parts of a file: a cell has four
SMALL = {"Types", "Relationships", "workbook", "styleSheet", "coreProperties", "Properties"}
READ = SMALL | {"worksheet", "sst", "theme"}  # the parts that are read, by their first element
MAX_SMALL = 1_000_000                         # "<" in one of the first, which are slower to read
MAX_IN_ROW = 16_384 * 16                      # elements in a row: Excel has 16,384 columns
MOST_UNSEEN = 1_000                           # cells of a sheet named in Sheet.unseen
# Each comment ends at its first "-->": with ".*?" forty of them kept the program busy for days.
_ROOT = re.compile(rb"(?:\xef\xbb\xbf)?\s*(?:<\?(?:(?!\?>).)*\?>\s*|<!--(?:(?!-->).)*-->\s*)*"
                   rb"<(?:[\w.-]+:)?([A-Za-z]+)", re.S)
_LONG = re.compile(rb"<[^<]{8388608}")        # one tag or text of 8 MB; a cell has 32,767 letters
_ODD = "文件内部的内容多得不正常，没有打开。请让客户重新导出，或按月份拆成几个文件"


class Refused(ValueError):
    """A file that is not read, with the reason as the person is told it."""


@dataclass
class Sheet:
    name: str
    rows: list[list]                              # rows[i] is Excel row i + 1
    hidden_rows: set[int] = field(default_factory=set)     # 1-based
    hidden_cols: set[int] = field(default_factory=set)     # 0-based
    merged: int = 0                               # merged ranges filled
    formulas_without_value: int = 0               # formulas never calculated
    encoding: str | None = None                   # csv only
    unseen: list[str] = field(default_factory=list)        # cells that had invisible characters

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
    if isinstance(v, (int, float)) and abs(v) > 1e300:
        return str(v)                         # 1E999 is infinity: a text, not a number or a date
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    return v


def check_package(content: bytes) -> bytes:
    """Refuse a workbook that is small on the disk and huge once it is open, before anything parses
    it. A part never gives more than the size it states, so the sizes can be relied on. Returns the
    parts that are read, and those only: macros, pictures, links to other files and the hidden
    copies behind pivot tables are not even opened."""
    out, marks = io.BytesIO(), 0
    with (zipfile.ZipFile(io.BytesIO(content)) as z,
          zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as kept):
        check_sizes(z)
        for i in z.infolist():
            data = z.read(i)
            head = data[:65536]
            if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
                head = head.decode("utf-16", "ignore").encode()
            root = _ROOT.match(head)
            if not root or (what := root[1].decode()) not in READ:
                continue
            n = data.count(b"<")
            marks += n
            if marks > MAX_MARKS or n > MAX_SMALL and what in SMALL or _LONG.search(data):
                raise Refused(_ODD)
            if n > MAX_IN_ROW:
                _check_rows(data, MAX_CELLS if what == "sst" else 2 * 1_048_576)
            kept.writestr(i.filename, data)
    return out.getvalue()


def check_sizes(z: zipfile.ZipFile) -> None:
    if sum(i.file_size for i in z.infolist()) > MAX_BYTES:
        raise Refused(f"文件解压后超过 {MAX_BYTES // 1024 // 1024} MB，没有打开")
    if any(i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for i in z.infolist()):
        raise Refused("压缩方式不是 Excel 使用的，没有打开")


def _check_rows(data: bytes, most: int) -> None:
    """No row with more in it than Excel can have, and no more rows than that. openpyxl holds a
    whole row before it returns anything of it, so expat tells this, which keeps nothing."""
    depth = rows = inside = 0                 # a row is on the third level of a sheet

    def start(_name, _attrs):
        nonlocal depth, rows, inside
        depth += 1
        if depth > 3:
            inside += 1
        elif depth == 3:
            rows, inside = rows + 1, 0
        if inside > MAX_IN_ROW or rows > most:
            raise Refused(_ODD)

    def end(_name):
        nonlocal depth
        depth -= 1

    p = ParserCreate()
    p.StartElementHandler, p.EndElementHandler = start, end
    p.Parse(data, True)


class Limits:
    """What one file may take in the memory: cells, with the blanks between them, and letters."""

    def __init__(self):
        self.cells = self.letters = 0

    def spend(self, cells: int, letters: int = 0) -> None:
        self.cells += cells
        self.letters += letters
        if self.cells > MAX_CELLS:
            raise Refused(f"单元格超过 {MAX_CELLS:,} 个（包括表格与远处单元格之间的空白），没有读取。"
                             "请删除表格以外的内容，或按月份拆成几个文件")
        if self.letters > MAX_BYTES:
            raise Refused("单元格里的文字多得不正常，没有读取")


class _Grid:
    """The cells of one sheet. Rows are as long as their own last value until the end."""

    def __init__(self, left: Limits):
        self.rows: list[list] = []
        self.left, self.filled, self.unseen = left, 0, []

    def put(self, row: int, col: int, v) -> None:
        """row, col: from 1. None is not put."""
        if row > MAX_ROWS:
            raise Refused(f"第 {row:,} 行还有内容，超过上限 {MAX_ROWS:,} 行，没有读取。"
                             "请按月份或公司拆成几个文件")
        if isinstance(v, str):
            self.left.spend(0, len(v))
            if not v.isascii() or not v.isprintable():
                seen = UNSEEN.sub("", v)
                if seen != v:
                    v = seen
                    if len(self.unseen) < MOST_UNSEEN:
                        self.unseen.append(f"{_letters(col)}{row}")
        if row > len(self.rows):
            self.left.spend(row - len(self.rows))
            self.rows += [[] for _ in range(row - len(self.rows))]
        line = self.rows[row - 1]
        if col > len(line):
            self.left.spend(col - len(line))
            line += [None] * (col - len(line))
        line[col - 1] = _cell(v)
        self.filled += 1

    def merge(self, r0: int, r1: int, c0: int, c1: int) -> None:
        """Fill a merged range (from 1, both ends included) as far as the table goes."""
        r1, c1 = min(r1, len(self.rows)), min(c1, self.width())
        if r0 > r1 or c0 > c1:
            return
        self.left.spend((r1 - r0 + 1) * (c1 - c0 + 1))
        first = self.rows[r0 - 1]
        top = first[c0 - 1] if c0 <= len(first) else None
        for line in self.rows[r0 - 1:r1]:
            if c1 > len(line) and top is not None:
                line += [None] * (c1 - len(line))
            line[c0 - 1:c1] = [top] * len(line[c0 - 1:c1])

    def width(self) -> int:
        return max(map(len, self.rows), default=0)

    def table(self) -> list[list]:
        """All rows of one length, unless a few cells far away would make most of it blank."""
        while self.rows and all(v in (None, "") for v in self.rows[-1]):
            self.rows.pop()
        wide = self.width()
        if wide * len(self.rows) <= max(4 * self.filled, 500_000):
            self.left.spend(wide * len(self.rows) - sum(map(len, self.rows)))
            for line in self.rows:
                line += [None] * (wide - len(line))
        return self.rows


def _letters(col: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(col)


def _read_xlsx(content: bytes) -> list[Sheet]:
    from openpyxl import load_workbook
    content, left = check_package(content), Limits()
    wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
    try:
        sheets = [_xlsx_sheet(ws, left) for ws in wb.worksheets]
    finally:
        wb.close()
    if not sheets:
        raise Refused("文件里没有可以读取的工作表")
    return sheets


def _xlsx_sheet(ws, left: Limits) -> Sheet:
    """One sheet, a row at a time with openpyxl's own parser: its worksheet object would make a
    cell for every place between the table and its last cell."""
    from xml.etree.ElementTree import iterparse

    from openpyxl.utils import range_boundaries
    from openpyxl.worksheet._reader import (COL_TAG, FORMULA_TAG, MERGE_TAG, ROW_TAG,
                                            WorkSheetParser)
    book, grid = ws.parent, _Grid(left)
    merged, hidden_rows, hidden, no_value = [], set(), [], 0
    with ws._get_source() as src:
        p = WorkSheetParser(src, ws._shared_strings, data_only=True, epoch=book.epoch,
                            date_formats=book._date_formats,
                            timedelta_formats=book._timedelta_formats)
        for _end, el in iterparse(src):
            if el.tag == ROW_TAG:
                n, cells = p.parse_row(el)
                if el.get("hidden") in ("1", "true"):
                    hidden_rows.add(n)
                for cell, x in zip(cells, el):
                    if cell["value"] is not None:
                        grid.put(cell["row"], cell["column"], cell["value"])
                    elif x.find(FORMULA_TAG) is not None:
                        no_value += 1
                el.clear()
            elif el.tag == COL_TAG and el.get("hidden") in ("1", "true"):
                hidden.append((int(el.get("min")), int(el.get("max"))))
            elif el.tag == MERGE_TAG:
                merged = [m.get("ref") for m in el]
    for ref in merged:
        c0, r0, c1, r1 = range_boundaries(ref)
        grid.merge(r0, r1, c0, c1)
    rows, wide = grid.table(), grid.width()
    return Sheet(ws.title, rows, {r for r in hidden_rows if r <= len(rows)},
                 {j for lo, hi in hidden for j in range(lo - 1, min(hi, wide))},
                 len(merged), no_value, unseen=grid.unseen)


def _read_xls(content: bytes) -> list[Sheet]:
    import xlrd
    book = xlrd.open_workbook(file_contents=content, formatting_info=False, ragged_rows=True)
    out, left = [], Limits()
    for sh in book.sheets():
        grid = _Grid(left)
        for r in range(sh.nrows):
            for c in range(sh.row_len(r)):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    grid.put(r + 1, c + 1, xlrd.xldate_as_datetime(cell.value, book.datemode))
                elif cell.ctype != xlrd.XL_CELL_EMPTY:
                    grid.put(r + 1, c + 1, cell.value)
        merged = getattr(sh, "merged_cells", [])
        for r0, r1, c0, c1 in merged:
            grid.merge(r0 + 1, r1, c0 + 1, c1)
        out.append(Sheet(sh.name, grid.table(), merged=len(merged), unseen=grid.unseen))
    return out


def decode_text(content: bytes) -> tuple[str, str]:
    """(text, encoding): UTF-8 (with or without BOM), then GB18030 / GBK."""
    for enc in ENCODINGS:
        try:
            return content.decode(enc), ("utf-8" if enc == "utf-8-sig" and not
                                         content.startswith(b"\xef\xbb\xbf") else enc)
        except UnicodeDecodeError:
            continue
    raise Refused("Unrecognised text encoding (tried UTF-8, UTF-8 BOM, GBK/GB18030)")


def _read_csv(content: bytes, name: str) -> list[Sheet]:
    text, enc = decode_text(content)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel
    grid = _Grid(Limits())
    for i, r in enumerate(csv.reader(io.StringIO(text), dialect), 1):
        for j, v in enumerate(r, 1):
            if v != "":
                grid.put(i, j, v)
    return [Sheet(os.path.splitext(name)[0], grid.table(), encoding=enc, unseen=grid.unseen)]


def read_workbook(content: bytes, file_name: str) -> Workbook:
    ext = os.path.splitext(file_name)[1].lower()
    if ext not in SUPPORTED:
        raise Refused(f"Unsupported file type {ext or '(none)'}: use .xlsx, .xls or .csv")
    if ext in (".xlsx", ".xlsm") and not content.startswith(b"PK"):
        raise Refused("The file is not a valid .xlsx workbook")
    if ext == ".xls" and not content.startswith(b"\xd0\xcf\x11\xe0"):
        raise Refused("The file is not a valid .xls workbook")
    try:
        sheets = (_read_xlsx(content) if ext in (".xlsx", ".xlsm") else
                  _read_xls(content) if ext == ".xls" else _read_csv(content, file_name))
    except Refused:
        raise
    except Exception as e:                    # noqa: BLE001 - a damaged file fails anywhere
        raise Refused(f"文件已损坏，或者不是有效的 {ext} 文件（{type(e).__name__}）") from e
    return Workbook(file_name, file_hash(content), ext.lstrip("."), sheets)
