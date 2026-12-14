"""
engines/consolidation.py - Checks on the client's consolidation (P2)
====================================================================
The system does not prepare the consolidation. It reads what the client's
consolidation team prepared (workpaper, adjustment and elimination entries,
intercompany detail) and checks it against the trial balances the auditor
received (CAS 33 / CSA 1401):

  X-07  each company column of the workpaper vs that company's current trial
        balance mapped to statement lines (foreign companies translated with
        the auditor's rates); an older TB version that agrees is named
  X-08  the workpaper's own arithmetic: sum of companies = 汇总数; 汇总数 +
        adjustments + eliminations = 合并数; consolidated balance sheet
        balances (an unbalanced company column is named)
  X-09  every entry balances; per line, the workpaper's adjustment and
        elimination columns = the entries
  X-10  what the received data says should be eliminated vs what the client
        eliminated: investment vs subsidiary equity, intercompany balances and
        sales, unrealised profit in inventory, non-controlling interests

The six layers kept apart (spec, Step 3): company data as received, after
corrected audit adjustments, the pre-elimination sum, consolidation
adjustments, eliminations, and the consolidated figures recomputed from the
client's entries. Amounts per line are "net" (debit positive) internally and
"amount" (as presented) on screen. Recomputations are reference figures for
the auditor's questions to the client, never a conclusion. Pure functions.
"""
from __future__ import annotations

import re
from collections import defaultdict

from .cross_checks import line_of, norm
from .tb_checks import FAILED, INSUFFICIENT, NA, PASSED, WARNING

CHECKS = {"X-07": "单体数据与合并底稿勾稽", "X-08": "合并底稿内部勾稽",
          "X-09": "合并调整及抵销分录勾稽", "X-10": "内部往来、交易及权益抵销完整性"}
CHECKS_EN = {"X-07": "Company data vs consolidation workpaper",
             "X-08": "Workpaper arithmetic", "X-09": "Entries vs workpaper",
             "X-10": "Completeness of eliminations"}
TOL = 1.0
RE_LINE = "未分配利润"
NCI_LINE, NCI_PL_LINE = "少数股东权益", "少数股东损益"
# lines a consolidated statement has and a company statement does not
CONSOL_LINES = [
    {"statement": "BS", "section": "所有者权益", "line": NCI_LINE,
     "line_en": "Non-controlling interests", "order": 509, "sign": -1, "category": "Equity"},
    {"statement": "IS", "section": "净利润归属", "line": NCI_PL_LINE,
     "line_en": "Profit attributable to non-controlling interests", "order": 851, "sign": 1,
     "category": "Attribution"},
]
TOTAL_ROWS = {"资产总计", "资产合计", "负债合计", "所有者权益合计", "股东权益合计",
              "所有者权益（或股东权益）合计", "负债和所有者权益总计", "负债和所有者权益合计",
              "负债和股东权益总计", "负债及所有者权益合计", "流动资产合计", "非流动资产合计",
              "流动负债合计", "非流动负债合计", "营业总收入", "营业总成本", "营业利润",
              "利润总额", "净利润", "综合收益总额", "归属于母公司所有者权益合计",
              "归属于母公司股东权益合计", "归属于母公司所有者的净利润",
              "归属于母公司股东的净利润", "其他综合收益的税后净额"}
ADJ, ELIM = "合并调整", "合并抵销"
CATEGORIES = [("少数股东", r"少数股东"), ("未实现损益", r"未实现"),
              ("权益抵销", r"长期股权投资|所有者权益|股东权益|权益抵销|长投"),
              ("往来抵销", r"债权债务|往来|应收应付"),
              ("交易抵销", r"内部交易|购销|内部销售|收入|成本|内部采购")]
IC_ASSET_LINES = {"应收账款", "应收票据", "预付款项", "其他应收款", "长期应收款", "合同资产"}
IC_LIAB_LINES = {"应付账款", "应付票据", "预收款项", "合同负债", "其他应付款", "长期应付款"}


