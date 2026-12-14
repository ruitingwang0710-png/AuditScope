"""
engines/benford.py - Leading-digit analysis (Benford's law), V4.3
================================================================
Amounts that arise naturally and span several orders of magnitude (expense
claims, invoices, payments) have leading digits that follow Benford's law:
P(first digits = d) = log10(1 + 1/d). An excess of one digit or digit pair
- for example claims just under an approval limit - is a prompt to look at
those entries, never a finding by itself.

Method as published by Nigrini (Forensic Analytics, 2nd ed., 2020) and
implemented in open-source tools such as benford_py (BSD-3): first-digit and
first-two-digits tests, z-statistic per digit with continuity correction,
and mean absolute deviation (MAD) with Nigrini's conformity ranges. Written
here from the formulas; no code copied.

Limits, stated on screen: the test needs many amounts (example parameters:
500 for the first digit, 1,000 for the first two), amounts under 10 are
left out, and assigned numbers, prices or amounts capped by policy do not
follow the law. Nigrini's MAD ranges were set for large data sets: with a
thousand amounts that follow the law exactly, sampling noise alone gives a
first-two-digits MAD of about 0.0024, beyond his "nonconformity" bound. The
result therefore also gives the MAD that noise alone would produce for this
count (normal approximation, checked by simulation), and the per-digit z
test - which allows for the count - is what raises flags. Pure functions.
"""
from __future__ import annotations

import math
from collections import Counter

MIN_AMOUNT = 10.0
# z >= 3.5: with 90 two-digit bins, about 4% of populations that follow the law
# exactly still show one spike by chance (simulated; 3.0 gives about 18%)
DEFAULTS = {"min_n_first": 500, "min_n_two": 1000, "z_limit": 3.5, "min_excess": 5,
            "max_spikes": 3}
# Nigrini's MAD conformity ranges (upper bounds), first digit and first two digits
MAD_RANGES = {1: [(0.006, "close"), (0.012, "acceptable"), (0.015, "marginal")],
              2: [(0.0012, "close"), (0.0018, "acceptable"), (0.0022, "marginal")]}
CONFORMITY = {"close": "高度符合", "acceptable": "可接受", "marginal": "勉强可接受",
              "nonconformity": "不符合", "insufficient": "数据不足"}
CONFORMITY_EN = {"close": "Close conformity", "acceptable": "Acceptable conformity",
                 "marginal": "Marginally acceptable", "nonconformity": "Nonconformity",
                 "insufficient": "Insufficient data"}


def bins(digits: int) -> range:
    return range(1, 10) if digits == 1 else range(10, 100)


def expected(d: int) -> float:
    return math.log10(1 + 1 / d)


def leading(amount: float, digits: int) -> int | None:
    """First one or two significant digits of |amount|; None under MIN_AMOUNT."""
    a = abs(round(float(amount), 2))
    if a < MIN_AMOUNT:
        return None
    s = str(int(a))
    return int(s[:digits])


def z_stat(observed: float, expected_p: float, n: int) -> float:
    """Nigrini's z for one digit: |p_o - p_e| with a continuity correction of 1/(2n)."""
    diff = abs(observed - expected_p)
    corr = 1 / (2 * n)
    if diff > corr:
        diff -= corr
    return diff / math.sqrt(expected_p * (1 - expected_p) / n)


def noise_mad(n: int, digits: int) -> float:
    """
    MAD expected from sampling noise alone when n amounts follow the law
    exactly: mean over the bins of E|p_o - p_e| = sqrt(2/pi) * sd(p_o).
    """
    bs = bins(digits)
    return sum(math.sqrt(2 / math.pi) * math.sqrt(expected(d) * (1 - expected(d)) / n)
               for d in bs) / len(bs)


def conformity(mad: float, digits: int) -> str:
    for upper, label in MAD_RANGES[digits]:
        if mad <= upper:
            return label
    return "nonconformity"


def analyse(amounts: list[float], digits: int = 1, params: dict | None = None) -> dict:
    """
    Returns {"digits", "n", "n_small", "min_n", "rows": [{digit, count, actual,
    expected, expected_count, excess, z}], "mad", "mad_noise", "conformity",
    "spikes"}; below the minimum count the result has no conformity and no
    spikes. A spike is a digit with at least min_excess more amounts than
    expected and z >= z_limit, largest z first.
    """
    p = {**DEFAULTS, **(params or {})}
    lead = [leading(a, digits) for a in amounts]
    keep = [d for d in lead if d is not None]
    n, small = len(keep), len(lead) - len(keep)
    need = int(p["min_n_first"] if digits == 1 else p["min_n_two"])
    out = {"digits": digits, "n": n, "n_small": small, "min_n": need, "rows": [],
           "mad": None, "mad_noise": None, "conformity": "insufficient", "spikes": []}
    if n == 0:
        return out
    cnt = Counter(keep)
    rows = []
    for d in bins(digits):
        e = expected(d)
        a = cnt.get(d, 0) / n
        rows.append({"digit": d, "count": cnt.get(d, 0), "actual": a, "expected": e,
                     "expected_count": e * n, "excess": cnt.get(d, 0) - e * n,
                     "z": z_stat(a, e, n)})
    out["rows"] = rows
    out["mad"] = sum(abs(r["actual"] - r["expected"]) for r in rows) / len(rows)
    out["mad_noise"] = noise_mad(n, digits)
    if n < need:
        return out
    out["conformity"] = conformity(out["mad"], digits)
    sp = [r for r in rows if r["excess"] >= p["min_excess"] and r["z"] >= p["z_limit"]]
    out["spikes"] = sorted(sp, key=lambda r: -r["z"])[:int(p["max_spikes"])]
    return out


def magnitude(amount: float) -> int:
    """k for 10**k <= |amount| < 10**(k+1)."""
    return len(str(int(abs(round(float(amount), 2))))) - 1


def spike_bands(amounts: list[float], digit: int, min_excess: int) -> list[dict]:
    """
    Where a first-two-digits spike sits: per order of magnitude, the amounts
    starting with `digit` against what the law expects from the number of
    amounts of that magnitude. Bands at least min_excess over expectation,
    largest excess first; [] when the excess is spread thin.
    """
    keep = [a for a in amounts if abs(a) >= MIN_AMOUNT]
    by_mag = Counter(magnitude(a) for a in keep)
    hit = Counter(magnitude(a) for a in keep if leading(a, 2) == digit)
    out = []
    for k, o in hit.items():
        e = by_mag[k] * expected(digit)
        if o - e >= min_excess:
            out.append({"magnitude": k, "low": digit * 10 ** (k - 1),
                        "high": (digit + 1) * 10 ** (k - 1), "count": o, "expected": e})
    return sorted(out, key=lambda b: -(b["count"] - b["expected"]))


def journal_groups(lines: list[dict], skip=None) -> dict[tuple[str, str], list[dict]]:
    """
    In-period journal lines by (account, side): a homogeneous population is
    tested, not the whole journal at once (each amount would appear on both
    sides). skip(line) leaves out closing entries.
    """
    g: dict[tuple[str, str], list[dict]] = {}
    for ln in lines:
        if not ln.get("in_period", 1) or (skip and skip(ln)):
            continue
        if ln.get("debit"):
            g.setdefault((ln["account_code"], "借方"), []).append(ln)
        elif ln.get("credit"):
            g.setdefault((ln["account_code"], "贷方"), []).append(ln)
    return g


def line_amount(ln: dict) -> float:
    return abs(ln.get("debit") or 0) or abs(ln.get("credit") or 0)
