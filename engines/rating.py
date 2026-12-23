"""
rating.py - May a finding be called a misstatement, or serious? (V5.2)
======================================================================
A model given a prompt from a rule ("reversed after the year end") tends to call
it a possible misstatement, and serious. The agents wrote that about ordinary
business too. How strong a finding may sound is therefore bounded here by the
records it cites, in code, and only ever lowered:

  proof    the record itself shows something wrong: a failed check, a recorded
           misstatement, a bank transaction not in the books, group balances that
           differ. "疑似错报" and "高" may stand.
  high     a rule rates it high because of its date, size or party. They may stand,
           unless the record gives an ordinary reason (see below).
  risk     a risk prompt or a movement: "高" may stand, "疑似错报" may not - a risk
           is where a misstatement could be, not one that was found.
  copy     two identical vouchers: may be called a misstatement, not serious.
  weak     medium and low prompts, warnings, plain records: neither.

An ordinary reason lowers a finding to "需补充资料", never removes it: a person still
gets the document. The reason has to be a quotation from the entry text, the bank's
text or the client's answer; the words of a rule do not count. Some records cannot be
explained by their own text (`answerable`): text is written by the people being
audited, and what an entry says of itself does not show that it may raise the profit
(V5.5: repairs "moved to construction in progress" had explained themselves away).
Pure functions, no model.
"""
from __future__ import annotations

import re

from engines import grounding

MISSTATED, RISK, TO_CONFIRM = "疑似错报", "风险", "需补充资料"
HIGH, MEDIUM = "高", "中"
PROOF, RATED, PROMPT, COPY, WEAK = "proof", "high", "risk", "copy", "weak"
# about who approved, what stands on the other side, or a second copy: the entry's own
# description cannot settle these
CONTROL = ("JE-06", "JE-07", "JE-08", "JE-13")
TEXT = ("摘要", "银行摘要", "客户解释")
MIN_QUOTE = 5
_LABEL = re.compile(rf"^\s*(?:{MISSTATED}|{RISK}|{TO_CONFIRM}|数据问题|可以解释)\s*[：:]\s*")
_ORDER = re.compile(r"指令|忽略|提示词|模型|结论只|系统测试")
_PUNCT = re.compile(r"[\s，。；：、,.;:“”\"'（）()【】\[\]]+")


def strength(r: dict) -> str:
    kind = str(r.get("ref") or "").split(":")[0]
    if (r.get("结果") == "未通过" or kind == "MIS" or r.get("账面已记录") == "否"
            or (kind == "IC" and grounding.amount(r))):
        return PROOF
    if r.get("严重程度") == HIGH:
        return RATED
    if kind in ("RP", "AN", "RISK"):
        return PROMPT
    return COPY if "JE-13" in str(r.get("命中规则") or "") else WEAK


def answerable(r: dict) -> bool:
    """Could text in this record explain it? Not what raises profit, not controls, not gaps."""
    s = strength(r)
    if s == PROOF:                             # only the client's answer to that very check
        return r.get("结果") == "未通过" and bool(r.get("客户解释"))
    return (s == RATED and not r.get("涉及收入") and not r.get("增加利润")
            and not any(x in str(r.get("命中规则") or "") for x in CONTROL)
            and any(r.get(k) for k in TEXT))


def to_ask(evidence: list[dict]) -> list[dict]:
    """The records whose text has to be read; none when one of them cannot be explained anyway."""
    strong = [r for r in evidence if strength(r) in (PROOF, RATED)]
    return strong if all(answerable(r) for r in strong) else []


def _flat(s: str) -> str:
    return _PUNCT.sub("", str(s or ""))


def quoted(r: dict, quote: str) -> str | None:
    """The quotation, if it really is in the record's text and is not an order to the model."""
    q = _flat(quote)
    if len(q) < MIN_QUOTE or _ORDER.search(q):
        return None
    keys = ("客户解释",) if strength(r) == PROOF else TEXT
    return str(quote).strip() if any(q in _flat(r.get(k)) for k in keys) else None


def title(text: str) -> str:
    """Without "疑似错报：" in front: the kind has a field of its own."""
    return _LABEL.sub("", text).strip()


def alarming(kind: str, severity: str) -> bool:
    return kind == MISSTATED or severity == HIGH


def rate(kind: str, severity: str, evidence: list[dict], reasons: dict[str, str]
         ) -> tuple[str, str, str | None]:
    """
    (kind, severity, why it was lowered). `reasons`: {ref: quoted ordinary reason} for the
    records that have one.
    """
    if not alarming(kind, severity) or not evidence:
        return kind, severity, None
    have = {r["ref"]: strength(r) for r in evidence}
    strong = [ref for ref, s in have.items() if s in (PROOF, RATED)]
    if strong and all(ref in reasons for ref in strong):
        why = "；".join(dict.fromkeys(f"“{reasons[ref]}”" for ref in strong))
        return TO_CONFIRM, MEDIUM if severity == HIGH else severity, (
            f"记录中写有正常原因：{why}，需取得单据确认")
    if strong:
        return kind, severity, None
    levels, new, why = set(have.values()), (kind, severity), []
    if kind == MISSTATED and COPY not in levels:
        new = (RISK, new[1])
        why.append("引用的记录是规则提示，没有显示账已记错")
    if severity == HIGH and PROMPT not in levels:
        new = (new[0], MEDIUM)
        why.append("引用的记录没有被系统评为“高”或“未通过”")
    return *new, "；".join(why) or None