def _r(check, status, method, **kw) -> dict:
    return {"check_id": check, "check_name": CHECKS[check], "status": status,
            "method": method, "account_code": kw.get("account_code"),
            "field": kw.get("field"), "expected": kw.get("expected"),
            "actual": kw.get("actual"), "difference": kw.get("difference"),
            "source_row": kw.get("source_row"), "cause": kw.get("cause")}


# ----------------------------------------------------------------- lines
def line_meta(fs_ref: list[dict]) -> dict[str, dict]:
    out = {r["line"]: dict(r) for r in fs_ref}
    for r in CONSOL_LINES:
        out.setdefault(r["line"], dict(r))
    return out


def is_total(label: str) -> bool:
    n = norm(label)
    return n in {norm(t) for t in TOTAL_ROWS} or bool(re.search(r"合计$|总计$", n))


def match_line(label: str, meta: dict[str, dict]) -> str | None:
    return line_of(label, set(meta))


def sign(line: str, meta: dict[str, dict]) -> int:
    return int((meta.get(line) or {}).get("sign") or 1)


def _z(x: float) -> float:
    """Rounded to the cent, without a negative zero ('-0.00' on screen)."""
    return round(x, 2) + 0.0


def to_net(line: str, amount: float, meta: dict) -> float:
    return _z(amount * sign(line, meta))


def to_amount(line: str, net: float, meta: dict) -> float:
    return _z(net * sign(line, meta))


def _is_pl(line: str, meta: dict) -> bool:
    return (meta.get(line) or {}).get("statement") == "IS"


def classify_entry(entry_type: str, description: str, lines: list[str]) -> tuple[str, str]:
    """(kind, category): kind 合并调整 / 合并抵销 from the client's type text."""
    t = f"{entry_type} {description}"
    kind = ADJ if ("调整" in entry_type and not re.search(r"抵销|抵消", entry_type)) else ELIM
    if not entry_type and "调整" in description and not re.search(r"抵销|抵消", description):
        kind = ADJ
    for cat, pat in CATEGORIES:
        if re.search(pat, t):
            return kind, cat
    joined = " ".join(lines)
    if NCI_LINE in joined or NCI_PL_LINE in joined:
        return kind, "少数股东"
    if "长期股权投资" in joined:
        return kind, "权益抵销"
    return kind, "其他"


def entry_effects(entries: list[dict], meta: dict, kind: str | None = None
                  ) -> dict[str, float]:
    """
    Net effect per line of the entries (debit positive). An entry line on the
    income statement also moves 未分配利润 by the same net amount, so the
    balance sheet stays balanced (the workpaper's linkage of profit to RE).
    """
    out: dict[str, float] = defaultdict(float)
    for e in entries:
        if kind and e.get("kind") != kind:
            continue
        line = e.get("line")
        if not line:
            continue
        net = float(e.get("debit") or 0) - float(e.get("credit") or 0)
        out[line] += net
        if _is_pl(line, meta):
            out[RE_LINE] += net
    return {k: round(v, 2) for k, v in out.items()}


def statement_totals(net_by_line: dict[str, float], meta: dict) -> dict:
    """Totals of a consolidated set of nets (NCI inside equity, not in profit)."""
    def s(pred):
        return round(sum(v for k, v in net_by_line.items() if pred(meta.get(k) or {})), 2)
    assets = s(lambda m: m.get("statement") == "BS" and m.get("category") == "Asset")
    liab = -s(lambda m: m.get("statement") == "BS" and m.get("category") == "Liability")
    equity = -s(lambda m: m.get("statement") == "BS" and m.get("category") == "Equity")
    nci = _z(-net_by_line.get(NCI_LINE, 0.0))
    op = -s(lambda m: m.get("statement") == "IS" and m.get("section") in
            ("营业收入", "营业成本及费用", "其他收益及损失"))
    pbt = op - s(lambda m: m.get("statement") == "IS" and m.get("section") == "营业外收支")
    tax = s(lambda m: m.get("statement") == "IS" and m.get("section") == "所得税")
    np_ = round(pbt - tax, 2)
    nci_pl = _z(net_by_line.get(NCI_PL_LINE, 0.0))
    return {"资产总计": assets, "负债合计": liab, "所有者权益合计": equity,
            "其中：少数股东权益": nci, "归属于母公司所有者权益合计": round(equity - nci, 2),
            "资产负债差额": round(assets - liab - equity, 2), "利润总额": round(pbt, 2),
            "净利润": np_, "其中：少数股东损益": nci_pl,
            "归属于母公司所有者的净利润": round(np_ - nci_pl, 2)}


