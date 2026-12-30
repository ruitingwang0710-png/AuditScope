"""V5.9: exports and tracing on the pages. The rules are in test_v59_exports.py."""
import datetime as dt
import io
import re
import sqlite3
from pathlib import Path

import openpyxl
import pytest
from streamlit.testing.v1.element_tree import Widget

import access
import db
import exports as X
import intake
import registry
import security
from registry import Registry
from test_v561_choices import _open
from test_v562_once import field, late, pick, press, said, twice, upload  # noqa: F401
from test_v563_key import errors
from test_v57_access_pages import people, shown, sign_in  # noqa: F401
from test_v58_sealing_pages import LEAD, enter, on, team  # noqa: F401

pytestmark = pytest.mark.usefixtures("by_day")
GO = "登记并生成文件"


def form(b, key: str) -> dict:
    """The fields of one export form, by their kind."""
    return {w.type: w for w in b.at.main if isinstance(w, Widget)
            and re.fullmatch(rf"export_{key}#\d+", w.proto.form_id or "")}


def export(b, key: str, purpose: str = "项目组内复核", note: str = "") -> str:
    f = form(b, key)
    b.shown[f["selectbox"].id] = purpose
    f["text_input"].set_value(note)
    f["button"].click()
    b.click()
    return said(b)


def offered(b) -> list[str]:
    """The files that can be downloaded, without those of the demo."""
    return [x.proto.label.removeprefix("下载 ") for x in b.at.get("download_button")
            if "EX-" in x.proto.label]


def made(b, key: str) -> bytes:
    return b.at.session_state["_files"][key][1]["data"]


def request_list(home: str):
    """Page 8 with something on the list of what the client is to bring."""
    b = _open("8")
    field(b, "其他资料名称").set_value("盘点表")
    press(b, "新增")
    return b


def now(reg) -> dt.datetime:
    """On the clock of the workspace: this computer may stand in another time zone."""
    return access.local(registry._utc_now(), reg.security_settings()["timezone"]).replace(second=0)


def register(home: str) -> list[dict]:
    return X.register(Registry(home))


def without_info(data: bytes) -> bytes:
    """As somebody passes it on: the sheet that names it is gone, and it was saved again."""
    wb = openpyxl.load_workbook(io.BytesIO(data))
    del wb["导出信息"]
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def tables(b, column: str) -> list:
    return [x.value for x in b.at.dataframe if column in x.value.columns]


def trace(b, name: str, data: bytes) -> str:
    upload(b, "发现的文件", (name, data))
    press(b, "溯源")
    return " | ".join(shown(b, k) for k in ("success", "info", "warning", "error"))


def ask(b, text: str) -> str:
    if b.text("trace_kind") != "文字或编号":
        b.choose("trace_kind", "文字或编号")
    field(b, "粘贴内容，或输入打印件上的编号").set_value(text)
    press(b, "溯源")
    return " | ".join(shown(b, k) for k in ("success", "info", "warning", "error"))


# ----------------------------------------------------------------- the way out
@pytest.mark.parametrize("page, key, content, level, eng, ext", [
    ("8", "pbc", "客户资料清单", "L2", 1, "xlsx"), ("13", "paper", "审计底稿", "L3", 1, "xlsx"),
    ("13", "detail", "序时账明细", "L3", 1, "xlsx"),
    ("15", "inventory", "敏感数据清单", "L2", 1, "xlsx"),
    ("15", "access", "项目权限清单", "L3", None, "xlsx"),
    ("15", "log", "操作日志", "L3", None, "csv"),
    ("15", "ops", "数据安全运营报告", "L3", None, "xlsx")])
