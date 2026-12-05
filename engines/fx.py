"""
engines/fx.py - Translating a foreign operation's statements (P1)
=================================================================
企业会计准则第19号——外币折算 (第十二条) for statements of a foreign operation:

  assets and liabilities         spot rate at the balance-sheet date
  equity, except 未分配利润        spot rate when the items arose (historical)
  income and expenses            spot rate on the transaction dates, or a rate
                                 that approximates it determined on a
                                 systematic and rational basis (an average rate)
  difference                     presented in other comprehensive income
                                 (其他综合收益, 外币报表折算差额)

未分配利润 in RMB = opening 未分配利润 in RMB (from last year's translated
statements) + this year's net profit at the income-statement rate. When the
opening RMB amount is not given, the historical rate is used and the result is
flagged as an approximation. Rates are entered by the auditor with their
source; nothing is fetched. Pure functions.
"""
from __future__ import annotations

from .fs_mapping import totals

OCI_LINE = "其他综合收益"
RE_LINE = "未分配利润"


def translate(st: dict, closing: float, average: float, historical: float,
              opening_rate: float | None = None, opening_re_cny: float | None = None
              ) -> dict:
    """
    st: fs_mapping.build_statements output in the functional currency.
    Returns a statements dict in RMB with "fx" details and "flags".
    """
    for name, r in (("期末汇率", closing), ("平均汇率", average), ("历史汇率", historical)):
        if not r or r <= 0:
            raise ValueError(f"请填写{name}（大于 0）")
    op_rate = opening_rate or closing
    flags = []
    if not opening_rate:
        flags.append("未提供上年末汇率：期初余额按期末汇率折算，仅供比较参考")
    t_fc = st["totals"]
    np_fc = t_fc.get("净利润", 0.0)
    out_lines = []
    for ln in st["lines"]:
        new = dict(ln)
        if ln["statement"] == "IS":
            rate, how = average, "平均汇率"
        elif ln.get("category") in ("Asset", "Liability"):
            rate, how = closing, "期末汇率"
        elif ln["line"] == RE_LINE:
            new["rate_basis"] = "期初人民币金额 + 本年净利润 × 平均汇率"
            out_lines.append(new)
            continue
        else:
            rate, how = historical, "历史汇率"
        new["amount"] = round(ln["amount"] * rate, 2)
        new["net"] = round(ln["net"] * rate, 2)
        new["opening_amount"] = round((ln.get("opening_amount") or 0.0) * (
            op_rate if ln.get("category") in ("Asset", "Liability") else historical), 2)
        new["rate_basis"] = how
        out_lines.append(new)
    is_lines = [x for x in out_lines if x["statement"] == "IS"]
    np_cny = round(totals(is_lines + [])["净利润"], 2) if is_lines else round(np_fc * average, 2)
    re_line = next((x for x in out_lines if x["line"] == RE_LINE), None)
    re_fc = next((x["amount"] for x in st["lines"] if x["line"] == RE_LINE), 0.0)
    open_re_fc = re_fc - np_fc
    if opening_re_cny is None:
        opening_re_cny = round(open_re_fc * historical, 2)
        flags.append("未提供期初未分配利润的人民币金额：按历史汇率近似折算")
    re_cny = round(opening_re_cny + np_cny, 2)
    if re_line is None:
        re_line = {"statement": "BS", "section": "所有者权益", "line": RE_LINE,
                   "category": "Equity", "order": 699, "amount": 0.0, "net": 0.0,
                   "opening_amount": 0.0, "status": "已确认", "accounts": [], "flags": []}
        out_lines.append(re_line)
    re_line["amount"], re_line["net"] = re_cny, -re_cny
    re_line["opening_amount"] = round(opening_re_cny, 2)
    # the balancing figure is the translation difference
    t = totals(out_lines)
    diff = round(t["资产总计"] - t["负债合计"] - t["所有者权益合计"], 2)
    oci = next((x for x in out_lines if x["line"] == OCI_LINE), None)
    if oci is None:
        oci = {"statement": "BS", "section": "所有者权益", "line": OCI_LINE, "category": "Equity",
               "order": 696, "amount": 0.0, "net": 0.0, "opening_amount": 0.0,
               "status": "已确认", "accounts": [], "flags": []}
        out_lines.append(oci)
    oci["amount"] = round(oci["amount"] + diff, 2)
    oci["net"] = round(oci["net"] - diff, 2)
    oci["flags"] = list(oci.get("flags") or []) + [f"含外币报表折算差额 {diff:,.2f}"]
    out_lines.sort(key=lambda x: (x["statement"] != "BS", x.get("order", 0)))
    return {**st, "lines": out_lines, "totals": totals(out_lines), "flags": flags,
            "fx": {"closing": closing, "average": average, "historical": historical,
                   "opening_rate": op_rate, "translation_difference": diff,
                   "net_profit_fc": np_fc, "net_profit_cny": np_cny,
                   "opening_re_cny": opening_re_cny}}
