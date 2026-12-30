"""V6.1: what a client's file may ask of the computer. An ordinary workbook is read as Excel shows
it; one that is made to fill the memory or to hide something is refused, or said."""
import datetime as dt
import io
import random
import time
import zipfile

import pytest
from openpyxl import Workbook, load_workbook

import exports
import pages_cn
from engines import docx
from engines.unseen import UNSEEN, plain
from ingest import reader
from ingest.reader import Refused
from test_v561_choices import _open
from test_v562_once import press, upload
from test_v57_access_pages import shown

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
SST = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml")


def package(parts: dict[str, bytes]) -> bytes:
    """A workbook of one sheet, with these parts added or put in place of its own."""
    first, out = io.BytesIO(), io.BytesIO()
    Workbook().save(first)
    with zipfile.ZipFile(first) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        have = {n: src.read(n) for n in src.namelist()} | parts
        types = "[Content_Types].xml"
        if "xl/sharedStrings.xml" in parts:
            more = f'<Override PartName="/xl/sharedStrings.xml" ContentType="{SST}"/></Types>'
            have[types] = have[types].replace(b"</Types>", more.encode())
        for n, data in have.items():
            z.writestr(n, data)
    return out.getvalue()


def sheet(rows: str, after: str = "") -> dict[str, bytes]:
    return {"xl/worksheets/sheet1.xml":
            f'<worksheet xmlns="{NS}"><sheetData>{rows}</sheetData>{after}</worksheet>'.encode()}


def cell(ref: str, v="1") -> str:
    return f'<row r="{ref.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")}"><c r="{ref}"><v>{v}</v></c></row>'


def read(content: bytes, name: str = "a.xlsx") -> reader.Sheet:
    return reader.read_workbook(content, name).sheets[0]


TEN = "".join(cell(f"A{r}", r) for r in range(1, 11))


# ----------------------------------------------------------------- ordinary files
def _value(rnd):
    return rnd.choice([
        None, None, "", "银行存款", " x ", "1002", 1002, 12.5, 3.0, -0.0, 1e20, True, "全角（）", "a\nb",
        dt.date(2026, 5, 1), dt.datetime(2026, 5, 1, 13, 5), dt.time(9, 30), dt.timedelta(hours=30),
        "=SUM(A1:A2)", "#N/A", "'0012", 10 ** 17, "R&D <1>"])


def _random_book(rnd) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for s in range(rnd.randint(1, 3)):
        ws = wb.create_sheet(f"表{s}")
        for _ in range(rnd.randint(0, 25)):
            ws.append([_value(rnd) for _ in range(rnd.randint(0, 9))])
        for _ in range(rnd.randint(0, 2)):
            r, c = rnd.randint(1, 20), rnd.randint(1, 8)
            box = (c, r, c + rnd.randint(0, 3), r + rnd.randint(0, 3))
            if all(box[2] < m.min_col or m.max_col < box[0] or box[3] < m.min_row
                   or m.max_row < box[1] for m in ws.merged_cells.ranges):
                ws.merge_cells(None, box[1], box[0], box[3], box[2])
        for _ in range(rnd.randint(0, 3)):
            ws.row_dimensions[rnd.randint(1, 30)].hidden = True
        ws.column_dimensions["ABCDEFGHIJKL"[rnd.randint(0, 11)]].hidden = rnd.random() < .5
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _short(rows: list) -> list:
    """Without what is blank at the end of a row and below the table."""
    out = []
    for r in rows:
        r = [*r]
        while r and r[-1] in (None, ""):
            r.pop()
        out.append(r)
    while out and not out[-1]:
        out.pop()
    return out


