"""
app.py - AuditScope Streamlit front end (V1, Weeks 2-4)
=======================================================
Pages: (1) Upload Data  (2) Materiality  (3) Scoping  (4) Sampling
       (5) Evidence Reuse
Data is persisted in a local SQLite database (auditscope.db); pages share
state by reading from the database.
Run with:  streamlit run app.py
"""
from __future__ import annotations

import os

import pandas as pd
import streamlit as st

import db
from engines import (compute_materiality, score_components, score_accounts,
                     add_hashes, select_samples, ASSERTIONS, required_assertions,
                     requirements_from_rows, assess_samples, reuse_summary)

HERE = os.path.dirname(__file__)
DB_PATH = os.path.join(HERE, "auditscope.db")
TPL = os.path.join(HERE, "data", "templates")

st.set_page_config(page_title="AuditScope", page_icon="🧭", layout="wide")
db.init_db(DB_PATH)


def con():
    return db.connect(DB_PATH)


def first_engagement_id(c) -> int | None:
    row = c.execute("SELECT engagement_id FROM engagements ORDER BY engagement_id LIMIT 1").fetchone()
    return row[0] if row else None


def account_type_map(c) -> dict:
    acc = db.read_table(c, "accounts")
    return {(int(r.entity_id), str(r.account_code)): r.account_type
            for r in acc.itertuples()}


def current_requirements(c) -> dict:
    return requirements_from_rows(
        db.read_table(c, "assertion_requirements").to_dict("records"))


def run_reuse_assessment(c) -> list[dict]:
    """Re-assess every sample's testing / reuse status from evidence_tests."""
    samples = db.read_table(c, "samples").to_dict("records")
    if not samples:
        return []
    tests = db.read_table(c, "evidence_tests").to_dict("records")
    assessed = assess_samples(samples, tests, account_type_map(c),
                              current_requirements(c))
    db.update_sample_assessments(c, assessed)
    return assessed


# ============================================================ Sidebar
st.sidebar.title("🧭 AuditScope")
st.sidebar.caption("Group Audit Sampling & Analytics - V1")
page = st.sidebar.radio("Navigation",
                        ["1 - Upload Data", "2 - Materiality", "3 - Scoping",
                         "4 - Sampling", "5 - Evidence Reuse"])
st.sidebar.divider()
st.sidebar.caption("Educational prototype - simulated data - no client-confidential "
                   "information or proprietary firm methodology")


# ============================================================ Page 1: Upload
if page == "1 - Upload Data":
    st.title("1 - Upload Group Data")
    st.write("Upload the 4 CSV files (or try the built-in sample first). "
             "Importing writes the data into a local SQLite database.")

    c1, c2 = st.columns(2)
    with c1:
        f_eng = st.file_uploader("engagements.csv", type="csv", key="eng")
        f_comp = st.file_uploader("components.csv", type="csv", key="comp")
    with c2:
        f_acc = st.file_uploader("accounts.csv", type="csv", key="acc")
        f_mat = st.file_uploader("materiality_inputs.csv (optional)", type="csv", key="mat")
    f_txn = st.file_uploader("transactions.csv (optional, needed for sampling)",
                             type="csv", key="txn")
    f_ev = st.file_uploader("evidence_tests.csv (optional, prior test evidence)",
                            type="csv", key="ev")

    use_tpl = st.checkbox("Use the built-in sample template (ABC Holdings FY2026)", value=False)

    if st.button("Import / Re-import", type="primary", use_container_width=True):
        def rd(uploaded, name):
            if use_tpl:
                return pd.read_csv(os.path.join(TPL, name))
            return pd.read_csv(uploaded) if uploaded else None

        eng = rd(f_eng, "engagements.csv")
        comp = rd(f_comp, "components.csv")
        acc = rd(f_acc, "accounts.csv")
        mat = rd(f_mat, "materiality_inputs.csv")
        txn = rd(f_txn, "transactions.csv")
        ev = rd(f_ev, "evidence_tests.csv")

        if eng is None or comp is None or acc is None:
            st.error("engagements / components / accounts are required "
                     "(or tick the sample template).")
        else:
            # Rebuild from scratch
            if os.path.exists(DB_PATH):
                os.remove(DB_PATH)
            db.init_db(DB_PATH)
            c = con()
            n_e = db.load_engagements(c, eng)
            n_c = db.load_components(c, comp)
            n_a = db.load_accounts(c, acc)
            n_t = db.load_transactions(c, txn) if txn is not None else 0
            c.commit()
            n_v = db.load_evidence_tests(c, ev) if ev is not None and n_t else 0
            eid = first_engagement_id(c)
            n_m = 0
            if mat is not None and eid is not None:
                for _, r in mat.iterrows():
                    m = compute_materiality(r.to_dict())
                    db.save_materiality_version(c, eid, m, make_active=True)  # last one active
                    n_m += 1
            c.close()
            st.success(f"Imported: engagements {n_e} - components {n_c} - "
                       f"accounts {n_a} - transactions {n_t} - materiality versions {n_m} - "
                       f"evidence tests {n_v}")
            st.info("Next, open '2 - Materiality' to confirm PM/TE/SAD, then '3 - Scoping'.")

    st.divider()
    c = con()
    for t, label in [("engagements", "Engagements"), ("components", "Components"),
                     ("accounts", "Accounts")]:
        df = db.read_table(c, t)
        if len(df):
            st.markdown(f"**Loaded - {label} ({len(df)})**")
            st.dataframe(df, use_container_width=True, hide_index=True)
    c.close()


