"""V5.6.2: a click does its work once and says so, a note stays with its record, and a text that
nobody wrote is empty.

A second click while the page still works on the first one starts the page again with the same
button pressed. The work was then done twice; or, as the list had moved on, the next record was
changed as well."""
import ast
import re
import sqlite3
import tomllib

import pandas as pd
import pytest
import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx
from streamlit.runtime.scriptrunner_utils.script_requests import RerunData
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Widget

import agents
import db
import demo_cn as D
import pages_cn
import pipeline
import planning
import protect
import teamfolder
from registry import Registry
from test_v50_agents import LOOK, Scripted, finding
from test_v561_choices import ROOT, Browser, _open

PAGES = [ROOT / "main.py", *sorted(ROOT.glob("pages_*.py"))]


# ----------------------------------------------------------------- what a person does
def field(b: Browser, text: str, near: str = "", button: bool = False):
    """By its text on the page ("确认导入…": by how it begins); near: the text of a field in the
    same form."""
    ws = [w for w in [*b.at.main, *b.at.sidebar] if isinstance(w, Widget)]
    form = next(w.proto.form_id for w in ws if w.label == near and w.proto.form_id) \
        if near else None
    return next(w for w in ws if (w.type == "button") == button and not w.proto.disabled
                and form in (None, w.proto.form_id)
                and (w.label == text or text[-1] == "…" and w.label.startswith(text[:-1])))


def pick(b: Browser, text: str, entry: int | str, near: str = "") -> str:
    """Choose in a list: an entry by its place, or by how it begins."""
    w = field(b, text, near)
    entry = w.options[entry] if isinstance(entry, int) else next(
        o for o in w.options if o.startswith(entry))
    b.shown[w.id] = entry
    if not w.proto.form_id:                          # a browser sends it at once
        b.click()
    return entry


def upload(b: Browser, text: str, *files: tuple[str, bytes]) -> None:
    w = field(b, text)
    files = [(name, data, "application/octet-stream") for name, data in files]
    w.set_value(files if w.accept_multiple_files else files[0])
    if not w.proto.form_id:
        b.click()


def beside(b: Browser, text: str, old: list) -> None:
    """The message stands at the button pressed: it was up to two screens above it."""
    page = [x for x in b.at.main if not hasattr(x, "children")]
    at = [i for i, x in enumerate(page) if getattr(x, "label", None) == text]
    told = [i for i, x in enumerate(page) if x.type == "success" and x.value not in old]
    if at and told:                                  # else: a toast, or the form has gone
        assert min(abs(i - j) for i in at for j in told) <= 8


def place(b: Browser, text: str, near: str) -> list | None:
    """The blocks around a button, each by its place in the next. The browser tears down and
    builds anew what has moved: the page jumps to the top, and the message is out of sight."""
    def around(node, path=()):
        for i, x in node.children.items():
            if hasattr(x, "children"):
                yield from around(x, (*path, (i, x.type)))
            else:
                yield getattr(x, "id", None), path
    try:
        return dict(around(b.at.main)).get(field(b, text, near, button=True).id)
    except StopIteration:
        return None


def said(b: Browser) -> str:
    return " | ".join(x.value for x in [*b.at.success, *b.at.toast])


def press(b: Browser, text: str, near: str = "") -> str:
    field(b, text, near, button=True).click()
    b.click()
    return said(b)


@pytest.fixture
def late(monkeypatch):
    """A second click that was sent before the browser had the new page, and so still with the
    old texts: neither the page nor any choice on it may change."""
    def looks(b: Browser) -> list:
        return [b.at.title[0].value, *((w.label, b.shown[w.id]) for w in b._choices())]

    def go(b: Browser, sent) -> None:
        drawn, said = looks(b), pages_cn.SAID
        monkeypatch.setattr(pages_cn, "DOUBLE_CLICK", 60)
        monkeypatch.setattr(pages_cn, "SAID", 60)                  # on a busy computer, too
        b._look(b.at._run(sent))
        monkeypatch.setattr(pages_cn, "DOUBLE_CLICK", 0)
        monkeypatch.setattr(pages_cn, "SAID", said)
        assert looks(b) == drawn
    return go


