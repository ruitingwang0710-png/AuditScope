"""
engines/bank_checks.py - Bank statements against the books (V4.4)
==================================================================
Pure functions over the transactions of one bank account (ingest/bank.py,
fields of T/CICPA 0104—2023) and the company's own entries on that account
(journal lines, V4.1).

  statement   B-01 balance continuity: previous balance + received - paid =
              balance after; a break means a row is missing or was changed
              B-02 the statement covers the audit period
              B-03 a serial number used twice
              B-04 transfers without the counterparty the standard requires
  books       X-12 every transaction matched to the books by amount and date
              (the same counterparty preferred; names compared after removing
              company suffixes, with RapidFuzz for spelling and truncation);
              a matched pair across the period end is a reconciling item; a
              pair whose counterparty differs is a third-party receipt (or a
              payee other than the one booked); what is left is in the books
              but not the bank, or in the bank but not the books. Left-overs of
              two accounts of one company that pair up are an entry booked to
              the wrong bank account (串户). A bank reconciliation
              (银行存款余额调节表) is built from the same rows.
  fund flows  BF-01 transfers with individuals, BF-02 the same amount in and
              out within days (快进快出), BF-03 counterparties that appear
              nowhere in the books or the group. Prompts, not conclusions.

Every result is a question for the auditor, not a conclusion.
"""
from __future__ import annotations

import datetime as dt
import re
from bisect import bisect_left, bisect_right
from collections import defaultdict, deque
from functools import lru_cache
from itertools import accumulate

from rapidfuzz import fuzz, process

from . import tokens
from .einvoice_match import norm_name
from .tb_checks import FAILED, INSUFFICIENT, NA, PASSED, WARNING

CHECK_ID = "X-12"
CHECK_NAME = "银行流水与账面核对"
STATEMENT_CHECKS = {"B-01": "余额连续性", "B-02": "流水期间覆盖审计期间", "B-03": "交易流水号重复",
                    "B-04": "对方信息完整"}
STATEMENT_CHECKS_EN = {"B-01": "Balance continuity", "B-02": "Statement covers the period",
                       "B-03": "Duplicate serial numbers", "B-04": "Counterparty details"}
TOL = 0.01
MOST_NAMES = 10_000              # payers of one amount up to which a name may be spelt differently
DEFAULTS = {"window_days": 5, "cross_days": 45, "individual_min": 10_000, "quick_days": 7,
            "quick_min": 50_000, "unknown_min": 100_000, "name_score": 85}

KINDS = {"match": "一致", "third_party": "付款方与账面客户不一致（第三方回款）",
         "payee": "收款方与账面不一致", "outstanding_in": "企业已收、银行未收（未达账项）",
         "outstanding_out": "企业已付、银行未付（未达账项）",
         "unbooked_in": "银行已收、企业未收（期后入账）", "unbooked_out": "银行已付、企业未付（期后入账）",
         "book_only": "账面有、银行流水无", "bank_only": "银行流水有、账面未记录",
         "misposted_book": "记入本账户、实际收付在其他账户（串户）",
         "misposted_bank": "本账户收付、账面记入其他账户（串户）", "balance": "期末余额核对"}
KINDS_EN = {"match": "Agrees", "third_party": "Payer is not the customer booked (third party)",
            "payee": "Payee differs from the books",
            "outstanding_in": "Booked receipt not yet in the bank (in transit)",
            "outstanding_out": "Booked payment not yet through the bank (outstanding)",
            "unbooked_in": "Received by the bank, booked after the period",
            "unbooked_out": "Paid by the bank, booked after the period",
            "book_only": "In the books, not in the statement",
            "bank_only": "In the statement, not in the books",
            "misposted_book": "Booked to this account, went through another (wrong account)",
            "misposted_bank": "Went through this account, booked to another (wrong account)",
            "balance": "Closing balance"}
STATUS = {"match": PASSED, "third_party": WARNING, "payee": WARNING,
          "outstanding_in": WARNING, "outstanding_out": WARNING, "unbooked_in": WARNING,
          "unbooked_out": WARNING, "book_only": FAILED, "bank_only": FAILED,
          "misposted_book": FAILED, "misposted_bank": FAILED}
# rows that are errors in the books, not timing
ERRORS = {"book_only", "bank_only", "misposted_book", "misposted_bank"}
RECON = {"outstanding_in": "add_bank", "book_only+": "add_bank",
         "outstanding_out": "less_bank", "book_only-": "less_bank",
         "unbooked_in": "add_book", "bank_only+": "add_book",
         "unbooked_out": "less_book", "bank_only-": "less_book",
         "misposted_book": "misposted", "misposted_bank": "misposted"}
