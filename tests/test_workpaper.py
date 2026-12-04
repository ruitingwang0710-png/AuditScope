import io

from openpyxl import load_workbook

import db
import pipeline
from workpaper import build_workpaper, engagement_summary


def _demo(tmp_path):
    path = str(tmp_path / "w.db")
    pipeline.build_demo(path)
    c = db.connect(path)
    return c, pipeline.first_engagement_id(c)


def test_workpaper_has_all_sheets_and_rows(tmp_path):
    c, eid = _demo(tmp_path)
    wb = load_workbook(io.BytesIO(build_workpaper(c, eid)))
    assert wb.sheetnames == ["Cover", "Status", "Materiality", "Component scope", "Account scope",
                             "Scoping runs", "Samples", "Evidence", "Red flags", "ML anomalies",
                             "Transaction links", "Audit adjustments",
                             "Sampling runs", "Review log"]
    n_samples = len(db.read_table(c, "samples"))
    ws = wb["Samples"]
    assert ws.max_row == 3 + n_samples                      # note, blank, header
    assert ws["A4"].value == "S-001"
    assert wb["Red flags"].max_row == 3 + len(db.read_alerts(c, eid))


def test_cover_reflects_reviews(tmp_path):
    c, eid = _demo(tmp_path)
    key = db.read_alerts(c, eid)[0]["alert_key"]
    db.set_alert_review(c, eid, key, "Escalated", "Extend cut-off testing", "S. Manager")
    s = engagement_summary(c, eid)
    assert s["alerts_escalated"] == 1 and s["alerts_outstanding"] == s["alerts"] - 1
    wb = load_workbook(io.BytesIO(build_workpaper(c, eid)))
    cover = {r[0]: r[1] for r in wb["Cover"].iter_rows(values_only=True) if r[0]}
    assert cover["Group"] == "ABC Holdings Ltd"
    assert cover["Alerts outstanding / cleared / escalated"].endswith("/ 0 / 1")
    log = wb["Review log"]
    assert log.max_row == 2 and log["D2"].value == "Open"
