"""
ingest/journal.py - Recognise and standardise a client journal (序时账)
======================================================================
PRC finance systems export the journal (序时账 / 凭证明细 / 记账凭证列表) with
one row per entry line: date, voucher word and number (记-12, 转-3), line
number, account, 摘要, debit / credit (or one amount + 借/贷), counterparty and
other auxiliary dimensions, and the preparer / reviewer / poster.

  recognise_fields   journal columns -> standard fields, with confidence
  standardise        grid -> entry lines keeping file row, voucher and line

Voucher numbers restart every month in most systems, so a voucher is
identified by (accounting period, voucher word, voucher number), never by the
number alone. Nothing here knows about auditing standards.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from .amounts import (AmountError, UNIT_FACTORS, YEARS, looks_numeric, norm_text, parse_amount,
                      parse_direction)
from .header import norm_label

JOURNAL_FIELDS = {
    "entity_name": "公司名称", "period": "会计期间", "voucher_date": "凭证日期",
    "voucher_type": "凭证类别（字）", "voucher_no": "凭证号 / 凭证字号", "line_no": "分录行号",
    "account_code": "科目编码", "account_name": "科目名称", "description": "摘要",
    "debit": "借方金额", "credit": "贷方金额", "amount": "金额（单列）", "direction": "借贷方向",
    "currency": "币种", "fc_amount": "原币金额", "rate": "汇率",
    "customer": "客户", "supplier": "供应商", "auxiliary": "辅助核算 / 核算维度",
    "department": "部门", "project": "项目", "cost_center": "成本中心",
    "preparer": "制单人", "reviewer": "审核人", "poster": "过账人 / 记账人",
    "attachments": "附件数", "source_doc": "来源单据编号",
}
JOURNAL_FIELDS_EN = {
    "entity_name": "Entity", "period": "Accounting period", "voucher_date": "Voucher date",
    "voucher_type": "Voucher type", "voucher_no": "Voucher number", "line_no": "Line no.",
    "account_code": "Account code", "account_name": "Account name",
    "description": "Description", "debit": "Debit", "credit": "Credit",
    "amount": "Amount (one column)", "direction": "Dr/Cr", "currency": "Currency",
    "fc_amount": "Foreign-currency amount", "rate": "Exchange rate", "customer": "Customer",
    "supplier": "Supplier", "auxiliary": "Auxiliary dimension", "department": "Department",
    "project": "Project", "cost_center": "Cost centre", "preparer": "Prepared by",
    "reviewer": "Reviewed by", "poster": "Posted by", "attachments": "Attachments",
    "source_doc": "Source document",
}
# (field, regex on the normalised label) - first match wins, so order matters
_PATTERNS = [
    ("voucher_date", r"^(凭证)?日期$|^记账日期$|^制单日期$|^业务日期$|postingdate|^date$|docdate"),
    ("period", r"^(会计)?期间$|^月份$|^period$|^fiscalperiod$"),
    ("voucher_no", r"凭证字号|凭证号|凭证编号|^字号$|voucher|documentno|docno|^doc\.?no|belegnr"),
    ("voucher_type", r"凭证类别|凭证类型|凭证字$|^类别$|^字$|doctype|documenttype"),
    ("line_no", r"分录号|分录行|行号|^序号$|lineitem|^item$|^line$"),
    ("account_code", r"科目编码|科目代码|科目编号|^科目号$|account(code|no)|glaccount|^account$"),
    ("account_name", r"科目名称|^会计科目$|^科目$|accountname|accountdescription"),
    ("description", r"^摘要$|摘要|^说明$|^备注$|description|^text$|narrative"),
    ("debit", r"^借方(金额)?$|借方本位币|借方金额|^debit|debitamount|^dr$"),
    ("credit", r"^贷方(金额)?$|贷方本位币|贷方金额|^credit|creditamount|^cr$"),
    ("direction", r"^方向$|借贷方向|^借贷$|^dr/cr$|^d/c$"),
    ("fc_amount", r"原币|外币金额|amountindoccurr|fcamount"),
    ("amount", r"^金额$|本位币金额|^amount$|amountinlocal|^本币金额$"),
    ("rate", r"^汇率$|exchangerate|^rate$"),
    ("currency", r"^币种$|^币别$|^货币$|currency|^crcy$"),
    ("customer", r"^客户(名称)?$|customer"),
    ("supplier", r"^供应商(名称)?$|vendor|supplier"),
    ("auxiliary", r"辅助核算|核算维度|核算项目|往来单位|^往来$|对方单位|counterparty"),
    ("department", r"^部门$|department"),
    ("project", r"^项目$|project"),
    ("cost_center", r"成本中心|costcent"),
    ("preparer", r"制单|录入人|^编制人$|enteredby|createdby|preparer"),
    ("reviewer", r"审核|复核|approv|reviewer"),
    ("poster", r"过账|记账人|posted"),
    ("attachments", r"附件|附单据"),
    ("source_doc", r"来源单据|业务单据|单据编号|单据号|reference|^ref$"),
    ("entity_name", r"^公司(名称)?$|账套|核算单位|companycode|^company$|^entity$"),
]
REQUIRED = ["voucher_date", "voucher_no", "account_code"]
_HEAD_WORDS = re.compile(r"合计|总计|本月合计|本年累计|小计|制表|打印|审核人[:：]|主管")


def recognise_fields(labels: list[str]) -> dict[str, dict]:
    """{field: {"col", "label", "confidence"}}; each field and column used once."""
    out: dict[str, dict] = {}
    used: set[int] = set()
    for field, pat in _PATTERNS:
        for j, label in enumerate(labels):
            t = norm_label(label.split("|")[-1]) if label else ""
            full = norm_label(label)
            if j in used or not t:
                continue
            if re.search(pat, t, re.I) or re.search(pat, full, re.I):
                out[field] = {"col": j, "label": label,
                              "confidence": 0.95 if re.fullmatch(pat.split("|")[0], t) else 0.8}
                used.add(j)
                break
    return out


def required_missing(mapping: dict) -> list[str]:
    miss = [f for f in REQUIRED if f not in mapping]
    if not ({"debit", "credit"} <= set(mapping) or "amount" in mapping):
        miss.append("debit/credit")
    if "account_name" not in mapping and "account_code" in mapping:
        pass                                   # a name is useful, not required
    return miss


def _date(v: Any) -> str | None:
    """A day as text, None when it is not one or not in a year anybody keeps books of."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and 20000 < float(v) < 80000:      # Excel serial
        return (dt.date(1899, 12, 30) + dt.timedelta(days=int(v))).isoformat()
    s = norm_text(v)
    m = (re.match(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", s)
         or re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s))
    if not m or int(m[1]) not in YEARS:
        return None
    try:
        return dt.date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    except ValueError:
        return None


