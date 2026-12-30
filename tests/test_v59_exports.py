"""V5.9: every file that is handed out has a number and marks, and one that was found is traced to
its export. The pages are in test_v59_exports_pages.py."""
import datetime as dt
import io
import os
import random
import re
import sqlite3
import tomllib
import zipfile
from pathlib import Path

import numpy as np
import openpyxl
import pandas as pd
import pytest
import streamlit as st
from openpyxl.styles import Font
from openpyxl.styles.colors import Color

import access
import db
import demo_cn as D
import exports as X
import incidents
import planning
import protect
import registry
import security
import security_cases as SC
import workspace
from engines import tracing as T
from ingest import reader
from registry import Registry
from workpaper import build_workpaper

pytestmark = pytest.mark.usefixtures("by_day")
ROOT = Path(__file__).resolve().parent.parent
PAPER, JOURNAL, BANK = "审计底稿", "序时账明细", "银行流水"


# ----------------------------------------------------------------- a workspace with exports
class Desk:
    """The demo engagement and somebody who exports from it."""

    def __init__(self, reg, eng_key: int = 1):
        self.reg, self.eng = reg, eng_key
        self.c = db.connect(reg.engagement_path(eng_key))
        self.key = protect.trace_key(self.c, create=True)

    def out(self, data: bytes, content=JOURNAL, file="x.xlsx", purpose="review", note="",
            by="lead", **kw) -> dict:
        kw = {"eng_key": self.eng, "key": self.key, "engagement": "华辰", **kw}
        return X.hand_out(self.reg, by=by, name=by.title(), content=content, file=file, data=data,
                          rows=1, purpose=purpose, note=note, **kw)

    def detail(self, dataset="journal", entity=None, start=None, end=None) -> pd.DataFrame:
        return security.detail_frame(self.c, 1, dataset, entity, start, end)

    def table(self, *args, **kw) -> dict:
        return self.out(security.detail_export(self.detail(*args), 10_000), **kw)

    def trace(self, content, name="found.xlsx") -> dict:
        return X.trace(self.reg, content, name, "lead", [self.key])


@pytest.fixture
def desk(home):
    d = Desk(Registry(home))
    yield d
    d.c.close()


@pytest.fixture(scope="module")
def shelf(agents_master, tmp_path_factory):
    """Read only: a working paper, two times the same journal, and the bank statements."""
    import shutil
    reg = Registry(str(tmp_path_factory.mktemp("v59") / "home"))
    reg.create_user("lead", "Lead", "Admin", "only-for-this-test")
    shutil.copyfile(agents_master[0], reg.engagement_path(reg.create_engagement("华辰", "lead")))
    d = Desk(reg)
    d.paper = d.out(build_workpaper(d.c, 1, "Lead"), PAPER, "paper.xlsx")
    d.first, d.second = d.table(), d.table(by="other")
    d.bank = d.table("bank", content=BANK)
    yield d
    d.c.close()


def book(data: bytes):
    return openpyxl.load_workbook(io.BytesIO(data))


def saved(wb) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def new_book(rows, title="Sheet1") -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = title
    for r in rows:
        wb.active.append(r)
    return saved(wb)


def values(data: bytes, sheet: str) -> list[tuple]:
    return list(book(data)[sheet].iter_rows(values_only=True))


def found(res: dict) -> list[tuple]:
    return [(h["number"], h["how"]) for h in res["hits"]]


def parts(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return "\n".join(z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".xml"))


def copied(source, target, rows, cols) -> None:
    """Cells with their look, as a spreadsheet pastes them."""
    for i, r in enumerate(rows, 1):
        for j, k in enumerate(cols, 1):
            a, b = source.cell(r, k), target.cell(i, j)
            b.value = a.value
            if a.has_style:
                b.font = Font(name=a.font.name, size=a.font.size, bold=a.font.bold,
                              color=a.font.color)


# ----------------------------------------------------------------- cells
@pytest.mark.parametrize("same", [
    (1265100, 1265100.0, "1,265,100.00", "¥1,265,100", "(1,265,100.00)", -1265100, -1265100.0,
     " 1265100 "),
    (0.125, "12.5%"), (0, "0.00", "-"[:0] or 0.001),
    ("2026-01-09", "2026/1/9", "2026年1月9日", "2026.01.09", dt.date(2026, 1, 9),
     dt.datetime(2026, 1, 9), "2026-01-09 00:00:00", pd.Timestamp("2026-01-09")),
    ("2026-01-09 08:05", "2026/1/9 8:05:42", dt.datetime(2026, 1, 9, 8, 5, 42),
     pd.Timestamp("2026-01-09 08:05:42.5"), "2026-01-09T08:05:42"),
    ("华辰科技（集团）", "华辰科技(集团)", " 华辰科技\u200b（集团） "), ("ABC Ltd", "abc  ltd", "ＡＢＣ Ltd"),
    ("2026010988900001234", 2026010988900001234), (None, "", float("nan"), pd.NaT)])
def test_a_cell_is_the_same_whatever_it_went_through(same):
    assert len({T.plain(v) for v in same}) == 1, [T.plain(v) for v in same]


def test_different_cells_stay_different():
    texts = ["1405", "14050", "1265100.5", "1265100", "2026-01-09", "2026-10-09", "王芳", "王方",
             "2026010988900001234", "2026010988900001235", "true", "v1.10", "v1.1"]
    assert len({T.plain(t) for t in texts}) == len(texts)
    assert [t for t in ("2026-01-09", "50000", "银行存款", "12") if T.telling(t)] == []
    assert all(T.telling(t) for t in ("126510", "1265100.5", "南京恒岳设备有限公司"))


