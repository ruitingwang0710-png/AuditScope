"""
engines/dashboard.py - Engagement dashboard (V3)
================================================
Turns the state of one engagement into what a manager checks first:

  workflow_stages        where each step stands - Done / In progress /
                         Not started / Needs attention - with a one-line detail
                         and a progress share (0-1)
  open_items             what still needs doing, ranked High / Medium / Low,
                         each pointing at the page that resolves it
  account_coverage       per testable account: population, sampled amount,
                         coverage and how far testing of its samples has got
  scope_coverage         each component's share of group revenue and its scope
  alert_matrix           red-flag counts by type and review status
  mus_results            per MUS account: evaluated yet, and accepted?
  misstatement_position  audit adjustments + MUS projections against SAD / TE / PM
  activity_feed          who did what, newest first

The input is a plain `facts` dict (built by pipeline.dashboard_facts), so the
rules are unit-testable without a database. Pure functions - no DB/UI deps.

Keys of `facts` (lists hold plain dicts, missing values are None):
  engagement, components, accounts, transactions, materiality (active version
  or None), materiality_versions, samples, alerts (with review_status),
  anomaly_scored (int), sampling_runs, mus_plans, adjustments,
  fuzzy {candidates, undecided, confirmed, rejected}, review_log,
  last_alert_at (timestamp of the latest red-flag run or None),
  scoping_runs (optional; each with the materiality version it used)
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .mus import evaluate_mus
from .rescope import benchmark_delta

DONE, IN_PROGRESS, NOT_STARTED, ATTENTION = ("Done", "In progress", "Not started",
                                             "Needs attention")
HIGH, MEDIUM, LOW = "High", "Medium", "Low"
PRIORITY_ORDER = {HIGH: 0, MEDIUM: 1, LOW: 2}
COVERED = "Covered"                 # tested, or fully covered by reusable evidence
CLOSED_REVIEWS = {"Cleared", "Escalated"}
SAMPLE_ORDER = {"Target": 0, "NSS": 1, "MUS": 2}
NEXT_STEP = {
    "Import data": "Receive the client's trial balances (or build the demo)",
    "Materiality": "Set and activate a materiality version",
    "Scoping": "Run component and account scoping",
    "Red flags": "Run red-flag analytics",
    "Sampling": "Run sampling",
}
# Chinese text for the same steps and values (V4.1: the dashboard is bilingual;
# each stage carries detail_zh and each open item item_zh beside the English)
NEXT_STEP_ZH = {
    "Import data": "接收客户科目余额表（或生成演示数据）",
    "Materiality": "确定并启用重要性版本",
    "Scoping": "运行组成部分及科目范围确定",
    "Red flags": "运行异常交易分析",
    "Sampling": "运行抽样",
}
SCOPE_ZH = {"Full Scope": "全面审计", "Specific Scope": "特定项目审计",
            "Analytical Review": "集团层面分析程序"}
SAMPLE_ZH = {"Target": "特定项目", "NSS": "非统计抽样", "MUS": "货币单元抽样"}


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "nan")


def _f(v: Any) -> float:
    try:
        x = float(v)
        return 0.0 if x != x else x
    except (TypeError, ValueError):
        return 0.0


def _key(row: dict) -> tuple[int, str]:
    return int(row["entity_id"]), str(row["account_code"])


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# ----------------------------------------------------------------- building blocks
def coverage_category(sample: dict) -> str:
    """Covered / In progress / Not started for one sample row."""
    if sample.get("testing_status") == "Tested" or sample.get("reuse_status") == "Reusable":
        return COVERED
    if (sample.get("testing_status") == "In progress"
            or sample.get("reuse_status") == "Partially reusable"):
        return IN_PROGRESS
    return NOT_STARTED


def version_numbers(versions: list[dict]) -> dict[int, int]:
    """{version_id: 1-based version number in creation order}"""
    ids = sorted(int(v["version_id"]) for v in versions)
    return {vid: i for i, vid in enumerate(ids, 1)}


def account_coverage(accounts: list[dict], transactions: list[dict],
                     samples: list[dict]) -> list[dict[str, Any]]:
    """One row per account that requires testing."""
    pop = defaultdict(lambda: [0, 0.0])
    for t in transactions:
        p = pop[_key(t)]
        p[0] += 1
        p[1] += abs(_f(t.get("amount")))
    by_acct = defaultdict(list)
    for s in samples:
        by_acct[_key(s)].append(s)
    rows = []
    for a in accounts:
        if _f(a.get("testing_required")) != 1:
            continue
        k = _key(a)
        smp = by_acct.get(k, [])
        uniq = {s["transaction_hash"]: abs(_f(s.get("book_amount"))) for s in smp}
        cats = Counter(coverage_category(s) for s in smp)
        pop_n, pop_amt = pop.get(k, [0, 0.0])
        sampled = sum(uniq.values())
        rows.append({
            "entity_id": k[0], "account_code": k[1],
            "account_name": a.get("account_name"),
            "label": f"{k[0]} {k[1]}",
            "population_items": pop_n, "population_amount": round(pop_amt, 2),
            "samples": len(smp), "sampled_amount": round(sampled, 2),
            "coverage": round(sampled / pop_amt, 4) if pop_amt else 0.0,
            COVERED: cats[COVERED], IN_PROGRESS: cats[IN_PROGRESS],
            NOT_STARTED: cats[NOT_STARTED],
        })
    return rows


def scope_coverage(components: list[dict]) -> list[dict[str, Any]]:
    """Each component's revenue share and scope decision, largest first."""
    total = sum(abs(_f(c.get("revenue"))) for c in components)
    rows = [{"entity_id": int(c["entity_id"]), "entity_name": c.get("entity_name"),
             "revenue": abs(_f(c.get("revenue"))),
             "share": abs(_f(c.get("revenue"))) / total if total else 0.0,
             "scope_decision": c.get("scope_decision") or "Not scoped"}
            for c in components]
    return sorted(rows, key=lambda r: (-r["revenue"], r["entity_id"]))


