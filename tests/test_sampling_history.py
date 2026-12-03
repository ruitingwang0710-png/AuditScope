import db
import pipeline
from engines import compare_runs


def _s(h, t="NSS", reason="random", acct="REV4000"):
    return {"entity_id": 101, "account_code": acct, "transaction_hash": h,
            "sample_type": t, "selection_reason": reason}


def test_compare_runs():
    old = [_s("A"), _s("B"), _s("C", "Target", "amount >= TE")]
    new = [_s("B"), _s("C", "Target", "amount >= TE; red flag"), _s("D")]
    d = compare_runs(old, new)
    assert [r["transaction_hash"] for r in d["added"]] == ["D"]
    assert [r["transaction_hash"] for r in d["removed"]] == ["A"]
    assert len(d["changed"]) == 1 and d["changed"][0]["transaction_hash"] == "C"
    assert d["unchanged"] == 1


def test_same_hash_in_two_accounts_is_two_samples():
    d = compare_runs([_s("A")], [_s("A", acct="AR1200")])
    assert len(d["added"]) == 1 and len(d["removed"]) == 1


def test_each_run_is_recorded_with_a_snapshot(tmp_path):
    path = str(tmp_path / "h.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    eid = pipeline.first_engagement_id(c)
    te = db.active_materiality(c, eid)["te"]
    pipeline.run_sampling(c, eid, te, nss_sample_size=2, note="smaller NSS",
                          run_by="J. Auditor")
    runs = db.read_sampling_runs(c, eid)
    assert len(runs) == 2                                  # demo run + this one
    latest = runs.iloc[0]
    assert latest["note"] == "smaller NSS" and latest["run_by"] == "J. Auditor"
    assert '"nss_sample_size": 2' in latest["params"]
    snap = db.read_run_samples(c, int(latest["run_id"]))
    assert len(snap) == latest["n_samples"] == len(db.read_table(c, "samples"))
    d = compare_runs(db.read_run_samples(c, int(runs.iloc[1]["run_id"])), snap)
    assert d["removed"] and not d["added"]                 # fewer NSS items
