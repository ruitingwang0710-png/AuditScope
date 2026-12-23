"""
V5.5: what was lost or refused on the way. Warnings about one event go back to the
agent, in batches; an entry that raises the profit cannot explain itself; a denied claim
is not a claim; the reviewer gets clean statements. The model is scripted.
"""
import re

import pytest

import agent_tools as A
import agents
import llm
from engines import bank_checks, coverage as C, rating
from engines import reading as R
from tests.test_v50_agents import finding, run
from tests.test_v51_evals import Two, ref_of
from tests.test_v53_reading import REAL, Reviewer


# ----------------------------------------------------------------- what goes back
def test_warnings_about_one_event_are_pending(agents_demo):
    path, eid, c = agents_demo
    cash = A.pending(c, eid, "cash")
    said = [r["说明"] for r in cash if r.get("结果") == "警告"]
    assert any("未找到购买方为“南京恒岳设备有限公司”" in s for s in said)       # a sale, no invoice
    assert any("成都蓝川" in s for s in said)                                # an invoice, no sale
    assert any("银行流水收款方“李建国”" in s for s in said)
    assert not any("2026-12-31 入账，银行 2027-01-04 付出" in s for s in said)   # only in transit
    data = [r["检查"][:4] for r in A.pending(c, eid, "data") if r["结果"] == "警告"]
    assert sorted(data) == ["J-02", "J-03"]                                 # not units, not formulas


def test_warnings_come_last_and_answered_ones_do_not_come(agents_demo):
    path, eid, c = agents_demo
    ranks = [min(map(C._rank, m)) for m in C.matters(A.pending(c, eid, "cash"))]
    assert ranks == sorted(ranks) and ranks[0] == 0 and ranks[-1] == 2
    import intake
    r = next(r for r in A.cash_checks(c, eid) if "成都蓝川" in r["说明"])
    key = c.execute("SELECT item_key FROM cross_check_results WHERE result_id=?",
                    (r["ref"][4:],)).fetchone()[0]
    intake.save_followup(c, eid, key, "预收款开票，已提供合同", None, A.DONE[0], "t")
    assert not any("成都蓝川" in r["说明"] for r in A.pending(c, eid, "cash"))


def test_every_kind_of_timing_difference_is_known():
    assert {k for k, v in bank_checks.KINDS.items() if "未达账项" in v or "期后入账" in v} | {
        "balance"} == {k for k, v in bank_checks.KINDS.items() if v in A.TIMING}


def test_the_second_look_goes_on_until_everything_was_asked_about(agents_demo, monkeypatch):
    path, eid, c = agents_demo
    monkeypatch.setattr(agents, "SECOND_LOOK", 2)
    m = Two(lambda text, n: {"findings": [], "skipped": []}, findings={"journal": [finding()]})
    run(agents_demo, m)
    asked = [t.split("只引用了、没有写明是哪一笔：")[1] for t in m.asked]
    assert len(asked) == 3                                   # five matters, two at a time
    refs = [r for t in asked for r in dict.fromkeys(re.findall(r'"ref": "(JE:\d+)"', t))]
    assert len(refs) == len(set(refs))                       # nothing twice
    monkeypatch.setattr(agents, "BATCHES", 2)
    m = Two(lambda text, n: {"findings": [], "skipped": []}, findings={"journal": [finding()]})
    run(agents_demo, m)
    assert len(m.asked) == 2


def test_a_batch_that_fails_keeps_the_one_before(agents_demo, monkeypatch):
    path, eid, c = agents_demo
    monkeypatch.setattr(agents, "SECOND_LOOK", 3)
    n = []

    def second(text, _):
        n.append(1)
        if len(n) > 1:
            raise llm.LLMError("模型的回复过长，被截断")
        return {"findings": [finding(title="拆分付款", detail="三笔合计 135,000.00。",
                                     refs=[ref_of(text, "JE-10")])], "skipped": []}
    run(agents_demo, Two(second, findings={"journal": [finding()]}))
    r = agents.runs(c, eid)[0]
    assert r["status"] == agents.DONE
    assert [f["title"] for f in agents.findings(c, r["run_id"])] == ["12月大额收入期后冲回", "拆分付款"]


# ----------------------------------------------------------------- an entry about itself
def _voucher(c, eid, key, lines):
    """The voucher rewritten: (statement line, debit, credit) for each of its lines."""
    ids = [r[0] for r in c.execute("SELECT jline_id FROM journal_lines WHERE voucher_key=? "
                                   "ORDER BY jline_id", (key,))]
    for i, (line, dr, cr) in zip(ids, lines):
        c.execute("UPDATE journal_lines SET fs_line=?, debit=?, credit=? WHERE jline_id=?",
                  (line, dr, cr, i))
    c.commit()
    return next(r for r in A.journal_summary(c, eid) if r["凭证"] == key)