def test_ordinary_workbooks_are_read_as_excel_shows_them():
    """Against openpyxl's own way of reading, which lays out the whole sheet."""
    rnd, merged, hidden = random.Random(61), 0, 0
    for _ in range(80):
        content = _random_book(rnd)
        got = reader.read_workbook(content, "a.xlsx").sheets
        for ws, sh in zip(load_workbook(io.BytesIO(content), data_only=True), got, strict=True):
            rows = _short([[reader._cell(c.value) for c in r] for r in ws.iter_rows()])
            wide = max(map(len, rows), default=0)
            rows = [r + [None] * (wide - len(r)) for r in rows]
            for m in ws.merged_cells.ranges:             # filled as far as the table goes
                if m.min_row <= len(rows) and m.min_col <= wide:
                    top = rows[m.min_row - 1][m.min_col - 1]
                    for r in rows[m.min_row - 1:m.max_row]:
                        r[m.min_col - 1:m.max_col] = [top] * len(r[m.min_col - 1:m.max_col])
                    merged += top not in (None, "")
            now = _short(sh.rows)
            assert now == _short(rows)
            assert [[type(v) for v in r] for r in now] == [[type(v) for v in r]
                                                           for r in _short(rows)]
            assert sh.name == ws.title and sh.merged == len(ws.merged_cells.ranges)
            assert {r for r in sh.hidden_rows if r <= len(now)} == {
                r for r, d in ws.row_dimensions.items() if d.hidden and r <= len(now)}
            assert all(ws.column_dimensions[reader._letters(j + 1)].hidden for j in sh.hidden_cols)
            hidden += len(sh.hidden_cols) + len(sh.hidden_rows)
            assert not sh.unseen
    assert merged > 20 and hidden > 20


def test_the_texts_that_excel_keeps_apart():
    """Most programs store texts in a list of their own, in pieces and with how they are read."""
    strings = (f'<sst xmlns="{NS}"><si><t>银行</t></si><si><r><t>存</t></r><r><t xml:space="preserve">'
               '款 </t></r><rPh sb="0" eb="1"><t>cun</t></rPh></si></sst>').encode()
    rows = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c>'
            '<c r="C1" t="inlineStr"><is><t>摘要</t></is></c><c r="D1" t="b"><v>1</v></c>'
            '<c r="E1" t="str"><f>A1</f><v>算出</v></c><c r="F1" t="e"><v>#REF!</v></c></row>')
    sh = read(package(sheet(rows) | {"xl/sharedStrings.xml": strings}))
    assert sh.rows == [["银行", "存款 ", "摘要", True, "算出", "#REF!"]]


def test_a_formula_that_was_never_calculated():
    sh = read(package(sheet('<row r="1"><c r="A1"><v>1</v></c><c r="B1"><f>A1</f></c>'
                            '<c r="C1"><f>A1</f><v>2</v></c></row>')))
    assert sh.rows == [[1, None, 2]] and sh.formulas_without_value == 1


def test_merged_and_hidden_only_as_far_as_the_table_goes():
    sh = read(package(sheet(TEN, '<mergeCells count="2"><mergeCell ref="A1:XFD1"/>'
                                 '<mergeCell ref="C2:D1048576"/></mergeCells>')))
    assert len(sh.rows) == 10 and sh.width == 1 and sh.merged == 2
    whole = (f'<worksheet xmlns="{NS}"><cols><col min="2" max="16384" hidden="1"/></cols>'
             f'<sheetData>{TEN}<row r="1048576" hidden="1"/></sheetData></worksheet>')
    sh = read(package({"xl/worksheets/sheet1.xml": whole.encode()}))
    assert sh.hidden_cols == set() and sh.hidden_rows == set() and len(sh.rows) == 10


# ----------------------------------------------------------------- files that ask for too much
def test_a_cell_far_away_costs_nothing():
    t = time.process_time()
    sh = read(package(sheet(TEN + cell("ALL4000"))))     # 41 s and 1.9 GB with V6.0
    assert len(sh.rows) == 4000 and sum(map(len, sh.rows)) == 10 + 1000 and sh.width == 1000
    assert sh.rows[3999][999] == 1 and time.process_time() - t < 2
    sh = read(package(sheet(cell("A1") + cell("Z100"))))                    # near: a full table
    assert [len(r) for r in sh.rows] == [26] * 100