def test_marks_change_nothing_but_a_shade(shelf):
    """No value, type, format or order; at most 3 of 255 in a colour."""
    before = build_workpaper(shelf.c, 1, "Lead")
    after = shelf.out(before, PAPER)["data"]
    a, b = book(before), book(after)
    assert b.sheetnames == [*a.sheetnames, "导出信息"] and len(b._fonts) <= T.MAX_FONTS
    n, looks = 0, set()
    for ws in a.worksheets:
        other = b[ws.title]
        assert (ws.dimensions, ws.freeze_panes) == (other.dimensions, other.freeze_panes)
        for r, s in zip(ws.iter_rows(), other.iter_rows()):
            for x, y in zip(r, s):
                assert (x.value, x.data_type, x.number_format) == \
                    (y.value, y.data_type, y.number_format)
                assert (x.font.b, x.font.sz, x.font.name) == (y.font.b, y.font.sz, y.font.name)
                looks.add((*[(s_.fillId, s_.borderId, s_.alignmentId) for s_ in (
                    x._style, y._style)],))
                if x.value is not None:
                    old, new = T._rgb(x.font.color), T._rgb(y.font.color)
                    assert max(abs(p - q) for p, q in zip(old, new)) <= 3
                    n += bool(T.seen_bits(y.font.color))
    assert n > 10_000 and len(looks) >= 5
    for (f, e, g), (p, q, h) in looks:
        assert (a._fills[f], a._borders[e], a._alignments[g]) == \
            (b._fills[p], b._borders[q], b._alignments[h])


def test_the_sheets_keep_their_layout(shelf):
    """It is loaded and saved once more, which not every program does without loss."""
    def layout(ws) -> dict:
        return {"widths": {k: d.width for k, d in ws.column_dimensions.items()},
                "heights": {k: d.height for k, d in ws.row_dimensions.items() if d.height},
                "merged": sorted(map(str, ws.merged_cells.ranges)), "filter": ws.auto_filter.ref,
                "rules": len(ws.conditional_formatting), "state": ws.sheet_state,
                "checks": len(ws.data_validations.dataValidation),
                "tab": ws.sheet_properties.tabColor, "zoom": ws.sheet_view.zoomScale,
                "grid": ws.sheet_view.showGridLines,
                "titles": ws.print_title_rows, "links": len(ws._hyperlinks)}
    before = book(build_workpaper(shelf.c, 1, "Lead"))
    after = book(shelf.paper["data"])
    assert any(layout(ws)["filter"] for ws in before)
    for ws in before:
        assert layout(ws) == layout(after[ws.title]), ws.title
    for p in ("workpaper.py", "planning.py", "security.py", "access.py", "pages_security.py"):
        text = (ROOT / p).read_text(encoding="utf-8")      # openpyxl would drop them
        assert "add_chart" not in text and "add_image" not in text, p


def test_a_theme_colour_is_left_alone():
    wb = openpyxl.Workbook()
    for i, color in enumerate((None, Color(theme=1), Color(theme=4), Color(indexed=10),
                               Color(theme=1, tint=0.5), Color(rgb="FFC00000")), 1):
        wb.active.cell(i, 1, f"第 {i} 个单元格的文字").font = Font(color=color)
    assert T.put_marks(wb, b"k" * 32) == 3
    assert [wb.active.cell(i, 1).font.color.type for i in range(1, 7)] == [
        "rgb", "rgb", "theme", "indexed", "theme", "rgb"]


def test_a_workbook_never_gets_more_fonts_than_excel_opens():
    wb = openpyxl.Workbook()
    for i in range(1200):
        wb.active.cell(i + 1, 1, f"文字 {i}").font = Font(color=f"FF{i % 40 * 4:02X}8040")
    n = T.put_marks(wb, b"k" * 32)
    assert len(wb._fonts) <= T.MAX_FONTS and 200 < n < 1200


def test_chance():
    """Four of four cells are one in 17 million; what fits no better than chance says nothing."""
    assert T.by_chance(4, 4) == pytest.approx(64 ** -4)
    assert T.by_chance(1, 64) == T.by_chance(0, 0) == 1.0
    exact = sum(__import__("math").comb(200, k) * (1 / 64) ** k * (63 / 64) ** (200 - k)
                for k in range(20, 201))
    assert exact < T.by_chance(20, 200) < 1e-6           # an upper bound, and still small


# ----------------------------------------------------------------- what a file carries
def test_a_file_says_who_when_and_what_for(desk):
    r = desk.table(note="核对关联方往来", by="lead")
    assert X.NUMBER.fullmatch(r["number"]) and r["file"] == f"x_{r['number']}.xlsx"
    wb = book(r["data"])
    info = {k.split(" / ")[0]: v for k, v in wb["导出信息"].iter_rows(max_col=2, values_only=True)}
    assert info["导出编号"] == r["number"] and info["导出人"] == "Lead（lead）"
    assert info["用途"].startswith("项目组内复核") and info["说明"] == "核对关联方往来"
    assert info["审计项目"] == "华辰" and info["数据级别"].startswith("L3")
    for ws in wb.worksheets:                               # on every page that is printed
        assert ws.oddFooter.left.text.startswith(f"{r['number']}  lead  ")
    assert {p.name: p.value for p in wb.custom_doc_props.props} == {
        "AuditScope export": r["number"], "AuditScope level": "L3"}
    assert wb.sheetnames[0] == "明细" and wb.active.title == "明细"   # it opens where it did


@pytest.mark.parametrize("purpose", ["client", "authority"])
def test_a_file_that_leaves_the_team_names_nobody(desk, purpose):
    r = desk.table(purpose=purpose, note="发给客户财务部核对", by="lead")
    text = parts(r["data"])
    assert r["number"] in text and "lead" not in text.lower()
    assert "核对" not in text and "L3" not in text and "看不见" not in text
    entry = X.register(desk.reg)[0]
    assert (entry["username"], entry["note"]) == ("lead", "发给客户财务部核对")


