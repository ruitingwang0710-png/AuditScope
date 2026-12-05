"""
engines/misstatements.py - Misstatements: effects, summaries, adjusted TB (P1, module 12)
=======================================================================================
CSA 1251: accumulate misstatements identified during the audit (other than
clearly trivial ones), communicate them, and evaluate uncorrected
misstatements individually and in aggregate, considering their size AND
nature and the circumstances of their occurrence.

Each misstatement is an entry (debit / credit lines on client accounts) or,
for presentation and disclosure misstatements, a described amount. This
module computes the effects and the summaries; it never decides that a
misstatement is or is not material - it shows the figures and the warnings
(for instance when positive and negative items offset each other).
The client's trial balance is never changed: the adjusted TB is a separate
view (client figures + corrected adjustments; uncorrected ones shown apart).
Pure functions.
"""
from __future__ import annotations

from collections import defaultdict

TYPES = ["事实错报", "判断错报", "推断错报"]
TYPES_EN = {"事实错报": "Factual", "判断错报": "Judgemental", "推断错报": "Projected"}
KINDS = ["审计调整分录", "审计重分类分录", "列报及披露错报"]
KINDS_EN = {"审计调整分录": "Adjusting entry", "审计重分类分录": "Reclassification entry",
            "列报及披露错报": "Presentation / disclosure"}
STATUSES = ["未更正", "客户已同意更正", "已更正"]
STATUSES_EN = {"未更正": "Uncorrected", "客户已同意更正": "Agreed, not yet booked",
               "已更正": "Corrected"}
CORRECTED = {"已更正"}
TOL = 0.01


def validate(m: dict, lines: list[dict]) -> list[str]:
    errs = []
    if not (m.get("description") or "").strip():
        errs.append("请填写错报描述")
    if m.get("kind") != "列报及披露错报":
        if not lines:
            errs.append("调整分录和重分类分录需要借贷分录行")
        d = sum(float(x.get("debit") or 0) for x in lines)
        c = sum(float(x.get("credit") or 0) for x in lines)
        if lines and abs(d - c) > TOL:
            errs.append(f"分录借贷不平衡：借 {d:,.2f}，贷 {c:,.2f}")
        if any(not x.get("fs_line") for x in lines):
            errs.append("每行分录需对应报表项目")
    elif not m.get("amount"):
        errs.append("列报及披露错报请填写涉及金额")
    return errs


def effects(m: dict, lines: list[dict], category_of: dict[str, str]) -> dict:
    """
    Effects of one misstatement. category_of: {statement line: Asset /
    Liability / Equity / Income / Expense}. pl = effect on profit before tax
    (credit to income or expense lines raises profit).
    """
    pl = assets = liab = equity = tax_lines = 0.0
    by_line: dict[str, float] = defaultdict(float)
    for x in lines:
        d, c = float(x.get("debit") or 0), float(x.get("credit") or 0)
        cat = category_of.get(x.get("fs_line") or "", "")
        by_line[x.get("fs_line") or "（未指定）"] += d - c
        if x.get("fs_line") == "所得税费用":
            tax_lines += d - c
        elif cat in ("Income", "Expense", "Revenue", "Cost"):
            pl += c - d
        elif cat == "Asset":
            assets += d - c
        elif cat == "Liability":
            liab += c - d
        elif cat == "Equity":
            equity += c - d
    tax = float(m.get("tax_effect") or 0.0) or tax_lines
    return {"pl_before_tax": round(pl, 2), "tax_effect": round(tax, 2),
            "pl_after_tax": round(pl - tax, 2), "assets": round(assets, 2),
            "liabilities": round(liab, 2), "equity": round(equity, 2),
            "by_line": {k: round(v, 2) for k, v in by_line.items()},
            "size": round(abs(pl) if abs(pl) > TOL else
                          max(abs(assets), abs(liab), float(m.get("amount") or 0)), 2)}


