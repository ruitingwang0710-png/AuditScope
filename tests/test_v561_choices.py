"""V5.6.1: what is on screen is what is saved - after a switch of language or engagement, and
after a record was saved.

A browser remembers a choice by its text on screen. That text changes with the language, and with
the record it names; two records can have the same one. A browser also keeps what a field holds
for as long as the field is on the page."""
import ast
import json
import pathlib
import re
import shutil

from streamlit.proto.WidgetStates_pb2 import WidgetState, WidgetStates
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import Widget

import db
import fieldwork
import intake
import workspace
from pages_cn import distinct
from registry import Registry

ROOT = pathlib.Path(__file__).resolve().parent.parent


class Browser:
    """AppTest sends a choice under its current text, so it never shows this fault. A browser
    sends the text it last showed, and shows another one only when the server hands it over."""

    def __init__(self, at: AppTest):
        self.at, self.shown = at, {}
        self._look(at.run())

    def _choices(self) -> list:
        return [*self.at.radio, *self.at.selectbox, *self.at.multiselect, *self.at.button_group]

    def _look(self, at: AppTest) -> None:
        assert not at.exception, at.exception
        shown = {}
        for w in self._choices():
            p, many = w.proto, w.type in ("multiselect", "button_group")
            if p.set_value:
                text = list(p.raw_values) if many else p.raw_value or None
            elif w.id in self.shown:
                text = self.shown[w.id]
            elif many:
                text = [w.options[i] for i in p.default]
            else:
                text = w.options[p.default] if p.HasField("default") and w.options else None
            shown[w.id] = text
        self.shown = shown
        for m in at._last_run_msgs:                     # a part that asks to be run again at once
            if m.HasField("auto_rerun") and m.auto_rerun.interval < 1:
                self.click(fragment=m.auto_rerun.fragment_id)

    def _get(self, key: str):
        return next(w for w in self._choices() if w.key == key)

    def option(self, key: str, start: str) -> str:
        return next(o for o in self._get(key).options if o.startswith(start))

    def text(self, key: str):
        return self.shown[self._get(key).id]

    def choose(self, key: str, text: str) -> None:
        w = self._get(key)
        assert text in w.options
        self.shown[w.id] = [text] if w.type in ("multiselect", "button_group") else text
        self.click()

    def button(self, name: str):
        """By its key or its form; the count that Once puts into them is left out."""
        return next(x for x in self.at.button if name in (
            re.sub(r"#\d+", "", k or "") for k in (x.key, x.form_id)))

    def states(self) -> WidgetStates:
        """What the browser sends with a click: of the buttons only the one pressed."""
        states = WidgetStates()
        for w in (x for x in self.at._tree if isinstance(x, Widget)):
            if w.type == "button" and not w.value:
                continue
            if w.id not in self.shown:
                states.widgets.append(w._widget_state)
                continue
            s, text = WidgetState(id=w.id), self.shown[w.id]
            if isinstance(text, list):
                s.string_array_value.data[:] = text
            elif text is not None:
                s.string_value = text
            states.widgets.append(s)
        return states

    def click(self, button: str | None = None, fragment: str = "") -> None:
        """Press a button, or without one anything else on the page."""
        if button:
            self.button(button).click()
        self._look(self.at._run(self.states(), fragment_id=fragment))


def _open(page: str | None, lang: str = "zh") -> Browser:
    at = AppTest.from_file(str(ROOT / "main.py"), default_timeout=60)
    at.session_state["lang"] = lang
    if page:
        at.session_state["user"] = {"username": "lead", "display_name": "Lead", "role": "Admin"}
        at.session_state["nav"] = page
    return Browser(at)


def test_the_menu_keeps_the_module(home):
    b = _open("0")
    b.choose("nav", "5 重要性水平")
    b.choose("lang", "English")
    assert (b.text("nav"), b.at.title[0].value) == ("5 Materiality", "5 Materiality")
    b.click()                                            # the next click stays on the page
    assert (b.text("nav"), b.at.title[0].value) == ("5 Materiality", "5 Materiality")
    b.choose("lang", "中文")
    b.click()
    assert (b.text("nav"), b.at.title[0].value) == ("5 重要性水平", "5 重要性水平")
    b.choose("nav", "7 集团审计范围")
    assert b.at.title[0].value == "7 集团审计范围"


