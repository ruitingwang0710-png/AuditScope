"""
engines/fs_mapping.py - Trial balance -> financial statement lines (P0)
======================================================================
Client account -> reference account -> statement line (一般企业财务报表格式,
data/reference/fs_lines.csv). Rules, all deterministic and traceable:

  no double counting   amounts start from first-level accounts; a sub-account
                       mapped to a different line moves its own balance from
                       its parent's line to its line (a sub-tree override)
  contra accounts      累计折旧 / 坏账准备 … carry credit balances and so reduce
                       the line they belong to - no absolute values
  P&L basis            before 结转损益 the P&L balances are the year's amounts
                       and are also added to 未分配利润 so the balance sheet
                       balances; after 结转 the year's amounts come from the
                       natural side of 本年累计 (revenue: credits, expenses:
                       debits) - stated on screen, because reversals posted
                       on the other side would be missed
  reclassification     receivable / payable / tax accounts whose sub-accounts
                       or auxiliary rows carry the opposite balance are
                       grossed up to the opposite line (应收账款 credit
                       balances -> 合同负债 …); without that detail the line is
                       marked 待确认, never guessed
  current portion      long-term loans, bonds, leases: the part due within a
                       year cannot be read from a trial balance - marked
                       待确认 while the balance is not zero

Sign convention: net = debit - credit. A line's amount = net x sign, where
sign is +1 for debit-natural lines (assets, expenses) and -1 for the others.
Output is the system's mapping of the trial balance, not the client's
financial statements and not audited figures.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

PL = "损益"
UNMAPPED_LINE = "（未映射）"
TOL = 0.01
RECLASS = {   # line: (opposite balance looked for, line it belongs to)
    "应收账款": (-1, "合同负债"), "预付款项": (-1, "应付账款"),
    "其他应收款": (-1, "其他应付款"), "应付账款": (1, "预付款项"),
    "预收款项": (1, "应收账款"), "合同负债": (1, "应收账款"),
    "其他应付款": (1, "其他应收款"), "应交税费": (1, "其他流动资产"),
}
# a line whose detail may belong elsewhere: (keyword in a sub-account name, proper line)
DETAIL_HINTS = {"管理费用": ("研发", "研发费用")}
CURRENT_PORTION = {"长期借款", "应付债券", "租赁负债", "长期应付款", "长期应收款",
                   "债权投资", "其他债权投资"}
OK, PENDING, UNCONFIRMED = "已确认", "待确认", "映射未确认"


def _f(v: Any) -> float:
    try:
        return 0.0 if v is None else float(v)
    except (TypeError, ValueError):
        return 0.0


def _index(lines: list[dict]):
    """Account row per code (not its auxiliary rows) and children per row index."""
    by_code: dict[str, int] = {}
    for i, ln in enumerate(lines):
        if ln["account_code"] not in by_code or not ln.get("auxiliary"):
            by_code[ln["account_code"]] = i
    kids = defaultdict(list)
    for i, ln in enumerate(lines):
        p = ln.get("parent_code")
        if p and p in by_code and by_code[p] != i:
            kids[by_code[p]].append(i)
    return by_code, kids


def pl_closed(lines: list[dict], category: dict[str, str]) -> bool:
    """True if the P&L accounts were closed to 本年利润 (zero balances, movements)."""
    pl = [ln for ln in lines if not ln.get("parent_code")
          and category.get(ln["account_code"]) == PL]
    if not pl:
        return False
    zero = all(abs(_f(ln.get("closing_net"))) < TOL for ln in pl)
    moved = any(_f(ln.get("ytd_debit")) or _f(ln.get("ytd_credit")) or
                _f(ln.get("period_debit")) or _f(ln.get("period_credit")) for ln in pl)
    return zero and moved


def build_statements(lines: list[dict], eff_map: dict[str, dict], ref_by_id: dict,
                     fs_ref: list[dict]) -> dict:
    """
    lines: TB lines with tree fields; eff_map: coa_mapping.effective_mappings
    (+ optional "fs_line" override per code); ref_by_id: reference chart by
    std_id; fs_ref: statement lines. Returns lines, totals, reclass, notes.
    """
    fs_meta = {r["line"]: r for r in fs_ref}

    def info(ln):
        m = eff_map.get(ln["account_code"]) or {}
        ref = ref_by_id.get(m.get("std_id")) or {}
        line = m.get("fs_line") or ref.get("fs_line") or UNMAPPED_LINE
        return m, ref, line

    category = {ln["account_code"]: info(ln)[1].get("category") for ln in lines}
    closed = pl_closed(lines, category)
    basis = "ytd" if closed else "closing"

    def value(ln, when="closing"):
        m, ref, line = info(ln)
        if ref.get("category") != PL:
            return _f(ln.get(f"{when}_net"))
        if when == "opening":
            return _f(ln.get("opening_net")) if not closed else 0.0
        if not closed:
            return _f(ln.get("closing_net"))
        dr = ln.get("ytd_debit") if ln.get("ytd_debit") is not None else ln.get("period_debit")
        cr = ln.get("ytd_credit") if ln.get("ytd_credit") is not None else ln.get(
            "period_credit")
        return -_f(cr) if ref.get("normal_side") == "贷" else _f(dr)

    by_code, kids = _index(lines)
    buckets: dict[str, dict] = defaultdict(lambda: {"net": 0.0, "opening_net": 0.0,
                                                    "accounts": [], "flags": [],
                                                    "unconfirmed": 0})

    def put(line, ln, sign=1, note=None):
        b = buckets[line]
        b["net"] += sign * value(ln)
        b["opening_net"] += sign * value(ln, "opening")
        m, ref, _ = info(ln)
        if sign > 0:
            b["accounts"].append(f"{ln['account_code']} {ln.get('account_name') or ''}"
                                 + (f" [{ln['auxiliary']}]" if ln.get("auxiliary") else ""))
            if m.get("status") != "Confirmed":         # own or inherited mapping
                b["unconfirmed"] += 1
        if note:
            b["flags"].append(note)

    def walk(i, line):
        for j in kids.get(i, []):
            child_line = info(lines[j])[2]
            if child_line != line:
                put(line, lines[j], -1)
                put(child_line, lines[j], 1, f"子科目 {lines[j]['account_code']} 单独列示于"
                                             f"“{child_line}”（自“{line}”转出）")
            walk(j, child_line)

    tops = [i for i, ln in enumerate(lines) if not ln.get("parent_code")]
    for i in tops:
        line = info(lines[i])[2]
        put(line, lines[i], 1)
        walk(i, line)

    notes = []
    pl_net = sum(value(lines[i]) for i in tops if category.get(lines[i]["account_code"]) == PL)
    pl_open = sum(value(lines[i], "opening") for i in tops
                  if category.get(lines[i]["account_code"]) == PL)
    if not closed and (abs(pl_net) > TOL or abs(pl_open) > TOL):
        b = buckets["未分配利润"]
        b["net"] += pl_net
        b["opening_net"] += pl_open
        b["flags"].append(f"含当期未结转损益 {-pl_net:,.2f}（系统计算：损益类科目余额并入未分配利润）")
        notes.append("损益类科目尚未结转：利润表金额取损益类科目期末余额，并将其净额计入资产负债表"
                     "“未分配利润”。")
    elif closed:
        notes.append("损益类科目已结转：利润表金额按本年累计发生额的正常方向取数（收入取贷方、费用取"
                     "借方）。如存在记入相反方向的冲销、退回，请人工复核。")

    # reclassification of opposite balances, from sub-accounts / auxiliary rows
    reclass = []
    for i in tops:
        ln = lines[i]
        _m, ref_i, line = info(ln)
        if line not in RECLASS or category.get(ln["account_code"]) == PL or \
                ref_i.get("contra") in (1, "1"):
            continue                    # contra accounts (坏账准备) carry the other side
        side, target = RECLASS[line]
        sub = []

        def collect(k):
            ch = kids.get(k, [])
            if not ch:
                sub.append(lines[k])
            for c in ch:
                if info(lines[c])[2] == line:
                    collect(c)
        if kids.get(i):
            collect(i)
            opp = [x for x in sub if _f(x.get("closing_net")) * side > TOL]
            amt = round(sum(_f(x.get("closing_net")) for x in opp), 2)
            if opp:
                buckets[line]["net"] -= amt
                buckets[target]["net"] += amt
                buckets[target]["accounts"].append(f"重分类自 {ln['account_code']} "
                                                   f"{ln.get('account_name') or ''}")
                msg = (f"{ln['account_code']} {ln.get('account_name')}: {len(opp)} 个明细"
                       f"{'借' if side > 0 else '贷'}方余额 {abs(amt):,.2f} 重分类至“{target}”")
                buckets[line]["flags"].append("系统重分类（需确认）: " + msg)
                buckets[target]["flags"].append("系统重分类（需确认）: " + msg)
                reclass.append({"from_line": line, "to_line": target, "amount": abs(amt),
                                "account": f"{ln['account_code']} {ln.get('account_name')}",
                                "details": [f"{x['account_code']} {x.get('account_name') or ''}"
                                            + (f" [{x['auxiliary']}]" if x.get('auxiliary')
                                               else "") for x in opp]})
        elif _f(ln.get("closing_net")) * side > TOL:
            buckets[line]["flags"].append(
                f"待确认: {ln['account_code']} {ln.get('account_name')} 余额方向与报表项目相反，"
                f"缺少明细，暂无法判断是否应重分类至“{target}”")

    for i, ln in enumerate(lines):
        m, ref, line = info(ln)
        if ref.get("needs_detail") in (1, "1") and abs(_f(ln.get("closing_net"))) > TOL and \
                not ln.get("parent_code"):
            if line in CURRENT_PORTION or ref.get("fs_line") in CURRENT_PORTION:
                buckets[line]["flags"].append(f"待确认: {ln['account_code']} "
                                              f"{ln.get('account_name')} - {ref.get('note')}")
            elif line in DETAIL_HINTS:
                kw, proper = DETAIL_HINTS[line]
                hits, stack = [], list(kids.get(i, []))
                while stack:
                    j = stack.pop()
                    stack.extend(kids.get(j, []))
                    if kw in (lines[j].get("account_name") or "") and info(lines[j])[2] == line \
                            and abs(_f(lines[j].get("closing_net")) or value(lines[j])) > TOL:
                        hits.append(f"{lines[j]['account_code']} {lines[j].get('account_name')}")
                if hits:
                    buckets[line]["flags"].append(
                        f"待确认: {'、'.join(hits)} 仍列示于“{line}”，可能应列示于“{proper}”")
            elif line not in RECLASS and ref.get("note"):
                buckets[line]["flags"].append(f"待确认: {ln['account_code']} "
                                              f"{ln.get('account_name')} - {ref.get('note')}")

    out = []
    for line, b in buckets.items():
        meta = fs_meta.get(line, {"statement": "?", "section": "未映射", "order": 9999,
                                  "sign": 1, "category": None, "line_en": "Unmapped"})
        sign = int(meta.get("sign") or 1)
        if abs(b["net"]) < TOL and abs(b["opening_net"]) < TOL and not b["accounts"]:
            continue
        pending = any(f.startswith(("待确认", "系统重分类")) for f in b["flags"])
        status = (PENDING if pending or line == UNMAPPED_LINE else
                  UNCONFIRMED if b["unconfirmed"] else OK)
        out.append({"statement": meta["statement"], "section": meta["section"],
                    "line": line, "line_en": meta.get("line_en"),
                    "order": int(meta["order"]), "category": meta.get("category"),
                    "amount": round(b["net"] * sign, 2),
                    "opening_amount": round(b["opening_net"] * sign, 2),
                    "net": round(b["net"], 2), "status": status,
                    "accounts": b["accounts"], "flags": list(dict.fromkeys(b["flags"]))})
    out.sort(key=lambda r: (r["order"], r["line"]))
    return {"lines": out, "totals": totals(out), "reclass": reclass, "notes": notes,
            "pl_basis": basis}


def totals(rows: list[dict]) -> dict:
    """Balance-sheet and income-statement totals from statement lines (nets)."""
    def net(pred):
        return round(sum(r["net"] for r in rows if pred(r)), 2)
    def bs(cat):
        return lambda r: r["statement"] == "BS" and r["category"] == cat
    assets, liab, equity = net(bs("Asset")), -net(bs("Liability")), -net(bs("Equity"))
    is_ = lambda sec: (lambda r: r["statement"] == "IS" and r["section"] in sec)  # noqa: E731
    op = -net(is_({"营业收入", "营业成本及费用", "其他收益及损失"}))
    pbt = op - net(is_({"营业外收支"}))
    tax = net(is_({"所得税"}))
    revenue = next((r["amount"] for r in rows if r["line"] == "营业收入"), 0.0)
    costs = round(sum(r["amount"] for r in rows if r["statement"] == "IS" and
                      r["section"] == "营业成本及费用"), 2)
    unmapped = net(lambda r: r["line"] == UNMAPPED_LINE)
    return {"资产总计": assets, "负债合计": liab, "所有者权益合计": equity,
            "负债和所有者权益总计": round(liab + equity, 2),
            "资产负债差额": round(assets - liab - equity, 2),
            "营业收入": revenue, "营业成本及期间费用": costs, "营业利润": round(op, 2),
            "利润总额": round(pbt, 2), "所得税费用": tax, "净利润": round(pbt - tax, 2),
            "未映射净额": unmapped}


def benchmark_candidates(tot: dict, source: str) -> list[dict]:
    """Candidate materiality benchmarks from statement totals (user chooses)."""
    rows = [("PBT", "利润总额", "利润总额"), ("Revenue", "营业收入", "营业收入"),
            ("Assets", "资产总额", "资产总计"), ("Equity", "净资产", "所有者权益合计"),
            ("Expenses", "营业成本及期间费用", "营业成本及期间费用")]
    return [{"benchmark_type": b, "benchmark": label, "amount": tot.get(key, 0.0),
             "source": source} for b, label, key in rows]