def summary(items: list[dict], pm: float | None, te: float | None, sad: float | None) -> dict:
    """
    items: misstatements each with "status", "effects", "kind", "type",
    "qualitative" (bool), "prior_year" (bool). Evaluates uncorrected ones.
    """
    unc = [i for i in items if i.get("status") not in CORRECTED]
    dis = [i for i in unc if i.get("kind") == "列报及披露错报"]
    ent = [i for i in unc if i.get("kind") != "列报及披露错报"]
    net = round(sum(i["effects"]["pl_before_tax"] for i in ent), 2)
    gross = round(sum(abs(i["effects"]["pl_before_tax"]) for i in ent), 2)
    bs_gross = round(sum(i["effects"]["size"] for i in ent if abs(i["effects"]["pl_before_tax"])
                         <= TOL), 2)
    warnings = []
    if pm:
        if abs(net) >= pm:
            warnings.append(f"未更正错报对利润总额的汇总影响 {net:,.2f} 达到或超过整体重要性 {pm:,.2f}")
        elif gross >= pm:
            warnings.append(f"正负错报相互抵销后的净额 {net:,.2f} 低于重要性，但绝对值合计 {gross:,.2f} "
                            f"超过整体重要性：需逐项并结合性质评价，不能仅看净额")
        big = [i for i in ent if i["effects"]["size"] >= pm]
        if big:
            warnings.append("单项达到或超过整体重要性：" + "、".join(i["mis_no"] for i in big))
    if dis:
        warnings.append("未更正的列报及披露错报需结合性质单独评价（金额不能与利润影响相加）："
                        + "、".join(i["mis_no"] for i in dis))
    if te and abs(net) >= te and not (pm and abs(net) >= pm):
        warnings.append(f"汇总影响 {net:,.2f} 已超过实际执行的重要性 {te:,.2f}，考虑是否需要修改审计计划")
    q = [i["mis_no"] for i in unc if i.get("qualitative")]
    if q:
        warnings.append("性质上可能重大（金额以外的因素）：" + "、".join(q))
    trivial = [i["mis_no"] for i in items if sad and i["effects"]["size"] < sad]
    by_line: dict[str, float] = defaultdict(float)
    for i in ent:
        for line, v in i["effects"]["by_line"].items():
            by_line[line] += v
    by_comp: dict[str, dict] = defaultdict(lambda: {"n": 0, "pl": 0.0, "gross": 0.0})
    for i in ent:
        k = i.get("component") or i.get("entity") or "（集团层面）"
        by_comp[k]["n"] += 1
        by_comp[k]["pl"] += i["effects"]["pl_before_tax"]
        by_comp[k]["gross"] += abs(i["effects"]["pl_before_tax"])
    return {"uncorrected": len(unc), "corrected": len(items) - len(unc),
            "disclosure": [i["mis_no"] for i in dis],
            "net_pl": net, "gross_pl": gross, "balance_sheet_only": bs_gross,
            "prior_year": [i["mis_no"] for i in unc if i.get("prior_year")],
            "warnings": warnings, "below_sad": trivial,
            "by_line": {k: round(v, 2) for k, v in by_line.items() if abs(v) > TOL},
            "by_component": {k: {kk: round(vv, 2) if isinstance(vv, float) else vv
                                 for kk, vv in v.items()} for k, v in by_comp.items()},
            "note": "明显微小错报临界值以下的错报可不累积，但不等同于所有不重大的错报；"
                    "重大性评价由审计人员结合金额和性质作出"}


def adjusted_tb(tb_lines: list[dict], items: list[dict]) -> list[dict]:
    """
    Client TB (first-level and sub-accounts as received) with adjustment columns:
    corrected adjustments are applied in "adjusted"; uncorrected ones are shown
    in their own column and not applied. An adjustment on a sub-account is
    also carried to its parent rows. Lines carry account_code / parent_code.
    """
    parent_of = {str(ln["account_code"]): str(ln.get("parent_code")) for ln in tb_lines
                 if ln.get("parent_code") and not ln.get("auxiliary")}
    corr: dict[str, float] = defaultdict(float)
    unc: dict[str, float] = defaultdict(float)
    for i in items:
        target = corr if i.get("status") in CORRECTED else unc
        for x in i.get("lines") or []:
            amt = float(x.get("debit") or 0) - float(x.get("credit") or 0)
            code, seen = str(x.get("account_code")), set()
            while code and code not in seen:          # the account and every parent row
                seen.add(code)
                target[code] += amt
                code = parent_of.get(code)
    out = []
    codes = set()
    for ln in tb_lines:
        if ln.get("auxiliary"):
            continue
        code = str(ln["account_code"])
        codes.add(code)
        client = float(ln.get("closing_net") or 0.0)
        a, u = corr.get(code, 0.0), unc.get(code, 0.0)
        out.append({"account_code": code, "account_name": ln.get("account_name"),
                    "level": "一级" if not ln.get("parent_code") else "明细",
                    "client": round(client, 2), "corrected_adj": round(a, 2),
                    "adjusted": round(client + a, 2), "uncorrected": round(u, 2)})
    for code in sorted((set(corr) | set(unc)) - codes):
        out.append({"account_code": code, "account_name": "（余额表中没有该科目）", "level": "一级",
                    "client": 0.0, "corrected_adj": round(corr.get(code, 0.0), 2),
                    "adjusted": round(corr.get(code, 0.0), 2),
                    "uncorrected": round(unc.get(code, 0.0), 2)})
    return out