def test_a_choice_made_before_the_switch_is_the_one_saved(home):
    path = Registry(home).engagement_path(1)
    c = db.connect(path)
    mid, typ, stt = c.execute("SELECT mis_id, type, status FROM misstatements "
                              "ORDER BY mis_id").fetchone()
    assert (typ, stt) == ("事实错报", "未更正")
    b = _open("12", "en")
    b.choose("mis_sel", b.option("mis_sel", "AJE-001"))
    b.choose(f"mis_type_{mid}", "Judgemental")
    b.choose(f"mis_stt_{mid}", "Agreed, not yet booked")
    b.choose("lang", "中文")
    assert (b.text(f"mis_type_{mid}"), b.text(f"mis_stt_{mid}")) == ("判断错报", "客户已同意更正")
    b.click(f"mis_save_{mid}")
    assert tuple(c.execute("SELECT type, status FROM misstatements WHERE mis_id=?",
                           (mid,)).fetchone()) == ("判断错报", "客户已同意更正")
    c.close()


def test_all_companies_is_shown_in_the_new_language(home):
    b = _open("13")
    assert b.text("dx_ent") == "全部公司"
    b.choose("lang", "English")
    assert b.text("dx_ent") == "All companies"
    b.click()
    assert b.text("dx_ent") == "All companies" and b.at.title[0].value.startswith("13 ")


def test_a_case_keeps_its_outcome(home):
    """Module 15: these three had their texts as values, so nothing was left to hand over."""
    b = _open("15")
    b.choose("ds_source", "演示日志（模拟 60 天、8 个用户）")
    b.choose("ds_show", "全部")
    out = next(w.key for w in b._choices() if (w.key or "").startswith("ds_out_"))
    b.choose(out, "确认问题")
    b.choose("ds_sweep", "DS-03 倍数")
    b.choose("lang", "English")
    b.click()
    assert [b.text(k) for k in ("ds_show", out, "ds_sweep")] == [
        "All", "Confirmed problem", "DS-03 multiple"]


def test_the_sign_in_page_keeps_the_workspace_choice(home, tmp_path, monkeypatch):
    monkeypatch.delenv("AUDITSCOPE_HOME")
    monkeypatch.setattr(workspace, "onedrive_roots", lambda: [])
    (tmp_path / "cfg").mkdir()
    pathlib.Path(workspace.config_path()).write_text(json.dumps({"home": home}))
    b = _open(None)
    b.choose("signin_kind", "OneDrive 团队文件夹")
    b.choose("lang_auth", "English")
    b.click()
    assert b.text("signin_kind") == "OneDrive team folder"
    assert [t.label for t in b.at.text_input if t.key] == ["Synced folder"]


def test_a_saved_misstatement_stays_open(home):
    b = _open("12")
    b.choose("mis_sel", b.option("mis_sel", "AJE-001"))
    mid = b.at.session_state["mis_sel"]
    b.at.text_area(key=f"mis_desc_{mid}").set_value("改过的描述")
    b.click(f"mis_save_{mid}")
    said = [x.value for x in b.at.success]
    b.click()                                            # the next click stays on the record
    assert b.text("mis_sel") == "AJE-001 改过的描述"
    assert b.at.text_area(key=f"mis_desc_{mid}").value == "改过的描述"
    assert "已保存，等待复核。" in said


def test_a_new_misstatement_is_added_once(home):
    c = db.connect(Registry(home).engagement_path(1))
    b = _open("12")
    b.choose("mis_kind_0", "列报及披露错报")
    b.at.text_area(key="mis_desc_0").set_value("关联方担保未披露")
    b.at.text_input(key="mis_dis_0").set_value("附注缺少担保事项")
    b.at.number_input(key="mis_amt_0").set_value(1000.0)
    b.click("mis_save_0")
    b.click(f"mis_save_{b.at.session_state['mis_sel']}")
    assert c.execute("SELECT COUNT(*) FROM misstatements WHERE description = '关联方担保未披露'"
                     ).fetchone()[0] == 1
    assert b.text("mis_sel").endswith(" 关联方担保未披露")
    b.choose("mis_sel", "新增错报")                          # and the next one starts empty
    assert b.at.text_area(key="mis_desc_0").value == ""
    c.close()


def test_a_risk_is_added_once_and_stays_open(home):
    c = db.connect(Registry(home).engagement_path(1))
    b = _open("6")

    def save(title: str) -> None:
        b.shown[next(w for w in b.at.selectbox if w.label == "层次").id] = "财务报表层次"
        next(t for t in b.at.text_input if t.label == "风险描述").set_value(title)
        b.click(f"rk_form_{b.at.session_state['rk_sel']}")
    n = c.execute("SELECT COUNT(*) FROM risks").fetchone()[0]
    save("收入跨期")
    save("收入跨期及退货")
    b.click()
    assert b.text("rk_sel").endswith(" 收入跨期及退货")
    assert c.execute("SELECT COUNT(*) FROM risks").fetchone()[0] == n + 1
    c.close()


