"""
engines/sampling.py - Sampling engine (Module 5)
================================================
For a transaction population within a testable account, selects:

  A. Target items  - directed selection of inherently risky / material items:
       - amount >= TE (large / material)
       - round amounts over a threshold (potential fabrication)
       - month-end / year-end postings (cut-off risk)
       - red-flag score >= red_flag_threshold (Module 8 linkage)

  B. NSS items     - a fixed-size non-statistical sample drawn from the
       remaining population (excluding target-selected and already-reusable
       items); or, with config method="MUS", a monetary unit sample of that
       remainder (engines/mus.py).

Every selected item carries a selection_reason. Selection is deterministic
(seeded) so results are reproducible. Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

import random
from typing import Any

from .hashing import generate_transaction_hash
from .mus import select_mus

DEFAULT_CONFIG = {
    "nss_sample_size": 5,       # fixed NSS count per account
    "round_amount_min": 1000,   # round-amount rule only applies above this
    "seed": 2026,
    "red_flag_threshold": 70,   # red-flag score that forces a target selection
    "method": "NSS",            # NSS or MUS for the non-target remainder
    "mus_confidence": 95,
    "mus_expected_misstatement": 0.0,
}
MONTH_END_DAYS = {"28", "29", "30", "31"}


def _is_round(amount: float, floor: float) -> bool:
    return amount > floor and amount % 1000 == 0


def _is_period_end(date_str: str) -> bool:
    # expects YYYY-MM-DD...; treat day-of-month in {28..31} as period-end proxy,
    # and December as year-end.
    s = str(date_str)
    if len(s) < 10:
        return False
    day = s[8:10]
    return day in MONTH_END_DAYS


def _target_reason(amount, te, date_str, round_floor,
                   red_flag: dict | None = None, rf_threshold: float = 101
                   ) -> str | None:
    reasons = []
    if red_flag and red_flag["score"] >= rf_threshold:
        reasons.append(f"red flag score {red_flag['score']:.0f} "
                       f"({', '.join(red_flag['alert_types'])})")
    if amount >= te:
        reasons.append(f"amount {amount:,.0f} >= TE {te:,.0f}")
    if _is_round(amount, round_floor):
        reasons.append("round amount (potential fabrication)")
    if _is_period_end(date_str):
        reasons.append("month/year-end posting (cut-off risk)")
    return "; ".join(reasons) if reasons else None


# CSA 1314 keeps "selecting specific items" apart from audit sampling: items
# picked because they are large, key or flagged are tested in full as
# specific items and are NOT a sample from which the population is projected.
SELECTION_KIND = {"Target": "选取特定项目（非审计抽样）", "NSS": "非统计抽样",
                  "MUS": "统计抽样（货币单元抽样）", "ALL": "检查全部项目"}
SELECTION_KIND_EN = {"Target": "Specific items (not sampling)",
                     "NSS": "Non-statistical sampling",
                     "MUS": "Statistical sampling (MUS)", "ALL": "100% examination"}


def select_samples(transactions: list[dict[str, Any]], te: float,
                   already_tested_hashes: set[str] | None = None,
                   config: dict | None = None,
                   red_flag_scores: dict[str, dict] | None = None,
                   plans_out: list | None = None) -> list[dict[str, Any]]:
    """
    transactions: population for ONE account (each dict has amount,
                  transaction_date, and hashable key fields).
    te: performance materiality threshold.
    already_tested_hashes: hashes already tested (become reuse candidates,
                  excluded from fresh NSS).
    red_flag_scores: {hash: {"score", "alert_types"}} from
                  engines.red_flags.transaction_risk_scores; hashes scoring
                  >= config["red_flag_threshold"] are selected as Target.
    plans_out:    if given and method is MUS, the MUS plan is appended to it.
    Returns a list of sample dicts:
        transaction_hash, sample_type, selection_reason,
        testing_status, reuse_status
    """
    cfg = {**DEFAULT_CONFIG, **(config or {})}
    tested = already_tested_hashes or set()
    flags = red_flag_scores or {}
    rng = random.Random(cfg["seed"])

    # ensure hashes present
    pop = []
    for t in transactions:
        row = dict(t)
        row["transaction_hash"] = row.get("transaction_hash") or generate_transaction_hash(t)
        pop.append(row)

    samples: list[dict[str, Any]] = []
    target_hashes: set[str] = set()

    # A. Target
    for t in pop:
        amount = abs(float(t.get("amount", 0) or 0))
        reason = _target_reason(amount, te, t.get("transaction_date", ""),
                                cfg["round_amount_min"],
                                flags.get(t["transaction_hash"]),
                                cfg["red_flag_threshold"])
        if reason:
            h = t["transaction_hash"]
            target_hashes.add(h)
            samples.append({
                "transaction_hash": h,
                "sample_type": "Target",
                "selection_reason": reason,
                "testing_status": "Not tested",
                "reuse_status": "Reuse Candidate" if h in tested else "-",
            })

    # B. NSS on the remainder (exclude target-selected and already-tested)
    remainder = [t for t in pop
                 if t["transaction_hash"] not in target_hashes
                 and t["transaction_hash"] not in tested]
    # de-duplicate remainder by hash (same economic txn counted once)
    seen: set[str] = set()
    unique_remainder = []
    for t in remainder:
        if t["transaction_hash"] not in seen:
            seen.add(t["transaction_hash"])
            unique_remainder.append(t)

    if cfg["method"] == "MUS":
        mus_samples, plan = select_mus(unique_remainder, te, int(cfg["mus_confidence"]),
                                       float(cfg["mus_expected_misstatement"]),
                                       cfg["seed"])
        if plans_out is not None:
            plans_out.append(plan)
        return samples + mus_samples

    n = min(cfg["nss_sample_size"], len(unique_remainder))
    for t in rng.sample(unique_remainder, n) if n else []:
        samples.append({
            "transaction_hash": t["transaction_hash"],
            "sample_type": "NSS",
            "selection_reason": "random non-statistical sample",
            "testing_status": "Not tested",
            "reuse_status": "-",
        })

    return samples
