"""
sensitive_scan.py - Finding personal and sensitive data in a database (V4.5)
============================================================================
Pure functions: given a column's name and a sample of its values, say what
kind of identifiers it holds, how sure that is, and whether they are
protected. The service (security.py) reads the database; the levels and the
legal basis come from data/classification.json.

Detectors (a value matches as a whole; in free text, inside the text):
  cn_id        18-character PRC resident ID number with a valid check digit
               (GB 11643-1999) and a real date of birth
  bank_card    16-19 digits passing the Luhn check (bank cards)
  bank_account 8-30 digits in a column whose name says it is an account
               (corporate accounts do not use the Luhn check)
  mobile       PRC mobile number, 11 digits starting 13-19
  uscc         unified social credit code with a valid check character
               (GB 32100-2015): an organisation, not a person
  email        an e-mail address
  person_name  a 2-4 character Chinese name in a column about people
               (counterparty, preparer, reviewer ...), not an organisation
  token_*      a token made by protect.py (already protected)

V6.1: a number is found as a person reads it, also in full-width digits, with invisible
characters in it or in groups (6222 0212 ..., 138-0013-8000). Groups have to be such as
people write them, or any two amounts side by side would be a telephone number.

A column is reported as holding a type when at least one value matches and
the matches are either a fifth of the values sampled or backed by the column
name; otherwise it is reported as "possible" for the auditor to confirm.
"""
from __future__ import annotations

import datetime as dt
import re

from . import tokens
from .bank_checks import is_individual
from .people import COMPOUND, SURNAMES
from .unseen import plain

_ID = re.compile(r"^\d{17}[\dX]$")
_ID_IN = re.compile(r"(?<![0-9A-Za-z])\d{17}[\dXx](?![0-9A-Za-z])")
_DIGITS = re.compile(r"^\d+$")
_CARD_IN = re.compile(r"(?<!\d)\d{16,19}(?!\d)")
_SERIAL = re.compile(r"20\d\d(0[1-9]|1[0-2])([0-2]\d|3[01])")  # it begins with a date: no card does
_MOBILE = re.compile(r"^1[3-9]\d{9}$")
_MOBILE_IN = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_EMAIL = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
_EMAIL_IN = re.compile(r"[A-Za-z0-9_.+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+")
_GAP = r"[^0-9A-Za-z\u4e00-\u9fff]"             # what may stand between the groups of a number
_MANY = re.compile(rf"\d(?:{_GAP}{{0,3}}\d){{10}}")     # eleven digits, as many as the shortest has
_GROUPS = re.compile(rf"(?<![0-9A-Za-z])\d+(?:{_GAP}{{1,3}}\d+)+(?:{_GAP}{{0,3}}[Xx])?"
                     r"(?![0-9A-Za-z])")
_PART = re.compile(rf"({_GAP}*)(\d+|[Xx])")
_MOBILE_GROUPS = {(3, 4, 4), (4, 3, 4), (3, 8), (3, 3, 5)}
_USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_USCC = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}$")
_USCC_W = [1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28]
_ID_W = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2]

# column-name hints (table.column or column)
HINTS = [
    ("bank_account", re.compile(r"(^|_)(account_number|acct_no|card_no|counterparty_account)$"
                                r"|账号|帐号|卡号", re.I)),
    ("cn_id", re.compile(r"(^|_)(certificate|counterparty_cert|id_number|id_no)$|身份证|证件", re.I)),
    ("mobile", re.compile(r"phone|mobile|tel$|手机|电话", re.I)),
    ("email", re.compile(r"e?mail", re.I)),
    ("person_name", re.compile(r"(^|_)(counterparty|preparer|reviewer|poster|approver|"
                               r"display_name|payee|partner|team_members|"
                               r"prepared_by|reviewed_by)$|姓名|经办|制单|审核", re.I)),
]
FREE_TEXT = re.compile(r"(^|_)(summary|remark|description|note|detail|memo|message|cause|"
                       r"reason|rationale)$|摘要|备注|说明", re.I)