@pytest.mark.parametrize("rows, says", [
    (cell("A200001"), "第 200,001 行还有内容，超过上限 200,000 行"),
    (cell("XFD1048576"), "第 1,048,576 行还有内容"),
    ("".join(cell(f"XFD{r}") for r in range(1, 520)), "单元格超过 8,000,000 个")])
def test_more_than_can_be_read_is_refused(rows, says):
    with pytest.raises(Refused, match=says):
        read(package(sheet(rows)))


def test_the_limits_leave_room_for_large_ledgers(monkeypatch):
    assert reader.MAX_ROWS == 200_000 and reader.MAX_CELLS == 200_000 * 40
    monkeypatch.setattr(reader, "MAX_ROWS", 300)
    line = "<c><v>2</v></c>" * 12
    rows = "".join(f'<row r="{r}">{line}</row>' for r in range(1, 301))
    assert len(read(package(sheet(rows))).rows) == 300
    text = ("1002,a,1\n" * 300).encode()
    assert len(read(text, "a.csv").rows) == 300
    with pytest.raises(Refused, match="第 301 行"):
        read(package(sheet(rows + f'<row r="301">{line}</row>')))
    with pytest.raises(Refused, match="第 301 行"):
        read(text + b"1002,a,1\n", "a.csv")


def test_the_limit_counts_all_sheets_and_the_merged_ranges(monkeypatch):
    monkeypatch.setattr(reader, "MAX_CELLS", 1000)
    wb = Workbook()
    for ws in (wb.active, wb.create_sheet("二")):
        for _ in range(60):
            ws.append([1] * 10)
    out = io.BytesIO()
    wb.save(out)
    with pytest.raises(Refused, match="单元格超过 1,000 个"):
        read(out.getvalue())
    again = "".join('<mergeCell ref="A1:A10"/>' for _ in range(200))        # 2,000 cells to fill
    with pytest.raises(Refused, match="单元格超过 1,000 个"):
        read(package(sheet(TEN, f"<mergeCells>{again}</mergeCells>")))


def test_the_limit_counts_blank_rows_and_marks(monkeypatch):
    """A row far down costs what lies between, and all parts together may not have more marks than
    a large ledger has."""
    far = package(sheet('<row r="1"><c r="A1"><v>1</v></c><c r="C1"><v>1</v></c></row>'
                        + cell("A200000")))
    assert len(read(far).rows) == 200_000
    monkeypatch.setattr(reader, "MAX_CELLS", 100_000)
    with pytest.raises(Refused, match="单元格超过 100,000 个"):
        read(far)
    monkeypatch.undo()
    many = package(sheet("".join(cell(f"A{r}") for r in range(1, 401))))         # 6 marks each
    monkeypatch.setattr(reader, "MAX_MARKS", 2_000)
    with pytest.raises(Refused, match="多得不正常"):
        read(many)
    monkeypatch.setattr(reader, "MAX_MARKS", 3_000)
    assert len(read(many).rows) == 400


def test_a_found_file_has_the_same_limits(monkeypatch):
    """Module 13 looks into any file that somebody found: into a Word file, too."""
    text = b"<w:document>" + b"<w:p>AS-2026</w:p>" * 20_000 + b"</w:document>"
    word = package({docx.BODY: text})
    book = package(sheet("".join(cell(f"A{r}") for r in range(1, 401))))
    assert exports.concerns(word, "a.docx") and exports.concerns(book, "a.xlsx")
    monkeypatch.setattr(reader, "MAX_CELLS", 700)
    with pytest.raises(ValueError, match="单元格超过 700 个"):
        exports.concerns(book, "a.xlsx")
    monkeypatch.setattr(reader, "MAX_BYTES", 200_000)
    with pytest.raises(ValueError, match="文件解压后超过"):
        exports.concerns(word, "a.docx")


