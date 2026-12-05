"""
pipeline.py - AuditScope workflow steps (service layer)
=======================================================
The steps the Streamlit pages trigger, as plain functions over a SQLite
connection, so the UI, the demo builder and tests all run the same code:

    import_data -> run_scoping -> run_red_flags -> run_sampling -> run_reuse_assessment

Build a fully populated demo database from the sample templates with:

    python pipeline.py                         # writes auditscope.db here
    python pipeline.py --db x.db               # or somewhere else
    python pipeline.py --export wp.xlsx        # build, then export the working paper
    python pipeline.py --export wp.xlsx --no-build   # export the existing database
"""
from __future__ import annotations

import argparse
import json
import os
from collections import defaultdict

import pandas as pd

import db
from engines import (add_hashes, alerts_for_sampling, apply_adjustments,
                     assess_samples, benchmark_delta, compare_scopes,
                     revised_materiality_inputs,
                     compute_materiality, expand_tests_with_links, link_groups,
                     detect_red_flags, requirements_from_rows, score_accounts,
                     score_components, select_samples, transaction_risk_scores,
                     DEFAULT_ANOMALY, score_anomalies, anomaly_alerts,
                     build_dashboard, find_candidates, merge_reviews, snapshot,
                     compare_versions, pm_drivers, version_impact)

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_DIR = os.path.join(HERE, "data", "templates")
TEMPLATE_FILES = {
    "engagements": "engagements.csv", "components": "components.csv",
    "accounts": "accounts.csv", "materiality": "materiality_inputs.csv",
    "transactions": "transactions.csv", "evidence": "evidence_tests.csv",
}


# ----------------------------------------------------------------- helpers
def first_engagement_id(c) -> int | None:
    row = c.execute("SELECT engagement_id FROM engagements "
                    "ORDER BY engagement_id LIMIT 1").fetchone()
    return row[0] if row else None


def account_type_map(c) -> dict:
    acc = db.read_table(c, "accounts")
    return {(int(r.entity_id), str(r.account_code)): r.account_type
            for r in acc.itertuples()}


def current_requirements(c) -> dict:
    return requirements_from_rows(
        db.read_table(c, "assertion_requirements").to_dict("records"))


def read_templates() -> dict[str, pd.DataFrame]:
    return {k: pd.read_csv(os.path.join(TEMPLATE_DIR, f))
            for k, f in TEMPLATE_FILES.items()}


# ----------------------------------------------------------------- steps
def import_data(db_path: str, frames: dict[str, pd.DataFrame | None]) -> dict[str, int]:
    """
    Rebuild the database from scratch from DataFrames keyed like TEMPLATE_FILES
    (engagements / components / accounts required; the rest optional).
    The last materiality row becomes the active version. Returns row counts.
    """
    if os.path.exists(db_path):
        os.remove(db_path)
    db.init_db(db_path)
    c = db.connect(db_path)
    try:
        n = {"engagements": db.load_engagements(c, frames["engagements"]),
             "components": db.load_components(c, frames["components"]),
             "accounts": db.load_accounts(c, frames["accounts"])}
        txn = frames.get("transactions")
        n["transactions"] = db.load_transactions(c, txn) if txn is not None else 0
        c.commit()
        ev = frames.get("evidence")
        n["evidence_tests"] = (db.load_evidence_tests(c, ev)
                               if ev is not None and n["transactions"] else 0)
        eid = first_engagement_id(c)
        n["materiality_versions"] = 0
        mat = frames.get("materiality")
        if mat is not None and eid is not None:
            for _, r in mat.iterrows():
                db.save_materiality_version(c, eid, compute_materiality(r.to_dict()),
                                            make_active=True)
                n["materiality_versions"] += 1
    finally:
        c.close()
    return n


def adjusted_figures(c, eid: int | None = None) -> tuple[list[dict], list[dict]]:
    """Components and accounts with recorded audit adjustments applied."""
    eid = eid if eid is not None else first_engagement_id(c)
    adj = db.read_adjustments(c, eid).to_dict("records") if eid is not None else []
    return apply_adjustments(db.read_table(c, "components").to_dict("records"),
                             db.read_table(c, "accounts").to_dict("records"), adj)


