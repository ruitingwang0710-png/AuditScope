"""
grounding.py - Is every figure in a draft in the evidence it cites? (V5.0)
==========================================================================
A language model writes fluent sentences with wrong numbers in them. This
check does not ask a model: it takes the figures, dates, voucher numbers and
long identifiers out of a draft and looks for each in the records the draft
cites. Pure functions, no database, no model.

What passes: a figure in a cited record, the same figure rounded or cut off
(49,999 for 49,999.99; also in 万 or 亿), or the sum of the cited records'
amounts. What it cannot see: a wrong reading of a right figure (reading.py,
V5.3), a wrong name, and whole numbers below 1,000 (counts), which are left
to the reviewing agent and the auditor.
"""
from __future__ import annotations

import json
import re

_DATE = re.compile(r"(\d{4})\s*(?:-|/|\.|年)\s*(\d{1,2})\s*(?:-|/|\.|月)\s*(\d{1,2})\s*日?")
_MONTH = re.compile(r"\d{4}\s*(?:-|/|年)\s*\d{1,2}\s*月?(?!\d)")
_VOUCHER = re.compile(r"(\d{4}-\d{2})\s*([\u4e00-\u9fff]{1,2})\s*-\s*(\d+)")
# \b and \w count Chinese characters as letters, and text has no space between the two:
# with them "金额2,800,000" would be read as 800,000
_REF = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,4}:[A-Za-z0-9_\-]+(?::\d+)?")
_RANGE = re.compile(r"([A-Z]{1,4}):(\d+)-(?:\1:)?(\d+)")                   # "CHK:113-115"
_GAP = re.compile(r"(\d{4}-\d{2}) 缺少 \d+ 张：([^\s；。]+)")              # J-02: "2026-10 缺少 1 张：记-9"
_RULE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,4}-\d{1,3}(?![A-Za-z0-9])")
_STANDARD = re.compile(r"第\s*\d{3,4}\s*号")
_NUM = re.compile(r"(?<![A-Za-z0-9_.])(?<!\d,)[-+]?(\d[\d,]*(?:\.\d+)?)\s*(万|亿|%|％)?")
_ID_DIGITS = 12
UNIT = {"万": 1e4, "亿": 1e8}
AMOUNTS = ("金额", "差额", "参考金额")      # a record has one of these, by what the figure is


def amount(r: dict) -> float | None:
    """The record's own figure, signed, whatever it is called."""
    return next((r[k] for k in AMOUNTS if isinstance(r.get(k), (int, float))), None)


def _dates(text: str) -> set[str]:
    return {f"{y}-{int(m):02d}-{int(d):02d}" for y, m, d in _DATE.findall(text)}


def _vouchers(text: str) -> set[str]:
    return {f"{p} {w}-{int(n)}" for p, w, n in _VOUCHER.findall(text)}


def _missing(src: str) -> set[str]:
    """Vouchers a record says are missing: named by the month and, further on, the number."""
    return {f"{p} {w}-{int(n)}" for p, shown in _GAP.findall(src)
            for w, n in re.findall(r"([\u4e00-\u9fff]{1,2})-(\d+)", shown)}


def _strip(text: str) -> str:
    """Without dates, numbers of vouchers and the like; every other character keeps its place."""
    for rx in (_VOUCHER, _DATE, _MONTH, _REF, _RULE, _STANDARD):
        text = rx.sub(lambda m: " " * len(m[0]), text)
    return text


def figures(text: str) -> list[tuple[str, float, float]]:
    """(as written, value, tolerance) for each figure that must be supported."""
    return [x[2:] for x in spans(text)]


def spans(text: str) -> list[tuple[int, int, str, float, float]]:
    """The same with where each stands in the text: (start, end, as written, value, tolerance)."""
    out = []
    for m in _NUM.finditer(_strip(text)):
        raw, unit = m[1].rstrip(","), m[2]
        digits = raw.replace(",", "")
        if len(digits) >= _ID_DIGITS and "." not in digits:
            continue                                  # an identifier: see identifiers()
        v = float(digits)
        places = len(digits.split(".")[1]) if "." in digits else 0
        scale = UNIT.get(unit, 1.0)
        if unit in UNIT or unit in ("%", "％"):
            pass
        elif v < 1000 and not places:
            continue                                  # a count
        elif 1900 <= v <= 2100 and "," not in raw and not places:
            continue                                  # a year
        out.append((*m.span(), m[0].strip(), v * scale, 0.5 * 10 ** -places * scale + 1e-6))
    return out


def unfold(ref: str) -> list[str]:
    """"CHK:113-115" as the three records it stands for; any other reference as it is."""
    m = _RANGE.fullmatch(ref)
    a, b = (int(m[2]), int(m[3])) if m else (0, 0)
    return [f"{m[1]}:{i}" for i in range(a, b + 1)] if 0 < b - a < 50 else [ref]


def refs(text: str) -> list[str]:
    """Record references written in the text itself."""
    return list(dict.fromkeys(r for x in _REF.findall(text) for r in unfold(x)))


def identifiers(text: str) -> set[str]:
    return set(re.findall(rf"(?<!\d)\d{{{_ID_DIGITS},}}(?!\d)", text))


def _values(records: list[dict]) -> list[float]:
    text = " ".join(json.dumps(r, ensure_ascii=False) for r in records)
    vals = [abs(float(x.replace(",", ""))) for x in
            re.findall(r"\d[\d,]*(?:\.\d+)?", text) if x.strip(",")]
    amounts = [abs(a) for a in map(amount, records) if a is not None]
    if len(amounts) > 1:
        vals.append(round(sum(amounts), 2))
    return vals


def problems(text: str, records: list[dict]) -> list[str]:
    """What the draft says that the cited records do not; empty when all is supported."""
    src = " ".join(json.dumps(r, ensure_ascii=False) for r in records)
    vals = _values(records)
    out = [f"金额或比率 {raw} 不在所引用的证据中" for raw, v, tol in figures(text)
           if not any(abs(v - x) <= tol or 0 <= x - v < 2 * tol for x in vals)]
    out += [f"日期 {d} 不在所引用的证据中" for d in sorted(_dates(text) - _dates(src))]
    out += [f"凭证 {v} 不在所引用的证据中" for v in sorted(_vouchers(text) - _vouchers(src) - _missing(src))]
    out += [f"编号 {i} 不在所引用的证据中" for i in sorted(identifiers(text))
            if i not in src]
    return list(dict.fromkeys(out))