# ----------------------------------------------------------------- workpaper rows
def resolve_rows(rows: list[dict], meta: dict) -> list[dict]:
    """Tag each workpaper row with its statement line or as a total row."""
    out = []
    for r in rows:
        r = dict(r)
        r["is_total"] = is_total(r["label"])
        r["line"] = None if r["is_total"] else match_line(r["label"], meta)
        out.append(r)
    return out


def wp_column_nets(rows: list[dict], meta: dict, col: str) -> dict[str, float]:
    out: dict[str, float] = defaultdict(float)
    for r in rows:
        if r.get("line") and r.get(col) is not None:
            out[r["line"]] += to_net(r["line"], r[col], meta)
    return dict(out)


def wp_entity_nets(rows: list[dict], meta: dict) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in rows:
        if not r.get("line"):
            continue
        for ent, amt in (r.get("entities") or {}).items():
            out[ent][r["line"]] += to_net(r["line"], amt, meta)
    return {e: dict(v) for e, v in out.items()}


def _bs_gap(nets: dict[str, float], meta: dict) -> float:
    return round(sum(v for k, v in nets.items()
                     if (meta.get(k) or {}).get("statement") == "BS"), 2)


# ----------------------------------------------------------------- X-07
def check_entity_columns(rows: list[dict], meta: dict, system: dict[str, dict],
                         older: dict[str, list[tuple[str, dict[str, float]]]] | None = None,
                         tol: float = TOL) -> list[dict]:
    """
    system: {entity: {"nets": {line: net}, "label": "本期科目余额表 v2"}} from
    the current trial balances; older: {entity: [(label, nets)]} earlier
    versions. One result per company column (and per differing line).
    """
    older = older or {}
    wp = wp_entity_nets(rows, meta)
    unmatched = [r for r in rows if not r.get("line") and not r.get("is_total")
                 and (r.get("entities") or r.get("consolidated"))]
    out = []
    for r in unmatched:
        out.append(_r("X-07", WARNING, "底稿项目对应到报表项目", account_code=r["label"],
                      source_row=r.get("source_row"),
                      cause=f"合并底稿项目“{r['label']}”无法对应到报表项目，未参与勾稽"))
    for ent, nets in sorted(wp.items()):
        sys_ = system.get(ent)
        if sys_ is None:
            out.append(_r("X-07", INSUFFICIENT, "单体列 vs 科目余额表", account_code=ent,
                          cause=f"{ent}：没有可比较的科目余额表（未导入或外币公司尚未录入折算汇率）"))
            continue
        diffs = []
        for line in sorted(set(nets) | set(sys_["nets"]),
                           key=lambda k: (meta.get(k) or {}).get("order", 9999)):
            a, b = nets.get(line, 0.0), sys_["nets"].get(line, 0.0)
            if abs(a - b) > tol:
                diffs.append((line, to_amount(line, b, meta), to_amount(line, a, meta)))
        if not diffs:
            out.append(_r("X-07", PASSED, f"单体列 vs {sys_['label']}", account_code=ent,
                          cause=f"{ent}：{len(nets)} 个报表项目与“{sys_['label']}”一致"))
            continue
        match = next((lab for lab, n in older.get(ent, [])
                      if all(abs(nets.get(k, 0.0) - n.get(k, 0.0)) <= tol
                             for k in set(nets) | set(n))), None)
        note = (f"；底稿该列与“{match}”一致，可能按旧版余额表编制" if match else "")
        for line, exp, act in diffs:
            out.append(_r("X-07", FAILED, f"单体列 vs {sys_['label']}",
                          account_code=f"{ent} / {line}", field=line, expected=exp, actual=act,
                          difference=round(act - exp, 2),
                          cause=f"{ent} {line}：合并底稿 {act:,.2f}，“{sys_['label']}” {exp:,.2f}"
                                + note))
    return out


