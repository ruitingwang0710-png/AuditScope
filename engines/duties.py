"""
duties.py - What has to be done after a leak, for whom and by when (V6.0)
=========================================================================
Pure functions over what is known of an incident: whom the file concerns (engines/exposure.py) and
the answers to QUESTIONS. The rules are in data/incident_rules.json with their articles, the days
they are in force and where they were read; the version of the day of discovery counts.

Each duty has a state
  must    a rule asks for it (or, where "firm" is set, this firm's own practice)
  judge   it depends on something a person has to weigh; "why" says what
  ask     a question is still open
  no      it does not apply, and why
and hours only where a rule gives them. "及时" has no figure in the rules, so none is made up: the
firm's own target (setting incident_hours) is shown as such.

It is a list to work through, not legal advice: contracts and the rules of an industry may ask for
more, and whether a rule applies is for the firm's lawyer to say.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from functools import cache

_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data",
                     "incident_rules.json")
MANY = 1_000_000                          # people; from here on an incident is 较大 (report.annex)
HOURS = 4                                 # report.4
DAYS = 30                                 # report.8

YES_NO = {"yes": ("是", "Yes"), "no": ("否", "No")}
QUESTIONS = {   # key: (question, question_en, {answer: (label, label_en)})
    "reach": ("谁可能看到过", "Who may have seen it", {
        "one": ("只有一个确定的收件人", "One known recipient only"),
        "some": ("一些人，说不清是谁", "Some people, not known who"),
        "public": ("任何人（公开的网络）", "Anybody (public on the internet)")}),
    "role": ("处理这些个人信息时，本所是", "For this personal information the firm is", {
        "processor": ("处理者：自己决定查什么、怎么查", "The processor: it decides what to do with it"),
        "entrusted": ("受托人：只按客户的指示处理", "Entrusted: it only does what the client says")}),
    "important": ("涉及重要数据或核心数据吗（看业务约定书或客户的确认）",
                  "Is important or core data involved (see the engagement letter)", YES_NO),
    "loss": ("直接经济损失有 500 万元吗", "Is there a direct loss of 5 million yuan or more", YES_NO),
    "crime": ("有涉嫌犯罪的线索吗", "Are there signs of a crime", YES_NO)}
DUTIES = {   # key: (what, what_en, to whom, to whom_en)
    "contain": ("采取补救措施", "Take remedial measures", "", ""),
    "officer": ("报告本所数据安全负责人", "Tell the firm's data security officer",
                "首席合伙人（主任会计师）", "Managing partner"),
    "client": ("告知客户", "Tell the client", "客户", "Client"),
    "authority": ("通知个人信息保护部门", "Notify the personal information authority",
                  "网信部门等履行个人信息保护职责的部门", "Cyberspace administration or other authority"),
    "persons": ("告知个人", "Notify the individuals", "名单中的个人", "The people concerned"),
    "network": ("网络安全事件报告", "Report as a network security incident",
                "省级网信部门（热线 12387）", "Provincial cyberspace administration (hotline 12387)"),
    "industry": ("向有关主管部门报告", "Report to the competent authorities",
                 "财政等有关主管部门", "Finance and other competent authorities"),
    "police": ("报案", "Report to the police", "公安机关", "Police"),
    "summary": ("总结报告", "Summary report", "原报告渠道", "As the report")}
FIRM = {"officer"}                        # this firm's practice; the rule only says who that is


@cache
def _articles() -> list[dict]:
    with open(_PATH, encoding="utf-8") as f:
        return json.load(f)["articles"]


def cite(key: str, day: dt.date) -> dict | None:
    """The article in the version of that day; None if there was none."""
    d = day.isoformat()
    return next((a for a in _articles() if a["key"] == key and a["from"] <= d
                 and (a["to"] is None or d <= a["to"])), None)


def duties(day: dt.date, people: int | None, personal: bool | None, answers: dict,
           reported: bool | None = None, sensitive: bool = False) -> list[dict]:
    """
    day: of discovery. people: how many the file may concern, at most, None if nobody has looked;
    personal: is there any personal information, None if none was recognised and nobody has
    confirmed that. answers: {question: answer}, open ones left out.
    reported: as a network security incident; False if it was decided not to. sensitive: is there
    anything about somebody's health or bank card. Returns, in the order of DUTIES:
    {"key", "state", "why", "why_en", "basis": [articles], "hours", "days", "firm"}
    """
    reach, role, important, loss, crime = map(answers.get, QUESTIONS)
    out = []

    def add(key, state, why, why_en, basis=(), hours=None, days=None):
        out.append({"key": key, "state": state, "why": why, "why_en": why_en, "hours": hours,
                    "days": days, "firm": key in FIRM,
                    "basis": [a for a in (cite(k, day) for k in basis) if a]})

    add("contain", "must", "立即做，不等查清原因。", "At once, before the cause is known.",
        [*(["pipl.57"] if personal is not False else []), "network.11", "firm.17", "firm.2"])
    add("officer", "must", "由负责人决定报告和告知。", "The officer decides on reports and notices.",
        ["firm.8", "firm.2"])

    basis = ["network.11", "cpa.secrecy"]
    if personal and role == "entrusted":
        basis.insert(0, "pipl.59")
    if personal and role == "entrusted":
        add("client", "must", "客户是处理者，要由它通知主管部门和个人，本所须协助。",
            "The client is the processor and has to notify; the firm has to help.", basis)
    elif reach is None:
        add("client", "ask", "先回答“谁可能看到过”。", "First say who may have seen it.", basis)
    elif reach == "one":
        add("client", "judge", "对客户的权益造成危害的必须告知；没有造成危害的，看业务约定书怎么约定。",
            "Required if the client's rights are harmed; if not, see the engagement letter.", basis)
    else:
        add("client", "must", "不能排除对客户权益的危害，客户是利害关系人。",
            "Harm to the client cannot be ruled out, and it is the one concerned.", basis)

    for key, more in (("authority", []), ("persons", ["small.16"])):
        basis = ["pipl.57", *more]
        if personal is None:
            add(key, "ask", "没有认出个人信息，须由人确认：请核对文件，填写另外涉及多少人（没有就填 0）。",
                "Nobody was recognised, which a person has to confirm: look at the file and enter "
                "how many more people it concerns (0 if none).", basis)
        elif not personal:
            add(key, "no", "没有发现个人信息。", "No personal information was found.")
        elif role is None:
            add(key, "ask", "先回答本所是处理者还是受托人。",
                "First say whether the firm is the processor.", basis)
        elif role == "entrusted":
            add(key, "judge", "通知的义务在客户，本所协助；约定由本所通知的除外。",
                "The client's duty, with the firm's help, unless it was agreed otherwise.",
                ["pipl.59", *basis])
        elif key == "authority":
            add(key, "must", "发生或可能发生泄露就要通知，与人数无关。",
                "For an actual or possible leak, whatever the number of people.", basis)
        else:
            why = "要通知；补救措施能有效避免危害的可以不通知，须写明理由并由另一人同意。"
            why_en = ("Required, unless the measures effectively avoid harm: then give the reason, "
                      "and a second person agrees.")
            if sensitive:
                basis.append("pipl.28")
                why += "其中有医疗健康或金融账户信息，属于敏感个人信息，泄露后容易造成危害。"
                why_en += (" It has sensitive information, on health or bank cards, which easily "
                           "does harm once it is out.")
            add(key, "must", why, why_en, basis)

    basis = ["report.4", "report.annex", "report.7"]
    if not cite("report.4", day):
        add("network", "no", "发现时这个办法还没有施行。", "Not yet in force on the day of discovery.")
    elif (people or 0) >= MANY or loss == "yes":
        add("network", "must", "达到“较大”事件的标准。", "It meets the grade 'fairly serious'.", basis,
            hours=HOURS)
    elif important == "yes":
        add("network", "judge", "重要数据泄露是否构成“较严重威胁”，由负责人判断；先按 4 小时准备。",
            "Whether it is a serious threat is for the officer to judge; prepare for 4 hours.",
            basis, hours=HOURS)
    elif None in (people, important, loss):
        add("network", "ask", "够不够“较大”事件，要看涉及多少人、有没有重要数据、损失多大。",
            "The grade depends on the number of people, on important data and on the loss.",
            basis, hours=HOURS)
    else:
        add("network", "no", f"不到“较大”事件：涉及 {people:,} 人（标准是 {MANY:,} 人），没有重要数据，"
            "损失不到 500 万元。", f"Below 'fairly serious': {people:,} people (of {MANY:,}), no "
            "important data, a loss under 5 million yuan.", basis)

    if important is None:
        add("industry", "ask", "先回答是否涉及重要数据或核心数据。",
            "First say whether important or core data is involved.", ["firm.17", "firm.2"])
    elif important == "yes":
        add("industry", "must", "重要数据或核心数据泄露。", "Important or core data leaked.",
            ["firm.17", "firm.2", "network.11"])
    else:
        add("industry", "no", "没有重要数据或核心数据。", "No important or core data.",
            ["firm.17"])

    if crime is None:
        add("police", "ask", "先回答有没有涉嫌犯罪的线索。", "First say whether there are signs of a crime.",
            ["network.11", "report.4"])
    elif crime == "yes":
        add("police", "must", "有涉嫌犯罪的线索。", "There are signs of a crime.",
            ["network.11", "report.4"])
    else:
        add("police", "no", "没有涉嫌犯罪的线索。", "No signs of a crime.", ["network.11"])

    state = next(d["state"] for d in out if d["key"] == "network")
    if state == "no" or reported is False:
        add("summary", "no", "没有按网络安全事件报告，不需要；结案时写内部总结。",
            "Not reported as a network security incident; the firm sums up on closing the case.")
    else:
        add("summary", state, "报告过的，处置结束后 30 日内交总结。",
            "If it was reported: within 30 days after it has been dealt with.", ["report.8"],
            days=DAYS)
    return out


def deadline(duty: dict, found_at: dt.datetime, target: int, handled_at: dt.datetime | None
             ) -> tuple[dt.datetime | None, bool]:
    """(until when, does a rule say so). target: the firm's own hours; handled_at: when the other
    duties were settled, None if they are not."""
    if duty["state"] == "no":
        return None, False
    if duty["days"]:
        return handled_at and handled_at + dt.timedelta(days=duty["days"]), True
    if duty["hours"]:
        return found_at + dt.timedelta(hours=duty["hours"]), True
    return found_at + dt.timedelta(hours=target), False