def _voucher(vtype: str, vno: str) -> tuple[str, str, int | None]:
    """('记', '记-12', 12) from '记' + '12', '记-0012', '记账凭证 12', '12'."""
    s = norm_text(vno)
    t = norm_text(vtype)
    m = re.match(r"^\s*([^\d\s-]+)?\s*[-－—_ ]?\s*(\d+)\s*$", s)
    if m and len(m[2]) <= 15:                      # more is no number a voucher can have
        word = (t or (m[1] or "")).replace("凭证", "").replace("字", "").strip() or "记"
        num = int(m[2])
        return word, f"{word}-{num}", num
    word = t.replace("凭证", "").replace("字", "") or "记"
    return word, f"{word}-{s}" if s else "", None


def _code(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return norm_text(v).replace(" ", "")


def standardise(rows: list[list], header_end: int, mapping: dict[str, int],
                unit: str = "元", period: tuple[str, str] | None = None) -> dict:
    """
    rows: raw sheet grid; mapping: {field: column} confirmed by the user;
    period: (start, end) of the journal, used to label lines outside it.
    Returns {"lines", "excluded", "issues", "stats"}. Amounts in yuan; for each
    line debit and credit are both >= 0 except red-ink (negative) entries,
    which keep their sign as the client posted them.
    """
    if unit not in UNIT_FACTORS:
        raise ValueError(f"unknown amount unit {unit!r}")
    miss = required_missing(mapping)
    if miss:
        raise ValueError("必需字段尚未映射：" + "、".join(miss))
    f = UNIT_FACTORS[unit]
    lines, excluded, issues = [], [], []
    last_date = last_vno = last_vtype = None

    def cell(row, k):
        col = mapping.get(k)
        return row[col] if col is not None and col < len(row) else None

    for i in range(header_end + 1, len(rows)):
        row, rown = rows[i], i + 1
        if not any(norm_text(v) for v in row):
            continue
        preview = " ".join(norm_text(v) for v in row if norm_text(v))
        code = _code(cell(row, "account_code"))
        if not code:
            if _HEAD_WORDS.search(preview) or not any(looks_numeric(v) for v in row):
                excluded.append({"source_row": rown, "reason": "合计行、表尾或空白行",
                                 "text": preview[:60]})
            else:
                issues.append({"source_row": rown, "severity": "Warning", "field": "account_code",
                               "message": "有金额但没有科目编码，未导入"})
            continue
        if _HEAD_WORDS.search(preview) and not code[:1].isdigit():
            excluded.append({"source_row": rown, "reason": "合计行", "text": preview[:60]})
            continue
        # some systems print the date / voucher only on a voucher's first line
        date = _date(cell(row, "voucher_date")) or (
            last_date if not norm_text(cell(row, "voucher_no")) else None)
        vno_raw = norm_text(cell(row, "voucher_no")) or (last_vno or "")
        vtype_raw = norm_text(cell(row, "voucher_type")) or (
            last_vtype if not norm_text(cell(row, "voucher_no")) else "") or ""
        if date is None:
            issues.append({"source_row": rown, "severity": "Error", "field": "voucher_date",
                           "message": f"凭证日期无法识别：{norm_text(cell(row, 'voucher_date'))!r}"})
            continue
        last_date, last_vno, last_vtype = date, vno_raw, vtype_raw
        word, vkey, vnum = _voucher(vtype_raw, vno_raw)
        try:
            if "debit" in mapping and "credit" in mapping:
                d = parse_amount(cell(row, "debit")) or 0.0
                c = parse_amount(cell(row, "credit")) or 0.0
            else:
                amt = parse_amount(cell(row, "amount")) or 0.0
                side = parse_direction(cell(row, "direction")) if "direction" in mapping else None
                if side is None:
                    side = 1 if amt >= 0 else -1
                    amt = abs(amt)
                d, c = (amt, 0.0) if side >= 0 else (0.0, amt)
            fc = parse_amount(cell(row, "fc_amount")) if "fc_amount" in mapping else None
        except (AmountError, ValueError) as e:
            issues.append({"source_row": rown, "severity": "Error", "field": "amount",
                           "message": f"金额无法解析：{e}"})
            continue
        d, c = round(d * f, 2), round(c * f, 2)
        per = norm_text(cell(row, "period"))
        pm = re.search(r"(\d{4})\D{0,2}(\d{1,2})", per) if per else None
        period_key = f"{pm[1]}-{int(pm[2]):02d}" if pm else date[:7]
        cp = (norm_text(cell(row, "customer")) or norm_text(cell(row, "supplier"))
              or norm_text(cell(row, "auxiliary")))
        att = cell(row, "attachments")
        try:
            att = int(float(att)) if att not in (None, "") else None
        except (TypeError, ValueError, OverflowError):
            att = None
        if att is not None and abs(att) > 1e9:
            att = None
        ln = {
            "source_row": rown, "voucher_date": date, "period": period_key,
            "voucher_type": word, "voucher_no": vnum, "voucher_key": f"{period_key} {vkey}",
            "line_no": norm_text(cell(row, "line_no")) or None,
            "account_code": code, "account_name": norm_text(cell(row, "account_name")) or None,
            "description": norm_text(cell(row, "description")) or None,
            "debit": d, "credit": c, "net": round(d - c, 2),
            "currency": norm_text(cell(row, "currency")) or None,
            "fc_amount": round(fc, 2) if fc is not None else None,
            "rate": parse_amount(cell(row, "rate")) if "rate" in mapping else None,
            "counterparty": cp or None,
            "department": norm_text(cell(row, "department")) or None,
            "project": norm_text(cell(row, "project")) or None,
            "preparer": norm_text(cell(row, "preparer")) or None,
            "reviewer": norm_text(cell(row, "reviewer")) or None,
            "poster": norm_text(cell(row, "poster")) or None,
            "attachments": att,
            "source_doc": norm_text(cell(row, "source_doc")) or None,
            "in_period": 1,
        }
        if period and not (period[0] <= date <= period[1]):
            ln["in_period"] = 0
        lines.append(ln)
    vouchers = {ln["voucher_key"] for ln in lines}
    stats = {"lines": len(lines), "vouchers": len(vouchers),
             "debit": round(sum(ln["debit"] for ln in lines), 2),
             "credit": round(sum(ln["credit"] for ln in lines), 2),
             "out_of_period": sum(1 for ln in lines if not ln["in_period"]),
             "excluded": len(excluded), "issues": len(issues)}
    return {"lines": lines, "excluded": excluded, "issues": issues, "stats": stats}
