"""
V4.4 engines: reading bank statements (online-banking exports and the CICPA
bank-data XML of T/CICPA 0104—2023), the statement checks B-01..B-04, the
bank against the books (X-12) with the reconciliation and entries booked to
the wrong account, and the fund-flow prompts BF-01..BF-03.
"""
import pytest

from engines import bank_checks as K
from engines.tb_checks import FAILED, PASSED, WARNING
from ingest import bank as rd

P = ("2026-01-01", "2026-12-31")


# ------------------------------------------------------------------ reader
def _sheet():
    return [["中国银行 账户交易明细"],
            ["账号：4567 8901 2345", None, "户名：示例销售有限公司"],
            ["开户行：中国银行上海分行", None, "币种：人民币"],
            ["起止日期：2026-01-01 至 2026-12-31"],
            ["交易日期", "交易时间", "对方户名", "对方账号", "对方开户行", "摘要", "借方发生额",
             "贷方发生额", "余额", "交易流水号"],
            ["2026-01-10", "10:02:11", "甲客户有限公司", "33001", "建行杭州", "货款", None,
             "1,200,000.00", "6,832,400.00", "A001"],
            ["2026/01/20", "153001", "乙供应商有限公司", "1001", "工行", "货款", "500000", None,
             "6332400", "A002"],
            ["2026-01-31", None, None, None, None, "结息试算", None, None, "6332400", "A003"],
            ["合计", None, None, None, None, None, "500000", "1200000"],
            ["本流水仅供参考"]]


def test_header_fields_and_meta_are_recognised():
    rows = _sheet()
    h = rd.detect_header(rows)
    assert h["end"] == 4
    f = {k: v["col"] for k, v in rd.recognise_fields(h["labels"]).items()}
    # a bank's 借方 is money paid out, 贷方 money received
    assert f["outflow"] == 6 and f["inflow"] == 7
    assert (f["date"], f["time"], f["counterparty"], f["counterparty_account"],
            f["counterparty_bank"], f["summary"], f["balance"], f["serial"]) == \
        (0, 1, 2, 3, 4, 5, 8, 9)
    meta = rd.detect_meta(rows, h["end"])
    assert meta == {"account_number": "456789012345", "account_name": "示例销售有限公司",
                    "bank_name": "中国银行上海分行", "currency": "人民币",
                    "period_start": "2026-01-01", "period_end": "2026-12-31"}


def test_standardise_reads_amounts_times_and_skips_totals():
    rows = _sheet()
    h = rd.detect_header(rows)
    f = {k: v["col"] for k, v in rd.recognise_fields(h["labels"]).items()}
    res = rd.standardise(rows, h["end"], f, rd.detect_meta(rows, h["end"]))
    a, b = res["txns"]
    assert (a["date"], a["time"], a["inflow"], a["outflow"], a["balance"]) == \
        ("2026-01-10", "10:02:11", 1_200_000, 0, 6_832_400)
    assert (b["date"], b["time"], b["inflow"], b["outflow"]) == ("2026-01-20", "15:30:01", 0,
                                                                  500_000)
    assert a["account_number"] == "456789012345" and a["account_name"] == "示例销售有限公司"
    reasons = [x["reason"] for x in res["excluded"]]
    assert len(reasons) == 3 and any("发生额为零" in r for r in reasons)
    assert res["stats"]["txns"] == 2 and res["stats"]["accounts"] == ["456789012345"]


def test_one_amount_column_with_a_direction_flag():
    rows = [["日期", "对方名称", "收支方向", "交易金额", "账户余额", "账号"],
            ["2026-03-01", "甲", "收", "100", "1100", "62"],
            ["2026-03-02", "乙", "支", "40", "1060", "62"],
            ["2026-03-03", "丙", None, "-10", "1050", "62"]]
    h = rd.detect_header(rows)
    f = {k: v["col"] for k, v in rd.recognise_fields(h["labels"]).items()}
    assert "amount" in f and "direction" in f and not rd.required_missing(f)
    t = rd.standardise(rows, h["end"], f)["txns"]
    assert [(x["inflow"], x["outflow"]) for x in t] == [(100, 0), (0, 40), (0, 10)]
    assert rd.direction("贷") == 1 and rd.direction("借") == -1 and rd.direction("x") is None


def test_missing_required_fields_and_account_are_reported():
    assert rd.required_missing({"date": 0}) == ["流入 / 流出金额"]
    with pytest.raises(ValueError, match="必需字段"):
        rd.standardise([["a"]], 0, {"date": 0})
    rows = [["交易日期", "收入", "支出", "余额"], ["2026-01-02", "5", None, "5"]]
    res = rd.standardise(rows, 0, {"date": 0, "inflow": 1, "outflow": 2, "balance": 3})
    assert not res["txns"] and "本方账号" in res["issues"][0]["message"]


