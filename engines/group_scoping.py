"""
engines/group_scoping.py - Group audit scope under current CSA 1401 (P1, module 7)
=================================================================================
Current CSA 1401 (2019 content, re-issued with 财会〔2022〕36号) works with
"significant components": a component that is individually of financial
significance to the group, or that, due to its specific nature or
circumstances, is likely to include significant risks of material
misstatement of the group financial statements. Those are two different
judgements and are recorded separately here.

The type of work follows the standard's structure:
  * financially significant component -> audit of its financial information
    using component materiality;
  * significant because of significant risks -> an audit, an audit of the
    account balances / transactions / disclosures related to those risks, or
    specified audit procedures on those risks;
  * other components -> analytical procedures at group level;
  * if that does not give sufficient appropriate evidence -> further work on
    selected other components.

The system computes shares and coverage and SUGGESTS; the group engagement
team decides and records why. The % used to point at financial significance
is a user parameter (an example of firm policy, not a rule of CSA 1401), and
coverage is an indicator, never the deciding factor. The 2024 exposure draft
(component performance materiality, aggregation risk) is not applied.
Pure functions.
"""
from __future__ import annotations

WORK_TYPES = [
    "对组成部分财务信息执行审计（使用组成部分重要性）",
    "对与特别风险相关的特定交易、账户余额或披露执行审计",
    "针对特别风险实施特定审计程序",
    "在集团层面实施分析程序",
    "为获取充分、适当的审计证据而追加的工作（审计 / 审阅 / 特定程序）",
]
WORK_TYPES_EN = ["Audit of the component's financial information (component materiality)",
                 "Audit of specific transactions / balances / disclosures (significant risks)",
                 "Specified audit procedures on the significant risks",
                 "Analytical procedures at group level",
                 "Further work to obtain sufficient appropriate evidence"]
SIGNIFICANCE = ["重要组成部分（财务重大性）", "重要组成部分（特别风险）",
                "重要组成部分（财务重大性及特别风险）", "非重要组成部分"]
MEASURES = {"营业收入": "收入", "资产总计": "资产", "利润总额": "利润总额",
            "营业成本及期间费用": "费用"}
DEFAULT = {"fin_sig_pct": 15.0, "measures": ["营业收入", "资产总计", "利润总额"]}
FULL, SPECIFIC, PROCS, ANALYTICAL, FURTHER = WORK_TYPES


def shares(comp_tot: dict, group_tot: dict, all_tots: list[dict]) -> dict[str, float | None]:
    """Share of each measure. PBT uses the sum of absolute values (losses do not net)."""
    out = {}
    for k in MEASURES:
        if k == "利润总额":
            base = sum(abs(t.get(k, 0.0)) for t in all_tots)
            out[k] = round(abs(comp_tot.get(k, 0.0)) / base * 100, 2) if base else None
        else:
            base = group_tot.get(k, 0.0)
            out[k] = round(comp_tot.get(k, 0.0) / base * 100, 2) if base > 0 else None
    return out


def financial_pointer(sh: dict, params: dict | None = None) -> tuple[bool, str]:
    """Does any chosen measure reach the user's example threshold? (a pointer only)"""
    p = {**DEFAULT, **(params or {})}
    hits = [f"{MEASURES[m]}占 {sh[m]:.1f}%" for m in p["measures"]
            if sh.get(m) is not None and sh[m] >= p["fin_sig_pct"]]
    if hits:
        return True, "、".join(hits) + f"（≥ 示例参数 {p['fin_sig_pct']:.0f}%）"
    return False, f"各项占比均低于示例参数 {p['fin_sig_pct']:.0f}%"


def classify(fin_sig: bool | None, risk_sig: bool | None) -> str | None:
    if fin_sig is None and risk_sig is None:
        return None
    if fin_sig and risk_sig:
        return SIGNIFICANCE[2]
    if fin_sig:
        return SIGNIFICANCE[0]
    if risk_sig:
        return SIGNIFICANCE[1]
    return SIGNIFICANCE[3]


