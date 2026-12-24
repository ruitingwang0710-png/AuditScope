"""
reading.py - Does a draft say of a figure what the record says of it? (V5.3)
============================================================================
grounding.py finds a figure in the cited records. That is not enough: "the
opening balance is 18,000" passes when 18,000 is the difference between two
balances, and "not in the books" passes with any amount beside it. Read by
hand, that was how the agents were wrong most often, and the reviewing agent
agreed with nearly all of it.

Six readings can be compared without a model, because the records are written
by this program's own engines and use a small set of words:

  figure     a difference called a balance; an effect on profit called revenue; a new
             balance called an increase (V5.5)
  change     "from A to B" where the record has no A → B
  absence    "not in the books", "not disclosed", "same day" ... said of records
             that do not say it
  direction  a party that paid called one that was paid
  owner      a figure of one account or company given to another (V5.5)
  order      money in and out again told the other way round (V5.5)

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
_BY_HOW_MUCH = re.compile(r"(?P<w>增加|减少|上升|下降|增长|下滑|降低)(?:了|额|约|金额|幅度|为|是)*\s*$")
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
_NO_INVOICE = re.compile(r"未找到[^；\"]*发票")          # "the journal lacks the invoice to ..." (V5.5)
# "there is nothing unbooked" does not say that something is unbooked (V5.5)
_DENIED = re.compile(r"(?:无|没有|不存在|未发现|未见|并非|不是|不属于)(?:任何|其他|明显|重大)?$")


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


def _amounts_of_change(text: str, records: list[dict]) -> list[str]:
    """"Increased by 20 million" where the record has 15 million → 20 million (+5 million) (V5.5)."""
    sides, others, out = [], [], []
    for r in records:
        src = json.dumps({k: v for k, v in r.items() if k != "ref"}, ensure_ascii=False)
        s = grounding.spans(src)
        side = {i for i, (x, y) in enumerate(zip(s, s[1:])) if "→" in src[x[1]:y[0]]}
        for i, x in enumerate(s):
            (sides if i in side or i - 1 in side else others).append(abs(x[3]))
    for a, _, raw, v, tol in grounding.spans(text):
        m = _BY_HOW_MUCH.search(text[max(0, a - 12):a])
        if (m and any(abs(abs(v) - x) <= tol for x in sides)
                and not any(abs(abs(v) - x) <= tol for x in others)):
            out.append(f"{raw} 在记录中是变动前或变动后的金额，不是{m['w']}的金额")
    return out


def _absences(text: str, records: list[dict]) -> list[str]:
    src, out = _js(records), []
    for part in re.split(r"[，。；;\n]", text):
        if _HEDGE.search(part):
            continue
        for what, said, shown in ABSENT:
            if (any(not _DENIED.search(part[:m.start()]) and not (
                        "发票" in part[m.end():] and _NO_INVOICE.search(src))
                    for m in said.finditer(part)) and not shown.search(src)):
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


_ROUND = re.compile(r"\d{4}-\d\d-\d\d (流入|流出).*?\d{4}-\d\d-\d\d (流入|流出)同额")
_GONE, _CAME = r"流出|支付|付给|付出|转出|汇出|付款", r"流入|收到|收回|转入|汇入|收款"
_THEN = r"仅?(?:相?隔|间隔|时隔)|随后|随即|之后|其后|后即|次日|\d ?[天日](?:后|内)"


def _orders(text: str, records: list[dict]) -> list[str]:
    """Money that came in and went out again, told as money that went out and came back (V5.5)."""
    known = {m[1] for r in records for m in [_ROUND.search(str(r.get("说明") or ""))] if m}
    if len(known) != 1:
        return []
    first = known.pop()
    a, b = (_CAME, _GONE) if first == "流出" else (_GONE, _CAME)          # the wrong way round
    for s in _cut(plain(text), "。；;\n"):
        m = re.search(rf"(?:{a}).*?(?:{_THEN}).*?(?:{b})", s)
        if m and not re.search(b, s[:m.start()]):
            return [f"记录写的是先{first}、后{'流出' if first == '流入' else '流入'}，与正文的先后相反"]
    return []


def _companies(records: list[dict]) -> set[str]:
    """The companies the records themselves name."""
    out = {r[k] for r in records for k in ("公司", "对方", "往来单位", "公司甲", "公司乙") if r.get(k)}
    for r in records:
        out |= {x for x in re.findall(r"“([^”]{4,40})”", str(r.get("说明") or "")) if x.endswith("公司")}
        out |= {x.strip() for x in re.split(r"[↔/]| 对 | 售予 | ", str(r.get("项目") or ""))
                if x.strip().endswith("公司")}
    return out


def _owners(text: str, records: list[dict], lines: dict[str, str]) -> list[str]:
    """
    "Cash increased by 250,000" where every record with that figure is about total assets, or
    names another company (V5.5). `lines`: account or statement line -> its statement line.
    Only when the records do name another one: a record with an account number alone says nothing.
    """
    if not lines:
        return []
    names = re.compile("|".join(sorted(map(re.escape, lines), key=len, reverse=True)))
    same = lambda a, b: a in b or b in a or lines[a] == lines[b]     # noqa: E731
    src = [json.dumps({k: v for k, v in r.items() if k != "ref"}, ensure_ascii=False)
           for r in records]
    sums = [[abs(x[3]) for x in grounding.spans(s)] for s in src]
    firms, out = _companies(records), []
    for part in (p for s in _cut(plain(text), "。；;\n") for p in _cut(s, "，,")):
        for a, b, raw, v, tol in grounding.spans(part):
            have = [s for s, xs in zip(src, sums) if any(abs(abs(v) - x) <= tol for x in xs)]
            if not have or (raw.isdigit() and names.match(part[b:].lstrip())):   # "6001 主营业务收入"
                continue
            said = names.findall(part[:a])
            others = [names.findall(s) for s in have]
            if said and all(o and not any(same(said[-1], x) for x in o) for o in others):
                out.append(f"{raw} 在记录中是“{others[0][0]}”的金额，不是“{said[-1]}”的")
            firm = max(((part.rfind(k, 0, a) + len(k), k) for k in firms if k in part[:a]),
                       default=(0, None))[1]
            if firm and not any(firm in s for s in have):
                out.append(f"{raw} 所在的记录没有提到“{firm}”")
    return out


def problems(text: str, records: list[dict], lines: dict[str, str] | None = None) -> list[str]:
    """What the draft says of its records that they do not say; empty when nothing is clear."""
    return list(dict.fromkeys(_figures(text, records) + _changes(text, records)
                              + _amounts_of_change(text, records)
                              + _absences(text, records) + _directions(text, records)
                              + _orders(text, records) + _owners(text, records, lines or {})))


# ----------------------------------------------------------------- for the reviewing agent
# "应" is "should", but not in the names of accounts: sentences that began with 应收账款 were
# taken for advice and never reviewed (V5.5)
_ADVICE = re.compile(r"^(?:但|并|且|故|因此|虽|应(?![收付交计缴])|请|还|仍|均|同时)?"
                     r"(?:需|建议|应当|应(?![收付交计缴])|请|防止|避免|以免|确保|以防|防范|警惕|排查|追查|核实|核查"
                     r"|检查|关注|复核|结合)")
# only after an advice in the same sentence: "核实付款原因，确认费用真实性"; not "确认收入 300,000".
# "or else revenue is incomplete" is why the advice is given (V5.6)
_MORE = re.compile(r"^(?:并|以|以便|从而)?(?:否则|确认|补提|补充|取得|获取|追踪|更正|调整|评估|查明|了解|询问|判断|明确|落实|函证)(?!.*\d)")
# "the data is seriously inconsistent": an opinion on the facts told before it, in no record (V5.5)
_JUDGEMENT = re.compile(r"^(?:该|此|上述|相关|以上|整体)?(?:数据|账务|账目|核算|存在|可能存在|涉及|构成)"
                        r"[^\dA-Za-z，。；：“”]{0,12}(?:不一致|错误|风险|异常|存疑|嫌疑|可疑|隐患)$")
# "it may be A, B or C" says that nobody knows which: no record can hold it (V5.6). One cause
# alone is a claim, even with "may"
_GUESS = re.compile(r"^(?:也|还|均|都)?可能(?:[^\dA-Za-z，。；：“”]{2,40})或(?!有)[^\dA-Za-z，。；：“”]{2,30}$")
_OF_THE_DRAFT = re.compile(r"(?:前述|上述|已有|现有|之前的?|已写的?)结论")          # not about the records
_ONE = r"(?<![A-Za-z0-9])[A-Z]{1,4}:[A-Za-z0-9_\-]+(?::\d+)?"
_CITED = rf"{_ONE}(?:\s*[、,，/;；和及与至]\s*{_ONE})*"


def plain(text: str) -> str:
    """Without the record numbers: that they exist and are cited is checked in code."""
    text = re.sub(rf"[（(]\s*(?:见|引用|来源|ref)?[:：]?\s*{_CITED}\s*[）)]", "", text)
    text = re.sub(rf"{_CITED}\s*(?:均|都|分别|同时)?(?:显示|指出|提示|表明)[，,:：]?\s*", "", text)
    return re.sub(_CITED, "记录", text)


def _cut(text: str, marks: str) -> list[str]:
    """Cut at these marks, but not inside brackets nor between the digits of a number."""
    out, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        depth = max(0, depth + (ch in "（(") - (ch in "）)"))
        if ch in marks and not depth and not (ch == "," and text[i - 1:i].isdigit()
                                              and text[i + 1:i + 2].isdigit()):
            out.append(text[start:i])
            start = i + 1
    return [p.strip() for p in out + [text[start:]] if p.strip()]


def statements(title: str, detail: str, most: int = 5) -> list[str]:
    """
    The sentences, without what is only advice: that cannot be in a record. The title goes
    with the first: alone it is a heading, and the reviewer refused headings for saying nothing.
    """
    out = []
    for s in _cut(detail, "。；;\n"):
        keep, advice = [], False
        for p in _cut(s, "，,"):
            bare = plain(p).strip()
            advice = bool(_ADVICE.match(bare)) or (advice and bool(_MORE.match(bare)))
            if bare and not advice and not _OF_THE_DRAFT.search(bare):
                keep.append(p)
        if keep:
            out.append("，".join(keep))
    out[:1] = [f"{title.strip()}：{out[0]}" if out else title.strip()]
    if len(out) > most:                                # nothing is dropped unseen
        out = out[:most - 1] + ["；".join(out[most - 1:])]
    return out


def judges(said: str) -> bool:
    """Only an opinion on what was said before it: no figure, no date, nobody named."""
    said = plain(said).strip()
    return bool(_JUDGEMENT.match(said) or _GUESS.match(said)) and "公司" not in said


def cut_off(text: str) -> str | None:
    """
    The last words of a text that breaks off: a bracket or quotation left open, or no mark at
    the end (V5.6). A straight quotation mark inside a JSON string ends the string.
    """
    text = text.strip()
    if text and (text[-1] not in "。！？；.!?;”’」』）)…" or any(
            text.count(a) != text.count(b) for a, b in ("“”", "（）", "「」"))):
        return text[-12:]
    return None


def _named(text: str) -> list[tuple[str, float, float]]:
    """(what stands before it, figure, tolerance): "客户报表 4,450,000.00"; "及" goes on with the last."""
    out, prev = [], 0
    for a, b, _, v, tol in grounding.spans(text):
        name = re.sub(r"(?:分别|显示|为|是|达|约|共|有|计)+$", "",
                      flat(re.split(r"[，,；;。（(]", text[prev:a])[-1]))
        out.append((out[-1][0] if out and name in ("", "及", "和", "与", "或", "元及", "元和")
                    else name, abs(v), tol))
        prev = b
    return out


def repeats(words: str, said: str) -> bool:
    """
    The words quoted against a statement only say what it says: "差额：18,000.00" and "差额 1.8 万".
    Not when they give a name another figure than the statement does, or another count: "客户报表
    4,450,000" against "客户报表为 5,000,000，映射结果为 4,450,000", "1 张" against "9 张".
    """
    def rest(t):
        for a, b, *_ in reversed(grounding.spans(t)):
            t = t[:a] + " " + t[b:]
        return t
    if re.search(r"[\-−]\s*\d", words) and re.search(r"多计|多记|虚增|增加|高于|大于", said):
        return False                                   # here the sign is the contradiction
    theirs = _named(said)
    for name, v, _ in _named(words):
        same = [(x, tol) for n, x, tol in theirs
                if min(len(n), len(name)) > 1 and (name in n or n in name)]
        if same and not any(abs(v - x) <= max(tol, 0.005) for x, tol in same):
            return False
    have = [(x, tol) for _, x, tol in theirs]
    sums = [abs(x[3]) for x in grounding.spans(words)]
    texts = [flat(t) for t in re.split(r"[\s：:，,、（）()+\-−]+", rest(words)) if flat(t)]
    whole = set(re.findall(r"\d+", said))
    return (all(any(abs(v - y) <= max(tol, 0.005) for y, tol in have) for v in sums)
            and all(t in whole if t.isdigit() else t in flat(said) or t in ("元", "万元")
                    for t in texts))


def flat(text) -> str:
    """For comparing quotations: without spaces, punctuation and the commas of figures."""
    return re.sub(r"[\s，。；：、,;:“”\"'‘’（）()【】\[\]]+", "", str(text or ""))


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
