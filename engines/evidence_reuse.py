"""
engines/evidence_reuse.py - Evidence Reuse Tracker (Module 7)
=============================================================
When a transaction (identified by its hash) is selected under one account and
has already been tested under ANOTHER account, decide how much of that earlier
work can be reused - not "tested once, skip it", but fine-grained reuse based
on assertion coverage:

    assertions already tested (Pass, other accounts)  ∩  assertions required here
    = all required covered   -> Reusable
    = some covered           -> Partially reusable  (lists what is still to do)
    = none covered           -> Not reusable
    no prior evidence        -> "-"

Rules:
  * only tests with result "Pass" provide reusable evidence; an "Exception" on a
    required assertion is never reused and is called out in the reason;
  * evidence recorded under the SAME account is the sample's own testing and
    drives testing_status (Not tested / In progress / Tested), not reuse.

Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

from typing import Any, Iterable

ASSERTIONS = ["Occurrence", "Existence", "Completeness", "Accuracy",
              "Valuation", "Cutoff", "Rights"]

# account_type -> required assertions (see DATA_MODEL.md, assertion_requirements)
DEFAULT_ASSERTION_REQUIREMENTS: dict[str, list[str]] = {
    "Revenue":   ["Occurrence", "Accuracy", "Cutoff", "Completeness"],
    "Asset":     ["Existence", "Valuation", "Accuracy", "Rights"],
    "Expense":   ["Occurrence", "Accuracy", "Cutoff"],
    "Liability": ["Completeness", "Valuation", "Rights"],
}

# Assumed effort of one fresh sample test, used for the "time saved" metric.
DEFAULT_MINUTES_PER_SAMPLE = 15

REUSABLE = "Reusable"
PARTIAL = "Partially reusable"
NOT_REUSABLE = "Not reusable"
NO_PRIOR = "-"

_ALIASES = {"cut-off": "Cutoff", "cut off": "Cutoff", "rights & obligations": "Rights",
            "rights and obligations": "Rights", "valuation & allocation": "Valuation"}


def normalize_assertion(name: Any) -> str:
    """Map free-text assertion names to the canonical list (case/hyphen tolerant)."""
    s = str(name or "").strip()
    key = s.casefold()
    if key in _ALIASES:
        return _ALIASES[key]
    for a in ASSERTIONS:
        if a.casefold() == key:
            return a
    return s.title()


def _order(assertions: Iterable[str]) -> list[str]:
    """Sort assertions in canonical order (unknown names last, alphabetically)."""
    rank = {a: i for i, a in enumerate(ASSERTIONS)}
    return sorted(set(assertions), key=lambda a: (rank.get(a, len(rank)), a))


def requirements_from_rows(rows: Iterable[dict[str, Any]]) -> dict[str, list[str]]:
    """Build {account_type: [assertions]} from assertion_requirements table rows."""
    out: dict[str, list[str]] = {}
    for r in rows:
        if int(r.get("is_required", 1) or 0) != 1:
            continue
        out.setdefault(str(r["account_type"]).strip(), []).append(
            normalize_assertion(r["assertion"]))
    return {k: _order(v) for k, v in out.items()}


def required_assertions(account_type: str,
                        requirements: dict[str, list[str]] | None = None) -> list[str]:
    reqs = requirements or DEFAULT_ASSERTION_REQUIREMENTS
    return _order(normalize_assertion(a) for a in reqs.get(str(account_type).strip(), []))


def _is_pass(test: dict[str, Any]) -> bool:
    return str(test.get("test_result", "")).strip().casefold() == "pass"


def assess_reuse(prior_tests: list[dict[str, Any]], account_code: str,
                 account_type: str,
                 requirements: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """
    prior_tests: evidence_tests rows for ONE transaction hash (any account).
    account_code / account_type: the account the transaction is now selected under.
    Returns reuse_status, covered, missing, exceptions, source_accounts, reuse_reason.
    """
    required = required_assertions(account_type, requirements)
    other = [t for t in prior_tests
             if str(t.get("tested_account", "")) != str(account_code)]

    if not other:
        return {"reuse_status": NO_PRIOR, "covered": [], "missing": required,
                "exceptions": [], "source_accounts": [],
                "reuse_reason": "No prior evidence under other accounts"}

    passed = {normalize_assertion(t["assertion"]) for t in other if _is_pass(t)}
    failed = {normalize_assertion(t["assertion"]) for t in other if not _is_pass(t)}
    covered = _order(a for a in required if a in passed)
    exceptions = _order(a for a in required if a in failed and a not in passed)
    missing = _order(a for a in required if a not in passed)
    sources = sorted({str(t.get("tested_account", "")) for t in other})

    if not required:
        status = NOT_REUSABLE
        reason = (f"No assertion requirements defined for account type "
                  f"'{account_type}'; cannot assess reuse")
    elif not missing:
        status = REUSABLE
        reason = (f"All required assertions ({', '.join(required)}) already tested "
                  f"under {', '.join(sources)}; reuse evidence")
    elif covered:
        status = PARTIAL
        reason = (f"{', '.join(covered)} covered by {', '.join(sources)}; "
                  f"perform only {', '.join(missing)}")
    else:
        status = NOT_REUSABLE
        reason = (f"Prior tests under {', '.join(sources)} cover none of the required "
                  f"assertions ({', '.join(required)})")
    if exceptions:
        reason += f"; prior EXCEPTION on {', '.join(exceptions)} - investigate, do not reuse"

    return {"reuse_status": status, "covered": covered, "missing": missing,
            "exceptions": exceptions, "source_accounts": sources,
            "reuse_reason": reason}


def own_testing_status(own_tests: list[dict[str, Any]], account_type: str,
                   requirements: dict[str, list[str]] | None = None) -> str:
    """Status of the sample's OWN testing under its account."""
    required = set(required_assertions(account_type, requirements))
    done = {normalize_assertion(t["assertion"]) for t in own_tests}
    if not done:
        return "Not tested"
    if required and required <= done:
        return "Tested"
    return "In progress"


