"""V6.0: 泄露处置 on the pages. The rules are in test_v60_incidents.py."""
import re
import time

import pandas as pd
import pytest

import access
import exports as X
import incidents as I
import security
from engines import docx
from engines import duties as D
from engines import notices as N
from pages_exports import by_clock
from test_v562_once import field, late, pick, press, said, twice, upload  # noqa: F401
from test_v563_key import errors
from test_v57_access_pages import people, says, shown, sign_in  # noqa: F401
from test_v58_sealing_pages import team  # noqa: F401
from test_v59_exports_pages import ask, export, form, made, now, offered, tables, trace

COLS = ["日期", "凭证号", "摘要", "借方", "制单人"]
ROWS = [["2026-03-02", "记-1", "报销差旅费 赵磊", 1204.5, "王芳"],
        ["2026-03-05", "记-2", "工伤赔偿 李强", 20000, "陈静"],
        ["2026-03-06", "记-3", "付南京恒岳设备有限公司货款", 98000.55, "王芳"]]
CLEAR = {"reach": "public", "role": "processor", "important": "no", "loss": "no", "crime": "no"}
WHY = "已经电话说明情况"
GO = "登记并生成文件"
UPLOAD = "核对姓名、生成名单时…"
TARGET = "内部目标：法规没有写明时限的，发现后多少小时内办理（示例参数）"


@pytest.fixture
def crew(people):  # noqa: F811
    """The demo engagement with its team. lead and boss are administrators, boss is no member."""
    people.create_user("two", "Two", "Reviewer", "only-for-this-test", by="lead")
    people.create_user("out", "Out", "Reviewer", "only-for-this-test", by="lead")
    for u, role in (("rev", "Reviewer"), ("two", "Reviewer"), ("prep", "Preparer")):
        access.add(people, 1, u, role, "项目组成员", "lead")
    return people


def hand(reg, by="prep", rows=ROWS) -> dict:
    data = security.detail_export(pd.DataFrame(rows, columns=COLS), 100)
    return X.hand_out(reg, by=by, name=by.title(), content="序时账明细", file="j.xlsx", data=data,
                      rows=len(rows), purpose="review", eng_key=1)


def leak(reg, r: dict | None = None, by="rev", **kw) -> str:
    r = r or hand(reg)
    return I.report(reg, r["number"], now(reg), "客户在网盘上看到", by, **kw)


def steps(reg) -> list[str]:
    return [s["step"] for x in I.listing(reg) for s in x["steps"]]


def answer(b, more: int | None = None, **answers) -> None:
    for q, a in answers.items():
        pick(b, D.QUESTIONS[q][0], D.QUESTIONS[q][2][a][0])
    if more is not None:
        field(b, "另外还涉及多少人…").set_value(more)


def duty(b, key: str) -> None:
    b.choose("duty", b.option("duty", D.DUTIES[key][0]))


def settle(b, reg, press_, *keys) -> None:
    for k in keys:
        duty(b, k)
        field(b, "办理时间").set_value(now(reg))
        field(b, "找了谁、用什么方式、对方怎样答复").set_value(WHY)
        assert "已登记办理" in press_(b, "登记已办理")


def draft(b, kind: str) -> list[str]:
    """Choose it, press the button, and read the file."""
    pick(b, "文稿", N.LETTERS[kind][0])
    form(b, "letter")["button"].click()
    b.click()
    return docx.texts(made(b, "letter"))