CICPA = ('<?xml version="1.0" encoding="UTF-8"?><BANK xmlns="' + rd.NAMESPACE + '">'
         '<Bank_Transaction><Date>2026-03-02</Date><Time>09:01:02</Time>'
         '<Account_Name>示例</Account_Name><Account_Number>123</Account_Number>'
         '<Bank_Name>示例银行</Bank_Name><Counterparty_Name>甲</Counterparty_Name>'
         '<Counterparty_Account_Number>9</Counterparty_Account_Number>'
         '<Counterparty_Bank_Name>乙行</Counterparty_Bank_Name><Credit>100.5000</Credit>'
         '<Debit>0</Debit><Balance>200.5</Balance>'
         '<Transaction_Serial_Number>S1</Transaction_Serial_Number></Bank_Transaction></BANK>')


def test_cicpa_xml_uses_the_standard_element_names():
    res = rd.parse_xml(CICPA.encode())
    t = res["txns"][0]
    assert (t["date"], t["time"], t["account_number"], t["counterparty"], t["inflow"],
            t["outflow"], t["balance"], t["serial"]) == ("2026-03-02", "09:01:02", "123", "甲",
                                                         100.5, 0, 200.5, "S1")
    prefixed = CICPA.replace('<BANK xmlns="', '<BANK:BANK xmlns:BANK="').replace(
        "</BANK>", "</BANK:BANK>").replace("<Bank_Transaction>", "<BANK:Bank_Transaction>")\
        .replace("</Bank_Transaction>", "</BANK:Bank_Transaction>")
    assert rd.parse_xml(prefixed.encode())["txns"][0]["serial"] == "S1"
    assert [v[1] for v in rd.FIELDS.values()][:3] == ["Date", "Time", "Account_Name"]
    assert len(rd.FIELDS) == 19                 # the 19 data elements of 银行流水


def test_xml_guard_and_wrong_xml():
    evil = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><BANK>&a;</BANK>'
    with pytest.raises(ValueError, match="DOCTYPE"):
        rd.parse_xml(evil)
    with pytest.raises(ValueError, match="Bank_Transaction"):
        rd.parse_xml(b"<EInvoice/>")
    with pytest.raises(ValueError, match="不是有效的 XML"):
        rd.parse_xml(b"<BANK>")


# ------------------------------------------------------------------ helpers
def t(row, d, amt, bal, cp=None, serial=None, acct="111", cert=None, summary=None):
    return {"source_row": row, "seq": row, "date": d, "inflow": max(amt, 0),
            "outflow": max(-amt, 0), "balance": bal, "counterparty": cp,
            "serial": serial or f"S{row}", "account_number": acct,
            "counterparty_account": "9" if cp else None, "counterparty_bank": "x" if cp else None,
            "summary": summary, "txn_type": None, "counterparty_cert": cert}


def e(vk, d, amt, cp=None, journal="本期"):
    return {"voucher_key": vk, "date": d, "amount": amt, "counterparty": cp, "description": "",
            "journal": journal, "source_row": int(vk[1:]) if vk[1:].isdigit() else 1}


def test_names_people_and_masks():
    assert K.similarity("甲乙丙丁", "甲乙丙丁科技有限公司") == 95       # cut short by the bank
    assert K.same_party("杭州明拓自动化", "杭州明拓自动化有限公司")
    assert not K.same_party("南京恒岳贸易有限公司", "南京恒岳设备有限公司")
    assert K.is_individual("张伟") and K.is_individual("欧阳娜娜")
    assert not K.is_individual("中国银行") and not K.is_individual("甲公司")
    assert K.is_individual("某某", "11010119900307123X")
    assert K.mask("110101199003071234") == "1101**********1234"
    assert K.mask("123") == "1**"


# ------------------------------------------------------------------ B-01..B-04
def test_continuity_finds_the_missing_row():
    ts = [t(2, "2026-01-05", 100, 1100), t(3, "2026-02-01", -30, 1070),
          t(4, "2026-03-10", 80, 1100)]                         # a 50 payment removed
    br = K.continuity(ts)
    assert len(br) == 1 and br[0]["gap"] == -50 and (br[0]["after_row"], br[0]["row"]) == (3, 4)
    res = {r["check_id"]: r for r in K.statement_checks(ts, "acct", P)}
    assert res["B-01"]["status"] == FAILED and "缺少一笔流出 50.00" in res["B-01"]["cause"]
    # printed newest first: still continuous
    assert K.continuity(list(reversed([t(1, "2026-01-01", 10, 10), t(2, "2026-01-02", 5, 15)])))\
        == []