def alert_matrix(alerts: list[dict]) -> list[dict[str, Any]]:
    """Counts by alert_type and review_status."""
    cnt = Counter((a["alert_type"], a.get("review_status") or "Open") for a in alerts)
    return [{"alert_type": t, "review_status": s, "count": n}
            for (t, s), n in sorted(cnt.items())]


def mus_results(plans: list[dict], samples: list[dict]) -> list[dict[str, Any]]:
    """
    Per MUS account: an account counts as evaluated once every MUS item has
    an audited amount; only then is the UML compared with TE.
    """
    out = []
    for p in plans:
        if not _f(p.get("sample_size")):
            continue
        k = _key(p)
        ms = [s for s in samples if s.get("sample_type") == "MUS" and _key(s) == k]
        if not ms:
            continue
        audited = sum(not _blank(s.get("audited_amount")) for s in ms)
        row = {"entity_id": k[0], "account_code": k[1], "items": len(ms),
               "items_audited": audited, "evaluated": audited == len(ms),
               "te": _f(p.get("te")), "accepted": None,
               "upper_misstatement_limit": None, "projected_misstatement": 0.0,
               "top_stratum_misstatement": 0.0}
        if row["evaluated"]:
            res = evaluate_mus([{"book_amount": s.get("book_amount"),
                                 "audited_amount": s.get("audited_amount")} for s in ms],
                               _f(p.get("interval")), _f(p.get("te")),
                               int(_f(p.get("confidence")) or 95))
            row.update(accepted=res["upper_misstatement_limit"] <= _f(p.get("te")),
                       upper_misstatement_limit=res["upper_misstatement_limit"],
                       projected_misstatement=res["projected_misstatement"],
                       top_stratum_misstatement=res["top_stratum_misstatement"])
        out.append(row)
    return out