def test_every_file_is_recorded_before_it_is_offered(home, page, key, content, level, eng, ext):
    b = request_list(home) if page == "8" else _open(page)
    if key == "detail":
        b.choose("dx_set", b.option("dx_set", content))
    before = offered(b)
    assert not before and register(home) == [] and not errors(b)
    told = export(b, key, note="抽查")
    r, = register(home)
    assert f"已登记，导出编号 {r['number']}" in told and offered(b) == [r["file"]]
    assert (r["content"], r["level"], r["eng_key"], r["username"]) == (content, level, eng, "lead")
    assert r["purpose"] == "review" and r["note"] == "抽查" and r["rows"] > 0
    assert r["file"].endswith(f"_{r['number']}.{ext}") and (r["cells"] > 0) == (ext == "xlsx")
    log = Registry(home).access_log(1)[0]
    assert (log["event"], log["object"], log["rows"]) == ("export", r["file"], r["rows"])
    assert bool(r["print_hash"]) == (key != "inventory")    # a list of fields: nothing to compare
    assert X.check(Registry(home)) == []
    assert X.hashlib.sha256(made(b, key)).hexdigest() == r["file_hash"]


def test_without_a_purpose_there_is_no_file(home):
    b = request_list(home)
    export(b, "pbc", purpose=None)
    assert errors(b) == ["请选择用途"]
    export(b, "pbc", purpose="发给客户", note="客户")
    assert "请说明给谁、做什么" in errors(b)[0]
    assert register(home) == [] and not offered(b)
    assert "已登记" in export(b, "pbc", purpose="发给客户", note="发给客户财务部") and not errors(b)
    assert (register(home)[0]["purpose"], len(offered(b))) == ("client", 1)


def test_one_click_makes_one_file(home, twice):  # noqa: F811
    b = request_list(home)
    pick(b, "用途", "编入审计底稿")
    assert "已登记" in twice(b, GO)
    assert len(register(home)) == 1 == len(offered(b))
    assert form(b, "pbc")["text_input"].value == ""          # the next one is asked again
    pick(b, "用途", "编入审计底稿")
    assert "已登记" in twice(b, GO)
    assert len(register(home)) == 2 and offered(b) == [register(home)[0]["file"]]


def test_a_file_is_offered_for_what_was_chosen(home):
    """With another table or company chosen, the button below would hand out something else."""
    b = _open("13")
    export(b, "detail")
    first = offered(b)
    b.choose("dx_set", b.option("dx_set", "银行流水"))
    assert len(first) == 1 and not offered(b)
    export(b, "detail")
    assert offered(b)[0] != first[0]
    assert [r["content"] for r in register(home)] == ["银行流水", "序时账明细"]


def test_a_file_stays_with_its_engagement(home):
    Registry(home).create_engagement("乙项目", "lead")
    b = _open("13")
    export(b, "paper")
    assert len(offered(b)) == 1
    for name in ("乙项目", "华辰"):
        b.choose("eng_key", name)
        assert not offered(b)


def test_a_read_only_copy_can_be_exported(team):  # noqa: F811
    """It changes nothing in the engagement, and the entry is kept all the same."""
    sign_in(team, "lead", "13")
    b = sign_in(team, "prep", "13")
    assert "只读" in "".join(x.value for x in b.at.sidebar.markdown)
    assert "已登记" in export(b, "paper") and "没有保存" not in shown(b, "warning")
    r, = X.register(team)
    assert r["username"] == "prep" and offered(b) == [r["file"]]


def test_the_page_in_english(home):
    b = _open("13", "en")
    f = form(b, "paper")
    assert (f["button"].label, f["selectbox"].label) == ("Record it and make the file", "Purpose")
    f["button"].click()
    b.click()
    assert len(errors(b)) == 1
    assert "Recorded, export number EX-" in export(b, "paper", "For the client", "For their CFO")
    assert b.at.get("download_button")[-1].proto.label.startswith("Download ")
    b = _open("15", "en")
    assert "Exports & tracing" in [t.label for t in b.at.tabs]
    assert list(tables(b, "Exported by")[0]["Purpose"]) == ["For the client"]