# ============================================================ Page 2: Materiality
elif page == "2 - Materiality":
    st.title("2 - Materiality (PM / TE / SAD)")
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning("Please import an engagement on '1 - Upload Data' first.")
        st.stop()

    st.subheader("Add / revise a version")
    with st.form("mat"):
        cc = st.columns(3)
        btype = cc[0].selectbox("Benchmark", ["PBT", "Revenue", "Assets", "Equity"])
        amount = cc[1].number_input("Benchmark amount", value=4000000.0, step=100000.0)
        pct = cc[2].number_input("Percentage %", value=5.0, step=0.5) / 100
        cc2 = st.columns(3)
        adj = cc2[0].number_input("Adjustment factor", value=1.0, step=0.05)
        te_pct = cc2[1].number_input("TE % (of PM)", value=65.0, step=5.0) / 100
        sad_pct = cc2[2].number_input("SAD % (of PM)", value=5.0, step=1.0) / 100
        reason = st.text_input("Reason for revision", "V1 Initial planning")
        ok = st.form_submit_button("Compute & save as active version", type="primary")
    if ok:
        try:
            m = compute_materiality({
                "benchmark_type": btype, "benchmark_amount": amount, "percentage": pct,
                "adjustment_factor": adj, "te_percentage": te_pct,
                "sad_percentage": sad_pct, "reason_for_revision": reason})
            db.save_materiality_version(c, eid, m, make_active=True)
            st.success("Saved and set as the active version.")
        except ValueError as e:
            st.error(f"Invalid input: {e}")

    act = db.active_materiality(c, eid)
    if act:
        st.subheader("Active materiality")
        m1, m2, m3 = st.columns(3)
        m1.metric("PM", f"{act['pm']:,.0f}")
        m2.metric("TE (performance)", f"{act['te']:,.0f}")
        m3.metric("SAD (clearly trivial)", f"{act['sad']:,.0f}")
        st.caption(f"Benchmark {act['benchmark_type']} x {act['percentage']:.1%} x "
                   f"adjustment {act['adjustment_factor']} - revision: {act['reason_for_revision']}")

    hist = db.read_table(c, "materiality_versions")
    if len(hist):
        st.subheader("Version history (is_active = 1 is the live version)")
        st.dataframe(hist[["version_id", "benchmark_type", "benchmark_amount",
                           "pm", "te", "sad", "reason_for_revision", "is_active"]],
                     use_container_width=True, hide_index=True)
    c.close()


# ============================================================ Page 3: Scoping
elif page == "3 - Scoping":
    st.title("3 - Scoping (Component & Account)")
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning("Please import an engagement on '1 - Upload Data' first.")
        st.stop()
    act = db.active_materiality(c, eid)
    if not act:
        st.warning("Please compute and save an active version on '2 - Materiality' first.")
        st.stop()

    te, sad = act["te"], act["sad"]
    st.caption(f"Using active materiality: TE {te:,.0f} - SAD {sad:,.0f}")

    if st.button("Run scoping engines", type="primary"):
        comp = db.read_table(c, "components").to_dict("records")
        scored_c = score_components(comp)
        for r in scored_c:
            db.update_component_scope(c, r["entity_id"], r["contribution_pct"],
                                      r["scope_decision"], r["scope_reason"])
        acc = db.read_table(c, "accounts").to_dict("records")
        scored_a = score_accounts(acc, te, sad)
        for r in scored_a:
            db.update_account_scope(c, r["account_id"], r["testing_required"],
                                    r["testing_type"], r["testing_reason"])
        st.success("Scoping complete and written back to the database.")

    comp = db.read_table(c, "components")
    if len(comp) and comp["scope_decision"].notna().any():
        st.subheader("Component scope")
        n_full = (comp["scope_decision"] == "Full Scope").sum()
        st.caption(f"Full-scope components: {n_full} / {len(comp)}")
        st.dataframe(comp[["entity_name", "revenue", "pbt", "risk_rating",
                           "contribution_pct", "scope_decision", "scope_reason"]],
                     use_container_width=True, hide_index=True)

    acc = db.read_table(c, "accounts")
    if len(acc) and acc["testing_type"].notna().any():
        st.subheader("Account scope")
        n_test = (acc["testing_required"] == 1).sum()
        st.caption(f"Accounts requiring testing: {n_test} / {len(acc)}")
        st.dataframe(acc[["entity_id", "account_name", "account_type", "balance",
                          "risk_rating", "testing_required", "testing_type",
                          "testing_reason"]],
                     use_container_width=True, hide_index=True)
    c.close()