def misstatement_position(facts: dict) -> dict[str, Any]:
    """
    Misstatements accumulated so far against materiality: the net P&L effect
    of recorded audit adjustments plus MUS projected (and top-stratum)
    misstatement on evaluated accounts.
    """
    act = facts.get("materiality") or {}
    adj = facts.get("adjustments") or []
    pbt = benchmark_delta(adj, facts.get("accounts") or [], "PBT") if adj else 0.0
    mus = mus_results(facts.get("mus_plans") or [], facts.get("samples") or [])
    projected = sum(m["projected_misstatement"] + m["top_stratum_misstatement"]
                    for m in mus if m["evaluated"])
    total = abs(pbt) + projected
    pm = _f(act.get("pm"))
    return {"adjustment_lines": len(adj), "adjustments_pbt": round(pbt, 2),
            "mus_projected": round(projected, 2), "total": round(total, 2),
            "pm": pm, "te": _f(act.get("te")), "sad": _f(act.get("sad")),
            "share_of_pm": round(total / pm, 4) if pm else None}


def scoping_staleness(facts: dict, zh: bool = False) -> str | None:
    """Why the current scope no longer matches the active materiality, if so."""
    runs = sorted(facts.get("scoping_runs") or [], key=lambda r: int(r["run_id"]))
    act = facts.get("materiality")
    if not runs or not act:
        return None
    last = runs[-1]
    used = last.get("materiality_version_id")
    if not _blank(used) and int(used) == int(act["version_id"]):
        return None
    nums = version_numbers(facts.get("materiality_versions") or [])
    now = nums.get(int(act["version_id"]), "?")
    if _blank(used):
        if zh:
            return (f"审计范围按 TE {_f(last.get('te')):,.0f} 确定，而非现行 v{now} 的 "
                    f"TE {_f(act['te']):,.0f}")
        return (f"Scope ran with TE {_f(last.get('te')):,.0f}, not the active "
                f"v{now} TE {_f(act['te']):,.0f}")
    if zh:
        return f"审计范围基于重要性 v{nums.get(int(used), '?')}，现已启用 v{now}"
    return f"Scope ran under materiality v{nums.get(int(used), '?')}; v{now} is now active"


def sampling_staleness(facts: dict, zh: bool = False) -> list[str]:
    """Reasons the current sample no longer reflects the engagement."""
    runs = sorted(facts.get("sampling_runs") or [], key=lambda r: int(r["run_id"]))
    if not runs or not facts.get("samples"):
        return []
    last, reasons = runs[-1], []
    act = facts.get("materiality")
    nums = version_numbers(facts.get("materiality_versions") or [])
    used = last.get("materiality_version_id")
    if act and not _blank(used) and int(used) != int(act["version_id"]):
        reasons.append(
            f"抽样基于重要性 v{nums.get(int(used), '?')}，现已启用 "
            f"v{nums.get(int(act['version_id']), '?')}" if zh else
            f"Sampling ran under materiality v{nums.get(int(used), '?')}; "
            f"v{nums.get(int(act['version_id']), '?')} is now active")
    run_at = str(last.get("run_at") or "")
    if facts.get("last_alert_at") and str(facts["last_alert_at"]) > run_at:
        reasons.append("上次抽样后重新运行了异常交易分析" if zh else
                       "Red flags were re-run after the last sampling run")
    if any(r.get("object_type") == "scope" and str(r.get("changed_at") or "") > run_at
           for r in facts.get("review_log") or []):
        reasons.append("上次抽样后审计范围判断有变更" if zh else
                       "Scope decisions changed after the last sampling run")
    return reasons


