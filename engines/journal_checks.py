"""
engines/journal_checks.py - Journal checks, reconciliation and entry testing (P1)
================================================================================
Three things over standardised journal lines (ingest.journal):

  voucher_checks     J-01..J-05: each voucher balances, numbering is continuous
                     within (period, voucher word), duplicate lines, lines
                     outside the period, missing fields
  reconcile_to_tb    X-02: journal debits / credits per first-level account
                     against the trial balance movements (J-06), and journal
                     accounts the trial balance does not have (J-07)
  je_flags           journal-entry testing rules (CSA 1141 asks for testing
                     journal entries and other adjustments). Each rule names
                     the fields it needs; a rule whose fields the file lacks
                     is reported as not run, never as passed. JE-14 (V4.3)
                     runs the first-two-digits test (Benford's law, see
                     benford.py) within each account and side.

A flag is a prompt for the auditor, not a finding of fraud or error.
Thresholds are parameters (examples, firm policy), not standard requirements.
Pure functions.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict

from . import benford
from .account_tree import code_key
from .tb_checks import FAILED, INSUFFICIENT, PASSED, WARNING

CHECKS = {"J-01": "凭证借贷平衡", "J-02": "凭证号连续性", "J-03": "重复分录",
          "J-04": "会计期间", "J-05": "必需字段", "J-06": "序时账与科目余额表发生额勾稽（X-02）",
          "J-07": "序时账科目与科目余额表科目一致"}
CHECKS_EN = {"J-01": "Each voucher balances", "J-02": "Voucher numbering is continuous",
             "J-03": "Duplicate entry lines", "J-04": "Accounting period",
             "J-05": "Required fields", "J-06": "Journal vs TB movements (X-02)",
             "J-07": "Journal accounts exist in the TB"}
TOL = 0.01
RUNNING = 10_000    # a month whose first voucher number is above it: numbers that run on (SAP)


def _r(check, status, method, **kw) -> dict:
    return {"check_id": check, "check_name": CHECKS[check], "status": status,
            "method": method, "account_code": kw.get("account_code"),
            "field": kw.get("field"), "expected": kw.get("expected"),
            "actual": kw.get("actual"), "difference": kw.get("difference"),
            "source_row": kw.get("source_row"), "cause": kw.get("cause")}


# ----------------------------------------------------------------- J-01..J-05
def _signature(ls: list[dict]) -> tuple:
    """A voucher's content without its number: date and every line."""
    return (ls[0]["voucher_date"], tuple(sorted(
        (x["account_code"], x["debit"], x["credit"], x.get("description") or "",
         x.get("counterparty") or "") for x in ls)))


def missing_numbers(nums: set[int], show: int = 10) -> tuple[int, int, list[int]]:
    """(the number a series starts at, how many are missing up to its highest, the first of
    them). They are counted, not listed: up to V6.0 one voucher number of ten digits asked for a
    list as long, which no computer has the memory for."""
    have = sorted(n for n in nums if n > 0)
    if not have:
        return 1, 0, []
    start = 1 if have[0] <= RUNNING else have[0]
    first, at = [], start
    for n in have:
        while at < n and len(first) < show:
            first.append(at)
            at += 1
        at = n + 1
        if len(first) == show:
            break
    return start, have[-1] - start + 1 - len(have), first