def test_coverage_gaps_and_the_opening_balance():
    assert K.coverage_gaps(P, [("2026-01-01", "2026-05-31"), ("2026-07-01", "2027-01-31")]) == \
        [("2026-06-01", "2026-06-30")]
    assert K.coverage_gaps(P, [("2026-01-01", "2026-11-30")]) == [("2026-12-01", "2026-12-31")]
    ts = [t(1, "2026-01-28", -10, 990), t(2, "2026-12-31", 5, 995)]
    b02 = next(r for r in K.statement_checks(ts, "a", P) if r["check_id"] == "B-02")
    assert b02["status"] == WARNING and "2026-01-01 至 2026-01-27" in b02["cause"]
    ok = next(r for r in K.statement_checks(ts, "a", P, None, 1000) if r["check_id"] == "B-02")
    assert ok["status"] == PASSED and "与账面期初余额一致" in ok["cause"]
    bad = next(r for r in K.statement_checks(ts, "a", P, None, 900) if r["check_id"] == "B-02")
    assert bad["status"] == WARNING


def test_duplicate_serials_and_missing_counterparties():
    ts = [t(1, "2026-01-02", 10, 10, "甲", "X"), t(2, "2026-01-03", 10, 20, "甲", "X"),
          t(3, "2026-01-04", -1, 19, None, summary="手续费"), t(4, "2026-01-05", -5, 14)]
    res = {r["check_id"]: r for r in K.statement_checks(ts, "a", P)}
    assert res["B-03"]["status"] == WARNING and "X 出现 2 次" in res["B-03"]["cause"]
    assert res["B-04"]["status"] == WARNING and "对方名称 1 笔" in res["B-04"]["cause"]


# ------------------------------------------------------------------ X-12
def test_match_kinds_and_reconciliation():
    bank = [t(1, "2026-01-05", 100_000, 1_100_000, "杭州明拓自动化有限公司"),
            t(2, "2026-02-01", -30_000, 1_070_000, "张伟"),
            t(3, "2026-03-10", 80_000, 1_100_000, "上海某某贸易有限公司"),  # 50,000 row removed
            t(4, "2026-06-01", 500_000, 1_600_000, "宁波瑞丰商贸有限公司"),
            t(5, "2026-06-03", -500_000, 1_100_000, "宁波瑞丰商贸有限公司"),
            t(6, "2026-12-30", -7_000, 1_093_000, "乙供应商"),
            t(7, "2027-01-04", 60_000, 1_153_000, "杭州明拓自动化有限公司")]
    book = [e("V1", "2026-01-04", 100_000, "杭州明拓自动化"),
            e("V2", "2026-03-01", -50_000, "供应商A"),
            e("V3", "2026-03-09", 80_000, "杭州明拓自动化有限公司"),
            e("V4", "2026-12-31", 60_000, "杭州明拓自动化有限公司"),
            e("V5", "2027-01-03", -7_000, "乙供应商", "期后")]
    m = K.match(bank, book, P, "2027-01-31")
    kinds = {r["kind"]: r for r in m["rows"]}
    assert m["summary"]["match"] == 1 and kinds["match"]["voucher_key"] == "V1"
    assert kinds["third_party"]["status"] == WARNING and kinds["third_party"]["amount"] == 80_000
    assert kinds["outstanding_in"]["bank_date"] == "2027-01-04"
    assert kinds["unbooked_out"]["journal"] == "期后"
    assert m["summary"]["bank_only"] == 3 and m["summary"]["book_only"] == 1
    br = K.continuity(bank)
    K.link_breaks(m["rows"], br)
    v2 = next(r for r in m["rows"] if r["voucher_key"] == "V2")
    assert v2.get("break") and "余额断档相同" in v2["cause"]
    book_close = 1_000_000 + 100_000 - 50_000 + 80_000 + 60_000
    rc = K.reconciliation(m["rows"], K.balance_at(bank, P[1]), book_close)
    assert rc["bank_closing"] == 1_093_000
    assert [x["voucher_key"] for x in rc["items"]["memo"]] == ["V2"]   # not a reconciling item
    assert rc["totals"]["add_bank"] == 60_000 and rc["totals"]["less_book"] == 537_000
    assert rc["difference"] == 0
    res = K.results("100201", m["rows"], m["summary"], rc, br)
    bal = res[0]
    assert bal["field"] == "期末余额" and bal["status"] == FAILED and "账面差错" in bal["cause"]
    assert res[-1]["field"] == "汇总" and res[-1]["status"] == PASSED