# ----------------------------------------------------------------- stages
def workflow_stages(facts: dict) -> list[dict[str, Any]]:
    comps = facts.get("components") or []
    accts = facts.get("accounts") or []
    txns = facts.get("transactions") or []
    samples = facts.get("samples") or []
    alerts = facts.get("alerts") or []
    act = facts.get("materiality")
    stages: list[dict] = []

    def add(stage, page, status, detail, pct, zh):
        stages.append({"stage": stage, "page": page, "status": status,
                       "detail": detail, "detail_zh": zh, "progress": round(float(pct), 4)})

    # 1 import
    if not comps:
        add("Import data", "1", NOT_STARTED, "No engagement data imported", 0,
            "尚未导入项目数据")
    elif not txns:
        add("Import data", "1", IN_PROGRESS, f"{_plural(len(comps), 'component')}, "
            f"{_plural(len(accts), 'account')}; no transactions yet", 0.5,
            f"{len(comps)} 个组成部分、{len(accts)} 个科目；尚无交易明细")
    else:
        add("Import data", "1", DONE, f"{_plural(len(comps), 'component')}, "
            f"{_plural(len(accts), 'account')}, {_plural(len(txns), 'transaction')}", 1,
            f"{len(comps)} 个组成部分、{len(accts)} 个科目、{len(txns)} 笔交易")

    # 2 materiality
    if act:
        n = version_numbers(facts.get("materiality_versions") or []).get(
            int(act["version_id"]), 1)
        figs = (f"PM {_f(act['pm']):,.0f} / TE {_f(act['te']):,.0f} / "
                f"SAD {_f(act['sad']):,.0f}")
        add("Materiality", "5", DONE, f"v{n} active: {figs}", 1, f"现行版本 v{n}：{figs}")
    else:
        add("Materiality", "5", NOT_STARTED, "No active materiality version", 0,
            "尚无现行重要性版本")

    # 3 scoping
    decided = [c for c in comps if not _blank(c.get("scope_decision"))]
    pending = [a for a in facts.get("adjustments") or []
               if _blank(a.get("applied_in_version"))]
    if not decided:
        add("Scoping", "7", NOT_STARTED, "Scoping not run yet", 0, "尚未确定审计范围")
    else:
        mix = Counter(c["scope_decision"] for c in decided)
        to_test = sum(_f(a.get("testing_required")) == 1 for a in accts)
        detail = (", ".join(f"{n} {d}" for d, n in mix.most_common())
                  + f"; {to_test} of {len(accts)} accounts to test")
        detail_zh = ("、".join(f"{SCOPE_ZH.get(d, d)} {n} 个" for d, n in mix.most_common())
                     + f"；{to_test} / {len(accts)} 个科目需测试")
        stale_scope = scoping_staleness(facts)
        if stale_scope:
            add("Scoping", "7", ATTENTION, detail + "; " + stale_scope, 0.5,
                detail_zh + "；" + scoping_staleness(facts, zh=True))
        elif pending:
            add("Scoping", "7", ATTENTION, detail + "; " + _plural(len(pending),
                "adjustment line") + " not yet re-scoped", 0.75,
                detail_zh + f"；{len(pending)} 行审计调整尚未重新确定范围")
        else:
            add("Scoping", "7", DONE, detail, 1, detail_zh)

    # 4 red flags
    ran = bool(alerts) or bool(facts.get("anomaly_scored"))
    if not ran:
        add("Red flags", "10.2", NOT_STARTED, "Red-flag analytics not run", 0,
            "尚未运行异常交易分析")
    else:
        hi = sum(a.get("severity") == "High" for a in alerts)
        ml = sum(a.get("alert_type") == "ML_ANOMALY" for a in alerts)
        add("Red flags", "10.2", DONE, f"{_plural(len(alerts), 'alert')} ({hi} high)"
            + (f", incl. {ml} ML anomalies" if ml else ""), 1,
            f"{len(alerts)} 条提示（高 {hi} 条）"
            + (f"，其中机器学习异常 {ml} 条" if ml else ""))

    # 5 alert review
    if not alerts:
        add("Alert review", "10.2", DONE if ran else NOT_STARTED,
            "No alerts to review" if ran else "Nothing to review yet", 1 if ran else 0,
            "没有需复核的提示" if ran else "尚无可复核的内容")
    else:
        st = Counter(a.get("review_status") or "Open" for a in alerts)
        closed = st["Cleared"] + st["Escalated"]
        hi_open = sum(a.get("severity") == "High"
                      and a.get("review_status") not in CLOSED_REVIEWS for a in alerts)
        status = (DONE if closed == len(alerts) else
                  IN_PROGRESS if closed or st["Under review"] else NOT_STARTED)
        add("Alert review", "10.2", status,
            f"{closed} of {len(alerts)} closed ({st['Cleared']} cleared, "
            f"{st['Escalated']} escalated)" + (f"; {hi_open} high still open" if hi_open
                                               else ""), closed / len(alerts),
            f"已关闭 {closed} / {len(alerts)} 条（排除 {st['Cleared']}，升级 "
            f"{st['Escalated']}）" + (f"；高风险仍未关闭 {hi_open} 条" if hi_open else ""))

    # 6 fuzzy matching
    fz = facts.get("fuzzy") or {}
    cand, undecided = int(fz.get("candidates") or 0), int(fz.get("undecided") or 0)
    if not txns:
        add("Fuzzy matching", "10.3", NOT_STARTED, "No transactions to match", 0,
            "没有可匹配的交易")
    elif not cand:
        add("Fuzzy matching", "10.3", DONE, "No candidate pairs at default settings", 1,
            "按默认设置没有候选配对")
    else:
        done = cand - undecided
        add("Fuzzy matching", "10.3",
            DONE if not undecided else IN_PROGRESS if done else NOT_STARTED,
            f"{done} of {_plural(cand, 'candidate pair')} decided "
            f"({int(fz.get('confirmed') or 0)} confirmed)", done / cand,
            f"已决定 {done} / {cand} 组候选配对（确认 {int(fz.get('confirmed') or 0)} 组）")

    # 7 sampling
    if not samples:
        add("Sampling", "10.1", NOT_STARTED, "No samples yet", 0, "尚无样本")
    else:
        mix = Counter(s.get("sample_type") for s in samples)
        order = sorted(mix, key=lambda t: (SAMPLE_ORDER.get(t, 9), str(t)))
        detail = (f"{_plural(len(samples), 'sample')} ("
                  + ", ".join(f"{mix[t]} {t}" for t in order) + ")")
        detail_zh = (f"{len(samples)} 个样本（"
                     + "、".join(f"{SAMPLE_ZH.get(t, t)} {mix[t]}" for t in order) + "）")
        runs = sorted(facts.get("sampling_runs") or [], key=lambda r: int(r["run_id"]))
        if runs:
            last = runs[-1]
            detail += (f" - run #{last['run_id']} on {str(last.get('run_at'))[:10]}"
                       f" by {last.get('run_by') or 'system'}")
            detail_zh += (f" - 第 {last['run_id']} 次运行，{str(last.get('run_at'))[:10]}，"
                          f"{last.get('run_by') or '系统'}")
        stale = sampling_staleness(facts)
        if stale:
            add("Sampling", "10.1", ATTENTION, detail + "; " + stale[0], 0.5,
                detail_zh + "；" + sampling_staleness(facts, zh=True)[0])
        else:
            add("Sampling", "10.1", DONE, detail, 1, detail_zh)

    # 8 testing
    if not samples:
        add("Testing", "11", NOT_STARTED, "Nothing to test yet", 0, "尚无需测试的样本")
    else:
        cats = Counter(coverage_category(s) for s in samples)
        tested = sum(s.get("testing_status") == "Tested" for s in samples)
        n = len(samples)
        status = (DONE if cats[COVERED] == n else
                  IN_PROGRESS if cats[COVERED] or cats[IN_PROGRESS] else NOT_STARTED)
        add("Testing", "11", status,
            f"{cats[COVERED]} of {n} samples covered ({tested} tested, "
            f"{cats[COVERED] - tested} by reusable evidence); "
            f"{cats[IN_PROGRESS]} in progress", cats[COVERED] / n,
            f"已覆盖 {cats[COVERED]} / {n} 个样本（已测试 {tested}，由可复用证据覆盖 "
            f"{cats[COVERED] - tested}）；进行中 {cats[IN_PROGRESS]}")

    # 9 MUS evaluation (only when MUS was used)
    mus = mus_results(facts.get("mus_plans") or [], samples)
    if mus:
        ev = [m for m in mus if m["evaluated"]]
        failed = [m for m in ev if not m["accepted"]]
        pct = len(ev) / len(mus)
        if failed:
            add("MUS evaluation", "10.1", ATTENTION, f"{len(failed)} of {len(mus)} account(s) "
                f"not accepted (UML above TE)", pct,
                f"{len(failed)} / {len(mus)} 个科目不能接受（错报上限超过 TE）")
        elif len(ev) == len(mus):
            add("MUS evaluation", "10.1", DONE, f"All {len(mus)} account(s) accepted", 1,
                f"{len(mus)} 个科目均可接受")
        else:
            add("MUS evaluation", "10.1", IN_PROGRESS if ev else NOT_STARTED,
                f"{len(ev)} of {len(mus)} account(s) evaluated", pct,
                f"已评价 {len(ev)} / {len(mus)} 个科目")
    return stages


