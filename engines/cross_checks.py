"""
engines/cross_checks.py - Checks across client documents (P1)
=============================================================
  X-01  client financial statements vs the system's mapping of the TB
  X-03  an account schedule (科目组成 / 明细表) vs the TB balance and its
        auxiliary (customer / supplier) rows
  X-04  intercompany balances: what A records with B against what B records
        with A (receivable / payable lines only)
X-02 (journal vs TB) is in engines/journal_checks; X-05 (translation) in
engines/fx. A difference is a question for the client, not a conclusion.
Pure functions.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from .tb_checks import FAILED, INSUFFICIENT, PASSED, WARNING
from .unseen import UNSEEN

CHECKS = {"X-01": "财务报表与科目余额表映射结果核对", "X-03": "科目组成明细与科目余额表核对",
          "X-04": "集团内部往来余额核对"}
CHECKS_EN = {"X-01": "Client statements vs mapped TB", "X-03": "Account schedule vs TB",
             "X-04": "Intercompany balances agree"}
TOL = 1.0
IC_LINES = {"应收账款", "应收票据", "预付款项", "其他应收款", "应付账款", "应付票据",
            "预收款项", "合同负债", "其他应付款", "长期应收款", "长期应付款"}
LINE_ALIASES = {"实收资本": "实收资本（或股本）", "股本": "实收资本（或股本）",
                "预收账款": "预收款项", "预付账款": "预付款项", "资产合计": "资产总计",
                "负债合计": "负债合计", "主营业务收入": "营业收入", "营业总收入": "营业收入"}


def _r(check, status, method, **kw) -> dict:
    return {"check_id": check, "check_name": CHECKS[check], "status": status,
            "method": method, "account_code": kw.get("account_code"),
            "field": kw.get("field"), "expected": kw.get("expected"),
            "actual": kw.get("actual"), "difference": kw.get("difference"),
            "source_row": kw.get("source_row"), "cause": kw.get("cause")}


def norm(s: str | None) -> str:
    s = UNSEEN.sub("", unicodedata.normalize("NFKC", str(s or "")))
    s = re.sub(r"^[一二三四五六七八九十\d]+[、.．)）]\s*|^(其中|减|加)[:：]\s*|\s", "", s)
    return s.replace("(", "（").replace(")", "）")


def line_of(label: str, known: set[str]) -> str | None:
    n = norm(label)
    if n in known:
        return n
    alias = LINE_ALIASES.get(n)
    if alias in known:
        return alias
    return next((k for k in known if norm(k) == n), None)


def fs_vs_mapped(client_rows: list[dict], mapped: list[dict], totals: dict,
                 tol: float = TOL) -> list[dict]:
    """
    client_rows: [{"label", "amount", "source_row"}] read from the client's
    statement; mapped: statement lines (fs_mapping); totals: their totals.
    """
    if not client_rows:
        return [_r("X-01", INSUFFICIENT, "客户报表项目 vs 映射结果", cause="未读取到报表项目")]
    known = {ln["line"]: ln["amount"] for ln in mapped}
    known.update({k: v for k, v in totals.items() if k in ("资产总计", "负债合计",
                                                          "所有者权益合计", "营业收入",
                                                          "利润总额", "净利润")})
    out, matched = [], 0
    for r in client_rows:
        line = line_of(r["label"], set(known))
        if line is None:
            out.append(_r("X-01", WARNING, "客户报表项目 vs 映射结果", account_code=r["label"],
                          actual=r["amount"], source_row=r.get("source_row"),
                          cause=f"“{r['label']}”无法对应到报表项目"))
            continue
        matched += 1
        sys_amt = round(known[line], 2)
        diff = round(r["amount"] - sys_amt, 2)
        if abs(diff) > tol:
            out.append(_r("X-01", FAILED, "客户报表金额 vs 科目余额表映射金额", account_code=line,
                          expected=sys_amt, actual=r["amount"], difference=diff,
                          source_row=r.get("source_row"),
                          cause=f"{line}：客户报表 {r['amount']:,.2f}，映射结果 {sys_amt:,.2f}"))
    if not any(x["status"] == FAILED for x in out):
        out.append(_r("X-01", PASSED, "客户报表金额 vs 科目余额表映射金额",
                      cause=f"{matched} 个项目一致（容差 {tol:,.2f}）"))
    return out


_CREDIT_NAMES = re.compile(r"准备|累计折旧|累计摊销|实收资本|股本|资本公积|盈余公积|利润分配|未分配利润")


def credit_side(code: str, name: str | None) -> bool:
    """An account whose balance is normally a credit: liabilities (2xxx), equity, allowances."""
    return str(code).startswith("2") or bool(_CREDIT_NAMES.search(name or ""))


def schedule_vs_tb(rows: list[dict], tb_lines: list[dict], account_code: str,
                   tol: float = TOL) -> list[dict]:
    """
    rows: [{"name", "amount", "source_row"}] from the schedule; tb_lines: the
    entity's TB; account_code: the first-level account the schedule supports.
    A schedule of payables lists what is owed as positive figures, the TB holds it as a
    credit (negative): both are compared on the account's normal side.
    """
    acct = [ln for ln in tb_lines if ln["account_code"] == account_code]
    if not acct:
        return [_r("X-03", INSUFFICIENT, "明细表合计 vs 科目余额表", account_code=account_code,
                   cause=f"科目余额表中没有科目 {account_code}")]
    base = next((ln for ln in acct if not ln.get("auxiliary")), acct[0])
    side = -1 if credit_side(account_code, base.get("account_name")) else 1
    tb_total = side * float(base.get("closing_net") or 0.0)
    total = round(sum(r["amount"] for r in rows), 2)
    out = []
    d = round(total - tb_total, 2)
    out.append(_r("X-03", FAILED if abs(d) > tol else PASSED, "明细表合计 vs 科目余额表期末余额",
                  account_code=account_code, expected=round(tb_total, 2), actual=total,
                  difference=d, cause=(f"明细合计 {total:,.2f}，余额表 {tb_total:,.2f}"
                                       if abs(d) > tol else None)))
    aux = {norm(ln["auxiliary"]): side * float(ln.get("closing_net") or 0.0) for ln in acct
           if ln.get("auxiliary")}
    if aux:
        for r in rows:
            k = norm(r["name"])
            if k in aux and abs(r["amount"] - aux[k]) > tol:
                out.append(_r("X-03", FAILED, "明细表单位余额 vs 余额表辅助核算",
                              account_code=f"{account_code} [{r['name']}]",
                              expected=round(aux[k], 2), actual=r["amount"],
                              difference=round(r["amount"] - aux[k], 2),
                              source_row=r.get("source_row"),
                              cause=f"{r['name']}：明细表 {r['amount']:,.2f}，余额表 {aux[k]:,.2f}"))
            elif k not in aux:
                out.append(_r("X-03", WARNING, "明细表单位余额 vs 余额表辅助核算",
                              account_code=f"{account_code} [{r['name']}]", actual=r["amount"],
                              source_row=r.get("source_row"),
                              cause=f"{r['name']} 在余额表辅助核算中不存在"))
    return out


def ic_balances(entity: str, lines: list[dict], statement_lines_of: dict[str, str],
                group_names: dict[str, str]) -> list[dict]:
    """
    Balances `entity` records with other group companies: TB rows whose
    auxiliary dimension or account name is a group company, on receivable /
    payable lines. statement_lines_of: {account_code: statement line};
    group_names: {normalised name or short name: entity name}.
    """
    out = []
    for ln in lines:
        line = statement_lines_of.get(ln["account_code"])
        if line not in IC_LINES:
            continue
        who = None
        for cand in (ln.get("auxiliary"), ln.get("account_name")):
            if cand and norm(cand) in group_names:
                who = group_names[norm(cand)]
                break
        if who and who != entity:
            # sub-account rows and their parents are both listed: keep the most detailed
            if ln.get("is_leaf_account") or ln.get("auxiliary"):
                out.append({"entity": entity, "counterparty": who, "line": line,
                            "account": f"{ln['account_code']} {ln.get('account_name') or ''}"
                                       + (f" [{ln['auxiliary']}]" if ln.get("auxiliary") else ""),
                            "net": round(float(ln.get("closing_net") or 0.0), 2)})
    return out


def intercompany(balances: list[dict], tol: float = TOL) -> dict:
    """balances: ic_balances of every entity. A's net with B + B's net with A = 0."""
    pair: dict[tuple[str, str], dict] = defaultdict(lambda: {"a": 0.0, "b": 0.0,
                                                             "a_acc": [], "b_acc": [],
                                                             "a_lines": [], "b_lines": []})
    for b in balances:
        a, c = b["entity"], b["counterparty"]
        key = tuple(sorted((a, c)))
        side = "a" if a == key[0] else "b"
        pair[key][side] += b["net"]
        pair[key][f"{side}_acc"].append(f"{b['account']} {b['net']:,.2f}")
        if b.get("line") and b["line"] not in pair[key][f"{side}_lines"]:
            pair[key][f"{side}_lines"].append(b["line"])
    rows, res = [], []
    for (a, c), v in sorted(pair.items()):
        diff = round(v["a"] + v["b"], 2)
        rows.append({"company_a": a, "a_records": round(v["a"], 2), "company_b": c,
                     "b_records": round(v["b"], 2), "difference": diff,
                     "a_accounts": "；".join(v["a_acc"]), "b_accounts": "；".join(v["b_acc"]),
                     "a_lines": v["a_lines"], "b_lines": v["b_lines"]})
        one_sided = not v["a_acc"] or not v["b_acc"]
        if abs(diff) > tol and one_sided:
            have, missing = (a, c) if v["a_acc"] else (c, a)
            res.append(_r("X-04", WARNING, "A 记录的对 B 余额 + B 记录的对 A 余额 = 0",
                          account_code=f"{a} ↔ {c}", expected=0.0, actual=diff, difference=diff,
                          cause=f"{have} 记有与 {missing} 的往来 {diff:,.2f}，但 {missing} 的余额表"
                                f"未能识别对应往来（明细科目或辅助核算未注明单位名称），需人工核对"))
        elif abs(diff) > tol:
            res.append(_r("X-04", FAILED, "A 记录的对 B 余额 + B 记录的对 A 余额 = 0",
                          account_code=f"{a} ↔ {c}", expected=0.0, actual=diff, difference=diff,
                          cause=f"{a} 记 {v['a']:,.2f}，{c} 记 {v['b']:,.2f}，差额 {diff:,.2f}"
                                "（可能为未达账项或记账差异）"))
    if not rows:
        res.append(_r("X-04", INSUFFICIENT, "集团内部往来余额核对",
                      cause="余额表的辅助核算或明细科目中没有识别到集团内公司"))
    elif not res:
        res.append(_r("X-04", PASSED, "A 记录的对 B 余额 + B 记录的对 A 余额 = 0",
                      cause=f"{len(rows)} 组往来余额一致"))
    return {"rows": rows, "results": res}
