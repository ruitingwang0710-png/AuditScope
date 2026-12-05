"""
engines/tb_checks.py - Trial-balance validation checks (P0)
==========================================================
Technical and reconciliation checks on one standardised trial balance (and
its prior-year counterpart when there is one). Every result says what was
compared and how:

  status      Passed | Failed | Warning | Not Applicable | Insufficient Data
  method      the calculation, in words
  expected / actual / difference, the account and source row where relevant

A client's "科目余额表" is not always a complete general ledger (some list
only the accounts asked for), so the balance checks are Not Applicable when
the user says the file is partial, and only a Warning when that is unknown.
Passing a check means the figures reconcile as stated - not that they are
true, complete or free from misstatement. Pure functions.
"""
from __future__ import annotations

import unicodedata
from typing import Any

from .account_tree import rollup_check, top_level

PASSED, FAILED, WARNING, NA, INSUFFICIENT = ("Passed", "Failed", "Warning",
                                             "Not Applicable", "Insufficient Data")
STATUSES = [PASSED, FAILED, WARNING, NA, INSUFFICIENT]
TOL = 0.01

CHECKS = {
    "TB-01": "期初借贷平衡", "TB-02": "期末借贷平衡", "TB-03": "本期发生额借贷平衡",
    "TB-04": "期初余额 + 本期发生额 = 期末余额", "TB-05": "上期期末余额 = 本期期初余额",
    "TB-06": "上下级科目汇总勾稽", "TB-07": "科目重复检查", "TB-08": "文件重复导入检查",
    "TB-09": "数据缺失检查", "TB-10": "金额单位检查", "TB-11": "币种一致性检查",
    "TB-12": "会计期间检查", "TB-13": "法律实体检查", "TB-14": "科目层级识别",
}
CHECKS_EN = {
    "TB-01": "Opening debits = credits", "TB-02": "Closing debits = credits",
    "TB-03": "Period movements: debits = credits",
    "TB-04": "Opening + movements = closing", "TB-05": "Prior-year closing = opening",
    "TB-06": "Parent = sum of sub-accounts", "TB-07": "Duplicate accounts",
    "TB-08": "File imported before", "TB-09": "Missing data", "TB-10": "Amount unit",
    "TB-11": "Currency", "TB-12": "Accounting period", "TB-13": "Legal entity",
    "TB-14": "Account hierarchy",
}


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _r(check, status, method, **kw) -> dict:
    return {"check_id": check, "check_name": CHECKS[check], "status": status,
            "method": method, "account_code": kw.get("account_code"),
            "field": kw.get("field"), "expected": kw.get("expected"),
            "actual": kw.get("actual"), "difference": kw.get("difference"),
            "source_row": kw.get("source_row"), "cause": kw.get("cause")}


def _balance(check, lines, dr, cr, complete, label) -> dict:
    tops = top_level(lines)
    if not tops or any(_f(ln.get(dr)) is None or _f(ln.get(cr)) is None for ln in tops):
        return _r(check, INSUFFICIENT, f"一级科目{label}借方合计与贷方合计比较",
                  cause=f"文件中没有{label}金额")
    d = round(sum(_f(ln[dr]) for ln in tops), 2)
    c = round(sum(_f(ln[cr]) for ln in tops), 2)
    diff = round(d - c, 2)
    method = f"一级科目{label}借方合计 vs 贷方合计（不含下级科目，避免重复计算）"
    if complete == "否":
        return _r(check, NA, method, expected=d, actual=c, difference=diff,
                  cause="客户说明该文件不是完整的总账科目余额表")
    if abs(diff) <= TOL:
        return _r(check, PASSED, method, expected=d, actual=c, difference=diff)
    return _r(check, FAILED if complete == "是" else WARNING, method, expected=d, actual=c,
              difference=diff, cause="借贷不平衡" + ("" if complete == "是" else
                                                "；尚未确认该文件是否为完整总账余额表"))


