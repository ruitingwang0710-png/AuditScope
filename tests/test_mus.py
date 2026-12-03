import io

import pytest
from openpyxl import load_workbook

import db
import pipeline
from engines import evaluate_mus, plan_sample, select_mus
from workpaper import build_workpaper


def test_sample_size_formula():
    p = plan_sample(1_000_000, 50_000, 95, 0)
    assert p["sample_size"] == 60 and p["interval"] == pytest.approx(16_666.67, 0.01)
    p = plan_sample(1_000_000, 50_000, 95, 10_000)        # 1e6*3 / (50k - 16k)
    assert p["sample_size"] == 89
    with pytest.raises(ValueError):
        plan_sample(1_000_000, 50_000, 95, 40_000)       # TE - EM*EF <= 0
    assert plan_sample(0, 50_000)["sample_size"] == 0


def test_textbook_evaluation_one_error():
    j = 1_000_000 / 60
    res = evaluate_mus([{"book_amount": 1000, "audited_amount": 800}] +
                       [{"book_amount": 500, "audited_amount": 500}] * 59, j, 50_000, 95)
    assert res["errors"] == 1
    assert res["projected_misstatement"] == pytest.approx(0.2 * j, 0.01)
    assert res["basic_precision"] == pytest.approx(3.0 * j, 0.01)
    assert res["upper_misstatement_limit"] == pytest.approx(3.0 * j + 0.2 * j * 1.75, 0.01)
    assert res["conclusion"].startswith("Not accepted")


def test_no_errors_accepts_when_planned_without_expected_misstatement():
    p = plan_sample(1_000_000, 50_000, 95, 0)
    res = evaluate_mus([{"book_amount": 100, "audited_amount": 100}],
                       p["interval"], 50_000, 95)
    assert res["upper_misstatement_limit"] <= 50_000
    assert res["conclusion"].startswith("Accept")


def test_top_stratum_misstatement_is_not_projected():
    res = evaluate_mus([{"book_amount": 30_000, "audited_amount": 25_000}],
                       interval=10_000, te=100_000, confidence=95)
    assert res["top_stratum_misstatement"] == 5_000
    assert res["projected_misstatement"] == 0
    assert res["upper_misstatement_limit"] == pytest.approx(30_000 + 5_000)


def test_selection_is_systematic_and_hits_large_items():
    pop = [{"transaction_hash": f"H{i}", "amount": a}
           for i, a in enumerate([100, 50_000, 200, 300, 400, 9_000])]
    s, plan = select_mus(pop, te=20_000, confidence=95)
    picked = {x["transaction_hash"] for x in s}
    assert "H1" in picked                                   # 50k >= interval
    assert plan["items_selected"] == len(s) <= plan["sample_size"]
    s2, _ = select_mus(pop, te=20_000, confidence=95)
    assert [x["transaction_hash"] for x in s] == [x["transaction_hash"] for x in s2]


def test_mus_run_end_to_end(tmp_path):
    path = str(tmp_path / "m.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    eid = pipeline.first_engagement_id(c)
    te = db.active_materiality(c, eid)["te"]
    pipeline.run_sampling(c, eid, te, method="MUS", mus_confidence=90)
    samples = db.read_table(c, "samples")
    mus = samples[samples["sample_type"] == "MUS"]
    assert len(mus) and mus["book_amount"].gt(0).all()
    plans = db.read_mus_plans(c, eid)
    assert set(plans["confidence"]) == {90}
    runs = db.read_sampling_runs(c, eid)
    assert runs.iloc[0]["method"] == "Target + MUS"
    sid = int(mus.iloc[0]["sample_id"])
    db.set_audited_amounts(c, [(sid, float(mus.iloc[0]["book_amount"]) * 0.5)])
    wb = load_workbook(io.BytesIO(build_workpaper(c, eid)))
    ev = [r for r in wb["MUS evaluation"].iter_rows(min_row=4, values_only=True)]
    assert any(r[8] == 1 for r in ev)                      # one error recorded