def assess_samples(samples: list[dict[str, Any]], tests: list[dict[str, Any]],
                   account_types: dict[tuple[Any, str], str],
                   requirements: dict[str, list[str]] | None = None
                   ) -> list[dict[str, Any]]:
    """
    samples: sample rows (entity_id, account_code, transaction_hash, ...).
    tests: all evidence_tests rows.
    account_types: {(entity_id, account_code): account_type}.
    Returns copies of the samples with testing_status, reuse_status, reuse_reason
    and assertions_to_perform filled in.
    """
    by_hash: dict[str, list[dict[str, Any]]] = {}
    for t in tests:
        by_hash.setdefault(t["transaction_hash"], []).append(t)

    out = []
    for s in samples:
        row = dict(s)
        h = s["transaction_hash"]
        code = str(s.get("account_code", ""))
        atype = account_types.get((s.get("entity_id"), code), "")
        hist = by_hash.get(h, [])
        own = [t for t in hist if str(t.get("tested_account", "")) == code]
        r = assess_reuse(hist, code, atype, requirements)
        row["testing_status"] = own_testing_status(own, atype, requirements)
        row["reuse_status"] = r["reuse_status"]
        row["reuse_reason"] = r["reuse_reason"]
        own_done = {normalize_assertion(t["assertion"]) for t in own}
        row["assertions_reused"] = ", ".join(r["covered"])
        row["assertions_to_perform"] = ", ".join(
            a for a in r["missing"] if a not in own_done)
        out.append(row)
    return out


def reuse_summary(assessed: list[dict[str, Any]], account_types: dict | None = None,
                  requirements: dict[str, list[str]] | None = None,
                  minutes_per_sample: float = DEFAULT_MINUTES_PER_SAMPLE
                  ) -> dict[str, Any]:
    """
    Dashboard metrics. Time saved = fully reusable samples x minutes, plus for
    partially reusable samples the covered share of the required assertions.
    """
    account_types = account_types or {}
    counts = {REUSABLE: 0, PARTIAL: 0, NOT_REUSABLE: 0, NO_PRIOR: 0}
    saved_samples = 0.0
    for s in assessed:
        st = s.get("reuse_status", NO_PRIOR)
        counts[st] = counts.get(st, 0) + 1
        if st == REUSABLE:
            saved_samples += 1
        elif st == PARTIAL:
            atype = account_types.get((s.get("entity_id"), str(s.get("account_code"))), "")
            req = required_assertions(atype, requirements)
            reused = {a for a in str(s.get("assertions_reused", "")).split(", ") if a}
            if req:
                saved_samples += len(reused & set(req)) / len(req)
    minutes = saved_samples * minutes_per_sample
    return {
        "samples": len(assessed),
        "reusable": counts[REUSABLE],
        "partially_reusable": counts[PARTIAL],
        "not_reusable": counts[NOT_REUSABLE],
        "no_prior_evidence": counts[NO_PRIOR],
        "duplicate_samples_avoided": counts[REUSABLE],
        "equivalent_samples_saved": round(saved_samples, 2),
        "estimated_minutes_saved": round(minutes, 1),
        "estimated_hours_saved": round(minutes / 60, 2),
    }