_NOT_NAME = re.compile(r"(账款|存款|资金|资产|负债|收入|成本|费用|税|利润|商品|物资|材料|科技|"
                       r"服务|销售|制造|研发|集团|合伙人|项目|准备|折旧|摊销|往来|股本|权益)")
TYPES = ["cn_id", "bank_card", "bank_account", "mobile", "uscc", "email", "person_name"]
TOKEN_TYPES = {"account": "bank_account", "person_id": "cn_id", "certificate": "certificate"}


# ----------------------------------------------------------------- checks
def valid_cn_id(s: str) -> bool:
    s = (s or "").upper()
    if not _ID.match(s):
        return False
    try:
        dt.date(int(s[6:10]), int(s[10:12]), int(s[12:14]))
    except ValueError:
        return False
    total = sum(int(a) * w for a, w in zip(s[:17], _ID_W))
    return "10X98765432"[total % 11] == s[17]


def luhn(s: str) -> bool:
    if not s or not _DIGITS.match(s):
        return False
    total = 0
    for i, ch in enumerate(reversed(s)):
        d = int(ch)
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def valid_uscc(s: str) -> bool:
    s = (s or "").upper()
    if not _USCC.match(s):
        return False
    total = sum(_USCC_CHARS.index(ch) * w for ch, w in zip(s[:17], _USCC_W))
    return _USCC_CHARS[(31 - total % 31) % 31] == s[17]


def looks_like_person(name: str) -> bool:
    """By its surname: 应收账款 and 研发科技 are four characters, too."""
    n = re.sub(r"[\s·•．.]", "", name or "")
    if not is_individual(n) or _NOT_NAME.search(n):
        return False
    return n[:2] in COMPOUND or (n[0] in SURNAMES and len(n) <= 3)


def hint(column: str) -> str | None:
    for t, rx in HINTS:
        if rx.search(column or ""):
            return t
    return None


def is_free_text(column: str) -> bool:
    return bool(FREE_TEXT.search(column or ""))


# ----------------------------------------------------------------- one value
def _in_groups(s: str) -> set[tuple[str, str]]:
    """The numbers written in groups: the longest one from each group on."""
    found = set()
    for m in _GROUPS.finditer(s):
        parts, i = _PART.findall(m[0]), 0                  # (what stands before a group, the group)
        while i < len(parts):
            x, best = parts[i][1], None
            for j in range(i + 1, len(parts)):
                x += parts[j][1].upper()
                if len(x) > 19:
                    break
                if len(x) in (11, 16, 17, 18, 19) and not (j == i + 1 and parts[j][0] == "."):
                    if t := _grouped(x, tuple(len(p[1]) for p in parts[i:j + 1])):
                        best = (t, x, j)
            if best:
                found.add(best[:2])
            i = best[2] + 1 if best else i + 1
    return found


def _grouped(x: str, shape: tuple[int, ...]) -> str | None:
    if len(x) == 18 and x[6:8] in ("19", "20") and valid_cn_id(x):
        return "cn_id"
    # 4 4 4 4 3, or digit by digit; not two groups, which may be an amount and its cents
    even = len(shape) > 2 and len(set(shape[:-1])) == 1 and shape[-1] <= shape[0]
    if _MOBILE.match(x) and (even or shape in _MOBILE_GROUPS):
        return "mobile"
    if (len(x) >= 16 and x[0] in "34569" and (even or shape[0] == 6 and len(shape) == 2)
            and luhn(x)):
        return "bank_card"
    return None