# ----------------------------------------------------------------- X-08
def check_workpaper(rows: list[dict], meta: dict, tol: float = TOL) -> list[dict]:
    out = []
    lines = [r for r in rows if r.get("line")]
    bad_sum, bad_cons = [], []
    for r in lines:
        ents = r.get("entities") or {}
        if r.get("aggregate") is not None and ents:
            s = round(sum(ents.values()), 2)
            if abs(s - r["aggregate"]) > tol:
                bad_sum.append(r)
                out.append(_r("X-08", FAILED, "各公司列之和 = 汇总数", account_code=r["line"],
                              expected=s, actual=r["aggregate"],
                              difference=round(r["aggregate"] - s, 2),
                              source_row=r.get("source_row"),
                              cause=f"{r['line']}：各公司合计 {s:,.2f}，汇总数 {r['aggregate']:,.2f}"))
        if r.get("consolidated") is not None:
            base = r["aggregate"] if r.get("aggregate") is not None else sum(ents.values())
            sg = sign(r["line"], meta)
            exp = round(base + sg * (r["adj_dr"] - r["adj_cr"] + r["elim_dr"] - r["elim_cr"]),
                        2)
            if abs(exp - r["consolidated"]) > tol:
                bad_cons.append(r)
                out.append(_r("X-08", FAILED, "汇总数 ± 调整 ± 抵销 = 合并数",
                              account_code=r["line"], expected=exp, actual=r["consolidated"],
                              difference=round(r["consolidated"] - exp, 2),
                              source_row=r.get("source_row"),
                              cause=f"{r['line']}：按汇总数及调整、抵销计算 {exp:,.2f}，"
                                    f"底稿合并数 {r['consolidated']:,.2f}"))
    # balance sheet balances, company by company and consolidated
    gaps = {e: _bs_gap(n, meta) for e, n in wp_entity_nets(rows, meta).items()}
    unbalanced = {e: g for e, g in gaps.items() if abs(g) > tol}
    cons = wp_column_nets(rows, meta, "consolidated")
    gap = _bs_gap(cons, meta) if cons else None
    if gap is not None and abs(gap) > tol:
        src = ("；不平衡来自单体列：" + "、".join(f"{e} {g:,.2f}" for e, g in unbalanced.items())
               if unbalanced else "")
        out.append(_r("X-08", FAILED, "合并数资产负债表平衡（资产 = 负债 + 所有者权益）",
                      account_code="资产负债表", expected=0.0, actual=gap, difference=gap,
                      cause=f"合并数资产减负债和所有者权益差 {gap:,.2f}{src}"))
    elif unbalanced:
        out.append(_r("X-08", WARNING, "单体列资产负债表平衡", account_code="资产负债表",
                      cause="单体列不平衡：" + "、".join(f"{e} {g:,.2f}"
                                                   for e, g in unbalanced.items())))
    if not lines:
        return [_r("X-08", INSUFFICIENT, "合并底稿内部勾稽", cause="未读取到报表项目行")]
    if not any(x["status"] == FAILED for x in out):
        out.append(_r("X-08", PASSED, "汇总数、合并数及平衡关系",
                      cause=f"{len(lines)} 行：各公司之和、汇总数 ± 调整 ± 抵销 = 合并数，"
                            f"合并资产负债表平衡"))
    return out


