"""
exposure.py - Whom and what a file concerns (V6.0)
==================================================
Pure functions over the cells of a file that got out, or of an export before it is handed out.
What has to be done after a leak depends on the answer: which kinds of personal information, how
many people, how sensitive.

concerns   for every table in the file: the people in it, from columns about people (sure) and
           from summaries (engines/people.py: to be confirmed by somebody), numbers in full and
           masked ones, the firm's own staff, the companies the client deals with
counts     the same as figures, without a name or a number. Only these are kept: the registry can
           be read by everybody who has the workspace folder

"At least": two people of one name count once, and nobody is counted who is not named. Health and
pay are looked for because a ledger gives them away in passing: "工伤赔偿 王芳", "3月工资 李强".
"""
from __future__ import annotations

import re

from . import sensitive_scan as S
from .bank_checks import is_individual
from .people import DOTTED, named_in

# What a column is about, by its heading; the first that fits
COLUMNS = [
    ("team", re.compile(r"^(prepared|reviewed|confirmed|run|decided|changed|created|assigned|"
                        r"granted|uploaded|imported|approved)_by$|^username$|导出人|编制人|底稿复核人",
                        re.I)),
    ("party", re.compile(r"(^|_)(counterparty|counterparty_name|customer|supplier|buyer|seller|"
                         r"payee|payer|partner|vendor)$|往来单位|对方名称|对方户名|户名|客户|供应商|"
                         r"购买方|销售方|收款人|付款人|股东", re.I)),
    ("staff", re.compile(r"(^|_)(preparer|reviewer|poster|approver|employee|contact)$|姓名|经办|制单|"
                         r"审核|复核|记账|出纳|主管|领用|报销人|联系人|法定代表人|负责人|员工|职工|"
                         r"^用户名?$|处置人|验证人|完成人",
                         re.I)),
    ("amount", re.compile(r"(^|_)(debit|credit|amount|balance|revenue)$|借方|贷方|金额|收入|支出|"
                          r"余额", re.I)),
    # where a bookkeeper writes somebody's name. Not the auditors' own sentences, in which half the
    # words would look like names
    ("summary", re.compile(r"(^|_)(summary|description|remark|memo|purpose|account_name|"
                           r"client_name)$|摘要|附言|备注|用途|科目名称", re.I)),
]
SENTENCE = 60                                             # characters; a summary is shorter
HEALTH = re.compile(r"医药|医疗|住院|就诊|病|工伤|伤残|产假|生育|体检|丧葬|抚恤")
PAY = re.compile(r"工资|薪|奖金|年终奖|提成|佣金|绩效|津贴|补偿|个税|分红|劳务|稿费|课酬")
MASKED = re.compile(r"[\dXx]{0,6}[*•…·.]{1,16}\d{3,4}")
_LONG = re.compile(r"\d{3}")
_MAYBE = re.compile(r"\d(?:[^0-9A-Za-z\u4e00-\u9fff]{0,3}\d){6}|@|"      # worth a closer look
                    r"^[A-Z]{2}-[0-9a-f]{12}-")
_LATIN = re.compile(r"[A-Za-z][A-Za-z .'_-]{1,30}")
_NOBODY = {"system", "admin", "auto", "none", "null", "nan", "true", "false", "yes", "no", "date"}
NUMBERS = ["cn_id", "bank_card", "bank_account", "certificate", "mobile", "email"]


def _heading(v) -> str:
    return re.sub(r"\s+", "_", str(v or "").strip())


def column(heading) -> str | None:
    h = _heading(heading)
    return next((what for what, rx in COLUMNS if rx.search(h)), None) or (
        "number" if S.hint(h) in ("bank_account", "cn_id", "mobile", "email") else None)


def _is_heading(row) -> bool:
    cells = [str(v).strip() for v in row if v not in (None, "")]
    return (len(cells) > 1 and all(len(x) <= 24 and not _LONG.search(x) for x in cells)
            and any(map(column, cells)))


def tables(rows):
    """(heading, rows) of each table in a sheet; heading: () where there is none."""
    head, body = (), []
    for r in rows:
        if _is_heading(r):
            if body:
                yield head, body
            head, body = tuple(r), []
        else:
            body.append(r)
    if body:
        yield head, body


def _person(v: str) -> bool:
    """In a column that is about people."""
    return is_individual(v) or bool(DOTTED.fullmatch(v)) or (
        bool(_LATIN.fullmatch(v)) and v.lower() not in _NOBODY)