def run_scoping(c, te: float, sad: float, by: str | None = None,
                note: str | None = None) -> list[dict]:
    """
    Scope components and accounts on figures after audit adjustments, and
    log the run with the materiality version it used.
    """
    comps, accts = adjusted_figures(c)
    scored_c = score_components(comps)
    for r in scored_c:
        db.update_component_scope(c, r["entity_id"], r["contribution_pct"],
                                  r["scope_decision"], r["scope_reason"])
    scored_a = score_accounts(accts, te, sad)
    for r in scored_a:
        db.update_account_scope(c, r["account_id"], r["testing_required"],
                                r["testing_type"], r["testing_reason"])
    eid = first_engagement_id(c)
    if eid is not None:
        db.record_scoping_run(
            c, eid, te, sad, sum(r["scope_decision"] == "Full Scope" for r in scored_c),
            sum(r["testing_required"] == 1 for r in scored_a), by, note)
    return scored_c, scored_a


def _rescope_logged(c, eid: int, te: float, sad: float, by: str | None,
                    reason: str) -> list[dict]:
    """Re-run scoping and write every changed decision to the review log."""
    before_comp = db.read_table(c, "components").to_dict("records")
    before_acc = db.read_table(c, "accounts").to_dict("records")
    after_comp, after_acc = run_scoping(c, te, sad, by=by, note=reason)
    changes = compare_scopes(before_comp, after_comp, before_acc, after_acc)
    for ch in changes:
        db.log_change(c, eid, "scope", f"{ch['level']}: {ch['item']}", ch["before"],
                      ch["after"], ch["reason"], by or "system")
    return changes


def run_rescope(c, eid: int, by: str | None = None,
                reason: str = "Auto: after audit adjustments") -> dict:
    """
    After audit adjustments: move the materiality benchmark, save a new active
    materiality version, re-run scoping on adjusted figures and report every
    decision that changed (each change is written to the review log).
    """
    adj = db.read_adjustments(c, eid).to_dict("records")
    if not adj:
        raise ValueError("No audit adjustments recorded")
    # only lines not yet reflected in a materiality version move the benchmark
    pending = [a for a in adj if a.get("applied_in_version") is None
               or a["applied_in_version"] != a["applied_in_version"]]
    old = db.active_materiality(c, eid)
    delta = benchmark_delta(pending, db.read_table(c, "accounts").to_dict("records"),
                            old["benchmark_type"])
    new = old
    if delta:
        m = compute_materiality(revised_materiality_inputs(
            old, delta, f"{reason} (benchmark {delta:+,.0f})"))
        m["created_by"] = by
        db.save_materiality_version(c, eid, m, make_active=True)
        new = db.active_materiality(c, eid)
    if pending:
        db.mark_adjustments_applied(c, eid, [a["adjustment_id"] for a in pending],
                                    new["version_id"])
    changes = _rescope_logged(c, eid, new["te"], new["sad"], by, reason)
    return {"benchmark_delta": delta, "old": old, "new": new, "changes": changes,
            "resample_recommended": bool(changes) or new["te"] != old["te"]}


# ----------------------------------------------------------------- materiality
def _version_no(c, eid: int, version_id: int | None) -> int | None:
    vs = db.read_materiality_versions(c, eid)
    hit = vs[vs["version_id"] == version_id]
    return int(hit.iloc[0]["version_no"]) if len(hit) else None


def _after_activation(c, eid: int, old: dict | None, by: str | None, reason: str,
                      rescope: bool) -> dict:
    new = db.active_materiality(c, eid)
    comp = db.read_table(c, "components")
    scoped = bool(len(comp)) and comp["scope_decision"].notna().any()
    changes = (_rescope_logged(c, eid, new["te"], new["sad"], by, reason)
               if rescope and scoped else [])
    sampled = len(db.read_sampling_runs(c, eid)) > 0
    return {"old": old, "new": new, "changes": changes,
            "rescoped": bool(rescope and scoped),
            "resample_recommended": sampled and (
                old is None or new["te"] != old["te"] or bool(changes))}