# ----------------------------------------------------------------- X-09
def check_entries(entries: list[dict], rows: list[dict] | None, meta: dict,
                  tol: float = TOL) -> list[dict]:
    out = []
    if not entries:
        return [_r("X-09", INSUFFICIENT, "合并调整及抵销分录", cause="未读取到分录")]
    by_no: dict[str, list[dict]] = defaultdict(list)
    for e in entries:
        by_no[e.get("entry_no") or "（无编号）"].append(e)
    for no, ls in by_no.items():
        dr = round(sum(float(x["debit"] or 0) for x in ls), 2)
        cr = round(sum(float(x["credit"] or 0) for x in ls), 2)
        if abs(dr - cr) > tol:
            out.append(_r("X-09", FAILED, "每笔分录借贷平衡", account_code=no, expected=dr,
                          actual=cr, difference=round(dr - cr, 2),
                          source_row=ls[0].get("source_row"),
                          cause=f"分录 {no}：借方 {dr:,.2f}，贷方 {cr:,.2f}"))
    for e in entries:
        if not e.get("line"):
            out.append(_r("X-09", WARNING, "分录项目对应到报表项目", account_code=e["label"],
                          source_row=e.get("source_row"),
                          cause=f"分录 {e.get('entry_no')} 的“{e['label']}”无法对应到报表项目"))
    if rows:
        for kind, dr_col, cr_col in ((ADJ, "adj_dr", "adj_cr"), (ELIM, "elim_dr", "elim_cr")):
            exp = entry_effects(entries, meta, kind)
            got: dict[str, float] = defaultdict(float)
            for r in rows:
                if r.get("line"):
                    got[r["line"]] += r[dr_col] - r[cr_col]
            for line in sorted(set(exp) | set(got),
                               key=lambda k: (meta.get(k) or {}).get("order", 9999)):
                a, b = round(got.get(line, 0.0), 2), exp.get(line, 0.0)
                if abs(a - b) > tol:
                    note = ("（未分配利润行按损益类分录的净影响联动）" if line == RE_LINE else "")
                    out.append(_r("X-09", FAILED, f"底稿{kind}列（借减贷）= 分录合计",
                                  account_code=f"{kind} / {line}", field=line, expected=b,
                                  actual=a, difference=round(a - b, 2),
                                  cause=f"{line}：底稿{kind} {a:,.2f}，分录合计 {b:,.2f}{note}"))
    if not any(x["status"] == FAILED for x in out):
        out.append(_r("X-09", PASSED, "分录借贷平衡；底稿调整及抵销列与分录一致",
                      cause=f"{len(by_no)} 笔分录、{len(entries)} 行"
                            + ("" if rows else "（尚未导入合并底稿，未与底稿比较）")))
    return out


# ----------------------------------------------------------------- six layers
def layers(raw: dict[str, dict[str, float]], adjusted: dict[str, dict[str, float]],
           entries: list[dict], meta: dict, client_consolidated: dict[str, float] | None
           ) -> dict:
    """
    raw / adjusted: {entity: {line: net}} (layers 1 and 2, consolidated
    entities only, in RMB). Returns rows per line with the six layers and the
    client's 合并数, plus totals of each layer.
    """
    sum1, sum2 = defaultdict(float), defaultdict(float)
    for nets in raw.values():
        for k, v in nets.items():
            sum1[k] += v
    for nets in adjusted.values():
        for k, v in nets.items():
            sum2[k] += v
    adj = entry_effects(entries, meta, ADJ)
    elim = entry_effects(entries, meta, ELIM)
    cons = defaultdict(float)
    for src in (sum2, adj, elim):
        for k, v in src.items():
            cons[k] += v
    keys = set(sum1) | set(sum2) | set(adj) | set(elim) | set(client_consolidated or {})
    rows = []
    for k in sorted(keys, key=lambda x: ((meta.get(x) or {}).get("statement", "Z"),
                                          (meta.get(x) or {}).get("order", 9999))):
        m = meta.get(k) or {}
        # a line the client's workpaper does not show is zero in its 合并数
        cli = (None if client_consolidated is None else client_consolidated.get(k, 0.0))
        row = {"statement": m.get("statement", "?"), "line": k, "order": m.get("order", 9999),
               "raw": to_amount(k, sum1.get(k, 0.0), meta),
               "audit_adj": to_amount(k, sum2.get(k, 0.0) - sum1.get(k, 0.0), meta),
               "pre_elim": to_amount(k, sum2.get(k, 0.0), meta),
               "consol_adj": to_amount(k, adj.get(k, 0.0), meta),
               "elim": to_amount(k, elim.get(k, 0.0), meta),
               "consolidated": to_amount(k, cons.get(k, 0.0), meta),
               "client": None if cli is None else to_amount(k, cli, meta)}
        row["difference"] = (None if cli is None else
                             _z(row["client"] - row["consolidated"]))
        if any(abs(v or 0) > 0.005 for kk, v in row.items()
               if kk not in ("statement", "line", "order")):
            rows.append(row)
    return {"rows": rows,
            "totals": {"raw": statement_totals(dict(sum1), meta),
                       "pre_elim": statement_totals(dict(sum2), meta),
                       "consolidated": statement_totals(dict(cons), meta),
                       "client": statement_totals(client_consolidated, meta)
                       if client_consolidated else None}}