@pytest.fixture
def twice(monkeypatch, late):
    """Press a button twice. The second click comes at the worst moment: something is written,
    and the page has not noted yet that it is done. Then once more, late."""
    real, queued, wrote = sqlite3.connect, [], []

    def second() -> None:
        ctx = get_script_run_ctx(suppress_warning=True)
        if ctx and queued:
            ctx.script_requests.request_rerun(RerunData(widget_states=queued.pop()))

    def on_sql(sql: str) -> None:
        if re.match(r"\s*(INSERT|UPDATE|DELETE)\b(?!.{0,30}log)", sql, re.I):
            wrote.append(sql)
        elif sql.strip().upper() == "COMMIT" and wrote:
            second()

    def connect(*a, **kw):
        c = real(*a, **kw)
        c.set_trace_callback(on_sql)
        return c
    monkeypatch.setattr(sqlite3, "connect", connect)

    def go(b: Browser, text: str, near: str = "", after: tuple | None = None) -> str:
        """after: (module, name) of the work, if it writes no database"""
        if after:
            work = getattr(*after)

            def then(*a, **kw):
                out = work(*a, **kw)
                second()
                return out
            monkeypatch.setattr(*after, then)
        before, old = place(b, text, near), [x.value for x in b.at.success]
        field(b, text, near, button=True).click()
        sent = b.states()
        queued.append(sent)
        wrote.clear()
        b.click()
        assert not queued                            # the second click was sent
        late(b, sent)
        beside(b, text, old)
        assert place(b, text, near) in (before, None)
        return said(b)
    return go


def sql(home: str, query: str, *args) -> list:
    c = db.connect(Registry(home).engagement_path(1))
    out = [r[0] if len(r) == 1 else tuple(r) for r in c.execute(query, args).fetchall()]
    c.commit()
    c.close()
    return out


def count(home: str, table: str) -> int:
    return sql(home, f"SELECT COUNT(*) FROM {table}")[0]


# ----------------------------------------------------------------- one click, one record
def test_a_project_is_made_renamed_and_archived_once(home, twice):
    """The second click renamed or archived the first project of the list, too."""
    def projects() -> list:
        return [(e["name"], e["status"]) for e in Registry(home).list_engagements(True)]
    b = _open("14")
    field(b, "新审计项目名称").set_value("乙项目")
    assert "已创建审计项目 2" in twice(b, "创建审计项目")
    assert projects() == [("华辰", "Active"), ("乙项目", "Active")]
    pick(b, "审计项目", "乙项目")
    field(b, "新名称").set_value("丙项目")
    assert "已将“乙项目”重命名为“丙项目”" in twice(b, "重命名")
    assert projects() == [("华辰", "Active"), ("丙项目", "Active")]
    pick(b, "归档 / 恢复", "丙项目")
    assert "已归档“丙项目”" in twice(b, "归档")
    assert projects() == [("华辰", "Active"), ("丙项目", "Archived")]


def test_the_open_project_is_archived_once(home, twice):
    """Another one opens then, which wiped out the message and let the second click through."""
    reg = Registry(home)
    reg.create_engagement("乙项目", "lead")
    b = _open("14")
    pick(b, "归档 / 恢复", "华辰")
    assert "已归档“华辰”" in twice(b, "归档")
    assert b.text("eng_key") == "乙项目" and b.at.toast     # the page is at its top again
    log = [x for x in reg.access_log() if "archived" in str(x).lower()]
    assert len(log) == 1, log


def test_a_risk_is_added_once(home, twice):
    """Module 6: the second click also decided on the next prompt of the list."""
    b, n = _open("6"), count(home, "risks")
    pick(b, "层次", "财务报表层次")
    field(b, "风险描述").set_value("收入跨期")
    assert "已保存风险" in twice(b, "保存", near="风险描述")
    prompt = pick(b, "处理提示", 1).split(" · ")[1]
    assert f"已转为待评估风险：{prompt}" in twice(b, "转为风险（待评估）")
    assert sql(home, "SELECT title FROM risks ORDER BY risk_id")[n:] == ["收入跨期", prompt]
    left = len(field(b, "处理提示").options)
    pick(b, "处理提示", 1)
    field(b, "不作为风险的理由").set_value("金额很小")
    assert "已记录为不作为风险" in twice(b, "不作为风险")
    assert len(field(b, "处理提示").options) == left - 1


