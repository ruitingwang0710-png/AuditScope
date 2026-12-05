"""
ingest/trial_balance.py - Standardise a client trial balance
============================================================
Turns the data rows under a recognised header into standard trial-balance
lines (DATA_MODEL.md "tb_lines"), keeping the sheet row of every line and
recording how every field was obtained:

  client      read from a client column
  calculated  derived by the system (net balance; debit / credit split of a
              one-column balance)
  missing     not in the file - left empty, never filled with a made-up value

Balances arrive in three shapes and are all reduced to net = debit - credit:
  * separate debit and credit columns            期初借方 / 期初贷方
  * one amount column plus a direction column    期初方向 借 / 期初余额 100
  * one signed column                            SAP, or 金蝶 with 余额方向
Rows that are not accounts - blank rows, repeated headers, 合计 / 小计 rows,
signatures under the table, optionally hidden rows - are excluded and listed
with the reason. Amounts are converted to yuan from the confirmed unit.
"""
from __future__ import annotations

import re
from typing import Any

from .amounts import (AmountError, UNIT_FACTORS, is_blank, looks_numeric, norm_text,
                      parse_amount, parse_direction, to_yuan)
from .header import AMOUNT_FIELDS, norm_label

DEBIT_POSITIVE, CREDIT_POSITIVE = "debit_positive", "credit_positive"
_TOTAL_RE = re.compile(r"合\s*计|总\s*计|小\s*计|^total|grandtotal|^sum$", re.I)
_FOOTER_RE = re.compile(r"制表|审核人|复核人|打印|记账人|财务负责人|会计主管|第\s*\d+\s*页|"
                        r"printed|preparedby", re.I)


def _code(v: Any) -> tuple[str, bool]:
    """Account code as text; True if it was stored as a number in Excel."""
    if isinstance(v, bool) or v is None:
        return "", False
    if isinstance(v, int):
        return str(v), True
    if isinstance(v, float):
        return (str(int(v)) if v.is_integer() else repr(v)), True
    return norm_text(v).replace(" ", ""), False


def _net(row: list, mapping: dict, time: str, unit: str, convention: str,
         issues: list, rown: int) -> tuple[float | None, float | None, float | None, str]:
    """(debit, credit, net, how) for opening / closing; how in client/calculated/missing."""
    def amt(field):
        col = mapping.get(field)
        if col is None or col >= len(row):
            return None
        try:
            return to_yuan(parse_amount(row[col]), unit)
        except AmountError as e:
            issues.append({"source_row": rown, "field": field, "severity": "Error",
                           "message": f"无法识别的金额 {e}"})
            return None

    dr_f, cr_f, bal_f = f"{time}_debit", f"{time}_credit", f"{time}_balance"
    if dr_f in mapping and cr_f in mapping:
        dr, cr = amt(dr_f) or 0.0, amt(cr_f) or 0.0
        return dr, cr, round(dr - cr, 2), "client"
    if bal_f in mapping:
        x = amt(bal_f)
        if x is None:
            x = 0.0
        sign = None
        for dfield in (f"{time}_direction", "nature_direction"):
            if dfield in mapping:
                try:
                    sign = parse_direction(row[mapping[dfield]]
                                           if mapping[dfield] < len(row) else None)
                except ValueError as e:
                    issues.append({"source_row": rown, "field": dfield,
                                   "severity": "Error", "message": str(e)})
                if sign is not None:
                    break
        if sign is None:
            sign = 1 if convention == DEBIT_POSITIVE else -1
        elif sign == 0:
            if x:
                issues.append({"source_row": rown, "field": bal_f, "severity": "Warning",
                               "message": f"方向为“平”但金额为 {x:,.2f}"})
            sign = 1
        net = round(sign * x, 2)
        return max(net, 0.0), max(-net, 0.0), net, "calculated"
    return None, None, None, "missing"


