"""
engines/analytics.py - Preliminary analytical review (P1, module 4)
==================================================================
Analytical procedures performed as risk-assessment procedures (CSA 1211 /
1313): comparisons with the prior period, ratios, structure, contributions
of each company and relationships that do not look right. The output is a
list of items for the auditor to explain and, where needed, link to a risk.
It is NOT a substantive analytical procedure: no expectation is developed
and no assurance is concluded.

Growth rates are only computed when the comparative amount is positive. A
zero or negative base gives no percentage (an "infinite" or sign-flipped
growth rate would mislead) - the item says why instead.
Thresholds are parameters (examples / firm policy), not standard requirements.
Pure functions over statement lines from engines.fs_mapping.
"""
from __future__ import annotations

from typing import Any

STAGES = ["风险评估阶段的分析程序", "实质性分析程序", "审计结束阶段的总体复核"]
DEFAULT = {"amount_threshold": None, "pct_threshold": 20.0, "pp_threshold": 5.0,
           "ar_vs_revenue_pp": 20.0}
EXPENSE_LINES = ["营业成本", "税金及附加", "销售费用", "管理费用", "研发费用", "财务费用"]
CURRENT_SECTIONS = {"流动资产": "current_assets", "流动负债": "current_liabilities"}


def pct_change(cur: float, prior: float | None) -> tuple[float | None, str | None]:
    """(percentage, note). No percentage when the base is missing, zero or negative."""
    if prior is None:
        return None, "无比较期间数据"
    if abs(prior) < 0.005:
        return None, "比较期间为零，不计算变动比例" + ("（新增项目）" if abs(cur) >= 0.005 else "")
    if prior < 0:
        return None, "比较期间为负数，变动比例无意义"
    return round((cur - prior) / prior * 100, 2), None


def _by_line(lines: list[dict]) -> dict[str, dict]:
    return {ln["line"]: ln for ln in lines or []}


def compare_lines(cur: list[dict], prior: list[dict] | None, params: dict | None = None
                  ) -> list[dict]:
    """
    cur: statement lines of this period. prior: statement lines of the prior
    period (prior-year TB) or None - then balance-sheet lines are compared
    with their opening balances and income-statement lines have no comparative.
    """
    p = {**DEFAULT, **(params or {})}
    pb = _by_line(prior) if prior is not None else None
    prior_has_is = prior is not None and has_pl(prior)
    out = []
    for ln in cur:
        if ln["line"].startswith("（"):
            continue
        if pb is not None and ln["statement"] == "IS" and not prior_has_is:
            base, basis = None, "上期科目余额表不含损益类数据"
        elif pb is not None:
            pr = pb.get(ln["line"])
            base = pr["amount"] if pr else 0.0
            basis = "上期科目余额表"
        elif ln["statement"] == "BS":
            base, basis = ln.get("opening_amount"), "期初余额（上期期末）"
        else:
            base, basis = None, "无上期数据"
        if base is None and abs(ln["amount"]) < 0.005:
            continue
        if base is not None and abs(base) < 0.005 and abs(ln["amount"]) < 0.005:
            continue
        pct, note = pct_change(ln["amount"], base)
        chg = round(ln["amount"] - base, 2) if base is not None else None
        out.append({"statement": ln["statement"], "section": ln.get("section"),
                    "line": ln["line"], "order": ln.get("order", 0), "current": ln["amount"],
                    "comparative": base, "change": chg, "change_pct": pct, "note": note,
                    "basis": basis, "significant": _significant(chg, pct, p)})
    if pb is not None:
        cur_names = {ln["line"] for ln in cur}
        for name, pr in pb.items():
            if pr["statement"] == "IS" and not prior_has_is:
                continue
            if name not in cur_names and abs(pr["amount"]) >= 0.005 and not name.startswith("（"):
                out.append({"statement": pr["statement"], "section": pr.get("section"),
                            "line": name, "order": pr.get("order", 0), "current": 0.0,
                            "comparative": pr["amount"], "change": -pr["amount"],
                            "change_pct": -100.0 if pr["amount"] > 0 else None,
                            "note": "本期无余额（项目消失）", "basis": "上期科目余额表",
                            "significant": _significant(-pr["amount"], -100.0, p)})
    out.sort(key=lambda r: (r["statement"] != "BS", r["order"]))
    return out


def has_pl(lines: list[dict]) -> bool:
    """Whether statement lines carry any income-statement amount (a prior-year
    TB exported after closing, or without P&L accounts, has none)."""
    return any(ln["statement"] == "IS" and abs(ln.get("amount") or 0) >= 0.005 for ln in lines)


