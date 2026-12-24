"""
V5.6: two repairs, both worked out on the first two groups. A finding no longer breaks off at a
straight quotation mark, and the reviewer no longer asks for a record for the reason of an advice
or for a guess that leaves open which of several causes it was.
"""
import json
import re

import pytest

import agents
import db
import evals
from engines import reading as R
from test_v50_agents import Scripted, finding, run


# ----------------------------------------------------------------- texts that break off
@pytest.mark.parametrize("text, cut", [
    ("CHK:2 警告显示 2026-09 月份缺少凭证“记 -4", True), ("警告显示“记 -17", True),
    ("差额 380,000.00（见", True), ("项目显示", True), ("期后冲回。", False),
    ("项目显示“记-4”", False), ("差额 380,000.00（缺少一笔）", False), ("", False)])
def test_a_text_that_breaks_off_is_seen(text, cut):
    assert bool(R.cut_off(text)) == cut


def test_the_form_of_an_answer_leaves_no_way_to_break_off():
    item = agents.finding_schema(["甲"])["properties"]["findings"]["items"]["properties"]
    for k in ("detail", "next_step"):
        p = re.compile(item[k]["pattern"])
        assert p.match("凭证“记-4”缺少（见 CHK:2）。") and p.match("差额 5,000.00（已核对）")
        assert not p.match('凭证"记-4"缺少。') and not p.match("凭证“记 -4") and not p.match("a\\n。")
    assert agents.second_schema(["甲"])["properties"]["findings"] == agents.finding_schema(
        ["甲"])["properties"]["findings"]


def test_a_finding_that_breaks_off_goes_back_once(agents_demo):
    path, eid, _ = agents_demo
    cut = finding(detail="2026-12 记-6 于 2026-12-27 确认 2,800,000.00，摘要“确认")
    for again, problems in ((finding(), 0), (cut, 1)):
        m = Scripted(findings={"journal": lambda n: [again if n else cut]})
        job = run(agents_demo, m)
        asked = [msgs[-1]["content"] for msgs, _, schema in m.log if schema and msgs
                 and "没有通过核验" in msgs[-1]["content"]]
        assert len(asked) == 1 and "摘要“确认”处中断" in asked[0]
        c = db.connect(path)
        try:
            f, = agents.findings(c, job.run_id)
        finally:
            c.close()
        # sent back once: if it is still cut, a person sees that it is
        assert len(f["problems"]) == problems


# ----------------------------------------------------------------- what no record can hold
def test_the_reason_of_an_advice_is_part_of_it():
    s = R.statements("t", "发票在序时账中无对应收入记录。需区分是预收款开票、退货冲销还是系统漏记，"
                          "否则影响收入确认完整性。")
    assert s == ["t：发票在序时账中无对应收入记录"]
    # with a figure, or not after an advice, it is read as before
    assert R.statements("t", "需核实，否则收入多计 300,000.00。") == ["t：否则收入多计 300,000.00"]
    assert R.statements("t", "两户相符，否则应有差额。") == ["t：两户相符，否则应有差额"]


@pytest.mark.parametrize("said, opinion", [
    ("可能存在未开票收入未及时入账、记账金额错误或税务申报差异", True),
    ("可能为未达账项或记账差异", True),
    ("可能重复入账", False),                              # one cause: a claim
    ("可能沿用旧版数据编制", False),
    ("可能为 2026-12 记-6 重复或漏记", False),             # a voucher
    ("可能是上海华辰贸易有限公司漏记或少记", False),          # somebody named
    ("存在未开票收入未及时入账或税务申报差异", False)])         # no "may"
def test_a_guess_that_leaves_the_cause_open_needs_no_record(said, opinion):
    assert R.judges(said) == opinion


def test_no_misread_practice_statement_is_let_through():
    """Of the statements used for adjusting, none that is wrong may count as an opinion."""
    with open(evals.READING, encoding="utf-8") as f:
        wrong = [x for x in json.load(f) if not x["held"] and not x["true"]]
    assert len(wrong) > 20
    for x in wrong:
        assert not any(R.judges(s.split("：", 1)[-1]) for s in R.statements(x["title"], x["text"]))
