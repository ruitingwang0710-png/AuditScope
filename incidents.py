"""
incidents.py - What is done about a file that got out (V6.0)
=============================================================
V5.9 tells which export a found file comes from. From that moment the time runs: whom to tell, by
when, and who decides that somebody need not be told. An incident is worked through in steps:

  report    found when and where. The same moment prompts DS-09: how the file got out is looked
            into there (security_cases.py), what follows from it is done here. If the file turns
            up again meanwhile, that belongs to the same incident
  assign    who deals with it
  answer    what the duties depend on (engines/duties.py), and how many people are concerned
  done      a duty is met: when and how
  skip      it need not be: the reason, which a second person accepts or not (agree)
  hold      stops the exports of a person or from an engagement, until release
  close     the cause and what will change, by somebody who has not worked on it

Whoever exported the file can report it, but takes no part in what follows. A new answer or
another find undoes the decisions to leave something out: they were taken on other facts.

Nothing is overwritten. An incident is the sum of its steps in the registry, and each step is a
signed row of the access log as well (check). No name of a person concerned is kept, only how
many: everybody who has the workspace folder can read the registry.

A drill (演练) goes the same way, but prompts nothing and stops nothing, and whoever exported the
file may take part.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import secrets
from contextlib import contextmanager
from zoneinfo import ZoneInfo

import access
import exports as X
import registry
from engines import duties as D
from engines import notices as N
from engines.exposure import everybody
from protect import MIN_REASON

EVENT = "incident step"
STEPS = {   # step: (label, label_en)
    "report": ("登记发现", "Found"), "assign": ("指定负责人", "Assigned"),
    "answer": ("更新事实", "Facts"), "note": ("记录进展", "Note"),
    "done": ("办理完成", "Done"), "skip": ("决定不办理", "Left out"),
    "agree": ("同意不办理", "Agreed"), "refuse": ("不同意，须办理", "Not agreed"),
    "hold": ("暂停导出", "Exports stopped"), "release": ("解除暂停", "Released"),
    "close": ("结案", "Closed"), "reopen": ("重新打开", "Reopened")}
COLS = ["step_id", "number", "at", "username", "step", "data"]
# a sure sign of personal information. A bank account may be a company's
PERSONAL = ["people", "team", "cn_id", "bank_card", "certificate", "mobile", "email"]
SENSITIVE = ["health", "bank_card"]                       # named in 个人信息保护法 第二十八条
_FMT = "%Y-%m-%d %H:%M:%S"
_LOGGED = re.compile(r"; ([0-9a-f]{32})$")


# ----------------------------------------------------------------- reading
def _digest(row: dict) -> str:
    text = json.dumps([row[k] for k in COLS[1:]], ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def _rows(c) -> list[dict]:
    return [dict(zip(COLS, r)) for r in c.execute(
        f"SELECT {', '.join(COLS)} FROM incident_steps ORDER BY step_id")]


def _sum(rows: list[dict]) -> dict[str, dict]:
    """{number: the incident as its steps have made it}. What somebody has written into the table
    past the program and makes no sense is left out: check names it, and exports go on."""
    out: dict[str, dict] = {}
    for r in rows:
        try:
            d = json.loads(r["data"])
            if r["step"] == "report" and r["number"] not in out:
                out[r["number"]] = {
                    "number": r["number"], **{k: d[k] for k in (
                        "export", "exporter", "eng_key", "drill", "found_at")},
                    "opened_at": r["at"], "opened_by": r["username"], "finds": [], "steps": [],
                    "handler": None, "answers": {}, "more": None, "part": None, "whole": None,
                    "settled": {}, "again": {}, "holds": {}, "closed": None}
            _apply(out[r["number"]], r["step"], d, {"by": r["username"], "at": r["at"]},
                   r["step_id"])
            out[r["number"]]["steps"].append({**r, "data": d})
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return out


def _apply(x: dict, step: str, d: dict, who: dict, step_id: int) -> None:
    if step in ("report", "answer"):
        if step == "report":
            x["finds"] = sorted([*x["finds"], {**d, **who}], key=lambda y: y["found_at"])
            x["found_at"] = x["finds"][0]["found_at"]     # the time runs from the first one
            if d["part"]:
                x["part"] = {k: max(n, (x["part"] or {}).get(k, 0)) for k, n in d["part"].items()}
        else:
            x["answers"].update({q: a for q, a in d.get("answers", {}).items()
                                 if D.QUESTIONS[q][2][a]})
            x.update({k: d[k] for k in ("more", "part", "whole") if k in d})
        for k in [k for k, s in x["settled"].items() if s["how"] == "skip"]:
            x["settled"].pop(k)
            x["again"][k] = "facts"
    elif step == "assign":
        x["handler"] = d["to"]
    elif step in ("done", "skip"):
        x["settled"][d["duty"]] = {"how": step, "text": d["text"], "agreed": None, **who,
                                   "when": d.get("when") or who["at"]}
        x["again"].pop(d["duty"], None)
    elif step == "agree":
        x["settled"][d["duty"]].update(agreed=who["by"], agreed_at=who["at"])
    elif step == "refuse":
        x["settled"].pop(d["duty"])
        x["again"][d["duty"]] = "refused"
    elif step == "hold":
        x["holds"][step_id] = {"user": d["user"], "eng_key": d["eng_key"], "text": d["text"],
                               **who}
    elif step == "release":
        x["holds"].pop(d["hold"])
    elif step == "close":
        x["closed"] = {"cause": d["cause"], "lessons": d["lessons"], **who}
    elif step == "reopen":
        x["closed"] = None


def listing(reg, me: str | None = None) -> list[dict]:
    """All incidents, the newest first; me: those that this person can see."""
    with reg._con() as c:
        out = list(reversed(_sum(_rows(c)).values()))
        seen = {k: access.overseers(c, k) for k in {x["eng_key"] for x in out}} if me else {}
    return [x for x in out if not me or me in seen[x["eng_key"]]]


def check(reg) -> list[tuple[str, str]]:
    """(number, problem): where the steps are not as the signed log has them."""
    with reg._con() as c:
        have = {(r["number"], _digest(r)) for r in _rows(c)}
    said = {(r["object"], m[1]) for r in reg.access_log(limit=None) if r["event"] == EVENT
            and (m := _LOGGED.search(r["detail"] or ""))}
    odd = {n: "missing" for n, _d in said - have} | {n: "changed" for n, _d in have - said}
    return sorted(odd.items())


def hold_on(reg, username: str, eng_key: int | None) -> dict | None:
    """What stops the exports of this person or from this engagement."""
    for x in listing(reg):
        for h in x["holds"].values() if not x["drill"] else ():
            if h["user"] == username or h["user"] is None and h["eng_key"] == eng_key:
                return {**h, "number": x["number"]}
    return None


# ----------------------------------------------------------------- what follows from it
def figures(x: dict, export: dict | None) -> dict:
    """How many people it concerns, with "team" of the firm's own staff among them: "least", those
    in what was found; "most", those in the whole export, which may have got out as well. None:
    nobody has looked. personal, sensitive: is there any such information; personal is None if none
    was recognised and nobody has confirmed it."""
    part, whole, more = x["part"], x["whole"], x["more"] or 0
    if whole is None and export:
        whole = X.scope(export)
    known = [s for s in (part, whole) if s is not None]
    said = x["more"] is not None                          # 0 people is an answer, too
    return {"part": part, "whole": whole,
            "least": everybody(part) + more if part else more or None,
            "most": max(map(everybody, known), default=0) + more if known or said else None,
            "team": max((s.get("team", 0) for s in known), default=0),
            "personal": more > 0 or any(s.get(k) for s in known for k in PERSONAL)
            or (False if said else None),
            "sensitive": any(s.get(k) for s in known for k in SENSITIVE)}


def _utc(at: dt.datetime, tz: str) -> str:
    return at.replace(tzinfo=ZoneInfo(tz)).astimezone(dt.timezone.utc).strftime(_FMT)


def _duties(x: dict, export: dict | None, tz: str) -> list[dict]:
    f, s = figures(x, export), x["settled"].get("network")
    return D.duties(access.local(x["found_at"], tz).date(), f["most"], f["personal"],
                    x["answers"], False if s and s["agreed"] else None, f["sensitive"])


def duties(x: dict, export: dict | None, settings: dict) -> list[dict]:
    """The duties with what was done about them: "status"
      no      does not apply             ask      an answer is still missing
      open    to be done                 waits    left out, a second person has to agree
      done                               skipped  left out, and agreed
    "due" and "late" in local time, "legal": the rule gives the time, "settled", "again": why a
    decision no longer stands."""
    tz, out = settings["timezone"], []
    all_, now = _duties(x, export, tz), access.local(registry._utc_now(), tz)
    for d in all_:
        s = x["settled"].get(d["key"])
        status = ("done" if s and s["how"] == "done" else "no" if d["state"] == "no" else
                  "ask" if d["state"] == "ask" else "open" if not s else
                  "skipped" if s["agreed"] else "waits")
        out.append({**d, "status": status, "settled": s, "again": x["again"].get(d["key"])})
    rest = [d for d in out if d["key"] != "summary"]
    ended = None if any(d["status"] in ("ask", "open", "waits") for d in rest) else max(
        access.local(d["settled"].get("agreed_at") or d["settled"]["when"], tz)
        for d in rest if d["settled"])
    for d in out:
        d["due"], d["legal"] = D.deadline(d, access.local(x["found_at"], tz),
                                          settings["incident_hours"], ended)
        at = access.local(d["settled"]["when"], tz) if d["status"] == "done" else now
        d["late"] = bool(d["due"]) and at > d["due"] and d["status"] not in ("no", "skipped")
    return out


def _worked(x: dict) -> set[str]:
    """Who has dealt with it, as far as closing it is concerned."""
    return {s["username"] for s in x["steps"] if s["step"] in ("done", "skip")} | {x["handler"]}


def to_do(x: dict, export: dict | None, settings: dict) -> list[tuple[str, str]]:
    """(what, what_en) that stands in the way of closing it."""
    ds = {k: [D.DUTIES[d["key"]] for d in duties(x, export, settings) if d["status"] == k]
          for k in ("ask", "open", "waits")}
    out = []
    if not x["handler"]:
        out.append(("指定负责人", "assign it to somebody"))
    if ds["ask"]:
        out.append(("回答影响义务的问题", "answer the questions the duties depend on"))
    for k, zh, en in (("open", "办理", "deal with"), ("waits", "由另一人同意不办理", "agree to leave out")):
        out += [(f"{zh}：{d[0]}", f"{en}: {d[1]}") for d in ds[k]]
    if x["holds"]:
        out.append(("解除暂停导出", "release the exports"))
    return out


def label(step: str) -> tuple[str, str]:
    """Its name. A later version on the same folder may write steps that this one does not know."""
    return STEPS.get(step, (step, step))


def describe(s: dict) -> tuple[str, str]:
    """What a step says, for the history."""
    d, step = s["data"], s["step"]
    if step == "report":
        return (f"{d['export']}：{d['where']}" + (f"（{d['file']}）" if d["file"] else ""),
                f"{d['export']}: {d['where']}" + (f" ({d['file']})" if d["file"] else ""))
    if step == "assign":
        return d["to"], d["to"]
    if step == "answer":
        said = [(q, D.QUESTIONS[q]) for q in d.get("answers", {})]
        both = [[f"{x[i]}{colon}{x[2][d['answers'][q]][i]}" for q, x in said]
                for i, colon in enumerate(("：", ": "))]
        for k, zh, en in (("part", "发现的部分涉及人数（已核对姓名）", "People in what was found, checked"),
                          ("whole", "整份文件涉及人数（已核对姓名）", "People in the whole file, checked"),
                          ("more", "另外涉及人数", "More people")):
            if k in d:
                n = d[k] if k == "more" else everybody(d[k])
                both[0].append(f"{zh}：{n:,}")
                both[1].append(f"{en}: {n:,}")
        return "；".join(both[0]), "; ".join(both[1])
    if step in ("hold", "release"):
        who = d.get("user")
        return f"{who or '这个项目'}：{d['text']}", f"{who or 'the engagement'}: {d['text']}"
    if step == "close":
        return (f"原因：{d['cause']}；教训和改进：{d['lessons']}",
                f"Cause: {d['cause']}; lessons: {d['lessons']}")
    text = d.get("text", "")
    if "duty" in d:
        zh, en = D.DUTIES[d["duty"]][:2]
        return (f"{zh}：{text}", f"{en}: {text}") if text else (zh, en)
    return text, text


def facts(x: dict, export: dict, settings: dict, engagement: str, found: dict | None = None,
          struck=()) -> dict:
    """What the drafts are written from (engines/notices.py). found: from exports.concerns, for the
    list of people in the letter to the client; struck: what in it is no name."""
    tz, f = settings["timezone"], figures(x, export)

    def when(at):
        return f"{access.local(at, tz):%Y-%m-%d %H:%M}"

    def said(d):
        s = d["settled"]
        return s and f"{when(s['when'])} {s['by']}：{s['text']}" + (
            f"（{s['agreed']} 同意）" if s["agreed"] else "")

    known = [s for s in (f["part"], f["whole"]) if s and f["personal"] is not False]
    kinds = [k for k in N.KINDS if any(s.get(k) for s in known)]
    ended, measures = x["closed"], []
    if x["settled"].get("contain", {}).get("how") == "done":
        measures.append(f"【请核对：{x['settled']['contain']['text']}】")
    if any(s["step"] == "hold" for s in x["steps"]):
        measures.append("暂停有关人员从审计系统导出资料")
    names = {n: ["people", *(k for k in ("money", "pay", "health") if n in found[k])]
             for n in sorted(found["people"]) if n not in struck} if found else None
    return {
        **{k: x[k] for k in ("number", "drill", "export", "exporter", "handler", "answers")},
        **{k: f[k] for k in ("least", "most", "team", "personal")},
        "content": export["content"], "rows": export["rows"], "engagement": engagement,
        "found_rows": (f["part"] or {}).get("rows", 0),
        "made": when(export["at"]), "purpose": X.PURPOSES[export["purpose"]][0]
        + (f"：{export['note']}" if export["note"] else ""),
        "found": when(x["found_at"]), "where": x["finds"][0]["where"],
        "hash": next((y["hash"] for y in x["finds"] if y["file"]), ""),
        "finds": [{"found": when(y["found_at"]), "where": y["where"]} for y in x["finds"]],
        "reach": D.QUESTIONS["reach"][2][x["answers"]["reach"]][0] if "reach" in x["answers"]
        else "【待填写】",
        "kinds": kinds or ["people"] * bool(x["more"]), "names": names,
        "measures": measures,
        "duties": [{**d, "until": d["due"] and f"{d['due']:%Y-%m-%d %H:%M}", "said": said(d)}
                   for d in duties(x, export, settings)],
        "steps": [[when(s["at"]), s["username"], label(s["step"])[0], describe(s)[0]]
                  for s in x["steps"]],
        "cause": ended["cause"] if ended else "【待填写：原因】",
        "lessons": ended["lessons"] if ended else "【待填写：教训和改进】"}


def progress(ds: list[dict]) -> dict:
    """Of the duties: "all" that apply, "left" to do, "late" ones of these, "waits" for a second
    person, and "next", the next deadline."""
    left = [d for d in ds if d["status"] in ("ask", "open", "waits")]
    return {"all": sum(d["status"] != "no" for d in ds), "left": len(left),
            "late": sum(d["late"] for d in left),
            "waits": sum(d["status"] == "waits" for d in left),
            "next": min((d["due"] for d in left if d["due"] and not d["late"]), default=None)}


def pending(reg, settings: dict, me: str) -> list[dict]:
    """For the overview: the open incidents that this person can see, without drills, each with its
    progress."""
    exports = {r["number"]: r for r in X.register(reg)}
    return [{**x, **progress(duties(x, exports.get(x["export"]), settings))}
            for x in listing(reg, me) if not x["closed"] and not x["drill"]]


# ----------------------------------------------------------------- steps
def _text(text: str, what: str) -> str:
    text = " ".join((text or "").split())
    if len(text) < MIN_REASON:
        raise ValueError(f"请说明{what}（至少 {MIN_REASON} 个字）")
    return text


def _add(c, x: dict, by: str, step: str, data: dict, brief: str) -> None:
    row = {"number": x["number"], "at": registry._utc_now(), "username": by, "step": step,
           "data": json.dumps(data, ensure_ascii=False)}
    c.execute(f"INSERT INTO incident_steps ({', '.join(row)}) VALUES (?,?,?,?,?)", [*row.values()])
    registry.append_log(c, by, EVENT, f"{step}{' (drill)' * x['drill']}: {brief}; {_digest(row)}",
                        eng_key=x["eng_key"], obj=x["number"])


def _able(c, x: dict) -> list[str]:
    return [u for u in access.overseers(c, x["eng_key"]) if x["drill"] or u != x["exporter"]]


def able(reg, x: dict) -> list[str]:
    """Who may work on it: reviewers and administrators who can see the export, without the one
    who made it."""
    with reg._con() as c:
        return _able(c, x)


@contextmanager
def _working(reg, number: str, by: str, closed: bool = False):
    """The incident as it stands now, in a write transaction."""
    with reg.write() as c:
        x = _sum(_rows(c)).get(number)
        if x is None:
            raise ValueError("没有这个事件")
        if bool(x["closed"]) != closed:
            raise ValueError("事件还没有结案" if closed else "事件已结案，请先重新打开")
        if by not in _able(c, x):
            raise ValueError("导出人不能处置自己导出的文件（职责分离），请由其他复核人或管理员办理"
                             if by == x["exporter"] else "只有能看到这次导出的复核人和管理员可以处置")
        yield c, x


def _export(reg, number: str) -> dict | None:
    return next((r for r in X.register(reg) if r["number"] == number), None)


def _when(at: dt.datetime, tz: str, since: str, what: str) -> str:
    """A time that somebody has entered, as UTC."""
    t, now = _utc(at, tz), registry._utc_now()
    if t > now:
        raise ValueError(f"{what}不能晚于现在（{tz} 时间 {access.local(now, tz):%Y-%m-%d %H:%M}）")
    if t[:16] < since[:16]:
        raise ValueError(f"{what}早于{'这次导出' if what == '发现时间' else '发现时间'}，请检查")
    return t


def report(reg, export: str, found_at: dt.datetime | None, where: str, by: str, *,
           part: dict | None = None, file: str = "", file_hash: str = "", drill: bool = False
           ) -> str:
    """An export was found outside, at found_at in local time. part: exposure.counts of what was
    found. Returns the number of the incident, of the open one if there is one."""
    where = _text(where, "在哪里、怎样发现的")
    if found_at is None:
        raise ValueError("请填写发现时间")
    row = _export(reg, export)
    if not row:
        raise ValueError("登记中没有这个导出编号")
    at = _when(found_at, reg.security_settings()["timezone"], row["at"], "发现时间")
    data = {"export": export, "exporter": row["username"], "eng_key": row["eng_key"],
            "drill": drill, "found_at": at, "where": where, "file": file, "hash": file_hash,
            "part": part}
    with reg.write() as c:
        all_ = _sum(_rows(c))
        x = next((x for x in all_.values() if not x["closed"] and x["drill"] == drill
                  and x["export"] == export), None)
        while x is None:                                 # random, see exports._new_number
            n = "IN-" + "".join(secrets.choice(X.LETTERS) for _ in range(4))
            x = None if n in all_ else {"number": n, "drill": drill, "eng_key": row["eng_key"]}
        _add(c, x, by, "report", data, f"{export} {where}")
        if not drill:
            registry.append_log(c, by, "leak reported", f"{row['username']}: {where}",
                                eng_key=row["eng_key"], obj=export)
    return x["number"]


def assign(reg, number: str, to: str, by: str) -> None:
    with _working(reg, number, by) as (c, x):
        if to not in _able(c, x):
            raise ValueError("负责人须为能看到这次导出的复核人或管理员，且不是导出人")
        if to == x["handler"]:
            raise ValueError(f"负责人已经是 {to}")
        _add(c, x, by, "assign", {"to": to}, to)


def answer(reg, number: str, answers: dict, by: str, more: int | None = None,
           part: dict | None = None, whole: dict | None = None) -> None:
    """answers: {question of duties.QUESTIONS: answer}, the ones that are known; more: people
    concerned who are not in the file's figures; part, whole: exposure.counts of what was found and
    of the whole export, after somebody has looked through the names."""
    for q, a in answers.items():
        if a not in D.QUESTIONS[q][2]:
            raise ValueError(f"Unknown answer {q}: {a}")
    if more is not None and more < 0:
        raise ValueError("人数不能为负数")
    with _working(reg, number, by) as (c, x):
        said = {q: a for q, a in answers.items() if x["answers"].get(q) != a}
        new = {**({"answers": said} if said else {}), **{
            k: v for k, v in (("more", more), ("part", part), ("whole", whole))
            if v is not None and v != x[k]}}
        if not new:
            raise ValueError("没有改动")
        _add(c, x, by, "answer", new, "; ".join([
            *(f"{q}={a}" for q, a in said.items()),
            *(f"{k}={v if k == 'more' else everybody(v)}" for k, v in new.items()
              if k != "answers")]))


def note(reg, number: str, text: str, by: str) -> None:
    text = _text(text, "进展")
    with _working(reg, number, by) as (c, x):
        _add(c, x, by, "note", {"text": text}, text)


def done(reg, number: str, duty: str, when: dt.datetime | None, text: str, by: str) -> None:
    """when: local time at which it was done, which may be before it is entered here."""
    text = _text(text, "办理情况：找了谁、用什么方式、对方怎样答复")
    if when is None:
        raise ValueError("请填写办理时间")
    if duty not in D.DUTIES:
        raise ValueError(f"Unknown duty {duty}")
    tz = reg.security_settings()["timezone"]
    with _working(reg, number, by) as (c, x):
        if x["settled"].get(duty, {}).get("how") == "done":
            raise ValueError("这一项已经登记完成")
        _add(c, x, by, "done", {"duty": duty, "text": text,
                                "when": _when(when, tz, x["found_at"], "办理时间")},
             f"{duty}: {text}")


def skip(reg, number: str, duty: str, text: str, by: str) -> None:
    text = _text(text, "不办理的理由")
    export = _export(reg, _export_of(reg, number))
    tz = reg.security_settings()["timezone"]
    with _working(reg, number, by) as (c, x):
        state = {d["key"]: d["state"] for d in _duties(x, export, tz)}[duty]
        if state == "ask":
            raise ValueError("请先回答有关的问题，再决定要不要办理")
        if state == "no" or duty in x["settled"]:
            raise ValueError("这一项不需要决定，请刷新页面")
        _add(c, x, by, "skip", {"duty": duty, "text": text}, f"{duty}: {text}")


def _export_of(reg, number: str) -> str | None:
    return next((x["export"] for x in listing(reg) if x["number"] == number), None)


def agree(reg, number: str, duty: str, yes: bool, by: str, text: str = "") -> None:
    """The second person on a duty that is to be left out. text: why not, if they do not agree."""
    text = "" if yes else _text(text, "不同意的理由")
    with _working(reg, number, by) as (c, x):
        s = x["settled"].get(duty)
        if not s or s["how"] != "skip" or s["agreed"]:
            raise ValueError("这一项没有等待同意的决定，请刷新页面")
        if by == s["by"]:
            raise ValueError("须由另一人同意（职责分离）")
        _add(c, x, by, "agree" if yes else "refuse", {"duty": duty, "text": text},
             f"{duty}: {text}" if text else duty)


def hold(reg, number: str, text: str, by: str, username: str | None = None) -> None:
    """Stops the exports of a person, or without one those from the engagement of the export."""
    text = _text(text, "暂停的理由")
    with _working(reg, number, by) as (c, x):
        if not username and x["eng_key"] is None:
            raise ValueError("这次导出不属于任何项目，只能按人暂停")
        if username == by:
            raise ValueError("不能暂停自己的导出")
        key = None if username else x["eng_key"]
        if any((h["user"], h["eng_key"]) == (username, key) for h in x["holds"].values()):
            raise ValueError("已经暂停")
        _add(c, x, by, "hold", {"user": username, "eng_key": key, "text": text},
             f"{username or f'engagement {key}'}: {text}")


def release(reg, number: str, hold_id: int, text: str, by: str) -> None:
    text = _text(text, "解除的理由")
    with _working(reg, number, by) as (c, x):
        h = x["holds"].get(hold_id)
        if not h:
            raise ValueError("已经解除，请刷新页面")
        if by == h["user"]:
            raise ValueError("不能解除对自己的暂停（职责分离）")
        _add(c, x, by, "release", {"hold": hold_id, "user": h["user"], "text": text},
             f"{h['user'] or 'engagement'}: {text}")


def close(reg, number: str, cause: str, lessons: str, by: str) -> None:
    cause, lessons = _text(cause, "原因"), _text(lessons, "教训和改进")
    export, settings = _export(reg, _export_of(reg, number)), reg.security_settings()
    with _working(reg, number, by) as (c, x):
        if left := to_do(x, export, settings):
            raise ValueError("还不能结案，请先" + "；".join(zh for zh, _en in left))
        if by in _worked(x):
            raise ValueError("须由没有参与处置的复核人或管理员结案（职责分离）")
        _add(c, x, by, "close", {"cause": cause, "lessons": lessons}, f"{cause} / {lessons}")


def reopen(reg, number: str, text: str, by: str) -> None:
    text = _text(text, "重新打开的理由")
    with _working(reg, number, by, closed=True) as (c, x):
        _add(c, x, by, "reopen", {"text": text}, text)
