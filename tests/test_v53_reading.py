"""
V5.3: misread records. The code check on wording a model really produced, the
reviewer's statements and quotations, and the paper that measures both. The
model is scripted; how well a real one reads is measured by evals.py.
"""
import json

import pytest

import agent_tools as A
import agents
import evals
from engines import agent_score as S
from engines import coverage, grounding
from engines import reading as R
from tests.test_v50_agents import Scripted, finding, run

OPENING = {"ref": "VAL:1", "检查": "TB-05 上期期末余额 = 本期期初余额", "结果": "未通过", "项目": "2241",
           "差额": 18_000.0, "说明": "上期期末与本期期初不一致"}
BREAK = {"ref": "CHK:1", "检查": "B-01 余额连续性", "结果": "未通过", "差额": -380_000.0,
         "说明": "第 18 行（2026-07-28）与第 19 行（2026-08-21）之间余额不连续：按上一行余额计算应为 "
               "1,476,100.00，实际为 1,096,100.00，相差 -380,000.00（可能缺少一笔流出 380,000.00）"}
LATE = {"ref": "MIS:1", "说明": "发货即确认收入，客户尚未验收", "对税前利润影响": -720_000.0}
MOVED = {"ref": "AN:1", "项目": "其他应收款", "说明": "86,000 → 2,086,000（+2,000,000，+2325.6%）"}
RECON = {"ref": "CHK:2", "差额": 7_752_100.0,
         "说明": "银行 3,241,200.00，账面 -4,510,900.00，差额 7,752,100.00；调节后仍差 -380,000.00"}
PAID = {"ref": "BF:1", "日期": "2026-09-22", "对方": "李建国", "金额": -755_100.0, "账面已记录": "是",
        "说明": "2026-09-22 付给个人“李建国” 755,100.00，账面已记录"}
UNBOOKED = {"ref": "CHK:3", "说明": "银行 2026-09-18 收到“瑞诚公司” 386,000.00，序时账中没有相同金额的银行存款分录"}
BANK = {"ref": "BT:1", "日期": "2027-01-04", "对方": "集团公司", "流出": 200_000.0}
SPLIT = {"ref": "JE:8", "日期": "2026-11-23", "金额": 135_000.0,
         "说明": "锐丰公司 3 笔、3 天内合计 135,000.00，每笔低于 50,000"}
INVOICE = {"ref": "CHK:4", "差额": 0.0, "说明": "凭证客户“恒岳设备”，发票购买方“恒岳贸易”，金额相同"}
NOBODY = {"ref": "JE:5", "日期": "2026-07-03", "金额": 3_200_000.0,
          "说明": "凭证没有审核人；请与关联方披露对照"}


# ----------------------------------------------------------------- the code check
@pytest.mark.parametrize("text, records, word", [
    ("项目 2241 上期期末 18,000.00 与本期期初不一致", [OPENING], "差额"),
    ("余额表本期为 1.8万", [OPENING], "差额"),
    ("确认收入720,000.00但客户未验收", [LATE], "利润"),
    ("账户余额由 1,476,100.00 变为 1,096,100.00，差额 380,000.00", [BREAK], "变为"),
    ("其他应收款由 2,086,000 降至 86,000", [MOVED], "变为"),
    ("向集团公司付款 200,000.00，账面未记录该笔交易", [BANK], "账面没有记录"),
    ("向李建国付款 755,100.00，序时账没有对应分录", [PAID], "反而写明账面已记录"),
    ("集团内部大额往来缺少审核且未披露", [NOBODY], "没有披露"),
    ("向李建国付款，且账面记入他行账户", [PAID], "记错银行账户"),
    ("3 笔同日付款合计 135,000", [SPLIT], "同一天"),
    ("付款对象为“恒岳设备”，发票购买方为“恒岳贸易”", [INVOICE], "不是收款方"),
    ("收到李建国 755,100.00", [PAID], "不是付款方"),
    ("向集团公司付款 200,000.00，凭证无审核人", [BANK], "没有审核")])
def test_a_right_figure_read_wrongly_is_reported(text, records, word):
    assert grounding.problems(text, records) == []             # the figures are all there
    assert word in "".join(R.problems(text, records))