def test_a_refused_follow_up_leaves_no_risk(home, twice):
    """Module 4: the risk was written before the follow-up was checked; the second try made
    another one."""
    b, n = _open("4"), count(home, "risks")
    field(b, "据此在风险登记表中新增一项待评估风险").set_value(True)
    pick(b, "跟进状态", "已关闭")
    press(b, "保存", near="审计人员分析")
    assert "请记录审计人员分析" in b.at.error[0].value and count(home, "risks") == n
    field(b, "审计人员分析").set_value("已核对合同")
    assert "已保存" in twice(b, "保存", near="审计人员分析")
    assert count(home, "risks") == n + 1 and count(home, "analytics_followups") == 1


def test_a_materiality_version_is_saved_and_activated_once(home, twice):
    b, query = _open("5"), "SELECT percentage FROM materiality_versions ORDER BY version_id"
    n = len(sql(home, query))
    for pct in (4.0, 6.0):
        field(b, "百分比 %").set_value(pct)
        field(b, "修订原因").set_value("管理层更新了预测")
        assert "并设为现行版本" in twice(b, "保存为现行版本")
    assert sql(home, query)[n:] == [0.04, 0.06]
    field(b, "百分比 %").set_value(8.0)
    field(b, "修订原因").set_value("再次更新")
    press(b, "保存为现行版本")
    chosen = pick(b, "要启用的版本", 1)
    field(b, "原因（必填，留痕）").set_value("恢复原基准")
    assert "已设为现行版本" in twice(b, "启用版本")
    active = sql(home, "SELECT version_id FROM materiality_versions WHERE is_active=1")
    assert len(active) == 1 and chosen.startswith(f"v{active[0]}")


def test_an_adjustment_line_is_added_and_deleted_once(home, twice):
    """Module 7: the second click deleted the next line, too."""
    b = _open("7")
    assert "已载入 3 行" in twice(b, "载入示例审计调整（AJE-01、AJE-02）")
    ids = sql(home, "SELECT adjustment_id FROM audit_adjustments ORDER BY adjustment_id")
    field(b, "金额（正数表示增加该科目）").set_value(1000.0)
    assert "已新增审计调整行" in twice(b, "新增", near="摘要")
    assert len(ids) == 3 and count(home, "audit_adjustments") == 4
    assert field(b, "金额（正数表示增加该科目）").value == 1000      # stays for the other side
    pick(b, "待处理行", str(ids[1]))
    assert f"已删除待处理行 {ids[1]}" in twice(b, "删除待处理行")
    assert sql(home, "SELECT adjustment_id FROM audit_adjustments ORDER BY adjustment_id"
               )[:2] == [ids[0], ids[2]] and count(home, "audit_adjustments") == 3


def test_only_the_chosen_alert_is_reviewed(home, twice):
    """Module 10.2: the second click cleared the first alert of the list, too."""
    b, n = _open("10.1"), count(home, "populations")
    assert "已保存" in twice(b, "保存总体并写入抽样数据")
    assert count(home, "populations") == n + 1
    c = db.connect(Registry(home).engagement_path(1))
    db.save_alerts(c, 1, [{"entity_id": 3, "alert_key": k, "transaction_hash": k,
                           "alert_type": "DUPLICATE", "severity": "High", "alert_score": s,
                           "description": k} for k, s in (("甲", 90), ("乙", 80), ("丙", 70))])
    c.close()
    b = _open("10.2")
    pick(b, "异常提示", 1)
    field(b, "理由", near="新状态").set_value("已核对至红字发票")
    assert "提示状态已改为“已排除”" in twice(b, "保存复核")
    assert sql(home, "SELECT alert_key FROM alert_reviews") == ["乙"]


def test_a_request_and_a_misstatement_are_added_once(home, twice):
    b, n = _open("8"), count(home, "pbc_requests")
    field(b, "其他资料名称").set_value("盘点表")
    assert twice(b, "新增") and count(home, "pbc_requests") == n + 1
    b, n = _open("12"), count(home, "misstatements")
    pick(b, "性质", "列报及披露错报")
    field(b, "错报描述").set_value("未披露关联方担保")
    field(b, "涉及金额").set_value(100000.0)
    assert twice(b, "保存错报") and count(home, "misstatements") == n + 1