def test_the_same_long_text_in_many_cells(monkeypatch):
    monkeypatch.setattr(reader, "MAX_BYTES", 2_000_000)
    strings = f'<sst xmlns="{NS}"><si><t>{"a" * 30_000}</t></si></sst>'.encode()
    rows = "".join(f'<row r="{r}"><c r="A{r}" t="s"><v>0</v></c></row>' for r in range(1, 101))
    with pytest.raises(Refused, match="文字多得不正常"):  # 3 MB from a file of a few KB
        read(package(sheet(rows) | {"xl/sharedStrings.xml": strings}))


@pytest.mark.parametrize("rows", [
    '<row r="1">' + "<c/>" * 300_000 + "</row>",         # a row with more than Excel has columns
    "<row/>" * 2_200_000])                               # more rows than Excel has
def test_rows_that_excel_cannot_have(rows):
    t = time.process_time()
    with pytest.raises(Refused, match="多得不正常"):
        read(package(sheet(rows)))
    assert time.process_time() - t < 8


@pytest.mark.parametrize("part, data", [
    ("xl/worksheets/sheet1.xml", sheet('<row r="1"><c r="A1" t="' + "x" * 9_000_000 + '"/></row>')
                                 ["xl/worksheets/sheet1.xml"]),
    ("xl/styles.xml", f'<styleSheet xmlns="{NS}"><cellXfs>'.encode() + b"<xf/>" * 1_000_001
                      + b"</cellXfs></styleSheet>")])
def test_parts_that_are_slow_to_read(part, data):
    with pytest.raises(Refused, match="多得不正常"):
        read(package(sheet(TEN) | {part: data}))


def test_what_a_file_unpacks_to(monkeypatch):
    small = package(sheet(TEN))
    monkeypatch.setattr(reader, "MAX_BYTES", 200_000)
    assert len(read(small).rows) == 10
    with pytest.raises(Refused, match="文件解压后超过"):
        read(package(sheet(TEN) | {"xl/media/x.bin": b"\0" * 200_000}))
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(small)) as src, zipfile.ZipFile(
            out, "w", zipfile.ZIP_BZIP2) as z:
        for n in src.namelist():
            z.writestr(n, src.read(n))
    with pytest.raises(Refused, match="压缩方式"):
        read(out.getvalue())


def test_the_first_element_is_found_in_a_moment():
    """Forty comments and no element behind them kept the first version of it busy for days."""
    comments = b"<!-- a - > -->" * 40 + b"<!-- <row> -->" * 3000
    data = b'\xef\xbb\xbf<?xml version="1.0"?>\n' + comments
    t = time.process_time()
    whole = data + sheet(TEN)["xl/worksheets/sheet1.xml"]
    assert len(read(package({"xl/worksheets/sheet1.xml": whole})).rows) == 10
    for odd in (data + b"<!DOCTYPE a>", data, b"<!-- a" * 20_000, b"<?a" * 20_000,
                b" " * 60_000 + b"<!"):
        assert reader._ROOT.match(odd) is None
    assert time.process_time() - t < 2


# ----------------------------------------------------------------- what is not opened at all
def test_only_the_parts_with_the_table_are_passed_on():
    more = {"xl/vbaProject.bin": b"\xd0\xcf\x11\xe0macro", "xl/media/image1.png": b"\x89PNG",
            "xl/externalLinks/externalLink1.xml": f'<externalLink xmlns="{NS}"/>'.encode(),
            "xl/drawings/drawing1.xml": b"<xdr:wsDr xmlns:xdr='x'/>",
            "customXml/item1.xml": b"<a/>",
            "xl/connections.xml": f'<connections xmlns="{NS}"/>'.encode(),
            "xl/pivotCache/pivotCacheRecords1.xml": (
                f'<pivotCacheRecords xmlns="{NS}">' + "<r/>" * 1_100_000
                + "</pivotCacheRecords>").encode(),
            "xl/embeddings/oleObject1.bin": b"\0" * 10}
    content = package(sheet(TEN) | more)
    with zipfile.ZipFile(io.BytesIO(reader.check_package(content))) as z:
        kept = z.namelist()
    assert not {*more} & {*kept}
    assert sorted(kept) == ["[Content_Types].xml", "_rels/.rels", "docProps/app.xml",
                            "docProps/core.xml", "xl/_rels/workbook.xml.rels", "xl/styles.xml",
                            "xl/theme/theme1.xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml"]
    assert len(read(content).rows) == 10                 # large or odd: no reason to refuse it


