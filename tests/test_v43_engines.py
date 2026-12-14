"""
V4.3 engines on small hand-made inputs: the leading-digit test (Benford's
law) and JE-14, the 数电票 XML reader (tolerance and safety) and the
revenue-vs-output-invoice matching behind X-11.
"""
import io
import math
import random
import zipfile

import pytest

from engines import benford as B
from engines import einvoice_match as M
from engines import journal_checks as jc
from engines.tb_checks import FAILED, PASSED, WARNING
from ingest import einvoice as rd


# ------------------------------------------------------------------ Benford
def _benford_sample(n, seed=1, lo=1, hi=6):
    r = random.Random(seed)
    return [round(10 ** r.uniform(lo, hi), 2) for _ in range(n)]


def test_expected_probabilities_and_leading_digits():
    assert sum(B.expected(d) for d in B.bins(1)) == pytest.approx(1)
    assert sum(B.expected(d) for d in B.bins(2)) == pytest.approx(1)
    assert B.expected(1) == pytest.approx(0.30103, abs=1e-5)
    assert B.leading(49_321.5, 2) == 49 and B.leading(-0.0712e3, 1) == 7
    assert B.leading(9.99, 1) is None                    # under 10 left out
    assert B.magnitude(49_999.99) == 4 and B.magnitude(10) == 1


def test_z_statistic_has_the_continuity_correction():
    # |0.05 - 0.04| - 1/(2*100) = 0.005; sd = sqrt(0.04*0.96/100) = 0.0196
    assert B.z_stat(0.05, 0.04, 100) == pytest.approx(0.005 / math.sqrt(0.04 * 0.96 / 100))
    assert B.z_stat(0.041, 0.04, 100) == pytest.approx(0.001 / math.sqrt(0.04 * 0.96 / 100))


def test_conforming_data_rarely_shows_a_spike_and_noise_mad_matches_simulation():
    res = B.analyse(_benford_sample(3000), 1)
    assert res["conformity"] in ("close", "acceptable") and not res["spikes"]
    # 90 digit pairs: at z >= 3.5 a chance spike in about 4% of conforming populations
    hits = sum(bool(B.analyse(_benford_sample(1000, seed=s), 2)["spikes"]) for s in range(100))
    assert hits <= 8
    assert sum(bool(B.analyse(_benford_sample(1000, seed=s), 2, {"z_limit": 3.0})["spikes"])
               for s in range(100)) > hits
    # the noise-only MAD formula against a simulation
    sims = [B.analyse(_benford_sample(1000, seed=s), 2)["mad"] for s in range(60)]
    assert sum(sims) / len(sims) == pytest.approx(B.noise_mad(1000, 2), rel=0.08)
    # at a thousand amounts noise alone is beyond Nigrini's first-two-digits bound
    assert B.noise_mad(1000, 2) > 0.0022


def test_planted_amounts_under_a_limit_are_a_spike_in_their_band():
    amts = _benford_sample(1200, lo=1, hi=4) + [49_100 + 40 * i for i in range(20)]
    res = B.analyse(amts, 2)
    assert res["spikes"] and res["spikes"][0]["digit"] == 49
    bands = B.spike_bands(amts, 49, 5)
    assert bands[0]["low"] == 49_000 and bands[0]["high"] == 50_000
    assert bands[0]["count"] >= 20 and bands[0]["expected"] < 2


def test_too_few_amounts_give_no_conformity_and_no_spikes():
    res = B.analyse([49_500.0] * 50 + [120.0] * 30, 2)
    assert res["n"] == 80 and res["conformity"] == "insufficient"
    assert res["spikes"] == [] and res["mad"] is not None


def test_mad_ranges():
    assert B.conformity(0.005, 1) == "close" and B.conformity(0.013, 1) == "marginal"
    assert B.conformity(0.0019, 2) == "marginal" and B.conformity(0.003, 2) == "nonconformity"


def _ln(vk, date, code, d=0.0, c=0.0, row=1, **kw):
    return {"voucher_key": vk, "voucher_date": date, "account_code": code, "debit": d,
            "credit": c, "source_row": row, "line_no": 1, "account_name": "销售费用", **kw}


def test_je14_flags_the_band_not_every_line_with_the_digits():
    amts = _benford_sample(1100, seed=3, lo=1, hi=4)
    lines = [_ln(f"2026-03 记-{i}", "2026-03-31", "6601", a, row=i)
             for i, a in enumerate(amts, 1)]
    planted = [_ln("2026-06 记-1", "2026-06-30", "6601", 49_200 + 30 * i, row=5000 + i,
                   description=f"报销业务招待费 {i}") for i in range(18)]
    out = jc.je_flags(lines + planted, "2026-12-31", {"threshold": 1e9})
    f14 = [f for f in out["flags"] if f["rule"] == "JE-14"]
    assert {f["source_row"] for f in f14} == {x["source_row"] for x in planted}
    assert "前两位为 49" in f14[0]["message"] and "49,000 至 49,999.99" in f14[0]["message"]
    assert f14[0]["severity"] == "Medium" and "JE-14" not in out["not_run"]