def save_materiality(c, eid: int, inputs: dict, by: str | None = None,
                     rescope: bool = True) -> dict:
    """Compute and save a new active version; optionally re-scope on it."""
    m = compute_materiality(inputs)
    m["created_by"] = by
    old = db.active_materiality(c, eid)
    db.save_materiality_version(c, eid, m, make_active=True)
    return _after_activation(c, eid, old, by, m["reason_for_revision"] or "New version",
                             rescope)


def activate_materiality(c, eid: int, version_id: int, by: str | None = None,
                         reason: str = "", rescope: bool = True) -> dict:
    """
    Make an earlier (or later) version the active one. A reason is required;
    the switch is written to the review log and, if scoping has run, scope is
    re-run on the version's TE / SAD with every changed decision logged.
    """
    if not (reason or "").strip():
        raise ValueError("Give a reason for changing the active materiality version")
    old = db.active_materiality(c, eid)
    if old and int(old["version_id"]) == int(version_id):
        raise ValueError("That version is already active")
    db.set_active_materiality(c, eid, version_id)
    db.log_change(c, eid, "materiality", "active version",
                  f"v{_version_no(c, eid, old['version_id'])}" if old else None,
                  f"v{_version_no(c, eid, version_id)}", reason.strip(), by or "system")
    return _after_activation(c, eid, old, by, reason.strip(), rescope)


def sampling_settings(c, eid: int) -> dict:
    """Method and parameters of the latest sampling run ({} if none yet)."""
    runs = db.read_sampling_runs(c, eid)
    if not len(runs):
        return {}
    last = runs.iloc[0]
    params = json.loads(last["params"] or "{}")
    cfg = {k: params[k] for k in ("nss_sample_size", "red_flag_threshold",
                                  "mus_confidence", "mus_expected_misstatement")
           if k in params}
    cfg["method"] = "MUS" if "MUS" in str(last["method"]) else "NSS"
    return cfg


def materiality_impact(c, eid: int, a: dict, b: dict) -> dict:
    """
    What changes between materiality a and b (saved versions or an unsaved
    proposal): the side-by-side comparison, PM drivers, account scope and the
    samples each would draw on today's population, red flags and evidence,
    using the latest sampling run's method. Nothing is saved.
    """
    _, accts = adjusted_figures(c, eid)
    hashed = add_hashes(db.read_table(c, "transactions").to_dict("records"))
    pops = defaultdict(list)
    for t in hashed:
        pops[(int(t["entity_id"]), str(t["account_code"]))].append(t)
    tested = db.tested_hashes(c)
    groups = link_groups(db.confirmed_links(c, eid))
    tested |= {h for t in tested for h in groups.get(t, set())}
    rf = transaction_risk_scores(
        alerts_for_sampling(db.read_alerts(c, eid), db.read_alert_reviews(c, eid)))
    cfg = sampling_settings(c, eid)
    out = version_impact(accts, dict(pops), a, b, cfg, rf, tested)
    out.update(comparison=compare_versions(a, b), drivers=pm_drivers(a, b),
               sampling=cfg or {"method": "NSS"})
    return out


def run_red_flags(c, eid: int, rules: dict | None = None,
                  ml: bool | dict | None = None) -> int:
    """
    Rule-based red flags, plus ML_ANOMALY alerts from the Isolation Forest when
    `ml` is True or a config dict (see engines.anomaly.DEFAULT_ANOMALY). Both
    are saved as one alert set, so reviews and sampling treat them alike.
    """
    txns = db.read_table(c, "transactions").to_dict("records")
    alerts = detect_red_flags(txns, account_type_map(c), rules)
    scored = []
    if ml:
        cfg = {**DEFAULT_ANOMALY, **(ml if isinstance(ml, dict) else {})}
        if rules and rules.get("financial_year_end"):
            cfg["financial_year_end"] = rules["financial_year_end"]
        scored = score_anomalies(txns, cfg)
        alerts += anomaly_alerts(scored)
        model = (f"IsolationForest n_estimators={cfg['n_estimators']} "
                 f"seed={cfg['seed']} top_share={cfg['top_share']}")
    db.save_anomaly_scores(c, eid, scored, model if scored else None)
    alerts.sort(key=lambda a: (-a["alert_score"], a["alert_type"],
                               str(a["transaction_hash"])))
    return db.save_alerts(c, eid, alerts)


