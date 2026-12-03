"""
engines/red_flags.py - Red-Flag Alert Engine (Module 8, V2)
===========================================================
Rule-based anomaly detection over the transaction population. Every alert
carries alert_type / severity / alert_score / description / recommended_action
so it is explainable and reviewable.

Transaction-level rules (alert has a transaction_hash):
  DUPLICATE_INVOICE        same invoice number on different transactions
  DUPLICATE_CONTRACT       same contract number on different transactions
  DUPLICATE_BANK_REF       same bank reference on different transactions
  SAME_AMOUNT_FREQUENCY    same counterparty + same amount, repeated >= N times
  MISSING_CONTRACT         high-amount transaction with no contract number
  MISSING_BANK_RECEIPT     revenue transaction with no bank reference

Aggregate rules (transaction_hash is None; describe a population):
  PERIOD_END_CONCENTRATION share of an entity's revenue posted in the last days
                           of the financial year
  COUNTERPARTY_CONCENTRATION one customer / supplier dominates an entity's
                           revenue or expense

"Different transactions" means different transaction hashes: the same economic
transaction posted to two accounts (Revenue and AR) is NOT a duplicate.

Linkage to sampling (M5 x M8): transaction_risk_scores() turns alerts into a
per-hash score; select_samples() pulls hashes scoring >= red_flag_threshold
into the target sample. Pure functions - no DB/UI dependencies.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

from .hashing import generate_transaction_hash

DEFAULT_RULES = {
    "same_amount_min_count": 3,         # repeats of counterparty + amount
    "missing_contract_min_amount": 50000,
    "period_end_days": 7,               # last N days of the financial year
    "period_end_share": 0.30,           # revenue share posted in that window
    "concentration_share": 0.40,        # one counterparty's share of an account
    "concentration_min_txns": 2,
    "financial_year_end": "12-31",      # MM-DD
}

# base score, recommended action
RULE_META = {
    "DUPLICATE_INVOICE": (80, "Vouch both postings to the original invoice; confirm "
                              "this is not a duplicate payment / duplicate billing"),
    "DUPLICATE_CONTRACT": (55, "Inspect the contract; confirm both transactions are "
                               "genuinely separate deliveries under it"),
    "DUPLICATE_BANK_REF": (85, "Trace the bank reference to the bank statement; one "
                               "receipt cannot settle two unrelated transactions"),
    "SAME_AMOUNT_FREQUENCY": (65, "Inspect the underlying invoices and services; "
                                  "check for split purchases or fictitious billing"),
    "MISSING_CONTRACT": (70, "Obtain the contract or approval; assess authorisation "
                             "and existence of the commitment"),
    "MISSING_BANK_RECEIPT": (75, "Obtain evidence of cash receipt or subsequent "
                                 "settlement; assess occurrence of revenue"),
    "PERIOD_END_CONCENTRATION": (60, "Extend cut-off testing around year end; inspect "
                                     "delivery dates and post-year-end credit notes"),
    "COUNTERPARTY_CONCENTRATION": (50, "Assess dependency and related-party risk; "
                                       "consider confirmation of the balance"),
}

# Same invoice re-used with the SAME counterparty is a stronger duplicate signal.
SAME_COUNTERPARTY_BONUS = 10
# Each additional alert on one transaction adds this to its risk score.
STACKING_BONUS = 5


def severity_for(score: float) -> str:
    return "High" if score >= 70 else "Medium" if score >= 40 else "Low"


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "nan")


def _amt(t) -> float:
    return abs(float(t.get("amount", 0) or 0))


def make_alert_key(rule: str, subject: str) -> str:
    """
    Stable ID for an alert, independent of amounts or wording, so a review
    decision survives re-running detection: rule + what the alert is about
    (a transaction hash, or an entity / account type for aggregate rules).
    """
    digest = hashlib.sha1(f"{rule}|{subject}".encode("utf-8")).hexdigest()[:12]
    return f"ALR-{digest.upper()}"


def _alert(rule: str, t: dict | None, description: str,
           score: float | None = None, entity_id: Any = None,
           subject: str | None = None) -> dict[str, Any]:
    base, action = RULE_META[rule]
    s = min(100.0, float(score if score is not None else base))
    subj = t["transaction_hash"] if t else f"entity {entity_id}|{subject or ''}"
    return {
        "alert_key": make_alert_key(rule, subj),
        "transaction_hash": t["transaction_hash"] if t else None,
        "entity_id": t.get("entity_id") if t else entity_id,
        "alert_type": rule,
        "severity": severity_for(s),
        "alert_score": s,
        "description": description,
        "recommended_action": action,
    }


def _unique_by_hash(txns: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per economic transaction (hash); keep the first posting."""
    seen, out = set(), []
    for t in txns:
        row = dict(t)
        row["transaction_hash"] = row.get("transaction_hash") or generate_transaction_hash(t)
        if row["transaction_hash"] not in seen:
            seen.add(row["transaction_hash"])
            out.append(row)
    return out


