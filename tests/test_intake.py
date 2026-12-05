"""Intake service: engagement, files, trial balances, mapping, versions, bridge, migration."""
import io
import os
import sqlite3

import pytest

import db
import intake
import pipeline
from ingest import reader

HERE = os.path.dirname(os.path.abspath(__file__))
BY = "tester"


@pytest.fixture
def con(tmp_path):
    path = str(tmp_path / "t.db")
    db.init_db(path)
    c = db.connect(path)
    yield c
    c.close()


def _profile(c, **kw):
    data = {"client_name": "测试集团有限公司", "period_start": "2026-01-01",
            "period_end": "2026-12-31", "currency": "CNY", "entity_type": "普通非上市企业",
            "engagement_type": "年度财务报表审计", "first_or_recurring": "连续审计"}
    data.update(kw)
    return intake.save_profile(c, data, BY)


def _tb_bytes(rows, title="编制单位：测试集团有限公司  期间：2026年1月-2026年12月  单位：元"):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append([title])
    ws.append(["科目编码", "科目名称", "期初借方", "期初贷方", "本期借方", "本期贷方", "期末借方",
               "期末贷方"])
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _row(code, name, opening, dr, cr):
    close = opening + dr - cr
    return [code, name, max(opening, 0), max(-opening, 0), dr, cr, max(close, 0),
            max(-close, 0)]


V1 = [_row("1002", "银行存款", 500, 1200, 500), _row("1122", "应收账款", 0, 1000, 800),
      _row("4001", "实收资本", -500, 0, 0), _row("6001", "主营业务收入", 0, 0, 1000),
      _row("6401", "主营业务成本", 0, 100, 0)]
V2 = [_row("1002", "银行存款", 500, 1200, 500), _row("1122", "应收账款", 0, 1000, 950),
      _row("4001", "实收资本", -500, 0, 0), _row("6001", "主营业务收入", 0, 150, 1000),
      _row("6401", "主营业务成本", 0, 100, 0)]


def _import(c, eid, entity_id, content, name="tb.xlsx", stage="初步"):
    fid, _ = intake.store_file(c, eid, content, name, "科目余额表", BY)
    sh = reader.read_workbook(content, name).sheets[0]
    p = intake.parse_sheet(sh, name)
    mapping = {f: v["col"] for f, v in p["fields"].items()}
    res = intake.standardise(sh, p["header"], mapping, p["meta"]["unit"] or "元")
    return intake.confirm_tb(c, eid, entity_id, fid, sh.name, res, kind="本期", stage=stage,
                             period_start=p["meta"]["period_start"],
                             period_end=p["meta"]["period_end"], unit="元", by=BY,
                             currency="CNY", unit_in_file=p["meta"]["unit"],
                             entity_in_file=p["meta"]["entity_name"], complete="是",
                             mapping=mapping)


def _logs(c, object_type):
    return c.execute("SELECT object_key, from_status, to_status, note, changed_by FROM "
                     "review_logs WHERE object_type=? ORDER BY log_id", (object_type,)).fetchall()


# ------------------------------------------------------------------ engagement
def test_engagement_setup_saves_profile(con):
    with pytest.raises(ValueError):
        intake.save_profile(con, {"client_name": " "}, BY)
    with pytest.raises(ValueError):
        _profile(con, period_start="2026-12-31", period_end="2026-01-01")
    eid = _profile(con)
    p = intake.get_profile(con)
    assert p["client_name"] == "测试集团有限公司" and p["financial_year"] == 2026
    assert p["jurisdiction"] == "CN" and p["group_name"] == "测试集团有限公司"
    _profile(con, partner="王合伙人")
    assert intake.engagement_id(con) == eid                  # updated, not duplicated
    logs = _logs(con, "engagement")
    assert logs[0][2] == "created" and "partner" in logs[-1][3]


def test_original_file_is_kept_with_hash_and_duplicates_detected(con):
    eid = _profile(con)
    content = _tb_bytes(V1)
    fid, dup = intake.store_file(con, eid, content, "a.xlsx", "科目余额表", BY)
    assert dup is None and intake.file_content(con, fid) == content
    _, dup = intake.store_file(con, eid, content, "copy.xlsx", "科目余额表", BY)
    assert dup == "a.xlsx"
    with pytest.raises(ValueError):
        intake.store_file(con, eid, b"x", "a.exe", "科目余额表", BY)