def identifiers(value, column_hint: str | None = None, free_text: bool = False
                ) -> set[tuple[str, str]]:
    """(type, the identifier as it is compared) for each one that a value holds; the type is
    token_<kind> for a protect.py token."""
    if value is None or isinstance(value, (int, float, bytes, bytearray, memoryview)):
        return set()
    s = plain(str(value)).strip()
    if not s:
        return set()
    if tokens.is_token(s):
        return {("token_" + TOKEN_TYPES[tokens.kind(s)], s)}
    found: set[tuple[str, str]] = set()
    c = re.sub(r"[\s\-]", "", s).upper()
    if valid_cn_id(c):
        found.add(("cn_id", c))
    elif valid_uscc(c):
        found.add(("uscc", c))
    elif _MOBILE.match(c):
        found.add(("mobile", c))
    elif _DIGITS.match(c) and 16 <= len(c) <= 19 and luhn(c) and not _SERIAL.match(c):
        found.add(("bank_card", c))
    elif column_hint == "bank_account" and _DIGITS.match(c) and 8 <= len(c) <= 30:
        found.add(("bank_account", c))
    if _EMAIL.match(s):
        found.add(("email", s.lower()))
    if column_hint == "person_name" and not found:
        names = [x for x in re.split(r"[、,，;；/\s]+", s) if x]
        if names and all(looks_like_person(x) for x in names):
            found |= {("person_name", x) for x in names}
    if free_text and not found:
        if _MANY.search(s):
            found |= {("cn_id", m.upper()) for m in _ID_IN.findall(s) if valid_cn_id(m)}
            found |= {("mobile", m) for m in _MOBILE_IN.findall(s)}
            found |= {("bank_card", m) for m in _CARD_IN.findall(s)
                      if luhn(m) and not _SERIAL.match(m)}
            found |= _in_groups(s)
        if "@" in s:
            found |= {("email", m.lower()) for m in _EMAIL_IN.findall(s)}
    return found


def detect(value, column_hint: str | None = None, free_text: bool = False) -> set[str]:
    """The types one value holds."""
    return {t for t, _x in identifiers(value, column_hint, free_text)}


# ----------------------------------------------------------------- one column
def classify_column(column: str, values: list, n_total: int | None = None) -> dict:
    """
    values: a sample of the column's non-empty values. Returns the types found
    with their counts, the confidence ("high" / "possible"), and protection:
    "tokenised" when (nearly) every value is a token, else "plaintext".
    """
    h = hint(column)
    ft = is_free_text(column)
    counts: dict[str, int] = {}
    n_tok = 0
    n_long = sum(1 for v in values if isinstance(v, str) and _DIGITS.match(v.strip())
                 and 16 <= len(v.strip()) <= 19)
    for v in values:
        for t in detect(v, h, ft):
            if t.startswith("token_"):
                n_tok += 1
                t = t[6:]
            counts[t] = counts.get(t, 0) + 1
    n = len(values)
    if h != "bank_account" and n_long >= 10 and counts.get("bank_card", 0) < 0.5 * n_long:
        counts.pop("bank_card", None)  # ~1 in 10 random numbers pass Luhn: serials, not cards
    found = {}
    for t, k in counts.items():
        backed = h == t or (h == "bank_account" and t in ("bank_card", "certificate")) \
            or (h == "cn_id" and t in ("certificate", "uscc"))
        sure = backed or ft or k >= max(1, 0.2 * n)
        found[t] = {"count": k, "confidence": "high" if sure else "possible"}
    tokenised = n > 0 and n_tok >= 0.95 * n
    return {"column": column, "hint": h, "free_text": ft, "sampled": n,
            "rows": n_total if n_total is not None else n, "types": found,
            "tokens": n_tok, "protection": "tokenised" if tokenised else
            ("partly tokenised" if n_tok else "plaintext")}


def assess(col: dict, policy: dict) -> dict:
    """
    The column's highest level among its types and whether its protection
    meets that level's requirement (policy: data/classification.json).
    """
    levels = policy["levels"]
    order = list(levels)                       # highest first
    best = None
    for t in col["types"]:
        lv = policy["types"].get(t, {}).get("level")
        if lv and (best is None or order.index(lv) < order.index(best[1])):
            best = (t, lv)
    if best is None:
        return {"level": None, "status": "Not Applicable", "required": "", "type": None}
    t, lv = best
    need = levels[lv]["storage"]
    prot = col.get("protection")
    sure = col["types"][t]["confidence"] == "high"
    if need == "protected":
        ok = prot in ("tokenised", "encrypted", "hashed")
        status = "Passed" if ok else ("Failed" if sure else "Warning")
    elif need == "minimise":
        status = "Passed" if prot in ("tokenised", "encrypted", "hashed") else "Warning"
    else:
        status = "Passed"
    return {"level": lv, "status": status, "required": levels[lv]["requirement"], "type": t}
