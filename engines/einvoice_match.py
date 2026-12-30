"""
engines/einvoice_match.py - Revenue in the journal vs output e-invoices (X-11), V4.3
===================================================================================
Every revenue voucher in the journal is set against the company's output
e-invoices (销项数电票), the whole population rather than a sample:

  1 an invoice number quoted in the voucher (摘要 / 原始单据号)
  2 same customer and same amount (revenue vs 不含税金额), nearest date
  3 same customer, two or three invoices adding up to the voucher (split
    invoicing), within 62 days
  4 same amount, different buyer, within 31 days        -> buyer differs
  5 same customer, nearest date within 31 days            -> amount differs

A red-letter invoice (红字发票) is set against the blue invoice it names (or,
failing that, the earlier invoice to the same buyer for the same amount): a
voucher whose invoice was fully reversed while the revenue stayed is shown.
Matched pairs that fall on either side of the period end are cut-off
questions. What is left is revenue without an invoice (which may be revenue
not yet invoiced) and invoices without revenue (which may be unrecorded
revenue, an advance or a journal that is incomplete).

Every result is a question for the auditor, not a conclusion: the matching
rules are stated with each pair. Pure functions.
"""
from __future__ import annotations

import datetime as dt
import itertools
import re
import unicodedata

from .tb_checks import FAILED, PASSED, WARNING
from .unseen import UNSEEN

CHECK_ID = "X-11"
CHECK_NAME = "序时账收入与销项发票核对"
TOL = 0.01
SPLIT_DAYS, NEAR_DAYS = 62, 31

KINDS = {"match": "一致", "split": "一致（分次开票）", "cutoff": "跨期", "amount": "金额不一致",
         "buyer": "购买方不一致", "red": "发票已红冲、收入未冲减", "no_invoice": "收入无对应发票",
         "no_revenue": "发票无对应收入", "reversal": "收入冲减无红字发票"}
KINDS_EN = {"match": "Agrees", "split": "Agrees (split invoicing)", "cutoff": "Cut-off",
            "amount": "Amount differs", "buyer": "Buyer differs",
            "red": "Invoice reversed, revenue kept", "no_invoice": "Revenue without invoice",
            "no_revenue": "Invoice without revenue", "reversal": "Revenue reversed, no red invoice"}
STATUS = {"match": PASSED, "split": PASSED, "cutoff": WARNING, "amount": FAILED,
          "buyer": FAILED, "red": FAILED, "no_invoice": WARNING, "no_revenue": WARNING,
          "reversal": WARNING}
BASIS = {"number": "凭证摘要或原始单据号列明发票号码", "amount": "客户及金额相同（日期最近）",
         "split": "同一客户 2–3 张发票合计等于凭证金额", "buyer": "金额相同、购买方不同",
         "near": "同一客户、日期最近"}

_SUFFIX = re.compile(r"(股份有限公司|有限责任公司|有限公司|集团|公司)$")


def norm_name(s: str | None) -> str:
    t = unicodedata.normalize("NFKC", str(s or "")[:200])   # no name is longer, a trap may be
    t = re.sub(r"\s", "", UNSEEN.sub("", t)).replace("(", "（").replace(")", "）")
    while True:                         # 华辰科技集团有限公司 -> 华辰科技
        u = _SUFFIX.sub("", t)
        if u == t:
            return t
        t = u


def same_party(a: str | None, b: str | None) -> bool:
    x, y = norm_name(a), norm_name(b)
    return bool(x and y) and (x == y or (min(len(x), len(y)) >= 4 and (x in y or y in x)))


def _d(s: str | None) -> dt.date | None:
    return dt.date.fromisoformat(s[:10]) if s else None


def _days(a: str | None, b: str | None) -> int:
    x, y = _d(a), _d(b)
    return abs((x - y).days) if x and y else 10_000


