"""
reading.py - Does a draft say of a figure what the record says of it? (V5.3)
============================================================================
grounding.py finds a figure in the cited records. That is not enough: "the
opening balance is 18,000" passes when 18,000 is the difference between two
balances, and "not in the books" passes with any amount beside it. Read by
hand, that was how the agents were wrong most often, and the reviewing agent
agreed with nearly all of it.

Four readings can be compared without a model, because the records are written
by this program's own engines and use a small set of words:

  figure     a difference called a balance; an effect on profit called revenue
  change     "from A to B" where the record has no A → B
  absence    "not in the books", "not disclosed", "same day" ... said of records
             that do not say it
  direction  a party that paid called one that was paid

Everything else (a cause made up, two sides swapped, "most of") is for the
reviewing agent, which gets the statements one by one from `statements()` and
the records as numbered originals from `pieces()`: for each statement it has to
point at the originals it compared with.
Only clear cases are reported: a finding wrongly refused costs more than one
left to the reviewer. Pure functions, no database, no model.
"""
from __future__ import annotations

import json
import re

from engines import grounding

DIFF, EFFECT, OTHER = "差额", "影响", "其他"
_DIFF = r"差额|差异|相差|仍差|差|不平衡|不平|不符|不一致|不勾稽|短缺|缺少|缺失"
_LEVEL = r"余额表|余额|期末|期初|账面|合计|发生额"
_INCOME = r"收入|销售额"
_ROLE = re.compile(rf"(?P<diff>{_DIFF})|(?P<effect>影响|利润|损益)|(?P<level>{_LEVEL})|(?P<income>{_INCOME})")
_BY = re.compile(r"(?:多|少|高|低)(?:出|了|计|记|列)?\s*$")                 # "8,000 more than the books"
_BREAK = re.compile(r"[。；;！？!?\n]|，|(?<!\d),|,(?!\d)|[:：（）()]")
_CHANGED = re.compile(r"变为|变成|增至|增加至|增加到|减至|减少至|减少到|减少为|降至|下降至|下降到|升至|上升至")
_HEDGE = re.compile(r"需|建议|核实|是否|可能|疑似|风险|防止|防范|排查|关注|检查|确认其|涉嫌|嫌疑|或有")
_IN, _OUT = "付款方", "收款方"

# What a text says is missing, and what a cited record must show for it to be said
_NO_ENTRY = (r"序时账[^，。；]{0,6}(?:没有|无|未见|缺失|缺少|未记录)(?!冲|调|相应|同步|作|做)"     # revenue not reversed
             r"|账面[^，。；]{0,4}(?:未记录|没有记录|无记录|未入账)|未入账|未在(?:序时账|账面)[^，。；]{0,4}记录")
ABSENT = [
    ("账面没有记录", re.compile(_NO_ENTRY),
     re.compile(r'"账面已记录": "否"|序时账中没有|没有对应分录|漏记|未入账|序时账中也没有')),
    ("没有披露", re.compile(r"未(?:充分|恰当|按规定)?披露|没有披露"), re.compile(r"未披露|没有披露")),
    ("记错银行账户", re.compile(r"记入他行|记错(?:了)?(?:银行)?账户|串户"),
     re.compile(r"银行账户记错|串户|记入了")),
    ("没有审核", re.compile(r"(?:无|没有|缺少|缺失|未经)审核|审核(?:人)?(?:信息)?(?:缺失|为空)"),
     re.compile(r"没有审核人|缺少审核")),
]
_SAME_DAY = re.compile(r"同日|同一天|当天|当日")


def _js(records: list[dict]) -> str:
    return json.dumps(records, ensure_ascii=False)


def _clause(text: str, start: int, end: int) -> tuple[str, str]:
    """What stands before and after a figure, up to the next break or figure."""
    a = max([m.end() for m in _BREAK.finditer(text, 0, start)] or [0])
    m = _BREAK.search(text, end)
    return text[a:start], text[end:m.start() if m else len(text)]


def _role(before: str) -> str | None:
    """The last word before a figure that says what it is."""
    last = None
    for m in _ROLE.finditer(before):
        last = m.lastgroup
    return last


def _uses(records: list[dict]) -> list[tuple[float, str]]:
    """(figure, what it is) for every figure of the records."""
    out = []
    for r in records:
        for k, v in r.items():
            if k == "ref":
                continue
            if isinstance(v, (int, float)):
                out.append((abs(float(v)), DIFF if k == "差额" else EFFECT if "影响" in k else OTHER))
                continue
            prev = 0
            for a, b, _, x, _ in grounding.spans(str(v)):
                role = _role(_clause(str(v), a, b)[0][-14:] if prev <= a else "")
                out.append((abs(x), {"diff": DIFF, "effect": EFFECT}.get(role, OTHER)))
                prev = b
    return out


def _figures(text: str, records: list[dict]) -> list[str]:
    uses, out = _uses(records), []
    for a, b, raw, v, tol in grounding.spans(text):
        kinds = {k for x, k in uses if abs(abs(v) - x) <= tol}
        if len(kinds) != 1 or kinds == {OTHER}:
            continue                                   # not there, or there in several senses
        before, after = _clause(text, a, b)
        role = _role(before)
        if role is None or _BY.search(before) or re.match(r"\s*元?的?(?:差|影响)", after):
            continue
        if kinds == {DIFF} and role in ("level", "income"):
            out.append(f"{raw} 在记录中是差额，不是余额或发生额")
        if kinds == {EFFECT} and role == "income":
            out.append(f"{raw} 在记录中是对利润的影响，不是收入金额")
    return out


