"""V6.1: values made to break a sum, to hide a number or a name, or to keep the computer busy."""
import datetime as dt
import io
import math
import random
import sqlite3
import time

import pandas as pd
import pytest
from openpyxl import Workbook

import db
import intake
import security
from engines import bank_checks as B
from engines import coa_mapping, cross_checks, einvoice_match, exposure, people
from engines import journal_checks as J
from engines import sensitive_scan as S
from ingest import einvoice, journal
from ingest.amounts import AmountError, norm_text, parse_amount

def parse_text(t):
    with pytest.raises(AmountError):
        parse_amount(t + "x")


HUGE = ["9" * 400, "1" + "0" * 18, 1e18, -1e18, 10 ** 30, math.inf, -math.inf]
DIGITS = "0123456789"


def _done(limit: float, f, *a, **kw):
    """What it gives, within so many seconds of work: other programs do not count."""
    t = time.process_time()
    out = f(*a, **kw)
    assert time.process_time() - t < limit
    return out


# ----------------------------------------------------------------- amounts and dates
@pytest.mark.parametrize("v", [*HUGE, "1E999", "nan", "inf", True, "abc"])
def test_no_amount(v):
    with pytest.raises(AmountError):
        parse_amount(v)


def test_large_amounts_are_still_read():
    assert parse_amount("999,999,999,999,999.99") == 999_999_999_999_999.99
    assert parse_amount(-9e17) == -9e17 and parse_amount(math.nan) is None


@pytest.mark.parametrize("v, day", [
    ("2026-05-01", "2026-05-01"), ("2026/5/1", "2026-05-01"), ("2026年5月1日", "2026-05-01"),
    ("20260501", "2026-05-01"), (20260501, "2026-05-01"), (46143, "2026-05-01"),
    (dt.date(2026, 5, 1), "2026-05-01"), (dt.datetime(2026, 5, 1, 13, 5), "2026-05-01"),
    ("2026-05-01T13:05:00", "2026-05-01"), ("1980-01-01", "1980-01-01"),
    ("2100-12-31", "2100-12-31"), ("1979-12-31", None), ("2101-01-01", None), ("9999-12-31", None),
    ("0001-01-01", None), (dt.date(9999, 12, 31), None), ("2026-02-30", None), ("20261301", None),
    ("", None), (None, None), ("五月", None)])
def test_a_day_that_somebody_keeps_books_of(v, day):
    assert journal._date(v) == day
    if isinstance(v, str):
        assert einvoice._date(v) == day


def test_a_ledger_with_impossible_lines_can_be_used():
    rows = [["日期", "凭证字", "凭证号", "摘要", "科目编码", "借方金额", "贷方金额", "附件数"],
            ["2026-05-01", "记", 1, "a", "1002", 100, 0, 2],
            ["2026-05-01", "记", 1, "a", "6001", 0, 100, "1E999"],
            ["9999-12-31", "记", 2, "b", "1002", 100, 0, 1],
            ["2026-05-02", "记", 3, "c", "1002", "9" * 400, 0, 1],
            ["2026-05-03", "记", "9" * 16, "d", "1002", 5, 0, 10 ** 12]]
    m = dict(zip(("voucher_date", "voucher_type", "voucher_no", "description", "account_code",
                  "debit", "credit", "attachments"), range(8)))
    r = journal.standardise(rows, 0, m, "元", ("2026-01-01", "2026-12-31"))
    assert [i["source_row"] for i in r["issues"]] == [4, 5]
    assert r["stats"]["debit"] == 105 and r["stats"]["credit"] == 100
    assert [(x["voucher_no"], x["attachments"]) for x in r["lines"]] == [(1, 2), (1, None),
                                                                        (None, None)]
    assert journal._voucher("", "记-" + "9" * 15)[2] == 10 ** 15 - 1
    J.voucher_checks(r["lines"], r["issues"])


BILL = ("<Invoice><EIid>26{n}</EIid><IssueTime>{day}</IssueTime><SellerName>{name}</SellerName>"
        "<TotalAmWithoutTax>{ex}</TotalAmWithoutTax><TotalTaxAm>{tax}</TotalTaxAm>"
        "<TotalTax-includedAmount>{inc}</TotalTax-includedAmount></Invoice>")


