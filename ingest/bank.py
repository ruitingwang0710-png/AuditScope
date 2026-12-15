"""
ingest/bank.py - Read bank statements (银行流水), V4.4
=====================================================
Fields follow the CICPA audit data standard for bank statements,
T/CICPA 0104—2023 《注册会计师审计数据规范 银行流水》 (issued and effective
2023-03-27): the 19 data elements of 银行流水 Bank_Transaction, element names
as in its XML schema (Appendix A, namespace
https://www.cicpa.org.cn/2023/audit_data/XMLSchema/BANK).

Two inputs:
  online-banking exports  Excel / CSV with the bank's own headers; the header
                          row is found by the bank field names it holds, the
                          account printed above it (账号 / 户名 / 起止日期) is read
  CICPA XML               <BANK><Bank_Transaction>... as in the standard;
                          DOCTYPE / entity declarations are refused

In a bank statement 借方 is money paid out and 贷方 money received (the
bank's view; the standard: Credit 流入金额, Debit 流出金额) - the opposite of
the company's own books. Amounts are in yuan as the bank prints them.
Nothing here knows about auditing standards.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from .amounts import AmountError, looks_numeric, norm_text, parse_amount
from .header import norm_label
from .journal import _date

STANDARD = "T/CICPA 0104—2023"
NAMESPACE = "https://www.cicpa.org.cn/2023/audit_data/XMLSchema/BANK"
MAX_XML = 50 * 1024 * 1024

# key: (中文名称 as in the standard, XML element, required by the standard)
FIELDS = {
    "date": ("交易日期", "Date", True),
    "time": ("交易时间", "Time", False),
    "account_name": ("本方名称", "Account_Name", True),
    "account_number": ("本方账号", "Account_Number", True),
    "bank_name": ("本方银行", "Bank_Name", True),
    "certificate": ("本方证件号", "Certificate_Number", False),
    "counterparty": ("对方名称", "Counterparty_Name", True),
    "counterparty_account": ("对方账号", "Counterparty_Account_Number", True),
    "counterparty_bank": ("对方银行", "Counterparty_Bank_Name", True),
    "counterparty_cert": ("对方证件号", "Counterparty_Certificate_Number", False),
    "txn_type": ("交易类型", "Transaction_Type", False),
    "summary": ("摘要", "Summary", False),
    "currency": ("币种", "Currency", False),
    "inflow": ("流入金额", "Credit", True),
    "outflow": ("流出金额", "Debit", True),
    "balance": ("交易后余额", "Balance", True),
    "serial": ("交易流水号", "Transaction_Serial_Number", True),
    "reference": ("参考资料", "Reference_Material", False),
    "remark": ("备注", "Remark", False),
}
# columns some exports use instead of separate inflow / outflow
EXTRA = {"amount": ("交易金额（单列）", None, False), "direction": ("收支方向 / 借贷标志", None, False)}
FIELDS_EN = {
    "date": "Date", "time": "Time", "account_name": "Account name",
    "account_number": "Account number", "bank_name": "Bank", "certificate": "Own ID number",
    "counterparty": "Counterparty", "counterparty_account": "Counterparty account",
    "counterparty_bank": "Counterparty bank", "counterparty_cert": "Counterparty ID number",
    "txn_type": "Transaction type", "summary": "Summary", "currency": "Currency",
    "inflow": "Received (credit)", "outflow": "Paid (debit)", "balance": "Balance after",
    "serial": "Serial number", "reference": "Reference", "remark": "Remark",
    "amount": "Amount (one column)", "direction": "In / out flag",
}
ALL_FIELDS = {**FIELDS, **EXTRA}

# (field, regex on the normalised label) - first match wins, so order matters
_PATTERNS = [
    ("time", r"^交易时间$|^时间$|^time$|transactiontime"),
    ("date", r"^交易日期$|^记账日期$|^入账日期$|^交易日$|^日期$|^date$|transactiondate|"
             r"postingdate|valuedate|^起息日"),
    ("serial", r"流水号|交易流水|交易序号|业务编号|交易参考号|referenceno|serial"),
    ("counterparty_cert", r"对方证件|对方身份证|counterpartycert"),
    ("counterparty", r"对方(账户|帐户)?(名称|户名)|对方单位|^对方$|对手方?(名称|户名)?$|"
                     r"收[(（]?付[)）]?(款)?(方|人)?(名称|户名)|收款人名称|付款人名称|"
                     r"counterpartyname|^payee|^payer"),
    ("counterparty_account", r"对方(账号|帐号|账户$|帐户$)|对手(账号|帐号)|收[(（]?付[)）]?(款)?"
                             r"(方|人)?(账号|帐号)|收款人账号|付款人账号|counterpartyaccount"),
    ("counterparty_bank", r"对方(开户)?(银行|行)|对方行名|对手行|收[(（]?付[)）]?(款)?(方|人)?"
                          r"(开户)?行|counterpartybank"),
    ("certificate", r"本方证件|^证件号"),
    ("account_number", r"^本方(账号|帐号)$|^(账号|帐号)$|^账户$|^帐户$|^卡号$|accountnumber|"
                       r"^accountno"),
    ("account_name", r"^本方(名称|户名)$|^户名$|^账户名称$|^帐户名称$|^单位名称$|accountname"),
    ("bank_name", r"^本方银行$|^开户(银)?行$|^银行名称$|bankname"),
    ("txn_type", r"交易类型|业务类型|交易方式|交易种类|transactiontype"),
    ("summary", r"^摘要$|摘要|用途|附言|交易说明|summary|purpose|narrative|description"),
    ("remark", r"^备注$|remark"),
    ("reference", r"参考资料"),
    ("currency", r"^币种$|^币别$|^货币$|currency"),
    ("inflow", r"收入金额|^收入$|贷方发生额|^贷方(金额)?$|存入金额|^存入$|流入金额|^收款金额$|"
               r"^credit|creditamount|deposit"),
    ("outflow", r"支出金额|^支出$|借方发生额|^借方(金额)?$|支取金额|^支取$|流出金额|^付款金额$|"
                r"^debit|debitamount|withdraw"),
    ("balance", r"余额|^balance"),
    ("direction", r"借贷标志|借贷方向|收支标志|收支方向|收付标志|^方向$|^借贷$|^收支$|dr/?cr|^d/?c$"),
    ("amount", r"^交易金额$|^金额$|^发生额$|^amount$"),
]
_TOTAL = re.compile(r"合计|总计|小计|承前页|过次页|本页|累计|^共\d+笔")


def recognise_fields(labels: list[str]) -> dict[str, dict]:
    """{field: {"col", "label", "confidence"}}; each field and column used once."""
    out: dict[str, dict] = {}
    used: set[int] = set()
    for field, pat in _PATTERNS:
        for j, label in enumerate(labels):
            t = norm_label(label) if label else ""
            if j in used or not t:
                continue
            if re.search(pat, t, re.I):
                out[field] = {"col": j, "label": label,
                              "confidence": 0.95 if re.fullmatch(pat, t, re.I) else 0.8}
                used.add(j)
                break
    return out


def required_missing(mapping: dict) -> list[str]:
    miss = [] if "date" in mapping else ["交易日期"]
    if not ({"inflow", "outflow"} <= set(mapping) or "amount" in mapping):
        miss.append("流入 / 流出金额")
    return miss


def detect_header(rows: list[list], scan: int = 40) -> dict:
    """The row naming the most bank fields that is followed by data."""
    best, best_n = None, 0
    for i, row in enumerate(rows[:scan]):
        labels = [norm_text(v) for v in row]
        if sum(1 for v in row if norm_text(v) and not looks_numeric(v)) < 3:
            continue
        n = len(recognise_fields(labels))
        nxt = rows[i + 1] if i + 1 < len(rows) else []
        if n >= 3 and sum(looks_numeric(v) for v in nxt) >= 1 and n > best_n:
            best, best_n = i, n
    if best is None:
        return {"end": 0, "labels": [norm_text(v) for v in (rows[0] if rows else [])],
                "confidence": 0.0}
    labels = [norm_text(v) for v in rows[best]]
    return {"end": best, "labels": labels,
            "confidence": round(min(1.0, best_n / 8 + 0.2), 2)}


_META = [
    ("account_number", r"(?:本方)?(?:账号|帐号|账户号码|卡号)[:：]\s*([0-9][0-9 *\-]{5,})"),
    ("account_name", r"(?:户名|账户名称|帐户名称|单位名称|客户名称)[:：]\s*([^\s,，;；]+)"),
    ("bank_name", r"(?:开户(?:银)?行|开户机构|银行名称)[:：]\s*([^\s,，;；]+)"),
    ("currency", r"(?:币种|币别)[:：]\s*([^\s,，;；]+)"),
]
_PERIOD = re.compile(r"(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2})日?\s*(?:至|到|-|—|~|－)+\s*"
                     r"(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2})")


def detect_meta(rows: list[list], header_end: int) -> dict:
    """Account, holder, bank and period printed above the column headers."""
    text = " ".join(norm_text(v) for r in rows[:max(header_end, 0)] for v in r if norm_text(v))
    meta: dict[str, Any] = {}
    for k, pat in _META:
        m = re.search(pat, text)
        if m:
            meta[k] = re.sub(r"[ \-]", "", m[1]) if k == "account_number" else m[1]
    m = _PERIOD.search(text)
    if m:
        meta["period_start"], meta["period_end"] = _date(m[1]), _date(m[2])
    return meta


_IN = re.compile(r"^(收|收入|存|存入|贷|贷方|入|来账|c|cr|credit|\+)$", re.I)
_OUT = re.compile(r"^(支|支出|付|取|支取|借|借方|出|往账|d|dr|debit|-)$", re.I)


def direction(v: Any) -> int | None:
    """+1 money received, -1 money paid (bank-statement sense of 借 / 贷)."""
    t = norm_text(v).replace(" ", "")
    if not t:
        return None
    if _IN.match(t):
        return 1
    if _OUT.match(t):
        return -1
    return None


def _time(v: Any) -> str | None:
    s = norm_text(v)
    if not s:
        return None
    if hasattr(v, "hour"):
        return f"{v.hour:02d}:{v.minute:02d}:{getattr(v, 'second', 0):02d}"
    m = re.search(r"(\d{1,2})[:：](\d{2})(?:[:：](\d{2}))?", s)
    if m:
        return f"{int(m[1]):02d}:{m[2]}:{m[3] or '00'}"
    m = re.fullmatch(r"(\d{2})(\d{2})(\d{2})", s)
    return f"{m[1]}:{m[2]}:{m[3]}" if m else None


def _ident(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return norm_text(v).replace(" ", "").upper()


def _blank_txn() -> dict:
    return {k: None for k in FIELDS}


def standardise(rows: list[list], header_end: int, mapping: dict[str, int],
                defaults: dict | None = None) -> dict:
    """
    rows: raw sheet grid; mapping: {field: column} confirmed by the user;
    defaults: account_number / account_name / bank_name / currency for rows
    whose file has no such column (usually printed above the header).
    Returns {"txns", "excluded", "issues", "stats"}; inflow and outflow >= 0.
    """
    miss = required_missing(mapping)
    if miss:
        raise ValueError("必需字段尚未映射：" + "、".join(miss))
    defaults = defaults or {}
    txns, excluded, issues = [], [], []

    def cell(row, k):
        col = mapping.get(k)
        return row[col] if col is not None and col < len(row) else None

    for i in range(header_end + 1, len(rows)):
        row, rown = rows[i], i + 1
        if not any(norm_text(v) for v in row):
            continue
        preview = " ".join(norm_text(v) for v in row if norm_text(v))
        d = _date(cell(row, "date"))
        if d is None:
            if _TOTAL.search(preview) or not any(looks_numeric(v) for v in row):
                excluded.append({"source_row": rown, "reason": "合计行、表尾或空白行",
                                 "text": preview[:60]})
            else:
                issues.append({"source_row": rown, "severity": "Error", "field": "date",
                               "message": f"交易日期无法识别：{norm_text(cell(row, 'date'))!r}"})
            continue
        try:
            if "inflow" in mapping and "outflow" in mapping:
                inf = parse_amount(cell(row, "inflow")) or 0.0
                out = parse_amount(cell(row, "outflow")) or 0.0
                if inf < 0 and not out:                 # a reversal printed as a negative
                    inf, out = 0.0, -inf
                if out < 0 and not inf:
                    inf, out = -out, 0.0
            else:
                amt = parse_amount(cell(row, "amount")) or 0.0
                side = direction(cell(row, "direction")) if "direction" in mapping else None
                if side is None:
                    side = 1 if amt >= 0 else -1
                inf, out = (abs(amt), 0.0) if side > 0 else (0.0, abs(amt))
            bal = parse_amount(cell(row, "balance")) if "balance" in mapping else None
        except (AmountError, ValueError) as e:
            issues.append({"source_row": rown, "severity": "Error", "field": "amount",
                           "message": f"金额无法解析：{e}"})
            continue
        t = _blank_txn()
        t.update({
            "source_row": rown, "date": d, "time": _time(cell(row, "time")),
            "account_number": _ident(cell(row, "account_number"))
            or _ident(defaults.get("account_number")) or None,
            "account_name": norm_text(cell(row, "account_name"))
            or norm_text(defaults.get("account_name")) or None,
            "bank_name": norm_text(cell(row, "bank_name"))
            or norm_text(defaults.get("bank_name")) or None,
            "certificate": _ident(cell(row, "certificate")) or None,
            "counterparty": norm_text(cell(row, "counterparty")) or None,
            "counterparty_account": _ident(cell(row, "counterparty_account")) or None,
            "counterparty_bank": norm_text(cell(row, "counterparty_bank")) or None,
            "counterparty_cert": _ident(cell(row, "counterparty_cert")) or None,
            "txn_type": norm_text(cell(row, "txn_type")) or None,
            "summary": norm_text(cell(row, "summary")) or None,
            "currency": (norm_text(cell(row, "currency"))
                         or norm_text(defaults.get("currency")) or None),
            "inflow": round(inf, 2), "outflow": round(out, 2),
            "balance": round(bal, 2) if bal is not None else None,
            "serial": _ident(cell(row, "serial")) or None,
            "reference": norm_text(cell(row, "reference")) or None,
            "remark": norm_text(cell(row, "remark")) or None,
        })
        if not t["inflow"] and not t["outflow"]:
            excluded.append({"source_row": rown, "reason": "发生额为零（如余额行、结息试算行）",
                             "text": preview[:60]})
            continue
        if not t["account_number"]:
            issues.append({"source_row": rown, "severity": "Error", "field": "account_number",
                           "message": "没有本方账号（文件中无此列时，请在导入时填写账号）"})
            continue
        txns.append(t)
    return {"txns": txns, "excluded": excluded, "issues": issues, "stats": stats(txns,
                                                                                 excluded,
                                                                                 issues)}


def stats(txns: list[dict], excluded: list | None = None, issues: list | None = None) -> dict:
    accts = sorted({t["account_number"] for t in txns})
    return {"txns": len(txns), "accounts": accts,
            "inflow": round(sum(t["inflow"] for t in txns), 2),
            "outflow": round(sum(t["outflow"] for t in txns), 2),
            "first": min((t["date"] for t in txns), default=None),
            "last": max((t["date"] for t in txns), default=None),
            "excluded": len(excluded or []), "issues": len(issues or [])}


# ----------------------------------------------------------------- CICPA XML
def guard(content: bytes) -> None:
    """Refuse what no bank data needs: DTDs / entities, or an oversized file."""
    if len(content) > MAX_XML:
        raise ValueError(f"文件超过 {MAX_XML // 1024 // 1024} MB")
    head = content.lower()
    if b"<!doctype" in head or b"<!entity" in head:
        raise ValueError("XML 含 DOCTYPE / ENTITY 声明，已拒绝读取（银行数据不需要，可能是恶意文件）")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_xml(content: bytes) -> dict:
    """CICPA bank-data XML -> the same result as standardise()."""
    guard(content)
    try:
        root = ET.fromstring(content)
    except ET.ParseError as e:
        raise ValueError(f"不是有效的 XML：{e}") from None
    by_el = {v[1]: k for k, v in FIELDS.items()}
    txns, issues = [], []
    n = 0
    for el in root.iter():
        if _local(el.tag) != "Bank_Transaction":
            continue
        n += 1
        vals = {by_el[_local(ch.tag)]: (ch.text or "").strip()
                for ch in el if _local(ch.tag) in by_el}
        t = _blank_txn()
        t["source_row"] = n
        try:
            t["date"] = _date(vals.get("date"))
            t["inflow"] = round(parse_amount(vals.get("inflow")) or 0.0, 2)
            t["outflow"] = round(parse_amount(vals.get("outflow")) or 0.0, 2)
            b = parse_amount(vals.get("balance"))
            t["balance"] = round(b, 2) if b is not None else None
        except (AmountError, ValueError) as e:
            issues.append({"source_row": n, "severity": "Error", "field": "amount",
                           "message": f"第 {n} 笔流水金额无法解析：{e}"})
            continue
        if not t["date"]:
            issues.append({"source_row": n, "severity": "Error", "field": "date",
                           "message": f"第 {n} 笔流水缺少交易日期"})
            continue
        for k in ("time",):
            t[k] = _time(vals.get(k))
        for k in ("account_number", "certificate", "counterparty_account", "counterparty_cert",
                  "serial"):
            t[k] = _ident(vals.get(k)) or None
        for k in ("account_name", "bank_name", "counterparty", "counterparty_bank", "txn_type",
                  "summary", "currency", "reference", "remark"):
            t[k] = norm_text(vals.get(k)) or None
        if not t["account_number"]:
            issues.append({"source_row": n, "severity": "Error", "field": "account_number",
                           "message": f"第 {n} 笔流水缺少本方账号"})
            continue
        txns.append(t)
    if not n:
        raise ValueError("XML 中没有 Bank_Transaction（银行流水）元素，不是中注协银行流水数据格式")
    return {"txns": txns, "excluded": [], "issues": issues, "stats": stats(txns, [], issues)}
