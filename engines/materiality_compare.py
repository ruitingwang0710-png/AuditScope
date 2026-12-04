"""
engines/materiality_compare.py - Compare materiality versions (V3)
==================================================================
A materiality revision is only half a decision until you know what it does
to the audit. For any two versions (or a version and an unsaved proposal):

  compare_versions  inputs and outputs side by side with the change
  pm_drivers        how much of the PM change each input caused
                    (log-mean Divisia split: the effects add up exactly to
                    the PM change, whatever order the inputs moved in)
  version_impact    account scope under each version (score_accounts) and
                    the samples each version would draw (select_samples on
                    the same population, red flags and tested items) - the
                    same engines the workflow uses, run in memory, nothing saved

Component scope does not depend on materiality (it is driven by each
component's share of the group and its risk), so only account scope and
sampling are compared. Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any

from .account_scoping import score_accounts
from .sampling import select_samples

FIELDS = [  # (field, label, kind)
    ("benchmark_type", "Benchmark", "text"),
    ("benchmark_amount", "Benchmark amount", "amount"),
    ("percentage", "Percentage", "pct"),
    ("adjustment_factor", "Adjustment factor", "factor"),
    ("te_percentage", "TE % of PM", "pct"),
    ("sad_percentage", "SAD % of PM", "pct"),
    ("pm", "PM", "amount"),
    ("te", "TE (performance)", "amount"),
    ("sad", "SAD (clearly trivial)", "amount"),
]
PM_INPUTS = [("benchmark_amount", "Benchmark amount"), ("percentage", "Percentage"),
             ("adjustment_factor", "Adjustment factor")]


def _f(v: Any) -> float:
    try:
        x = float(v)
        return 0.0 if x != x else x
    except (TypeError, ValueError):
        return 0.0


def compare_versions(a: dict, b: dict) -> list[dict[str, Any]]:
    """One row per input / output: a, b, change and relative change (b vs a)."""
    rows = []
    for field, label, kind in FIELDS:
        va, vb = a.get(field), b.get(field)
        row = {"field": field, "label": label, "kind": kind, "a": va, "b": vb,
               "change": None, "change_pct": None}
        if kind != "text":
            va, vb = _f(va), _f(vb)
            row.update(a=va, b=vb, change=round(vb - va, 6),
                       change_pct=round((vb - va) / va, 6) if va else None)
        rows.append(row)
    return rows


def _logmean(x: float, y: float) -> float:
    return x if math.isclose(x, y) else (y - x) / (math.log(y) - math.log(x))


def pm_drivers(a: dict, b: dict) -> list[dict[str, Any]]:
    """
    Split PM(b) - PM(a) over benchmark amount, percentage and adjustment factor.
    PM = amount x pct x factor, so with every value positive the log-mean
    Divisia split is exact: effect_i = L(PM_a, PM_b) x ln(x_i,b / x_i,a).
    If a value is zero, inputs are swapped in one at a time instead.
    """
    xa = [_f(a.get(f)) for f, _ in PM_INPUTS]
    xb = [_f(b.get(f)) for f, _ in PM_INPUTS]
    pa, pb = math.prod(xa), math.prod(xb)
    if all(v > 0 for v in xa + xb):
        lm = _logmean(pa, pb)
        effects = [lm * math.log(y / x) for x, y in zip(xa, xb)]
    else:                                   # sequential substitution
        effects, cur = [], list(xa)
        for i in range(len(cur)):
            before = math.prod(cur)
            cur[i] = xb[i]
            effects.append(math.prod(cur) - before)
    return [{"driver": label, "a": x, "b": y, "effect": round(e, 2)}
            for (_, label), x, y, e in zip(PM_INPUTS, xa, xb, effects)]


def _key(row: dict) -> tuple[int, str]:
    return int(row["entity_id"]), str(row["account_code"])


def version_impact(accounts: list[dict], populations: dict[tuple, list[dict]],
                   a: dict, b: dict, sampling_config: dict | None = None,
                   red_flag_scores: dict | None = None,
                   tested: set[str] | None = None) -> dict[str, Any]:
    """
    accounts:     account rows (figures after audit adjustments)
    populations:  {(entity_id, account_code): [transactions with hashes]}
    Returns scope_changes, per-version account counts, per-account samples
    and totals for versions a and b.
    """
    scored = {}
    for tag, v in (("a", a), ("b", b)):
        scored[tag] = {_key(r): r for r in score_accounts(accounts, _f(v["te"]),
                                                           _f(v["sad"]))}
    changes = []
    for k, ra in scored["a"].items():
        rb = scored["b"][k]
        if ra["testing_type"] != rb["testing_type"]:
            changes.append({"entity_id": k[0], "account_code": k[1],
                            "account_name": ra.get("account_name"),
                            "a": ra["testing_type"], "b": rb["testing_type"],
                            "reason_b": rb["testing_reason"]})

    rows, totals = [], {}
    for tag, v in (("a", a), ("b", b)):
        totals[tag] = Counter()
        totals[tag]["accounts_to_test"] = sum(r["testing_required"] == 1
                                              for r in scored[tag].values())
    for k in sorted(scored["a"]):
        row = {"entity_id": k[0], "account_code": k[1],
               "account_name": scored["a"][k].get("account_name")}
        for tag, v in (("a", a), ("b", b)):
            n = Counter()
            if scored[tag][k]["testing_required"] == 1 and populations.get(k):
                for s in select_samples(populations[k], _f(v["te"]), tested or set(),
                                        sampling_config, red_flag_scores or {}):
                    n["Target" if s["sample_type"] == "Target" else "Other"] += 1
            row[f"target_{tag}"], row[f"other_{tag}"] = n["Target"], n["Other"]
            row[f"testing_type_{tag}"] = scored[tag][k]["testing_type"]
            totals[tag]["target"] += n["Target"]
            totals[tag]["other"] += n["Other"]
        if any(row[f] for f in ("target_a", "other_a", "target_b", "other_b")):
            rows.append(row)
    for tag in ("a", "b"):
        totals[tag]["samples"] = totals[tag]["target"] + totals[tag]["other"]
    return {"scope_changes": changes, "accounts": rows,
            "totals": {t: dict(c) for t, c in totals.items()}}