def voucher_checks(lines: list[dict], issues: list[dict] | None = None,
                   tol: float = TOL) -> list[dict]:
    out: list[dict] = []
    by_v: dict[str, list[dict]] = defaultdict(list)
    for ln in lines:
        by_v[ln["voucher_key"]].append(ln)
    bad = []
    for vk, ls in sorted(by_v.items()):
        d = round(sum(x["debit"] for x in ls), 2)
        c = round(sum(x["credit"] for x in ls), 2)
        if abs(d - c) > tol:
            bad.append(_r("J-01", FAILED, "凭证借方合计 vs 贷方合计", account_code=vk,
                          expected=d, actual=c, difference=round(d - c, 2),
                          source_row=ls[0]["source_row"], cause=f"凭证 {vk} 借贷不平衡"))
    out.extend(bad or [_r("J-01", PASSED, "凭证借方合计 vs 贷方合计",
                          cause=f"{len(by_v)} 张凭证全部平衡")])

    seq: dict[tuple[str, str], set[int]] = defaultdict(set)
    for ln in lines:
        if ln.get("voucher_no") is not None:
            seq[(ln["period"], ln["voucher_type"])].add(int(ln["voucher_no"]))
    gaps, starts = [], set()
    for (per, word), nums in sorted(seq.items()):
        start, missing, first = missing_numbers(nums)
        starts.add(start)
        if missing:
            shown = "、".join(f"{word}-{n}" for n in first)
            gaps.append(_r("J-02", WARNING, f"同一期间、同一凭证字的编号从 {start} 起连续",
                           account_code=f"{per} {word}", actual=missing,
                           cause=f"{per} 缺少 {missing} 张：{shown}"
                                 + ("…" if missing > len(first) else "")))
    if not seq:
        out.append(_r("J-02", INSUFFICIENT, "凭证编号连续性", cause="凭证号不是数字，无法检查"))
    else:
        begin = "从 1 起" if starts == {1} else ""
        out.extend(gaps or [_r("J-02", PASSED, f"同一期间、同一凭证字的编号{begin}连续")])

    dups = []
    first: dict[tuple, str] = {}
    for vk, ls in sorted(by_v.items()):
        sig = _signature(ls)
        if sig in first:
            dups.append(_r("J-03", WARNING, "日期、科目、金额、摘要、往来单位均相同的凭证",
                           account_code=vk, actual=round(sum(x["debit"] for x in ls), 2),
                           source_row=ls[0]["source_row"],
                           cause=f"{vk} 与 {first[sig]} 内容完全相同，可能重复入账"))
        else:
            first[sig] = vk
    out.extend(dups or [_r("J-03", PASSED, "日期、科目、金额、摘要、往来单位均相同的凭证")])

    outp = [ln for ln in lines if not ln.get("in_period", 1)]
    out.append(_r("J-04", WARNING if outp else PASSED, "凭证日期在所选会计期间内",
                  actual=len(outp) or None,
                  cause=(f"{len(outp)} 行不在期间内，未计入勾稽及抽样总体" if outp else None)))

    errs = [i for i in (issues or []) if i["severity"] == "Error"]
    warns = [i for i in (issues or []) if i["severity"] == "Warning"]
    out.extend(_r("J-05", FAILED, "日期、凭证号、科目、金额", field=i.get("field"),
                  source_row=i.get("source_row"), cause=i["message"]) for i in errs)
    out.extend(_r("J-05", WARNING, "数据行完整性", field=i.get("field"),
                  source_row=i.get("source_row"), cause=i["message"]) for i in warns)
    if not errs and not warns:
        out.append(_r("J-05", PASSED, "日期、凭证号、科目、金额"))
    return out


# ----------------------------------------------------------------- X-02
def _root_index(tb_lines: list[dict]) -> list[tuple[str, dict]]:
    idx = [(code_key(ln["account_code"]), ln) for ln in tb_lines if not ln.get("auxiliary")]
    return sorted(idx, key=lambda x: -len(x[0]))


def tb_root_of(code: str, idx: list[tuple[str, dict]]) -> dict | None:
    """The TB line a journal account belongs to: the longest TB code it starts with."""
    k = code_key(code)
    for key, ln in idx:
        if key and k.startswith(key):
            return ln
    return None