def revenue_vouchers(lines: list[dict], revenue_lines: list[str], journal: str) -> list[dict]:
    """
    Journal lines -> one row per voucher touching revenue: net revenue credit
    (negative for a reversal), the customer (counterparty on the revenue line,
    else on the voucher's other lines), the text searched for invoice numbers.
    """
    by_v: dict[str, list[dict]] = {}
    for ln in lines:
        by_v.setdefault(ln["voucher_key"], []).append(ln)
    out = []
    for vk, ls in by_v.items():
        rev = [x for x in ls if x.get("fs_line") in revenue_lines]
        if not rev:
            continue
        amt = round(sum((x["credit"] or 0) - (x["debit"] or 0) for x in rev), 2)
        if abs(amt) < TOL:
            continue
        cust = next((x["counterparty"] for x in rev if x.get("counterparty")), None) or next(
            (x["counterparty"] for x in ls if x.get("counterparty")), None)
        text = " ".join(str(x.get(k) or "") for x in ls for k in ("description", "source_doc"))
        top = max(rev, key=lambda x: abs((x["credit"] or 0) - (x["debit"] or 0)))
        out.append({"voucher_key": vk, "voucher_date": ls[0]["voucher_date"], "amount": amt,
                    "customer": cust, "description": top.get("description"),
                    "source_row": top.get("source_row"), "text": text,
                    "in_period": int(bool(ls[0].get("in_period", 1))), "journal": journal})
    return sorted(out, key=lambda v: (v["voucher_date"], v["voucher_key"]))


def _link_reds(invoices: list[dict]) -> dict[str, list[dict]]:
    """blue invoice number -> red invoices set against it."""
    blue = {i["invoice_number"]: i for i in invoices if not i["is_red"]}
    reds: dict[str, list[dict]] = {}
    for r in sorted((i for i in invoices if i["is_red"]), key=lambda i: i["issue_date"] or ""):
        target = r.get("original_number") if r.get("original_number") in blue else None
        if target is None:
            cands = [b for b in blue.values() if same_party(b["buyer_name"], r["buyer_name"])
                     and abs(b["amount_ex_tax"] + r["amount_ex_tax"]) <= TOL
                     and (b["issue_date"] or "") <= (r["issue_date"] or "9999")
                     and b["invoice_number"] not in reds]
            target = cands[-1]["invoice_number"] if cands else None
        if target:
            reds.setdefault(target, []).append(r)
    return reds