def test_missing_data_is_listed(con):
    eid = _profile(con)
    st = intake.intake_status(con, eid)
    assert set(st["missing_core"]) == set(intake.CORE_DOCS)
    x = {r["check_id"]: r for r in intake.cross_document_checks(con, eid)}
    assert x["X-02"]["status"] == "Insufficient Data" and "序时账" in x["X-02"]["cause"]
    assert "X-06" in x                                       # no group structure yet


# ------------------------------------------------------------------ trial balance
def test_trial_balance_import_validates_and_suggests_without_confirming(con):
    eid = _profile(con)
    ent = intake.add_entity(con, eid, "测试集团有限公司", BY, is_parent=1)
    ds = _import(con, eid, ent, _tb_bytes(V1))
    d = intake.dataset(con, ds)
    assert d["version_no"] == 1 and d["entity_in_file"] == "测试集团有限公司"
    vt = intake.validation_table(con, eid)
    assert set(vt[vt.check_id == "TB-02"]["status"]) == {"Passed"}
    m = intake.mapping_table(con, eid, ent)
    assert set(m["status"]) == {"Suggested"}                 # nothing confirmed by the system
    assert intake.mapping_progress(con, eid, ent)["confirmed"] == 0


def test_mapping_confirmation_is_logged(con):
    eid = _profile(con)
    ent = intake.add_entity(con, eid, "测试集团有限公司", BY, is_parent=1)
    _import(con, eid, ent, _tb_bytes(V1))
    assert intake.confirm_suggestions(con, eid, ent, ["1002"], BY) == 1
    with pytest.raises(ValueError):                          # change needs a reason
        intake.set_mapping(con, eid, ent, "1122", "1221", BY)
    intake.set_mapping(con, eid, ent, "1122", "1221", BY, reason="客户说明为押金")
    m = intake.mapping_table(con, eid, ent).set_index("client_code")
    assert m.loc["1002", "status"] == "Confirmed"
    assert m.loc["1122", "std_id"] == "1221"
    assert m.loc["1122", "version"] == 2                     # suggestion v1, decision v2
    logs = _logs(con, "mapping")
    assert [l[3] for l in logs] == ["确认系统建议", "客户说明为押金"]
    assert all(l[4] == BY for l in logs)


def test_new_version_keeps_old_and_reports_impact(con):
    eid = _profile(con)
    ent = intake.add_entity(con, eid, "测试集团有限公司", BY, is_parent=1)
    ds1 = _import(con, eid, ent, _tb_bytes(V1))
    codes = list(intake.mapping_table(con, eid, ent)["client_code"])
    intake.confirm_suggestions(con, eid, ent, codes, BY)
    ds2 = _import(con, eid, ent, _tb_bytes(V2), "tb_v2.xlsx", stage="客户调整后")
    assert intake.dataset(con, ds1)["is_current"] == 0
    assert intake.dataset(con, ds2)["is_current"] == 1 and len(intake.lines(con, ds1)) == 5
    d = intake.version_diff(con, eid, ent, "本期", 1, 2)
    assert {x["account_code"] for x in d["changed"]} == {"1122", "6001"}
    impact = intake.version_impact(con, eid, ent)
    text = " ".join(i["impact"] for i in impact)
    assert "营业收入 1,000.00 → 850.00" in text and "利润总额" in text
    assert intake.mapping_progress(con, eid, ent)["confirmed"] == len(codes)   # kept