def test_a_test_is_recorded_once(home, twice):
    c = db.connect(Registry(home).engagement_path(1))
    db.save_samples(c, 1, [{"entity_id": 3, "account_code": "6001", "transaction_hash": h,
                            "sample_type": "Target", "selection_reason": "金额重大",
                            "testing_status": "Not tested", "reuse_status": "Not reusable"}
                           for h in ("甲", "乙")])
    c.close()
    b = _open("11")
    w = field(b, "已测试的认定")
    b.shown[w.id] = w.options[:2]
    field(b, "复核人").set_value("张三")
    assert "已记录 2 项认定测试" in twice(b, "记录测试")
    assert count(home, "evidence_tests") == 2
    assert field(b, "复核人").value == "张三"          # stays for the next sample


def test_audited_amounts_and_a_new_look_at_reuse_are_confirmed(home, twice):
    """Both write, and the page looked the same as before."""
    reg = Registry(home)
    path = reg.engagement_path(reg.create_engagement("样例", "lead"))
    pipeline.build_demo(path)
    c = db.connect(path)
    pipeline.run_sampling(c, 1, db.active_materiality(c, 1)["te"], method="MUS")
    c.close()
    b = _open("10.1")
    b.choose("eng_key", "样例")
    assert "已保存审定金额" in twice(b, "保存审定金额并评价")
    b.choose("nav", "11 审计证据及复用")
    assert "已重新评估所有样本的复用状态" in twice(b, "重新评估复用")


def test_a_file_is_received_and_imported_once(home, twice):
    """Every import is a version of its own, and the second click made one more."""
    def demo(key: str) -> tuple[str, bytes]:
        return "第二版 " + D.FILES[key], (ROOT / D.DEMO_DIR / D.FILES[key]).read_bytes()
    b, n = _open("1"), count(home, "source_files")
    upload(b, "上传客户资料（可多选）", ("甲.csv", b"a,b\n1,2\n"), ("乙.csv", b"a,b\n3,4\n"))
    twice(b, "接收", near="资料类型")
    assert "已接收 甲.csv | 已接收 乙.csv" in said(b) and count(home, "source_files") == n + 2
    n = count(home, "tb_datasets")
    assert twice(b, "确认导入（形成新的数据版本）") and count(home, "tb_datasets") == n + 1
    b, n = _open("3"), count(home, "consol_datasets")
    assert twice(b, "确认导入（形成新的数据版本）") and count(home, "consol_datasets") == n + 1
    b, n = _open("9"), count(home, "bank_statements")
    upload(b, "银行流水…", demo("bank_boc"))
    assert "已导入 1 个账户" in twice(b, "确认导入…")
    assert count(home, "bank_statements") == n + 1


def test_receiving_nothing_says_so(home):
    """Without a file the button did nothing, as when the click was lost."""
    for page in ("1", "3"):
        b = _open(page)
        press(b, "接收")
        assert "请先选择文件。" in [x.value for x in b.at.error], page


def test_a_day_the_model_found_is_filed_once(home, twice):
    """Module 15: the second click filed the next day of the list, too."""
    b = _open("15")
    pick(b, "日志来源", 1)
    press(b, "运行模型")
    chosen = pick(b, "建案", 1)
    assert "已建案" in twice(b, "建案")
    c = sqlite3.connect(Registry(home).path)
    filed = c.execute("SELECT flag_key FROM security_reviews").fetchall()
    c.close()
    assert len(filed) == 1 and chosen.split(" · ")[0] in filed[0][0]


def test_a_decision_is_for_one_finding(home, twice):
    """The browser knows a box without a key by its place in the list: after the decision the open
    "Adopt" box stood there for the next finding, its button under the mouse."""
    def boxes(node, card: str = ""):
        for x in node.children.values():
            if hasattr(x, "children"):
                yield from boxes(x, getattr(x.proto, "id", "") or card)
            elif getattr(x, "label", "") == "确认采纳":
                yield card.split("-")[-1], x.key.split("_")[-1]
    agents.start(Registry(home).engagement_path(1), 1, "lead", Scripted(LOOK, {
        "journal": [finding(title=t) for t in ("甲", "乙", "丙")]}), only=("journal",), wait=True)
    b = _open("16")
    assert list(boxes(b.at.main)) == [(f"ag_card_{n}", str(n)) for n in (1, 2, 3)]
    assert "已采纳" in twice(b, "确认采纳")
    assert list(boxes(b.at.main)) == [(f"ag_card_{n}", str(n)) for n in (2, 3)]
    assert "请说明驳回理由" in press(b, "确认驳回")     # low in the window the box cuts it off
    assert sql(home, "SELECT status FROM agent_findings ORDER BY finding_id") == [
        "已采纳", "待确认", "待确认"]