def _numbers(values: set[str], heading: str) -> tuple[set, set]:
    """(those in full with their types, the last digits of masked ones) in one column."""
    full, masked, hint = set(), set(), S.hint(_heading(heading))
    for v in values:
        if MASKED.fullmatch(v.replace(" ", "")):
            masked.add(v[-4:])
            continue
        for t, x in S.identifiers(v, hint, True) if _MAYBE.search(v) else ():
            if t.startswith("token_"):
                masked.add(x[-4:])
            elif t in NUMBERS:
                full.add((t, x))
    long = sum(16 <= len(v) <= 19 and v.isdigit() for v in values)
    if hint != "bank_account" and 2 * sum(t == "bank_card" for t, _x in full) < long:
        full = {(t, x) for t, x in full if t != "bank_card"}      # serials, see sensitive_scan
    return full, masked


def concerns(sheets) -> dict:
    """sheets: a list of rows for each. Returns
    people    {name: "" from a column about people, or the summary it was found in}
    team, parties, masked  sets
    numbers   {type: set}
    health, pay, money     the names that stand with an illness, a wage, an amount
    rows      of all tables"""
    people: dict[str, str] = {}
    forms: dict[str, str] = {}                            # "John Smith" is JOHN SMITH
    texts: dict[str, bool] = {}                           # each summary: with an amount beside it?
    team, parties, masked, money, pay, n = set(), set(), set(), set(), set(), 0
    numbers = {t: set() for t in NUMBERS}
    for rows in sheets:
        for head, body in tables(rows):
            n += len(body)
            with_amounts = "amount" in map(column, head)
            wages = any(PAY.search(str(h)) for h in head)
            for i in range(max(map(len, body))):
                heading = head[i] if i < len(head) else ""
                role = column(heading)
                if role == "amount":
                    continue
                values = {str(r[i]).strip() for r in body if i < len(r) and r[i] not in (None, "")}
                full, some = _numbers(values, heading)
                masked |= some
                for t, x in full:
                    numbers[t].add(x)
                if role in ("team", "staff", "party"):
                    names = {forms.setdefault(x.lower(), x) for v in sorted(values)
                             for x in re.split(r"[、,，;；/]\s*", v)
                             if x and not re.search(r"\d{4}", x)}
                    if role == "team":
                        team |= {x for x in names if x.lower() not in _NOBODY}
                        continue
                    who = {x for x in names if (_person(x) if role == "staff" else
                                                S.looks_like_person(x) or DOTTED.fullmatch(x))}
                    people.update(dict.fromkeys(who, ""))
                    if wages:
                        pay |= who
                    if role == "party":
                        parties |= names - who
                        money |= who if with_amounts else set()
                elif role == "summary" or not head:
                    for v in values:
                        if len(v) <= SENTENCE and "。" not in v:
                            texts[v] = texts.get(v, False) or with_amounts
    for name, text in named_in(texts).items():
        people.setdefault(name, text)
    said = {"money": [t for t, with_amount in texts.items() if with_amount],
            "health": filter(HEALTH.search, texts), "pay": filter(PAY.search, texts)}
    said = {k: "\n".join(v).lower() for k, v in said.items()}
    named = {k: {x for x in people if x.lower() in text} for k, text in said.items()}
    return {"people": people, "team": team, "parties": parties, "masked": masked,
            "numbers": numbers, "health": named["health"], "pay": named["pay"] | pay,
            "money": named["money"] | money, "rows": n}


def counts(found: dict, struck=(), more: int = 0) -> dict:
    """The figures that are kept. struck: names that somebody has taken off the list; more: people
    whom they have found in addition."""
    names = set(found["people"]) - set(struck)
    ids = found["numbers"]["cn_id"]
    return {"rows": found["rows"], "people": max(len(names), len(ids)) + more,
            "unsure": sum(bool(found["people"][n]) for n in names),
            "team": len(found["team"]), "parties": len(found["parties"]),
            "masked": len(found["masked"]),
            **{t: len(x) for t, x in found["numbers"].items()},
            **{k: len(found[k] & names) for k in ("health", "pay", "money")}}


def everybody(n: dict) -> int:
    """How many people, by counts: the firm's own staff has rights in its names as well."""
    return n.get("people", 0) + n.get("team", 0)