# ------------------------------------------------------------------ group + bridge
def test_scoping_bridge_and_benchmarks(con):
    eid = _profile(con)
    parent = intake.add_entity(con, eid, "测试集团有限公司", BY, is_parent=1)
    sub = intake.add_entity(con, eid, "测试子公司", BY, parent_name="测试集团有限公司",
                            direct_pct=100, client_in_scope="是")
    hk = intake.add_entity(con, eid, "测试香港公司", BY, parent_name="测试集团有限公司",
                           direct_pct=100, client_in_scope="是", functional_currency="HKD")
    for e in (parent, sub, hk):
        _import(con, eid, e, _tb_bytes(V1), f"{e}.xlsx")
        codes = list(intake.mapping_table(con, eid, e)["client_code"])
        intake.confirm_suggestions(con, eid, e, codes, BY)
    with pytest.raises(ValueError):
        intake.prepare_scoping(con, eid, BY)                 # no components yet
    assert intake.suggest_components(con, eid, BY) == 3
    for comp in intake.components(con, eid)[:2]:
        intake.save_component(con, eid, comp["component_name"], comp["entities"], BY,
                              component_id=int(comp["component_id"]))
    prep = intake.prepare_scoping(con, eid, BY)
    assert prep["components"] == 2 and any("尚未确认" in s for s in prep["skipped"])
    rows = con.execute("SELECT entity_name, revenue, pbt, source FROM components").fetchall()
    assert {r[3] for r in rows} == {"tb"} and {r[1] for r in rows} == {1000.0}
    acc = con.execute("SELECT DISTINCT account_code FROM accounts WHERE source='tb'").fetchall()
    assert ("营业收入",) in acc and ("货币资金",) in acc
    cands = intake.benchmark_candidates(con, eid)
    grp = next(x for x in cands if x["level"].startswith("集团") and x["benchmark_type"] == "PBT")
    assert grp["amount"] == 1800.0                           # two CNY entities x 900
    assert "测试香港公司（HKD 未折算）" in grp["source"]
    assert intake.last_prepared(con, eid)


def test_csv_template_data_is_not_replaced_silently(con, tmp_path):
    path = str(tmp_path / "legacy.db")
    pipeline.build_demo(path)                                # old CSV-template workflow
    c = db.connect(path)
    eid = intake.engagement_id(c)
    intake.add_entity(c, eid, "A公司", BY, is_parent=1)
    intake.save_component(c, eid, "A", ["A公司"], BY)
    with pytest.raises(ValueError, match="CSV"):
        intake.prepare_scoping(c, eid, BY)
    c.close()


def test_structure_file_keeps_legal_names_and_records_control_basis(con, tmp_path):
    import demo_cn
    files = demo_cn.build_files(str(tmp_path / "files"))
    sh = reader.read_workbook(open(files["structure"], "rb").read(), "s.xlsx").sheets[0]
    rows, info = intake.entities_from_sheet(sh)
    by = {r["entity_name"]: r for r in rows}
    assert demo_cn.HK in by                                  # full-width brackets kept
    assert by[demo_cn.PARENT]["is_parent"] == 1
    assert by[demo_cn.SVC]["direct_pct"] == 49 and by[demo_cn.SVC]["control_basis"]
    assert by[demo_cn.ASSOC]["client_in_scope"] == "否"
    eid = _profile(con)
    res = intake.save_entities(con, eid, rows, BY)
    assert res["new"] == 7


# ------------------------------------------------------------------ migration
def test_v3_11_database_migrates_without_losing_data(tmp_path):
    path = str(tmp_path / "old.db")
    with open(os.path.join(HERE, "fixtures", "auditscope_v3_11.sql"), encoding="utf-8") as f:
        sql = f.read()
    raw = sqlite3.connect(path)
    raw.executescript(sql)
    before = {t: raw.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("engagements", "components", "accounts", "transactions", "samples",
                        "materiality_versions", "review_logs")}
    raw.close()
    db.init_db(path)
    db.init_db(path)                                         # idempotent
    c = db.connect(path)
    after = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in before}
    assert after == before
    cols = {r[1] for r in c.execute("PRAGMA table_info(engagements)")}
    assert {"client_name", "period_start", "entity_type", "jurisdiction"} <= cols
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"source_files", "source_blobs", "legal_entities", "audit_components",
            "tb_datasets", "tb_lines", "validation_results", "account_mappings"} <= tables
    assert {r[1] for r in c.execute("PRAGMA table_info(components)")} >= {"source"}
    eid = intake.engagement_id(c)
    assert db.active_materiality(c, eid)
    m = c.execute("SELECT te, sad FROM materiality_versions WHERE is_active=1").fetchone()
    assert pipeline.run_scoping(c, m[0], m[1], by=BY)        # old workflow still runs
    assert intake.intake_status(c, eid)["profile"] is True
    c.close()