def test_text_stays_text(desk):
    """Loading and saving the workbook once more must not turn text into a formula."""
    df = pd.DataFrame({"摘要": ["=1+1", "@SUM(A1)", "+49"], "金额": [1.5, 2, 3]})
    r = desk.out(security.detail_export(df, 100), note="=HYPERLINK(1)")
    wb = book(r["data"])
    assert [(c.value, c.data_type) for c in wb["明细"]["A"][1:]] == [
        ("=1+1", "s"), ("@SUM(A1)", "s"), ("+49", "s")]
    assert all(c.data_type != "f" for ws in wb for row in ws.iter_rows() for c in row)
    assert "=HYPERLINK(1)" in [r[1].value for r in wb["导出信息"].iter_rows()]


# ----------------------------------------------------------------- the entry comes first
def test_the_purpose_is_asked_for(desk):
    n = len(desk.reg.access_log(None))
    for purpose, note in ((None, ""), ("fun", "说明说明"), ("client", ""), ("authority", " 局 "),
                          ("other", "嗯")):
        with pytest.raises(ValueError, match="请选择用途|请说明给谁"):
            desk.table(purpose=purpose, note=note)
    assert X.register(desk.reg) == [] and len(desk.reg.access_log(None)) == n


def test_numbers_do_not_follow_each_other(desk):
    """Two computers with the same folder, neither of which has the other's entry yet."""
    a, b = X._new_number(desk.reg), X._new_number(desk.reg)
    assert a != b and X.NUMBER.fullmatch(a) and X.NUMBER.fullmatch(b)


def test_the_entry_and_the_signed_log_belong_together(desk):
    r = desk.table(note="抽查", cap=10_000)
    log, entry = desk.reg.access_log(1)[0], X.register(desk.reg)[0]
    assert {k: r[k] for k in [*X.COLS, X.SCOPE]} == entry
    assert (log["event"], log["object"], log["rows"], log["cap"], log["eng_key"]) == (
        "export", r["file"], 1, 10_000, 1)
    assert log["detail"].startswith(f"{JOURNAL}; {r[X.SCOPE]}; {r['number']}; review; ")
    assert "抽查" not in log["detail"] and desk.reg.verify_log()["ok"]
    assert X.check(desk.reg) == []


def test_what_cannot_be_recorded_is_not_handed_out(desk, monkeypatch):
    def full(*a, **kw):
        raise sqlite3.OperationalError("database or disk is full")
    monkeypatch.setattr(X.registry, "append_log", full)
    with pytest.raises(ValueError, match="没有导出：这次导出无法登记"):
        desk.table()
    assert X.register(desk.reg) == [] and os.listdir(Path(desk.reg.home, X.FOLDER)) == []


def test_an_edit_of_the_register_shows(desk):
    a, b, c = desk.table(), desk.table(), desk.table()
    with sqlite3.connect(desk.reg.path) as con:            # past the program
        con.execute("UPDATE exports SET username='other' WHERE number=?", (a["number"],))
        con.execute("DELETE FROM exports WHERE number=?", (b["number"],))
    con.close()
    lost = Path(desk.reg.home, X.FOLDER, "EX-0000-0000.fp")
    lost.write_bytes(Path(desk.reg.home, X.FOLDER, c["number"] + ".fp").read_bytes())
    assert X.check(desk.reg) == [(a["number"], "changed"), (b["number"], "missing"),
                                 ("EX-0000-0000", "lost")]
    assert "3 次导出的登记与操作日志不一致" in [x["item"] for x in security.open_items(
        desk.c, desk.reg)]


# ----------------------------------------------------------------- found again
def paper_as_it_is(d):
    return d.paper["data"]


def saved_again(d):
    return saved(book(d.paper["data"]))


def one_sheet(d):
    wb = book(d.paper["data"])
    for n in wb.sheetnames:
        if n != "科目映射":
            del wb[n]
    return saved(wb)


def two_rows_of_it(d):
    wb = book(one_sheet(d))
    ws = wb["科目映射"]
    ws.delete_rows(1, 40)
    ws.delete_rows(3, 500)
    return saved(wb)


def sorted_the_other_way(d):
    ws = book(d.paper["data"])["科目映射"]
    wb = openpyxl.Workbook()
    copied(ws, wb.active, range(ws.max_row, 1, -1), [4, 2, 7, 1])
    return saved(wb)


def among_other_sheets(d):
    ws = book(d.paper["data"])["科目映射"]
    wb = openpyxl.Workbook()
    for i in range(3000):
        wb.active.append([f"别的内容 {i}", i * 7, "备注"])
    copied(ws, wb.create_sheet("摘抄"), range(30, 45), range(1, 8))
    return saved(wb)


@pytest.mark.parametrize("way, how", [
    (paper_as_it_is, "file"), (saved_again, "marks"), (one_sheet, "marks"),
    (two_rows_of_it, "marks"), (sorted_the_other_way, "marks"), (among_other_sheets, "marks")])
def test_marks_name_the_export(shelf, way, how):
    res = shelf.trace(way(shelf))
    assert found(res) == [(shelf.paper["number"], how)]
    h = res["hits"][0]
    assert h["fits"] == h["of"] and (how == "file" or h["chance"] <= X.SURE)
    assert (h["username"], h["content"]) == ("lead", PAPER)


def test_two_exports_of_the_same_data_are_told_apart(shelf):
    """By their marks; by their rows only that it is one of the two."""
    for r in (shelf.first, shelf.second):
        part = book(r["data"])
        part["明细"].delete_rows(20, 5000)
        del part["导出信息"]
        assert found(shelf.trace(saved(part))) == [(r["number"], "marks")]
    res = shelf.trace(new_book(values(shelf.first["data"], "明细")[:200]))
    assert {(h["number"], h["how"], h["group"]) for h in res["hits"]} == {
        (shelf.first["number"], "rows", 1), (shelf.second["number"], "rows", 1)}
    assert all(199 >= h["fits"] == h["of"] > 150 for h in res["hits"])    # each row once