# ----------------------------------------------------------------- found again
def test_a_file_is_traced_on_the_page(home, twice):  # noqa: F811
    b = _open("13")
    export(b, "paper")
    paper = without_info(made(b, "paper"))
    b.choose("dx_set", b.option("dx_set", "银行流水"))
    export(b, "detail")
    bank, number = register(home)[0]["number"], register(home)[1]["number"]
    rows = list(openpyxl.load_workbook(io.BytesIO(made(b, "detail")))["银行流水"].iter_rows(
        values_only=True))[20:40]
    b = _open("15")
    press(b, "溯源")
    assert errors(b) == ["请先选择文件或粘贴内容。"]
    told = trace(b, "发现的.xlsx", paper)
    assert f"“发现的.xlsx” 来自 1 次导出：{number}" in told and "百万分之一" in told
    hit = tables(b, "吻合")[0]
    assert hit.loc[0, ["编号", "依据", "导出人", "内容"]].tolist() == [
        number, "看不见的标记，并写有编号", "lead", "审计底稿"]      # at the foot of each page
    assert "组" not in hit and "占该次导出" not in hit                    # they are about rows
    told = ask(b, "\n".join("\t".join("" if v is None else str(v) for v in r) for r in rows))
    assert "只能作为线索" in told and number not in told and "同一组" not in told
    hit = tables(b, "吻合")[0]
    assert hit.loc[0, ["编号", "吻合"]].tolist() == [bank, "20 / 20 行"] and "组" not in hit
    assert "编号可以抄写" in ask(b, bank.lower().replace("-", " "))
    assert "登记中没有" in ask(b, "EX-0000-0000")
    assert "没有可以比对的内容" in ask(b, "明天上午十点开会")
    told = ask(b, "2020-05-06\t没有导出过的公司\t417398.55")
    assert "没有查到。共比对 1 行" in told and "不到三行" in told
    n = len([x for x in Registry(home).access_log(None) if x["event"] == "file traced"])
    field(b, "粘贴内容，或输入打印件上的编号").set_value(bank)
    twice(b, "溯源", after=(X, "trace"))
    assert n == 6 and len([x for x in Registry(home).access_log(None)
                           if x["event"] == "file traced"]) == 7
    assert "没能比对" not in shown(b, "caption")


def test_the_clients_original_is_said_to_be_one(home):
    """Its rows stand in the exports, too; as a clue only that would point to a colleague."""
    b = _open("13")
    export(b, "detail")
    export(b, "detail", "进一步分析")
    c = db.connect(Registry(home).engagement_path(1))
    file_id, name = c.execute("SELECT file_id, original_name FROM source_files WHERE "
                           "doc_type='序时账'").fetchone()
    data = intake.file_content(c, file_id)
    c.close()
    b = _open("15")
    told = trace(b, "邮件附件.xlsx", data)
    assert f"就是客户提供的原件（收到时的文件名：{name}）" in told and "线索" not in told
    assert not tables(b, "吻合") and "登记文件外流" not in [x.label for x in b.at.button]
    wb = openpyxl.load_workbook(io.BytesIO(data))           # saved again, it is another file
    buf = io.BytesIO()
    wb.save(buf)
    told = trace(b, "邮件附件.xlsx", buf.getvalue())
    assert "出现在 2 次导出中。同一组的导出都含有这些行" in told and "只能作为线索" in told
    assert list(tables(b, "吻合")[0]["组"]) == ["1", "1"]


def test_a_broken_file_is_said_so(home):
    b = _open("15")
    assert "无法读取这个文件" in trace(b, "x.xlsx", b"PK\x03\x04no workbook")
    assert not b.at.exception and not tables(b, "吻合")


def test_a_reviewer_sees_their_own_engagements_only(people):  # noqa: F811
    """That there is a match may be known, not which file or whose."""
    b = sign_in(people, "lead", "13")
    export(b, "paper", note="给合伙人看的")
    found = without_info(made(b, "paper"))
    number, = [r["number"] for r in X.register(people)]
    b = sign_in(people, "rev", "15")
    told = trace(b, "f.xlsx", found)
    assert "还有 1 次吻合的导出属于你不参与的项目，请由管理员溯源" in told
    page = " ".join(str(getattr(x, "value", "")) for x in b.at.main)
    assert number not in page and "给合伙人看的" not in page and not tables(b, "吻合")
    assert "还没有登记的导出" in shown(b, "info")
    b = sign_in(people, "boss", "15")                       # an administrator, but no member
    assert number in trace(b, "f.xlsx", found)
    assert list(tables(b, "导出人")[-1]["编号"]) == [number]
    assert "15" not in [o.split(" ")[0] for o in sign_in(people, "prep", "14")._get("nav").options]


