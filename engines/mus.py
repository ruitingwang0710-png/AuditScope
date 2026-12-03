"""
engines/mus.py - Monetary Unit Sampling (V3)
============================================
Statistical sampling where each currency unit has an equal chance of
selection, so large items are more likely to be picked.

Planning (per account population, after target items are removed):
    n = BV x RF(0) / (TE - EM x EF)            sample size
    J = BV / n                                 sampling interval
  BV = book value, RF(0) = reliability factor for zero errors at the chosen
  confidence, EM = expected misstatement, EF = expansion factor.

Selection: systematic - a seeded random start in [0, J), then every J-th
monetary unit; the item containing each point is selected. Items >= J are
always hit ("top stratum").

Evaluation (overstatements):
  top-stratum items (book >= J): actual misstatement, no projection
  other items: tainting t = (book - audited) / book, projected = t x J
  UML = basic precision (RF(0) x J)
        + sum over taintings ranked high->low of t_k x J x (RF(k) - RF(k-1))
        + top-stratum misstatements
  Accept the population if UML <= TE.

The factors below are the standard textbook Poisson factors; they are for
demonstration and are not any firm's methodology.
Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

import math
import random
from typing import Any

# Poisson upper-limit factors for 0..5 overstatement errors
RELIABILITY_FACTORS = {
    80: [1.61, 3.00, 4.28, 5.52, 6.73, 7.91],
    90: [2.31, 3.89, 5.33, 6.69, 8.00, 9.28],
    95: [3.00, 4.75, 6.30, 7.76, 9.16, 10.52],
    99: [4.61, 6.64, 8.41, 10.05, 11.61, 13.11],
}
EXPANSION_FACTORS = {80: 1.3, 90: 1.5, 95: 1.6, 99: 1.9}


def _rf(confidence: int, k: int) -> float:
    f = RELIABILITY_FACTORS[confidence]
    if k < len(f):
        return f[k]
    return f[-1] + (k - len(f) + 1) * (f[-1] - f[-2])     # extend linearly


def plan_sample(book_value: float, te: float, confidence: int = 95,
                expected_misstatement: float = 0.0) -> dict[str, Any]:
    if confidence not in RELIABILITY_FACTORS:
        raise ValueError(f"confidence must be one of {sorted(RELIABILITY_FACTORS)}")
    if book_value <= 0:
        return {"book_value": 0.0, "sample_size": 0, "interval": None,
                "confidence": confidence, "expected_misstatement": expected_misstatement}
    denom = te - expected_misstatement * EXPANSION_FACTORS[confidence]
    if denom <= 0:
        raise ValueError("Expected misstatement is too high relative to TE "
                         "(TE - EM x expansion factor must be positive)")
    n = max(1, math.ceil(book_value * RELIABILITY_FACTORS[confidence][0] / denom))
    return {"book_value": round(book_value, 2), "sample_size": n,
            "interval": book_value / n, "confidence": confidence,
            "expected_misstatement": expected_misstatement}


def select_mus(population: list[dict[str, Any]], te: float, confidence: int = 95,
               expected_misstatement: float = 0.0, seed: int = 2026
               ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    population: unique transactions (dicts with transaction_hash and amount).
    Returns (samples, plan). Each sample: transaction_hash, sample_type "MUS",
    selection_reason, testing_status, reuse_status, book_amount.
    """
    items = [t for t in population if abs(float(t.get("amount") or 0)) > 0]
    bv = sum(abs(float(t["amount"])) for t in items)
    plan = plan_sample(bv, te, confidence, expected_misstatement)
    if not plan["sample_size"]:
        return [], {**plan, "random_start": None, "items_selected": 0}
    j = plan["interval"]
    start = random.Random(seed).uniform(0, j)
    points = [start + k * j for k in range(plan["sample_size"])]

    samples, cum, p = [], 0.0, 0
    for t in items:
        amt = abs(float(t["amount"]))
        lo, hi = cum, cum + amt
        hits = []
        while p < len(points) and points[p] < hi:
            if points[p] >= lo:
                hits.append(points[p])
            p += 1
        cum = hi
        if hits:
            top = amt >= j
            reason = (f"MUS top stratum: amount {amt:,.0f} >= interval {j:,.0f}" if top
                      else f"MUS: monetary unit {hits[0]:,.0f} (interval {j:,.0f})")
            samples.append({"transaction_hash": t["transaction_hash"],
                            "sample_type": "MUS", "selection_reason": reason,
                            "testing_status": "Not tested", "reuse_status": "-",
                            "book_amount": amt})
    plan = {**plan, "random_start": round(start, 2), "items_selected": len(samples)}
    return samples, plan


def evaluate_mus(results: list[dict[str, Any]], interval: float, te: float,
                 confidence: int = 95) -> dict[str, Any]:
    """
    results: [{"book_amount": .., "audited_amount": ..}] for the MUS items.
    Returns projected misstatement, basic precision, incremental allowance,
    UML and the conclusion against TE.
    """
    top_stratum, taintings, understatement = 0.0, [], 0.0
    for r in results:
        book = abs(float(r["book_amount"]))
        audited = float(r["audited_amount"] if r.get("audited_amount") is not None
                        else book)
        m = book - audited
        if m < 0:
            understatement += -m
            continue
        if m == 0:
            continue
        if book >= interval:
            top_stratum += m
        else:
            taintings.append(min(1.0, m / book))
    taintings.sort(reverse=True)
    basic = _rf(confidence, 0) * interval
    projected = sum(t * interval for t in taintings)
    upper_from_errors = sum(t * interval * (_rf(confidence, k) - _rf(confidence, k - 1))
                            for k, t in enumerate(taintings, 1))
    incremental = upper_from_errors - projected
    uml = basic + upper_from_errors + top_stratum
    accept = uml <= te
    return {"errors": len(taintings) + (1 if top_stratum else 0),
            "top_stratum_misstatement": round(top_stratum, 2),
            "projected_misstatement": round(projected, 2),
            "basic_precision": round(basic, 2),
            "incremental_allowance": round(incremental, 2),
            "upper_misstatement_limit": round(uml, 2),
            "understatements_found": round(understatement, 2),
            "te": te, "conclusion": (
                "Accept: UML within TE" if accept else
                "Not accepted: UML exceeds TE - extend testing or propose an adjustment")}