def run_reuse_assessment(c) -> list[dict]:
    """
    Re-assess every sample's testing / reuse status from evidence_tests.
    Evidence on a hash confirmed (fuzzy match) as the same transaction counts too.
    """
    samples = db.read_table(c, "samples").to_dict("records")
    if not samples:
        return []
    tests = db.read_table(c, "evidence_tests").to_dict("records")
    eid = first_engagement_id(c)
    if eid is not None:
        tests = expand_tests_with_links(tests, db.confirmed_links(c, eid))
    assessed = assess_samples(samples, tests, account_type_map(c),
                              current_requirements(c))
    db.update_sample_assessments(c, assessed)
    return assessed


def run_sampling(c, eid: int, te: float, nss_sample_size: int = 5,
                 red_flag_threshold: float = 70, run_by: str | None = None,
                 note: str | None = None, method: str = "NSS",
                 mus_confidence: int = 95,
                 mus_expected_misstatement: float = 0.0) -> tuple[int, int]:
    """
    Hash the population, sample every testable account (Target + NSS or
    Target + MUS, with red-flag and already-tested linkage), save, assess
    reuse, and record the run in the sampling history.
    Returns (samples generated, testable accounts).
    """
    txns = db.read_table(c, "transactions")
    accts = db.read_table(c, "accounts")
    hashed = add_hashes(txns.to_dict("records"))
    db.set_transaction_hashes(c, [(t["transaction_id"], t["transaction_hash"])
                                  for t in hashed])
    tested = db.tested_hashes(c)
    groups = link_groups(db.confirmed_links(c, eid))
    tested |= {h for t in tested for h in groups.get(t, set())}
    # Cleared alerts have been explained by a reviewer and no longer force a pick
    rf_scores = transaction_risk_scores(
        alerts_for_sampling(db.read_alerts(c, eid), db.read_alert_reviews(c, eid)))
    testable = accts[accts["testing_required"] == 1][["entity_id", "account_code"]]
    all_samples, plans = [], []
    cfg = {"nss_sample_size": int(nss_sample_size),
           "red_flag_threshold": float(red_flag_threshold), "method": method,
           "mus_confidence": int(mus_confidence),
           "mus_expected_misstatement": float(mus_expected_misstatement)}
    for _, a in testable.iterrows():
        pop = [t for t in hashed
               if t["entity_id"] == a["entity_id"]
               and str(t["account_code"]) == str(a["account_code"])]
        if not pop:
            continue
        acct_plans: list = []
        for s in select_samples(pop, te, already_tested_hashes=tested, config=cfg,
                                red_flag_scores=rf_scores, plans_out=acct_plans):
            s["entity_id"] = int(a["entity_id"])
            s["account_code"] = a["account_code"]
            src = next((t for t in pop if t["transaction_hash"] == s["transaction_hash"]),
                       None)
            s.setdefault("book_amount", abs(float(src["amount"])) if src else None)
            pid = (src or {}).get("population_id")
            s["population_id"] = int(pid) if pid is not None and pid == pid else None
            all_samples.append(s)
        for p in acct_plans:
            plans.append({**p, "entity_id": int(a["entity_id"]),
                          "account_code": a["account_code"], "te": float(te)})
    n = db.save_samples(c, eid, all_samples)
    db.save_mus_plans(c, eid, plans)
    run_reuse_assessment(c)
    params = {"red_flag_threshold": float(red_flag_threshold), "te": round(float(te), 2)}
    if method == "MUS":
        params.update(mus_confidence=int(mus_confidence),
                      mus_expected_misstatement=float(mus_expected_misstatement))
    else:
        params["nss_sample_size"] = int(nss_sample_size)
    db.record_sampling_run(c, eid, f"Target + {method}", params, run_by, note)
    return n, len(testable)


def _records(df: pd.DataFrame) -> list[dict]:
    """DataFrame rows as dicts with NaN turned into None."""
    return df.astype(object).where(df.notna(), None).to_dict("records")