def test_je14_not_run_when_no_account_has_enough_lines():
    lines = [_ln(f"2026-03 记-{i}", "2026-03-31", "6601", 49_500, row=i) for i in range(1, 40)]
    out = jc.je_flags(lines, "2026-12-31")
    assert not [f for f in out["flags"] if f["rule"] == "JE-14"]
    assert "1,000 行" in out["not_run"]["JE-14"] and "39 行" in out["not_run"]["JE-14"]


# ------------------------------------------------------------------ 数电票 XML
def _xml(number="26312000000000000001", ex="1000.00", tax="130.00", inc="1130.00",
         buyer="甲公司", ns=False, extra="", items=True):
    x = ' xmlns="http://example.invalid/einv"' if ns else ""
    it = (f"<IssuItemInformation><ItemName>*设备*分拣机</ItemName><Quantity>2</Quantity>"
          f"<UnPrice>500</UnPrice><Amount>{ex}</Amount><TaxRate>13%</TaxRate>"
          f"<ComTaxAm>{tax}</ComTaxAm></IssuItemInformation>") if items else ""
    return (f'<?xml version="1.0" encoding="UTF-8"?><EInvoice{x}><Header><EIid>{number}</EIid>'
            f"</Header><EInvoiceData><SellerInformation><SellerIdNum>91310000TEST00001X"
            f"</SellerIdNum><SellerName>华辰销售有限公司</SellerName></SellerInformation>"
            f"<BuyerInformation><BuyerIdNum>91320000test00002y</BuyerIdNum><BuyerName>{buyer}"
            f"</BuyerName></BuyerInformation><BasicInformation><TotalAmWithoutTax>{ex}"
            f"</TotalAmWithoutTax><TotalTaxAm>{tax}</TotalTaxAm><TotalTax-includedAmount>{inc}"
            f"</TotalTax-includedAmount></BasicInformation>{it}{extra}</EInvoiceData>"
            f"<TaxSupervisionInfo><InvoiceNumber>{number}</InvoiceNumber>"
            f"<IssueTime>2026-03-06 10:21:33</IssueTime></TaxSupervisionInfo></EInvoice>"
            ).encode("utf-8")


def test_reads_an_invoice_by_element_name_with_or_without_namespace():
    for ns in (False, True):
        inv = rd.parse_xml(_xml(ns=ns))
        assert inv["invoice_number"] == "26312000000000000001"
        assert inv["issue_date"] == "2026-03-06"
        assert (inv["amount_ex_tax"], inv["tax"], inv["amount_inc_tax"]) == (1000, 130, 1130)
        assert inv["buyer_tax_id"] == "91320000TEST00002Y"            # normalised
        assert inv["items"][0]["rate"] == pytest.approx(0.13) and inv["issues"] == []
        assert inv["is_red"] == 0


def test_inconsistent_totals_are_reported_not_corrected():
    inv = rd.parse_xml(_xml(inc="1200.00"))
    assert inv["amount_inc_tax"] == 1200 and any("≠ 价税合计" in i for i in inv["issues"])
    inv = rd.parse_xml(_xml(ex="-1000.00", tax="-130.00", inc="-1130.00",
                            extra="<OriginalInvoiceNumber>2631 2000000000000009"
                                  "</OriginalInvoiceNumber>"))
    assert inv["is_red"] == 1 and inv["original_number"] == "26312000000000000009"


def test_not_an_invoice_is_refused_with_a_reason():
    with pytest.raises(ValueError, match="发票号码"):
        rd.parse_xml(b"<root><a>1</a></root>")
    with pytest.raises(ValueError, match="有效的 XML"):
        rd.parse_xml(b"<EInvoice><unclosed></EInvoice>")


def test_entity_declarations_are_refused():
    bomb = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
            b'<!ENTITY lol2 "&lol;&lol;&lol;&lol;">]><EInvoice><EIid>&lol2;</EIid></EInvoice>')
    with pytest.raises(ValueError, match="DOCTYPE"):
        rd.parse_xml(bomb)
    xxe = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>'
           b"<EInvoice><EIid>&e;</EIid></EInvoice>")
    with pytest.raises(ValueError, match="DOCTYPE"):
        rd.parse_xml(xxe)
    with pytest.raises(ValueError, match="MB"):
        rd.parse_xml(b" " * (rd.MAX_XML + 1))


