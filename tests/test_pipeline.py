import db
import pipeline


def test_build_demo_runs_every_step(tmp_path):
    path = str(tmp_path / "demo.db")
    s = pipeline.build_demo(path)
    assert s["transactions"] == 60 and s["evidence_tests"] == 10
    assert s["alerts"] > 0 and s["samples"] > 0

    c = db.connect(path)
    samples = db.read_table(c, "samples")
    # red flags feed the target sample
    assert samples["selection_reason"].str.contains("red flag").any()
    # evidence reuse: the demo evidence yields one Reusable and one Partial sample
    counts = samples["reuse_status"].value_counts()
    assert counts.get("Reusable", 0) == 1 and counts.get("Partially reusable", 0) == 1
    # every sample's hash exists in the population
    hashes = set(db.read_table(c, "transactions")["transaction_hash"])
    assert set(samples["transaction_hash"]) <= hashes


def test_build_demo_is_reproducible(tmp_path):
    a, b = str(tmp_path / "a.db"), str(tmp_path / "b.db")
    pipeline.build_demo(a)
    pipeline.build_demo(b)
    cols = ["account_code", "transaction_hash", "sample_type", "reuse_status"]
    sa = db.read_table(db.connect(a), "samples")[cols]
    sb = db.read_table(db.connect(b), "samples")[cols]
    assert sa.equals(sb)