def overall_progress(stages: list[dict]) -> float:
    return round(sum(s["progress"] for s in stages) / len(stages), 4) if stages else 0.0


# ----------------------------------------------------------------- open items
def open_items(facts: dict, stages: list[dict] | None = None) -> list[dict[str, Any]]:
    stages = stages if stages is not None else workflow_stages(facts)
    alerts = facts.get("alerts") or []
    samples = facts.get("samples") or []
    items: list[dict] = []

    def add(priority, area, text, page, zh):
        items.append({"priority": priority, "area": area, "item": text, "item_zh": zh,
                      "page": page})

    nxt = next((s for s in stages if s["status"] == NOT_STARTED
                and s["stage"] in NEXT_STEP), None)
    if nxt:
        add(HIGH, nxt["stage"], "Next step: " + NEXT_STEP[nxt["stage"]], nxt["page"],
            "下一步：" + NEXT_STEP_ZH[nxt["stage"]])

    open_alerts = [a for a in alerts if a.get("review_status") not in CLOSED_REVIEWS]
    hi = [a for a in open_alerts if a.get("severity") == "High"]
    if hi:
        add(HIGH, "Red flags", f"{_plural(len(hi), 'high-severity alert')} still open "
            f"or under review", "10.2", f"{len(hi)} 条高风险提示仍未处理或在复核中")
    mus = mus_results(facts.get("mus_plans") or [], samples)
    for m in mus:
        if m["evaluated"] and not m["accepted"]:
            add(HIGH, "MUS evaluation", f"{m['entity_id']} / {m['account_code']}: upper "
                f"limit {m['upper_misstatement_limit']:,.0f} exceeds TE {m['te']:,.0f} - "
                f"extend testing or propose an adjustment", "10.1",
                f"{m['entity_id']} / {m['account_code']}：错报上限 "
                f"{m['upper_misstatement_limit']:,.0f} 超过 TE {m['te']:,.0f}，"
                f"应扩大测试范围或提出审计调整建议")
    pos = misstatement_position(facts)
    if pos["pm"] and pos["total"] >= pos["pm"]:
        add(HIGH, "Misstatements", f"Accumulated misstatements {pos['total']:,.0f} exceed "
            f"PM {pos['pm']:,.0f} - reassess materiality and the audit plan", "5",
            f"累计错报 {pos['total']:,.0f} 超过 PM {pos['pm']:,.0f}，应重新评估重要性及审计计划")
    elif pos["te"] and pos["total"] >= pos["te"]:
        add(MEDIUM, "Misstatements", f"Accumulated misstatements {pos['total']:,.0f} "
            f"exceed TE {pos['te']:,.0f} and approach PM - consider revising the audit "
            f"plan (CSA 1251)", "5",
            f"累计错报 {pos['total']:,.0f} 超过 TE {pos['te']:,.0f} 并接近 PM，"
            f"考虑是否需要修改审计计划（第1251号）")

    pending = [a for a in facts.get("adjustments") or []
               if _blank(a.get("applied_in_version"))]
    stale_scope = scoping_staleness(facts)
    if stale_scope and any(s["stage"] == "Scoping" and s["status"] != NOT_STARTED
                           for s in stages):
        add(MEDIUM, "Scoping", f"{stale_scope} - re-run scoping", "7",
            f"{scoping_staleness(facts, zh=True)}，请重新确定审计范围")
    if pending and any(s["stage"] == "Scoping" and s["status"] != NOT_STARTED
                       for s in stages):
        add(MEDIUM, "Scoping", f"{_plural(len(pending), 'audit adjustment line')} not yet "
            f"reflected in materiality and scope - run re-scope", "7",
            f"{len(pending)} 行审计调整尚未反映到重要性及审计范围，请重新确定范围")
    for reason, reason_zh in zip(sampling_staleness(facts),
                                 sampling_staleness(facts, zh=True)):
        add(MEDIUM, "Sampling", f"{reason} - re-run sampling", "10.1",
            f"{reason_zh}，请重新抽样")
    esc = sum(a.get("review_status") == "Escalated" for a in alerts)
    if esc:
        add(MEDIUM, "Red flags", f"{_plural(esc, 'escalated alert')} need follow-up "
            f"(adjustment or report to the engagement leader)", "10.2",
            f"{esc} 条已升级的提示需跟进（审计调整或报告项目合伙人）")
    waiting = [m for m in mus if not m["evaluated"]]
    if waiting:
        add(MEDIUM, "MUS evaluation", f"{_plural(len(waiting), 'MUS account')} awaiting "
            f"audited amounts", "10.1", f"{len(waiting)} 个货币单元抽样科目等待录入审定金额")
    undecided = int((facts.get("fuzzy") or {}).get("undecided") or 0)
    if undecided:
        add(MEDIUM, "Fuzzy matching", f"{_plural(undecided, 'candidate pair')} awaiting "
            f"a reviewer decision", "10.3", f"{undecided} 组候选配对等待复核人决定")
    cats = Counter(coverage_category(s) for s in samples)
    if cats[NOT_STARTED]:
        add(MEDIUM, "Testing", f"{_plural(cats[NOT_STARTED], 'sample')} with no testing "
            f"recorded", "11", f"{cats[NOT_STARTED]} 个样本尚未记录测试")
    if cats[IN_PROGRESS]:
        add(LOW, "Testing", f"{_plural(cats[IN_PROGRESS], 'sample')} partly tested "
            f"(assertions still to perform)", "11",
            f"{cats[IN_PROGRESS]} 个样本部分测试（仍有认定待执行）")
    other = len(open_alerts) - len(hi)
    if other:
        add(LOW, "Red flags", _plural(other, "medium/low-severity alert") + " still open",
            "10.2", f"{other} 条中、低风险提示仍未处理")
    return sorted(items, key=lambda i: PRIORITY_ORDER[i["priority"]])