RECON_LABELS = {"add_bank": "加：企业已收、银行未收", "less_bank": "减：企业已付、银行未付",
                "add_book": "加：银行已收、企业未收", "less_book": "减：银行已付、企业未付",
                "misposted": "加 / 减：记错银行账户（需在明细科目之间重分类）",
                "memo": "备注：流水缺失的交易（银行余额已包含，不作调节）"}
RECON_LABELS_EN = {"add_bank": "Add: booked receipts not yet in the bank",
                   "less_bank": "Less: booked payments not yet through the bank",
                   "add_book": "Add: bank receipts not yet booked",
                   "less_book": "Less: bank payments not yet booked",
                   "misposted": "Add / less: booked to the wrong bank account (reclassify)",
                   "memo": "Memo: rows missing from the statement (already in the bank balance)"}


def recon_amount(r: dict) -> float:
    """What a reconciling row adds to its side (+) or takes from it (-)."""
    if r["kind"] == "misposted_book":
        return -r["amount"]                 # in this ledger account, not in this bank account
    if r["kind"] == "misposted_bank":
        return r["amount"]
    return abs(r["amount"]) * (1 if RECON.get(r["kind"], RECON.get(
        r["kind"] + ("+" if r["amount"] > 0 else "-"), "")).startswith("add") else -1)

FLAG_RULES = {"BF-01": ("与个人的资金往来", "High"), "BF-02": ("快进快出（同额资金短期内进出）", "High"),
              "BF-03": ("对方不是账面往来单位", "Medium")}
FLAG_RULES_EN = {"BF-01": "Transfers with individuals",
                 "BF-02": "Same amount in and out within days",
                 "BF-03": "Counterparty not in the books"}

_ORG = re.compile(r"公司|厂|店|中心|银行|支行|分行|信用社|合作社|局|院|所$|部$|集团|企业|事务所|"
                  r"协会|学校|医院|政府|财政|税务|国库|金库|社会保险|社保|公积金|基金|专户|账户|"
                  r"有限|股份|商行|经营部|工作室|代发|结算|清算|管理|委员会|大学|研究")
_ID = re.compile(r"^\d{17}[\dX]$")
_INSTITUTION = re.compile(r"银行|金库|国库|税务|财政|社会保险|社保|公积金|代发|专户|清算|结算")
_PAYROLL = re.compile(r"工资|代发|报销|社保|公积金|薪|奖金|备用金")
_FEE = re.compile(r"手续费|利息|结息|工本费|年费|管理费|服务费|短信|账户维护")


# ----------------------------------------------------------------- names
@lru_cache(maxsize=20_000)
def similarity(a: str | None, b: str | None) -> float:
    """0-100 after removing company suffixes; a name the bank cut short scores 95."""
    na, nb = norm_name(a), norm_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 100.0
    short, long_ = sorted((na, nb), key=len)
    if len(short) >= 4 and short in long_:
        return 95.0
    return float(fuzz.ratio(na, nb))


def same_party(a: str | None, b: str | None, score: float = DEFAULTS["name_score"]) -> bool:
    return similarity(a, b) >= score


def is_individual(name: str | None, cert: str | None = None) -> bool:
    """A person's account: an 18-character ID number, or a 2-4 character Chinese name."""
    if cert and (_ID.match(cert.upper()) or tokens.kind(cert) == "person_id"):
        return True
    n = re.sub(r"[\s·•．.]", "", name or "")
    if not n or _ORG.search(n):
        return False
    return bool(re.fullmatch(r"[一-鿿]{2,4}", n))


def mask(v: str | None, keep: int = 4) -> str | None:
    """Account and ID numbers of individuals shown as 6217********1234 (a token: ****1234)."""
    if not v:
        return v
    s = str(v)
    if tokens.is_token(s):
        return tokens.masked(s)
    if len(s) <= 2 * keep:
        return s[:1] + "*" * (len(s) - 1)
    return s[:keep] + "*" * (len(s) - 2 * keep) + s[-keep:]


# ----------------------------------------------------------------- helpers
def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s[:10])


def _days(a: str, b: str) -> int:
    return (_d(a) - _d(b)).days


def _cents(x: float) -> int:
    return round(x * 100)


def _first(waiting: deque, gone) -> int | None:
    """The first in the queue that is still to be had."""
    while waiting and gone(waiting[0]):
        waiting.popleft()
    return waiting[0] if waiting else None


def _reach(dates: list[str], days: int) -> list[int]:
    """For each row the first one after it that is dated more than so many days later. Looking
    row by row would take an hour for a statement with 100,000 rows of one month."""
    at, late, out = [], [], [len(dates)] * len(dates)     # late: rows that no nearer one outdoes
    for i in range(len(dates) - 1, -1, -1):
        day = _d(dates[i]).toordinal()
        if k := bisect_left(late, -(day + days)):
            out[i] = at[k - 1]
        while late and late[-1] >= -day:
            late.pop()
            at.pop()
        late.append(-day)
        at.append(i)
    return out