def _zip(members):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in members:
            z.writestr(name, data)
    return out.getvalue()


def test_zip_reads_xml_and_lists_what_it_skips():
    z = _zip([("a/1.xml", _xml("1")), ("a/1.pdf", b"%PDF"), ("a/1.ofd", b"x"),
              ("__MACOSX/a/._1.xml", b"x"), ("a/bad.xml", b"<x/>"), ("说明.txt", b"x")])
    b = rd.read_bundle(z, "invoices.zip")
    assert [i["invoice_number"] for i in b["invoices"]] == ["1"]
    why = {s["member"]: s["reason"] for s in b["skipped"]}
    assert set(why) == {"a/1.pdf", "a/1.ofd", "a/bad.xml", "说明.txt"}
    assert "版式文件" in why["a/1.pdf"] and "发票号码" in why["a/bad.xml"]
    with pytest.raises(ValueError, match="ZIP"):
        rd.read_bundle(b"not a zip", "x.zip")
    with pytest.raises(ValueError, match="XML"):
        rd.read_bundle(b"%PDF", "x.pdf")


def test_zip_member_limits(monkeypatch):
    monkeypatch.setattr(rd, "MAX_MEMBERS", 2)
    with pytest.raises(ValueError, match="分批"):
        rd.read_bundle(_zip([(f"{i}.xml", _xml(str(i))) for i in range(3)]), "x.zip")
    monkeypatch.setattr(rd, "MAX_MEMBERS", 5000)
    monkeypatch.setattr(rd, "MAX_XML", 100)
    b = rd.read_bundle(_zip([("big.xml", _xml())]), "x.zip")
    assert not b["invoices"] and "过大" in b["skipped"][0]["reason"]


# ------------------------------------------------------------------ X-11 matching
def _v(key, date, amount, cust, text="", in_period=1, journal="本期"):
    return {"voucher_key": key, "voucher_date": date, "amount": amount, "customer": cust,
            "description": text, "source_row": 1, "text": text, "in_period": in_period,
            "journal": journal}


def _i(num, date, ex, buyer, red=0, orig=None):
    return {"invoice_number": num, "issue_date": date, "amount_ex_tax": ex,
            "tax": round(ex * 0.13, 2), "amount_inc_tax": round(ex * 1.13, 2),
            "buyer_name": buyer, "buyer_tax_id": None, "is_red": red, "original_number": orig}


def _kinds(res):
    return {(r["voucher_key"], r["invoice_numbers"]): r["kind"] for r in res["rows"]}


def test_matching_rules_and_their_basis():
    vs = [_v("V1", "2026-03-06", 1000, "甲公司", text="发票号 N9"),
          _v("V2", "2026-03-10", 2000, "乙公司"),
          _v("V3", "2026-04-10", 3000, "丙公司"),
          _v("V4", "2026-05-10", 4000, "丁设备有限公司"),
          _v("V5", "2026-06-10", 5000, "戊公司"),
          _v("V6", "2026-07-10", 6000, "己公司")]
    invs = [_i("N9", "2026-03-20", 1000, "甲公司"),           # quoted in V1
            _i("N2", "2026-03-11", 2000, "乙公司有限公司"),      # same party, same amount
            _i("N3a", "2026-04-10", 1800, "丙公司"), _i("N3b", "2026-04-25", 1200, "丙公司"),
            _i("N4", "2026-05-12", 4000, "丁贸易有限公司"),      # other buyer
            _i("N5", "2026-06-12", 4900, "戊公司"),              # amount differs
            _i("N8", "2026-08-01", 800, "庚公司")]               # no revenue
    res = M.match(vs, invs, "2026-01-01", "2026-12-31")
    k = _kinds(res)
    assert k[("V1", "N9")] == "match" and k[("V2", "N2")] == "match"
    assert k[("V3", "N3a、N3b")] == "split" and k[("V4", "N4")] == "buyer"
    assert k[("V5", "N5")] == "amount" and k[("V6", None)] == "no_invoice"
    assert k[(None, "N8")] == "no_revenue"
    basis = {r["voucher_key"]: r["basis"] for r in res["rows"]}
    assert "发票号码" in basis["V1"] and "2–3 张" in basis["V3"]
    row5 = next(r for r in res["rows"] if r["voucher_key"] == "V5")
    assert row5["difference"] == 100 and row5["status"] == FAILED
    assert res["summary"]["vouchers"] == 6 and res["summary"]["invoices"] == 7