def match(vouchers: list[dict], invoices: list[dict], period_start: str, period_end: str,
          other_lines: list[dict] | None = None) -> dict:
    """
    vouchers: revenue_vouchers() of the period journal (and of the subsequent
    journal, journal="期后", used only to explain invoices issued in the
    period); invoices: the company's output invoices. Returns {"rows": one
    per pair or leftover, "summary": counts}.
    """
    reds = _link_reds(invoices)
    blues = [i for i in invoices if not i["is_red"]]
    free_inv = {i["invoice_number"]: i for i in blues}
    pos = [v for v in vouchers if v["amount"] > 0]
    free_v = {v["voucher_key"]: v for v in pos}
    pairs: list[tuple[dict, list[dict], str]] = []

    def take(v, invs, basis):
        pairs.append((v, invs, basis))
        free_v.pop(v["voucher_key"], None)
        for i in invs:
            free_inv.pop(i["invoice_number"], None)

    # 1 invoice number quoted in the voucher
    for v in list(free_v.values()):
        invs = [i for n, i in free_inv.items() if n and n in v["text"]]
        if invs:
            take(v, invs, "number")
    # 2 same customer, same amount, nearest date
    for v in sorted(free_v.values(), key=lambda v: v["voucher_date"]):
        c = [i for i in free_inv.values() if same_party(v["customer"], i["buyer_name"])
             and abs(i["amount_ex_tax"] - v["amount"]) <= TOL]
        if c:
            take(v, [min(c, key=lambda i: _days(v["voucher_date"], i["issue_date"]))], "amount")
    # 3 split invoicing: 2-3 invoices to the customer adding up to the voucher
    for v in sorted(free_v.values(), key=lambda v: v["voucher_date"]):
        c = sorted((i for i in free_inv.values() if same_party(v["customer"], i["buyer_name"])
                    and _days(v["voucher_date"], i["issue_date"]) <= SPLIT_DAYS
                    and 0 < i["amount_ex_tax"] < v["amount"]),
                   key=lambda i: _days(v["voucher_date"], i["issue_date"]))[:12]
        found = next((list(g) for k in (2, 3) for g in itertools.combinations(c, k)
                      if abs(sum(i["amount_ex_tax"] for i in g) - v["amount"]) <= TOL), None)
        if found:
            take(v, found, "split")
    # 4 same amount, different buyer, close dates
    for v in sorted(free_v.values(), key=lambda v: v["voucher_date"]):
        c = [i for i in free_inv.values() if abs(i["amount_ex_tax"] - v["amount"]) <= TOL
             and _days(v["voucher_date"], i["issue_date"]) <= NEAR_DAYS]
        if c:
            take(v, [min(c, key=lambda i: _days(v["voucher_date"], i["issue_date"]))], "buyer")
    # 5 same customer, nearest date, amount differs
    for v in sorted(free_v.values(), key=lambda v: v["voucher_date"]):
        c = [i for i in free_inv.values() if same_party(v["customer"], i["buyer_name"])
             and _days(v["voucher_date"], i["issue_date"]) <= NEAR_DAYS]
        if c:
            take(v, [min(c, key=lambda i: (_days(v["voucher_date"], i["issue_date"]),
                                           abs(i["amount_ex_tax"] - v["amount"])))], "near")

    ps, pe = _d(period_start), _d(period_end)

    def inside(s):
        d = _d(s)
        return bool(d and ps <= d <= pe)

    rows = []
    for v, invs, basis in pairs:
        if not v["in_period"] and all(not inside(i["issue_date"]) for i in invs):
            continue                      # subsequent revenue, subsequent invoice
        ex = round(sum(i["amount_ex_tax"] for i in invs), 2)
        red = [r for i in invs for r in reds.get(i["invoice_number"], [])]
        net = round(ex + sum(r["amount_ex_tax"] for r in red), 2)
        diff = round(v["amount"] - ex, 2)
        cross = [i for i in invs if inside(i["issue_date"]) != bool(v["in_period"])]
        if basis == "buyer":
            kind = "buyer"
            cause = (f"凭证客户“{v['customer'] or '（未注明）'}”，发票购买方“{invs[0]['buyer_name']}”"
                     f"（税号 {invs[0].get('buyer_tax_id') or '未列明'}），金额相同")
        elif abs(diff) > TOL:
            kind = "amount"
            cause = f"收入 {v['amount']:,.2f}，发票不含税金额 {ex:,.2f}，差额 {diff:,.2f}"
        elif red and abs(net) <= TOL:
            back = [x for x in vouchers if x["amount"] < 0 and abs(x["amount"] + ex) <= TOL
                    and same_party(x["customer"], v["customer"])]
            red_txt = "、".join(f"{r['invoice_number']}（{r['issue_date']}）" for r in red)
            if back:
                kind = "match"
                cause = (f"发票已被红字发票 {red_txt} 冲销，收入已于 {back[0]['voucher_date']} "
                         f"{back[0]['voucher_key']} 冲减")
            else:
                kind = "red"
                cause = f"发票已被红字发票 {red_txt} 全额冲销，序时账收入未冲减"
        elif red:
            kind = "amount"
            cause = f"发票已部分红冲，冲销后不含税金额 {net:,.2f}，收入 {v['amount']:,.2f}"
            diff = round(v["amount"] - net, 2)
        elif cross:
            kind = "cutoff"
            i = cross[0]
            cause = (f"收入 {v['voucher_date']} 入账（{'本期' if v['in_period'] else '期后'}），"
                     f"发票 {i['issue_date']} 开具（{'本期' if inside(i['issue_date']) else '期外'}）")
        else:
            kind = "split" if len(invs) > 1 else "match"
            cause = None
        rows.append(_row(kind, v, invs, basis, diff, cause))
    for v in free_v.values():
        if v["in_period"]:
            rows.append(_row("no_invoice", v, [], None, v["amount"],
                             f"未找到购买方为“{v['customer'] or '（未注明）'}”、金额 {v['amount']:,.2f} "
                             f"的销项发票（可能为未开票收入，需取得其他证据）"))
    for v in vouchers:
        if v["amount"] < 0 and v["in_period"]:
            c = [r for r in invoices if r["is_red"] and same_party(v["customer"], r["buyer_name"])
                 and abs(r["amount_ex_tax"] - v["amount"]) <= TOL]
            if c:
                rows.append(_row("match", v, c[:1], "amount", 0.0, None))
            else:
                rows.append(_row("reversal", v, [], None, v["amount"],
                                 f"收入冲减 {v['amount']:,.2f}，未找到对应的红字发票"))
    for i in free_inv.values():
        if inside(i["issue_date"]):
            red = reds.get(i["invoice_number"], [])
            if red and abs(i["amount_ex_tax"] + sum(r["amount_ex_tax"] for r in red)) <= TOL:
                continue                  # issued and fully reversed, no revenue: nets off
            rows.append(_row("no_revenue", None, [i], None, -i["amount_ex_tax"],
                             _hint(i, other_lines)))
    order = {FAILED: 0, WARNING: 1, PASSED: 2}
    rows.sort(key=lambda r: (order[r["status"]], r["voucher_date"] or r["invoice_date"] or ""))
    summ = {k: sum(1 for r in rows if r["kind"] == k) for k in KINDS}
    summ["vouchers"] = sum(1 for v in vouchers if v["in_period"])
    summ["invoices"] = sum(1 for i in invoices if inside(i["issue_date"]))
    summ["revenue"] = round(sum(v["amount"] for v in vouchers if v["in_period"]), 2)
    summ["invoiced"] = round(sum(i["amount_ex_tax"] for i in invoices
                                 if inside(i["issue_date"])), 2)
    return {"rows": rows, "summary": summ}