def test_an_entry_that_raises_the_profit_cannot_explain_itself(agents_demo):
    path, eid, c = agents_demo
    key = "2026-07 记-1"
    why = {"严重程度": "高", "摘要": "维修支出转入在建工程（技改项目）"}
    up = _voucher(c, eid, key, [("在建工程", 500_000.0, 0), ("管理费用", 0, 500_000.0)]) | why
    assert up["增加利润"] == "是" and not rating.answerable(up)
    assert rating.rate("疑似错报", "高", [up], {})[:2] == ("疑似错报", "高")
    down = _voucher(c, eid, key, [("管理费用", 500_000.0, 0), ("应付账款", 0, 500_000.0)]) | why
    assert "增加利润" not in down
    down["命中规则"] = "JE-01 期末大额分录"
    assert rating.answerable(down)                          # an accrued cost still may
    moved = _voucher(c, eid, key, [("销售费用", 500_000.0, 0), ("管理费用", 0, 500_000.0)])
    assert "增加利润" not in moved                            # from one expense to another


# ----------------------------------------------------------------- a denied claim
BOOKED = {"ref": "BF:1", "对方": "某某", "金额": 200_000.0, "账面已记录": "是", "说明": "账面已记录"}


@pytest.mark.parametrize("text", [
    "收到某某 200,000.00，虽无未入账问题，仍需取得代付协议", "不存在未入账的情况", "未发现任何未入账交易",
    "两笔均没有未披露的关系"])
def test_a_denied_claim_is_not_refused(text):
    assert R.problems(text, [BOOKED]) == []


@pytest.mark.parametrize("text", [
    "收到某某 200,000.00，未入账", "并非串户，但该笔收款未入账", "账面没有记录这笔收款",
    "无合同支持且未披露"])
def test_a_claim_is_still_refused(text):
    assert R.problems(text, [BOOKED])


def test_a_missing_invoice_is_not_a_missing_entry():
    none = {"ref": "CHK:123", "说明": "未找到购买方为“甲公司”、金额 2,800,000.00 的销项发票（可能为未开票收入）"}
    paid = {"ref": "BT:1", "对方": "甲公司", "流入": 2_800_000.0}
    said = "序时账中缺失购买方为“甲公司”、金额 2,800,000.00 的销项发票"
    assert R.problems(said, [none]) == []
    assert R.problems(said, [paid]) and R.problems("该收入序时账中没有记录", [none])


# ----------------------------------------------------------------- whose figure it is
TOTAL = {"ref": "INT:4", "公司": "甲科技有限公司", "说明": "资产总计 210,248,300.00 → 210,498,300.00（+250,000.00）"}
MOVED = {"ref": "INT:8", "公司": "甲科技有限公司", "说明": "金额变化的报表项目：营业收入、货币资金"}
OWED = {"ref": "AN:1", "公司": "乙销售有限公司", "项目": "应收账款", "说明": "980,000 → 1,292,000（+312,000）"}
CODE = {"ref": "CHK:7", "项目": "1122", "差额": 1_700_000.0, "说明": "明细合计 19,950,000.00，余额表 18,250,000.00"}
SALE = {"ref": "CHK:8", "项目": "6001", "差额": -186_000.0, "说明": "6001 主营业务收入 序时账贷方与余额表相差 -186,000.00"}


def _owner(text, records):
    return R.problems(text, records, A.line_names())


def test_a_figure_of_another_account_or_company_is_reported():
    assert "“资产总计”的金额，不是“货币资金”的" in _owner("货币资金增加250,000.00", [TOTAL, MOVED])[0]
    assert "没有提到“甲科技有限公司”" in _owner("甲科技有限公司应收账款增加 312,000", [TOTAL, OWED])[0]
    assert _owner("货币资金增加250,000.00", [TOTAL, MOVED]) and not R.problems(
        "货币资金增加250,000.00", [TOTAL, MOVED])                # only with the chart of accounts


@pytest.mark.parametrize("text, records", [
    ("资产总计增加 250,000.00，货币资金也有变化", [TOTAL, MOVED]),
    ("应收账款明细比余额表多 1,700,000.00", [CODE]),               # the record has only the number
    ("营业收入相差 186,000.00", [SALE]),                         # the account belongs to that line
    ("应收账款及6001主营业务收入相差 186,000.00", [SALE]),          # an account number, not a figure
    ("乙销售有限公司应收账款增加 312,000", [TOTAL, OWED]),
    ("甲科技有限公司的子公司乙销售有限公司应收账款增加 312,000", [TOTAL, OWED])])