def run_checks(ds: dict, lines: list[dict], prior_lines: list[dict] | None = None,
               tree_issues: list[dict] | None = None, parse_issues: list[dict] | None = None,
               duplicate_of: str | None = None, pl_codes: set[str] | None = None,
               tol: float = TOL) -> list[dict]:
    """
    ds: dataset facts - complete ("是"/"否"/"不确定"), unit, unit_in_file,
        period_start/end, engagement_period_start/end, entity_name,
        entity_in_file, currency, functional_currency, field_sources.
    Returns check results (several per check when accounts differ).
    """
    out: list[dict] = []
    complete = ds.get("complete") or "不确定"
    src = ds.get("field_sources") or {}

    def has(field):
        return (src.get(field) or {}).get("source") in ("client", "calculated")

    out.append(_balance("TB-01", lines, "opening_debit", "opening_credit", complete, "期初")
               if has("opening_net") else
               _r("TB-01", INSUFFICIENT, "一级科目期初借贷合计比较", cause="文件中没有期初余额"))
    out.append(_balance("TB-02", lines, "closing_debit", "closing_credit", complete, "期末")
               if has("closing_net") else
               _r("TB-02", INSUFFICIENT, "一级科目期末借贷合计比较", cause="文件中没有期末余额"))
    mv = "period" if has("period_debit") else "ytd" if has("ytd_debit") else None
    if mv:
        out.append(_balance("TB-03", lines, f"{mv}_debit", f"{mv}_credit", complete,
                            "本期发生额" if mv == "period" else "本年累计发生额"))
    else:
        out.append(_r("TB-03", INSUFFICIENT, "一级科目发生额借贷合计比较",
                      cause="文件中没有发生额"))

    # TB-04 roll-forward per account
    if has("opening_net") and has("closing_net") and mv:
        how = ("期初净额 + 本期借方 - 本期贷方 = 期末净额" if mv == "period" else
               "年初净额 + 本年累计借方 - 本年累计贷方 = 期末净额（假设期初为年初）")
        bad = []
        for ln in lines:
            o, c = _f(ln.get("opening_net")), _f(ln.get("closing_net"))
            d, k = _f(ln.get(f"{mv}_debit")), _f(ln.get(f"{mv}_credit"))
            if None in (o, c, d, k):
                continue
            exp = round(o + d - k, 2)
            if abs(exp - c) > tol:
                bad.append(_r("TB-04", FAILED, how, account_code=ln["account_code"],
                              expected=exp, actual=c, difference=round(c - exp, 2),
                              source_row=ln.get("source_row"),
                              cause=f"{ln['account_code']} {ln.get('account_name')} 期初、发生额"
                                    f"与期末不勾稽"))
        out.extend(bad or [_r("TB-04", PASSED, how, cause=f"{len(lines)} 行全部勾稽")])
    else:
        out.append(_r("TB-04", INSUFFICIENT, "期初 + 发生额 = 期末",
                      cause="缺少期初余额、发生额或期末余额"))

    # TB-05 prior-year closing vs opening
    if ds.get("kind") == "上期":
        out.append(_r("TB-05", NA, "上期科目余额表期末 vs 本期期初",
                      cause="本数据即为上期比较数据"))
    elif prior_lines is None:
        out.append(_r("TB-05", INSUFFICIENT, "上期科目余额表期末 vs 本期期初",
                      cause="尚未导入上期科目余额表"))
    elif not has("opening_net"):
        out.append(_r("TB-05", INSUFFICIENT, "上期期末 vs 本期期初", cause="本期文件没有期初余额"))
    else:
        pl_codes = pl_codes or set()
        prev = {(ln["account_code"], ln.get("auxiliary") or ""): ln for ln in prior_lines}
        cur = {(ln["account_code"], ln.get("auxiliary") or ""): ln for ln in lines}
        bad = []
        for key in sorted(set(prev) | set(cur)):
            a, b = prev.get(key), cur.get(key)
            root = (b or a).get("root_code") or key[0]
            if root in pl_codes:
                continue                              # P&L restarts each year
            pc = _f(a.get("closing_net")) if a else 0.0
            co = _f(b.get("opening_net")) if b else 0.0
            if pc is None or co is None or abs(pc - co) <= tol:
                continue
            cause = ("仅在上期出现" if b is None else "仅在本期出现" if a is None else
                     "上期期末与本期期初不一致")
            bad.append(_r("TB-05", FAILED, "上期期末净额 vs 本期期初净额（损益类除外）",
                          account_code=key[0] + (f" [{key[1]}]" if key[1] else ""),
                          expected=pc, actual=co, difference=round(co - pc, 2),
                          source_row=(b or {}).get("source_row"), cause=cause))
        out.extend(bad or [_r("TB-05", PASSED, "上期期末净额 vs 本期期初净额（损益类除外）",
                              cause="全部一致")])

    # TB-06 parent vs children
    diffs = rollup_check(lines, tol=tol)
    if not any(ln.get("parent_code") for ln in lines):
        out.append(_r("TB-06", NA, "上级科目 = 下级科目合计", cause="文件只有一级科目"))
    else:
        out.extend([_r("TB-06", FAILED, f"上级科目 {d['field']} = 下级科目合计",
                       account_code=d["account_code"], field=d["field"],
                       expected=d["children"], actual=d["parent"], difference=d["diff"],
                       source_row=d["source_row"],
                       cause=f"{d['account_code']} {d['account_name']} 与 {d['n_children']} 个下级"
                             f"科目合计不一致") for d in diffs] or
                   [_r("TB-06", PASSED, "上级科目 = 下级科目合计（各金额字段）")])

    # TB-07 duplicates
    dups = [i for i in (tree_issues or []) if "重复出现" in i["message"]]
    out.extend([_r("TB-07", FAILED, "科目编码 + 辅助核算项重复", source_row=i.get("source_row"),
                   cause=i["message"]) for i in dups] or
               [_r("TB-07", PASSED, "科目编码 + 辅助核算项唯一")])

    # TB-08 duplicate file
    out.append(_r("TB-08", WARNING if duplicate_of else PASSED, "文件 SHA-256 与已导入文件比较",
                  cause=f"与已导入文件“{duplicate_of}”内容完全相同" if duplicate_of else None))

    # TB-09 missing data
    errs = [i for i in (parse_issues or []) if i["severity"] == "Error"]
    miss = [f for f in ("closing_net", "opening_net", "period_debit") if not has(f)]
    if errs:
        out.extend(_r("TB-09", FAILED, "金额单元格解析", field=i.get("field"),
                      source_row=i.get("source_row"), cause=i["message"]) for i in errs)
    if "closing_net" in miss:
        out.append(_r("TB-09", FAILED, "必需字段", field="closing", cause="缺少期末余额"))
    elif miss:
        out.append(_r("TB-09", WARNING, "字段完整性", cause="缺少" + "、".join(
            {"opening_net": "期初余额", "period_debit": "本期发生额"}[f] for f in miss)
            + "，相关勾稽无法执行"))
    warns = [i for i in (parse_issues or []) if i["severity"] == "Warning"
             and i.get("field") in ("account_code", "file")]
    out.extend(_r("TB-09", WARNING, "数据行完整性", source_row=i.get("source_row"),
                  cause=i["message"]) for i in warns)
    if not errs and not miss and not warns:
        out.append(_r("TB-09", PASSED, "必需字段及金额解析"))

    # TB-10 unit
    unit, in_file = ds.get("unit"), ds.get("unit_in_file")
    if in_file and in_file != unit:
        out.append(_r("TB-10", WARNING, "文件标注单位 vs 确认单位",
                      cause=f"文件标注为{in_file}，导入时确认为{unit}"))
    elif in_file:
        out.append(_r("TB-10", PASSED, "文件标注单位 vs 确认单位", cause=f"均为{unit}"))
    else:
        out.append(_r("TB-10", WARNING, "文件标注单位 vs 确认单位",
                      cause=f"文件未注明金额单位，已按用户确认的“{unit}”处理"))

    # TB-11 currency
    cur_vals = sorted({str(ln.get("currency")).strip() for ln in lines if ln.get("currency")})
    fc, dc = ds.get("functional_currency"), ds.get("currency")
    if len(cur_vals) > 1:
        out.append(_r("TB-11", WARNING, "币种列取值", cause="包含多个币种：" + "、".join(cur_vals)
                      + "；外币科目需确认是否已折算为本位币"))
    elif fc and dc and fc != dc:
        out.append(_r("TB-11", WARNING, "数据币种 vs 记账本位币",
                      cause=f"数据币种 {dc}，该公司记账本位币 {fc}"))
    else:
        out.append(_r("TB-11", PASSED if dc else INSUFFICIENT, "币种一致性",
                      cause=None if dc else "未识别币种"))

    # TB-12 period
    ps, pe = ds.get("period_start"), ds.get("period_end")
    es, ee = ds.get("engagement_period_start"), ds.get("engagement_period_end")
    if not ps or not pe:
        out.append(_r("TB-12", INSUFFICIENT, "文件期间 vs 审计期间", cause="未确认会计期间"))
    elif es and ee and (ps, pe) != (es, ee) and ds.get("kind") == "本期":
        out.append(_r("TB-12", WARNING, "文件期间 vs 审计期间",
                      cause=f"文件期间 {ps} 至 {pe}，审计期间 {es} 至 {ee}"))
    else:
        out.append(_r("TB-12", PASSED, "文件期间 vs 审计期间", cause=f"{ps} 至 {pe}"))

    # TB-13 entity
    ef = unicodedata.normalize("NFKC", ds.get("entity_in_file") or "").strip()
    en = unicodedata.normalize("NFKC", ds.get("entity_name") or "").strip()
    if not ef:
        out.append(_r("TB-13", INSUFFICIENT, "文件中的公司名称 vs 所选法律实体",
                      cause="文件中未找到公司名称，按导入时所选公司处理"))
    elif en and (ef in en or en in ef):
        out.append(_r("TB-13", PASSED, "文件中的公司名称 vs 所选法律实体", cause=ef))
    else:
        out.append(_r("TB-13", WARNING, "文件中的公司名称 vs 所选法律实体",
                      cause=f"文件显示“{ef}”，导入到“{en}”"))

    # TB-14 hierarchy
    inferred = sum(1 for ln in lines if ln.get("root_inferred"))
    lvl = [i for i in (tree_issues or []) if "级次" in i["message"] or "不在文件中" in
           i["message"]]
    if inferred:
        out.append(_r("TB-14", WARNING, "一级科目识别",
                      cause=f"{inferred} 行没有对应的一级科目行，一级科目按编码方案推断"))
    out.extend(_r("TB-14", WARNING, "客户级次/上级科目 vs 编码层级",
                  source_row=i.get("source_row"), cause=i["message"]) for i in lvl)
    if not inferred and not lvl:
        out.append(_r("TB-14", PASSED, "科目层级", cause="上下级关系由文件中的科目行确定"))
    return out


def summary(results: list[dict]) -> dict:
    """Worst status per check and counts per status."""
    order = {FAILED: 0, WARNING: 1, INSUFFICIENT: 2, NA: 3, PASSED: 4}
    worst: dict[str, str] = {}
    for r in results:
        if r["check_id"] not in worst or order[r["status"]] < order[worst[r["check_id"]]]:
            worst[r["check_id"]] = r["status"]
    counts = {s: sum(1 for v in worst.values() if v == s) for s in STATUSES}
    overall = (FAILED if counts[FAILED] else WARNING if counts[WARNING] else PASSED)
    return {"by_check": worst, "counts": counts, "overall": overall}