def test_a_sheet_in_other_spellings():
    part = "xl/worksheets/sheet1.xml"
    x = (f'<!-- a > b --><x:worksheet xmlns:x="{NS}"><x:sheetData><x:row r="1"><x:c r="A1">'
         '<x:v>7</x:v></x:c></x:row></x:sheetData></x:worksheet>')
    assert read(package({part: x.encode()})).rows == [[7]]
    wide = '<?xml version="1.0" encoding="UTF-16"?>' + sheet(TEN)[part].decode()
    assert len(read(package({part: wide.encode("utf-16")})).rows) == 10


# ----------------------------------------------------------------- damaged files, other formats
GOOD = package(sheet(TEN))


@pytest.mark.parametrize("content, name, says", [
    (b"PK\x03\x04 nothing more", "a.xlsx", "文件已损坏"),
    (GOOD[:len(GOOD) // 2], "a.xlsx", "文件已损坏"),
    (package({"xl/worksheets/sheet1.xml": b"<worksheet><sheetData><row>"}), "a.xlsx", "文件已损坏"),
    (package(sheet('<row r="1"><c r="A1" t="s"><v>99</v></c></row>')), "a.xlsx", "文件已损坏"),
    (package({"xl/workbook.xml": f'<workbook xmlns="{NS}"/>'.encode()}), "a.xlsx", "文件"),
    (b"\xd0\xcf\x11\xe0" + b"\0" * 600, "a.xls", "文件已损坏"),
    (b"a,b", "a.xlsx", "not a valid .xlsx"), (GOOD, "a.xls", "not a valid .xls"),
    (GOOD, "a.pdf", "Unsupported file type .pdf"), (b"\xff\xfe\xff\xff\xff", "a.csv", "encoding")])
def test_a_file_that_is_not_what_it_says(content, name, says):
    """One reason a person can read, whatever has failed; every page shows a ValueError so."""
    with pytest.raises(Refused, match=says):
        reader.read_workbook(content, name)
    assert issubclass(Refused, ValueError)


class _Old:
    """What xlrd hands over for one sheet of an .xls file."""
    name, merged_cells = "表", [(0, 1, 0, 3), (4, 60_000, 200, 256)]

    def __init__(self, rows):
        self.rows, self.nrows = rows, len(rows)

    def row_len(self, r):
        return len(self.rows[r])

    def cell(self, r, c):
        import xlrd
        v = self.rows[r][c]
        kind = xlrd.XL_CELL_EMPTY if v is None else xlrd.XL_CELL_DATE if v == 46143.0 else \
            xlrd.XL_CELL_TEXT if isinstance(v, str) else xlrd.XL_CELL_NUMBER
        return xlrd.sheet.Cell(kind, v)


def test_an_old_workbook_has_the_same_limits(monkeypatch):
    import xlrd
    rows = [["甲\u200b公司", None, "x"], [46143.0, 5.0, 2.5], [None] * 3]
    monkeypatch.setattr(xlrd, "open_workbook", lambda **kw: type("B", (), {
        "sheets": lambda self: [_Old(rows)], "datemode": 0})())
    old = b"\xd0\xcf\x11\xe0"
    sh = read(old, "a.xls")
    assert sh.rows == [["甲公司"] * 3, ["2026-05-01", 5, 2.5]] and sh.unseen == ["A1"]
    monkeypatch.setattr(reader, "MAX_CELLS", 5)
    with pytest.raises(Refused, match="单元格超过 5 个"):
        read(old, "a.xls")


def test_a_number_that_is_no_number():
    """1E999 is infinity: with it every total of the file would be infinity, too."""
    sh = read(package(sheet('<row r="1"><c r="A1"><v>1E999</v></c><c r="B1"><v>-1E999</v></c>'
                            '<c r="C1"><v>1E15</v></c></row>')))
    assert sh.rows[0][:2] == ["inf", "-inf"] and sh.rows[0][2] == 1e15


# ----------------------------------------------------------------- characters nobody sees
def test_what_nobody_sees_is_taken_out_and_said():
    rows = "".join(f'<row r="{r}"><c r="B{r}" t="inlineStr"><is><t>{t}</t></is></c></row>'
                   for r, t in enumerate(["华辰\u200b科技", "华辰科技", "\ufeff甲", "a\u00adb", "x"], 1))
    sh = read(package(sheet(rows)))
    assert [r[1] for r in sh.rows] == ["华辰科技", "华辰科技", "甲", "ab", "x"]
    assert sh.unseen == ["B1", "B3", "B4"]
    sh = read("名称,金额\n华辰\u2060科技,1\n".encode(), "a.csv")
    assert sh.rows[1][0] == "华辰科技" and sh.unseen == ["A2"]
    sh = read(("甲\u200b\n" * 1500).encode(), "a.csv")   # named up to a number, taken out in all
    assert len(sh.unseen) == reader.MOST_UNSEEN and {r[0] for r in sh.rows} == {"甲"}


def test_which_characters_these_are():
    seen = "华辰科技（集团）有限公司 Ltd. ①№㈱ 𠮷 é ก็ हि ‐–—…·•‧ 　\t\n😀"
    assert UNSEEN.sub("", seen) == seen
    for cp in (0, 0x1F, 0x7F, 0xAD, 0x34F, 0x61C, 0x115F, 0x180E, 0x200B, 0x200E, 0x202E, 0x2060,
               0x2066, 0x3164, 0xFE0F, 0xFEFF, 0xFFA0, 0xE0041):
        assert UNSEEN.sub("", f"a{chr(cp)}b") == "ab", hex(cp)


def test_a_text_as_a_person_reads_it():
    assert plain("６２２２ ٠٢１\u200b2 𝟔") == "6222 0212 6" and plain("abc") == "abc"
    assert plain("a\x00b") == "ab" and plain("（甲）") == "(甲)"


@pytest.mark.parametrize("lang, words", [("zh", "3 个单元格里有看不见的字符（B1、B3、B4）"),
                                         ("en", "3 cell(s) hold characters that cannot be seen")])
def test_the_note_on_the_page(lang, words, monkeypatch):
    said = []
    monkeypatch.setattr(pages_cn.st, "warning", said.append)
    monkeypatch.setattr(pages_cn, "L", lambda zh, en: zh if lang == "zh" else en)
    pages_cn.unseen_note(reader.Sheet("a", []))
    assert not said
    pages_cn.unseen_note(reader.Sheet("a", [], unseen=["B1", "B3", "B4"]))
    assert words in said.pop()
    pages_cn.unseen_note(reader.Sheet("a", [], unseen=[f"A{n}" for n in range(1000)]))
    text = said.pop()
    assert ("1,000 个以上的单元格" in text and "A4…" in text if lang == "zh"
            else "1,000 or more cell(s)" in text)


@pytest.mark.parametrize("page, text, receive", [
    ("1", "上传科目余额表…", "接收该文件"), ("9", "序时账文件…", ""), ("9", "银行流水…", "")])
def test_every_page_that_reads_a_sheet_says_it(home, page, text, receive):
    """Also when the file cannot be imported as it is."""
    b = _open(page)
    for name, there in (("干净.csv", False), ("夹带.csv", True)):
        upload(b, text, (name, f"名称,金额\n华辰{chr(0x200b) * there}科技,1\n".encode()))
        if receive:
            press(b, receive)
        assert ("1 个单元格里有看不见的字符（A2）" in shown(b, "warning")) == there, name