def _significant(chg: float | None, pct: float | None, p: dict) -> bool:
    if chg is None:
        return False
    amt_thr = p.get("amount_threshold")
    big = abs(chg) >= amt_thr if amt_thr else True
    if pct is None:
        return big and bool(amt_thr)
    return big and abs(pct) >= float(p["pct_threshold"])


def ratios(lines: list[dict], totals: dict) -> dict[str, float | None]:
    """Ratios from one period's statement lines (averages use the lines' opening)."""
    by = _by_line(lines)

    def amt(name, field="amount"):
        ln = by.get(name)
        return float(ln.get(field) or 0.0) if ln else 0.0

    def section(sec, field="amount"):
        return sum(float(ln.get(field) or 0.0) for ln in lines if ln.get("section") == sec)

    rev = totals.get("营业收入") or 0.0
    cost = amt("营业成本")
    r: dict[str, float | None] = {}
    r["毛利率%"] = round((rev - cost) / rev * 100, 2) if rev > 0 else None
    r["净利率%"] = round(totals.get("净利润", 0.0) / rev * 100, 2) if rev > 0 else None
    assets = totals.get("资产总计") or 0.0
    r["资产负债率%"] = round(totals.get("负债合计", 0.0) / assets * 100, 2) if assets > 0 else None
    cl = section("流动负债")
    r["流动比率"] = round(section("流动资产") / cl, 2) if cl > 0 else None
    ar_avg = (amt("应收账款") + amt("应收账款", "opening_amount")) / 2
    r["应收账款周转天数"] = round(ar_avg / rev * 365, 1) if rev > 0 else None
    inv_avg = (amt("存货") + amt("存货", "opening_amount")) / 2
    r["存货周转天数"] = round(inv_avg / cost * 365, 1) if cost > 0 else None
    for name in ("销售费用", "管理费用", "研发费用", "财务费用"):
        r[f"{name}率%"] = round(amt(name) / rev * 100, 2) if rev > 0 else None
    return r


def structure(lines: list[dict]) -> dict[str, list[dict]]:
    """Shares within cost and expense, and of assets by section."""
    by = _by_line(lines)
    exp = [(n, float(by[n]["amount"])) for n in EXPENSE_LINES if n in by]
    tot = sum(v for _, v in exp)
    assets = [ln for ln in lines if ln["statement"] == "BS" and ln.get("category") == "Asset"
              and not ln["line"].startswith("（")]
    ta = sum(ln["amount"] for ln in assets)
    return {
        "成本费用结构": [{"item": n, "amount": v, "share%": round(v / tot * 100, 2) if tot else None}
                   for n, v in exp],
        "资产结构": sorted([{"item": ln["line"], "amount": ln["amount"],
                         "share%": round(ln["amount"] / ta * 100, 2) if ta else None}
                        for ln in assets if abs(ln["amount"]) >= 0.005],
                       key=lambda x: -abs(x["amount"])),
    }


def contributions(per_entity: dict[str, dict]) -> list[dict]:
    """per_entity: {entity: statement totals}. Revenue, assets and PBT shares."""
    keys = [("营业收入", "收入"), ("资产总计", "资产"), ("利润总额", "利润总额")]
    tot = {k: sum(t.get(k, 0.0) for t in per_entity.values()) for k, _ in keys}
    out = []
    for e, t in per_entity.items():
        row: dict[str, Any] = {"entity": e}
        for k, label in keys:
            row[label] = t.get(k, 0.0)
            row[f"{label}占比%"] = (round(t.get(k, 0.0) / tot[k] * 100, 2)
                                  if tot[k] > 0 else None)
        out.append(row)
    return out