def _bill(**kw) -> dict:
    return einvoice.parse_xml(BILL.format(**{
        "n": 1, "day": "2026-05-01", "name": "甲", "ex": 100, "tax": 13, "inc": 113} | kw).encode())


@pytest.mark.parametrize("odd", ["1E999", "nan", "-inf", "9" * 400, "12a"])
def test_an_invoice_with_an_impossible_amount(odd):
    b = _bill(ex=odd)
    assert b["amount_ex_tax"] == 100 and b["amount_inc_tax"] == 113      # from the other two
    assert b["issues"][0] == f"“{odd[:30]}”不是合理的金额，没有读取"
    with pytest.raises(ValueError, match="未找到金额合计"):
        _bill(ex=odd, tax=odd, inc=odd)
    assert _bill()["issues"] == []
    assert _bill(ex="1,234.50", inc="1,247.5")["amount_ex_tax"] == 1234.5


def test_what_nobody_sees_in_an_invoice():
    b = _bill(name="华辰\u200b科技\ufeff", day="9999-12-31")
    assert b["seller_name"] == "华辰科技" and b["issue_date"] is None
    assert b["issues"] == ["未找到开票日期"]


# ----------------------------------------------------------------- J-02
def test_missing_numbers_against_a_list_of_all():
    rnd = random.Random(2)
    for _ in range(2000):
        nums = {rnd.randint(-2, 40) for _ in range(rnd.randint(1, 30))}
        have = {n for n in nums if n > 0}
        want = sorted(set(range(1, max(have, default=0) + 1)) - have)
        assert J.missing_numbers(nums) == (1, len(want), want[:10])
        shift = {n + 5_100_000_000 for n in nums}        # a series that runs on, as in SAP
        lo, hi = min(shift), max(shift)
        want = sorted(set(range(lo, hi + 1)) - shift)
        assert J.missing_numbers(shift) == (lo, len(want), want[:10])


def test_one_number_of_ten_digits():
    start, n, first = _done(1, J.missing_numbers, {1, 2, 9_999_999_999})
    assert (start, n, first) == (1, 9_999_999_996, [*range(3, 13)])
    many = set(range(1, 400_001)) - {7, 399_999}
    assert _done(3, J.missing_numbers, many) == (1, 2, [7, 399_999])


def _vouchers(*nums):
    return [{"voucher_key": f"2026-05 记-{n}", "period": "2026-05", "voucher_type": "记",
             "voucher_no": n, "debit": 1.0, "credit": 1.0, "account_code": "1002",
             "source_row": 1, "voucher_date": "2026-05-01"} for n in nums]


@pytest.mark.parametrize("nums, status, method, cause", [
    ((1, 2, 3), "Passed", "编号从 1 起连续", None),
    ((1, 2, 5), "Warning", "编号从 1 起连续", "2026-05 缺少 2 张：记-3、记-4"),
    ((100_012, 100_013), "Passed", "编号连续", None),
    ((100_012, 100_014), "Warning", "编号从 100012 起连续", "2026-05 缺少 1 张：记-100013"),
    ((1, 20), "Warning", "编号从 1 起连续",
     "2026-05 缺少 18 张：" + "、".join(f"记-{n}" for n in range(2, 12)) + "…")])
def test_the_check_of_voucher_numbers(nums, status, method, cause):
    r = next(x for x in J.voucher_checks(_vouchers(*nums)) if x["check_id"] == "J-02")
    assert r["status"] == status and r["method"].endswith(method) and r["cause"] == cause


# ----------------------------------------------------------------- numbers a person can read
def _luhn(start: str) -> str:
    return next(start + d for d in DIGITS if S.luhn(start + d))


CARD = _luhn("622202123456789012")                         # all made up; the check digits fit
IDNO = next(x for d in DIGITS + "X" if S.valid_cn_id(x := "11010119900307123" + d))
PHONE = "13800138000"


def _four(sep):
    return lambda s: sep.join(s[i:i + 4] for i in range(0, len(s), 4))


def _in(other):
    return lambda s: s.translate(str.maketrans(DIGITS, other))


