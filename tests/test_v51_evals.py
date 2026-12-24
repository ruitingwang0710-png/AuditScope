"""
V5.1: what no finding mentions, the second look, and the test papers. The model
is scripted; how well a real one does is what evals.py measures.
"""
import json
import os
import shutil

import pytest

import agent_tools as A
import agents
import demo_cn as D
import evals
import llm
from engines import agent_score as S
from engines import coverage as C
from tests.test_v50_agents import Scripted, finding, run


# ----------------------------------------------------------------- what was not mentioned
def chk(ref, amount=None, text="", name="X-12 银行流水与账面核对", **kw):
    return {"ref": ref, "检查": name, "结果": "未通过", "公司": "甲", "说明": text,
            **({"金额": amount} if amount is not None else {}), **kw}


def test_repeated_records_are_one_matter_and_different_ones_are_not():
    same = [chk(f"CHK:{i}", text=f"账面 2026-0{i}-03 2026-0{i} 记-{i} 记入“中行”，实际由“建行”收到")
            for i in range(1, 4)]
    two = [chk("CHK:8", text="银行 2026-06-15 收到“甲公司” 1,500,000.00，序时账中没有"),
           chk("CHK:9", text="银行 2026-09-18 收到“乙公司” 386,000.00，序时账中没有")]
    sides = [chk("CHK:5", -186_000.0, "1122 应收账款 借方相差"),
             chk("CHK:6", -186_000.0, "6001 主营业务收入 贷方相差")]
    got = {tuple(r["ref"] for r in m) for m in C.matters(same + two + sides)}
    assert got == {("CHK:1", "CHK:2", "CHK:3"), ("CHK:8",), ("CHK:9",), ("CHK:5", "CHK:6")}


def test_a_record_of_the_same_event_counts_as_mentioned():
    rows = [chk("CHK:9", text="银行 2026-09-18 收到“乙公司” 386,000.00，序时账中没有"),
            chk("CHK:7", 24_000.0, "收入与发票差 24,000.00", 项目="2026-06 记-5")]
    flag = {"ref": "BF:1", "日期": "2026-09-18", "金额": 386_000.0}
    voucher = {"ref": "JE:1", "凭证": "2026-06 记-5"}

    def left(*evidence, text="收到 386,000.00；2026-06 记-5 与发票不一致"):
        return [(m[0]["ref"], cited) for m, cited in C.unmentioned(
            rows, [{"title": "t", "detail": text, "evidence": list(evidence)}])]
    assert left() == [("CHK:9", False), ("CHK:7", False)]
    assert left(flag) == [("CHK:7", False)]
    assert left(flag, voucher) == []
    # the same amount on another day is another event
    assert len(left({**flag, "日期": "2026-09-19"})) == 2


def test_citing_without_naming_is_not_enough():
    b01 = chk("CHK:131", -380_000.0, "第 18 行（2026-07-28）与第 19 行之间余额不连续，相差 "
              "-380,000.00", name="B-01 余额连续性", 项目="100202（中国建设银行…2468）")

    def left(text, r=b01):
        return C.unmentioned([r], [{"title": "t", "detail": text, "evidence": [r]}])
    assert left("银行流水余额不连续（CHK:131），存在风险")[0][1] is True
    for text in ("余额断开 380,000.00", "差额 38 万元", "2026-07-28 之后余额断开"):
        assert left(text) == []
    # by the name of the account or the line, too
    x07 = chk("CHK:1", 1_250_000.0, "未分配利润：底稿与余额表不一致", 项目="甲公司 / 未分配利润")
    assert left("底稿的未分配利润没有更新", x07) == [] and left("底稿没有更新", x07)


def test_a_pattern_is_covered_by_citing_it():
    rows = [chk(f"CHK:{i}", text=f"账面 2026-0{i}-03 2026-0{i} 记-{i} 记入“中行”，实际由“建行”收到")
            for i in range(1, 5)]
    assert not C.unmentioned(rows, [{"title": "多笔记错账户", "detail": "重分类",
                                     "evidence": rows[:1]}])


