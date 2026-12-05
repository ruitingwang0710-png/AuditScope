"""
ingest/header.py - Find the header and recognise trial-balance columns
======================================================================
Client trial balances come from 用友 / 金蝶 / SAP / Oracle / 浪潮 or Excel:
title rows ("科目余额表", "编制单位：…", "单位：万元") above one to three header
rows ("期初余额" spanning "借方 / 贷方"), then data. This module

  detect_header      finds the header rows and builds one label per column
                     ("期初余额|借方")
  recognise_fields   maps labels to standard fields, each with a confidence
  detect_meta        reads entity, period, unit and currency from the title
                     rows and the file name

Every guess comes with its evidence so the user can correct it on the
field-mapping screen. Pure functions over a raw grid (ingest.reader).
"""
from __future__ import annotations

import re
from typing import Any

from .amounts import detect_currency, detect_unit, looks_numeric, norm_text

# ----------------------------------------------------------------- fields
# Standard trial-balance fields (see DATA_MODEL.md "tb_lines").
TB_FIELDS = {
    "entity_name": "公司名称", "account_code": "科目编码", "account_name": "科目名称",
    "account_level": "科目级次", "parent_code": "上级科目", "currency": "币种",
    "auxiliary": "辅助核算", "nature_direction": "余额方向（科目性质）",
    "opening_debit": "期初借方", "opening_credit": "期初贷方",
    "opening_balance": "期初余额（单列）", "opening_direction": "期初方向",
    "period_debit": "本期借方发生额", "period_credit": "本期贷方发生额",
    "ytd_debit": "本年累计借方", "ytd_credit": "本年累计贷方",
    "closing_debit": "期末借方", "closing_credit": "期末贷方",
    "closing_balance": "期末余额（单列）", "closing_direction": "期末方向",
}
TB_FIELDS_EN = {
    "entity_name": "Entity", "account_code": "Account code", "account_name": "Account name",
    "account_level": "Level", "parent_code": "Parent account", "currency": "Currency",
    "auxiliary": "Auxiliary dimension", "nature_direction": "Normal balance side",
    "opening_debit": "Opening debit", "opening_credit": "Opening credit",
    "opening_balance": "Opening balance (one column)",
    "opening_direction": "Opening Dr/Cr", "period_debit": "Period debit",
    "period_credit": "Period credit", "ytd_debit": "YTD debit", "ytd_credit": "YTD credit",
    "closing_debit": "Closing debit", "closing_credit": "Closing credit",
    "closing_balance": "Closing balance (one column)",
    "closing_direction": "Closing Dr/Cr",
}
AMOUNT_FIELDS = ["opening_debit", "opening_credit", "opening_balance", "period_debit",
                 "period_credit", "ytd_debit", "ytd_credit", "closing_debit",
                 "closing_credit", "closing_balance"]

# whole-label matches (after normalisation), strongest evidence
_EXACT = {
    "account_code": ["科目编码", "科目代码", "会计科目编码", "科目编号", "科目号", "编码",
                     "代码", "accountcode", "glaccount", "g/laccount", "accountno",
                     "accountnumber", "account", "acct", "glacct"],
    "account_name": ["科目名称", "会计科目", "科目", "名称", "科目全称", "会计科目名称",
                     "accountname", "description", "accountdescription", "shorttext",
                     "g/lacctlongtext", "longtext", "glaccountname"],
    "account_level": ["级次", "科目级次", "级别", "层级", "科目级别", "level"],
    "parent_code": ["上级科目", "上级科目编码", "上级编码", "父级科目", "parentaccount"],
    "currency": ["币种", "币别", "货币", "currency", "crcy", "curr"],
    "auxiliary": ["辅助核算", "辅助项", "核算项目", "辅助核算项目", "辅助核算项", "项目",
                  "客户", "供应商", "部门", "auxiliary", "辅助账"],
    "entity_name": ["公司", "公司名称", "单位", "单位名称", "核算单位", "账套", "账簿", "主体",
                    "company", "companycode", "companyname", "entity", "法人主体"],
    "nature_direction": ["方向", "余额方向", "科目方向", "借贷方向", "dr/cr", "d/c",
                         "normalbalance"],
    "closing_balance": ["accumulatedbalance", "endingbalance", "closingbalance",
                        "balance", "余额", "期末余额", "期末数"],
    "opening_balance": ["balancecarryforward", "openingbalance", "beginningbalance",
                        "balanceb/f", "期初余额", "年初余额", "期初数", "年初数"],
}
_TIME = [  # (tag, patterns) - tested in order
    ("ytd", r"本年累计|年累计|累计发生|本年发生|ytd|yeartodate|累计"),
    ("opening", r"期初|年初|上年末|opening|beginning|carryforward|b/f|broughtforward"),
    ("closing", r"期末|年末|closing|ending|endbalance|c/f|carriedforward|accumulatedbalance"),
    ("period", r"本期|本月|当期|发生额|发生|period|rept\.?period|reportper|movement"),
]
_SIDE = [
    ("direction", r"方向|dr/cr|d/c"),
    ("debit", r"借|debit|\bdr\b"),
    ("credit", r"贷|credit|\bcr\b"),
    ("amount", r"金额|余额|balance|amount|数"),
]
_ALL_HINTS = re.compile("|".join(
    [p for _, p in _TIME] + [p for _, p in _SIDE] +
    [re.escape(x) for xs in _EXACT.values() for x in xs if len(x) > 1]), re.I)