WAYS = {"as it is": str, "full width": _in("０１２３４５６７８９"), "arabic": _in("٠١٢٣٤٥٦٧٨٩"),
        "bold": _in("".join(chr(0x1D7CE + i) for i in range(10))), "zero width": "\u200b".join,
        "soft hyphen": lambda s: f"{s[:6]}\u00ad{s[6:]}",
        "direction": lambda s: f"{s[:6]}\u200e{s[6:]}", "blanks": _four(" "),
        "hyphens": _four("-"), "dots": _four("."), "wide": _four("\u3000"),
        "no break": _four("\u00a0"), "one by one": " ".join, "slashes": _four("/")}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("number, kind", [(CARD, "bank_card"), (IDNO, "cn_id"), (PHONE, "mobile")])
def test_a_number_is_found_as_a_person_reads_it(way, number, kind):
    text = f"付王某 {WAYS[way](number)} 差旅费"
    assert (kind, number) in S.identifiers(text, None, True), text


@pytest.mark.parametrize("text", [
    "138 0013 8000", "138-0013-8000", "1380 013 8000", "138 00138000", "138 001 38000"])
def test_a_telephone_number_in_groups(text):
    assert S.detect(f"电话 {text}", None, True) == {"mobile"}


@pytest.mark.parametrize("text", [
    "付 1,380.01 和 38,000.00 元", "付 1380013 8000 元", "付 138 件 0013800 0 箱", "付 13800 138000 元",
    "2026-05-01 2026-05-31 对账", "合同 HT-2026-001-0013", "4 4 4", "9.9.9", "付 1380.01 38000.05",
    "6222 0212 3456 7890", "1234567890123456789012345", "税号 9111 0101", "2026.12.31 18:00:00",
    "单价 138.00138000 元", f"{CARD[:6]}.{CARD[6:]}"])        # an amount with many decimals
def test_what_is_no_number_of_a_person(text):
    assert not S.detect(text, None, True), S.identifiers(text, None, True)


@pytest.mark.parametrize("way", WAYS)
def test_a_found_file_is_searched_in_the_same_way(way):
    """engines/exposure.py has a first quick look of its own at each cell."""
    found = exposure.concerns([[["账号", "金额"], [WAYS[way](CARD), 5]]])["numbers"]
    assert found.get("bank_card") == {CARD}, found


@pytest.mark.parametrize("text, seen", [
    ("华\u200b辰 \u3000 科技", "华辰 科技"), ("\ufeff现金", "现金"), (None, "")])
def test_a_name_as_it_is_stored(text, seen):
    assert norm_text(text) == seen


def test_a_column_is_sampled_up_to_a_size(monkeypatch):
    """Some long texts in the database do not keep the list of sensitive data busy for hours."""
    seen = []
    monkeypatch.setattr(security, "LETTERS", 100)
    monkeypatch.setattr(S, "classify_column", lambda column, vals, n: seen.append(vals)
                        or {"types": {}})
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE t (a TEXT, b TEXT, c TEXT)")
    con.executemany("INSERT INTO t VALUES (?,?,?)",
                    [(f"{i:030}", f"{i}" * 200, f"{i}") for i in range(1, 10)])
    security.scan_db(con)
    con.close()
    assert [(len(v), sum(map(len, v))) for v in seen] == [(3, 90), (1, 100), (9, 9)]


def test_amounts_side_by_side_are_no_numbers_of_people():
    """Two sums of money in one text have as many digits as a telephone number."""
    rnd = random.Random(8)
    a, b = ([rnd.randint(1, 99_999_999) for _ in range(20_000)] for _ in range(2))
    for how in ("付 {:,.2f} 元、{:,.2f} 元", "付 {:.2f} {:.2f}", "付 {:.2f}/{:.2f} 元"):
        assert not any(S.detect(how.format(x / 100, y / 100), None, True) for x, y in zip(a, b))
    assert not any(S.detect(f"付 {x % 100_000} {y % 1_000_000} 元", None, True)
                   for x, y in zip(a, b))


@pytest.mark.parametrize("piece", ["1 ", "138 ", "a@", "a@b.", "1-", "1.", "@", "张", "张·", "付王某",
                                   "9", "(", "费"])