def test_a_file_put_together_from_two_exports(shelf):
    wb = openpyxl.Workbook()
    a, b = book(shelf.first["data"])["明细"], book(shelf.bank["data"])["明细"]
    copied(a, wb.active, range(100, 160), range(1, 12))
    copied(b, wb.create_sheet("二"), range(10, 40), range(1, 11))
    assert {n for n, _how in found(shelf.trace(saved(wb)))} == {
        shelf.first["number"], shelf.bank["number"]}
    one = openpyxl.Workbook()                              # one below the other in a sheet
    copied(a, one.active, range(100, 160), range(1, 12))
    rest = one.create_sheet("x")
    copied(b, rest, range(10, 40), range(1, 11))
    for r in rest.iter_rows():
        for cell in r:
            c = one.active.cell(cell.row + 60, cell.column, cell.value)
            c.font = Font(color=cell.font.color)
    del one["x"]
    res = shelf.trace(saved(one))
    assert {n for n, how in found(res) if how == "marks"} == {
        shelf.first["number"], shelf.bank["number"]}


def rows_of(d, n=60) -> list[list]:
    df = d.detail("bank")
    return df.iloc[10:10 + n].values.tolist()


def as_csv(d):
    return pd.DataFrame(rows_of(d)).to_csv(index=False).encode("gb18030"), "found.csv"


def as_text_from_a_spreadsheet(d):
    return "\n".join("\t".join(map(str, r)) for r in rows_of(d)), "text"


def as_text_with_commas(d):
    return "\n".join(f"{r[3]}, {r[6]:,.2f}, {r[1].replace('-', '/')}" for r in rows_of(d)
                     if r[6]), "text"


def in_10000_yuan(d):
    return new_book([[round(v / 1e4, 2) if isinstance(v, float) else v for v in r]
                     for r in rows_of(d)]), "found.xlsx"


def another_company_name(d):
    return new_book([["某公司", *r[1:]] for r in rows_of(d)]), "found.xlsx"


def with_columns_of_their_own(d):
    return new_book([[i + 1, *r, "已核对"] for i, r in enumerate(rows_of(d))]), "found.xlsx"


def three_columns_in_another_order(d):
    return new_book([[r[6] or r[7], r[3], r[1]] for r in rows_of(d)]), "found.xlsx"


def one_row(d):
    return new_book(rows_of(d, 1)), "found.xlsx"


def among_twice_as_many_rows(d):
    mine = [[f"供应商 {i} 有限公司", i * 131.7, f"2026-03-{i % 28 + 1:02d}"] for i in range(120)]
    return new_book([*mine, *rows_of(d)]), "found.xlsx"


@pytest.mark.parametrize("way", [
    as_csv, as_text_from_a_spreadsheet, as_text_with_commas, in_10000_yuan, another_company_name,
    with_columns_of_their_own, three_columns_in_another_order, one_row, among_twice_as_many_rows])
def test_rows_without_marks_are_a_clue(shelf, way):
    res = shelf.trace(*way(shelf))
    assert (shelf.bank["number"], "rows") in found(res), res["hits"]
    assert all(h["how"] == "rows" for h in res["hits"])
    best = res["hits"][0]
    assert best["fits"] / best["of"] >= (0.3 if way is among_twice_as_many_rows else 0.9)


def test_how_much_of_an_export_is_in_the_file(desk):
    """Exports that hold the same rows: the one the file is all of comes first."""
    year, quarter = desk.table("bank"), desk.table("bank", None, "2026-01-01", "2026-03-31")
    rows = desk.detail("bank", None, "2026-01-01", "2026-03-31").values.tolist()
    res = desk.trace(new_book(rows))
    assert found(res) == [(quarter["number"], "rows"), (year["number"], "rows")]
    assert res["hits"][0]["whole"] > 0.9 > 0.5 > res["hits"][1]["whole"]


def test_what_was_never_exported_is_not_found(desk):
    """The same client and the same accounts, but another month."""
    desk.table("journal", None, "2026-01-01", "2026-06-30")
    desk.table("bank", None, "2026-01-01", "2026-06-30")
    for ds in ("journal", "bank"):
        rest = desk.detail(ds, None, "2026-07-01", "2026-12-31").values.tolist()
        assert desk.trace(new_book(rest))["hits"] == []
    log = desk.reg.access_log(1)[0]
    assert (log["event"], log["detail"], log["object"]) == ("file traced", "no match", "found.xlsx")
    assert desk.trace("今天下午三点开会，请准时参加。", "text")["hits"] == []


def test_a_message_with_a_record_in_it(shelf):
    """Its sentences are no rows. But of a table's rows two of eleven are too little: a few of a
    client's rows are like some of another month."""
    a, b = ("\t".join(map(str, r)) for r in rows_of(shelf, 2))
    for text in (f"您好，请帮忙看一下这笔付款是谁发出来的。\n{a}\n今天在客户群里看到的，谢谢！", a,
                 f"有人在问这两笔付款，见下面\n{a}\n{b}"):
        assert (shelf.bank["number"], "rows") in found(shelf.trace(text, "text")), text
    other = [f"2025-08-0{i}\t湖州某某设备有限公司\t维修费用报销\t{i}8431.77\t张三" for i in range(1, 10)]
    assert shelf.trace("\n".join([a, b, *other]), "x")["hits"] == []
    assert found(shelf.trace("\n".join([a, b, *other[:2]]), "x"))