def norm_label(v: Any) -> str:
    return re.sub(r"[\s_（）()\[\]:：]", "", norm_text(v)).lower()


def _tags(label: str) -> tuple[str | None, str | None]:
    t = norm_label(label)
    time = next((tag for tag, p in _TIME if re.search(p, t, re.I)), None)
    side = next((tag for tag, p in _SIDE if re.search(p, t, re.I)), None)
    return time, side


def _hits(row: list) -> int:
    n = 0
    for v in row:
        t = norm_label(v)
        if t and not looks_numeric(v) and len(t) <= 24 and _ALL_HINTS.search(t):
            n += 1
    return n


def _is_title_row(row: list) -> bool:
    """'编制单位：…', '单位：万元', '科目余额表' - title lines, not column headers."""
    cells = [norm_text(v) for v in row if norm_text(v)]
    if not cells:
        return False
    if any(re.search(r"[:：]\s*\S|科目余额表|余额表$|trialbalance|^报表", c.replace(" ", ""),
                     re.I) for c in cells):
        return True
    return len(cells) <= 2 and any(len(c) > 24 for c in cells)


def _data_like(row: list) -> bool:
    return sum(looks_numeric(v) for v in row) >= 2


def detect_header(rows: list[list], scan: int = 40) -> dict:
    """
    Returns {"start": first header row index, "end": last header row index
    (0-based), "labels": one combined label per column, "confidence": 0-1}.
    The header ends at the best-scoring row that is followed by data.
    """
    best, best_score = None, 0
    for i, row in enumerate(rows[:scan]):
        h = _hits(row)
        if h < 2 or _is_title_row(row):
            continue
        if i + 1 < len(rows) and not _data_like(rows[i + 1]):
            continue                  # the header ends right above the first data row
        following = rows[i + 1:i + 6]
        score = h + 2 * sum(1 for r in following if _data_like(r))
        if score > best_score:
            best, best_score = i, score
    if best is None:
        return {"start": 0, "end": 0, "labels": [norm_text(v) for v in (rows[0] if rows
                                                                        else [])],
                "confidence": 0.0}
    end, start = best, best
    # extend the header upwards while the next row up also reads like a header
    # ("期初余额 | 本期发生额 | 期末余额" above "借方 | 贷方 ...")
    while start > 0 and end - start < 2:
        up = rows[start - 1]
        if _is_title_row(up) or _hits(up) == 0 or sum(looks_numeric(v) for v in up) > 1:
            break
        start -= 1
    # a single header row may still be the lower half if the next row has no data
    width = max(len(r) for r in rows[start:end + 1])
    grid = [list(r) + [None] * (width - len(r)) for r in rows[start:end + 1]]
    for r in grid[:-1]:                           # group labels span to the right
        last = None
        for j, v in enumerate(r):
            if norm_text(v):
                last = v
            elif last is not None and norm_text(grid[-1][j]):
                r[j] = last
    labels = []
    for j in range(width):
        parts = []
        for r in grid:
            t = norm_text(r[j])
            if t and t not in parts:
                parts.append(t)
        labels.append("|".join(parts))
    conf = min(1.0, _hits(rows[end]) / max(3, sum(1 for l in labels if l)) + 0.3)
    return {"start": start, "end": end, "labels": labels, "confidence": round(conf, 2)}


_IDENTITY = ("account_code", "account_name", "account_level", "parent_code", "currency",
             "auxiliary", "entity_name")


def _field_for(label: str) -> tuple[str | None, float]:
    """The standard field a column label most likely holds, with a confidence."""
    t = norm_label(label)
    if not t:
        return None, 0.0
    last = norm_label(label.split("|")[-1])
    for f in _IDENTITY:                       # "科目|编码" -> account_code
        if t in _EXACT[f] or last in _EXACT[f]:
            return f, 1.0
    time, side = _tags(t)
    if side == "direction":
        if time in ("opening", "closing"):
            return f"{time}_direction", 0.9
        return "nature_direction", 0.7
    if side in ("debit", "credit"):
        if time is None:
            return ((f"closing_{side}", 0.6) if re.search(r"余额|balance", t)
                    else (f"period_{side}", 0.5))
        return f"{time}_{side}", 0.9
    if side == "amount" or t in _EXACT["closing_balance"] + _EXACT["opening_balance"]:
        if time == "opening":
            return "opening_balance", 0.85
        if time == "closing":
            return "closing_balance", 0.85
        if time is None and re.search(r"余额|balance", t):
            return "closing_balance", 0.6
    return None, 0.0