# ----------------------------------------------------------------- from start to end
def test_from_the_found_file_to_the_end(crew, twice):  # noqa: F811
    """Each button is pressed twice: nothing is done twice, and the page says what was done."""
    r = hand(crew)
    b = sign_in(crew, "rev", "15")
    assert "没有登记过文件外流" in shown(b, "info")
    trace(b, "found.xlsx", r["data"])
    assert "至少 4 人（其中 2 人的姓名从摘要中认出，须核对）" in shown(b, "markdown")
    field(b, "在哪里、怎样发现的").set_value("客户在网盘上看到")
    field(b, "发现时间").set_value(now(crew))
    assert "请到“泄露处置”逐项办理" in twice(b, "登记文件外流")
    n = I.listing(crew)[0]["number"]
    assert b.text("incident").startswith(f"{n} · prep · ")
    pick(b, "负责人", "rev")
    assert "已指定负责人" in twice(b, "指定")
    answer(b, more=0, **CLEAR)
    unsure = field(b, "下面这些从摘要中认出，请选出不是人名的")
    assert unsure.options == ["李强（工伤赔偿 李强）", "赵磊（报销差旅费 赵磊）"]
    b.shown[unsure.id] = [unsure.options[1]]
    assert "已保存，义务和时限已重新判断" in twice(b, "保存事实")
    x = I.listing(crew)[0]
    assert x["answers"] == CLEAR and x["part"]["people"] == 3 == x["whole"]["people"]
    settle(b, crew, twice, "contain", "officer", "client", "authority")
    duty(b, "persons")
    field(b, "不办理的理由").set_value("链接已删除，没有人下载")
    assert "已登记，等另一人同意" in twice(b, "决定不办理")
    assert "这是你自己的决定，须由另一人同意" in shown(b, "caption")
    with pytest.raises(StopIteration):
        press(b, "同意不办理")                               # not enabled
    pick(b, "暂停谁的导出", "导出人 prep")
    field(b, "暂停的理由").set_value("查清之前先停")
    assert "已暂停" in twice(b, "暂停导出")
    field(b, "记录进展").set_value("平台当天删除了链接")
    assert "已记录" in twice(b, "记录", near="记录进展")
    assert "还差：由另一人同意不办理：告知个人；解除暂停导出" in shown(b, "caption")
    b = sign_in(crew, "two", "15")
    duty(b, "persons")
    assert "已同意不办理" in twice(b, "同意不办理")
    field(b, "解除的理由").set_value("已经查清")
    assert "已解除" in twice(b, "解除暂停")
    field(b, "原因：文件是怎样流出的").set_value("共享文件夹的权限设错了")
    field(b, "教训和改进").set_value("以后只发加密附件")
    assert "已结案" in twice(b, "结案")
    assert "已由 two 结案。原因：共享文件夹的权限设错了" in shown(b, "success")
    assert sorted(steps(crew)) == sorted([
        "report", "assign", "answer", *["done"] * 4, "skip", "hold", "note", "agree", "release",
        "close"])
    assert I.check(crew) == [] and not errors(b)
    field(b, "重新打开的理由").set_value("又在别处看到了")
    assert "已重新打开" in twice(b, "重新打开") and I.listing(crew)[0]["closed"] is None


def test_what_is_missing_is_said_and_nothing_is_lost(crew):
    """What was typed stays in the field, for it to be completed."""
    leak(crew)
    b = sign_in(crew, "rev", "15")
    duty(b, "contain")
    field(b, "找了谁、用什么方式、对方怎样答复").set_value(WHY)
    press(b, "登记已办理")
    assert errors(b) == ["请填写办理时间"]
    assert field(b, "找了谁、用什么方式、对方怎样答复").value == WHY
    field(b, "办理时间").set_value(now(crew) + pd.Timedelta(hours=2))
    press(b, "登记已办理")
    assert "办理时间不能晚于现在（Asia/Shanghai 时间" in errors(b)[0]
    for button, near, why in (("暂停导出", "暂停的理由", "请说明暂停的理由"),
                              ("记录", "记录进展", "请说明进展")):
        press(b, button, near)
        assert why in errors(b)[0]
    assert steps(crew) == ["report"]


def test_what_is_typed_in_one_form_survives_another(crew):
    """Each has a guard of its own: with one for all of them, saving one emptied the rest."""
    leak(crew)
    b = sign_in(crew, "rev", "15")
    duty(b, "contain")
    typed = {"找了谁、用什么方式、对方怎样答复": "网盘平台已经", "暂停的理由": "先停一下再说",
             "不办理的理由": "还没有想好怎样写", "原因：文件是怎样流出的": "可能是共享文件夹"}
    for label, text in typed.items():
        field(b, label).set_value(text)
    answer(b, more=3, reach="one")
    field(b, "记录进展").set_value("已经联系了平台")
    assert "已记录" in press(b, "记录", near="记录进展")
    assert {k: field(b, k).value for k in typed} == typed
    assert field(b, "另外还涉及多少人…").value == 3 and field(b, "记录进展").value == ""
    pick(b, "负责人", "two")
    assert "已指定负责人" in press(b, "指定")
    assert {k: field(b, k).value for k in typed} == typed
    assert "已保存" in press(b, "保存事实") and I.listing(crew)[0]["more"] == 3
    assert {k: field(b, k).value for k in typed} == typed