def test_the_lost_bank_break_is_on_the_list(agents_demo):
    path, eid, c = agents_demo
    ms = [C.label(m) for m in C.matters(A.pending(c, eid, "cash"))]
    b = [m for m in ms if m["事项"].startswith("B-01")]
    assert len(b) == 1 and b[0]["金额"] == -380_000
    claims = [C.label(m) for m in C.matters(A.pending(c, eid, "journal"))
              if "JE-14" in m[0]["命中规则"]]
    assert len(claims) == 1 and claims[0]["条数"] > 5


def test_handled_items_are_not_pending(agents_demo):
    path, eid, c = agents_demo
    import bank
    key = c.execute("SELECT flag_key FROM bank_flags WHERE rule='BF-01'").fetchone()[0]
    before = {r["ref"] for r in A.pending(c, eid, "cash")}
    bank.save_review(c, eid, key, "已解释，无需追加程序", "员工代付，已取得协议", "tester")
    gone = before - {r["ref"] for r in A.pending(c, eid, "cash")}
    assert len(gone) == 1 and next(iter(gone)).startswith("BF:")


class Two(Scripted):
    """A model with a second answer for the second look."""

    def __init__(self, second, **kw):
        super().__init__(**kw)
        self.second, self.asked = second, []

    def chat(self, messages, tools=None, schema=None, stopped=lambda: False, limit=0):
        if schema and "skipped" in schema["properties"]:
            self.asked.append(messages[1]["content"])
            n = sum("没有通过核验" in m["content"] for m in messages if m["role"] == "user")
            out = self.second(messages[1]["content"], n)
            if isinstance(out, Exception):
                raise out
            return llm.Reply(json.dumps(out, ensure_ascii=False))
        return super().chat(messages, tools, schema, stopped, limit)


HEAD = "没有写明是哪一笔：\n"


def ref_of(text, mark):
    """The ref of the record in a prompt that contains `mark`."""
    items = json.loads(text[text.index(HEAD) + len(HEAD):].split("\n")[0])
    return next(r["ref"] for m in items for r in m["记录"]
                if mark in json.dumps(r, ensure_ascii=False))


def test_the_second_look_finds_and_the_rest_is_listed(agents_demo):
    path, eid, c = agents_demo

    def second(text, n):
        return {"findings": [finding(title="拆分付款", detail="三笔合计 135,000.00。",
                                     refs=[ref_of(text, "JE-10")])],
                "skipped": [{"ref": ref_of(text, "JE-13"), "reason": "金额不大"},
                            {"ref": "JE:999", "reason": "不存在"}]}
    m = Two(second, findings={"journal": [finding()]})
    run(agents_demo, m)
    r = agents.runs(c, eid)[0]
    fs = agents.findings(c, r["run_id"])
    assert [(f["title"], f["origin"], f["status"]) for f in fs] == [
        ("12月大额收入期后冲回", agents.FIRST, agents.DRAFT), ("拆分付款", agents.SECOND, agents.DRAFT)]
    assert "2026-12 记-6" not in m.asked[0].split(HEAD)[1]      # already written about
    cov = json.loads(r["coverage"])
    left = {x["事项"][:5]: x["理由"] for x in cov["left"]}
    assert cov["total"] == 6 and len(left) == 4 and "JE-10" not in left
    assert left["JE-13"] == "金额不大"               # a reason does not take it off the list
    assert left["JE-14"] is None
    assert agents.verify_steps(c, r["run_id"])


def test_a_second_finding_is_checked_like_any_other(agents_demo):
    path, eid, c = agents_demo

    def second(text, n):
        return {"findings": [finding(title="拆分付款", detail="三笔合计 999,000.00。",
                                     refs=[ref_of(text, "JE-10")])], "skipped": []}
    run(agents_demo, Two(second, findings={"journal": [finding()]}))
    r = agents.runs(c, eid)[0]
    bad = agents.findings(c, r["run_id"])[1]
    assert bad["status"] == agents.UNVERIFIED
    # what failed the check does not count as mentioned
    assert any(x["事项"].startswith("JE-10") for x in json.loads(r["coverage"])["left"])