def reconcile_to_tb(jlines: list[dict], tb_lines: list[dict], unit_tol: float = TOL,
                    use: str | None = None) -> dict:
    """
    Journal movements per first-level account vs the TB's period movements
    (or year-to-date movements when the TB is a single month with YTD
    columns: `use` = 'period' | 'ytd'). Lines outside the period are ignored.
    unit_tol: rounding allowed per account (a TB in 万元 is rounded to 50 yuan).
    """
    if use is None:
        use = ("period" if any(ln.get("period_debit") is not None for ln in tb_lines)
               else "ytd" if any(ln.get("ytd_debit") is not None for ln in tb_lines) else None)
    if use is None:
        return {"results": [_r("J-06", INSUFFICIENT, "序时账发生额 vs 科目余额表发生额",
                               cause="科目余额表没有发生额")], "rows": [], "use": None}
    idx = _root_index(tb_lines)
    roots = {ln["account_code"]: ln for ln in tb_lines if not ln.get("parent_code")
             and not ln.get("auxiliary")}
    jd: dict[str, float] = defaultdict(float)
    jc: dict[str, float] = defaultdict(float)
    unknown: dict[str, dict] = {}
    for ln in jlines:
        if not ln.get("in_period", 1):
            continue
        t = tb_root_of(ln["account_code"], idx)
        if t is None:
            u = unknown.setdefault(ln["account_code"], {"name": ln.get("account_name"), "n": 0,
                                                        "amount": 0.0, "row": ln["source_row"]})
            u["n"] += 1
            u["amount"] += ln["debit"] + ln["credit"]
            continue
        root = t.get("root_code") or t["account_code"]
        jd[root] += ln["debit"]
        jc[root] += ln["credit"]
    rows, res = [], []
    tol = max(TOL, unit_tol)
    for code, t in sorted(roots.items(), key=lambda kv: code_key(kv[0])):
        td = float(t.get(f"{use}_debit") or 0.0)
        tc = float(t.get(f"{use}_credit") or 0.0)
        d, c = round(jd.get(code, 0.0), 2), round(jc.get(code, 0.0), 2)
        row = {"account_code": code, "account_name": t.get("account_name"),
               "tb_debit": round(td, 2), "journal_debit": d, "debit_diff": round(d - td, 2),
               "tb_credit": round(tc, 2), "journal_credit": c, "credit_diff": round(c - tc, 2)}
        row["ok"] = abs(row["debit_diff"]) <= tol and abs(row["credit_diff"]) <= tol
        rows.append(row)
        if not row["ok"]:
            for side, a, b in (("借方", d, td), ("贷方", c, tc)):
                if abs(a - b) > tol:
                    res.append(_r("J-06", FAILED, f"序时账{side}合计 vs 科目余额表{side}发生额",
                                  account_code=code, field=side, expected=round(b, 2),
                                  actual=round(a, 2), difference=round(a - b, 2),
                                  cause=f"{code} {t.get('account_name')} 序时账{side}与余额表相差 "
                                        f"{a - b:,.2f}"))
    if not res:
        res.append(_r("J-06", PASSED, f"序时账 vs 科目余额表{'本期' if use == 'period' else '本年累计'}"
                                      "发生额（一级科目）",
                      cause=f"{len(rows)} 个一级科目一致（容差 {tol:,.2f}）"))
    res.extend(_r("J-07", WARNING, "序时账科目在科目余额表中存在", account_code=code,
                  actual=round(u["amount"], 2), source_row=u["row"],
                  cause=f"{code} {u['name'] or ''} 共 {u['n']} 行，科目余额表中没有该科目")
               for code, u in sorted(unknown.items()))
    if not unknown:
        res.append(_r("J-07", PASSED, "序时账科目在科目余额表中存在"))
    return {"results": res, "rows": rows, "use": use, "tolerance": tol}


# ----------------------------------------------------------------- entry testing
JE_RULES = {
    "JE-01": ("期末大额分录", ["voucher_date"], "High"),
    "JE-02": ("期后冲回", ["voucher_date"], "High"),
    "JE-03": ("非工作日入账", ["voucher_date"], "Low"),
    "JE-04": ("大额整数金额", [], "Medium"),
    "JE-05": ("手工调整或异常摘要", ["description"], "Medium"),
    "JE-06": ("缺少审核信息", ["reviewer"], "Medium"),
    "JE-07": ("制单人与审核人相同", ["preparer", "reviewer"], "High"),
    "JE-08": ("收入的异常对方科目", ["fs_line"], "High"),
    "JE-09": ("不常使用的科目", [], "Low"),
    "JE-10": ("疑似拆分交易", ["counterparty"], "Medium"),
    "JE-11": ("集团内部 / 关联方大额往来", ["counterparty"], "Low"),
    "JE-12": ("缺少附件", ["attachments"], "Low"),
    "JE-13": ("重复分录", [], "Medium"),
    "JE-14": ("首位数字异常（本福特定律）", [], "Medium"),
}
JE_RULES_EN = {"JE-01": "Large period-end entries", "JE-02": "Reversed after period end",
               "JE-03": "Posted on a non-working day", "JE-04": "Large round amounts",
               "JE-05": "Manual adjustment or unusual description",
               "JE-06": "No reviewer", "JE-07": "Preparer is the reviewer",
               "JE-08": "Revenue with an unusual counter-account",
               "JE-09": "Rarely used account", "JE-10": "Possible split transaction",
               "JE-11": "Large intercompany / related-party entry",
               "JE-12": "No supporting attachments", "JE-13": "Duplicate entry",
               "JE-14": "Leading-digit spike (Benford's law)"}