def amount(t: dict) -> float:
    """Signed: + received, - paid."""
    return round((t.get("inflow") or 0.0) - (t.get("outflow") or 0.0), 2)


def key(t: dict) -> tuple:
    """Identifies one transaction within a run (txn_id once stored)."""
    return (t.get("account_number"), t.get("txn_id") or t.get("source_row"))


def txn_ref(t: dict) -> str:
    """Stable across re-imports of the same statement: account, date, serial, amount."""
    return (f"{t.get('account_number')}|{t['date']}|{t.get('serial') or t.get('source_row')}"
            f"|{amount(t):.2f}")


def ordered(txns: list[dict]) -> list[dict]:
    """Statement order (file order); a statement printed newest first is turned round."""
    out = sorted(txns, key=lambda t: (t.get("seq") or 0, t.get("source_row") or 0))
    if len(out) > 1 and out[0]["date"] > out[-1]["date"]:
        out.reverse()
    return out


def balance_at(txns: list[dict], date: str) -> float | None:
    """Balance at the end of `date` from the balances printed on the statement."""
    seq = [t for t in ordered(txns) if t.get("balance") is not None]
    if not seq:
        return None
    before = [t for t in seq if t["date"] <= date]
    if before:
        return before[-1]["balance"]
    first = seq[0]
    return round(first["balance"] - amount(first), 2)


# ----------------------------------------------------------------- B-01..B-04
def continuity(txns: list[dict]) -> list[dict]:
    """Breaks in previous balance + received - paid = balance after."""
    seq = ordered(txns)
    out = []
    for prev, cur in zip(seq, seq[1:]):
        if prev.get("balance") is None or cur.get("balance") is None:
            continue
        exp = round(prev["balance"] + amount(cur), 2)
        gap = round(cur["balance"] - exp, 2)
        if abs(gap) > TOL:
            out.append({"after_row": prev.get("source_row"), "row": cur.get("source_row"),
                        "after_date": prev["date"], "date": cur["date"], "expected": exp,
                        "actual": cur["balance"], "gap": gap})
    return out


def _res(cid: str, status: str, cause: str, **kw) -> dict:
    return {"check_id": cid, "check_name": STATEMENT_CHECKS[cid], "status": status,
            "method": "", "cause": cause, **kw}