def test_a_figure_with_its_own_name_passes(text, records):
    assert _owner(text, records) == []


def test_the_chart_knows_which_line_an_account_belongs_to():
    n = A.line_names()
    assert n["主营业务收入"] == "营业收入" == n["营业收入"] and n["资产总计"] == "资产总计"


# ----------------------------------------------------------------- which came first
ROUND = {"ref": "BF:9", "说明": "2026-06-15 流入 1,500,000.00（甲贸易有限公司），2026-06-17 流出同额（乙管理有限公司），相隔 2 天"}
BACK = {"ref": "BF:2", "说明": "2026-06-15 流出 900,000.00（甲贸易有限公司），2026-06-17 流入同额（甲贸易有限公司），相隔 2 天"}


@pytest.mark.parametrize("text, records, wrong", [
    ("2026-06-17 流出150万元，仅隔2天即从甲公司流入同额", [ROUND], True),
    ("2026-06-15 收到 90 万元，随后付出同额", [BACK], True),
    ("2026-06-15 流入150万元，仅隔2天即流出同额", [ROUND], False),
    ("该款流出前 2 天，有同额流入", [ROUND], False),
    ("2026-06-15 收到 150 万元，2 天后付给乙，随后没有再收到款项", [ROUND], False),
    ("2026-06-17 流出150万元，隔2天流入同额", [ROUND, BACK], False)])       # two of them: not clear which
def test_the_order_of_money_in_and_out(text, records, wrong):
    said = [p for p in R.problems(text, records) if "先后相反" in p]
    assert bool(said) == wrong


# ----------------------------------------------------------------- the reviewer's statements
def test_a_sentence_about_receivables_is_not_advice():
    s = R.statements("t", "应收账款从10,930,000增至23,730,000，应付账款减少。应核对回款。CHK:1 显示应交税费不符。")
    assert s == ["t：应收账款从10,930,000增至23,730,000，应付账款减少", "CHK:1 显示应交税费不符"]


def test_brackets_stay_whole():
    s = R.statements("t", "利润总额发生变化（INT:2, INT:3），需重新评估范围及风险（INT:6, INT:7）。")
    assert s == ["t：利润总额发生变化（INT:2, INT:3）"]
    s = R.statements("t", "余额异常（建行、中行，共 2 户；见调节表），差额 1,234,567.00")
    assert s == ["t：余额异常（建行、中行，共 2 户；见调节表），差额 1,234,567.00"]


def test_advice_goes_with_its_rest_and_facts_stay():
    assert R.statements("t", "少数股东损益未确认，需核实子公司持股比例，补提抵销分录。") == ["t：少数股东损益未确认"]
    assert R.statements("t", "需核实，确认收入 300,000 没有发票，该单位已注销。") == [
        "t：确认收入 300,000 没有发票，该单位已注销"]
    assert R.statements("t", "差额 5,000.00，该差异未在前述结论中覆盖。") == ["t：差额 5,000.00"]


def test_record_numbers_can_be_left_out():
    for said, want in (("VAL:179-180显示管理费用差额 186,300.00", "管理费用差额 186,300.00"),
                       ("CHK:1、CHK:2 均指出期初不一致", "期初不一致"),
                       ("利润总额发生变化（INT:2, INT:3）", "利润总额发生变化"),
                       ("凭证（ref: JE:3）于 12 月入账", "凭证于 12 月入账"),
                       ("结合RP:1、RP:5等提示", "结合记录等提示"), ("AJE-001 尚未更正", "AJE-001 尚未更正")):
        assert R.plain(said) == want


@pytest.mark.parametrize("words, said, same", [
    ("差额：18,000.00", "2241、4104 期末与期初不一致，差额均为1.8万", True),
    ("-250,000.00", "合并底稿少计 250,000.00", True), ("-250,000.00", "营业外收入多计 250,000.00", False),
    ("合并底稿 0.00", "营业外收入多计 250,000.00", False), ("流入 1,500,000.00", "向甲流出150万元", False),
    ("贷方", "记入借方", False),
    # the same words, but another figure for the name, or another count
    ("客户报表 4,450,000.00", "客户报表为 5,000,000.00，映射结果为 4,450,000.00", False),
    ("映射结果 4,450,000.00", "客户报表为 5,000,000.00，映射结果为 4,450,000.00", True),
    ("合并底稿 2,660,000.00", "合并底稿的合同负债为 4,160,000.00，比余额表的 2,660,000.00 高", False),
    ("缺少 1 张：记 -9", "2026-10 的记账凭证缺少 9 张", False), ("缺少 9 张", "2026-10 缺少 9 张", True),
    ("差额 1,500,000.00", "明细合计与余额表差额达 170 万及 150 万", True)])