DEFAULT_JE = {
    "threshold": 100_000.0,          # example parameter: usually set from TE
    "period_end_days": 5, "after_days": 31, "round_unit": 10_000.0,
    "keywords": "调整|冲销|冲回|更正|补记|补提|暂估|红字|手工|其他|^无$",
    "rare_max_lines": 2, "split_days": 3, "split_limit": 50_000.0,
    "revenue_lines": ["营业收入"],
    "revenue_counter_lines": ["应收账款", "应收票据", "应收款项融资", "货币资金", "合同负债",
                              "预收款项", "合同资产", "营业收入", "应交税费", "其他应收款"],
    "skip_closing": "结转|结账",
    # JE-14: first-two-digits test per account and side (example parameters)
    "benford_min_n": 1000, "benford_z": 3.5, "benford_min_excess": 5,
}


def _amt(ln: dict) -> float:
    return abs(ln["debit"]) + abs(ln["credit"])


def _vamt(ls: list[dict]) -> float:
    """A voucher's amount: the larger of its debit and credit totals (red ink as absolute)."""
    return round(max(abs(sum(x["debit"] for x in ls)), abs(sum(x["credit"] for x in ls))), 2)


def _flag(rule: str, ln: dict, msg: str, amount: float | None = None) -> dict:
    name, _, sev = JE_RULES[rule]
    return {"rule": rule, "rule_name": name, "severity": sev,
            "flag_key": f"{rule}|{ln['voucher_key']}|{ln.get('source_row')}",
            "voucher_key": ln["voucher_key"], "voucher_date": ln["voucher_date"],
            "account_code": ln["account_code"], "account_name": ln.get("account_name"),
            "counterparty": ln.get("counterparty"), "description": ln.get("description"),
            "amount": round(amount if amount is not None else _amt(ln), 2),
            "source_row": ln.get("source_row"), "message": msg}


def rule_availability(lines: list[dict]) -> dict[str, str | None]:
    """{rule: None if it can run, else the reason it cannot}."""
    present = {k for ln in lines[:500] for k, v in ln.items() if v not in (None, "")}
    out = {}
    for rule, (_, need, _) in JE_RULES.items():
        miss = [f for f in need if f not in present]
        out[rule] = ("缺少字段：" + "、".join(miss)) if miss else None
    return out


def benford_params(p: dict) -> dict:
    return {"min_n_two": int(p["benford_min_n"]), "z_limit": float(p["benford_z"]),
            "min_excess": int(p["benford_min_excess"])}


def _benford_flags(live: list[dict], p: dict, is_closing) -> tuple[list[dict], str | None]:
    """
    JE-14: the first-two-digits test within each account and side (a
    homogeneous population; closing entries left out). For each spike, the
    lines in the order of magnitude that holds the excess are flagged (all
    lines with those digits when the excess is spread thin) - a prompt to
    look at those entries, never a finding by itself.
    """
    bp = benford_params(p)
    flags, biggest = [], 0
    for (code, side), ls in sorted(benford.journal_groups(live, is_closing).items()):
        amts = [benford.line_amount(x) for x in ls]
        res = benford.analyse(amts, 2, bp)
        biggest = max(biggest, res["n"])
        for s in res["spikes"]:
            head = (f"{code} {ls[0].get('account_name') or ''}{side} {res['n']:,} 行中，前两位为 "
                    f"{s['digit']} 的 {s['count']:,} 行，按本福特定律预期约 {s['expected_count']:.0f} 行"
                    f"（z = {s['z']:.1f}）")
            hit = [x for x in ls if benford.leading(benford.line_amount(x), 2) == s["digit"]]
            bands = benford.spike_bands(amts, s["digit"], bp["min_excess"])
            if not bands:
                flags += [_flag("JE-14", x, head, benford.line_amount(x)) for x in hit]
            for b in bands:
                msg = (f"{head}；其中 {b['count']} 行在 {b['low']:,.0f} 至 {b['high'] - 0.01:,.2f} "
                       f"之间，按该数量级的行数预期约 {b['expected']:.1f} 行")
                flags += [_flag("JE-14", x, msg, benford.line_amount(x)) for x in hit
                          if benford.magnitude(benford.line_amount(x)) == b["magnitude"]]
    if biggest < bp["min_n_two"]:
        return flags, f"没有科目的同方向分录行达到 {bp['min_n_two']:,} 行（最多 {biggest:,} 行）"
    return flags, None


