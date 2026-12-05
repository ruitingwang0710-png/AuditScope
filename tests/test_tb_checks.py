"""Trial-balance checks TB-01..TB-14: what passes, fails, or cannot be run."""
from engines import account_tree, tb_checks
from engines.tb_checks import FAILED, INSUFFICIENT, NA, PASSED, WARNING

SRC_ALL = {f: {"source": "client"} for f in
           ("opening_net", "closing_net", "period_debit", "period_credit")}


def _ln(code, opening, dr, cr, name=None, aux=None):
    closing = round(opening + dr - cr, 2)
    return {"account_code": code, "account_name": name or code, "auxiliary": aux,
            "opening_net": opening, "period_debit": dr, "period_credit": cr,
            "closing_net": closing,
            "opening_debit": max(opening, 0), "opening_credit": max(-opening, 0),
            "closing_debit": max(closing, 0), "closing_credit": max(-closing, 0),
            "source_row": None}


def _tree(lines):
    return account_tree.build_tree(lines)


def _facts(**kw):
    d = {"complete": "是", "unit": "元", "unit_in_file": "元", "period_start": "2026-01-01",
         "period_end": "2026-12-31", "engagement_period_start": "2026-01-01",
         "engagement_period_end": "2026-12-31", "kind": "本期",
         "entity_name": "华辰科技（香港）有限公司", "entity_in_file": "华辰科技(香港)有限公司",
         "currency": "CNY", "functional_currency": "CNY", "field_sources": SRC_ALL}
    d.update(kw)
    return d


def _by(results):
    return tb_checks.summary(results)["by_check"]


BALANCED = [_ln("1002", 100, 50, 20), _ln("4001", -100, 0, 30)]


def test_balanced_trial_balance_passes():
    lines, issues = _tree(BALANCED)
    by = _by(tb_checks.run_checks(_facts(), lines, None, issues))
    for cid in ("TB-01", "TB-02", "TB-03", "TB-04", "TB-07", "TB-08", "TB-09", "TB-10",
                "TB-11", "TB-12", "TB-13", "TB-14"):
        assert by[cid] == PASSED, cid
    assert by["TB-05"] == INSUFFICIENT                   # no prior-year file yet
    assert by["TB-06"] == NA                             # first-level accounts only


def test_unbalanced_closing_depends_on_whether_file_is_complete():
    bad = [_ln("1002", 100, 50, 20), _ln("4001", -100, 0, 30)]
    bad[0]["closing_net"] += 5000
    bad[0]["closing_debit"] += 5000
    lines, issues = _tree(bad)
    res = tb_checks.run_checks(_facts(complete="是"), lines, None, issues)
    tb02 = next(r for r in res if r["check_id"] == "TB-02")
    assert tb02["status"] == FAILED and tb02["difference"] == 5000
    assert _by(res)["TB-04"] == FAILED
    assert _by(tb_checks.run_checks(_facts(complete="不确定"), lines))["TB-02"] == WARNING
    assert _by(tb_checks.run_checks(_facts(complete="否"), lines))["TB-02"] == NA


def test_prior_year_closing_vs_opening():
    prior, _ = _tree([_ln("1002", 0, 100, 0), _ln("2241", 0, 0, 82_000),
                      _ln("6001", 0, 0, 500)])
    cur, _ = _tree([_ln("1002", 100, 0, 0), _ln("2241", -100_000, 0, 0),
                    _ln("6001", 0, 0, 0)])
    res = tb_checks.run_checks(_facts(), cur, prior, pl_codes={"6001"})
    fails = [r for r in res if r["check_id"] == "TB-05" and r["status"] == FAILED]
    assert [(r["account_code"], r["difference"]) for r in fails] == [("2241", -18_000)]
    # a prior-year file itself is the comparative: nothing to compare it with
    assert _by(tb_checks.run_checks(_facts(kind="上期"), prior, None))["TB-05"] == NA


def test_missing_sub_account_fails_rollup():
    lines, issues = _tree([_ln("6602", 0, 10, 0), _ln("660201", 0, 4, 0),
                           _ln("660202", 0, 3, 0)])
    res = tb_checks.run_checks(_facts(), lines, None, issues)
    tb06 = [r for r in res if r["check_id"] == "TB-06" and r["status"] == FAILED]
    assert {r["field"] for r in tb06} >= {"closing_net", "period_debit"}
    assert all(r["difference"] == 3 for r in tb06)


def test_duplicate_account_and_duplicate_file():
    lines, issues = _tree([_ln("1002", 0, 0, 0), _ln("1002", 0, 0, 0)])
    res = tb_checks.run_checks(_facts(), lines, None, issues, duplicate_of="tb.xlsx")
    by = _by(res)
    assert by["TB-07"] == FAILED and by["TB-08"] == WARNING


def test_unit_currency_period_and_entity_mismatches_are_warnings():
    lines, issues = _tree(BALANCED)
    by = _by(tb_checks.run_checks(_facts(unit_in_file="万元", unit="元",
                                         currency="HKD", period_end="2026-06-30",
                                         entity_in_file="另一家公司"), lines, None, issues))
    assert by["TB-10"] == WARNING and by["TB-11"] == WARNING
    assert by["TB-12"] == WARNING and by["TB-13"] == WARNING
    by = _by(tb_checks.run_checks(_facts(unit_in_file=None, entity_in_file=None), lines))
    assert by["TB-10"] == WARNING and by["TB-13"] == INSUFFICIENT


def test_checks_without_data_are_insufficient_not_passed():
    lines, _ = _tree([{"account_code": "1002", "account_name": "银行存款",
                       "closing_net": 10.0, "closing_debit": 10.0, "closing_credit": 0.0}])
    by = _by(tb_checks.run_checks(_facts(field_sources={"closing_net": {"source": "client"}}),
                                  lines))
    assert by["TB-01"] == INSUFFICIENT and by["TB-03"] == INSUFFICIENT
    assert by["TB-04"] == INSUFFICIENT
    assert by["TB-09"] == WARNING                          # opening / movements missing


def test_file_warning_is_reported_under_missing_data():
    lines, _ = _tree(BALANCED)
    res = tb_checks.run_checks(_facts(), lines, None, None,
                               [{"field": "file", "severity": "Warning",
                                 "message": "公式没有计算结果"}])
    assert any(r["check_id"] == "TB-09" and r["status"] == WARNING for r in res)


def test_summary_takes_worst_status_per_check():
    s = tb_checks.summary([
        {"check_id": "TB-05", "status": PASSED}, {"check_id": "TB-05", "status": FAILED},
        {"check_id": "TB-10", "status": WARNING}])
    assert s["by_check"] == {"TB-05": FAILED, "TB-10": WARNING}
    assert s["overall"] == FAILED