def test_a_full_number_is_shown_and_logged_once(home, twice):
    """Module 15: the first view was logged and the number wiped out by the second click."""
    b = _open("15")
    field(b, "理由（将记录在操作日志中）").set_value("编制银行询证函")
    assert "已记录查看理由" in twice(b, "查看完整号码", after=(protect, "reveal"))
    assert re.fullmatch(r"\d{10,}", b.at.code[0].value)
    c = sqlite3.connect(Registry(home).path)
    assert c.execute("SELECT COUNT(*) FROM access_log WHERE event='reveal'").fetchone() == (1,)
    c.close()
    assert field(b, "理由（将记录在操作日志中）").value == ""         # the next one needs its own


def test_a_click_right_after_the_page_was_drawn_again(home, monkeypatch):
    """It falls on the new button, but still belongs to the first click."""
    b = _open("7")
    field(b, "金额（正数表示增加该科目）").set_value(1000.0)
    monkeypatch.setattr(pages_cn, "DOUBLE_CLICK", 60)
    monkeypatch.setattr(pages_cn, "SAID", 60)
    assert "已新增审计调整行" in press(b, "新增", near="摘要")
    assert "已新增审计调整行" in press(b, "新增", near="摘要")      # and it is still said
    assert count(home, "audit_adjustments") == 1
    monkeypatch.setattr(pages_cn, "DOUBLE_CLICK", 0)
    press(b, "新增", near="摘要")                                  # a click of its own
    assert count(home, "audit_adjustments") == 2


def test_a_second_click_waits_for_the_first():
    """By default Streamlit gives it a run of its own beside the first one, and both write: two
    projects from one double click. With this setting it comes into the run of the first, which
    is what the tests here do."""
    conf = tomllib.loads((ROOT / ".streamlit/config.toml").read_text(encoding="utf-8"))
    assert conf["runner"] == {"fastReruns": False}
    st.get_option("runner.fastReruns")                             # a name that Streamlit knows


def test_a_message_moves_nothing():
    """One element more on the page took the tabs below it back to the first."""
    def page():
        import streamlit as st

        from pages_cn import Once
        once = Once("x")
        if once(st.button("Go", key=once.key)):
            once.done("好了", "done")
        once.said()
        st.tabs(["one", "two"])
    at = AppTest.from_function(page).run()
    places = len(at.main.children)
    at.button[0].click().run()
    assert at.success and len(at.main.children) == places


def test_a_jump_stays_where_it_went(home, late):
    """The late click still says "module 0", or names the project of before."""
    Registry(home).create_engagement("乙项目", "lead")
    b = _open("0")
    field(b, "12 审计错报管理", button=True).click()
    sent = b.states()
    b.click()
    assert b.at.title[0].value == "12 审计错报管理"
    late(b, sent)
    b.choose("nav", "0 项目概览")
    b.choose("portfolio_pick", "乙项目")
    field(b, "在项目概览中打开", button=True).click()
    sent = b.states()
    b.click()
    assert b.text("eng_key") == "乙项目"
    late(b, sent)


def test_a_language_clicked_twice_is_the_one_chosen(home, late):
    """The second click takes the choice away again: the page went back to Chinese."""
    b = _open("12")
    b.choose("mis_sel", b.option("mis_sel", "AJE-002"))
    lang = b._get("lang").id
    b.shown[lang] = []
    sent = b.states()                                              # all other texts are Chinese
    b.choose("lang", "English")
    late(b, sent)
    assert b.at.title[0].value == "12 Misstatements"
    assert b.text("mis_sel").startswith("AJE-002") and b.text("lang") == ["English"]
    b.shown[lang] = []
    b.click()                                                      # and later on: no change
    assert (b.text("nav"), b.text("lang")) == ("12 Misstatements", ["English"])


