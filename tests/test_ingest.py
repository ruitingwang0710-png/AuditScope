"""Client file parsing: amounts, units, headers, workbooks, standardised lines."""
import io

import pytest

from engines import account_tree
from ingest import header as hdr
from ingest import reader, trial_balance
from ingest.amounts import (AmountError, detect_currency, detect_unit, parse_amount,
                            parse_direction, to_yuan)


# ------------------------------------------------------------------ amounts
@pytest.mark.parametrize("text, value", [
    ("1,234.50", 1234.5), ("(1,000.00)", -1000.0), ("1,000-", -1000.0), ("-", 0.0),
    ("—", 0.0), ("¥2,000", 2000.0), ("RMB 3,000.10", 3000.1), ("１２３", 123.0),
    (" 15 ", 15.0), (None, None), ("", None), (12.5, 12.5)])
def test_parse_amount_handles_chinese_number_formats(text, value):
    assert parse_amount(text) == value


def test_parse_amount_rejects_text():
    with pytest.raises(AmountError):
        parse_amount("审核人：李强")


@pytest.mark.parametrize("text, side", [("借", 1), ("贷", -1), ("平", 0), ("Dr", 1),
                                        ("CR", -1), ("", None)])
def test_parse_direction(text, side):
    assert parse_direction(text) == side


def test_unit_and_currency_are_detected_and_converted():
    assert detect_unit("金额单位：万元") == "万元"
    assert detect_unit("单位：元") == "元"
    assert detect_unit("人民币千元") == "千元"
    assert to_yuan(1.5, "万元") == 15000.0
    assert to_yuan(2, "百万元") == 2_000_000.0
    assert detect_currency("币别：人民币") == "CNY"
    assert detect_currency("Currency HKD") == "HKD"


# ------------------------------------------------------------------ headers
U8_ROWS = [
    ["科目余额表", "科目余额表", "科目余额表", None, None, None, None, None, None],
    ["编制单位：华辰科技集团有限公司", None, None, None, "期间：2026年1月-2026年12月", None, None,
     "单位：元"],
    ["科目编码", "科目名称", "辅助核算", "期初余额", "期初余额", "本期发生", "本期发生", "期末余额",
     "期末余额"],
    [None, None, None, "方向", "金额", "借方", "贷方", "方向", "金额"],
    ["1002", "银行存款", None, "借", 1000, 500, 300, "借", 1200],
    ["4001", "实收资本", None, "贷", 1000, 0, 200, "贷", 1200],
    [None, "合计", None, None, None, 500, 500, None, None],
    [],
    ["制表人：张敏", None, None, None, "审核人：李强"],
]


def test_two_row_header_with_group_labels_is_recognised():
    h = hdr.detect_header(U8_ROWS)
    assert (h["start"], h["end"]) == (2, 3)
    assert h["labels"][3] == "期初余额|方向"
    f = hdr.recognise_fields(h["labels"])
    assert f["account_code"]["col"] == 0 and f["account_name"]["col"] == 1
    assert f["auxiliary"]["col"] == 2
    assert f["opening_direction"]["col"] == 3 and f["opening_balance"]["col"] == 4
    assert f["period_debit"]["col"] == 5 and f["period_credit"]["col"] == 6
    assert f["closing_direction"]["col"] == 7 and f["closing_balance"]["col"] == 8
    assert hdr.required_missing(f) == []


def test_title_metadata_comes_from_rows_above_header():
    meta = hdr.detect_meta(U8_ROWS, 2, "tb.xlsx")
    assert meta["entity_name"] == "华辰科技集团有限公司"
    assert (meta["period_start"], meta["period_end"]) == ("2026-01-01", "2026-12-31")
    assert meta["unit"] == "元"
    assert meta["title"].count("科目余额表") == 1          # merged cells not repeated


@pytest.mark.parametrize("text, period", [
    ("2026年1月-2026年12月", ("2026-01-01", "2026-12-31")),
    ("2026年度", ("2026-01-01", "2026-12-31")),
    ("FY2025", ("2025-01-01", "2025-12-31")),
    ("会计期间：2026年6月", ("2026-01-01", "2026-06-30")),
    ("没有期间", (None, None))])
def test_detect_period(text, period):
    assert hdr.detect_period(text) == period


def test_english_sap_header_is_recognised():
    labels = ["G/L Account", "G/L Acct Long Text", "Crcy", "Balance Carryforward",
              "Debit rept.period", "Credit report per.", "Accumulated balance"]
    f = hdr.recognise_fields(labels)
    assert {k: v["col"] for k, v in f.items()} == {
        "account_code": 0, "account_name": 1, "currency": 2, "opening_balance": 3,
        "period_debit": 4, "period_credit": 5, "closing_balance": 6}


# ------------------------------------------------------------------ workbooks
def _xlsx(fill) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    fill(wb.active)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_xlsx_merged_cells_hidden_columns_and_uncalculated_formulas():
    def fill(ws):
        ws.append(["科目编码", "科目名称", "期末余额", None, "备注"])
        ws.append([None, None, "借方", "贷方", None])
        ws.merge_cells("C1:D1")
        ws.append(["1002", "银行存款", 100, 0, None])
        ws.append(["合计", None, "=SUM(C3:C3)", "=SUM(D3:D3)"])
        ws.column_dimensions["E"].hidden = True
    sh = reader.read_workbook(_xlsx(fill), "a.xlsx").sheets[0]
    assert sh.rows[0][3] == "期末余额"                     # merged value filled across
    assert 4 in sh.hidden_cols
    assert sh.formulas_without_value == 2