# ----------------------------------------------------------------- X-10
def _mentions(e: dict, name: str, aliases: dict[str, set[str]]) -> bool:
    text = norm(f"{e.get('entities') or ''} {e.get('description') or ''}")
    return any(a and a in text for a in aliases.get(name, {norm(name)}))


def expected_eliminations(*, parent: str, subsidiaries: list[dict],
                          investments: dict[str, float], sub_nets: dict[str, dict[str, float]],
                          ic_pairs: list[dict], ic_sales: list[dict], entries: list[dict],
                          aliases: dict[str, set[str]], meta: dict, tol: float = TOL) -> dict:
    """
    subsidiaries: [{"entity_name", "ownership" (effective %, None if unknown)}]
    consolidated by the parent; investments: {subsidiary: parent's long-term
    equity investment in it}; sub_nets: {subsidiary: {line: net}} (RMB, after
    corrected audit adjustments); ic_pairs: [{"company_a", "a_records",
    "company_b", "b_records", "a_lines", "b_lines"}] intercompany balances
    (net, debit positive); ic_sales: [{"seller", "buyer", "amount", "cost",
    "unsold"}]; entries: the client's entries with line / kind / category;
    aliases: {entity: normalised names it may appear under}.
    Returns {"rows": expectation rows, "results": X-10 results}.
    """
    rows = []

    def ents(*names):
        return [e for e in entries if all(_mentions(e, n, aliases) for n in names)]

    def booked(es, line, side):
        return round(sum(float(e.get(side) or 0) for e in es if e.get("line") == line), 2)

    def add(item, basis, expected, client, why_missing, who, line):
        diff = _z(client - expected)
        status = (PASSED if abs(diff) <= tol else FAILED)
        cause = (f"{item}：按客户资料应为 {expected:,.2f}，客户分录 {client:,.2f}"
                 + (f"，差额 {diff:,.2f}" if status == FAILED else ""))
        if status == FAILED and abs(client) <= tol:
            cause = f"{item}：{why_missing}（参考金额 {expected:,.2f}）"
        rows.append({"item": item, "who": who, "line": line, "basis": basis,
                     "expected": round(expected, 2), "client": client, "difference": diff,
                     "status": status, "cause": cause})

    # investment in each subsidiary vs its equity (cost eliminated, NCI recognised)
    for s in subsidiaries:
        name = s["entity_name"]
        inv = investments.get(name)
        es = ents(name)
        if inv is not None and abs(inv) > tol:
            add(f"{name} 长期股权投资抵销", "母公司长期股权投资明细科目余额", inv,
                booked(es, "长期股权投资", "credit"),
                "未见抵销对该公司长期股权投资的分录", name, "长期股权投资")
        own = s.get("ownership")
        nets = sub_nets.get(name)
        if own is not None and own < 100 - 1e-6 and nets is not None:
            share = (100 - own) / 100
            equity = -_bs_equity(nets, meta)
            np_ = statement_totals(nets, meta)["净利润"]
            add(f"{name} 少数股东权益", f"（1 − 持股 {own:g}%）× 子公司期末所有者权益 "
                f"{equity:,.2f}", round(share * equity, 2),
                round(booked(es, NCI_LINE, "credit") - booked(es, NCI_LINE, "debit"), 2),
                "未确认少数股东权益", name, NCI_LINE)
            add(f"{name} 少数股东损益", f"（1 − 持股 {own:g}%）× 子公司本年净利润 {np_:,.2f}",
                round(share * np_, 2),
                round(booked(es, NCI_PL_LINE, "debit") - booked(es, NCI_PL_LINE, "credit"), 2),
                "未确认少数股东损益", name, NCI_PL_LINE)
    # intercompany balances: each side removed in full (in-transit items adjusted)
    for p in ic_pairs:
        a, b = p["company_a"], p["company_b"]
        es = ents(a, b)
        for who, net, lines in ((a, p["a_records"], p.get("a_lines") or []),
                                (b, p["b_records"], p.get("b_lines") or [])):
            if abs(net) <= tol:
                continue
            other = b if who == a else a
            if net > 0:        # receivable side: credited on the receivable lines
                got = sum(booked(es, ln, "credit") - booked(es, ln, "debit")
                          for ln in IC_ASSET_LINES)
            else:              # payable side: debited on the payable lines
                got = sum(booked(es, ln, "debit") - booked(es, ln, "credit")
                          for ln in IC_LIAB_LINES)
            add(f"{who} 对 {other} 的内部往来", f"{who} 记录的余额（{'、'.join(lines) or '往来'}）",
                abs(net), round(got, 2), "缺少抵销分录", f"{who} ↔ {other}",
                "、".join(lines) or "内部往来")
    # intercompany sales and unrealised profit
    by_pair: dict[tuple[str, str], dict] = defaultdict(lambda: {"amount": 0.0, "up": 0.0,
                                                                "unknown": False})
    for t in ic_sales:
        k = (t["seller"], t["buyer"])
        by_pair[k]["amount"] += float(t["amount"] or 0)
        if t.get("unsold"):
            if t.get("cost") is None or not t.get("amount"):
                by_pair[k]["unknown"] = True
            else:
                margin = (float(t["amount"]) - float(t["cost"])) / float(t["amount"])
                by_pair[k]["up"] += float(t["unsold"]) * margin
    for (seller, buyer), v in by_pair.items():
        es = ents(seller, buyer)
        add(f"{seller} 向 {buyer} 的内部销售", "集团内部交易明细：交易金额", v["amount"],
            booked(es, "营业收入", "debit"), "未见抵销内部销售收入的分录",
            f"{seller} → {buyer}", "营业收入")
        if v["up"] > tol:
            add(f"{seller} 售予 {buyer} 期末未实现利润", "期末结存 × 销售方毛利率",
                round(v["up"], 2), round(booked(es, "存货", "credit")
                                         - booked(es, "存货", "debit"), 2),
                "未见抵销存货中未实现内部销售利润的分录", f"{seller} → {buyer}", "存货")
        elif v["unknown"]:
            rows.append({"item": f"{seller} 售予 {buyer} 期末未实现利润", "who":
                         f"{seller} → {buyer}", "line": "存货", "basis": "缺少销售方成本",
                         "expected": None, "client": None, "difference": None,
                         "status": INSUFFICIENT,
                         "cause": "交易明细有期末结存但缺少销售方成本，无法计算未实现利润"})
    results = []
    for r in rows:
        if r["status"] != PASSED:
            results.append(_r("X-10", r["status"], r["basis"], account_code=r["item"],
                              field=r["line"], expected=r["expected"], actual=r["client"],
                              difference=r["difference"], cause=r["cause"]))
    if not entries:
        results = [_r("X-10", INSUFFICIENT, "抵销完整性", cause="未导入合并调整及抵销分录")]
    elif not rows:
        results = [_r("X-10", NA, "抵销完整性", cause="未识别到需要抵销的投资、往来或交易")]
    elif not results:
        results = [_r("X-10", PASSED, "按客户资料重算的抵销参考金额 vs 客户分录",
                      cause=f"{len(rows)} 项一致")]
    if not ic_sales:
        results.append(_r("X-10", INSUFFICIENT, "内部交易及未实现利润",
                          cause="未导入集团内部交易明细：内部销售及未实现利润的抵销未检查"))
    return {"rows": rows, "results": results}


def _bs_equity(nets: dict[str, float], meta: dict) -> float:
    return round(sum(v for k, v in nets.items()
                     if (meta.get(k) or {}).get("statement") == "BS"
                     and (meta.get(k) or {}).get("category") == "Equity"), 2)