# ----------------------------------------------------------------- the shared folder
def test_a_check_out_and_a_check_in(home, twice, tmp_path, monkeypatch):
    """The second click took a colleague's project away; or checked the own one out again, and
    nobody else could edit it."""
    monkeypatch.setenv("AUDITSCOPE_TEAM", "1")
    reg = Registry(home, team=True)
    for k in (2, 3):
        reg.create_engagement(f"项目{k}", "lead")
        teamfolder._write_json(teamfolder.lock_path(home, k), {
            "eng_key": k, "user": f"m{k}", "display_name": f"M{k}", "machine": "other",
            "checked_out_at": "2026-12-25 09:00:00", "seen_at": "2026-12-25 09:00:00",
            "saved_at": None, "base_hash": "x"})

    def locks() -> list:
        return [(x["eng_key"], x["user"]) for x in teamfolder.list_locks(home)]
    b = _open("0")
    b.click()
    assert locks() == [(1, "lead"), (2, "m2"), (3, "m3")]
    assert "已签入" in twice(b, "签入", after=(teamfolder, "save"))
    b.click()
    assert locks() == [(2, "m2"), (3, "m3")]
    b.choose("nav", "14 系统管理")
    pick(b, "释放签出", "项目3")
    field(b, "原因（留痕）").set_value("电脑遗失")
    assert "已释放签出" in twice(b, "释放", after=(teamfolder, "release"))
    assert locks() == [(2, "m2")]


def test_an_archived_project_is_checked_in(home, tmp_path, monkeypatch):
    """Its last changes stayed on this computer, and nobody else could edit it."""
    monkeypatch.setenv("AUDITSCOPE_TEAM", "1")
    Registry(home, team=True).create_engagement("乙项目", "lead")
    b = _open("14")
    c = db.connect(str(next(tmp_path.glob("cfg/cache/*/eng_0001.db"))))
    c.execute("UPDATE legal_entities SET entity_name = '新名称'")
    c.commit()
    c.close()
    pick(b, "归档 / 恢复", "华辰")
    assert "已归档“华辰”" in press(b, "归档")
    assert [x["eng_key"] for x in teamfolder.list_locks(home)] == [2]
    assert set(sql(home, "SELECT entity_name FROM legal_entities")) == {"新名称"}


def test_a_password_is_for_one_user(home):
    """It stayed in its field: the next user whose role was changed got it as well."""
    reg = Registry(home)
    for u in ("a.first", "b.second"):
        reg.create_user(u, u, "Preparer", "own-password-" + u)
    b = _open("14")
    pick(b, "用户", "a.first")
    field(b, "重置密码").set_value("typed-for-the-first")
    assert press(b, "应用")
    pick(b, "用户", "b.second")
    pick(b, "设置角色", "复核人")
    assert press(b, "应用")
    assert reg.authenticate("a.first", "typed-for-the-first")
    assert reg.authenticate("b.second", "own-password-b.second")["role"] == "Reviewer"


# ----------------------------------------------------------------- a note and its record
@pytest.mark.parametrize("page, text, nth", [
    ("1", "修改已有组成部分或新建", 0), ("2", "记录跟进", 0), ("2", "记录跟进", 1),
    ("3", "记录跟进", 0), ("9", "记录跟进", 0), ("9", "记录跟进", 1), ("9", "记录跟进", 2)])
def test_a_note_stays_with_its_record(home, page, text, nth):
    """Written on one record and then on another one, the second note was lost."""
    b = _open(page)

    def parts() -> tuple:
        ws = [w for w in b.at.main if isinstance(w, Widget)]
        box = [w for w in ws if w.label == text][nth]
        form = next(w.proto.form_id for w in ws[[w.id for w in ws].index(box.id):]
                    if w.proto.form_id)
        return box, [w for w in ws if w.proto.form_id == form]
    for i, note in ((1, "甲说明"), (2, "乙说明")):
        box = parts()[0]
        b.shown[box.id] = box.options[i]
        if not box.proto.form_id:                    # a browser sends it at once
            b.click()
        form = parts()[1]
        next(w for w in form if w.label in ("判断理由", "审计人员处理")).set_value(note)
        next(w for w in form if w.type == "button" and w.label.startswith("保存")).click()
        b.click()
        assert said(b)
    table, col = ("audit_components", "significance_reason") if page == "1" else (
        "validation_followups", "auditor_response")
    assert sorted(sql(home, f"SELECT {col} FROM {table} WHERE {col} LIKE '%说明'")) == [
        "乙说明", "甲说明"]


# ----------------------------------------------------------------- a text nobody wrote
def test_a_missing_text_is_none(tmp_path):
    """pandas 3 has nan for it: true, and "nan" in a field."""
    c = sqlite3.connect(tmp_path / "x.db")
    c.executescript("CREATE TABLE t (a TEXT, n REAL); INSERT INTO t VALUES ('x', 1), (NULL, NULL)")
    df = db.read_sql("SELECT * FROM t", c)
    assert df["a"].tolist() == ["x", None] and pd.isna(df["n"][1])
    c.close()