def test_the_longest_text_of_a_cell_takes_a_moment(piece):
    t = (piece * 32_767)[:32_767]                        # Excel has no longer ones
    for f in (S.identifiers, lambda t: S.identifiers(t, None, True), lambda t: people.named_in([t]),
              coa_mapping.norm_name, einvoice_match.norm_name, cross_checks.norm,
              exposure._MAYBE.search, parse_text):
        _done(3, f, t)


# ----------------------------------------------------------------- names
SEEN = "华辰科技有限公司"


@pytest.mark.parametrize("odd", ["华辰\u200b科技有限公司", "\ufeff华辰科技有限公司", "华辰科\u00ad技有限公司",
                                 "华辰科技\u2060有限公司\u200e"])
def test_a_name_that_only_looks_the_same(odd, tmp_path):
    assert odd != SEEN and einvoice_match.norm_name(odd) == einvoice_match.norm_name(SEEN) == "华辰科技"
    assert B.same_party(odd, SEEN) and einvoice_match.same_party(odd, SEEN)
    assert cross_checks.norm(odd) == SEEN
    path = str(tmp_path / "a.db")
    db.init_db(path)
    c = db.connect(path)
    eid = c.execute("INSERT INTO engagements (group_name) VALUES ('x')").lastrowid
    intake.add_entity(c, eid, odd, "test")
    with pytest.raises(ValueError):                      # it is there already
        intake.add_entity(c, eid, SEEN, "test")
    assert c.execute("SELECT entity_name FROM legal_entities").fetchall()[0][0] == SEEN
    c.close()


# ----------------------------------------------------------------- the bank, against the plain rule
NAMES = ["甲公司", "甲有限公司", "甲集团公司", "乙贸易有限公司", "乙贸易", "乙贸有限公司", "丙科技股份有限公司",
         "丙科技", "丙科枝", "上海丁物流有限公司", "上海丁物流", "张三", None, "", "工商银行上海分行",
         "己庚辛壬癸", "己庚辛壬", "ABC Trading Ltd", "ABC Trading", " 甲 公司 "]
YEAR = ("2026-01-01", "2026-12-31")


def _day(rnd, a, b):
    return (dt.date(2026, 1, 1) + dt.timedelta(days=rnd.randint(a, b))).isoformat()


def _random_accounts(rnd):
    lo, hi = rnd.choice([0, 300, 340]), rnd.choice([365, 380, 420])
    amounts = rnd.sample([100, 60000, 60000.01, 59999.99, 120000, 0.01, 250000.5, 0], 3)
    for acct in ("111", "222")[:rnd.randint(1, 2)]:
        bank = []
        for i in range(rnd.randint(0, 30)):
            a, into = rnd.choice(amounts), rnd.random() < .5
            bank.append({"account_number": acct, "date": _day(rnd, lo, hi), "source_row": i + 2,
                         "txn_id": i + 1, "inflow": a if into else 0, "outflow": 0 if into else a,
                         "counterparty": rnd.choice(NAMES), "summary": "货款", "balance": None})
        bank.sort(key=lambda t: t["date"])
        for i, t in enumerate(bank):
            t["seq"] = i
        yield acct, bank, [{"voucher_key": f"记-{i}", "date": _day(rnd, lo, hi), "source_row": i,
                            "amount": rnd.choice([1, -1]) * rnd.choice(amounts), "journal": "j",
                            "counterparty": rnd.choice(NAMES), "description": "x"}
                           for i in range(rnd.randint(0, 30))]


def _apart(a, b):
    return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days)


def _plain_match(bank, book, p):
    """Of all entries of the same amount in the window: the same party first, then the nearest,
    then the first."""
    pairs = {}
    for b in bank:
        best = min(((not B.same_party(b["counterparty"], e["counterparty"]), n, i)
                    for i, e in enumerate(book) if i not in pairs.values()
                    and round(e["amount"] * 100) == round(B.amount(b) * 100)
                    and (n := _apart(b["date"], e["date"])) <= p[
                        "cross_days" if (b["date"] <= YEAR[1]) != (e["date"] <= YEAR[1])
                        else "window_days"]), default=None)
        if best:
            pairs[b["txn_id"]] = best[2]
    return pairs