# ============================================================ Page 4: Sampling
elif page == "4 - Sampling":
    st.title("4 - Sampling (Target + NSS)")
    c = con()
    eid = first_engagement_id(c)
    if eid is None:
        st.warning("Please import an engagement on '1 - Upload Data' first.")
        st.stop()
    act = db.active_materiality(c, eid)
    if not act:
        st.warning("Please set an active materiality version on '2 - Materiality' first.")
        st.stop()
    txns = db.read_table(c, "transactions")
    if txns.empty:
        st.warning("No transactions loaded. Upload transactions.csv on page 1 "
                   "(or re-import using the sample template).")
        st.stop()
    accts = db.read_table(c, "accounts")
    if accts["testing_required"].isna().all():
        st.warning("Run '3 - Scoping' first so we know which accounts to sample.")
        st.stop()

    te = act["te"]
    nss_n = st.number_input("NSS sample size per account", value=5, min_value=1, step=1)
    st.caption(f"Target rule: amount >= TE {te:,.0f}, round amounts, or month/year-end. "
               f"NSS: {nss_n} random items from the remainder.")

    if st.button("Run sampling", type="primary"):
        # 1) hash the whole population and write back
        hashed = add_hashes(txns.to_dict("records"))
        db.set_transaction_hashes(c, [(t["transaction_id"], t["transaction_hash"])
                                      for t in hashed])
        # 2) sample each testable account's population; hashes with prior
        #    evidence become reuse candidates and are kept out of fresh NSS
        tested = db.tested_hashes(c)
        testable = accts[accts["testing_required"] == 1][["entity_id", "account_code"]]
        all_samples = []
        for _, a in testable.iterrows():
            pop = [t for t in hashed
                   if t["entity_id"] == a["entity_id"]
                   and str(t["account_code"]) == str(a["account_code"])]
            if not pop:
                continue
            for s in select_samples(pop, te, already_tested_hashes=tested,
                                    config={"nss_sample_size": int(nss_n)}):
                s["entity_id"] = int(a["entity_id"])
                s["account_code"] = a["account_code"]
                all_samples.append(s)
        n = db.save_samples(c, eid, all_samples)
        run_reuse_assessment(c)
        st.success(f"Generated {n} samples across {len(testable)} testable accounts "
                   f"(reuse status assessed against recorded evidence).")

    samples = db.read_table(c, "samples")
    if len(samples):
        t_cnt = (samples["sample_type"] == "Target").sum()
        n_cnt = (samples["sample_type"] == "NSS").sum()
        uniq = samples["transaction_hash"].nunique()
        m1, m2, m3 = st.columns(3)
        m1.metric("Target samples", int(t_cnt))
        m2.metric("NSS samples", int(n_cnt))
        m3.metric("Unique transactions", int(uniq))
        st.dataframe(samples[["entity_id", "account_code", "transaction_hash",
                              "sample_type", "selection_reason", "testing_status",
                              "reuse_status"]],
                     use_container_width=True, hide_index=True)
    c.close()