def je_flags(lines: list[dict], period_end: str, params: dict | None = None,
             subsequent: list[dict] | None = None,
             group_names: set[str] | None = None) -> dict:
    """
    lines: in-period journal lines (each may carry fs_line from the mapping);
    subsequent: lines after the period end (for JE-02).
    Returns {"flags": [...], "not_run": {rule: reason}, "params": params}.
    """
    p = {**DEFAULT_JE, **(params or {})}
    avail = rule_availability(lines)
    not_run = {r: why for r, why in avail.items() if why}
    flags: list[dict] = []
    thr = float(p["threshold"])
    pe = dt.date.fromisoformat(period_end)
    kw = re.compile(p["keywords"]) if p.get("keywords") else None
    closing = re.compile(p["skip_closing"]) if p.get("skip_closing") else None
    live = [ln for ln in lines if ln.get("in_period", 1)]

    def is_closing(ln):
        return bool(closing and ln.get("description") and closing.search(ln["description"]))

    by_v: dict[str, list[dict]] = defaultdict(list)
    for ln in live:
        by_v[ln["voucher_key"]].append(ln)

    ru = float(p["round_unit"])
    # entry-level rules: one flag per voucher (the journal entry), on its largest line
    for vk, ls in by_v.items():
        if all(is_closing(x) for x in ls):
            continue
        top = max(ls, key=_amt)
        total = _vamt(ls)
        d = dt.date.fromisoformat(top["voucher_date"])
        if "JE-01" not in not_run and total >= thr and (pe - d).days < p["period_end_days"]:
            flags.append(_flag("JE-01", top, f"期末前 {p['period_end_days']} 天内入账，凭证金额 "
                                             f"{total:,.2f} ≥ {thr:,.0f}", total))
        if "JE-03" not in not_run and d.weekday() >= 5 and total >= thr:
            flags.append(_flag("JE-03", top, f"{'周六' if d.weekday() == 5 else '周日'}入账，"
                                             f"凭证金额 {total:,.2f}", total))
        if total >= thr and ru and abs(total / ru - round(total / ru)) < 1e-9:
            flags.append(_flag("JE-04", top, f"凭证金额 {total:,.0f} 为 {ru:,.0f} 的整数倍", total))
        if "JE-05" not in not_run and kw and total >= thr:
            desc = next((x["description"] for x in ls if x.get("description")), "")
            m = kw.search(desc) if desc else None
            if m or not desc:
                flags.append(_flag("JE-05", top, f"摘要“{desc or '（空白）'}”"
                                                 + (f"含“{m.group(0)}”" if m else ""), total))
        att = [x.get("attachments") for x in ls if x.get("attachments") is not None]
        if "JE-12" not in not_run and att and not any(att) and total >= thr:
            flags.append(_flag("JE-12", top, "附件数为 0", total))
        if "JE-06" not in not_run and not any(x.get("reviewer") for x in ls) and total >= thr:
            flags.append(_flag("JE-06", top, "凭证没有审核人", total))
        if "JE-07" not in not_run:
            pr = {x.get("preparer") for x in ls if x.get("preparer")}
            rv = {x.get("reviewer") for x in ls if x.get("reviewer")}
            if pr and pr == rv:
                flags.append(_flag("JE-07", top, f"制单人与审核人均为 {next(iter(pr))}", total))
        if "JE-08" not in not_run:
            rev = [x for x in ls if x.get("fs_line") in p["revenue_lines"] and x["credit"] > 0]
            if rev:
                odd = sorted({x.get("fs_line") or "（未映射）" for x in ls if x["debit"] > 0
                              and x.get("fs_line") not in p["revenue_counter_lines"]})
                if odd:
                    flags.append(_flag("JE-08", rev[0], "确认收入的同时借记 " + "、".join(odd),
                                       sum(x["credit"] for x in rev)))

    # JE-09 rarely used accounts
    use: dict[str, list[dict]] = defaultdict(list)
    for ln in live:
        use[ln["account_code"]].append(ln)
    for code, ls in use.items():
        if len(ls) <= p["rare_max_lines"]:
            big = [x for x in ls if _amt(x) >= thr]
            for x in big:
                flags.append(_flag("JE-09", x, f"科目 {code} 全年仅 {len(ls)} 行分录"))

    # JE-10 split transactions: same counterparty and account, close dates,
    # each below the limit, together at or above it
    if "JE-10" not in not_run:
        lim = float(p["split_limit"])
        grp: dict[tuple, list[dict]] = defaultdict(list)
        for ln in live:
            if ln.get("counterparty") and 0 < _amt(ln) < lim and not is_closing(ln):
                grp[(ln["counterparty"], ln["account_code"], ln["debit"] > 0)].append(ln)
        for key, ls in grp.items():
            ls.sort(key=lambda x: x["voucher_date"])
            i = 0
            while i < len(ls):
                d0 = dt.date.fromisoformat(ls[i]["voucher_date"])
                win = [x for x in ls[i:] if (dt.date.fromisoformat(x["voucher_date"]) - d0).days
                       <= p["split_days"]]
                s = sum(_amt(x) for x in win)
                if len(win) >= 2 and s >= lim:
                    flags.append(_flag("JE-10", win[0], f"{key[0]} {len(win)} 笔、"
                                       f"{p['split_days']} 天内合计 {s:,.2f}，每笔低于 {lim:,.0f}", s))
                    i += len(win)
                else:
                    i += 1

    # JE-11: one flag per group company and account, so a subsidiary that trades with
    # its parent every month gets one prompt to compare with X-04, not one per voucher
    if "JE-11" not in not_run and group_names:
        ic: dict[tuple, list[dict]] = defaultdict(list)
        for ln in live:
            if ln.get("counterparty") in group_names and _amt(ln) >= thr and not is_closing(ln):
                ic[(ln["counterparty"], ln["account_code"])].append(ln)
        for (cp, acct), ls in sorted(ic.items()):
            top = max(ls, key=_amt)
            flags.append(_flag("JE-11", top, f"与集团内公司 {cp} 的单笔不低于 {thr:,.0f} 的往来 "
                               f"{len(ls)} 笔（科目 {acct}），合计 {sum(map(_amt, ls)):,.2f}；"
                               f"请与集团内部往来核对（X-04）及关联方披露对照", _amt(top)))

    # JE-13 duplicates: two vouchers with the same date and the same lines
    first: dict[tuple, str] = {}
    for vk, ls in sorted(by_v.items()):
        sig = _signature(ls)
        if sig in first:
            flags.append(_flag("JE-13", max(ls, key=_amt), f"与 {first[sig]} 内容完全相同",
                               _vamt(ls)))
        else:
            first[sig] = vk

    # JE-02 period-end vouchers reversed after the period end: a later voucher whose
    # net effect on every account is the opposite (reversing entry or red ink)
    if subsequent and "JE-02" not in not_run:
        sub_v: dict[str, list[dict]] = defaultdict(list)
        for x in subsequent:
            sub_v[x["voucher_key"]].append(x)

        def nets(ls):
            n: dict[str, float] = defaultdict(float)
            for x in ls:
                n[x["account_code"]] += x["debit"] - x["credit"]
            return {k: round(v, 2) for k, v in n.items() if abs(v) >= TOL}

        for vk, ls in by_v.items():
            d = dt.date.fromisoformat(ls[0]["voucher_date"])
            total = _vamt(ls)
            if (pe - d).days >= p["period_end_days"] or total < thr or all(
                    is_closing(x) for x in ls):
                continue
            target = {k: -v for k, v in nets(ls).items()}
            for sk, ss in sorted(sub_v.items()):
                sd = dt.date.fromisoformat(ss[0]["voucher_date"])
                if 0 < (sd - pe).days <= p["after_days"] and nets(ss) == target:
                    red = any(x["debit"] < 0 or x["credit"] < 0 for x in ss)
                    flags.append(_flag("JE-02", max(ls, key=_amt),
                                       f"期后 {ss[0]['voucher_date']} {sk} "
                                       f"{'红字' if red else '反向'}冲回", total))
                    break
    if "JE-14" not in not_run:
        bf, why = _benford_flags(live, p, is_closing)
        flags.extend(bf)
        if why:
            not_run["JE-14"] = why
    order = {"High": 0, "Medium": 1, "Low": 2}
    flags.sort(key=lambda f: (order[f["severity"]], f["rule"], -f["amount"]))
    uniq, keys = [], set()
    for f in flags:
        if f["flag_key"] not in keys:
            keys.add(f["flag_key"])
            uniq.append(f)
    return {"flags": uniq, "not_run": not_run, "params": p}