def standardise(rows: list[list], header_end: int, mapping: dict[str, int],
                labels: list[str] | None = None, unit: str = "元",
                convention: str = DEBIT_POSITIVE, hidden_rows: set[int] | None = None,
                exclude_hidden: bool = False) -> dict:
    """
    rows: raw sheet grid; header_end: 0-based index of the last header row;
    mapping: {standard field: column index} (confirmed by the user).
    Returns {"lines", "excluded", "issues", "field_sources", "stats"}.
    """
    if unit not in UNIT_FACTORS:
        raise ValueError(f"Choose the amount unit (one of {', '.join(UNIT_FACTORS)})")
    for f in ("account_code", "account_name"):
        if f not in mapping:
            raise ValueError(f"Map the {f} column first")
    labels = labels or []
    head_code = norm_label(labels[mapping["account_code"]]) if labels else ""
    head_name = norm_label(labels[mapping["account_name"]]) if labels else ""
    hidden_rows = hidden_rows or set()
    lines, excluded, issues = [], [], []
    numeric_codes = 0
    entity_col = mapping.get("entity_name")
    last_entity = None

    def text(row, f):
        col = mapping.get(f)
        return norm_text(row[col]) if col is not None and col < len(row) else ""

    for i in range(header_end + 1, len(rows)):
        row, rown = rows[i], i + 1
        code, was_num = _code(row[mapping["account_code"]]
                              if mapping["account_code"] < len(row) else None)
        name = text(row, "account_name")
        amounts_present = any(
            mapping.get(f) is not None and mapping[f] < len(row) and not is_blank(row[mapping[f]])
            for f in AMOUNT_FIELDS)
        preview = " | ".join(norm_text(v) for v in row if norm_text(v))[:120]
        if not code and not name and not amounts_present:
            continue                                            # blank row
        if exclude_hidden and rown in hidden_rows:
            excluded.append({"source_row": rown, "reason": "隐藏行（已按设置排除）",
                             "preview": preview})
            continue
        if (head_code and norm_label(code) == head_code) or (
                head_name and norm_label(name) == head_name and not amounts_present):
            excluded.append({"source_row": rown, "reason": "重复表头", "preview": preview})
            continue
        if _TOTAL_RE.search(code) or (not code and _TOTAL_RE.search(name)):
            excluded.append({"source_row": rown, "reason": "合计/小计行", "preview": preview})
            continue
        numeric_present = any(
            mapping.get(f) is not None and mapping[f] < len(row) and looks_numeric(row[mapping[f]])
            for f in AMOUNT_FIELDS)
        if _FOOTER_RE.search(preview) and not numeric_present:
            excluded.append({"source_row": rown, "reason": "表尾签字/打印信息",
                             "preview": preview})
            continue
        if not code:
            excluded.append({"source_row": rown, "reason": "缺少科目编码", "preview": preview})
            issues.append({"source_row": rown, "field": "account_code", "severity": "Warning",
                           "message": f"第 {rown} 行有金额或名称但没有科目编码，未导入"})
            continue
        numeric_codes += was_num
        line: dict[str, Any] = {"source_row": rown, "account_code": code,
                                "account_name": name}
        for f in ("account_level", "parent_code", "currency", "auxiliary"):
            v = text(row, f)
            line[f if f != "account_level" else "client_level"] = v or None
        if entity_col is not None:
            ent = text(row, "entity_name")
            if ent:
                last_entity = ent
            line["entity_name"] = ent or last_entity
        for t in ("opening", "closing"):
            dr, cr, net, how = _net(row, mapping, t, unit, convention, issues, rown)
            line[f"{t}_debit"], line[f"{t}_credit"], line[f"{t}_net"] = dr, cr, net
            line[f"_{t}_how"] = how
        for t in ("period", "ytd"):
            for side in ("debit", "credit"):
                col = mapping.get(f"{t}_{side}")
                if col is None:
                    line[f"{t}_{side}"] = None
                    continue
                try:
                    v = parse_amount(row[col]) if col < len(row) else None
                    line[f"{t}_{side}"] = to_yuan(v, unit) if v is not None else 0.0
                except AmountError as e:
                    issues.append({"source_row": rown, "field": f"{t}_{side}",
                                   "severity": "Error", "message": f"无法识别的金额 {e}"})
                    line[f"{t}_{side}"] = None
        lines.append(line)

    if numeric_codes:
        issues.append({"source_row": None, "field": "account_code", "severity": "Warning",
                       "message": f"{numeric_codes} 个科目编码在 Excel 中以数字存储，前导零或"
                                  f"小数点后的零可能已丢失，请核对"})
    sources = {}
    for f in ("account_code", "account_name", "account_level", "parent_code", "currency",
              "auxiliary", "entity_name", "period_debit", "period_credit", "ytd_debit",
              "ytd_credit"):
        col = mapping.get(f)
        sources[f] = ({"source": "client", "column": labels[col] if labels and col <
                       len(labels) else col} if col is not None else {"source": "missing"})
    for t in ("opening", "closing"):
        hows = {ln[f"_{t}_how"] for ln in lines} or {"missing"}
        how = hows.pop() if len(hows) == 1 else "client"
        cols = [mapping[f] for f in (f"{t}_debit", f"{t}_credit", f"{t}_balance",
                                     f"{t}_direction", "nature_direction") if f in mapping]
        cols_lbl = [labels[c] if labels and c < len(labels) else c for c in cols]
        if how == "client":
            sources[f"{t}_debit"] = sources[f"{t}_credit"] = {"source": "client",
                                                             "column": cols_lbl}
            sources[f"{t}_net"] = {"source": "calculated", "rule": "借方 - 贷方"}
        elif how == "calculated":
            sources[f"{t}_net"] = {"source": "client", "column": cols_lbl,
                                   "rule": "按方向列/科目方向/符号约定确定借贷"}
            sources[f"{t}_debit"] = sources[f"{t}_credit"] = {
                "source": "calculated", "rule": "由单列余额拆分"}
        else:
            for k in ("debit", "credit", "net"):
                sources[f"{t}_{k}"] = {"source": "missing"}
    for ln in lines:
        ln.pop("_opening_how", None)
        ln.pop("_closing_how", None)
    return {"lines": lines, "excluded": excluded, "issues": issues,
            "field_sources": sources,
            "stats": {"rows_after_header": len(rows) - header_end - 1,
                      "lines": len(lines), "excluded": len(excluded),
                      "errors": sum(1 for x in issues if x["severity"] == "Error")}}