def test_gbk_csv_is_decoded():
    text = "科目代码,科目名称,期末借方,期末贷方\n1002,银行存款,\"1,000.00\",\n"
    wb = reader.read_workbook(text.encode("gb18030"), "研发.csv")
    assert wb.sheets[0].encoding == "gb18030"
    assert wb.sheets[0].rows[1][1] == "银行存款"
    assert wb.file_hash == reader.file_hash(text.encode("gb18030"))


# ------------------------------------------------------------------ standardise
def _std(rows, unit="元", convention=trial_balance.DEBIT_POSITIVE):
    h = hdr.detect_header(rows)
    mapping = {k: v["col"] for k, v in hdr.recognise_fields(h["labels"]).items()}
    res = trial_balance.standardise(rows, h["end"], mapping, h["labels"], unit, convention,
                                    set(), False)
    res["lines"], res["tree_issues"] = account_tree.build_tree(res["lines"])
    return res


def test_direction_and_amount_columns_give_signed_balances_and_skip_totals():
    res = _std(U8_ROWS)
    by = {x["account_code"]: x for x in res["lines"]}
    assert set(by) == {"1002", "4001"}
    assert by["1002"]["closing_net"] == 1200 and by["4001"]["closing_net"] == -1200
    assert by["4001"]["closing_credit"] == 1200
    reasons = {e["reason"] for e in res["excluded"]}
    assert "合计/小计行" in reasons and "表尾签字/打印信息" in reasons
    assert not [i for i in res["issues"] if i["severity"] == "Error"]


def test_separate_debit_credit_columns_and_wan_yuan_unit():
    rows = [["科目代码", "科目名称", "期末借方", "期末贷方"],
            ["1002", "银行存款", "1.5", ""], ["4001", "实收资本", "", "1.5"]]
    res = _std(rows, unit="万元")
    by = {x["account_code"]: x for x in res["lines"]}
    assert by["1002"]["closing_net"] == 15000.0 and by["4001"]["closing_net"] == -15000.0
    assert res["field_sources"]["closing_net"]["source"] == "calculated"


def test_single_balance_column_relative_to_account_nature():
    rows = [["科目编码", "科目名称", "余额方向", "期末余额"],
            ["1002", "银行存款", "借", 300], ["2202", "应付账款", "贷", 300],
            ["1231", "坏账准备", "贷", -20]]                  # negative = other side
    by = {x["account_code"]: x for x in _std(rows)["lines"]}
    assert by["1002"]["closing_net"] == 300 and by["2202"]["closing_net"] == -300
    assert by["1231"]["closing_net"] == 20


def test_single_signed_column_conventions():
    rows = [["Account", "Account name", "Closing balance"], ["1002", "Cash", 50],
            ["4001", "Capital", -50]]
    dp = {x["account_code"]: x["closing_net"] for x in _std(rows)["lines"]}
    cp = {x["account_code"]: x["closing_net"] for x in
          _std(rows, convention=trial_balance.CREDIT_POSITIVE)["lines"]}
    assert dp == {"1002": 50, "4001": -50}
    assert cp == {"1002": -50, "4001": 50}


def test_row_without_account_code_is_reported_not_imported():
    rows = [["科目编码", "科目名称", "期末余额"], ["1002", "银行存款", 10], [None, "银行存款-其他", 5]]
    res = _std(rows)
    assert [x["account_code"] for x in res["lines"]] == ["1002"]
    assert any(i["field"] == "account_code" and i["severity"] == "Warning"
               for i in res["issues"])


# ------------------------------------------------------------------ hierarchy
def _ln(code, net, aux=None, name=None):
    return {"account_code": code, "account_name": name or code, "auxiliary": aux,
            "closing_net": net, "opening_net": 0.0, "period_debit": 0.0,
            "period_credit": 0.0}


def test_hierarchy_from_code_prefix_auxiliary_rows_and_dotted_codes():
    lines, issues = account_tree.build_tree([
        _ln("1122", 30), _ln("1122", 10, aux="客户A"), _ln("1122", 20, aux="客户B"),
        _ln("6602", 7), _ln("6602.01", 4), _ln("6602.02", 3)])
    by = {(x["account_code"], x.get("auxiliary")): x for x in lines}
    assert by[("1122", "客户A")]["parent_code"] == "1122"
    assert by[("6602.01", None)]["parent_code"] == "6602"
    assert by[("6602", None)]["parent_code"] is None
    assert {x["account_code"] for x in account_tree.top_level(lines)} == {"1122", "6602"}
    assert account_tree.rollup_check(lines, ["closing_net"]) == []


def test_missing_sub_account_breaks_rollup():
    lines, _ = account_tree.build_tree([_ln("6602", 10), _ln("660201", 4), _ln("660202", 3)])
    d = account_tree.rollup_check(lines, ["closing_net"])
    assert len(d) == 1 and d[0]["account_code"] == "6602" and d[0]["diff"] == 3


def test_first_level_inferred_only_from_segments_when_rows_are_absent():
    lines, _ = account_tree.build_tree([_ln("100201", 5), _ln("100202", 6)], "4-2")
    assert all(x["root_inferred"] for x in lines)
    assert {x["root_code"] for x in lines} == {"1002"}