def test_a_quotation_that_says_the_same_is_no_contradiction(words, said, same):
    assert R.repeats(words, said) == same


# ----------------------------------------------------------------- a disagreement needs a contradiction
class Second(Reviewer):
    """Calls the second statement different, then answers the question about it."""

    def __init__(self, answer, at=(1,), **kw):
        super().__init__([REAL, (list(at), "说法没有写全", agents.OTHER)], **kw)
        self.answer, self.questions = answer, []

    def conflict(self, text):
        self.questions.append(text)
        if isinstance(self.answer, Exception):
            raise self.answer
        return dict(zip(("part", "at", "original", "result"), self.answer))


SAID = finding(detail="2026-12 记-6 确认 2,800,000.00。JE:1 显示期后已经冲回（JE:1）。", refs=["JE:1"])


@pytest.mark.parametrize("answer, verdict", [
    (("期后已经冲回", 1, "凭证：2026-12记-6", "相反"), "不同意"),       # words that are there, spaces aside
    (("期后已经冲回", 9_999, "2026-12 记-6", "相反"), "不同意"),        # wrong number, right words
    (("期后已经冲回", 1, "客户从未退货", "相反"), "支持"),               # words of its own
    (("期后已经冲回", 1, "", "相反"), "支持"), (("无", 1, "2026-12 记-6", "相反"), "支持"),
    (("期后已经冲回", 1, "凭证：2026-12 记-6", "实际相同"), "支持"),
    (("原因是客户退货", 1, "无", "原文没有写到"), "证据不足"),          # a fact that no record tells
    (("2026-12 记-6", 1, "无", "原文没有写到"), "支持"),                # but this one is there
    (("存在舞弊风险", 0, "无", "原文没有写到"), "支持")])               # and this is an opinion
def test_a_disagreement_needs_words_that_contradict(agents_demo, answer, verdict):
    path, eid, c = agents_demo
    m = Second(answer, findings={"journal": [SAID]})
    run(agents_demo, m)
    f = agents.findings(c, agents.runs(c, eid)[0]["run_id"])[0]
    assert f["verdict"] == verdict and len(m.questions) == 1
    # the one statement, without the record numbers
    assert m.questions[0].startswith('{"说法": "期后已经冲回", ')


def test_without_an_original_it_is_missing_and_a_failed_answer_reviews_nothing(agents_demo):
    path, eid, c = agents_demo
    for answer, verdict in ((("无", 0, "无", "实际相同"), "证据不足"),
                            (llm.LLMError("模型没有按要求的格式回答"), "未复核")):
        run(agents_demo, Second(answer, at=(), findings={"journal": [SAID]}))
        f = agents.findings(c, agents.runs(c, eid)[0]["run_id"])[0]
        assert f["verdict"] == verdict


def test_an_opinion_needs_no_record_and_a_fact_does(agents_demo):
    path, eid, c = agents_demo
    for said, verdict in (("存在账实不符风险", "支持"), ("数据严重不一致", "支持"),
                          ("客户已经注销", "证据不足"), ("存在 3 笔异常", "证据不足")):
        m = Reviewer([REAL, ([], "无", agents.NOT_THERE)], findings={"journal": [
            finding(detail=f"2026-12 记-6 确认 2,800,000.00。{said}。", refs=["JE:1"])]})
        run(agents_demo, m)
        f = agents.findings(c, agents.runs(c, eid)[0]["run_id"])[0]
        assert (f["problems"], f["verdict"]) == ([], verdict), said
    assert R.statements("t", "差额 5,000.00。需核实凭证，避免虚增资产。") == ["t：差额 5,000.00"]


@pytest.mark.parametrize("text, wrong", [
    ("短期借款本期增加 20,000,000", True), ("短期借款增加了 1,500 万元", True),
    ("短期借款增加 5,000,000", False), ("短期借款增加至 20,000,000", False),
    ("短期借款由 15,000,000 增至 20,000,000", False), ("短期借款余额 20,000,000", False)])
def test_a_new_balance_is_not_the_increase(text, wrong):
    rows = [{"ref": "AN:3", "项目": "短期借款", "说明": "15,000,000 → 20,000,000（+5,000,000，+33.3%）"}]
    said = [p for p in R.problems(text, rows) if "不是增加的金额" in p]
    assert bool(said) == wrong
    assert not R.problems("短期借款增加 20,000,000", rows + [
        {"ref": "BT:1", "说明": "新增借款 20,000,000.00"}])                   # there as a change too