# ----------------------------------------------------------------- activity
def activity_feed(facts: dict, limit: int = 12) -> list[dict[str, Any]]:
    """Review decisions, sampling and scoping runs, adjustments, materiality."""
    alerts = {a.get("alert_key"): a for a in facts.get("alerts") or []}
    nums = version_numbers(facts.get("materiality_versions") or [])
    ev = []
    for v in sorted(facts.get("materiality_versions") or [],
                    key=lambda v: int(v["version_id"])):
        what = (f"Materiality v{nums.get(int(v['version_id']), '?')} saved "
                f"(PM {_f(v.get('pm')):,.0f})")
        if not _blank(v.get("reason_for_revision")):
            what += f" - {v['reason_for_revision']}"
        ev.append({"at": v.get("created_at"), "who": v.get("created_by"), "what": what})
    for r in sorted(facts.get("scoping_runs") or [], key=lambda r: int(r["run_id"])):
        used = r.get("materiality_version_id")
        ev.append({"at": r.get("run_at"), "who": r.get("run_by"),
                   "what": "Scoping run"
                           + (f" (materiality v{nums.get(int(used), '?')})"
                              if not _blank(used) else "")
                           + f": {int(_f(r.get('accounts_to_test')))} accounts to test"})
    for a in sorted(facts.get("adjustments") or [],
                    key=lambda a: int(_f(a.get("adjustment_id")))):
        ev.append({"at": a.get("posted_at"), "who": a.get("posted_by"),
                   "what": f"Adjustment {a['entity_id']} / {a['account_code']} "
                           f"{_f(a.get('amount')):+,.0f}"
                           + (f" - {a['description']}" if not _blank(a.get("description"))
                              else "")})
    for r in sorted(facts.get("sampling_runs") or [], key=lambda r: int(r["run_id"])):
        ev.append({"at": r.get("run_at"), "who": r.get("run_by"),
                   "what": f"Sampling run #{r['run_id']} ({r.get('method')}): "
                           f"{_plural(int(_f(r.get('n_samples'))), 'sample')}"})
    for r in facts.get("review_log") or []:
        obj = r.get("object_key")
        if r.get("object_type") == "alert" and obj in alerts:
            obj = f"{alerts[obj]['alert_type']} ({obj})"
        was = "" if _blank(r.get("from_status")) else f"{r['from_status']} -> "
        what = f"{str(r.get('object_type') or '').capitalize()} {obj}: {was}{r.get('to_status')}"
        if not _blank(r.get("note")):
            what += f" - {r['note']}"
        ev.append({"at": r.get("changed_at"), "who": r.get("changed_by"), "what": what})
    # newest first; ties within a second: review decisions, then sampling runs,
    # adjustments, scoping runs and materiality versions
    ranked = sorted(((str(e["at"]), i, e) for i, e in enumerate(ev)
                     if not _blank(e["at"])), key=lambda x: (x[0], x[1]), reverse=True)
    ev = [e for _, _, e in ranked]
    for e in ev:
        e["who"] = e["who"] if not _blank(e["who"]) else "-"
        if len(e["what"]) > 140:
            e["what"] = e["what"][:137] + "..."
    return ev[:limit]