def _is_revenue(t, account_types: dict | None) -> bool:
    code = str(t.get("account_code", ""))
    if account_types:
        atype = account_types.get((t.get("entity_id"), code))
        if atype is not None:
            return atype == "Revenue"
    return code.upper().startswith("REV")


def _account_type(t, account_types: dict | None) -> str:
    code = str(t.get("account_code", ""))
    if account_types and (t.get("entity_id"), code) in account_types:
        return account_types[(t.get("entity_id"), code)]
    return "Revenue" if code.upper().startswith("REV") else \
        "Expense" if code.upper().startswith("EXP") else "Other"


# ----------------------------------------------------------- duplicate refs
def _duplicate_ref(pop, field: str, rule: str, label: str) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for t in pop:
        ref = t.get(field)
        if not _blank(ref):
            groups[(t.get("entity_id"), str(ref).strip().casefold())].append(t)
    alerts = []
    for (_, _), rows in groups.items():
        if len(rows) < 2:
            continue
        cps = {str(r.get("counterparty_id")) for r in rows}
        for t in rows:
            others = [r for r in rows if r is not t]
            score = RULE_META[rule][0]
            if rule == "DUPLICATE_INVOICE" and len(cps) == 1:
                score += SAME_COUNTERPARTY_BONUS
            desc = (f"{label} {t.get(field)} also used by "
                    + ", ".join(f"{o.get('document_number') or o['transaction_hash']} "
                                f"({o.get('counterparty_id')}, {_amt(o):,.2f})"
                                for o in others)
                    + ("; same counterparty" if len(cps) == 1 else
                       "; different counterparties"))
            alerts.append(_alert(rule, t, desc, score))
    return alerts


# ----------------------------------------------------------- patterns
def _same_amount_frequency(pop, min_count: int) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for t in pop:
        if _blank(t.get("counterparty_id")) or _amt(t) == 0:
            continue
        groups[(t.get("entity_id"), str(t["counterparty_id"]), round(_amt(t), 2))].append(t)
    alerts = []
    for (_, cp, amount), rows in groups.items():
        if len(rows) >= min_count:
            score = RULE_META["SAME_AMOUNT_FREQUENCY"][0] + 5 * (len(rows) - min_count)
            for t in rows:
                alerts.append(_alert(
                    "SAME_AMOUNT_FREQUENCY", t,
                    f"{cp} has {len(rows)} transactions of exactly {amount:,.2f}",
                    score))
    return alerts


def _missing_refs(pop, min_amount: float, account_types) -> list[dict]:
    alerts = []
    for t in pop:
        if _blank(t.get("contract_number")) and _amt(t) >= min_amount:
            alerts.append(_alert(
                "MISSING_CONTRACT", t,
                f"{t.get('document_number') or t['transaction_hash']}: amount "
                f"{_amt(t):,.2f} >= {min_amount:,.0f} with no contract number"))
        if _blank(t.get("bank_reference_number")) and _is_revenue(t, account_types):
            alerts.append(_alert(
                "MISSING_BANK_RECEIPT", t,
                f"{t.get('document_number') or t['transaction_hash']}: revenue of "
                f"{_amt(t):,.2f} with no matching bank reference"))
    return alerts


def _in_period_end(date_str: str, fye: str, days: int) -> bool:
    s = str(date_str)[:10]
    if len(s) < 10:
        return False
    from datetime import date, timedelta
    try:
        d = date.fromisoformat(s)
        mm, dd = (int(x) for x in fye.split("-"))
        end = date(d.year, mm, dd)
        if d > end:
            end = date(d.year + 1, mm, dd)
    except ValueError:
        return False
    return end - timedelta(days=days - 1) <= d <= end


def _period_end_concentration(pop, cfg, account_types) -> list[dict]:
    by_entity: dict[Any, list[dict]] = defaultdict(list)
    for t in pop:
        if _is_revenue(t, account_types):
            by_entity[t.get("entity_id")].append(t)
    alerts = []
    for ent, rows in by_entity.items():
        total = sum(_amt(t) for t in rows)
        late = [t for t in rows if _in_period_end(t.get("transaction_date", ""),
                                                   cfg["financial_year_end"],
                                                   cfg["period_end_days"])]
        late_amt = sum(_amt(t) for t in late)
        if total and late_amt / total >= cfg["period_end_share"]:
            share = late_amt / total
            score = RULE_META["PERIOD_END_CONCENTRATION"][0] + 30 * (
                share - cfg["period_end_share"]) / max(1e-9, 1 - cfg["period_end_share"])
            alerts.append(_alert(
                "PERIOD_END_CONCENTRATION", None,
                f"Entity {ent}: {share:.0%} of revenue ({late_amt:,.0f} of "
                f"{total:,.0f}, {len(late)} txns) posted in the last "
                f"{cfg['period_end_days']} days of the year", score, entity_id=ent,
                subject="revenue"))
    return alerts