def test_values_in_several_sheets(desk):
    """Each sheet is looked at by itself, and all of them together; and what the first export does
    not hold may come from another one."""
    jan, march = (desk.table("journal", None, f"2026-{m}-01", f"2026-{m}-31") for m in ("01", "03"))
    a, b, rest = (desk.detail("journal", None, f"2026-{m}-01", f"2026-{m}-31").values.tolist()
                  for m in ("01", "03", "08"))

    def trace(*sheets):
        wb = openpyxl.Workbook()
        for rows in sheets:
            ws = wb.create_sheet()
            for r in rows:
                ws.append(r)
        return desk.trace(saved(wb))["hits"]
    hit, = trace(a[20:32], rest[:90])                        # one of two sheets
    assert (hit["number"], hit["fits"], len(hit["sheets"])) == (jan["number"], 12, 1)
    assert hit["of"] > 90
    small = [r for r in a if not trace([r])][:4]             # not enough alone,
    hit, = trace(*([r] for r in small))                      # but one on each of four sheets
    assert (hit["number"], hit["fits"], len(hit["sheets"])) == (jan["number"], 4, 4)
    hits = trace([*a[20:32], *b[20:32]])                     # and one below the other
    assert {(h["number"], h["group"]) for h in hits} in (
        {(jan["number"], 1), (march["number"], 2)}, {(jan["number"], 2), (march["number"], 1)})


def test_how_many_cells_are_enough(shelf):
    """Four, with four exports in the register: three fit by accident once in 65,000 searches."""
    ws = book(shelf.first["data"])["明细"]
    cells = {}
    for r in ws.iter_rows(min_row=2, max_row=60):
        for c in r:
            if c.value not in (None, "") and T.seen_bits(c.font.color):
                cells.setdefault(T.plain(c.value), c)
    for n, enough in ((2, False), (3, False), (4, True), (6, True)):
        wb = openpyxl.Workbook()
        for i, c in enumerate(list(cells.values())[:n], 1):
            copied(ws, wb.active, [c.row], [c.column])
            wb.active.move_range("A1", rows=i)
        res = shelf.trace(saved(wb))
        assert res["marked"] == n
        assert ((shelf.first["number"], "marks") in found(res)) == enough, n


def test_the_clients_own_file_is_not_taken_for_an_export(shelf, tmp_path):
    """Its entries are those of the journal's exports, a clue at most: it has no marks. As the
    client gave it, it is known for what it is. In the bank's files the accounts are not masked."""
    D.build_files(str(tmp_path))
    got = dict(shelf.c.execute("SELECT file_hash, original_name FROM source_files"))
    for key in ("journal", "bank_boc", "bank_ccb"):
        name, data = D.FILES[key], (tmp_path / D.FILES[key]).read_bytes()
        res = shelf.trace(data, name)
        assert res["marked"] == 0 and res["received"] is None
        assert res["rows"] > 60 or name.endswith(".xml")
        assert found(res) == ([] if key != "journal" else
                              [(n["number"], "rows") for n in (shelf.second, shelf.first)])
        again = X.trace(shelf.reg, data, name, "lead", [shelf.key],
                        {**got, __import__("hashlib").sha256(data).hexdigest(): "original.xlsx"})
        assert (again["hits"], again["received"]) == ([], "original.xlsx")
        assert shelf.reg.access_log(1)[0]["detail"] == "a file of the client's"
    assert len(got) > 5


def test_random_parts_name_the_right_export_and_no_other(desk):
    """Twelve exports of the same client, and two that hold them all; 150 parts of the twelve with
    some of their columns, and 150 of what was never exported. One row is often too little, but
    whenever an export is named, the right one is there: first, unless the rows are such as recur
    every month."""
    rng = random.Random(59)
    spans = [(f"2026-{m:02d}-01", f"2026-{m:02d}-31") for m in range(1, 9)]
    sets = {}
    for a, b in spans[:6]:
        for ds in ("journal", "bank"):
            sets[desk.table(ds, None, a, b)["number"]] = desk.detail(ds, None, a, b)
    for ds in ("journal", "bank"):
        desk.table(ds, None, "2026-01-01", "2026-06-31")
    outside = [r for a, b in spans[6:] for ds in ("journal", "bank")
               for r in desk.detail(ds, None, a, b).values.tolist()]
    right, first = {1: [], 3: [], 20: []}, []
    for _ in range(150):
        number = rng.choice(list(sets))
        rows = sets[number].values.tolist()
        size = rng.choice(list(right))
        part = rng.sample(rows, min(len(rows), size))
        cols = sorted(rng.sample(range(len(part[0])), rng.randint(5, len(part[0]))))
        text = "\n".join("\t".join("" if r[i] is None else str(r[i]) for i in cols) for r in part)
        hits = [n for n, _how in found(desk.trace(text, "text"))]
        right[size].append(number in hits)
        assert number in hits or not hits
        first += [hits[0] == number] if hits else []       # the month before the half-year
        other = rng.sample(outside, size)
        text = "\n".join("\t".join("" if v is None else str(v) for v in r) for r in other)
        assert desk.trace(text, "text")["hits"] == []
    share = [sum(x) / len(x) for x in right.values()]
    assert share[1] > 0.8 and share[2] > 0.95 and sum(first) / len(first) > 0.95, (share, first)


def test_a_number_is_only_a_number(shelf):
    a, b = shelf.paper["number"], shelf.first["number"]
    for text in (a, f"见附件 {a}", a.lower().replace("-", " "), a[3:].replace("-", "")):
        assert found(shelf.trace(text, "text")) == [(a, "number")]
    wb = book(shelf.first["data"])                         # somebody writes another one into it
    del wb["导出信息"]
    wb["明细"]["A1"] = a
    res = shelf.trace(saved(wb))
    assert found(res) == [(b, "marks"), (a, "number")] and res["hits"][0]["written"]
    for text in ("EX-0000-0000", "ex 0000 0000"):
        res = shelf.trace(text, "text")
        assert res["hits"] == [] and res["unknown"] == ["EX-0000-0000"]
    res = shelf.trace("2026-12-26", "text")                # eight letters or digits, no more
    assert res["hits"] == [] and res["unknown"] == []
    assert X.number_in("EX-O1IL-0000") == "EX-0111-0000" and X.number_in("你好") is None