def _changes(text: str, records: list[dict]) -> list[str]:
    """"From A to B" of two figures that one record has, but not as A → B."""
    out, sp = [], grounding.spans(text)
    for (_, b, raw, v, tol), (a2, _, raw2, w, tol2) in zip(sp, sp[1:]):
        if len(text[b:a2]) > 24 or not _CHANGED.search(text[b:a2]):
            continue
        both = arrow = False
        for r in records:
            src = json.dumps(r, ensure_ascii=False)
            s = grounding.spans(src)
            both |= (any(abs(abs(v) - abs(x[3])) <= tol for x in s)
                     and any(abs(abs(w) - abs(x[3])) <= tol2 for x in s))
            arrow |= any(abs(abs(v) - abs(x[3])) <= tol and abs(abs(w) - abs(y[3])) <= tol2
                         and "→" in src[x[1]:y[0]] for x, y in zip(s, s[1:]))
        if both and not arrow:
            out.append(f"记录没有写由 {raw} 变为 {raw2}，请按记录说明这两个数各是什么")
    return out


def _absences(text: str, records: list[dict]) -> list[str]:
    src, out = _js(records), []
    for part in re.split(r"[，。；;\n]", text):
        if _HEDGE.search(part):
            continue
        for what, said, shown in ABSENT:
            if said.search(part) and not shown.search(src):
                if what == "没有审核" and any(str(r.get("ref")).startswith("JL:") and not r.get("审核")
                                          for r in records):
                    continue
                more = "，反而写明账面已记录" if what == "账面没有记录" and '"账面已记录": "是"' in src else ""
                out.append(f"引用的记录没有写明“{what}”{more}")
        if _SAME_DAY.search(part) and not _SAME_DAY.search(src):
            days = [r["日期"] for r in records if r.get("日期")]
            if len(days) == len(set(days)):
                out.append("引用的记录没有写明是同一天")
    return out


def _parties(records: list[dict]) -> dict[str, set[str]]:
    """Who paid and who was paid, by the full name in the records."""
    out: dict[str, set[str]] = {}
    for r in records:
        name, v = r.get("对方"), grounding.amount(r)
        if name:
            if r.get("流入") or (v or 0) > 0:
                out.setdefault(name, set()).add(_IN)
            if r.get("流出") or (v or 0) < 0:
                out.setdefault(name, set()).add(_OUT)
        for said, side in ((r"(?:收到|客户|购买方|付款方)", _IN), (r"(?:付给(?:个人)?|收款方)", _OUT)):
            for n in re.findall(said + r"“([^”]{2,40})”", str(r.get("说明") or "")):
                out.setdefault(n, set()).add(side)
    return out


def _directions(text: str, records: list[dict]) -> list[str]:
    out = []
    for name, sides in _parties(records).items():
        if len(sides) != 1:
            continue
        n = rf"(?:个人)?[“\"]?{re.escape(name)}"
        paid = re.search(rf"(?:付款对象(?:为|是)?|付给|支付给|支付){n}|向{n}[”\"]?(?:支付|付款|转出|汇出)", text)
        got = re.search(rf"(?:收到|来自){n}", text)
        if sides == {_IN} and paid:
            out.append(f"“{name}”在记录中是客户或付款方，不是收款方")
        if sides == {_OUT} and got:
            out.append(f"“{name}”在记录中是收款方，不是付款方")
    return out


def problems(text: str, records: list[dict]) -> list[str]:
    """What the draft says of its records that they do not say; empty when nothing is clear."""
    return list(dict.fromkeys(_figures(text, records) + _changes(text, records)
                              + _absences(text, records) + _directions(text, records)))


# ----------------------------------------------------------------- for the reviewing agent
_ADVICE = re.compile(r"^(?:但|并|且|故|因此|虽|应|请|还|仍|均|同时)?(?:需|建议|应当|应|请|防止|以防|防范|警惕|排查|追查|核实|核查"
                     r"|检查|关注|复核|结合)")


def statements(title: str, detail: str, most: int = 5) -> list[str]:
    """
    The sentences, without what is only advice: that cannot be in a record. The title goes
    with the first: alone it is a heading, and the reviewer refused headings for saying nothing.
    """
    out = []
    for s in re.split(r"[。；;\n]", detail):
        keep = [p for p in re.split(r"，|(?<!\d),|,(?!\d)", s) if p.strip() and not _ADVICE.match(p.strip())]
        if keep:
            out.append("，".join(p.strip() for p in keep))
    out[:1] = [f"{title.strip()}：{out[0]}" if out else title.strip()]
    if len(out) > most:                                # nothing is dropped unseen
        out = out[:most - 1] + ["；".join(out[most - 1:])]
    return out


def pieces(records: list[dict]) -> list[str]:
    """The records as short numbered originals, so that the reviewer points instead of copying."""
    out = []
    for r in records:
        for k, v in r.items():
            if k == "ref":
                continue
            v = f"{v:,.2f}" if isinstance(v, float) else str(v)
            out += [f"{r['ref']} {k}：{p.strip()}" for p in re.split(r"[；;。]", v) if p.strip()]
    return out