def test_red_letter_invoice_with_and_without_the_revenue_reversed():
    invs = [_i("B1", "2026-09-04", 1500, "甲公司"), _i("R1", "2026-10-15", -1500, "甲公司", 1, "B1")]
    res = M.match([_v("V1", "2026-09-04", 1500, "甲公司")], invs, "2026-01-01", "2026-12-31")
    assert _kinds(res)[("V1", "B1")] == "red"
    res = M.match([_v("V1", "2026-09-04", 1500, "甲公司"),
                   _v("V2", "2026-10-15", -1500, "甲公司")], invs, "2026-01-01", "2026-12-31")
    k = _kinds(res)
    assert k[("V1", "B1")] == "match" and k[("V2", "R1")] == "match"
    # a red invoice that does not name the blue one is set against it by buyer and amount
    invs[1]["original_number"] = None
    res = M.match([_v("V1", "2026-09-04", 1500, "甲公司")], invs, "2026-01-01", "2026-12-31")
    assert _kinds(res)[("V1", "B1")] == "red"


def test_cut_off_across_the_period_end_and_subsequent_revenue():
    vs = [_v("V1", "2026-12-30", 1000, "甲公司"),
          _v("S1", "2027-01-12", 2000, "乙公司", in_period=0, journal="期后"),
          _v("S2", "2027-01-20", 3000, "丙公司", in_period=0, journal="期后")]
    invs = [_i("N1", "2027-01-05", 1000, "甲公司"), _i("N2", "2026-12-30", 2000, "乙公司"),
            _i("N3", "2027-01-20", 3000, "丙公司")]
    res = M.match(vs, invs, "2026-01-01", "2026-12-31")
    k = _kinds(res)
    assert k[("V1", "N1")] == "cutoff" and k[("S1", "N2")] == "cutoff"
    assert ("S2", "N3") not in k                   # both after the period: not reported


def test_hint_for_an_invoice_without_revenue_and_reversal_without_red_invoice():
    other = [{"voucher_key": "2026-11 记-3", "voucher_date": "2026-11-02", "account_code": "2203",
              "account_name": "预收账款", "counterparty": "甲公司", "debit": 0, "credit": 1130.0}]
    res = M.match([_v("V9", "2026-11-20", -500, "乙公司")], [_i("N1", "2026-11-03", 1000, "甲公司")],
                  "2026-01-01", "2026-12-31", other)
    no_rev = next(r for r in res["rows"] if r["kind"] == "no_revenue")
    assert "预收账款" in no_rev["cause"] and "2026-11 记-3" in no_rev["cause"]
    assert any(r["kind"] == "reversal" and r["status"] == WARNING for r in res["rows"])


def test_results_keep_exceptions_and_one_summary_row():
    res = M.match([_v("V1", "2026-03-06", 1000, "甲公司"), _v("V2", "2026-03-07", 50, "乙公司")],
                  [_i("N1", "2026-03-06", 1000, "甲公司")], "2026-01-01", "2026-12-31")
    out = M.results(res["rows"], res["summary"])
    assert [r["status"] for r in out] == [WARNING, PASSED]
    assert out[0]["account_code"] == "V2" and out[0]["check_id"] == "X-11"
    assert "1 笔收入凭证与发票一致" in out[1]["cause"]


def test_revenue_vouchers_from_journal_lines():
    lines = [{"voucher_key": "V1", "voucher_date": "2026-03-06", "account_code": "1122",
              "debit": 1130, "credit": 0, "counterparty": "甲公司", "fs_line": "应收账款",
              "description": "销售", "source_row": 5, "in_period": 1, "source_doc": "N7"},
             {"voucher_key": "V1", "voucher_date": "2026-03-06", "account_code": "6001",
              "debit": 0, "credit": 1000, "counterparty": None, "fs_line": "营业收入",
              "description": "销售", "source_row": 6, "in_period": 1},
             {"voucher_key": "V1", "voucher_date": "2026-03-06", "account_code": "2221",
              "debit": 0, "credit": 130, "counterparty": None, "fs_line": "应交税费",
              "description": "销项税", "source_row": 7, "in_period": 1},
             {"voucher_key": "V2", "voucher_date": "2026-03-07", "account_code": "1002",
              "debit": 10, "credit": 0, "fs_line": "货币资金", "source_row": 8, "in_period": 1}]
    vs = M.revenue_vouchers(lines, ["营业收入"], "本期")
    assert len(vs) == 1 and vs[0]["amount"] == 1000 and vs[0]["customer"] == "甲公司"
    assert vs[0]["source_row"] == 6 and "N7" in vs[0]["text"]


def test_party_names_compare_without_company_suffixes():
    assert M.same_party("南京恒岳设备有限公司", "南京恒岳设备")
    assert M.same_party("华辰（上海）有限公司", "华辰(上海)有限公司")
    assert not M.same_party("南京恒岳设备有限公司", "南京恒岳贸易有限公司")
    assert not M.same_party(None, "甲公司")
