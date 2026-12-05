"""Standards registry integrity: statuses, dates, rule links, no drafts as current."""
import os

import standards

HERE = os.path.dirname(os.path.abspath(__file__))
BASES = {"准则要求的系统支持", "会计准则列报要求的系统支持", "实务做法",
         "示例参数（事务所政策）", "系统设计"}
STATUSES = {"Effective", "Issued but Not Yet Effective", "Exposure Draft", "Superseded"}


def test_every_entry_has_the_required_fields():
    for s in standards.standards():
        for f in ("id", "name", "jurisdiction", "status", "source", "revision"):
            assert s.get(f), (s.get("id"), f)
        assert s["status"] in STATUSES, s["id"]
        if s["status"] != "Exposure Draft":
            # an exact date is not invented when the source states a period instead
            assert (s.get("effective_date") or s.get("effective_by_entity")
                    or s.get("applicable_period")), s["id"]


def test_exposure_draft_is_never_current():
    ed = standards.get("CSA-1401-ED2024")
    assert ed["status"] == "Exposure Draft"
    assert standards.status_for(ed, "2027-01-01") == "Exposure Draft"
    assert "CSA-1401-ED2024" not in standards.refs("GRP-01")
    current = standards.get("CSA-1401")
    assert current["status"] == "Effective"
    assert standards.status_for(current, "2026-01-01") == "Effective"


def test_cas30_2026_is_phased_by_entity_type():
    s = standards.get("CAS-30-2026")
    assert s["status"] == "Issued but Not Yet Effective"
    assert standards.status_for(s, "2026-01-01", "A股上市公司") == "Issued but Not Yet Effective"
    phased = s["effective_by_entity"]
    assert len(set(phased.values())) >= 2                 # different dates by entity type
    latest = max(phased.values())
    assert standards.status_for(s, latest, "其他执行企业会计准则的企业") == "Effective"
    assert standards.get("CAS-30-2014")["status"] == "Effective"


def test_rules_reference_existing_standards_and_tests():
    ids = {s["id"] for s in standards.standards()}
    rule_ids = {r["id"] for r in standards.rules()}
    for s in standards.standards():
        for r in s.get("rules") or []:
            assert r in rule_ids, (s["id"], r)
    for r in standards.rules():
        assert r["basis"] in BASES, r["id"]
        for t in r.get("tests") or []:
            path = t.split("::")[0]
            assert os.path.exists(os.path.join(HERE, "..", path)), (r["id"], t)
            if "::" in t:
                with open(os.path.join(HERE, "..", path), encoding="utf-8") as f:
                    assert f"def {t.split('::')[1]}(" in f.read(), (r["id"], t)
    assert ids


def test_percentages_are_never_labelled_as_standard_requirements():
    for r in standards.rules():
        if "%" in r["description"] or "百分比" in r["description"]:
            assert r["basis"] == "示例参数（事务所政策）", r["id"]