def dashboard_facts(c, eid: int | None = None) -> dict:
    """Everything engines.dashboard needs about one engagement database."""
    eid = eid if eid is not None else first_engagement_id(c)
    if eid is None:
        return {"engagement": None}
    eng = db.read_table(c, "engagements")
    eng = eng[eng["engagement_id"] == eid]
    txns = db.read_table(c, "transactions")
    links = db.read_transaction_links(c, eid)
    decided = {(r.hash_a, r.hash_b) for r in links.itertuples()}
    n_status = links["status"].value_counts() if len(links) else {}
    cands = find_candidates(txns.to_dict("records")) if len(txns) else []
    versions = db.read_table(c, "materiality_versions")
    versions = versions[versions["engagement_id"] == eid]
    return {
        "engagement": _records(eng)[0] if len(eng) else None,
        "components": _records(db.read_table(c, "components")),
        "accounts": _records(db.read_table(c, "accounts")),
        "transactions": _records(txns[["entity_id", "account_code", "amount"]]),
        "materiality": db.active_materiality(c, eid),
        "materiality_versions": _records(versions),
        "samples": _records(db.read_table(c, "samples")),
        "alerts": merge_reviews(db.read_alerts(c, eid), db.read_alert_reviews(c, eid)),
        "anomaly_scored": len(db.read_anomaly_scores(c, eid)),
        "sampling_runs": _records(db.read_sampling_runs(c, eid)),
        "mus_plans": _records(db.read_mus_plans(c, eid)),
        "adjustments": _records(db.read_adjustments(c, eid)),
        "fuzzy": {"candidates": len(cands),
                  "undecided": sum((x["hash_a"], x["hash_b"]) not in decided
                                   for x in cands),
                  "confirmed": int(n_status.get("Confirmed", 0)),
                  "rejected": int(n_status.get("Rejected", 0))},
        "review_log": _records(db.read_review_log(c, eid)),
        "scoping_runs": _records(db.read_scoping_runs(c, eid)),
        "last_alert_at": c.execute("SELECT MAX(created_at) FROM alerts WHERE "
                                   "engagement_id=?", (eid,)).fetchone()[0],
    }


def dashboard(c, eid: int | None = None) -> dict:
    """Stages, open items, coverage and activity for the dashboard page."""
    return build_dashboard(dashboard_facts(c, eid))


def portfolio(entries: list[tuple[dict, str]]) -> list[dict]:
    """
    One snapshot row per engagement. entries: (registry engagement row, path
    to its database). Missing database files are reported, not created.
    """
    rows = []
    for eng, path in entries:
        base = {"eng_key": eng["eng_key"], "engagement": eng["name"],
                "status": eng.get("status")}
        if not os.path.exists(path):
            rows.append({**base, "current_stage": "No database file"})
            continue
        db.init_db(path)
        c = db.connect(path)
        try:
            d = dashboard(c)
        finally:
            c.close()
        e = d["engagement"] or {}
        rows.append({**base, "group": e.get("group_name"),
                     "financial_year": e.get("financial_year"), **snapshot(d)})
    return rows


def build_demo(db_path: str) -> dict:
    """Run the whole workflow on the sample templates. Returns a short summary."""
    counts = import_data(db_path, read_templates())
    c = db.connect(db_path)
    try:
        eid = first_engagement_id(c)
        act = db.active_materiality(c, eid)
        run_scoping(c, act["te"], act["sad"])
        n_alerts = run_red_flags(c, eid, ml=True)
        n_samples, n_accts = run_sampling(c, eid, act["te"])
    finally:
        c.close()
    return {**counts, "alerts": n_alerts, "samples": n_samples,
            "testable_accounts": n_accts}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Build the AuditScope demo database.")
    ap.add_argument("--db", default=db.DEFAULT_DB, help="SQLite file to (re)create")
    ap.add_argument("--export", metavar="XLSX", help="write the Excel working paper")
    ap.add_argument("--no-build", action="store_true",
                    help="use the existing database instead of rebuilding the demo")
    args = ap.parse_args()
    if not args.no_build:
        summary = build_demo(args.db)
        print(f"Demo database written to {args.db}")
        for k, v in summary.items():
            print(f"  {k:22s} {v}")
    if args.export:
        from workpaper import export_workpaper
        c = db.connect(args.db)
        try:
            print("Working paper written to",
                  export_workpaper(c, first_engagement_id(c), args.export))
        finally:
            c.close()