def _hint(i: dict, other_lines: list[dict] | None) -> str:
    base = (f"发票 {i['invoice_number']}（{i['issue_date']}，购买方 {i['buyer_name']}，不含税 "
            f"{i['amount_ex_tax']:,.2f}）在序时账中未找到对应收入")
    for ln in other_lines or []:
        amt = abs((ln.get("credit") or 0) - (ln.get("debit") or 0))
        if same_party(ln.get("counterparty"), i["buyer_name"]) and min(
                abs(amt - i["amount_ex_tax"]), abs(amt - (i["amount_inc_tax"] or 0))) <= TOL:
            return (base + f"；序时账 {ln['voucher_key']}（{ln['voucher_date']}）"
                    f"{ln.get('account_name') or ln['account_code']} 有同一单位、同一金额的记录")
    return base + "（可能为未入账收入、预收款开票或序时账不完整）"


def _row(kind: str, v: dict | None, invs: list[dict], basis: str | None, diff: float,
         cause: str | None) -> dict:
    return {"kind": kind, "status": STATUS[kind], "kind_name": KINDS[kind],
            "voucher_key": v["voucher_key"] if v else None,
            "voucher_date": v["voucher_date"] if v else None,
            "journal": v["journal"] if v else None,
            "customer": v["customer"] if v else None,
            "revenue": v["amount"] if v else None,
            "source_row": v["source_row"] if v else None,
            "description": v["description"] if v else None,
            "invoice_numbers": "、".join(i["invoice_number"] for i in invs) or None,
            "invoice_date": invs[0]["issue_date"] if invs else None,
            "buyer": invs[0]["buyer_name"] if invs else None,
            "invoice_ex_tax": round(sum(i["amount_ex_tax"] for i in invs), 2) if invs else None,
            "invoice_tax": round(sum(i["tax"] or 0 for i in invs), 2) if invs else None,
            "invoice_inc_tax": round(sum(i["amount_inc_tax"] or 0 for i in invs), 2)
            if invs else None,
            "difference": diff, "basis": BASIS.get(basis) if basis else None, "cause": cause}


def results(rows: list[dict], summary: dict) -> list[dict]:
    """Rows -> X-11 check results (one per exception, one summary row when any agree)."""
    out = []
    for r in rows:
        if r["status"] == PASSED:
            continue
        out.append({"check_id": CHECK_ID, "check_name": CHECK_NAME, "status": r["status"],
                    "method": r["kind_name"],
                    "account_code": r["voucher_key"] or f"发票 {r['invoice_numbers']}",
                    "field": r["invoice_numbers"] or r["kind_name"],
                    "expected": r["revenue"], "actual": r["invoice_ex_tax"],
                    "difference": r["difference"], "source_row": r["source_row"],
                    "cause": r["cause"]})
    ok = summary["match"] + summary["split"]
    if ok or not out:
        out.append({"check_id": CHECK_ID, "check_name": CHECK_NAME, "status": PASSED,
                    "method": "收入与销项发票逐笔核对",
                    "cause": f"{ok} 笔收入凭证与发票一致（本期收入凭证 {summary['vouchers']} 笔、"
                             f"本期发票 {summary['invoices']} 张）"})
    return out