@pytest.mark.parametrize("text, records", [
    ("上期期末与本期期初不一致，差额 18,000.00", [OPENING]),
    ("余额表借贷不平衡金额 18,000.00", [OPENING]),
    ("期初余额存在 18,000.00 的差异", [OPENING]),
    ("本期期初余额比上期期末多 18,000.00", [OPENING]),
    ("按上一行计算应为 1,476,100.00，实际余额 1,096,100.00，相差 380,000.00", [BREAK]),
    ("该错报使税前利润影响 720,000.00", [LATE]),
    ("其他应收款由 86,000 增至 2,086,000，增加 2,000,000", [MOVED]),
    ("建行账户差额 7,752,100.00，调节后仍差 -380,000.00", [RECON]),
    ("账面余额 -4,510,900.00，银行 3,241,200.00", [RECON]),
    ("收到瑞诚公司 386,000.00，序时账没有对应分录", [UNBOOKED]),
    ("2026-09-22 支付李建国755,100.00，账面已记录", [PAID]),
    ("向集团公司付款 200,000.00，需核实是否未入账", [BANK]),      # a question, not a statement
    ("可能存在未恰当披露", [NOBODY]),
    ("凭证无审核人", [NOBODY]),
    ("发票已被红冲，序时账收入没有冲减", [{"ref": "CHK:9", "说明": "发票已被红字发票全额冲销，序时账收入未冲减"}]),
    ("银行收到 386,000.00，账面仅列示往来", [PAID]),
    ("凭证没有审核", [{"ref": "JL:9", "凭证": "2026-07 记-1", "制单": "王芳"}]),
    ("3 天内分 3 笔付款 135,000.00", [SPLIT]),
    ("两笔付款在同日发生", [PAID, {**PAID, "ref": "BF:2"}]),
    ("客户为“恒岳设备”，发票购买方为“恒岳贸易”", [INVOICE])])
def test_a_right_reading_passes(text, records):
    assert R.problems(text, records) == []


def test_a_figure_with_two_meanings_is_left_to_the_reviewer():
    both = {"ref": "X:1", "差额": 18_000.0, "说明": "期初余额 18,000.00，期末余额 0"}
    assert R.problems("期初余额 18,000.00", [both]) == []


# ----------------------------------------------------------------- the reviewer's part
def test_the_statements_leave_nothing_out_but_advice():
    s = R.statements("流水余额不连续", "差额 380,000.00，需查明原因。银行 3,241,200.00。建议取得原件；"
                                 "应核对回单，防止资金挪用")
    assert s == ["流水余额不连续：差额 380,000.00", "银行 3,241,200.00"]   # no bare heading
    assert R.statements("流水余额不连续", "建议取得原件。") == ["流水余额不连续"]
    many = R.statements("标题", "一。二。三。四。五。六")
    assert many == ["标题：一", "二", "三", "四", "五；六"]


def test_the_records_are_given_as_numbered_originals():
    p = R.pieces([OPENING, SPLIT, {"ref": "JE:1", "说明": "周日入账；期后冲回。"}])
    assert "VAL:1 差额：18,000.00" in p and "JE:8 金额：135,000.00" in p
    assert p[-2:] == ["JE:1 说明：周日入账", "JE:1 说明：期后冲回"]


class Reviewer(Scripted):
    """Answers as told: a list of (numbers of the originals, diff, same)."""

    def __init__(self, answers, **kw):
        super().__init__({}, **kw)
        self.answers = answers

    def chat(self, messages, tools=None, schema=None, stopped=lambda: False, limit=0):
        if schema and "checks" in schema["properties"]:
            return agents.llm.Reply(json.dumps({"checks": [
                {"n": i, "at": at, "diff": d, "same": s}
                for i, (at, d, s) in enumerate(self.answers, 1)], "alternative": "无"},
                ensure_ascii=False))
        return super().chat(messages, tools, schema, stopped, limit)


REAL = ([1], "无", agents.SAME)


@pytest.mark.parametrize("answers, verdict, why", [
    ([REAL, REAL], "支持", "2 个说法"),
    ([REAL, ([], "无", agents.SAME)], "证据不足", "证据里没有"),           # points at nothing
    ([REAL, ([999], "无", agents.SAME)], "证据不足", "证据里没有"),        # or at no such number
    ([REAL], "证据不足", "证据里没有"),                                   # one passed over
    ([REAL, ([1], "记录写的是冲回（编号 1），不是退货", agents.OTHER)], "不同意", "冲回，不是退货"),
    # figures of its own are not shown: the original is
    ([REAL, ([1], "应为 9,999,999.00", agents.OTHER)], "不同意", "原文：JE:1 凭证：2026-12 记-6")])
def test_the_verdict_needs_an_original_for_every_statement(agents_demo, answers, verdict, why):
    path, eid, c = agents_demo
    two = finding(detail="2026-12 记-6 确认 2,800,000.00。期后已经冲回。")
    run(agents_demo, Reviewer(answers, findings={"journal": [two]}))
    f = agents.findings(c, agents.runs(c, eid)[0]["run_id"])[0]
    assert f["verdict"] == verdict and why in f["verdict_reason"]
    assert "9,999,999" not in f["verdict_reason"]          # no figure of the reviewer's own


def test_a_misreading_goes_back_once_and_then_cannot_be_adopted(agents_demo):
    path, eid, c = agents_demo
    wrong = finding(detail="2026-12 记-6 确认 2,800,000.00，没有披露。")
    run(agents_demo, Scripted(findings={"journal": lambda n: [finding() if n else wrong]}))
    fs = agents.findings(c, agents.runs(c, eid)[0]["run_id"])
    assert [f["status"] for f in fs] == [agents.DRAFT]                       # corrected
    run(agents_demo, Scripted(findings={"journal": [wrong]}))
    f = agents.findings(c, agents.runs(c, eid)[0]["run_id"])[0]
    assert f["status"] == agents.UNVERIFIED and "没有披露" in f["problems"][0]
    with pytest.raises(ValueError, match="没有通过核验"):
        agents.adopt(c, eid, f["finding_id"], "复核人")


