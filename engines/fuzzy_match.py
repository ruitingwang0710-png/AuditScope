"""
engines/fuzzy_match.py - Fuzzy transaction matching (V3)
========================================================
The exact-match hash misses the same economic transaction when one posting is
keyed slightly differently (invoice "INV-1902" vs "INV1902", a date one day
off). This engine proposes candidate pairs of DIFFERENT hashes that are probably
the same transaction:

  gates   same entity, same counterparty, amounts within tolerance,
          dates within a window
  score   50 for passing the gates
        + 30 x reference similarity (invoice / contract / bank reference,
               edit distance after removing punctuation and case)
        + 20 x date closeness

  kind    "Same transaction, different accounts"  (posting mismatch -> link
           so evidence can be reused)
          "Possible duplicate posting"            (same account -> duplicate risk)

An auditor confirms or rejects each candidate. Confirmed links are applied by
expand_tests_with_links() so evidence reuse treats linked hashes as one.
Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from itertools import combinations
from typing import Any

from .hashing import generate_transaction_hash

DEFAULT_FUZZY = {
    "max_days": 3,              # date window
    "amount_abs_tol": 1.00,     # absolute amount tolerance ...
    "amount_rel_tol": 0.005,    # ... or 0.5%, whichever is larger
    "min_score": 75,
}
REF_FIELDS = ["invoice_number", "contract_number", "bank_reference_number"]
CROSS_ACCOUNT = "Same transaction, different accounts"
SAME_ACCOUNT = "Possible duplicate posting"


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "nan")


def _norm_ref(v: Any) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v).upper())


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def ref_similarity(a: Any, b: Any) -> float | None:
    """1.0 = identical after normalising; None if either side is missing."""
    if _blank(a) or _blank(b):
        return None
    x, y = _norm_ref(a), _norm_ref(b)
    if not x and not y:
        return None
    return 1 - levenshtein(x, y) / max(len(x), len(y))


def _days(a: Any, b: Any) -> int | None:
    try:
        return abs((date.fromisoformat(str(a)[:10]) - date.fromisoformat(str(b)[:10])).days)
    except ValueError:
        return None


def _amount_ok(a: float, b: float, cfg) -> bool:
    tol = max(cfg["amount_abs_tol"], cfg["amount_rel_tol"] * max(abs(a), abs(b)))
    return abs(abs(a) - abs(b)) <= tol


def score_pair(t1: dict[str, Any], t2: dict[str, Any],
               config: dict | None = None) -> dict[str, Any] | None:
    """Score one pair; None if it fails a gate."""
    cfg = {**DEFAULT_FUZZY, **(config or {})}
    if t1.get("entity_id") != t2.get("entity_id"):
        return None
    if _blank(t1.get("counterparty_id")) or \
            str(t1.get("counterparty_id")) != str(t2.get("counterparty_id")):
        return None
    a1, a2 = float(t1.get("amount") or 0), float(t2.get("amount") or 0)
    if not _amount_ok(a1, a2, cfg):
        return None
    d = _days(t1.get("transaction_date"), t2.get("transaction_date"))
    if d is None or d > cfg["max_days"]:
        return None

    sims, notes = [], []
    for f in REF_FIELDS:
        s = ref_similarity(t1.get(f), t2.get(f))
        if s is None:
            continue
        sims.append(s)
        if s < 1 or str(t1.get(f)) != str(t2.get(f)):
            notes.append(f"{f.split('_')[0]} {t1.get(f)} vs {t2.get(f)} ({s:.0%})")
    ref = sum(sims) / len(sims) if sims else 0.0
    closeness = 1 - d / (cfg["max_days"] + 1)
    score = round(50 + 30 * ref + 20 * closeness, 1)

    reasons = [f"same counterparty {t1.get('counterparty_id')}",
               "same amount" if a1 == a2 else f"amounts {a1:,.2f} vs {a2:,.2f}",
               "same date" if d == 0 else f"dates {d} day(s) apart"]
    reasons += notes or (["references identical"] if sims else ["no references to compare"])
    same_acct = str(t1.get("account_code")) == str(t2.get("account_code"))
    return {"score": score, "kind": SAME_ACCOUNT if same_acct else CROSS_ACCOUNT,
            "reason": "; ".join(reasons)}


def find_candidates(transactions: list[dict[str, Any]],
                    config: dict | None = None) -> list[dict[str, Any]]:
    """
    Candidate pairs of different hashes scoring >= min_score, best first.
    Each: hash_a, hash_b (sorted), doc_a, doc_b, account_a, account_b, score,
    kind, reason.
    """
    cfg = {**DEFAULT_FUZZY, **(config or {})}
    rows = []
    for t in transactions:
        r = dict(t)
        r["transaction_hash"] = r.get("transaction_hash") or generate_transaction_hash(t)
        rows.append(r)
    blocks: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if not _blank(r.get("counterparty_id")):
            blocks[(r.get("entity_id"), str(r["counterparty_id"]))].append(r)

    best: dict[tuple, dict] = {}
    for block in blocks.values():
        for t1, t2 in combinations(block, 2):
            if t1["transaction_hash"] == t2["transaction_hash"]:
                continue                      # exact match already handled
            s = score_pair(t1, t2, cfg)
            if not s or s["score"] < cfg["min_score"]:
                continue
            (x, y) = sorted([t1, t2], key=lambda t: t["transaction_hash"])
            key = (x["transaction_hash"], y["transaction_hash"])
            if key not in best or s["score"] > best[key]["score"]:
                best[key] = {"hash_a": key[0], "hash_b": key[1],
                             "doc_a": x.get("document_number"),
                             "doc_b": y.get("document_number"),
                             "account_a": x.get("account_code"),
                             "account_b": y.get("account_code"),
                             "entity_id": x.get("entity_id"), **s}
    return sorted(best.values(), key=lambda c: (-c["score"], c["hash_a"], c["hash_b"]))


def link_groups(links: list[tuple[str, str]]) -> dict[str, set[str]]:
    """Union-find over confirmed (hash_a, hash_b) links -> {hash: its group}."""
    parent: dict[str, str] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in links:
        parent[find(a)] = find(b)
    groups: dict[str, set[str]] = defaultdict(set)
    for h in list(parent):
        groups[find(h)].add(h)
    return {h: g for g in groups.values() for h in g}


def expand_tests_with_links(tests: list[dict[str, Any]],
                            links: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """
    Copy each evidence test onto every hash confirmed as the same transaction,
    so assess_samples() sees it. Copies are marked in evidence_reference.
    """
    groups = link_groups(links)
    out = list(tests)
    for t in tests:
        for other in sorted(groups.get(t["transaction_hash"], set()) - {t["transaction_hash"]}):
            row = dict(t)
            row["transaction_hash"] = other
            row["evidence_reference"] = (f"{t.get('evidence_reference') or ''} "
                                         f"(via linked {t['transaction_hash']})").strip()
            out.append(row)
    return out
