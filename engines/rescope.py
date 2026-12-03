"""
engines/rescope.py - Re-scope after audit adjustments (V3)
==========================================================
Audit adjustments change the numbers that planning decisions were based on.
This engine applies recorded adjustments to the planning figures and reports
what the change does to materiality and scope.

Adjustment lines: entity_id, account_code, amount (signed: + increases the
account as presented), optional account_type (needed when the account is not
in the trial-balance extract). Enter both sides of a journal as two lines.

Effect of a line by account type:
  Revenue    component revenue += amount, PBT += amount, account balance += amount
  Expense    component PBT -= amount,                      account balance += amount
  Asset / Liability / other                                account balance += amount

Benchmark change (for a new materiality version):
  PBT     sum(revenue lines) - sum(expense lines)
  Revenue sum(revenue lines)
  Assets  sum(asset lines)
  Equity  same as PBT (profit flows to retained earnings)

Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any


def _f(v) -> float:
    try:
        x = float(v)
        return 0.0 if x != x else x
    except (TypeError, ValueError):
        return 0.0


def _line_type(adj: dict, account_types: dict) -> str:
    given = adj.get("account_type")
    if given and str(given).strip() and str(given) != "nan":
        return str(given).strip()
    return account_types.get((int(adj["entity_id"]), str(adj["account_code"])), "")


def apply_adjustments(components: list[dict[str, Any]], accounts: list[dict[str, Any]],
                      adjustments: list[dict[str, Any]]
                      ) -> tuple[list[dict], list[dict]]:
    """
    Return adjusted copies of components (with pbt_adjustment /
    revenue_adjustment) and accounts (with adjustment_total); original figures
    are kept as *_unadjusted.
    """
    types = {(int(a["entity_id"]), str(a["account_code"])): a.get("account_type", "")
             for a in accounts}
    comp_rev, comp_pbt = defaultdict(float), defaultdict(float)
    acct_adj = defaultdict(float)
    for adj in adjustments:
        amt = _f(adj.get("amount"))
        ent, code = int(adj["entity_id"]), str(adj["account_code"])
        atype = _line_type(adj, types)
        acct_adj[(ent, code)] += amt
        if atype == "Revenue":
            comp_rev[ent] += amt
            comp_pbt[ent] += amt
        elif atype == "Expense":
            comp_pbt[ent] -= amt

    comps = []
    for c in components:
        row = dict(c)
        ent = int(c["entity_id"])
        row["revenue_unadjusted"], row["pbt_unadjusted"] = _f(c.get("revenue")), _f(c.get("pbt"))
        row["revenue"] = row["revenue_unadjusted"] + comp_rev[ent]
        row["pbt"] = row["pbt_unadjusted"] + comp_pbt[ent]
        row["pbt_adjustment"] = comp_pbt[ent]
        row["revenue_adjustment"] = comp_rev[ent]
        comps.append(row)
    accts = []
    for a in accounts:
        row = dict(a)
        k = (int(a["entity_id"]), str(a["account_code"]))
        row["balance_unadjusted"] = _f(a.get("balance"))
        row["balance"] = row["balance_unadjusted"] + acct_adj[k]
        row["movement"] = _f(a.get("movement")) + abs(acct_adj[k])
        row["adjustment_total"] = acct_adj[k]
        accts.append(row)
    return comps, accts


def benchmark_delta(adjustments: list[dict[str, Any]], accounts: list[dict[str, Any]],
                    benchmark_type: str) -> float:
    types = {(int(a["entity_id"]), str(a["account_code"])): a.get("account_type", "")
             for a in accounts}
    by_type = defaultdict(float)
    for adj in adjustments:
        by_type[_line_type(adj, types)] += _f(adj.get("amount"))
    pbt = by_type["Revenue"] - by_type["Expense"]
    return {"PBT": pbt, "Revenue": by_type["Revenue"], "Assets": by_type["Asset"],
            "Equity": pbt}.get(benchmark_type, 0.0)


def revised_materiality_inputs(active: dict[str, Any], delta: float,
                               reason: str) -> dict[str, Any]:
    """Inputs for compute_materiality: the active version with the benchmark moved."""
    return {"benchmark_type": active["benchmark_type"],
            "benchmark_amount": max(0.0, _f(active["benchmark_amount"]) + delta),
            "percentage": active["percentage"],
            "adjustment_factor": active["adjustment_factor"],
            "te_percentage": active["te_percentage"],
            "sad_percentage": active["sad_percentage"],
            "reason_for_revision": reason}


def compare_scopes(before_comp: list[dict], after_comp: list[dict],
                   before_acc: list[dict], after_acc: list[dict]) -> list[dict[str, Any]]:
    """Rows describing every component / account whose decision changed."""
    changes = []
    b = {int(c["entity_id"]): c for c in before_comp}
    for c in after_comp:
        old = b.get(int(c["entity_id"]), {})
        if old.get("scope_decision") != c.get("scope_decision"):
            changes.append({"level": "Component", "entity_id": int(c["entity_id"]),
                            "item": c.get("entity_name"),
                            "before": old.get("scope_decision"),
                            "after": c.get("scope_decision"),
                            "reason": c.get("scope_reason")})
    b = {(int(a["entity_id"]), str(a["account_code"])): a for a in before_acc}
    for a in after_acc:
        k = (int(a["entity_id"]), str(a["account_code"]))
        old = b.get(k, {})
        if old.get("testing_type") != a.get("testing_type"):
            changes.append({"level": "Account", "entity_id": k[0],
                            "item": f"{a.get('account_name')} ({k[1]})",
                            "before": old.get("testing_type"),
                            "after": a.get("testing_type"),
                            "reason": a.get("testing_reason")})
    return changes