def _second_engagement(home) -> tuple[Registry, int]:
    reg = Registry(home)
    key = reg.create_engagement("乙项目", "lead")
    shutil.copyfile(reg.engagement_path(1), reg.engagement_path(key))
    c = db.connect(reg.engagement_path(key))
    c.execute("UPDATE misstatements SET description = '乙项目的错报', found_by = '乙项目的程序'")
    c.commit()
    c.close()
    return reg, key


def test_another_engagement_has_its_own_values_in_the_form(home):
    """The same record number in both: one client's text must not be saved with the other."""
    reg, key = _second_engagement(home)
    b = _open("12")
    b.choose("mis_sel", b.option("mis_sel", "AJE-001"))
    mid = b.at.session_state["mis_sel"]
    b.choose("eng_key", "乙项目")
    b.choose("mis_sel", "AJE-001 乙项目的错报")
    b.click(f"mis_save_{mid}")                           # nothing was typed
    c = db.connect(reg.engagement_path(key))
    assert tuple(c.execute("SELECT description, found_by FROM misstatements WHERE mis_id=?",
                           (mid,)).fetchone()) == ("乙项目的错报", "乙项目的程序")
    c.close()
    assert (b.text("eng_key"), b.at.title[0].value) == ("乙项目", "12 审计错报管理")
    b.choose("eng_key", "华辰")
    assert b.text("mis_sel") == "新增错报" and b.at.title[0].value == "12 审计错报管理"


def test_a_renamed_engagement_stays_open(home):
    reg, key = _second_engagement(home)
    b = _open("14")
    b.choose("eng_key", "乙项目")
    reg.rename_engagement(key, "丙项目", "lead")
    b.click()
    b.click()                                            # was: silently the first engagement
    assert (b.at.session_state["eng_key"], b.text("eng_key")) == (key, "丙项目")


def test_records_with_the_same_text_get_their_number():
    assert distinct({21: "账.xlsx", 22: "账.xlsx", 23: "流水.xlsx"}) == {
        21: "账.xlsx #21", 22: "账.xlsx #22", 23: "流水.xlsx"}
    assert distinct({"a": "JE-02 50", "b": "JE-01 100", "c": "JE-01 100"}) == {
        "a": "JE-02 50", "b": "JE-01 100 #1", "c": "JE-01 100 #2"}


def test_two_engagements_with_the_same_name_can_both_be_opened(home):
    reg, key = _second_engagement(home)
    reg.rename_engagement(key, "华辰", "lead")
    b = _open("12")
    for i, k in ((0, 1), (1, key), (0, 1)):
        b.choose("eng_key", b._get("eng_key").options[i])
        assert b.at.session_state["eng_key"] == k


def _receive(home, text: str) -> int:
    """A journal the client sends, always under the same name."""
    c = db.connect(Registry(home).engagement_path(1))
    fid, _ = intake.store_file(c, intake.engagement_id(c), (
        "日期,凭证号,摘要,科目编码,借方,贷方\n" f"2026-01-05,1,{text},1001,100,0\n").encode(),
        "客户序时账.csv", "序时账", "lead")
    c.close()
    return fid


def test_a_corrected_file_under_the_old_name_is_the_one_read(home):
    """Module 9 listed the new file first, and read the old one after the next click."""
    old, new = _receive(home, "旧"), _receive(home, "更正后")
    b = _open("9")
    b.choose("jn_src", "选择已接收的序时账")
    b.click()
    assert b.at.session_state["jn_fid"] == new
    b.choose("jn_fid", f"客户序时账.csv #{old}")
    b.click()
    assert b.at.session_state["jn_fid"] == old


def test_the_file_in_use_stays_when_another_of_its_name_arrives(home):
    mine = _receive(home, "旧")
    b = _open("9")
    b.choose("jn_src", "选择已接收的序时账")
    assert b.text("jn_fid") == "客户序时账.csv"
    new = _receive(home, "更正后")
    for _ in range(3):
        b.click()
        assert (b.at.session_state["jn_fid"], b.text("jn_fid")) == (mine, f"客户序时账.csv #{mine}")
    assert f"客户序时账.csv #{new}" in b._get("jn_fid").options