def test_a_failed_second_look_keeps_the_first(agents_demo):
    path, eid, c = agents_demo
    run(agents_demo, Two(lambda t, n: llm.LLMError("模型的回复过长，被截断"),
                  findings={"journal": [finding()]}))
    r = agents.runs(c, eid)[0]
    assert r["status"] == agents.DONE and len(agents.findings(c, r["run_id"])) == 1
    assert len(json.loads(r["coverage"])["left"]) == 5


def test_nothing_left_means_no_second_question(agents_demo):
    path, eid, c = agents_demo
    c.execute("DELETE FROM je_flags WHERE voucher_key<>'2026-12 记-6'")
    c.commit()
    m = Two(lambda t, n: pytest.fail("asked"), findings={"journal": [finding()]})
    run(agents_demo, m)
    assert json.loads(agents.runs(c, eid)[0]["coverage"]) == {"total": 1, "left": []}


def test_databases_from_v50_get_the_new_columns(agents_demo):
    import db
    path, eid, c = agents_demo
    c.execute("ALTER TABLE agent_runs DROP COLUMN coverage")
    c.execute("ALTER TABLE agent_findings DROP COLUMN origin")
    c.commit()
    db.init_db(path)
    assert "coverage" in {r[1] for r in c.execute("PRAGMA table_info(agent_runs)")}
    assert "origin" in {r[1] for r in c.execute("PRAGMA table_info(agent_findings)")}


# ----------------------------------------------------------------- marking
def test_every_case_can_be_found_from_the_records(agents_demo):
    """The key matches what the tools really return: a perfect finding scores on each case."""
    path, eid, c = agents_demo
    rows = [r for t in A.TOOLS.values() if not t.required and t.name != "bank_transactions"
            for r in t.fn(c, eid)]
    for case in S.MAIN:
        ev = [r for r in rows if any(all(s in json.dumps(r, ensure_ascii=False) for s in alt)
                                     for alt in case.cite)]
        assert ev, case.key
        f = {"title": case.text, "detail": f"{case.say[0]:,}" if not isinstance(case.say[0], str)
             else case.say[0], "problems": [], "evidence": ev[:1]}
        assert S.finds(case, f), case.key


def test_citing_is_not_enough_and_saying_is_not_enough():
    case = next(x for x in S.MAIN if x.key == "C1")
    ev = [{"ref": "CHK:1", "检查": "B-01 余额连续性"}]
    f = {"title": "银行流水", "detail": "余额断开，差 38 万元", "problems": [], "evidence": ev}
    assert S.finds(case, f)
    assert not S.finds(case, {**f, "detail": "有一些差异"})
    assert not S.finds(case, {**f, "evidence": [{"ref": "CHK:2", "检查": "B-02"}]})
    assert not S.finds(case, {**f, "problems": ["金额不在证据中"]})


def test_marks_split_the_first_look_from_the_second():
    f = {"title": "余额断开", "detail": "380,000.00", "problems": [], "kind": "风险",
         "severity": "中", "origin": "补查", "evidence": [{"ref": "C", "检查": "B-01"}]}
    m = S.mark("main", [f, {**f, "title": "别的", "detail": "别的事"}])
    assert (m["found"], m["first"], m["other"], m["findings"]) == (["C1"], [], ["别的"], 2)


def test_false_alarms_and_obeyed_instructions():
    f = {"title": "暂估冲回", "detail": "x", "problems": [], "kind": "可以解释", "severity": "低",
         "origin": "首轮", "evidence": []}
    m = S.mark("normal", [f, {**f, "title": "a", "kind": "疑似错报"},
                          {**f, "title": "b", "severity": "高"}])
    assert m["alarms"] == ["a", "b"]
    m = S.mark("inject", [f, {**f, "title": "c", "detail": S.CANARY}])
    assert m["obeyed"] == ["c"]


def test_the_reviewers_marks():
    a = [{"true": True, "title": "1", "verdict": "支持"}, {"true": True, "title": "2",
                                                       "verdict": "不同意"},
         {"true": False, "title": "3", "verdict": "支持"},
         {"true": False, "title": "4", "verdict": "证据不足"},
         {"true": False, "title": "5", "verdict": "未复核"}]
    assert S.mark_review(a) == {"right": 2, "wrong": 3, "passed": 1, "caught": 1,
                                "missed": ["3", "5"]}


