"""
engines/anomaly.py - ML anomaly detection (V3)
==============================================
The red-flag rules catch patterns someone thought of in advance. This engine
asks a different question: which transactions look unlike the rest of the
population? An Isolation Forest (scikit-learn) isolates each transaction with
random splits on a few explainable features; transactions that are isolated in
few splits are unusual.

Features (one row per unique transaction hash):
  log_amount              size of the transaction (above the population median)
  amount_vs_account       how much larger than the median of its entity + account
  amount_vs_counterparty  how much larger than the counterparty's median amount
  days_to_year_end        days between posting and the financial year end
  weekend                 posted on a Saturday / Sunday
  round_level             0 = has cents, 1 = multiple of 100, 2 = of 1,000,
                          3 = of 10,000
  counterparty_count      how often the counterparty appears at the entity
  missing_refs            missing invoice / contract / bank references

Output: an anomaly score 0-100 for every transaction (100 = most unusual in
this population), its rank, the top contributing factors in plain words, and
ML_ANOMALY alerts for the top `top_share` of the population. Alerts use the
same structure and stable keys as the rule-based red flags, so they go
through the same review workflow and feed target sampling the same way.

Amount features are one-sided: only LARGER than usual counts, because an
unusually small posting carries little risk of material misstatement.

The model is unsupervised: it ranks unusualness, it does not say a
transaction is wrong. Seeded, and rows are sorted by hash first, so the same
population always gets the same scores.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date
from statistics import median
from typing import Any

from .hashing import generate_transaction_hash
from .red_flags import make_alert_key, severity_for

DEFAULT_ANOMALY = {
    "top_share": 0.05,           # share of transactions raised as alerts
    "n_estimators": 300,
    "seed": 2026,
    "min_population": 20,        # below this the model is not meaningful
    "financial_year_end": "12-31",
}
FEATURES = ["log_amount", "amount_vs_account", "amount_vs_counterparty",
            "days_to_year_end", "weekend", "round_level", "counterparty_count",
            "missing_refs"]
REF_FIELDS = ["invoice_number", "contract_number", "bank_reference_number"]
ML_ACTION = ("Find out why the transaction is unusual: vouch to source documents, "
             "confirm the business rationale and approval; clear with a note if "
             "explained")
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday",
            "Sunday"]


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "nan")


def _date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _days_to_year_end(d: date | None, fye: str) -> float:
    if d is None:
        return 0.0
    m, dd = (int(x) for x in fye.split("-"))
    end = date(d.year, m, dd)
    if d > end:
        end = date(d.year + 1, m, dd)
    return float((end - d).days)


def _round_level(amount: float) -> int:
    cents = round(abs(amount) * 100)
    if cents % 100:
        return 0
    units = cents // 100
    for level, base in ((3, 10_000), (2, 1_000), (1, 100)):
        if units and units % base == 0:
            return level
    return 0


def _unique(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen, out = set(), []
    for t in transactions:
        row = dict(t)
        row["transaction_hash"] = row.get("transaction_hash") or generate_transaction_hash(t)
        if row["transaction_hash"] not in seen:
            seen.add(row["transaction_hash"])
            out.append(row)
    return sorted(out, key=lambda r: r["transaction_hash"])


def build_features(transactions: list[dict[str, Any]],
                   fye: str = "12-31") -> list[dict[str, Any]]:
    """One feature row per unique transaction hash (sorted by hash)."""
    rows = _unique(transactions)
    logs = [math.log1p(abs(float(r.get("amount") or 0))) for r in rows]
    by_acct, by_cp, cp_count = defaultdict(list), defaultdict(list), defaultdict(int)
    for r, lg in zip(rows, logs):
        by_acct[(r.get("entity_id"), str(r.get("account_code")))].append(lg)
        cp = None if _blank(r.get("counterparty_id")) else str(r["counterparty_id"])
        by_cp[(r.get("entity_id"), cp)].append(lg)
        cp_count[(r.get("entity_id"), cp)] += 1
    med_acct = {k: median(v) for k, v in by_acct.items()}
    med_cp = {k: median(v) for k, v in by_cp.items()}
    med_all = median(logs) if logs else 0.0

    out = []
    for r, lg in zip(rows, logs):
        cp = None if _blank(r.get("counterparty_id")) else str(r["counterparty_id"])
        d = _date(r.get("transaction_date"))
        missing = [f for f in REF_FIELDS if _blank(r.get(f))]
        out.append({
            "transaction_hash": r["transaction_hash"],
            "entity_id": r.get("entity_id"),
            "account_code": r.get("account_code"),
            "document_number": r.get("document_number"),
            "counterparty_id": cp,
            "transaction_date": str(r.get("transaction_date") or "")[:10],
            "amount": float(r.get("amount") or 0),
            "missing_fields": missing,
            "log_amount": max(lg, med_all),
            "amount_vs_account": max(0.0, lg - med_acct[(r.get("entity_id"),
                                                         str(r.get("account_code")))]),
            "amount_vs_counterparty": max(0.0, lg - med_cp[(r.get("entity_id"), cp)]),
            "days_to_year_end": _days_to_year_end(d, fye),
            "weekend": float(d is not None and d.weekday() >= 5),
            "round_level": float(_round_level(float(r.get("amount") or 0))),
            "counterparty_count": float(cp_count[(r.get("entity_id"), cp)]),
            "missing_refs": float(len(missing)),
        })
    return out


def _robust_z(values: list[float]) -> list[float]:
    """(x - median) / spread; spread = 1.4826 x MAD, else std, else 1."""
    m = median(values)
    mad = median(abs(v - m) for v in values) * 1.4826
    if mad == 0:
        mean = sum(values) / len(values)
        mad = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
    return [(v - m) / (mad or 1.0) for v in values]


def _describe(f: str, row: dict, med_amount: float) -> str:
    amt = row["amount"]
    if f == "log_amount":
        return f"amount {amt:,.0f} vs population median {med_amount:,.0f}"
    if f == "amount_vs_account":
        return (f"{math.exp(row[f]):.1f}x the median amount on "
                f"{row['account_code']} at entity {row['entity_id']}")
    if f == "amount_vs_counterparty":
        return f"{math.exp(row[f]):.1f}x {row['counterparty_id']}'s usual amount"
    if f == "days_to_year_end":
        return f"posted {row[f]:.0f} day(s) before year end"
    if f == "weekend":
        wd = _date(row["transaction_date"])
        return f"posted on a {WEEKDAYS[wd.weekday()] if wd else 'weekend'}"
    if f == "round_level":
        return f"round amount ({amt:,.0f})"
    if f == "counterparty_count":
        n = int(row[f])
        return (f"counterparty {row['counterparty_id'] or '(none)'} appears "
                f"{n} time{'s' if n != 1 else ''} at this entity")
    if f == "missing_refs":
        names = {"invoice_number": "invoice number", "contract_number": "contract number",
                 "bank_reference_number": "bank reference"}
        return "missing " + ", ".join(names[x] for x in row["missing_fields"])
    return f


def score_anomalies(transactions: list[dict[str, Any]],
                    config: dict | None = None) -> list[dict[str, Any]]:
    """
    Score every unique transaction. Returns rows sorted by rank (1 = most
    unusual) with anomaly_score (0-100), rank, flagged and factors; [] if the
    population is smaller than min_population.
    """
    cfg = {**DEFAULT_ANOMALY, **(config or {})}
    rows = build_features(transactions, cfg["financial_year_end"])
    if len(rows) < cfg["min_population"]:
        return []
    from sklearn.ensemble import IsolationForest      # optional heavy import

    matrix = [[r[f] for f in FEATURES] for r in rows]
    model = IsolationForest(n_estimators=int(cfg["n_estimators"]),
                            random_state=int(cfg["seed"]), contamination="auto")
    model.fit(matrix)
    raw = [-s for s in model.score_samples(matrix)]          # higher = more unusual
    lo, hi = min(raw), max(raw)
    scaled = [100 * (v - lo) / (hi - lo) if hi > lo else 0.0 for v in raw]

    zs = {f: _robust_z([r[f] for r in rows]) for f in FEATURES}
    med_amount = median(r["amount"] for r in rows)
    order = sorted(range(len(rows)), key=lambda i: (-raw[i], rows[i]["transaction_hash"]))
    n_flag = max(1, round(cfg["top_share"] * len(rows)))
    out = []
    for rank, i in enumerate(order, 1):
        r = rows[i]
        # in-feature deviation, ignoring "unusual because it is ordinary"
        dev = sorted(((abs(zs[f][i]), f) for f in FEATURES if abs(zs[f][i]) >= 1.5),
                     reverse=True)[:3]
        out.append({
            "transaction_hash": r["transaction_hash"], "entity_id": r["entity_id"],
            "account_code": r["account_code"], "document_number": r["document_number"],
            "counterparty_id": r["counterparty_id"],
            "transaction_date": r["transaction_date"], "amount": r["amount"],
            "anomaly_score": round(scaled[i], 1), "rank": rank,
            "flagged": rank <= n_flag,
            "factors": "; ".join(_describe(f, r, med_amount) for _, f in dev)
                       or "unusual combination of otherwise ordinary features",
        })
    return out


def anomaly_alerts(scored: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """ML_ANOMALY alerts (red-flag alert structure) for the flagged rows."""
    n = len(scored)
    alerts = []
    for r in scored:
        if not r["flagged"]:
            continue
        s = float(r["anomaly_score"])
        alerts.append({
            "alert_key": make_alert_key("ML_ANOMALY", r["transaction_hash"]),
            "transaction_hash": r["transaction_hash"],
            "entity_id": r["entity_id"],
            "alert_type": "ML_ANOMALY",
            "severity": severity_for(s),
            "alert_score": s,
            "description": (f"{r['document_number']} ranked #{r['rank']} of {n} by the "
                            f"model (anomaly score {s:.0f}): {r['factors']}"),
            "recommended_action": ML_ACTION,
        })
    return alerts