def test_equal_lines_of_a_voucher_are_two_flags(home):
    """The outcome of the first one was recorded at the second one."""
    c = db.connect(Registry(home).engagement_path(1))
    eid, ent, first = c.execute("SELECT engagement_id, entity_id, flag_key FROM je_flags "
                                "WHERE rule='JE-08'").fetchone()
    second = first + "0"
    cols = ("engagement_id, jds_id, entity_id, rule, rule_name, severity, voucher_key, "
            "voucher_date, account_code, amount, source_row, message")
    c.execute(f"INSERT INTO je_flags (flag_key, {cols}) SELECT ?, {cols} FROM je_flags "
              "WHERE flag_key=?", (second, first))
    c.commit()
    b = _open("10.2")
    b.choose("je_ent", c.execute("SELECT entity_name FROM legal_entities WHERE entity_id=?",
                                 (ent,)).fetchone()[0])
    for n, k in ((1, second), (0, first), (1, second)):
        b.choose("je_key", [o for o in b._get("je_key").options if o.startswith("JE-08 ")][n])
        assert b.at.session_state["je_key"] == k
    fieldwork.save_je_review(c, eid, first, fieldwork.REVIEW_STATUSES[1], "测试", "lead")
    c.close()
    b.choose("je_stts", "待处理")                        # the first one leaves the list
    for _ in range(2):
        b.click()
        assert b.at.session_state["je_key"] == second


def test_compared_versions_follow_the_active_one(home):
    c = db.connect(Registry(home).engagement_path(1))
    cols = ", ".join(r[1] for r in c.execute("PRAGMA table_info(materiality_versions)")
                     if r[1] not in ("version_id", "is_active"))
    c.execute(f"INSERT INTO materiality_versions (is_active, {cols}) "
              f"SELECT 0, {cols} FROM materiality_versions")
    c.commit()
    b = _open("5")

    def compared() -> list[tuple]:
        return [(b.text(w.key)[:2], b.text(w.key).endswith("（现行）"))
                for w in b._choices() if (w.key or "").startswith("cmp_")]
    c.execute("UPDATE materiality_versions SET is_active = 1 - is_active")
    c.commit()
    for _ in range(2):
        b.click()
        assert compared() == [("v1", False), ("v2", True)]
    c.close()


def test_the_first_digit_test_opens(home):
    """Module 10.2: the chart ended in an error, and it is the default below 1,000 amounts."""
    b = _open("10.2")
    digits = next(w.key for w in b._choices() if (w.key or "").startswith("bf_d_"))
    for text in ("前两位数字", "首位数字"):
        b.choose(digits, text)
        assert b.text(digits) == text and b.at.get("vega_lite_chart")


def test_a_switch_stays_where_it_was_put(home):
    """Module 4: the key had the address of the data in memory in it, another one in each run. The
    switch sprang back and did nothing (V4.1 to V6.0)."""
    b = _open("4")
    for i in (0, 1):                                     # of the group, of a company
        rows = [len(d.value) for d in b.at.dataframe]
        switch = [w for w in b.at.toggle if w.label == "只显示超过阈值的变动"]
        assert len(switch) == 2 and not switch[i].value
        switch[i].set_value(True)
        for _ in range(2):
            b.click()
            now = [len(d.value) for d in b.at.dataframe]
            assert [w.value for w in b.at.toggle if w.key == switch[i].key] == [True]
            assert len([1 for a, z in zip(rows, now, strict=True) if 0 < z < a]) == 1


def test_a_key_is_the_same_in_the_next_run():
    """No key is made of what changes from run to run."""
    found = [f"{p.name}:{k.value.lineno}" for p in [ROOT / "main.py", *ROOT.glob("pages_*.py")]
             for k in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
             if isinstance(k, ast.keyword) and k.arg == "key" for x in ast.walk(k.value)
             if isinstance(x, ast.Call) and ast.unparse(x.func).split(".")[-1] in (
                 "id", "hash", "uuid4", "time", "monotonic", "now", "random", "token_hex")]
    assert found == []


def test_no_text_field_in_a_form_has_a_key():
    """What is being typed in a form is only in the browser. A field with a key would be
    overwritten with its last saved text when the language changes."""
    found = []

    def walk(node, form, src, name):
        if isinstance(node, ast.With):
            form = form or any(".form(" in (ast.get_source_segment(src, i.context_expr) or "")
                               for i in node.items)
        if (form and isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("text_input", "text_area", "number_input")
                and any(k.arg == "key" for k in node.keywords)):
            found.append(f"{name}:{node.lineno}")
        for child in ast.iter_child_nodes(node):
            walk(child, form, src, name)
    for p in [ROOT / "main.py", *ROOT.glob("pages_*.py")]:
        src = p.read_text(encoding="utf-8")
        walk(ast.parse(src), False, src, p.name)
    assert found == []
