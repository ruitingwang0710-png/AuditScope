"""
ingest/amounts.py - Amounts, units and debit/credit directions in client files
==============================================================================
Chinese finance-software exports write the same number in many ways:
"1,234.56", "(1,234.56)", "1234.56-", "－", full-width digits, "¥1,234".
This module turns them into floats, reads the amount unit (元 / 千元 / 万元 /
百万元) and the direction markers (借 / 贷 / 平, Dr / Cr).

Internal sign convention (see docs/DATA_MODEL.md): debit positive, credit
negative. Nothing here depends on an auditing standard.
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

from engines.unseen import UNSEEN

# unit label -> factor to yuan
UNIT_FACTORS = {"元": 1, "千元": 1_000, "万元": 10_000, "百万元": 1_000_000,
                "亿元": 100_000_000}
UNIT_LABELS = list(UNIT_FACTORS)

TOO_MUCH = 1e18            # 1E999 is read as infinity, and one such cell spoils every total
YEARS = range(1980, 2101)  # a date in the year 9999 ends every sum with days
DEBIT, CREDIT, FLAT = 1, -1, 0
_DIR = {"借": DEBIT, "借方": DEBIT, "dr": DEBIT, "d": DEBIT, "debit": DEBIT,
        "贷": CREDIT, "贷方": CREDIT, "cr": CREDIT, "c": CREDIT, "credit": CREDIT,
        "平": FLAT, "0": FLAT}
_BLANK_DASH = {"-", "--", "—", "——", "–", "/", "／"}


class AmountError(ValueError):
    """A cell in an amount column that is not a number."""


def norm_text(v: Any) -> str:
    """NFKC (full-width -> half-width), without invisible characters, strip, collapse inner
    whitespace."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    s = str(v)
    if not s.isascii():
        s = unicodedata.normalize("NFKC", s)
    return re.sub(r"\s+", " ", UNSEEN.sub("", s)).strip()


def is_blank(v: Any) -> bool:
    return norm_text(v) == ""


def parse_amount(v: Any) -> float | None:
    """
    A cell value as a float, None for an empty cell. Dashes are zero.
    Raises AmountError for text that is not an amount.
    """
    if v is None:
        return None
    if isinstance(v, bool):
        raise AmountError(f"not an amount: {v!r}")
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, (int, float)):
        if abs(v) >= TOO_MUCH:
            raise AmountError("数字太大，不可能是金额")
        return float(v)
    s = norm_text(v)
    if s == "":
        return None
    if s in _BLANK_DASH:
        return 0.0
    s = re.sub(r"(RMB|CNY|¥|￥|元)", "", s, flags=re.I).replace(",", "").replace(" ", "")
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    if s.endswith("-") and len(s) > 1:                 # SAP: 1234.56-
        neg, s = True, s[:-1]
    if s.startswith("+"):
        s = s[1:]
    if s.startswith("-"):
        neg, s = not neg, s[1:]
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", s):
        raise AmountError(f"not an amount: {v!r}")
    x = float(s)
    if x >= TOO_MUCH:
        raise AmountError("数字太大，不可能是金额")
    return -x if neg else x


def parse_direction(v: Any) -> int | None:
    """借 -> +1, 贷 -> -1, 平 -> 0, blank -> None. Raises ValueError otherwise."""
    s = norm_text(v).lower()
    if s == "":
        return None
    if s in _DIR:
        return _DIR[s]
    raise ValueError(f"not a debit/credit direction: {v!r}")


def looks_numeric(v: Any) -> bool:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return not (isinstance(v, float) and math.isnan(v))
    try:
        return parse_amount(v) is not None and norm_text(v) not in _BLANK_DASH
    except AmountError:
        return False


# ----------------------------------------------------------------- units
_UNIT_PATTERNS = [
    (r"百万元|人民币百万元|RMB\s*(m|mn|million)\b|in millions", "百万元"),
    (r"万元", "万元"),
    (r"千元|RMB\s*'?000|in thousands|'000", "千元"),
    (r"亿元", "亿元"),
]


def detect_unit(text: str) -> str | None:
    """
    The amount unit stated in title text ('单位：万元', 'RMB'000'), or None.
    '元' alone only counts when it follows 单位 / 金额单位, because '元' also
    appears in names.
    """
    t = norm_text(text)
    if not t:
        return None
    for pat, unit in _UNIT_PATTERNS:
        if re.search(pat, t, flags=re.I):
            return unit
    if re.search(r"(金额)?单位\s*[:：]?\s*(人民币)?\s*元", t) or re.search(
            r"in\s+(RMB|CNY|yuan)\b", t, flags=re.I):
        return "元"
    return None


def to_yuan(x: float | None, unit: str) -> float | None:
    if x is None:
        return None
    if unit not in UNIT_FACTORS:
        raise ValueError(f"unknown amount unit: {unit!r}")
    return round(x * UNIT_FACTORS[unit], 2)


# ----------------------------------------------------------------- currency
_CURRENCIES = [
    (r"人民币|\bRMB\b|\bCNY\b", "CNY"), (r"美元|\bUSD\b|US\$", "USD"),
    (r"港币|港元|\bHKD\b|HK\$", "HKD"), (r"欧元|\bEUR\b", "EUR"),
    (r"日元|\bJPY\b", "JPY"), (r"新加坡元|新元|\bSGD\b", "SGD"),
    (r"英镑|\bGBP\b", "GBP"),
]


def detect_currency(text: str) -> str | None:
    t = norm_text(text)
    for pat, code in _CURRENCIES:
        if re.search(pat, t, flags=re.I):
            return code
    return None