def test_what_was_never_written_is_an_empty_field(home):
    b = _open("10.2")
    field(b, "处理说明…").set_value("已检查凭证")
    press(b, "保存", near="处理结果")
    b.choose("je_key", b._get("je_key").options[-1])
    assert field(b, "处理说明…").value == ""
    b, n = _open("1"), count(home, "legal_entities")
    assert "更新" in press(b, "保存实体清单") and count(home, "legal_entities") == n
    c = db.connect(Registry(home).engagement_path(1))
    planning.add_pbc(c, 1, [{"item": "销售合同"}], "lead", "2027-01-10", "张三")
    planning.add_pbc(c, 1, [{"item": "出库单"}], "lead")
    c.close()
    b = _open("8")
    assert "nan" not in [str(w.value) for w in [*b.at.text_input, *b.at.text_area]]
    b = _open("15")
    field(b, "理由", near="列").set_value("需要比对制单人与审核人")
    assert press(b, "保存", near="列") and count(home, "data_inventory_reviews") == 1
    assert _open("15").at.title[0].value == "15 数据安全"


# ----------------------------------------------------------------- the pages themselves
WITHOUT = {      # a second click on these shows, opens or computes the same again
    "main.py": {"退出", "加入此团队文件夹", "使用此工作区", "创建工作区", "签出以编辑",
               "接管（闲置超过 … 小时）", "保存", "签入",      # both: guarded in _check_in
               "在项目概览中打开", "str(it['page'])", "一键生成完整演示（示例数据，覆盖每个步骤）",
               "导入 / 重新导入", "预览影响", "前往 10.1 审计抽样"},
    "pages_agents.py": {"开始运行", "停止"},                    # one run at a time
    "pages_evals.py": {"开始评测", "停止"},
    "pages_attacks.py": {"停止"},
    "pages_lock.py": {"我还在", "退出，换别人登录"},
    "pages_cn.py": {"填入下方计算表"},
    "pages_security.py": {"校验日志完整性", "运行模型", "扫描本项目数据库", "回测这些参数",
                          "立即保护"}}


def _scopes(path) -> list[list]:
    """What stands in a file, and in each function of it, without the functions inside."""
    tree, out = ast.parse(path.read_text(encoding="utf-8")), []
    for scope in [tree, *(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))]:
        own, todo = [], list(ast.iter_child_nodes(scope))
        while todo:
            n = todo.pop()
            own.append(n)
            if not isinstance(n, ast.FunctionDef):
                todo += ast.iter_child_nodes(n)
        out.append(own)
    return out


def _calls(nodes, *methods: str) -> list[ast.Call]:
    return [n for n in nodes if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr in methods]


def _given(own: list, name: str, line: int):
    """What a name was given last before a line."""
    out = [(n.lineno, v) for n in own if isinstance(n, ast.Assign) and n.lineno <= line
           for t, v in (zip(n.targets[0].elts, n.value.elts)
                        if isinstance(n.targets[0], ast.Tuple) and isinstance(n.value, ast.Tuple)
                        else [(n.targets[0], n.value)]) if ast.unparse(t) == name]
    return max(out, key=lambda x: x[0])[1] if out else None


def _label(button: ast.Call) -> str:
    text = button.args[0]
    if isinstance(text, ast.Call):                    # L("…", "…"): the Chinese one
        text = text.args[0]
    if isinstance(text, ast.JoinedStr):
        return "".join(x.value if isinstance(x, ast.Constant) else "…" for x in text.values)
    return text.value if isinstance(text, ast.Constant) else ast.unparse(text)


@pytest.mark.parametrize("path", PAGES, ids=lambda p: p.name)
def test_each_button_that_writes_goes_through_once(path):
    found = set()
    for own in _scopes(path):
        inside = []
        for call in (n for n in own if isinstance(n, ast.Call) and "Once(" in ast.unparse(
                _given(own, ast.unparse(n.func), n.lineno) or n.func)):
            inside += ast.walk(call)                  # once(st.button(…)), or ok = …; once(ok)
            inside += [_given(own, x.id, call.lineno) for x in ast.walk(call)
                       if isinstance(x, ast.Name)]
        found |= {_label(n) for n in _calls(own, "button", "form_submit_button")
                  if n not in inside}
    assert found == WITHOUT.get(path.name, set())