def relationships(cur_tot: dict, prior_tot: dict | None, cur_r: dict, prior_r: dict | None,
                  comp: list[dict], params: dict | None = None) -> list[dict]:
    """Relationships between figures that do not move as expected."""
    p = {**DEFAULT, **(params or {})}
    out = []
    by = {r["line"]: r for r in comp}

    def g(name):
        r = by.get(name)
        return r["change_pct"] if r else None

    rev_g, ar_g, inv_g, cost_g = g("营业收入"), g("应收账款"), g("存货"), g("营业成本")
    if rev_g is not None and ar_g is not None and ar_g - rev_g >= p["ar_vs_revenue_pp"]:
        out.append({"key": "AR_vs_REV", "item": "应收账款增长快于收入",
                    "detail": f"应收账款 {ar_g:+.1f}%，营业收入 {rev_g:+.1f}%"})
    if rev_g is not None and cost_g is not None and rev_g * cost_g < 0:
        out.append({"key": "REV_vs_COST", "item": "收入与成本反向变动",
                    "detail": f"营业收入 {rev_g:+.1f}%，营业成本 {cost_g:+.1f}%"})
    if inv_g is not None and rev_g is not None and inv_g >= p["pct_threshold"] and rev_g <= 0:
        out.append({"key": "INV_vs_REV", "item": "存货增长而收入未增长",
                    "detail": f"存货 {inv_g:+.1f}%，营业收入 {rev_g:+.1f}%"})
    if prior_r:
        for k in ("毛利率%", "净利率%", "销售费用率%", "管理费用率%", "研发费用率%"):
            a, b = cur_r.get(k), prior_r.get(k)
            if a is not None and b is not None and abs(a - b) >= p["pp_threshold"]:
                out.append({"key": f"PP_{k}", "item": f"{k.rstrip('%')}变动",
                            "detail": f"{b:.2f}% → {a:.2f}%（{a - b:+.2f} 个百分点）"})
    np_ = cur_tot.get("净利润", 0.0)
    if np_ > 0 and cur_r.get("应收账款周转天数") and prior_r and prior_r.get("应收账款周转天数") \
            and cur_r["应收账款周转天数"] - prior_r["应收账款周转天数"] >= 30:
        out.append({"key": "AR_DAYS", "item": "应收账款周转天数明显增加",
                    "detail": f"{prior_r['应收账款周转天数']:.0f} → {cur_r['应收账款周转天数']:.0f} 天"})
    return out


def opposite_balances(lines: list[dict], reclass: list[dict]) -> list[dict]:
    out = [{"line": r["from_line"], "detail": f"{r['account']} 反向余额 {r['amount']:,.2f}，"
                                               f"系统重分类至 {r['to_line']}"} for r in reclass]
    for ln in lines:
        if ln["statement"] == "BS" and ln["amount"] < -0.005 and not ln["line"].startswith(
                ("（", "减：")) and ln["line"] not in ("未分配利润", "其他综合收益"):
            out.append({"line": ln["line"], "detail": f"报表项目为负数 {ln['amount']:,.2f}"})
    return out


def account_changes(cur_tb: list[dict], prior_tb: list[dict] | None) -> list[dict]:
    """First-level accounts that are new this year or have disappeared."""
    if prior_tb is None:
        return []

    def live(tb):
        return {ln["account_code"]: ln.get("account_name") for ln in tb
                if not ln.get("parent_code") and not ln.get("auxiliary")
                and (abs(float(ln.get("closing_net") or 0)) >= 0.005
                     or abs(float(ln.get("period_debit") or 0)) >= 0.005
                     or abs(float(ln.get("period_credit") or 0)) >= 0.005)}
    a, b = live(prior_tb), live(cur_tb)
    if not any(k[:1] in "56" for k in a):            # prior TB without P&L accounts
        b = {k: v for k, v in b.items() if k[:1] not in "56"}
    return ([{"account_code": k, "account_name": v, "change": "本期新增"}
             for k, v in sorted(b.items()) if k not in a] +
            [{"account_code": k, "account_name": v, "change": "本期消失"}
             for k, v in sorted(a.items()) if k not in b])


def analyse(cur: dict, prior: dict | None, params: dict | None = None,
            cur_tb: list[dict] | None = None, prior_tb: list[dict] | None = None) -> dict:
    """cur / prior: fs_mapping.build_statements output (prior may be None)."""
    comp = compare_lines(cur["lines"], prior["lines"] if prior else None, params)
    cr = ratios(cur["lines"], cur["totals"])
    pr = ratios(prior["lines"], prior["totals"]) if prior and has_pl(prior["lines"]) else None
    return {
        "comparisons": comp, "ratios": cr, "prior_ratios": pr,
        "structure": structure(cur["lines"]),
        "relationships": relationships(cur["totals"], prior["totals"] if prior else None,
                                       cr, pr, comp, params),
        "opposite": opposite_balances(cur["lines"], cur.get("reclass") or []),
        "account_changes": account_changes(cur_tb or [], prior_tb),
        "insufficient": [{"item": "经营活动现金流量与净利润关系",
                          "detail": "需要现金流量表或货币资金收支明细，科目余额表不足以计算"}]
                        + ([] if prior and has_pl(prior["lines"]) else
                           [{"item": "利润表项目同比",
                             "detail": "未导入上期科目余额表" if not prior else
                             "上期科目余额表不含损益类数据（可导入上期利润表或结账前余额表）"}]),
        "stage": STAGES[0],
    }