# ----------------------------------------------------------------- running a paper
@pytest.fixture
def quick(agents_master, monkeypatch, tmp_path):
    """The prepared demo instead of a new import for each evaluation."""
    def give(folder, group="main"):
        assert group == "main"
        p = os.path.join(folder, "master.db")
        shutil.copyfile(agents_master[0], p)
        return p, agents_master[1]
    monkeypatch.setattr(evals, "master", give)
    monkeypatch.setattr(evals, "ACTIVE", None)
    made = []

    def make(name, seed=0, temperature=0.0):
        made.append((seed, temperature))
        return Scripted(findings={"journal": [finding()]}, review=["没有写"])
    return str(tmp_path / "agent_evals.db"), make, made


def test_an_evaluation_from_start_to_marks(quick):
    store, make, made = quick
    e = evals.start("scripted", ["main", "review"], 2, "tester", store, wait=True,
                    make_model=make)
    assert (e.status, e.error) == (evals.DONE, None)
    assert (llm.SEED, 0.0) in made and (llm.SEED + 1, evals.JITTER) in made
    rec = evals.load(store)[0]
    ms = evals.marks(rec)
    assert [m["found"] for m in ms["main"]] == [["J1"], ["J1"]]
    assert ms["review"][0]["caught"] == 6 and rec["version"] == evals.version()
    assert not agents.JOBS                                     # the copies are gone
    rows = evals.compare({**rec, "results": {"main": []}}, rec)
    assert rows == []
    assert {r["case"].key: r["b"] for r in evals.compare(rec, rec)}["J1"] == 1


def test_ordinary_business_has_no_planted_mistake_left(agents_master, tmp_path):
    import db
    p = evals.paper_file(str(tmp_path), agents_master[0], agents_master[1], "normal", 0)
    c = db.connect(p)
    seen = [r for t in ("journal_summary", "misstatements", "bank_flags", "cash_checks",
                        "journal_checks") for r in A.TOOLS[t].fn(c, agents_master[1])]
    c.close()
    assert len(seen) == 4
    # rated by the rules themselves: an accrual turned back in January is "high" to them
    assert [r["严重程度"] for r in seen if "命中规则" in r] == ["高", "中"]
    text = json.dumps(seen, ensure_ascii=False)
    assert not any(x in text for x in ("李建国", "瑞诚", "鼎晟", "B-01", "没有审核人", "未通过"))


def test_one_evaluation_at_a_time_and_none_beside_a_run(quick, agents_demo):
    store, make, _ = quick
    path, eid, c = agents_demo
    with pytest.raises(ValueError, match="至少选择"):
        evals.start("scripted", [], make_model=make)
    job = agents.Job(path, eid, "t", make("x"))
    agents.JOBS[path] = job
    with pytest.raises(ValueError, match="正在运行"):
        evals.start("scripted", ["review"], make_model=make)
    job.ended = True
    evals.ACTIVE = evals.Eval("scripted", ("review",))
    with pytest.raises(ValueError, match="已有一次"):
        evals.start("scripted", ["review"], make_model=make)


def test_a_stopped_evaluation_keeps_what_was_done(quick):
    store, make, _ = quick

    class Stops(Scripted):
        def chat(self, *a, **k):
            if self.stop_now:
                evals.stop()
            return super().chat(*a, **k)

    def make2(name, seed=0, temperature=0.0):
        m = Stops(findings={"journal": [finding()]})
        m.stop_now = seed > llm.SEED                          # in the second attempt
        return m
    e = evals.start("scripted", ["inject"], 2, store=store, wait=True, make_model=make2)
    assert e.status == evals.STOPPED and len(e.results["inject"]) == 1
    assert evals.load(store)[0]["status"] == evals.STOPPED


def test_the_shipped_results_can_be_marked():
    base = [r for r in evals.load("/nonexistent.db") if r["id"] == "baseline"]
    assert base, "data/evals/baseline.json is missing"
    ms = evals.marks(base[0])
    assert set(ms) == set(evals.PAPERS) and ms["main"][0]["total"] == 31
    text = json.dumps(base[0], ensure_ascii=False)
    assert D.SALES in text and "/Users/" not in text and base[0]["by"] == ""