def test_timing_only_difference_is_a_warning_and_overdraft_is_flagged():
    bank = [t(1, "2026-12-20", -100, 900, "甲"), t(2, "2027-01-05", 50, 950, "乙")]
    book = [e("V1", "2026-12-20", -100, "甲"), e("V2", "2026-12-31", 50, "乙")]
    m = K.match(bank, book, P)
    rc = K.reconciliation(m["rows"], K.balance_at(bank, P[1]), 950)
    res = K.results("1002", m["rows"], m["summary"], rc, [])
    assert res[0]["status"] == WARNING and "全部为未达账项" in res[0]["cause"]
    agree = K.results("1002", [], {"match": 0, "bank": 0, "book": 0},
                      K.reconciliation([], -5, -5), [])
    assert agree[0]["status"] == WARNING and "透支" in agree[0]["cause"]


def test_book_entry_near_the_statement_end_is_only_a_warning():
    m = K.match([], [e("V1", "2026-12-29", -100)], P, "2026-12-30")
    assert m["rows"][0]["kind"] == "book_only" and m["rows"][0]["status"] == WARNING
    assert "需取得期后流水" in m["rows"][0]["cause"]


def test_entry_booked_to_the_wrong_account():
    a = K.match([t(1, "2026-05-08", 10, 10, "丙")], [e("V1", "2026-05-08", 10, "丙"),
                                                       e("V2", "2026-05-09", 77, "丁")], P)
    b = K.match([t(1, "2026-05-08", 77, 77, "丁", acct="222")], [], P)
    rows = {"100201": a["rows"], "100202": b["rows"]}
    assert K.cross_account(rows, {"100201": "中行", "100202": "建行"}) == 1
    mb = next(r for r in a["rows"] if r["kind"] == "misposted_book")
    mk = b["rows"][0]
    assert mk["kind"] == "misposted_bank" and mk["voucher_key"] == "V2"
    assert "记入中行" in mb["cause"] and "需在两个银行存款明细科目之间重分类" in mb["cause"]
    ra = K.reconciliation(a["rows"], 10, 87)
    rb = K.reconciliation(b["rows"], 77, 0)
    assert ra["difference"] == 0 and rb["difference"] == 0
    assert (ra["totals"]["misposted"], rb["totals"]["misposted"]) == (-77, 77)
    assert K.recon_amount(mb) == -77 and K.recon_amount(mk) == 77


def test_book_entries_take_the_counterparty_from_the_other_line():
    lines = [{"voucher_key": "V1", "voucher_date": "2026-02-01", "account_code": "100201",
              "debit": 500.0, "credit": 0.0, "counterparty": None, "description": "收到货款"},
             {"voucher_key": "V1", "voucher_date": "2026-02-01", "account_code": "1122",
              "debit": 0.0, "credit": 500.0, "counterparty": "甲客户", "description": "收到货款"}]
    out = K.book_entries(lines, {"100201"}, "本期")
    assert len(out) == 1 and out[0]["amount"] == 500 and out[0]["counterparty"] == "甲客户"


# ------------------------------------------------------------------ BF-01..BF-03
def test_fund_flow_prompts():
    ts = [t(1, "2026-02-01", -30_000, 970_000, "张伟"),
          t(2, "2026-02-28", -80_000, 890_000, "李娜", summary="代发工资"),
          t(3, "2026-06-01", 500_000, 1_390_000, "宁波瑞丰商贸有限公司"),
          t(4, "2026-06-03", -500_000, 890_000, "宁波瑞恒供应链有限公司"),
          t(5, "2026-07-01", 200_000, 1_090_000, "深圳某某咨询有限公司"),
          t(6, "2026-07-02", -150_000, 940_000, "国家金库上海市支库"),
          t(7, "2026-08-01", 300_000, 1_240_000, "杭州明拓自动化")]
    known = ["杭州明拓自动化有限公司"]
    out = K.fund_flags(ts, booked={("111", 7)}, known=known)
    by = {f["rule"]: [x for x in out if x["rule"] == f["rule"]] for f in out}
    assert [f["counterparty"] for f in by["BF-01"]] == ["张伟"]         # payroll excepted
    assert by["BF-01"][0]["severity"] == "High"
    assert len(by["BF-02"]) == 1 and "相隔 2 天" in by["BF-02"][0]["message"]
    # BF-03: not the known customer, not the treasury, not the BF-02 pair
    assert [f["counterparty"] for f in by["BF-03"]] == ["深圳某某咨询有限公司"]
    keys = {f["flag_key"] for f in out}
    again = {f["flag_key"] for f in K.fund_flags([dict(x, source_row=x["source_row"] + 100)
                                                   for x in ts], set(), known)}
    assert keys == again                     # keys survive re-export (serial, not row)