@pytest.mark.parametrize("path", PAGES, ids=lambda p: p.name)
def test_a_message_is_kept_and_shown(path):
    kept, shown = set(), {"'mat'", "'mat_act'"}       # these two: in outcome()
    for own in _scopes(path):
        for n in own:                                 # st.rerun() wipes out what is right above
            for body in (getattr(n, k, None) for k in ("body", "orelse", "finalbody")):
                for i, step in enumerate(body if isinstance(body, list) else []):
                    if ast.unparse(step) == "st.rerun()":
                        assert not _calls([x.value for x in body[:i] if isinstance(x, ast.Expr)],
                                          "success", "info", "warning", "error", "toast")
        for n in _calls(own, "say", "noted", "done", "said"):
            who = n.func.value
            who = _given(own, who.id, n.lineno) if isinstance(who, ast.Name) else who
            if not isinstance(who, ast.Call) or not ast.unparse(who.func).endswith("Once"):
                continue
            (shown if n.func.attr == "said" else kept).add(ast.unparse(who.args[0]))
            # A look into the session, as L() is, lets a second click in before the note.
            assert n.func.attr == "said" or not {"L", "tr", "_t", "st"} & {
                x.id for x in ast.walk(n) if isinstance(x, ast.Name)}, n.lineno
    assert kept <= shown


def test_no_form_is_emptied_by_the_browser():
    """It does so at the first click: the second one sends an empty form, takes the place of the
    first, and an uploaded file was not received."""
    assert not [(p.name, n.lineno) for p in PAGES for n in ast.walk(
        ast.parse(p.read_text(encoding="utf-8"))) if isinstance(n, ast.keyword)
        and n.arg == "clear_on_submit"]


def test_no_message_is_in_a_box_that_folds():
    """The box of the exchange rates shuts itself once they are saved, and so does the one for the
    first bank statement: the message was shut in."""
    def inside(node, tree, box=False):
        for n in ast.iter_child_nodes(node):
            if box and isinstance(n, ast.Attribute) and n.attr == "said":
                yield n.lineno
            if box and isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
                for f in tree.body:                   # one step into what is called there
                    if isinstance(f, ast.FunctionDef) and f.name == n.func.id:
                        yield from (x.lineno for x in _calls(ast.walk(f), "said"))
            yield from inside(n, tree, box or isinstance(n, ast.With) and bool(
                _calls([i.context_expr for i in n.items], "expander", "popover")))

    for p in PAGES:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        assert not list(inside(tree, tree)), p.name


def test_a_box_that_shuts_itself_says_it_in_the_corner():
    """The box goes with its button, the page stays where it was scrolled to, and the message was
    out of sight above it."""
    seen = 0
    for p in PAGES:
        tree = ast.parse(p.read_text(encoding="utf-8"))
        funcs = {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}
        for body in (getattr(n, "body", None) for n in ast.walk(tree)):
            for n, after in zip(body, body[1:]) if isinstance(body, list) else ():
                box = _calls([i.context_expr for i in n.items], "expander") \
                    if isinstance(n, ast.With) else []
                shuts = any(k.arg == "expanded" and not isinstance(k.value, ast.Constant)
                            for c in box for k in c.keywords)
                called = [funcs[c.func.id] for c in ast.walk(n) if isinstance(c, ast.Call)
                          and isinstance(c.func, ast.Name) and c.func.id in funcs] if shuts else []
                if any(_calls(ast.walk(x), "done") for x in [n, *called] if shuts):
                    said = _calls(ast.walk(after), "said")
                    assert said and said[0].keywords, f"{p.name}:{n.lineno}"
                    seen += 1
    assert seen >= 6


def test_tabs_are_known_by_a_key():
    """By their place on the page only, the first was open again when a warning came or went."""
    keys = [{k.arg: ast.unparse(k.value) for k in n.keywords}.get("key") for p in PAGES
            for n in _calls(ast.walk(ast.parse(p.read_text(encoding="utf-8"))), "tabs")]
    assert None not in keys and len(keys) == len(set(keys))


def test_a_missing_text_is_read_in_one_way():
    """agent_tools.py: what the agents read stays as it is."""
    files = [*ROOT.glob("*.py"), *ROOT.glob("engines/*.py")]
    assert {p.name for p in files if "pd.read_sql" in p.read_text(encoding="utf-8")} == {
        "agent_tools.py", "db.py"}