def recognise_fields(labels: list[str]) -> dict[str, dict]:
    """
    {field: {"col": index, "label": label, "confidence": 0-1}} - each field
    and each column used once; the more confident claim wins.
    """
    claims = []
    for j, label in enumerate(labels):
        f, conf = _field_for(label)
        if f:
            claims.append((conf, j, f, label))
    out: dict[str, dict] = {}
    used: set[int] = set()
    for conf, j, f, label in sorted(claims, key=lambda c: (-c[0], c[1])):
        if f in out or j in used:
            continue
        out[f] = {"col": j, "label": label, "confidence": conf}
        used.add(j)
    return out


def required_missing(mapping: dict) -> list[str]:
    """Fields that must be mapped before standardising."""
    miss = [f for f in ("account_code", "account_name") if f not in mapping]
    has_closing = ("closing_balance" in mapping or
                   {"closing_debit", "closing_credit"} <= set(mapping))
    has_any_amount = any(f in mapping for f in AMOUNT_FIELDS)
    if not has_closing and not has_any_amount:
        miss.append("closing_balance")
    return miss


# ----------------------------------------------------------------- meta
_ENTITY_RE = re.compile(
    r"(编制单位|核算单位|核算组织|单位名称|公司名称|账套名称|账套|账簿|被审计单位|公司|"
    r"company(?:\s*name)?|entity)\s*[:：]\s*([^\s:：|,，][^:：|,，]*?)"
    r"(?=\s+(?:期间|会计期间|币别|币种|金额单位|单位|period|fiscal|currency|crcy)|\s*$)", re.I)
_YEAR_MONTH = r"(20\d{2})\s*[年.\-/]\s*(\d{1,2})\s*月?"


def detect_period(text: str) -> tuple[str | None, str | None]:
    """('2026-01-01', '2026-12-31') from '2026年1月-2026年12月', '2026年度', 'FY2026' …"""
    t = norm_text(text)
    m = re.search(_YEAR_MONTH + r"\s*(?:[-—~至到]+)\s*(?:" + _YEAR_MONTH + r"|(\d{1,2})\s*月)", t)
    if m:
        y1, m1 = int(m.group(1)), int(m.group(2))
        y2 = int(m.group(3)) if m.group(3) else y1
        m2 = int(m.group(4) or m.group(5))
        if 1 <= m1 <= 12 and 1 <= m2 <= 12:
            return f"{y1:04d}-{m1:02d}-01", _month_end(y2, m2)
    m = re.search(r"(20\d{2})\s*年\s*度|(?:FY|财年|会计年度)\s*(20\d{2})", t, re.I)
    if m:
        y = int(m.group(1) or m.group(2))
        return f"{y}-01-01", f"{y}-12-31"
    m = re.search(r"(?:期间|会计期间|period)\s*[:：]?\s*" + _YEAR_MONTH, t, re.I)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        return f"{y}-01-01", _month_end(y, mo)
    m = re.search(r"(20\d{2})\s*年", t)
    if m:
        y = int(m.group(1))
        return f"{y}-01-01", f"{y}-12-31"
    return None, None


def _month_end(y: int, m: int) -> str:
    import calendar
    return f"{y:04d}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"


def detect_meta(rows: list[list], header_start: int, file_name: str = "") -> dict:
    """Entity, period, unit and currency from title rows / file name, with evidence."""
    parts: list[str] = []
    for r in rows[:header_start]:
        seen_row: set[str] = set()                # merged cells repeat their value
        for v in r:
            t = norm_text(v)
            if t and t not in seen_row:
                seen_row.add(t)
                parts.append(t)
    title = " ".join(parts)
    meta: dict[str, Any] = {"title": title}
    m = _ENTITY_RE.search(title)
    meta["entity_name"] = m.group(2) if m else None
    meta["entity_evidence"] = m.group(0) if m else None
    ps, pe = detect_period(title)
    src = "title"
    if not ps:
        ps, pe = detect_period(file_name)
        src = "file name" if ps else None
    meta.update(period_start=ps, period_end=pe, period_evidence=src)
    meta["unit"] = detect_unit(title)
    meta["unit_evidence"] = "title" if meta["unit"] else None
    meta["currency"] = detect_currency(title)
    return meta
