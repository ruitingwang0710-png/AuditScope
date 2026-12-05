import io
import math
import sqlite3

import pandas as pd
import pytest
from openpyxl import load_workbook

import db
import pipeline
from engines import compare_versions, pm_drivers
from engines.dashboard import ATTENTION, DONE, MEDIUM
from engines.materiality_compare import version_impact
from workpaper import build_workpaper

V1 = {"benchmark_type": "PBT", "benchmark_amount": 4_200_000, "percentage": 0.05,
      "adjustment_factor": 1.0, "te_percentage": 0.65, "sad_percentage": 0.05,
      "pm": 210_000, "te": 136_500, "sad": 10_500}


def _demo(tmp_path):
    path = str(tmp_path / "d.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    return c, pipeline.first_engagement_id(c)


def _versions(c, eid):
    return db.read_materiality_versions(c, eid).to_dict("records")


def _stage(dash, name):
    return next(s for s in dash["stages"] if s["stage"] == name)


# ----------------------------------------------------------------- pure engine
def test_compare_versions_rows():
    b = {**V1, "benchmark_type": "Revenue", "pm": 189_000, "te": 113_400}
    rows = {r["field"]: r for r in compare_versions(V1, b)}
    assert [r["field"] for r in compare_versions(V1, b)][:2] == ["benchmark_type",
                                                               "benchmark_amount"]
    assert rows["benchmark_type"]["a"] == "PBT" and rows["benchmark_type"]["b"] == "Revenue"
    assert rows["benchmark_type"]["change"] is None
    assert rows["pm"]["change"] == -21_000 and rows["pm"]["change_pct"] == -0.1
    assert rows["sad"]["change"] == 0 and rows["sad"]["change_pct"] == 0
    zero = compare_versions({**V1, "sad": 0}, V1)
    assert next(r for r in zero if r["field"] == "sad")["change_pct"] is None


def test_pm_drivers_add_up_to_the_pm_change():
    b = {**V1, "benchmark_amount": 3_900_000, "percentage": 0.04, "adjustment_factor": 0.9}
    pm_a = 4_200_000 * 0.05 * 1.0
    pm_b = 3_900_000 * 0.04 * 0.9
    eff = pm_drivers(V1, b)
    assert [e["driver"] for e in eff] == ["Benchmark amount", "Percentage",
                                         "Adjustment factor"]
    assert sum(e["effect"] for e in eff) == pytest.approx(pm_b - pm_a, abs=0.05)
    assert all(e["effect"] < 0 for e in eff)          # every input fell

    only_amount = pm_drivers(V1, {**V1, "benchmark_amount": 3_900_000})
    assert [e["effect"] for e in only_amount] == [-15_000, 0, 0]


def test_pm_drivers_fall_back_when_an_input_is_zero():
    a = {**V1, "adjustment_factor": 0}
    b = {**V1, "benchmark_amount": 5_000_000, "adjustment_factor": 1.2}
    eff = pm_drivers(a, b)
    assert eff[0]["effect"] == 0                       # amount x 0 still 0
    assert sum(e["effect"] for e in eff) == pytest.approx(5_000_000 * 0.05 * 1.2)
    assert not any(math.isnan(e["effect"]) for e in eff)


def test_version_impact_counts_scope_and_samples():
    accts = [{"account_id": 1, "entity_id": 1, "account_code": "REV",
              "account_name": "Revenue", "account_type": "Revenue",
              "balance": 900_000, "movement": 900_000, "risk_rating": "Low",
              "is_significant_risk": 0},
             {"account_id": 2, "entity_id": 1, "account_code": "PPD",
              "account_name": "Prepayments", "account_type": "Asset",
              "balance": 60_000, "movement": 5_000, "risk_rating": "Low",
              "is_significant_risk": 0},
             {"account_id": 3, "entity_id": 1, "account_code": "SUN",
              "account_name": "Sundry", "account_type": "Expense",
              "balance": 3_000, "movement": 3_000, "risk_rating": "Low",
              "is_significant_risk": 0}]
    ppd = [{"transaction_hash": f"p{i}", "amount": 2_013 + 7 * i,
            "transaction_date": "2025-06-01"} for i in range(8)]
    ppd.append({"transaction_hash": "p-big", "amount": 45_120,
                "transaction_date": "2025-06-01"})
    pop = {(1, "PPD"): ppd,
           (1, "SUN"): [{"transaction_hash": f"s{i}", "amount": 311 + i,
                         "transaction_date": "2025-06-01"} for i in range(8)]}
    high = {"te": 100_000, "sad": 5_000}
    low = {"te": 40_000, "sad": 2_000}
    out = version_impact(accts, pop, high, low)
    assert [(ch["account_code"], ch["a"], ch["b"]) for ch in out["scope_changes"]] == [
        ("PPD", "NSS", "Target + NSS"), ("SUN", "None", "NSS")]
    assert out["scope_changes"][1]["reason_b"].startswith("Between SAD and TE")
    ta, tb = out["totals"]["a"], out["totals"]["b"]
    assert (ta["accounts_to_test"], tb["accounts_to_test"]) == (2, 3)
    assert (ta["target"], tb["target"]) == (0, 1)       # 45,120 now above TE
    assert tb["samples"] > ta["samples"] > 0
    rows = {r["account_code"]: r for r in out["accounts"]}
    assert sorted(rows) == ["PPD", "SUN"]               # REV has no population
    assert rows["SUN"]["other_a"] == 0 < rows["SUN"]["other_b"]
    same = version_impact(accts, pop, low, low)
    assert same["scope_changes"] == [] and same["totals"]["a"] == same["totals"]["b"]


# ----------------------------------------------------------------- demo database
def test_impact_of_active_version_matches_the_saved_sample(tmp_path):
    c, eid = _demo(tmp_path)
    v1, v2 = _versions(c, eid)
    imp = pipeline.materiality_impact(c, eid, v1, v2)
    saved = db.read_table(c, "samples")["sample_type"].value_counts()
    assert imp["totals"]["b"]["target"] == saved.get("Target", 0)
    assert imp["totals"]["b"]["other"] == saved.get("NSS", 0)
    assert imp["sampling"]["method"] == "NSS"
    assert next(r for r in imp["comparison"] if r["field"] == "te")["change"] == \
        v2["te"] - v1["te"]
    assert sum(d["effect"] for d in imp["drivers"]) == pytest.approx(v2["pm"] - v1["pm"])

    tight = {**v2, "te": v2["te"] / 4, "sad": v2["sad"] / 4}
    imp = pipeline.materiality_impact(c, eid, v2, tight)
    assert [(ch["a"], ch["b"]) for ch in imp["scope_changes"]] == [
        ("Specific", "Target + NSS")]                   # high-risk account now > TE
    assert imp["totals"]["b"]["target"] > imp["totals"]["a"]["target"]
    assert imp["totals"]["b"]["samples"] > imp["totals"]["a"]["samples"]
    assert len(db.read_materiality_versions(c, eid)) == 2      # nothing saved


def test_activate_needs_a_reason_and_is_logged(tmp_path):
    c, eid = _demo(tmp_path)
    v1, v2 = _versions(c, eid)
    with pytest.raises(ValueError, match="reason"):
        pipeline.activate_materiality(c, eid, v1["version_id"], "S. Manager", "  ")
    with pytest.raises(ValueError, match="already active"):
        pipeline.activate_materiality(c, eid, v2["version_id"], "S. Manager", "x")
    with pytest.raises(ValueError):
        db.set_active_materiality(c, eid, 999)

    res = pipeline.activate_materiality(c, eid, v1["version_id"], "S. Manager",
                                        "Benchmark revision withdrawn")
    assert db.active_materiality(c, eid)["version_id"] == v1["version_id"]
    assert res["rescoped"] and res["resample_recommended"]   # TE moved, sample exists
    log = db.read_review_log(c, eid)
    row = log[log["object_type"] == "materiality"].iloc[0]
    assert (row["from_status"], row["to_status"], row["changed_by"]) == (
        "v2", "v1", "S. Manager")
    assert row["note"] == "Benchmark revision withdrawn"
    runs = db.read_scoping_runs(c, eid)
    assert len(runs) == 2 and runs.iloc[0]["materiality_version_id"] == v1["version_id"]
    assert runs.iloc[0]["run_by"] == "S. Manager"

    dash = pipeline.dashboard(c, eid)
    assert _stage(dash, "Scoping")["status"] == DONE
    assert _stage(dash, "Sampling")["status"] == ATTENTION
    assert any("Sampling ran under materiality v2; v1 is now active" in i["item"]
               for i in dash["open_items"])
    top = [e["what"] for e in dash["activity"][:3]]   # same second as the demo run
    assert any(w.startswith("Scoping run (materiality v1)") for w in top)
    assert "Materiality active version: v2 -> v1 - Benchmark revision withdrawn" in top


def test_save_without_rescope_flags_the_scope(tmp_path):
    c, eid = _demo(tmp_path)
    v2 = db.active_materiality(c, eid)
    inputs = {k: v2[k] for k in ("benchmark_type", "benchmark_amount", "percentage",
                                 "adjustment_factor", "te_percentage", "sad_percentage")}
    res = pipeline.save_materiality(c, eid, {**inputs, "te_percentage": 0.5,
                                             "reason_for_revision": "Higher risk"},
                                    by="R. Wang", rescope=False)
    assert not res["rescoped"] and res["changes"] == []
    v3 = db.active_materiality(c, eid)
    assert v3["created_by"] == "R. Wang" and v3["te"] < v2["te"]

    dash = pipeline.dashboard(c, eid)
    assert _stage(dash, "Scoping")["status"] == ATTENTION
    item = next(i for i in dash["open_items"] if i["area"] == "Scoping")
    assert item == {"priority": MEDIUM, "area": "Scoping", "page": "7",
                    "item": "Scope ran under materiality v2; v3 is now active "
                            "- re-run scoping",
                    "item_zh": "审计范围基于重要性 v2，现已启用 v3，请重新确定审计范围"}
    feed = [e for e in dash["activity"] if e["what"].startswith("Materiality v3")]
    assert feed and feed[0]["who"] == "R. Wang"

    pipeline.run_scoping(c, v3["te"], v3["sad"], by="R. Wang")
    assert _stage(pipeline.dashboard(c, eid), "Scoping")["status"] == DONE

    pipeline.run_scoping(c, 50_000, 2_500)            # TE typed by hand, not a version
    assert pd.isna(db.read_scoping_runs(c, eid).iloc[0]["materiality_version_id"])
    item = next(i for i in pipeline.dashboard(c, eid)["open_items"]
                if i["area"] == "Scoping")
    assert item["item"].startswith(f"Scope ran with TE 50,000, not the active v3 TE "
                                   f"{v3['te']:,.0f}")


def test_workpaper_lists_versions_and_scoping_runs(tmp_path):
    c, eid = _demo(tmp_path)
    v1, _ = _versions(c, eid)
    pipeline.activate_materiality(c, eid, v1["version_id"], "S. Manager", "Withdrawn")
    wb = load_workbook(io.BytesIO(build_workpaper(c, eid)))
    head = [cell.value for cell in wb["Materiality"][3]]
    assert head[0] == "version no" and "created by" in head
    runs = list(wb["Scoping runs"].iter_rows(min_row=3, values_only=True))
    assert runs[0][:4] == ("run id", "run at", "run by", "materiality version")
    assert [r[3] for r in runs[1:]] == ["v1", "v2"]


def test_created_by_is_added_to_an_old_database(tmp_path):
    path = str(tmp_path / "old.db")
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE materiality_versions (version_id INTEGER PRIMARY KEY, "
                "engagement_id INTEGER, pm REAL, is_active INTEGER)")
    con.execute("INSERT INTO materiality_versions VALUES (1, 1, 100, 1)")
    con.commit()
    con.close()
    db.init_db(path)
    c = db.connect(path)
    cols = {r[1] for r in c.execute("PRAGMA table_info(materiality_versions)")}
    assert "created_by" in cols
    assert db.read_scoping_runs(c, 1).empty
    assert db.read_materiality_versions(c, 1)["version_no"].tolist() == [1]