def test_marks_of_another_workspace_do_not_fit(desk, shelf, monkeypatch):
    """Nor do those that somebody without the key makes up."""
    monkeypatch.setitem(os.environ, protect.KEY_ENV, "b3RoZXItd29ya3NwYWNlLWtleS1mb3ItdGVzdHMtMzI=")
    other = desk.table()
    monkeypatch.undo()
    wb = book(other["data"])
    del wb["导出信息"]
    data = saved(wb)
    assert not any(h["how"] == "marks" for h in shelf.trace(data)["hits"])
    res = desk.trace(data)                                 # the entry says which key it was
    assert res["skipped"]["other key"] == 1 and not any(h["how"] == "marks" for h in res["hits"])


def test_a_file_that_cannot_be_read(shelf, monkeypatch):
    for data, name in ((b"PK\x03\x04broken", "a.xlsx"), (b"\xd0\xcf\x11\xe0" + b"0" * 600, "a.xls"),
                       (b"\xff\xfe\x00\x81\xff", "a.csv")):
        with pytest.raises(ValueError, match="无法读取这个文件"):
            shelf.trace(data, name)
    monkeypatch.setattr(reader, "MAX_BYTES", 1000)      # a small file that unpacks to a big one
    with pytest.raises(ValueError, match="解压后超过"):
        shelf.trace(shelf.bank["data"])


# ----------------------------------------------------------------- who can compare contents
def test_a_fingerprint_says_nothing_without_the_engagement(desk):
    """V5.8 keeps an engagement from colleagues who are no members; what lies beside the registry
    must not undo that."""
    r = desk.table("bank")
    text = new_book(desk.detail("bank").values.tolist())
    assert found(desk.trace(text)) == [(r["number"], "rows")]
    res = X.trace(desk.reg, text, "found.xlsx", "lead", [])        # the engagement is not open
    assert res["hits"] == [] and res["skipped"] == {"other engagement": 1}
    kept = Path(desk.reg.home, X.FOLDER, r["number"] + ".fp").read_bytes()
    registry_file = Path(desk.reg.path).read_bytes()
    for secret in (desk.key, desk.key.hex().encode()):
        assert secret not in kept and secret not in registry_file
    assert "杭州明拓".encode() not in kept + registry_file
    row = [["2026-03-26", "杭州明拓自动化有限公司", "1505000"]]
    a, b = (T.read_fingerprint(T.fingerprint(T.Hashes(k * 32).rows(row))) for k in (b"a", b"b"))
    assert len(a.texts) == 3 == len(a.pairs)
    assert not set(a.texts) & set(b.texts) and not set(a.pairs) & set(b.pairs)


def test_a_copy_without_a_key_keeps_no_fingerprint(desk):
    """A read-only copy of an engagement that nobody has opened to edit since V5.9."""
    r = desk.table("bank", key=None)
    assert r["print_hash"] is None and not Path(desk.reg.home, X.FOLDER).exists()
    wb = book(r["data"])
    del wb["导出信息"]
    assert found(desk.trace(saved(wb))) == [(r["number"], "marks")]
    res = desk.trace(new_book(desk.detail("bank").values.tolist()))
    assert res["hits"] == [] and res["skipped"] == {"no fingerprint": 1}


def test_the_key_stays_the_same(desk):
    assert protect.trace_key(desk.c, create=True) == desk.key == protect.trace_key(desk.c)
    desk.c.execute("DELETE FROM protect_meta WHERE k='trace_key'")
    assert protect.trace_key(desk.c) is None               # an engagement from before V5.9
    new = desk.reg.engagement_path(desk.reg.create_engagement("新项目", "lead"))
    c = db.connect(new)
    assert protect.trace_key(c) not in (None, desk.key)
    c.close()


def test_a_damaged_or_missing_fingerprint_is_said(desk):
    r, s = desk.table("bank"), desk.table("bank")
    folder = Path(desk.reg.home, X.FOLDER)
    (folder / (r["number"] + ".fp")).unlink()
    kept = folder / (s["number"] + ".fp")
    kept.write_bytes(kept.read_bytes()[:-4])
    res = desk.trace(new_book(desk.detail("bank").values.tolist()))
    assert res["hits"] == [] and res["skipped"] == {"fingerprint gone": 2}


def test_what_belongs_to_the_workspace(desk):
    """The access log as CSV has no colours; it is found by its rows without any engagement."""
    from engines.safe_export import csv_bytes
    start = dt.datetime(2026, 3, 2, 9, 0, 11)
    data = csv_bytes(pd.DataFrame([{
        "log_id": i, "at": f"{start + dt.timedelta(minutes=17 * i)}", "username": f"user{i % 4}",
        "event": ("login", "export", "opened")[i % 3], "object": f"table {i % 7}"}
        for i in range(60)]))
    r = desk.out(data, "操作日志", "log.csv", eng_key=None, key=None)
    assert r["cells"] == 0 and r["eng_key"] is None and r["data"] == data
    assert found(X.trace(desk.reg, data, "x.csv", "lead", [])) == [(r["number"], "file")]
    part = b"\n".join(data.splitlines()[:12])
    assert found(X.trace(desk.reg, part, "x.csv", "lead", [])) == [(r["number"], "rows")]


def test_a_database_is_entered_as_well(desk):
    """The decrypted conflict copy of V5.8: known again by its content and its name."""
    data = Path(desk.reg.engagement_path(1)).read_bytes()
    r = desk.out(data, "冲突副本", "eng_0001 conflict.db", level="L4", key=None)
    assert r["data"] == data and r["file"] == f"eng_0001 conflict_{r['number']}.db"
    assert X.register(desk.reg)[0]["print_hash"] is None and X.check(desk.reg) == []


# ----------------------------------------------------------------- what else looks like it
FIRMS = [f"{a}{b}{c}有限公司" for a in ("南京", "杭州", "苏州", "上海", "宁波", "合肥")
         for b in ("恒岳", "明拓", "远景", "华宇", "启明", "嘉禾") for c in ("设备", "科技", "贸易")]