def _plain_cross(rows, days):
    taken, out = set(), []
    for a, mine in rows.items():
        for r in (r for r in mine if r["kind"] == "book_only"):
            best = min(((_apart(x["date"], r["date"]), n, k) for n, b in enumerate(rows) if b != a
                        for k, x in enumerate(rows[b]) if x["kind"] == "bank_only"
                        and (n, k) not in taken and abs(x["amount"] - r["amount"]) <= B.TOL
                        and _apart(x["date"], r["date"]) <= days), default=None)
            if best:
                taken.add(best[1:])
                out.append((a, r["book_row"], [*rows.values()][best[1]][best[2]]["bank_row"]))
    return out


def _plain_quick(bank, p):
    used, out = set(), []
    for i, a in enumerate(bank):
        for j in range(i + 1, len(bank)):
            if i not in used and j not in used and abs(B.amount(a)) >= p["quick_min"] \
                    and _apart(a["date"], bank[j]["date"]) <= p["quick_days"] \
                    and abs(B.amount(a) + B.amount(bank[j])) <= B.TOL:
                used |= {i, j}
                out.append((a["source_row"], bank[j]["source_row"]))
    return out


def test_the_bank_is_matched_as_the_rule_says():
    rnd, n = random.Random(61), [0, 0, 0, 0]
    for _ in range(250):
        rows = {}
        p = {**B.DEFAULTS, "window_days": rnd.choice([0, 5]), "quick_days": rnd.choice([0, 7]),
             "unknown_min": 0}
        for acct, bank, book in _random_accounts(rnd):
            got, want = B.match(bank, book, YEAR, params=p), _plain_match(bank, book, p)
            assert got["matched"] == {(acct, i) for i in want}
            shown = {r["txn_id"]: r["book_row"] for r in got["rows"]
                     if r["txn_id"] and r["voucher_key"]}
            assert shown.items() <= want.items()
            assert all(book[want[i]]["date"] > YEAR[1] for i in want.keys() - shown.keys())
            rows[acct] = got["rows"]
            known = [x for x in rnd.sample(NAMES, 5) if x]
            flags = B.fund_flags(bank, got["matched"], known, p)
            quick = [f for f in flags if f["rule"] == "BF-02"]
            pairs = _plain_quick(bank, p)
            assert [f["source_row"] for f in quick] == [j for _i, j in pairs]
            told = {f["source_row"] for f in flags if f["rule"] == "BF-01"} | {
                x for pair in pairs for x in pair}
            assert [f["source_row"] for f in flags if f["rule"] == "BF-03"] == [
                t["source_row"] for t in bank if t["counterparty"] and t["source_row"] not in told
                and not B._INSTITUTION.search(t["counterparty"])
                and not B.is_individual(t["counterparty"])
                and not any(B.same_party(t["counterparty"], k) for k in known)]
            n[0] += len(want)
            n[1] += len(pairs)
            n[2] += sum(f["rule"] == "BF-03" for f in flags)
        want = _plain_cross(rows, 5)
        assert B.cross_account(rows) == len(want)
        assert [(a, r["book_row"], r["bank_row"]) for a, mine in rows.items() for r in mine
                if r["kind"] == "misposted_book"] == want
        n[3] += len(want)
    assert all(x > 60 for x in n), n


def _fees(n: int):
    """One amount from n payers, as with school fees; the ledger spells every second one short."""
    bank = [{"account_number": "1", "date": f"2026-05-{i % 28 + 1:02}", "source_row": i, "seq": i,
             "txn_id": i + 1, "inflow": 300.0, "outflow": 0, "summary": "学费", "balance": None,
             "counterparty": f"客户{i:05}贸易有限公司"} for i in range(n)]
    book = [{"voucher_key": f"记-{i}", "date": f"2026-05-{i % 28 + 1:02}", "amount": 300.0,
             "counterparty": f"客户{i:05}贸易" + "有限公司" * (i % 2), "journal": "j",
             "description": "x", "source_row": i} for i in range(n)]
    return bank, book