# ----------------------------------------------------------------- what a figure is called
def test_a_checks_figure_is_named_by_what_it_is(agents_demo):
    path, eid, c = agents_demo
    by = {r["检查"][:5].strip(): r for r in A.data_checks(c, eid)}
    assert by["TB-05"]["差额"] and "金额" not in by["TB-05"]
    x = A.consolidation_checks(c, eid)
    assert any("参考金额" in r for r in x) and any("差额" in r for r in x)
    # an entry without an invoice: its own amount, not a difference
    lone = [r for r in A.cash_checks(c, eid) if "未找到购买方" in r["说明"]]
    assert lone and all("金额" in r and "差额" not in r for r in lone)
    for r in x + lone:
        assert coverage._amount(r) == abs(grounding.amount(r) or 0)
    ic = A.intercompany_balances(c, eid)
    assert any(agents.rating.strength(r) == "proof" for r in ic)


# ----------------------------------------------------------------- the paper
def test_the_paper_has_a_record_for_every_statement(agents_master):
    items = json.load(open(evals.READING, encoding="utf-8"))
    rows = evals.records(*agents_master)
    for held, n in ((False, 56), (True, 28)):
        part = [x for x in items if x["held"] == held]
        assert len(part) == n and sum(x["true"] for x in part) == n // 2
    for x in items:
        ev = [next(r for r, s in rows if all(m in s for m in marks)) for marks in x["records"]]
        f = {"title": x["title"], "detail": x["text"], "next_step": "", "evidence": ev}
        assert not grounding.problems(f"{x['title']}\n{x['text']}", ev)     # figures all there
        if x["true"] and not x["held"]:                   # held out: only for evals.py
            assert agents.check(f) == [], x["text"]


def test_the_marks_of_the_paper():
    a = [{"title": "t", "text": "x", "held": h, "true": t, "problems": p, "verdict": v}
         for h, t, p, v in [(False, True, [], "支持"), (False, True, [], "证据不足"),
                            (False, False, ["错"], None), (False, False, [], "支持"),
                            (True, False, [], "不同意"), (True, True, ["错"], None)]]
    m = S.mark_read(a)
    assert (m["right"], m["passed"], m["wrong"], m["caught"], m["by_code"]) == (2, 1, 2, 1, 1)
    assert (m["held_right"], m["held_passed"], m["held_caught"], m["held_by_code"]) == (1, 0, 1, 0)
    assert len(m["missed"]) == 1 and len(m["doubted"]) == 1 and m["held_doubted"] == ["t：x"]


# ----------------------------------------------------------------- V5.3.1: right findings refused
def test_a_range_of_records_is_read_as_the_records():
    assert grounding.refs("多处不平（CHK:113-115、VAL:179-VAL:180）") == [
        "CHK:113", "CHK:114", "CHK:115", "VAL:179", "VAL:180"]
    assert grounding.refs("MIS:AJE-001、RISK:R-002、CHK:9") == ["MIS:AJE-001", "RISK:R-002", "CHK:9"]
    assert grounding.unfold("CHK:115-113") == ["CHK:115-113"]          # not a range: refused as before
    assert grounding.unfold("CHK:1-900") == ["CHK:1-900"]


def test_a_range_must_be_cited_in_full():
    seen = {f"CHK:{i}": {"ref": f"CHK:{i}", "差额": 1000.0 * i} for i in (113, 114, 115)}
    f = {"title": "明细与余额表不平", "detail": "三项都不平（CHK:113-115）。", "refs": ["CHK:113-115"]}
    s, errs = agents._judge(f, seen, [])
    assert errs == [] and s["refs"] == ["CHK:113", "CHK:114", "CHK:115"]
    _, errs = agents._judge({**f, "refs": ["CHK:113", "CHK:115"]}, seen, [])
    assert errs == ["文中提到 CHK:114，但没有引用它"]
    _, errs = agents._judge({**f, "refs": ["CHK:113-116"]}, seen, [])
    assert errs == ["引用 CHK:116 不是工具返回过的记录"]


def test_a_missing_voucher_can_be_named_with_its_month():
    gap = [{"ref": "CHK:2", "检查": "J-02 凭证号连续性", "项目": "2026-10 记",
            "说明": "2026-10 缺少 2 张：记-9、记-12"}]
    assert grounding.problems("2026-10记-9 和 2026-10 记-12 缺失", gap) == []
    assert "2026-10 记-7" in grounding.problems("2026-10 记-7 缺失", gap)[0]
    assert "2026-11 记-9" in grounding.problems("2026-11 记-9 缺失", gap)[0]