def suggest_work(fin_sig: bool, risk_sig: bool) -> list[str]:
    """Work types the standard's structure points to (the team chooses)."""
    if fin_sig:
        return [FULL]
    if risk_sig:
        return [FULL, SPECIFIC, PROCS]
    return [ANALYTICAL, FURTHER]


def validate(decision: dict, group_pm: float | None) -> list[str]:
    errs = []
    if decision.get("financial_significance") is None or decision.get("risk_significance") is None:
        errs.append("请分别判断财务重大性和特别风险")
    if not decision.get("work_type"):
        errs.append("请选择工作类型")
    if not (decision.get("rationale") or "").strip():
        errs.append("请记录判断理由")
    if decision.get("work_type") in (SPECIFIC, PROCS) and not (
            decision.get("specific_scope") or "").strip():
        errs.append("请写明针对的交易、账户余额、披露或特定程序")
    cm = decision.get("component_materiality")
    if decision.get("work_type") == FULL and not cm:
        errs.append("对组成部分财务信息执行审计时需确定组成部分重要性")
    if cm and group_pm and float(cm) >= float(group_pm):
        errs.append(f"组成部分重要性 {float(cm):,.0f} 应低于集团财务报表整体的重要性 "
                    f"{float(group_pm):,.0f}（以将未更正和未发现错报汇总超过整体重要性的可能性"
                    "降至适当低水平）")
    if decision.get("work_type") == FULL and decision.get("risk_significance") and not \
            decision.get("financial_significance") and not (decision.get("rationale") or ""):
        errs.append("请说明选择对整体财务信息执行审计的原因")
    return errs


def coverage(rows: list[dict], group_tot: dict) -> dict:
    """
    rows: [{"component", "work_type", "totals"}]. Share of revenue / assets /
    PBT (absolute) and expenses covered by each work type. Indicator only.
    """
    out: dict[str, dict] = {}
    for m, label in MEASURES.items():
        if m == "利润总额":
            base = sum(abs(r["totals"].get(m, 0.0)) for r in rows)
        else:
            base = group_tot.get(m, 0.0)
        by: dict[str, float] = {}
        for r in rows:
            wt = r.get("work_type") or "尚未确定"
            v = abs(r["totals"].get(m, 0.0)) if m == "利润总额" else r["totals"].get(m, 0.0)
            by[wt] = by.get(wt, 0.0) + v
        out[label] = {wt: (round(v / base * 100, 2) if base else None) for wt, v in by.items()}
    return out


def uncovered_lines(rows: list[dict], line_amounts: dict[str, dict[str, float]],
                    pm: float | None) -> list[dict]:
    """
    Statement lines whose amount sits mostly in components with group-level
    analytics only. line_amounts: {component: {line: amount}}.
    """
    detailed = {r["component"] for r in rows if r.get("work_type") in (FULL, SPECIFIC, PROCS,
                                                                         FURTHER)}
    tot: dict[str, float] = {}
    out_amt: dict[str, float] = {}
    for comp, lines in line_amounts.items():
        for line, a in lines.items():
            tot[line] = tot.get(line, 0.0) + abs(a)
            if comp not in detailed:
                out_amt[line] = out_amt.get(line, 0.0) + abs(a)
    res = []
    for line, a in sorted(out_amt.items(), key=lambda kv: -kv[1]):
        if pm and a < pm:
            continue
        if a > 0:
            res.append({"line": line, "not_in_detailed_scope": round(a, 2),
                        "share%": round(a / tot[line] * 100, 2) if tot[line] else None})
    return res


def reassessment(decided_at: str | None, events: list[tuple[str, str]]) -> list[str]:
    """events: [(timestamp, description)] after which the decision should be revisited."""
    if not decided_at:
        return []
    return [desc for ts, desc in sorted(events) if ts and ts > decided_at]