def test_a_leak_is_looked_into_by_somebody_else(people, twice):  # noqa: F811
    b = sign_in(people, "lead", "13")
    export(b, "paper")
    number, = [r["number"] for r in X.register(people)]
    b = sign_in(people, "boss", "15")
    ask(b, number)
    press(b, "登记文件外流")
    assert "请说明在哪里、怎样发现的" in errors(b)[0]
    field(b, "在哪里、怎样发现的").set_value("客户在一个网盘链接里看到")
    press(b, "登记文件外流")
    assert errors(b) == ["请填写发现时间"]                   # what was typed is still there
    field(b, "发现时间").set_value(now(people))
    assert "已登记为事件 IN-" in twice(b, "登记文件外流")
    e, = [x for x in people.access_log(None) if x["event"] == "leak reported"]
    assert (e["username"], e["object"], e["eng_key"], e["detail"]) == (
        "boss", number, 1, "lead: 客户在一个网盘链接里看到")
    case = next(o for o in b._get("ds_case").options if "DS-09" in o)
    b.choose("ds_case", case)
    assert f"导出 {number}" in " ".join(str(getattr(x, "value", "")) for x in b.at.main)
    assert "分派" in [x.label for x in b.at.button]


def test_an_altered_register_is_shown(home):
    b = _open("13")
    export(b, "paper")
    export(b, "detail")
    b = _open("15")
    assert "共 2 次，与操作日志逐条核对一致" in shown(b, "caption")
    with sqlite3.connect(Registry(home).path) as c:
        c.execute("UPDATE exports SET purpose='papers' WHERE content='审计底稿'")
    c.close()
    b = _open("15")
    assert "1 次导出的登记与操作日志不一致" in shown(b, "error")
    assert list(tables(b, "问题")[-1]["问题"]) == ["登记的内容与操作日志不符"]
    c = db.connect(Registry(home).engagement_path(1))
    assert any("导出的登记" in x["item"] for x in security.open_items(c, Registry(home)))
    c.close()


def test_exports_from_older_versions_are_counted(home):
    reg = Registry(home)
    reg.log("lead", "export", "审计底稿", eng_key=1, obj="old.xlsx", rows=10)
    b = request_list(home)
    export(b, "pbc")
    b = _open("15")
    assert "另有 1 次由 V5.9 之前的版本导出，没有编号" in shown(b, "caption")
    assert X.check(reg) == []


def test_an_older_engagement_gets_its_key_with_the_first_export(team):  # noqa: F811
    """Not when it is opened: that would be a change to save, by somebody who only looked. Nor in
    a read-only copy, where nobody would find it again; its exports have their marks."""
    def keys(path) -> int:
        c = sqlite3.connect(path)
        n, = c.execute("SELECT COUNT(*) FROM protect_meta WHERE k='trace_key'").fetchone()
        c.close()
        return n
    path = team.engagement_path(1)
    assert keys(path) == 0                                 # the demo of the tests has none
    b, p = sign_in(team, "lead", "13"), sign_in(team, "prep", "13")
    assert "所有更改均已保存" in "".join(x.value for x in b.at.sidebar.markdown)
    export(p, "paper")
    export(b, "paper")
    mine, copy = X.register(team)
    assert (mine["username"], bool(mine["print_hash"])) == ("lead", True)
    assert (copy["username"], copy["print_hash"], copy["cells"] > 10_000) == ("prep", None, True)
    press(b, "签入")
    assert keys(path) == 1


def test_the_readable_conflict_copy_is_recorded(team, on):  # noqa: F811
    """V5.8's way to read an encrypted conflict copy hands out a whole engagement."""
    path = Path(team.engagement_path(1))
    (path.parent / "eng_0001-PC.db").write_bytes(path.read_bytes())
    b = enter("lead", LEAD, "14")
    b.choose("enc_conflict", b.option("enc_conflict", "engagements"))
    assert "已登记" in export(b, "conflict", "其他", "与现在的文件比较")
    r, = X.register(team)
    assert (r["content"], r["level"], r["eng_key"], r["rows"]) == ("冲突副本", "L4", 1, None)
    assert made(b, "conflict").startswith(b"SQLite format 3") and offered(b) == [r["file"]]
