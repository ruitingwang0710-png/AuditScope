"""
engines/sampling_history.py - Sampling run history & comparison (V3)
====================================================================
Every sampling run is kept (parameters + a snapshot of its samples) so the
team can show *why* the sample changed between runs - e.g. after materiality
was revised, red flags were cleared, or evidence was linked.

compare_runs() matches samples on (entity_id, account_code, transaction_hash):
  added      in the newer run only
  removed    in the older run only
  changed    in both, but sample_type or selection_reason differs
Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

from typing import Any


def _key(r: dict[str, Any]) -> tuple:
    return (int(r["entity_id"]), str(r["account_code"]), str(r["transaction_hash"]))


def compare_runs(old: list[dict[str, Any]], new: list[dict[str, Any]]
                 ) -> dict[str, Any]:
    a = {_key(r): r for r in old}
    b = {_key(r): r for r in new}
    added = [b[k] for k in sorted(b.keys() - a.keys())]
    removed = [a[k] for k in sorted(a.keys() - b.keys())]
    changed = []
    for k in sorted(a.keys() & b.keys()):
        x, y = a[k], b[k]
        if (x.get("sample_type"), x.get("selection_reason")) != \
                (y.get("sample_type"), y.get("selection_reason")):
            changed.append({"entity_id": k[0], "account_code": k[1],
                            "transaction_hash": k[2],
                            "old_type": x.get("sample_type"),
                            "new_type": y.get("sample_type"),
                            "old_reason": x.get("selection_reason"),
                            "new_reason": y.get("selection_reason")})
    return {"added": added, "removed": removed, "changed": changed,
            "unchanged": len(a.keys() & b.keys()) - len(changed)}