# ============================================================ Page 5: Evidence Reuse
elif page == "5 - Evidence Reuse":
    st.title("5 - Evidence Reuse (assertion coverage)")
    st.caption("A transaction already tested under another account is not simply "
               "skipped: the assertions already covered are compared with the "
               "assertions this account requires -> Reusable / Partially reusable / "
               "Not reusable.")
    c = con()
    samples = db.read_table(c, "samples")
    if samples.empty:
        st.warning("Generate samples on '4 - Sampling' first.")
        st.stop()
    atypes = account_type_map(c)
    reqs = current_requirements(c)

    tab_dash, tab_rec, tab_req = st.tabs(
        ["Reuse dashboard", "Record a test", "Assertion requirements"])

    # ---------------------------------------------------------- record a test
    with tab_rec:
        labels = {int(r.sample_id): f"{r.account_code} / entity {r.entity_id} / "
                  f"{r.transaction_hash} ({r.sample_type}, {r.reuse_status})"
                  for r in samples.itertuples()}
        pick = st.selectbox("Sample", list(labels), format_func=labels.get)
        srow = samples.set_index("sample_id").loc[pick]
        atype = atypes.get((int(srow["entity_id"]), str(srow["account_code"])), "")
        req = required_assertions(atype, reqs)
        st.caption(f"Account type: {atype or 'unknown'} - required assertions: "
                   f"{', '.join(req) or 'none defined'}")
        todo = [a for a in str(srow.get("assertions_to_perform") or "").split(", ") if a]
        with st.form("ev"):
            chosen = st.multiselect("Assertions tested", ASSERTIONS,
                                    default=todo or req)
            cc = st.columns(3)
            etype = cc[0].text_input("Evidence type", "Invoice")
            eref = cc[1].text_input("Working-paper reference", "WP-")
            result = cc[2].selectbox("Result", ["Pass", "Exception"])
            cc2 = st.columns(3)
            prep = cc2[0].text_input("Prepared by", "J. Auditor")
            rev = cc2[1].text_input("Reviewed by", "")
            tdate = cc2[2].date_input("Test date")
            ok = st.form_submit_button("Record test", type="primary")
        if ok:
            if not chosen:
                st.error("Select at least one assertion.")
            else:
                db.record_evidence_tests(c, [{
                    "transaction_hash": srow["transaction_hash"],
                    "tested_account": str(srow["account_code"]), "assertion": a,
                    "evidence_type": etype, "evidence_reference": eref,
                    "test_result": result, "prepared_by": prep, "reviewed_by": rev,
                    "test_date": str(tdate)} for a in chosen])
                run_reuse_assessment(c)
                st.success(f"Recorded {len(chosen)} assertion test(s); reuse "
                           f"status re-assessed for every sample.")
        ev = db.read_table(c, "evidence_tests")
        if len(ev):
            st.markdown(f"**Evidence log ({len(ev)} rows)**")
            st.dataframe(ev.drop(columns=["test_id"]), use_container_width=True,
                         hide_index=True)

    # ---------------------------------------------------------- requirements
    with tab_req:
        st.write("Which assertions each account type must cover. Edit and save to "
                 "change how reuse is assessed.")
        rq = db.read_table(c, "assertion_requirements")
        edited = st.data_editor(rq[["account_type", "assertion", "is_required"]],
                                num_rows="dynamic", use_container_width=True,
                                hide_index=True, key="req_editor")
        if st.button("Save requirements"):
            c.execute("DELETE FROM assertion_requirements")
            c.executemany("INSERT INTO assertion_requirements (account_type, "
                          "assertion, is_required) VALUES (?,?,?)",
                          [(r["account_type"], r["assertion"], int(r["is_required"] or 0))
                           for r in edited.dropna(subset=["account_type", "assertion"])
                           .to_dict("records")])
            c.commit()
            run_reuse_assessment(c)
            st.success("Saved; samples re-assessed.")

    # ---------------------------------------------------------- dashboard
    with tab_dash:
        minutes = st.number_input("Minutes per fresh sample test", value=15,
                                  min_value=1, step=5)
        if st.button("Re-assess reuse"):
            run_reuse_assessment(c)
        samples = db.read_table(c, "samples")
        summ = reuse_summary(samples.to_dict("records"), atypes, reqs,
                             minutes_per_sample=minutes)
        m = st.columns(5)
        m[0].metric("Reusable", summ["reusable"])
        m[1].metric("Partially reusable", summ["partially_reusable"])
        m[2].metric("Not reusable", summ["not_reusable"])
        m[3].metric("Duplicate samples avoided", summ["duplicate_samples_avoided"])
        m[4].metric("Estimated time saved", f"{summ['estimated_hours_saved']:.2f} h")
        st.caption(f"{summ['equivalent_samples_saved']} equivalent samples x "
                   f"{minutes} min = {summ['estimated_minutes_saved']:,.0f} min. "
                   f"Partial reuse counts the share of required assertions covered.")

        tstat = samples["testing_status"].fillna("Not tested").value_counts()
        st.caption("Testing status: " + " - ".join(f"{k} {v}" for k, v in tstat.items()))

        flagged = samples[samples["reuse_status"].isin(
            ["Reusable", "Partially reusable", "Not reusable"])]
        show = ["entity_id", "account_code", "transaction_hash", "sample_type",
                "testing_status", "reuse_status", "assertions_reused",
                "assertions_to_perform", "reuse_reason"]
        if len(flagged):
            st.subheader("Samples with prior evidence under another account")
            st.dataframe(flagged[show], use_container_width=True, hide_index=True)
        else:
            st.info("No sample has prior evidence under another account yet. Record "
                    "a test, then select the same transaction under another account.")
        with st.expander(f"All samples ({len(samples)})"):
            st.dataframe(samples[show], use_container_width=True, hide_index=True)
    c.close()