# ----------------------------------------------------------------- everything
def build_dashboard(facts: dict) -> dict[str, Any]:
    stages = workflow_stages(facts)
    alerts = facts.get("alerts") or []
    samples = facts.get("samples") or []
    cats = Counter(coverage_category(s) for s in samples)
    return {
        "engagement": facts.get("engagement"),
        "materiality": facts.get("materiality"),
        "stages": stages,
        "progress": overall_progress(stages),
        "open_items": open_items(facts, stages),
        "account_coverage": account_coverage(facts.get("accounts") or [],
                                             facts.get("transactions") or [], samples),
        "scope_coverage": scope_coverage(facts.get("components") or []),
        "alert_matrix": alert_matrix(alerts),
        "mus": mus_results(facts.get("mus_plans") or [], samples),
        "position": misstatement_position(facts),
        "activity": activity_feed(facts),
        "counts": {
            "samples": len(samples), "covered": cats[COVERED],
            "alerts": len(alerts),
            "alerts_closed": sum(a.get("review_status") in CLOSED_REVIEWS for a in alerts),
            "high_alerts_open": sum(a.get("severity") == "High"
                                    and a.get("review_status") not in CLOSED_REVIEWS
                                    for a in alerts),
        },
    }


def snapshot(dash: dict) -> dict[str, Any]:
    """One portfolio row: how far along an engagement is and what is open."""
    cur = next((s for s in dash["stages"] if s["status"] != DONE), None)
    c = dash["counts"]
    return {"progress": dash["progress"],
            "current_stage": cur["stage"] if cur else "Complete",
            "stage_status": cur["status"] if cur else DONE,
            "high_items": sum(i["priority"] == HIGH for i in dash["open_items"]),
            "open_items": len(dash["open_items"]),
            "testing": c["covered"] / c["samples"] if c["samples"] else 0.0,
            "alerts_open": c["alerts"] - c["alerts_closed"],
            "last_activity": dash["activity"][0]["at"] if dash["activity"] else None}
