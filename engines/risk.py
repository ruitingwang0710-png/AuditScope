"""
engines/risk.py - Risk identification prompts and risk register rules (P1, module 6)
===================================================================================
CSA 1211 asks the auditor to identify and assess the risks of material
misstatement at the financial-statement level and the assertion level; CSA
1141 adds two fraud matters that are handled separately here:

  * revenue recognition is presumed to carry a fraud risk; if the auditor
    concludes the presumption does not apply, the reasons must be recorded;
  * management override of controls is a risk in every audit.

This module only PROMPTS: it reads analytics results and balances and lists
matters worth considering, each with the statement line and assertions it
may affect. It never rates a risk and never completes the assessment - the
auditor decides whether a prompt becomes a risk, and how it is assessed.
Thresholds are parameters (examples). Pure functions.
"""
from __future__ import annotations

TRANSACTION_ASSERTIONS = ["发生", "完整性", "准确性", "截止", "分类", "列报"]
BALANCE_ASSERTIONS = ["存在", "权利和义务", "完整性", "准确性、计价和分摊", "分类", "列报"]
ASSERTIONS_EN = {"发生": "Occurrence", "完整性": "Completeness", "准确性": "Accuracy",
                 "截止": "Cut-off", "分类": "Classification", "列报": "Presentation",
                 "存在": "Existence", "权利和义务": "Rights and obligations",
                 "准确性、计价和分摊": "Accuracy, valuation and allocation"}
LEVELS = ["财务报表层次", "认定层次"]
RATINGS = ["低", "中", "高"]
CONTROL_RISK = ["未评估（不拟依赖控制）", "低（拟依赖控制，需控制测试）", "中", "高"]
UNDERSTANDING_TOPICS = ["行业状况、法律环境与监管环境", "被审计单位的性质及业务模式", "组织结构及治理",
                        "适用的财务报告编制基础及会计政策", "内部控制体系", "信息系统及信息技术环境",
                        "目标、战略及经营风险", "财务业绩的衡量和评价"]
REVENUE_FRAUD = "收入确认舞弊风险（第1141号假定）"
OVERRIDE = "管理层凌驾于控制之上的风险（第1141号）"
DEFAULT = {"growth_pct": 20.0, "margin_pp": 5.0, "large_share_of_assets": 10.0}


def _p(key, entity, line, assertions, title, detail, source, fraud=False):
    return {"key": f"{key}|{entity or '集团'}", "entity": entity, "fs_line": line,
            "assertions": assertions, "title": title, "detail": detail, "source": source,
            "fraud": fraud}