def ledger(n: int, days: int, seed: int = 59) -> list[list[str]]:
    """Two companies of one group by turns: the same days, clerks, accounts and suppliers, voucher
    numbers that run side by side, and rents that are the same every month."""
    rng, out = random.Random(seed), []
    for i in range(n):
        k, day = rng.randrange(len(FIRMS)), dt.date(2026, 1, 1) + dt.timedelta(i * days // n)
        rent = rng.random() < 0.15
        amount = 3000 + 251 * k if rent else rng.lognormvariate(9, 1.6)
        what = "支付房租" if rent else rng.choice(["销售商品", "采购材料", "支付货款", "运输费", "维修费"])
        out.append([("华辰销售有限公司", "华辰制造有限公司")[i % 2], str(day), f"记-{i // 3 % 400 + 1}",
                    *rng.choice([("6601", "销售费用"), ("1122", "应收账款"), ("100201", "银行存款")]),
                    f"{what} {FIRMS[k][:4]}", f"{amount:.2f}", rng.choice(["王芳", "陈静", "刘洋"]),
                    FIRMS[k]])
    return out


def named(h: T.Hashes, rows: list, kept: bytes) -> bool:
    rows = T.entries(rows)
    fits, chance = T.compare(h.rows(rows), T.read_fingerprint(kept))
    return bool(T.holders([fits], [chance], np.zeros(len(rows), int)))


@pytest.mark.parametrize("n, days", [(60, 30), (300, 365), (2_000, 30), (20_000, 365)])
def test_another_company_of_the_group_is_not_taken_for_the_export(n, days):
    """In a large export every clerk stands beside every account on every day. Most of a foreign
    row is in it, too: by that alone up to all of them were taken for the export's."""
    rows, h, rng = ledger(4 * n, 2 * days), T.Hashes(b"k" * 32), random.Random(n)
    span = rows[:2 * n]
    mine, other = span[::2], [[span[0][0], *r[1:]] for r in span[1::2]]
    kept = T.fingerprint(h.rows(T.entries(mine)))
    assert len(kept) < 90 * n

    def in_10000(some):
        return [[*r[:6], f"{float(r[6]) / 1e4:.2f}", *r[7:]] for r in some]

    for size in (1, 3, 10, 30) * 25:
        part = rng.sample(mine, size)
        assert size == 1 or named(h, part, kept)
        assert size < 10 or named(h, [r[3:] for r in part], kept)                  # no date
        assert size < 30 or n >= 2_000 or named(h, in_10000(part), kept)
        for foreign in (rng.sample(other, size), rng.sample(rows[2 * n:], size)):
            assert not named(h, foreign, kept) and not named(h, in_10000(foreign), kept)
            # a supplier and its text always go together, that alone says nothing
            assert not named(h, [[r[3], r[5], r[7], r[8]] for r in foreign], kept)


def test_what_is_compared_of_a_table():
    """All tables of one kind have the same heading; a sentence is no entry; and a clerk with a
    round amount says nothing. A line number is left out, and what is there twice counts once."""
    row = ["3", "2026-03-26", "记-12", "100201", "杭州明拓自动化有限公司", "", "100201", "0"]
    assert T.entries([["Voucher date", "Voucher number", "Account code", "Counterparty"], row, [],
                      ["请看附件,谢谢"], ["50000", "银行存款", "王芳"], ["合计", "0"], row]) == [
        ("2026-03-26", "记-12", "100201", "杭州明拓自动化有限公司")]
    assert [len(r) for r in T.entries([[f"{i}{i}00{i}" for i in range(1, 900)]])] == [T.WIDE]


def test_a_fingerprint_can_be_empty_or_broken():
    h = T.Hashes(b"k" * 32)
    row = ["2026-03-26", "杭州明拓自动化有限公司", "1505000"]
    for some in ([], [["2026-03-26"]], [["合计", "12345.67"]]):
        fits, chance = T.compare(h.rows([row]), T.read_fingerprint(T.fingerprint(h.rows(some))))
        assert (fits.tolist(), chance.tolist()) == ([False], [1])
    kept = T.fingerprint(h.rows([row, ["2026-03-27", "杭州明拓自动化有限公司", "98000"]]))
    fits, chance = T.compare(h.rows([row]), T.read_fingerprint(kept))
    assert (fits.tolist(), chance.tolist()) == ([True], [0.5])
    assert [x.tolist() for x in T.compare(h.rows([]), T.read_fingerprint(kept))] == [[], []]
    for broken in (b"something else", b"", kept[:-1], kept[:20], b"X" + kept[1:]):
        with pytest.raises(ValueError, match="不是指纹文件"):
            T.read_fingerprint(broken)
    assert T.holders([np.zeros(3, bool)], [np.ones(3)], np.zeros(3, int)) == []


def test_every_export_with_these_rows_is_listed():
    """On the last day of a month stands a large part of its entries. There that day says little
    about a row, in the year's export it says enough: only that one was named, and the month's,
    where the rows came from, was not even listed."""
    month = [["2026-03-31" if i > 20 else f"2026-03-{i:02d}", "6601", "销售费用", f"{317.29 * i:.2f}",
              "王芳"] for i in range(1, 101)]
    year = month + [[f"2026-{m:02d}-{i % 28 + 1:02d}", "6601", "销售费用", f"{(419 + m) * i + .17:.2f}",
                     "王芳"] for m in (1, 2, 4, 5, 6, 7) for i in range(1, 101)]
    h, rows = T.Hashes(b"k" * 32), T.entries(month[60:63])
    prints = [T.read_fingerprint(T.fingerprint(h.rows(T.entries(x))))
              for x in (month, year, year[100:])]
    fits, chance = zip(*(T.compare(h.rows(rows), x) for x in prints))
    assert [f.all() for f in fits] == [True, True, False] and chance[0].min() == 1
    assert T.holders(fits, chance, np.zeros(3, int)) == [[0, 1]]
    assert T.holders(fits[:1], chance[:1], np.zeros(3, int)) == []
    rows += T.entries(year[140:143])                         # and three from January
    fits, chance = zip(*(T.compare(h.rows(rows), x) for x in prints))
    assert [f.sum() for f in fits] == [3, 6, 3]
    assert T.holders(fits, chance, np.zeros(6, int)) == [[1]]


def test_the_same_row_many_times_is_one_row(desk):
    """In an export of a few rows one could fit by accident; ten times the same one, too."""
    rows = desk.detail("bank").values.tolist()[:12]
    r = desk.out(new_book(rows), BANK)
    assert desk.trace(new_book(rows[3:4] * 10))["hits"] == []
    assert found(desk.trace(new_book(rows[3:7]))) == [(r["number"], "rows")]


def test_of_a_large_file_a_part_is_compared(desk, monkeypatch):
    """And how much of the export is in it is still about right."""
    r = desk.table("journal")
    rows = desk.detail("journal").values.tolist()
    monkeypatch.setattr(X, "SAMPLE", 120)
    hit, = desk.trace(new_book(rows))["hits"]
    assert hit["number"] == r["number"] and hit["of"] <= 120 < len(rows) and hit["whole"] > 0.8


# ----------------------------------------------------------------- found outside
def prompts(reg) -> list[dict]:
    st = reg.security_settings()
    flags = security.run_rules(security.workspace_events(reg, st), "live", st)["flags"]
    return [f for f in flags if f["rule"] == "DS-09"]


def leak(reg, number: str, where: str, by: str) -> str:
    """Found just now."""
    now = access.local(registry._utc_now(), reg.security_settings()["timezone"])
    return incidents.report(reg, number, now, where, by)


def test_a_leak_is_a_prompt_for_somebody_else(desk):
    for u in ("rev", "prep"):
        desk.reg.create_user(u, u.title(), "Reviewer", "only-for-this-test", by="lead")
    r = desk.table(by="prep")
    assert prompts(desk.reg) == []
    for where, number in (("", r["number"]), ("网盘上看到的", "EX-0000-0000")):
        with pytest.raises(ValueError):
            leak(desk.reg, number, where, "rev")
    leak(desk.reg, r["number"], "客户说在网盘上看到了这份表", "rev")
    f, = prompts(desk.reg)
    assert (f["user"], f["severity"], f["events"]) == ("prep", "High", 1)
    assert r["number"] in f["message"] and "网盘" in f["message"] and "网盘" in f["message_en"]
    st = desk.reg.security_settings()
    with pytest.raises(ValueError):                        # not the person it is about
        SC.file(desk.reg, f, "prep", st)
    SC.file(desk.reg, f, "rev", st)
    leak(desk.reg, r["number"], "又在一个聊天群里出现", "rev")
    g, = prompts(desk.reg)                                 # the same matter
    assert (g["flag_key"], g["events"]) == (f["flag_key"], 2) and "聊天群" in g["message"]


def test_reporting_is_no_work_in_the_engagement(desk):
    """By an administrator who is no member, on an archived one: no prompt for them (DS-05)."""
    desk.reg.create_user("boss", "Boss", "Admin", "only-for-this-test", by="lead")
    r = desk.table()
    desk.reg.set_engagement_status(1, "Archived", by="lead")
    leak(desk.reg, r["number"], "在网盘上看到", "boss")
    desk.trace(r["data"])
    st = desk.reg.security_settings()
    flags = security.run_rules(security.workspace_events(desk.reg, st), "live", st)["flags"]
    assert {(f["rule"], f["user"]) for f in flags} == {("DS-09", "lead")}


# ----------------------------------------------------------------- workspaces
def test_an_older_registry_gets_the_table(home):
    reg = Registry(home)
    with sqlite3.connect(reg.path) as c:
        c.execute("DROP TABLE exports")
    c.close()
    assert not reg._has_schema()
    assert Registry(home)._has_schema() and X.register(Registry(home)) == []


def test_a_published_workspace_can_trace_its_exports(desk, tmp_path):
    r = desk.table("bank")
    team = str(tmp_path / "team")
    workspace.publish(desk.reg.home, team, by="lead")
    reg = Registry(team, team=True)
    res = X.trace(reg, new_book(desk.detail("bank").values.tolist()), "f.xlsx", "lead", [desk.key])
    assert found(res) == [(r["number"], "rows")] and X.check(reg) == []
    s = Desk(reg).table("bank")                            # a write that replaces the file
    assert X.register(reg)[0]["number"] == s["number"] and X.check(reg) == []


def test_every_file_with_data_goes_through_the_register():
    """Every other download is a demo file or a part of the recovery key."""
    for p in [ROOT / "main.py", *ROOT.glob("pages_*.py")]:
        src = p.read_text(encoding="utf-8")
        calls = re.findall(r"\.download_button\((.{0,120})", src, re.S)
        if p.name == "pages_exports.py":
            assert len(calls) == 1
            continue
        for c in calls:
            assert re.search(r"演示|第 \{i\} 份", c), (p.name, c)
        assert not re.search(r"""audit\(\s*["']export["']""", src), p.name
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert f"{X.FOLDER}/" in ignored                       # the project folder may be a workspace


def test_a_table_on_a_page_is_no_way_out():
    """Each has a "Download as CSV" of its own, and "select all" and "copy" took the whole of it:
    no purpose, no entry, no marks, no limit."""
    conf = tomllib.loads((ROOT / ".streamlit/config.toml").read_text(encoding="utf-8"))
    assert conf["client"]["disableDataExport"] is True
    st.get_option("client.disableDataExport")                      # a name that Streamlit knows


def test_the_client_list_can_be_exported(desk):
    r = desk.out(planning.pbc_excel(desk.c, 1), "客户资料清单", "清单.xlsx", "client", "发给客户财务部",
                 level="L2")
    assert values(r["data"], "客户资料清单")[0][0].endswith("客户资料清单")