# ----------------------------------------------------------------- who
def test_whoever_exported_it_only_looks(crew):
    n = leak(crew, hand(crew, by="lead"))
    b = sign_in(crew, "lead", "15")
    assert "这个文件是你导出的，由其他复核人或管理员处置" in shown(b, "info")
    ours = [w for w in b.at.button if re.match("inc_(?!hours)", w.proto.form_id or "")]
    assert len(ours) >= 7 and all(w.proto.disabled for w in ours)
    assert "文稿由处置的人生成" in shown(b, "info") and not form(b, "letter")
    b = sign_in(crew, "out", "15")                          # and others do not see it at all
    assert "没有登记过文件外流" in shown(b, "info")
    assert not says(b, n)
    b = sign_in(crew, "rev", "15")
    assert "只有你一人" not in shown(b, "warning") and form(b, "letter")


def test_one_person_alone_cannot_finish_it(people):  # noqa: F811
    leak(people, hand(people, by="lead"), by="boss")
    b = sign_in(people, "boss", "15")
    assert "能处置这个事件的只有你一人" in shown(b, "warning")
    assert field(b, "负责人").options == ["boss"]


# ----------------------------------------------------------------- the names
def test_the_names_come_from_the_file_only(crew):
    r = hand(crew)
    n = leak(crew, r, part={"people": 4, "unsure": 2}, file="f.xlsx", file_hash=r["file_hash"])
    b = sign_in(crew, "rev", "15")
    assert not tables(b, "从哪里认出") and "李强" not in b.at.main.__repr__()
    pick(b, "文稿", "致客户告知函")
    assert "附件的人员名单现在是空的" in shown(b, "info")
    upload(b, UPLOAD, ("other.xlsx", hand(crew)["data"]))
    assert "这不是登记的那个文件，也不是那次导出的文件" in errors(b)[0]
    upload(b, UPLOAD, ("f.xlsx", r["data"]))
    names, = tables(b, "从哪里认出")
    assert dict(zip(names["姓名"], names["还涉及"])) == {
        "王芳": "", "陈静": "", "赵磊": "金额", "李强": "金额、医疗、工伤、产假"}
    unsure = field(b, "下面这些从摘要中认出，请选出不是人名的")
    b.shown[unsure.id] = [o for o in unsure.options if o.startswith("赵磊")]
    assert "已保存" in press(b, "保存事实")
    assert I.listing(crew)[0]["whole"]["people"] == 3
    text = draft(b, "client")
    assert "附件：涉及的人员（3 人）" in text and "赵磊" not in text and "李强" in text
    b = sign_in(crew, "rev", "15")                          # another session has to choose it again
    assert not tables(b, "从哪里认出") and I.listing(crew)[0]["number"] == n


# ----------------------------------------------------------------- the letters
def test_the_letters_leave_while_exports_are_stopped(crew):
    n = leak(crew)
    I.answer(crew, n, CLEAR, "rev", more=0)
    I.hold(crew, n, "查清之前先停", "rev")
    b = sign_in(crew, "rev", "15")
    export(b, "inventory")
    assert f"导出已暂停：正在处置外流事件 {n}，这个项目的导出要等解除后才能继续" in errors(b)[0]
    assert len(X.register(crew)) == 1
    for kind, (name, _en, purpose, stem) in N.LETTERS.items():
        text = draft(b, kind)
        r = X.register(crew)[0]
        assert (r["content"], r["purpose"], r["note"], r["level"], r["username"]) == (
            name, purpose, f"外流事件 {n}", "L3", "rev")
        assert r["file"] == f"{stem}_{n}_{r['number']}.docx" and offered(b) == [r["file"]]
        assert text[0] and "None" not in "".join(text) and not errors(b)
    assert len(X.register(crew)) == 5 and X.check(crew) == []
    # after another step the draft on offer would be out of date
    field(b, "记录进展").set_value("已经联系了平台")
    press(b, "记录", near="记录进展")
    assert offered(b) == []


def test_a_draft_is_made_once(crew, twice):  # noqa: F811
    leak(crew)
    b = sign_in(crew, "rev", "15")
    pick(b, "文稿", "内部处置报告")
    before = len(X.register(crew))
    form(b, "letter")["button"].click()
    sent = b.states()
    b.click()
    b._look(b.at._run(sent))
    assert len(X.register(crew)) == before + 1 and len(offered(b)) == 1


def test_a_draft_is_offered_where_it_belongs(crew):
    leak(crew)
    b = sign_in(crew, "rev", "15")
    draft(b, "internal")
    mine, = offered(b)
    pick(b, "文稿", "向主管部门的报告")
    assert offered(b) == []
    pick(b, "文稿", "内部处置报告")
    assert offered(b) == [mine]