def prompts(entity: str | None, analysis: dict, st: dict, pm: float | None,
            params: dict | None = None, je_counts: dict | None = None,
            aging: dict | None = None, ic_lines: int = 0) -> list[dict]:
    """
    entity: company name (None = group); analysis: engines.analytics.analyse;
    st: statements; pm: overall materiality (None if not yet set);
    je_counts: {rule: n} from journal-entry testing; aging: {"over_1y_share": %}.
    """
    p = {**DEFAULT, **(params or {})}
    out = []
    comp = {r["line"]: r for r in analysis["comparisons"]}
    lines = {ln["line"]: ln for ln in st["lines"]}
    tot = st["totals"]
    assets = tot.get("资产总计") or 0.0

    def amt(n):
        return float(lines[n]["amount"]) if n in lines else 0.0

    def big(n):
        a = amt(n)
        return a > 0 and ((pm and a >= pm) or (assets and a / assets * 100 >=
                                                p["large_share_of_assets"]))

    def grow(n):
        r = comp.get(n)
        return r["change_pct"] if r and r["change_pct"] is not None else None

    g = grow("营业收入")
    if g is not None and g >= p["growth_pct"]:
        out.append(_p("REV_GROWTH", entity, "营业收入", ["发生", "截止", "准确性"], "收入异常增长",
                      f"营业收入同比 {g:+.1f}%", "初步分析程序"))
    cr, pr = analysis.get("ratios") or {}, analysis.get("prior_ratios") or {}
    if cr.get("毛利率%") is not None and pr.get("毛利率%") is not None and \
            abs(cr["毛利率%"] - pr["毛利率%"]) >= p["margin_pp"]:
        out.append(_p("GM", entity, "营业成本", ["准确性", "截止", "分类"], "毛利率异常波动",
                      f"毛利率 {pr['毛利率%']:.2f}% → {cr['毛利率%']:.2f}%", "初步分析程序"))
    if big("应收账款"):
        out.append(_p("AR", entity, "应收账款", ["存在", "准确性、计价和分摊"], "大额应收账款",
                      f"应收账款 {amt('应收账款'):,.0f}，占资产 {amt('应收账款') / assets * 100:.1f}%"
                      if assets else f"应收账款 {amt('应收账款'):,.0f}", "科目余额"))
    if aging and aging.get("over_1y_share") is not None and aging["over_1y_share"] >= 10:
        out.append(_p("AR_AGING", entity, "应收账款", ["准确性、计价和分摊"], "应收账款账龄较长",
                      f"一年以上占 {aging['over_1y_share']:.1f}%", "应收账款账龄分析"))
    if big("其他应收款"):
        out.append(_p("OTHER_AR", entity, "其他应收款", ["存在", "准确性、计价和分摊", "列报"],
                      "大额其他应收款", f"其他应收款 {amt('其他应收款'):,.0f}，关注资金占用及关联方",
                      "科目余额"))
    gi = grow("存货")
    if gi is not None and gi >= p["growth_pct"]:
        out.append(_p("INV", entity, "存货", ["存在", "准确性、计价和分摊"], "存货异常增长",
                      f"存货 {gi:+.1f}%", "初步分析程序"))
    if ic_lines:
        out.append(_p("RP", entity, "其他应收款", ["完整性", "列报"], "关联方及集团内部资金往来",
                      f"识别到 {ic_lines} 笔集团内部往来余额", "余额表辅助核算"))
    gr = grow("研发费用")
    if gr is not None and abs(gr) >= p["growth_pct"]:
        out.append(_p("RD", entity, "研发费用", ["发生", "分类", "准确性"], "研发费用异常波动",
                      f"研发费用 {gr:+.1f}%（会计确认与税务加计扣除、高新技术企业认定分别考虑）",
                      "初步分析程序"))
    for n in ("其他收益", "递延收益", "营业外收入"):
        gg = grow(n)
        if gg is not None and gg >= p["growth_pct"] and amt(n):
            out.append(_p("GRANT", entity, n, ["发生", "分类", "列报"], "政府补助异常增长",
                          f"{n} {gg:+.1f}%", "初步分析程序"))
    if amt("商誉") > 0:
        out.append(_p("GW", entity, "商誉", ["准确性、计价和分摊"], "商誉减值风险",
                      f"商誉 {amt('商誉'):,.0f}", "科目余额"))
    if je_counts and je_counts.get("JE-01"):
        out.append(_p("JE_PE", entity, None, ["截止", "发生"], "大额期末调整分录",
                      f"{je_counts['JE-01']} 笔期末大额分录（序时账分录测试）", "序时账分录测试",
                      fraud=True))
    est = [n for n in ("应收账款", "存货", "预计负债", "递延所得税资产", "商誉")
           if n in lines and any(k in " ".join(lines[n].get("accounts") or []) for k in
                                 ("坏账", "跌价", "预计", "递延", "减值", "商誉"))]
    if est or amt("预计负债"):
        out.append(_p("EST", entity, est[0] if est else "预计负债", ["准确性、计价和分摊"],
                      "重大会计估计", "涉及：" + "、".join(est or ["预计负债"])
                      + "（第1321号）", "科目余额"))
    gc = []
    if tot.get("净利润", 0) < 0:
        gc.append(f"净亏损 {tot['净利润']:,.0f}")
    if (cr.get("流动比率") or 9) < 1:
        gc.append(f"流动比率 {cr['流动比率']:.2f}")
    if tot.get("所有者权益合计", 0) < 0:
        gc.append("净资产为负")
    if gc:
        out.append(_p("GC", entity, None, [], "持续经营风险迹象", "；".join(gc) + "（第1324号）",
                      "科目余额"))
    return out


def presumption_issues(records: list[dict]) -> list[str]:
    """
    records: risks with kind REVENUE_FRAUD / OVERRIDE. Returns what is still
    missing: the override risk must exist; the revenue presumption must be
    either recorded as a risk or rebutted with reasons.
    """
    out = []
    kinds = {r.get("kind"): r for r in records}
    if OVERRIDE not in kinds:
        out.append("尚未记录管理层凌驾于控制之上的风险（每项审计业务均需考虑）")
    rev = kinds.get(REVENUE_FRAUD)
    if rev is None:
        out.append("尚未就收入确认舞弊风险假定作出记录")
    elif rev.get("rebutted") and not (rev.get("rebuttal_reason") or "").strip():
        out.append("收入确认舞弊风险假定被认为不适用，但未记录判断依据")
    return out


def validate_risk(r: dict) -> list[str]:
    """Fields the register needs before a risk can be saved."""
    errs = []
    if not (r.get("title") or "").strip():
        errs.append("请填写风险描述")
    if r.get("level") == "认定层次":
        if not r.get("fs_line") and not r.get("account_code"):
            errs.append("认定层次风险需关联报表项目或科目")
        if not r.get("assertions"):
            errs.append("认定层次风险需选择相关认定")
    if r.get("is_significant") and not (r.get("significance_reason") or "").strip():
        errs.append("特别风险需记录判断理由")
    return errs


def component_risk(risks: list[dict]) -> str | None:
    """Highest assessed inherent risk of a component's risks: 'High'/'Medium'/'Low'."""
    order = {"低": 1, "中": 2, "高": 3}
    vals = [order.get(r.get("inherent_risk"), 0) + (3 if r.get("is_significant") else 0)
            for r in risks if r.get("status") != "已关闭"]
    if not vals:
        return None
    m = max(vals)
    return "High" if m >= 3 else "Medium" if m == 2 else "Low"