def test_thousands_of_equal_amounts():
    bank, book = _fees(12_000)                           # 144 million pairs, not done in minutes
    got = _done(10, B.match, bank, book, YEAR)
    assert got["summary"]["match"] == 12_000 and all(
        r["txn_id"] == r["book_row"] + 1 for r in got["rows"])
    _done(10, B.fund_flags, bank, got["matched"], [e["counterparty"] for e in book],
          {"quick_min": 0})


def test_from_so_many_payers_on_a_name_has_to_fit(monkeypatch):
    bank, book = _fees(3)
    for e in book:
        e["counterparty"] = e["counterparty"].replace("客户", "客尸")       # one letter misspelt
    assert B.match(bank, book, YEAR)["summary"]["match"] == 3
    crowd = B._Crowd(book, [0, 1, 2], 85)
    assert crowd._like("客户00001贸易") == {"客尸00001贸易"}
    monkeypatch.setattr(B, "MOST_NAMES", 2)
    assert crowd._like("客户00001贸易") == set()
    assert crowd._like("客尸00001") == {"客尸00001贸易"} and crowd._like("上海客尸00001贸易") == {
        "客尸00001贸易"}


def test_a_statement_that_goes_back_and_forth():
    """The end of the window for each row, found in one pass; and by looking."""
    rnd = random.Random(5)
    for _ in range(300):
        dates = [_day(rnd, 0, 12) for _ in range(rnd.randint(0, 14))]
        days = rnd.randint(0, 4)
        assert B._reach(dates, days) == [next(
            (j for j in range(i + 1, len(dates)) if (dt.date.fromisoformat(dates[j])
                                                     - dt.date.fromisoformat(a)).days > days),
            len(dates)) for i, a in enumerate(dates)]
    _done(4, B._reach, ["2026-05-01"] * 100_000, 7)


# ----------------------------------------------------------------- the log of another system
def _book(rows) -> bytes:
    wb, out = Workbook(), io.BytesIO()
    for r in rows:
        wb.active.append(r)
    wb.save(out)
    return out.getvalue()


HEAD = ["时间", "用户", "操作", "行数", "单次上限"]


def test_a_log_with_impossible_values():
    df = pd.DataFrame([["2026-05-01 10:00:00", "a", "导出", "1E999", "20,000"],
                       ["9999-12-31 10:00:00", "b", "登录", "1", ""],
                       ["0001-01-01 10:00:00", "b", "登录", "1", ""],
                       ["2026-05-01 11:00:00", "c", "登录", "nan", "9" * 400]], columns=HEAD)
    events, info = security.file_events(df, security.suggest_columns(df))
    assert [(e["user"], e["rows"], e["cap"]) for e in events] == [("a", None, 20_000),
                                                                 ("c", None, None)]
    assert info["skipped"] == 2
    security.run_rules(events, "file")


def test_a_log_in_a_workbook_is_read_as_before():
    """As pandas reads it, whose way it had up to V6.0. Midnight is a time, too."""
    rows = [HEAD, [dt.datetime(2026, 5, 1, 13, 5, 7), "张三", "导出", 5000, 20000],
            [dt.datetime(2026, 5, 2), "a,b", "登录\n失败", 2.5, None],
            ["2026-05-03 08:00:00", 'q"x', "0012", None, 1]]
    data = _book(rows)
    got = security.read_log_file(data, "日志.XLSX")
    pd.testing.assert_frame_equal(got, pd.read_excel(io.BytesIO(data), dtype=str))
    events, info = security.file_events(got, security.suggest_columns(got))
    assert len(events) == 3 and info["skipped"] == 0
    assert events[1]["at"] == dt.datetime(2026, 5, 2)


def test_a_log_has_the_limits_of_a_clients_file():
    wb = Workbook()
    wb.active.append(HEAD)
    wb.active["XFD1048576"] = 1
    out = io.BytesIO()
    wb.save(out)
    with pytest.raises(ValueError, match="超过上限 200,000 行"):
        _done(5, security.read_log_file, out.getvalue(), "a.xlsx")
    wide = security.read_log_file(_book([HEAD + [None] * 300 + ["x"], ["2026-05-01"]]), "a.xlsx")
    assert wide.shape == (1, 200)
    with pytest.raises(ValueError):
        security.read_log_file(_book([]), "a.xlsx")