# ----------------------------------------------------------------- what is on screen
def test_what_nobody_has_counted_is_not_said_to_be_nothing(crew):
    r = hand(crew)
    with crew._con(write=True) as c:
        c.execute("UPDATE exports SET scope=NULL")          # as V5.9 has written it
    leak(crew, r)
    b = sign_in(crew, "rev", "15")
    assert list(tables(b, "下一个时限")[0]["涉及人数"]) == ["未知"]
    assert shown(b, "markdown").count("还没有统计涉及多少人") == 2
    answer(b, more=5)
    press(b, "保存事实")
    assert list(tables(b, "下一个时限")[0]["涉及人数"]) == ["5"]


def test_a_number_off_a_print_counts_nobody(crew):
    """Whoever types it has not seen the pages: how many people they name is unknown, not 0."""
    r = hand(crew)
    b = sign_in(crew, "rev", "15")
    ask(b, r["number"])
    field(b, "在哪里、怎样发现的").set_value("客户拍了照片发来")
    field(b, "发现时间").set_value(now(crew))
    assert "已登记为事件" in press(b, "登记文件外流")
    x, = I.listing(crew)
    assert x["part"] is None and x["finds"][0]["hash"] == ""
    assert "**发现的内容**：还没有统计涉及多少人" in shown(b, "markdown")
    assert list(tables(b, "下一个时限")[0]["涉及人数"]) == ["4"]    # of the whole export


@pytest.mark.parametrize("here, says", [
    ("Asia/Shanghai", "填写。"), ("Asia/Tokyo", "填写：比这台电脑的时钟慢 1 小时。"),
    ("Asia/Kolkata", "填写：比这台电脑的时钟快 2.5 小时。")])
def test_in_which_time_zone_a_time_is_entered(here, says, monkeypatch):
    monkeypatch.setenv("TZ", here)
    time.tzset()
    try:
        assert by_clock("Asia/Shanghai") == "时间按工作区的时区（Asia/Shanghai）" + says
    finally:
        monkeypatch.undo()
        time.tzset()


def test_the_duties_on_the_page(crew):
    n = leak(crew)
    b = sign_in(crew, "rev", "15")
    table, = tables(b, "向谁")
    assert list(table["事项"]) == [d[0] for d in D.DUTIES.values()]
    assert table["状态"].str.contains("待判断").sum() == 7
    I.answer(crew, n, {**CLEAR, "loss": "yes"}, "rev")
    b.click()
    table, = tables(b, "向谁")
    until = dict(zip(table["事项"], table["时限"]))
    assert until["采取补救措施"].endswith("（内部目标）")
    network = until[D.DUTIES["network"][0]]
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d", network)
    due = pd.Timestamp(network) - pd.Timestamp(I.duties(
        I.listing(crew)[0], X.register(crew)[0], crew.security_settings())[0]["due"])
    assert due == pd.Timedelta(hours=4 - 24)
    assert until[D.DUTIES["summary"][0]] == "其他事项办完后 30 日内"
    duty(b, "network")
    text = shown(b, "markdown")
    assert "[《国家网络安全事件报告管理办法》第四条](https://www.cac.gov.cn/2025-09/15/" in text
    # left out, sent back, and decided on other facts
    I.skip(crew, n, "persons", "没有人下载过", "rev")
    I.agree(crew, n, "persons", False, "two", "平台没有下载记录")
    duty(b, "persons")
    assert "另一人不同意不办理，请办理" in shown(b, "warning")
    I.skip(crew, n, "persons", "平台补来了记录", "rev")
    I.answer(crew, n, {"reach": "some"}, "rev")
    b.click()
    assert "登记“不办理”之后事实有了变化，请重新决定" in shown(b, "warning")


def test_two_incidents_do_not_mix(crew):
    one, two = leak(crew), leak(crew)
    b = sign_in(crew, "rev", "15")
    b.choose("incident", b.option("incident", one))
    field(b, "记录进展").set_value("只属于第一件")
    field(b, "原因：文件是怎样流出的").set_value("只属于第一件")
    b.choose("incident", b.option("incident", two))
    assert field(b, "记录进展").value == "" == field(b, "原因：文件是怎样流出的").value
    field(b, "记录进展").set_value("只属于第二件")
    press(b, "记录", near="记录进展")
    assert {x["number"]: [s["step"] for s in x["steps"]] for x in I.listing(crew)} == {
        one: ["report"], two: ["report", "note"]}
    assert b.text("incident").startswith(two)


def test_what_was_just_recorded_is_opened(crew):
    """Also if it is not the newest one: the file was found again."""
    r = hand(crew)
    one, two = leak(crew, r), leak(crew)
    b = sign_in(crew, "rev", "15")
    assert b.text("incident").startswith(two)
    trace(b, "again.xlsx", r["data"])
    field(b, "在哪里、怎样发现的").set_value("又在别处看到了")
    field(b, "发现时间").set_value(now(crew))
    assert f"已登记为事件 {one}" in press(b, "登记文件外流")
    assert b.text("incident").startswith(one)