def coverage_gaps(period: tuple[str, str], spans: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Days of the period no statement covers."""
    ps, pe = period
    gaps, cur = [], _d(ps)
    for s, e in sorted(spans):
        if _d(s) > cur and cur <= _d(pe):
            gaps.append((cur.isoformat(), min(_d(s) - dt.timedelta(days=1), _d(pe)).isoformat()))
        cur = max(cur, _d(e) + dt.timedelta(days=1))
    if cur <= _d(pe):
        gaps.append((cur.isoformat(), pe))
    return gaps


def statement_checks(txns: list[dict], label: str, period: tuple[str, str],
                     spans: list[tuple[str, str]] | None = None,
                     book_opening: float | None = None) -> list[dict]:
    """
    B-01..B-04 for one account; label names the account in each result,
    spans are the periods of its statements (default: first to last date).
    A statement whose first transaction comes after the period start covers
    it when the opening balance it implies agrees with book_opening.
    """
    out = []
    if not any(t.get("balance") is not None for t in txns):
        out.append(_res("B-01", INSUFFICIENT, "流水没有交易后余额，无法检查连续性", account_code=label))
    else:
        br = continuity(txns)
        for b in br:
            side = "流出" if b["gap"] < 0 else "流入"
            out.append(_res("B-01", FAILED,
                            f"第 {b['after_row']} 行（{b['after_date']}）与第 {b['row']} 行"
                            f"（{b['date']}）之间余额不连续：按上一行余额计算应为 {b['expected']:,.2f}，"
                            f"实际为 {b['actual']:,.2f}，相差 {b['gap']:,.2f}（可能缺少一笔{side} "
                            f"{abs(b['gap']):,.2f}，或流水被修改）",
                            account_code=label, field=f"第{b['row']}行", expected=b["expected"],
                            actual=b["actual"], difference=b["gap"], source_row=b["row"]))
        if not br:
            out.append(_res("B-01", PASSED, f"{len(txns)} 笔流水余额连续", account_code=label))
    ps, pe = period
    spans = spans or [(min(t["date"] for t in txns), max(t["date"] for t in txns))]
    gaps = coverage_gaps(period, spans)
    shown = "、".join(f"{a} 至 {b}" for a, b in sorted(spans))
    note = ""
    seq = [t for t in ordered(txns) if t.get("balance") is not None]
    if gaps and gaps[0][0] == ps and book_opening is not None and seq:
        implied = round(seq[0]["balance"] - amount(seq[0]), 2)
        if abs(implied - book_opening) <= TOL:
            note = (f"；{gaps[0][0]} 至 {gaps[0][1]} 没有流水，按首笔交易推算的期初余额 "
                    f"{implied:,.2f} 与账面期初余额一致")
            gaps = gaps[1:]
    out.append(_res("B-02", WARNING if gaps else PASSED,
                    f"流水期间 {shown}" + ("，未覆盖 " + "、".join(f"{a} 至 {b}" for a, b in gaps)
                                         + "：补充取得该期间的流水" if gaps else
                                         f"，覆盖审计期间 {ps} 至 {pe}") + note,
                    account_code=label))
    serials = defaultdict(list)
    for t in txns:
        if t.get("serial"):
            serials[t["serial"]].append(t.get("source_row"))
    if not serials:
        out.append(_res("B-03", NA, "流水没有交易流水号", account_code=label))
    else:
        dup = {s: r for s, r in serials.items() if len(r) > 1}
        for s, rows in dup.items():
            out.append(_res("B-03", WARNING, f"交易流水号 {s} 出现 {len(rows)} 次（第 "
                            f"{'、'.join(str(x) for x in rows)} 行），可能重复导出", account_code=label,
                            field=s, source_row=rows[0]))
        if not dup:
            out.append(_res("B-03", PASSED, "交易流水号没有重复", account_code=label))
    transfers = [t for t in txns if not _FEE.search(f"{t.get('summary') or ''}"
                                                    f"{t.get('txn_type') or ''}")]
    miss = {k: sum(1 for t in transfers if not t.get(k)) for k in
            ("counterparty", "counterparty_account", "counterparty_bank")}
    names = {"counterparty": "对方名称", "counterparty_account": "对方账号",
             "counterparty_bank": "对方银行"}
    bad = [f"{names[k]} {n} 笔" for k, n in miss.items() if n]
    out.append(_res("B-04", WARNING if bad else PASSED,
                    ("转账类流水缺少" + "、".join(bad) + "（手续费、利息除外；T/CICPA 0104—2023 中为必选）")
                    if bad else "转账类流水的对方名称、账号、银行均已提供", account_code=label))
    return out


# ----------------------------------------------------------------- the books
def book_entries(lines: list[dict], codes: set[str], journal: str) -> list[dict]:
    """The company's entries on the bank account: one per journal line on it."""
    by_v = defaultdict(list)
    for ln in lines:
        by_v[ln["voucher_key"]].append(ln)
    out = []
    for vk, ls in by_v.items():
        cps = [x.get("counterparty") for x in ls if x.get("counterparty")
               and x["account_code"] not in codes]
        for ln in ls:
            if ln["account_code"] not in codes:
                continue
            amt = round((ln.get("debit") or 0.0) - (ln.get("credit") or 0.0), 2)
            if abs(amt) < TOL:
                continue
            out.append({"voucher_key": vk, "date": ln["voucher_date"], "amount": amt,
                        "counterparty": ln.get("counterparty") or (cps[0] if cps else None),
                        "description": ln.get("description"), "source_row": ln.get("source_row"),
                        "journal": journal, "in_period": ln.get("in_period", 1),
                        "account_code": ln["account_code"]})
    return out


class _Crowd:
    """The entries of one amount, by day and by the name in them. Which names are the same party
    (the rule of similarity()) is found without comparing each pair: with 8,000 payers of one
    school fee that would take minutes."""

    def __init__(self, book: list[dict], entries: list[int], score: float):
        self.book, self.score = book, score
        self.days, self.names, self.found = self._by_day(entries), defaultdict(list), {}
        for i in entries:
            if n := norm_name(book[i].get("counterparty")):
                self.names[n].append(i)
        self.list, self.text = list(self.names), "\n".join(self.names)
        self.starts = list(accumulate((len(n) + 1 for n in self.list), initial=0))
        self.sizes = {len(n) for n in self.list if len(n) >= 4}

    def _by_day(self, entries) -> dict[int, deque]:
        out = defaultdict(deque)
        for i in entries:
            out[_d(self.book[i]["date"]).toordinal()].append(i)
        return out

    def same(self, name: str | None) -> dict[int, deque]:
        """{day: the entries with this name or one like it}"""
        if name not in self.found:
            like = [n for n in self._like(norm_name(name)) if same_party(
                name, self.book[self.names[n][0]]["counterparty"], self.score)]
            self.found[name] = self._by_day(sorted(i for n in like for i in self.names[n]))
        return self.found[name]

    def _like(self, name: str) -> set[str]:
        """The names that may be the same: equal, one part of the other, or spelt nearly so."""
        out = {name[i:i + m] for m in self.sizes for i in range(len(name) - m + 1)} | {name}
        out &= self.names.keys()
        if len(name) >= 4:
            at = self.text.find(name)
            while at >= 0:
                k = bisect_right(self.starts, at)
                out.add(self.list[k - 1])
                at = self.text.find(name, self.starts[k])
        if name and len(self.list) <= MOST_NAMES:
            out |= {n for n, _score, _i in process.extract(
                name, self.list, scorer=fuzz.ratio, score_cutoff=self.score, limit=None)}
        return out


def match(bank: list[dict], book: list[dict], period: tuple[str, str],
          statement_end: str | None = None, params: dict | None = None) -> dict:
    """
    Pair each bank transaction with one book entry of the same signed amount
    within the window (cross_days when the pair straddles the period end),
    the same counterparty first, then the nearest date. Returns {"rows",
    "summary"}; each row has kind, status, the bank and book side and cause.
    """
    p = {**DEFAULTS, **(params or {})}
    ps, pe = period
    used: set[int] = set()
    pairs, bank_left = [], []
    by_amount = defaultdict(list)
    for i, e in enumerate(book):
        by_amount[_cents(e["amount"])].append(i)
    crowds: dict[int, _Crowd] = {}

    def nearest(days: dict, b: dict) -> tuple | None:
        """(days between, entry) of the nearest one left in the window."""
        day, b_in = _d(b["date"]).toordinal(), b["date"] <= pe
        for dd in range(max(p["cross_days"], p["window_days"]) + 1):
            hits = [i for d in {day - dd, day + dd} if d in days
                    and (i := _first(days[d], used.__contains__)) is not None
                    and dd <= p["cross_days" if b_in != (book[i]["date"] <= pe) else "window_days"]]
            if hits:
                return dd, min(hits)
        return None

    for b in sorted(bank, key=lambda t: (t["date"], t.get("seq") or 0, t.get("source_row") or 0)):
        cents, best = _cents(amount(b)), None
        if cents in by_amount:
            if cents not in crowds:
                crowds[cents] = _Crowd(book, by_amount[cents], p["name_score"])
            crowd = crowds[cents]
            best = nearest(crowd.same(b.get("counterparty")), b) or nearest(crowd.days, b)
        if best:
            used.add(best[1])
            pairs.append((b, book[best[1]]))
        else:
            bank_left.append(b)
    rows = []
    for b, e in pairs:
        amt = amount(b)
        b_in, e_in = b["date"] <= pe, e["date"] <= pe
        if b_in and e_in or not b_in and not e_in:
            kind = "match"
            if (b.get("counterparty") and e.get("counterparty")
                    and not same_party(b["counterparty"], e["counterparty"], p["name_score"])):
                kind = "third_party" if amt > 0 else "payee"
            if not b_in and kind == "match":
                continue                            # both after the period: not reported
        elif e_in:
            kind = "outstanding_in" if amt > 0 else "outstanding_out"
        else:
            kind = "unbooked_in" if amt > 0 else "unbooked_out"
        rows.append(_row(kind, b, e, p))
    for i, e in enumerate(book):
        if i in used or not (ps <= e["date"] <= pe):
            continue
        r = _row("book_only", None, e, p)
        if statement_end and _days(statement_end, e["date"]) < p["window_days"]:
            r["status"] = WARNING
            r["cause"] += f"；流水只到 {statement_end}，可能为未达账项，需取得期后流水"
        rows.append(r)
    for b in bank_left:
        if ps <= b["date"] <= pe:
            rows.append(_row("bank_only", b, None, p))
    rows.sort(key=lambda r: (r["date"] or "", r["kind"]))
    summ = {k: sum(1 for r in rows if r["kind"] == k) for k in STATUS}
    summ.update({"bank": sum(1 for b in bank if ps <= b["date"] <= pe),
                 "book": sum(1 for e in book if ps <= e["date"] <= pe)})
    return {"rows": rows, "summary": summ, "matched": {key(b) for b, _ in pairs}}


def _row(kind: str, b: dict | None, e: dict | None, p: dict) -> dict:
    amt = amount(b) if b else e["amount"]
    cause = {
        "match": "",
        "third_party": f"账面客户“{e and e.get('counterparty')}”，银行流水付款方“"
                       f"{b and b.get('counterparty')}”：询问付款方与客户的关系，取得代付协议等证据",
        "payee": f"账面往来单位“{e and e.get('counterparty')}”，银行流水收款方“"
                 f"{b and b.get('counterparty')}”",
        "outstanding_in": f"{e and e['date']} 入账，银行 {b and b['date']} 到账",
        "outstanding_out": f"{e and e['date']} 入账，银行 {b and b['date']} 付出",
        "unbooked_in": f"银行 {b and b['date']} 到账，{e and e['date']} 入账（{e and e['journal']}）",
        "unbooked_out": f"银行 {b and b['date']} 付出，{e and e['date']} 入账（{e and e['journal']}）",
        "book_only": f"账面 {e and e['date']} {e and e['voucher_key']} 金额 {abs(amt):,.2f}，"
                     f"银行流水中 {p['window_days']} 天内没有相同金额的{'流入' if amt > 0 else '流出'}",
        "bank_only": f"银行 {b and b['date']} {'收到' if amt > 0 else '付给'}“"
                     f"{(b and b.get('counterparty')) or '（无对方名称）'}” {abs(amt):,.2f}，"
                     f"序时账中没有相同金额的银行存款分录",
        "misposted_book": "", "misposted_bank": "",
    }[kind]
    return {"kind": kind, "kind_name": KINDS[kind], "status": STATUS[kind],
            "date": (b or e)["date"], "amount": amt,
            "bank_date": b and b["date"], "bank_row": b and b.get("source_row"),
            "txn_id": b and b.get("txn_id"),
            "serial": b and b.get("serial"), "bank_counterparty": b and b.get("counterparty"),
            "summary": b and b.get("summary"), "account_number": b and b.get("account_number"),
            "voucher_key": e and e["voucher_key"], "book_date": e and e["date"],
            "book_counterparty": e and e.get("counterparty"),
            "book_description": e and e.get("description"),
            "journal": e and e["journal"], "book_row": e and e.get("source_row"),
            "cause": cause}


def cross_account(rows_by_acct: dict[str, list[dict]], labels: dict[str, str] | None = None,
                  window_days: int = DEFAULTS["window_days"]) -> int:
    """
    One company's accounts: a book entry with no bank line on its own account
    that pairs with a bank line no book entry on the other account claimed
    (same amount, dates within the window) was booked to the wrong account.
    Both rows are relabelled in place; returns the number of pairs.
    """
    labels = labels or {}
    n = 0
    lines = [(b, x) for b, rows_b in rows_by_acct.items() for x in rows_b
             if x["kind"] == "bank_only"]
    waiting = defaultdict(lambda: defaultdict(deque))       # {(amount, day): {account: lines}}
    for i, (b, x) in enumerate(lines):
        waiting[_cents(x["amount"]), _d(x["date"]).toordinal()][b].append(i)

    def taken(i: int) -> bool:
        return lines[i][1]["kind"] != "bank_only"

    for a, rows_a in rows_by_acct.items():
        for r in rows_a:
            if r["kind"] != "book_only":
                continue
            cents, day = _cents(r["amount"]), _d(r["date"]).toordinal()
            best = min(((abs(d), i) for d in range(-window_days, window_days + 1)
                        for c in (cents - 1, cents, cents + 1) if (c, day + d) in waiting
                        for b, q in waiting[c, day + d].items() if b != a
                        and (i := _first(q, taken)) is not None
                        and abs(lines[i][1]["amount"] - r["amount"]) <= TOL), default=None)
            if not best:
                continue
            b, x = lines[best[1]]
            la, lb = labels.get(a, a), labels.get(b, b)
            side = "收到" if r["amount"] > 0 else "付出"
            r.update(kind="misposted_book", kind_name=KINDS["misposted_book"],
                     status=STATUS["misposted_book"], other_account=b,
                     bank_date=x["bank_date"], bank_row=x["bank_row"], serial=x["serial"],
                     txn_id=x["txn_id"], account_number=x["account_number"],
                     bank_counterparty=x["bank_counterparty"], summary=x["summary"],
                     cause=f"账面 {r['book_date']} {r['voucher_key']} 记入{la}，实际由{lb}于 "
                           f"{x['bank_date']} {side} {abs(r['amount']):,.2f}（{lb}流水第 "
                           f"{x['bank_row']} 行）：银行账户记错，需在两个银行存款明细科目之间重分类")
            x.update(kind="misposted_bank", kind_name=KINDS["misposted_bank"],
                     status=STATUS["misposted_bank"], other_account=a,
                     voucher_key=r["voucher_key"], book_date=r["book_date"],
                     book_counterparty=r["book_counterparty"],
                     book_description=r["book_description"], journal=r["journal"],
                     book_row=r["book_row"],
                     cause=f"银行 {x['bank_date']} {side} {abs(r['amount']):,.2f}，账面 "
                           f"{r['book_date']} {r['voucher_key']} 记入了{la}：银行账户记错，需重分类")
            n += 1
    return n


def link_breaks(rows: list[dict], breaks: list[dict]) -> None:
    """A book entry missing from the statement whose amount is a continuity gap."""
    left = list(breaks)
    for r in rows:
        if r["kind"] != "book_only":
            continue
        hit = next((b for b in left if abs(b["gap"] - r["amount"]) <= TOL), None)
        if hit:
            left.remove(hit)
            r["break"] = True
            r["cause"] += (f"；金额与流水第 {hit['after_row']} 至 {hit['row']} 行之间的余额断档相同"
                           f"（B-01）：银行已付出、但导出的流水缺少这一行，请重新取得完整流水"
                           f"（亲自到银行打印或由审计人员操作网银导出）")


def reconciliation(rows: list[dict], bank_closing: float | None,
                   book_closing: float | None) -> dict:
    """余额调节表 at the period end from the X-12 rows."""
    items = {k: [] for k in RECON_LABELS}
    for r in rows:
        kind = r["kind"]
        if r.get("break"):
            items["memo"].append(r)
            continue
        if kind in ("book_only", "bank_only"):
            kind += "+" if r["amount"] > 0 else "-"
        side = RECON.get(kind)
        if side:
            items[side].append(r)
    tot = {k: round(sum(abs(r["amount"]) for r in v), 2) for k, v in items.items()}
    tot["misposted"] = round(sum(recon_amount(r) for r in items["misposted"]), 2)
    adj_bank = adj_book = diff = None
    if bank_closing is not None:
        adj_bank = round(bank_closing + tot["add_bank"] - tot["less_bank"], 2)
    if book_closing is not None:
        adj_book = round(book_closing + tot["add_book"] - tot["less_book"] + tot["misposted"], 2)
    if adj_bank is not None and adj_book is not None:
        diff = round(adj_bank - adj_book, 2)
    return {"bank_closing": bank_closing, "book_closing": book_closing, "items": items,
            "totals": tot, "adjusted_bank": adj_bank, "adjusted_book": adj_book,
            "difference": diff}


def results(label: str, rows: list[dict], summary: dict, recon: dict,
            breaks: list[dict]) -> list[dict]:
    """X-12 rows for one account: the closing balance, each exception, a summary."""
    out = []
    bank, book, diff = recon["bank_closing"], recon["book_closing"], recon["difference"]
    if bank is None or book is None:
        out.append({"check_id": CHECK_ID, "check_name": CHECK_NAME, "status": INSUFFICIENT,
                    "method": KINDS["balance"], "account_code": label, "field": "期末余额",
                    "cause": "缺少流水余额或科目余额表期末余额，无法核对"})
    else:
        gap = round(bank - book, 2)
        errs = [r for r in rows if r["kind"] in ERRORS and not r.get("break")]
        if abs(gap) <= TOL:
            st, cause = PASSED, "银行流水期末余额与科目余额表一致"
        elif diff is not None and abs(diff) <= TOL and not errs:
            st, cause = WARNING, (f"银行 {bank:,.2f}，账面 {book:,.2f}，差额 {gap:,.2f} 全部为未达账项"
                                  f"（见余额调节表）")
        elif diff is not None and abs(diff) <= TOL:
            st = FAILED
            cause = (f"银行 {bank:,.2f}，账面 {book:,.2f}，差额 {gap:,.2f} 已逐项调节，其中 "
                     f"{len(errs)} 笔为账面差错（漏记、串户或无银行流水的分录），需提出调整建议")
        else:
            st = FAILED
            cause = (f"银行 {bank:,.2f}，账面 {book:,.2f}，差额 {gap:,.2f}；按逐笔核对结果调节后仍差 "
                     f"{diff:,.2f}")
            if breaks:
                cause += f"（流水有 {len(breaks)} 处余额不连续，见 B-01，流水可能不完整）"
        if bank < -TOL:
            st = FAILED if st == FAILED else WARNING
            cause += "；银行余额为负（透支）：询问透支额度及用途，考虑是否列报为短期借款"
        out.append({"check_id": CHECK_ID, "check_name": CHECK_NAME, "status": st,
                    "method": KINDS["balance"], "account_code": label, "field": "期末余额",
                    "expected": book, "actual": bank, "difference": gap, "cause": cause})
    for r in rows:
        if r["status"] == PASSED:
            continue
        out.append({"check_id": CHECK_ID, "check_name": CHECK_NAME, "status": r["status"],
                    "method": r["kind_name"], "account_code": label,
                    "field": r["voucher_key"] or f"流水第{r['bank_row']}行",
                    "expected": r["amount"] if r["voucher_key"] else None,
                    "actual": r["amount"] if r["bank_row"] else None,
                    "source_row": r["bank_row"] or r["book_row"], "cause": r["cause"]})
    ok = summary.get("match", 0)
    out.append({"check_id": CHECK_ID, "check_name": CHECK_NAME, "status": PASSED,
                "method": "银行流水与序时账逐笔核对", "account_code": label, "field": "汇总",
                "cause": f"{ok} 笔流水与账面一致（本期流水 {summary['bank']} 笔、账面银行存款分录 "
                         f"{summary['book']} 笔）"})
    return out


# ----------------------------------------------------------------- BF-01..BF-03
def fund_flags(txns: list[dict], booked: set, known: list[str], params: dict | None = None,
               skip: set | None = None) -> list[dict]:
    """
    Prompts on one account's transactions. booked: key() of transactions
    matched to the books; known: names in the books and the group; skip:
    key() of transactions already reported by X-12 (third party / payee).
    """
    p = {**DEFAULTS, **(params or {})}
    skip = skip or set()
    out = []

    flagged: set = set()

    def flag(rule, t, msg, severity=None, pair=None):
        name, sev = FLAG_RULES[rule]
        k = f"{rule}|{txn_ref(t)}" + (f"|{txn_ref(pair)}" if pair else "")
        out.append({"flag_key": k, "rule": rule, "rule_name": name,
                    "severity": severity or sev, "account_number": t.get("account_number"),
                    "txn_date": t["date"], "counterparty": t.get("counterparty"),
                    "summary": t.get("summary"), "amount": amount(t),
                    "source_row": t.get("source_row"), "txn_id": t.get("txn_id"),
                    "booked": int(key(t) in booked), "message": msg})
        flagged.add(key(t))
        if pair:
            flagged.add(key(pair))

    seq = ordered(txns)
    for t in seq:
        amt = abs(amount(t))
        text = f"{t.get('summary') or ''}{t.get('txn_type') or ''}{t.get('counterparty') or ''}"
        if (amt >= p["individual_min"] and is_individual(t.get("counterparty"),
                                                          t.get("counterparty_cert"))
                and not _PAYROLL.search(text)):
            bk = key(t) in booked
            flag("BF-01", t, f"{t['date']} {'收到' if amount(t) > 0 else '付给'}个人“{t['counterparty']}”"
                 f" {amt:,.2f}" + ("，账面已记录" if bk else "，序时账中没有对应分录"),
                 severity="Medium" if bk else "High")
    # BF-02: each inflow paired once with the nearest equal outflow within quick_days
    used: set[int] = set()
    waiting = defaultdict(deque)                                    # {amount: rows}
    for i, t in enumerate(seq):
        waiting[_cents(amount(t))].append(i)
    reach = _reach([t["date"] for t in seq], p["quick_days"])
    for i, a in enumerate(seq):
        cents = _cents(amount(a))
        if i in used or not cents or abs(amount(a)) < p["quick_min"]:
            continue
        j = min((j for c in (-cents - 1, -cents, 1 - cents) if c in waiting
                 and (j := _first(waiting[c], lambda j: j <= i or j in used)) is not None
                 and j < reach[i] and abs(amount(a) + amount(seq[j])) <= TOL), default=None)
        if j is None:
            continue
        b = seq[j]
        used.update((i, j))
        same = same_party(a.get("counterparty"), b.get("counterparty"), p["name_score"])
        first, then = ("流入", "流出") if amount(a) > 0 else ("流出", "流入")
        bk = key(a) in booked and key(b) in booked
        flag("BF-02", b,
             f"{a['date']} {first} {abs(amount(a)):,.2f}（{a.get('counterparty') or '无对方名称'}），"
             f"{b['date']} {then}同额（{b.get('counterparty') or '无对方名称'}），相隔 "
             f"{_days(b['date'], a['date'])} 天；" + ("同一对方，资金回流" if same else "不同对方")
             + ("" if bk else "；至少一笔序时账中没有对应分录"),
             severity="Medium" if bk else "High", pair=a)
    names = {norm_name(k) for k in known} - {""}
    choices, written, sizes = sorted(names), "\n".join(names), {len(k) for k in names}
    seen: dict[str, bool] = {}
    for t in seq:
        cp = t.get("counterparty")
        amt = abs(amount(t))
        if (not cp or amt < p["unknown_min"] or key(t) in skip or key(t) in flagged
                or _INSTITUTION.search(cp) or is_individual(cp, t.get("counterparty_cert"))):
            continue
        if cp not in seen:
            n = norm_name(cp)
            seen[cp] = n in names or len(n) >= 4 and (n in written or any(
                n[i:i + m] in names for m in sizes for i in range(len(n) - m + 1))) \
                or bool(choices and process.extractOne(n, choices, scorer=fuzz.ratio,
                                                       score_cutoff=p["name_score"]))
        if not seen[cp]:
            flag("BF-03", t, f"{t['date']} {'收到' if amount(t) > 0 else '付给'}“{cp}” {amt:,.2f}："
                 f"序时账及集团公司中没有这个往来单位" + ("" if key(t) in booked else "，序时账中也没有对应分录"))
    return out