def _counterparty_concentration(pop, cfg, account_types) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for t in pop:
        atype = _account_type(t, account_types)
        if atype in ("Revenue", "Expense") and not _blank(t.get("counterparty_id")):
            groups[(t.get("entity_id"), atype)].append(t)
    alerts = []
    for (ent, atype), rows in groups.items():
        if len(rows) < cfg["concentration_min_txns"]:
            continue
        total = sum(_amt(t) for t in rows)
        by_cp: dict[str, float] = defaultdict(float)
        for t in rows:
            by_cp[str(t["counterparty_id"])] += _amt(t)
        cp, amt = max(by_cp.items(), key=lambda kv: kv[1])
        share = amt / total if total else 0
        if share >= cfg["concentration_share"]:
            role = "customer" if atype == "Revenue" else "supplier"
            score = RULE_META["COUNTERPARTY_CONCENTRATION"][0] + 30 * (
                share - cfg["concentration_share"]) / max(1e-9, 1 - cfg["concentration_share"])
            alerts.append(_alert(
                "COUNTERPARTY_CONCENTRATION", None,
                f"Entity {ent}: {role} {cp} is {share:.0%} of {atype.lower()} "
                f"({amt:,.0f} of {total:,.0f})", score, entity_id=ent,
                subject=atype))
    return alerts


# ----------------------------------------------------------- public API
def detect_red_flags(transactions: list[dict[str, Any]],
                     account_types: dict[tuple[Any, str], str] | None = None,
                     rules: dict | None = None) -> list[dict[str, Any]]:
    """
    transactions: full population (any accounts / entities).
    account_types: optional {(entity_id, account_code): account_type}; without it
                   REV*/EXP* account-code prefixes are used.
    Returns a list of alert dicts, highest score first.
    """
    cfg = {**DEFAULT_RULES, **(rules or {})}
    pop = _unique_by_hash(transactions)
    alerts: list[dict[str, Any]] = []
    alerts += _duplicate_ref(pop, "invoice_number", "DUPLICATE_INVOICE", "Invoice")
    alerts += _duplicate_ref(pop, "contract_number", "DUPLICATE_CONTRACT", "Contract")
    alerts += _duplicate_ref(pop, "bank_reference_number", "DUPLICATE_BANK_REF",
                             "Bank reference")
    alerts += _same_amount_frequency(pop, cfg["same_amount_min_count"])
    alerts += _missing_refs(pop, cfg["missing_contract_min_amount"], account_types)
    alerts += _period_end_concentration(pop, cfg, account_types)
    alerts += _counterparty_concentration(pop, cfg, account_types)
    alerts.sort(key=lambda a: (-a["alert_score"], a["alert_type"],
                               str(a["transaction_hash"])))
    return alerts


def transaction_risk_scores(alerts: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """
    Combine transaction-level alerts into one red-flag score per hash:
    highest alert score + STACKING_BONUS per additional alert, capped at 100.
    Returns {hash: {"score": float, "alert_types": [..]}}.
    """
    by_hash: dict[str, list[dict]] = defaultdict(list)
    for a in alerts:
        h = a.get("transaction_hash")
        if isinstance(h, str) and h:
            by_hash[h].append(a)
    out = {}
    for h, rows in by_hash.items():
        top = max(a["alert_score"] for a in rows)
        out[h] = {"score": min(100.0, top + STACKING_BONUS * (len(rows) - 1)),
                  "alert_types": sorted({a["alert_type"] for a in rows})}
    return out


def alert_summary(alerts: list[dict[str, Any]]) -> dict[str, Any]:
    by_type: dict[str, int] = defaultdict(int)
    by_sev = {"High": 0, "Medium": 0, "Low": 0}
    for a in alerts:
        by_type[a["alert_type"]] += 1
        by_sev[a["severity"]] += 1
    return {"total": len(alerts), "by_severity": by_sev, "by_type": dict(by_type),
            "flagged_transactions": len({a["transaction_hash"] for a in alerts
                                         if isinstance(a.get("transaction_hash"), str)
                                         and a["transaction_hash"]})}