def test_a_drill_on_the_page(crew):
    r = hand(crew)
    b = sign_in(crew, "rev", "15")
    trace(b, "found.xlsx", r["data"])
    field(b, "在哪里、怎样发现的").set_value("演练：假设客户看到")
    field(b, "发现时间").set_value(now(crew))
    field(b, "这是演练（…").set_value(True)
    assert "已登记为演练" in press(b, "登记文件外流")
    x, = I.listing(crew)
    assert x["drill"] and "这是演练" in shown(b, "info")
    assert b.text("incident").endswith("（演练）")
    assert "演练" in draft(b, "internal")[0] and X.register(crew)[0]["note"].endswith("（演练）")


def test_the_firms_own_target(crew):
    leak(crew)
    b = sign_in(crew, "boss", "15")
    assert "发现后 24 小时（示例，管理员可改）" in shown(b, "caption")
    press(b, "保存", near=TARGET)
    assert "没有改动" in shown(b, "info") and crew.security_settings()["incident_hours"] == 24
    field(b, TARGET).set_value(12)
    assert "已保存" in press(b, "保存", near=TARGET)
    assert "发现后 12 小时（示例，管理员可改）" in shown(b, "caption")
    b = sign_in(crew, "rev", "15")
    assert "发现后 12 小时" in shown(b, "caption")
    with pytest.raises(StopIteration):
        field(b, TARGET)


def test_an_altered_step_is_shown(crew):
    n = leak(crew)
    with crew._con(write=True) as c:
        c.execute("UPDATE incident_steps SET data=replace(data, '网盘', '邮件')")
    b = sign_in(crew, "rev", "15")
    assert f"处置记录与操作日志不一致，可能被改动或丢失：{n}" in shown(b, "error")


def test_in_english(crew):
    """Only what people have entered, the titles of the laws and the kinds of export are Chinese."""
    n = leak(crew)
    I.assign(crew, n, "rev", "rev")
    I.answer(crew, n, {**CLEAR, "loss": "yes", "important": "yes"}, "rev", more=0)
    I.hold(crew, n, "for now", "rev", "prep")
    I.done(crew, n, "contain", now(crew), "the link is gone", "rev")
    I.skip(crew, n, "persons", "nobody has seen it", "rev")
    b = sign_in(crew, "two", "15", "en")
    seen = []
    for d in D.DUTIES.values():
        b.choose("duty", b.option("duty", d[1]))
        seen += [x.value for k in ("caption", "info", "warning", "markdown")
                 for x in getattr(b.at.main, k)]
        assert not errors(b)
    seen += [w.label for w in b.at.main if hasattr(w, "label")]
    seen += [str(v) for col in ("Duty", "Incident", "Step", "Where and how") for t in tables(b, col)
             for v in [*t.columns, *t.to_numpy().ravel()]]
    # links, titles, what was said; the list of the members has always been like this
    known = r"\[《.+?\]\(|《[^》]+》\S*|客户在网盘上看到|财会〔2024〕6号|\*\*（\w+）"
    left = {re.sub(known, "", x) for x in seen}
    assert not {x for x in left if re.search("[一-鿿，。；：、（）]", x)}
    b.choose("duty", b.option("duty", D.DUTIES["persons"][1]))
    press(b, "Agree")
    assert "Agreed." in said(b) and I.listing(crew)[0]["settled"]["persons"]["agreed"] == "two"


def test_it_is_on_the_overview(crew):
    n = leak(crew)
    assert says(sign_in(crew, "rev", "0"), f"外流事件 {n} 处置中：未指定负责人")


def test_in_a_read_only_copy_of_a_team_folder(team):  # noqa: F811
    """The steps go into the registry, which everybody can write: the engagement may be open
    elsewhere."""
    other = sign_in(team, "lead", "0")
    n = leak(team)
    b = sign_in(team, "rev", "15")
    assert "只读" in "".join(x.value for k in ("caption", "info", "warning", "markdown")
                            for x in getattr(b.at.sidebar, k))
    pick(b, "负责人", "rev")
    assert "已指定负责人" in press(b, "指定") and not errors(b)
    assert I.listing(team)[0]["handler"] == "rev"
    assert draft(b, "internal") and X.register(team)[0]["note"] == f"外流事件 {n}"
    assert not errors(other)
