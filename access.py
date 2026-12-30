"""
access.py - Who may open which engagement (V5.7)
================================================
Until V5.6 every account opened every engagement of its workspace. Now the
account says what a person may do at most, and a row in engagement_members
(registry.py) says where, in which role and until when. In an engagement the
lower of the two roles counts. How somebody came by the access:

  creator    made the engagement
  member     added by an administrator or a reviewer of the engagement, with
             a reason, for good or up to a day
  carried    could open it before V5.7; stays until it is reviewed
  emergency  an administrator who is no member: a read-only copy, for hours,
             with a reason; somebody else looks at it (prompt DS-08)

The table alone gives no access (V6.1): a signed row of the log has to say the
same, and where they differ the lower of the two counts. Whoever wrote themself
into the table with another tool could otherwise open the engagement, and as
its reviewer let others in, whose access would then be signed.

Separation of duties: nobody gives themself access, raises their own role or
confirms their own access in a review. The one exception is an administrator
when there is neither another one nor a reviewer in the engagement who could
do it: with a reason, and prompted as DS-08.

Rows are not deleted. A change ends one row and starts the next, so the table
also answers who could open what on a given day. Every step is a row of the
signed access log as well, and verify() replays the log against the table.

This is a control of the program. Whoever has the workspace folder can open
the files in it with other tools, unless the engagements of a team folder are
encrypted for their members (V5.8, sealing.py). Times are UTC, as in the log.
"""
from __future__ import annotations

import datetime as dt
import io
import re
from collections import defaultdict
from zoneinfo import ZoneInfo

import pandas as pd

import registry
from engines.safe_export import text_only
from registry import append_log

PROJECT_ROLES = ["Preparer", "Reviewer"]
MIN_REASON = 4
HOURS = (1, 24)                    # how long an emergency access may last
GRACE = dt.timedelta(minutes=1)    # what was begun in time is still logged a moment later
_FMT = "%Y-%m-%d %H:%M:%S"
_COLS = ["member_id", "eng_key", "username", "role", "kind", "reason", "granted_by", "granted_at",
         "until", "confirmed_by", "confirmed_at", "ended_by", "ended_at", "end_reason"]


# ----------------------------------------------------------------- time
def last_moment(day: dt.date | None, tz: str) -> str | None:
    """The end of a day in the workspace's time zone."""
    return day and dt.datetime.combine(day, dt.time(23, 59, 59), ZoneInfo(tz)).astimezone(
        dt.timezone.utc).strftime(_FMT)


def local(at: str | None, tz: str) -> dt.datetime | None:
    return at and dt.datetime.strptime(at, _FMT).replace(tzinfo=dt.timezone.utc).astimezone(
        ZoneInfo(tz)).replace(tzinfo=None)


def _in(**time) -> str:
    """Now and so many days or hours, as the log writes it."""
    return (dt.datetime.strptime(registry._utc_now(), _FMT) + dt.timedelta(**time)).strftime(_FMT)


# ----------------------------------------------------------------- reading
def _rows(c, where: str = "", args: tuple = ()) -> list[dict]:
    """Rows with their account. log: (role, until) by the signed rows, None if they know nothing of
    this access (V6.1); rights: the lowest of the three roles; valid: neither ended nor expired;
    in_force: valid, known to the log, and the account is active; enabled: by the table alone."""
    now, out = registry._utc_now(), []
    rows = c.execute(f"SELECT {', '.join('m.' + x for x in _COLS)}, u.display_name, u.active FROM "
                     f"engagement_members m LEFT JOIN users u ON u.username=m.username {where} "
                     f"ORDER BY m.eng_key, m.username, m.member_id", args).fetchall()
    accounts, known = (registry.accounts(c), proved(c)) if rows else ({}, {})
    for r in rows:
        d = dict(zip([*_COLS, "display_name", "enabled"], r))
        d["account"], d["active"] = accounts.get(d["username"], (None, False))
        d["log"] = known.get((d["eng_key"], d["username"]))
        role, until = d["log"] or ("", None)
        d["rights"] = registry.lowest(d["role"], d["account"] or "", role)
        d["valid"] = d["ended_at"] is None and (d["until"] is None or d["until"] >= now)
        d["in_force"] = d["valid"] and bool(d["active"] and role) and (until or now) >= now
        out.append(d)
    return out


def mine(reg, username: str) -> dict[int, dict]:
    """The engagements this person may open now, archived ones too, with the row that says so."""
    with reg._con() as c:
        rows = _rows(c, "WHERE m.username=? AND m.ended_at IS NULL", (username,))
    return {r["eng_key"]: r for r in rows if r["in_force"]}


def members(reg, eng_key: int) -> list[dict]:
    """Everybody whose access runs, with the day they last did something there."""
    with reg._con() as c:
        rows = _rows(c, "WHERE m.eng_key=? AND m.ended_at IS NULL", (eng_key,))
        used = _used(c)
    return [{**r, "used": used.get((eng_key, r["username"]))} for r in rows if r["valid"]]


def entitled(reg, eng_key: int) -> list[str]:
    """Whose key opens the engagement's encrypted file (V5.8), going by the tables: whom the log
    does not confirm, and why, sealing.in_doubt() says. Emergency access is not among them: it reads
    with the recovery key."""
    with reg._con() as c:
        rows = _rows(c, "WHERE m.eng_key=? AND m.ended_at IS NULL", (eng_key,))
    return [r["username"] for r in rows if r["valid"] and r["enabled"] and r["kind"] != "emergency"]


def former(reg, eng_key: int) -> list[dict]:
    with reg._con() as c:
        rows = _rows(c, "WHERE m.eng_key=?", (eng_key,))
    return [{**r, "ended_at": r["ended_at"] or r["until"],
             "end_reason": r["end_reason"] or "expired"} for r in reversed(rows) if not r["valid"]]


def _used(c) -> dict[tuple[int, str], str]:
    return {(k, u): at for k, u, at in c.execute(
        "SELECT eng_key, username, MAX(at) FROM access_log WHERE event IN ('view','export',"
        "'reveal') AND eng_key IS NOT NULL GROUP BY eng_key, username")}


def alone(reg, eng_key: int, username: str) -> bool:
    """Is this an administrator whom nobody else could give access to this engagement?"""
    with reg._con() as c:
        return registry.admins(c) == {username} >= _deciders(c, eng_key)


def _deciders(c, eng_key: int) -> set[str]:
    return {r["username"] for r in _rows(c, "WHERE m.eng_key=? AND m.ended_at IS NULL",
                                         (eng_key,)) if _decides(r)}


def manages(reg, username: str) -> set[int]:
    """The engagements whose members this person decides on: an Admin all of them, a reviewer
    those they are a reviewer of."""
    with reg._con() as c:
        if username in registry.admins(c):
            return {k for (k,) in c.execute("SELECT eng_key FROM engagements")}
    return {k for k, r in mine(reg, username).items() if _decides(r)}


def _decides(r: dict) -> bool:
    return r["in_force"] and r["rights"] == "Reviewer"


# ----------------------------------------------------------------- giving and ending
def _reason(text: str, what: str) -> str:
    text = " ".join((text or "").split())
    if len(text) < MIN_REASON:
        raise ValueError(f"请写明{what}（至少 {MIN_REASON} 个字）")
    return text


def _begin(c, eng_key: int, username: str, by: str) -> dict | None:
    """Refuses who may not decide on this person's access; returns the row that is not ended."""
    admins = registry.admins(c)
    able = admins | _deciders(c, eng_key)
    if by not in able:
        raise ValueError("只有管理员和本项目的复核人可以管理项目成员")
    if username == by and not able == {by} == admins:
        raise ValueError("不能给自己授权或修改自己的权限（职责分离），"
                         "请由其他管理员或本项目的复核人办理")
    return _open_row(c, eng_key, username)


def _open_row(c, eng_key: int, username: str) -> dict | None:
    return next(iter(_rows(c, "WHERE m.eng_key=? AND m.username=? AND m.ended_at IS NULL",
                           (eng_key, username))), None)


def _end(c, row: dict, by: str, why: str) -> None:
    """An access that has run out ended then, not when somebody notices."""
    by, at, why = (by, registry._utc_now(), why) if row["valid"] else (
        "system", row["until"], "expired")
    c.execute("UPDATE engagement_members SET ended_by=?, ended_at=?, end_reason=? WHERE "
              "member_id=?", (by, at, why, row["member_id"]))


def _grant(c, eng_key: int, username: str, role: str, by: str, reason: str, until: str | None,
           event: str, kind: str = "member") -> None:
    registry.add_member(c, eng_key, username, role, by, kind=kind, reason=reason, until=until)
    append_log(c, by, event, role + (f" until {until}" if until else "") + f": {reason}",
               eng_key=eng_key, obj=username)


def _check(c, username: str, role: str, until: str | None) -> None:
    account = registry.accounts(c).get(username)
    if not account or not account[1]:
        raise ValueError("用户不存在或已停用")
    if role not in PROJECT_ROLES:
        raise ValueError(f"Role must be one of {PROJECT_ROLES}")
    if registry.project_role(account[0]) != "Reviewer" == role:
        raise ValueError("该用户的账号角色是编制人，在项目中也只能是编制人")
    if until and until < registry._utc_now():
        raise ValueError("到期日已经过去")


def add(reg, eng_key: int, username: str, role: str, reason: str, by: str,
        until: str | None = None) -> None:
    reason = _reason(reason, "授权理由")
    with reg.write() as c:
        old = _begin(c, eng_key, username, by)
        _check(c, username, role, until)
        if old and old["valid"] and old["log"] and old["kind"] != "emergency":
            raise ValueError("该用户已经是项目成员，请在下面修改")
        if old:
            _end(c, old, by, "became a member" if old["log"] else "not in the log")
        _grant(c, eng_key, username, role, by, reason, until, "member added")


def change(reg, eng_key: int, username: str, role: str, reason: str, by: str,
           until: str | None = None) -> None:
    reason = _reason(reason, "修改理由")
    with reg.write() as c:
        old = _begin(c, eng_key, username, by)
        _check(c, username, role, until)
        if not old or not old["valid"] or old["kind"] == "emergency":
            raise ValueError("该用户已不是项目成员，请刷新页面")
        if (old["role"], old["until"]) == (role, until):
            raise ValueError("角色和到期日都没有变化")
        _end(c, old, by, "changed")
        _grant(c, eng_key, username, role, by, reason, until, "member changed")


def remove(reg, eng_key: int, username: str, reason: str, by: str) -> None:
    """Somebody else's access; one's own can always be given back."""
    reason = _reason(reason, "移除理由")
    with reg.write() as c:
        old = _open_row(c, eng_key, username) if username == by else _begin(
            c, eng_key, username, by)
        if not old or not old["valid"]:
            raise ValueError("该用户已不是项目成员，请刷新页面")
        _end(c, old, by, reason)
        append_log(c, by, "member removed", reason, eng_key=eng_key, obj=username)


# ----------------------------------------------------------------- emergency access
def enter(reg, eng_key: int, reason: str, hours: int, by: str) -> None:
    reason = _reason(reason, "临时进入的理由")
    if not HOURS[0] <= hours <= HOURS[1]:
        raise ValueError(f"临时进入的时间为 {HOURS[0]} – {HOURS[1]} 小时")
    with reg.write() as c:
        if by not in registry.admins(c):
            raise ValueError("只有管理员可以临时进入项目")
        if not c.execute("SELECT 1 FROM engagements WHERE eng_key=? AND status='Active'",
                         (eng_key,)).fetchone():
            raise ValueError("项目不存在或已归档")
        old = _open_row(c, eng_key, by)
        if old and old["in_force"]:
            raise ValueError("你已经可以打开这个项目")
        if old:
            _end(c, old, by, "not in the log")
        _grant(c, eng_key, by, "Preparer", by, reason, _in(hours=hours), "emergency access",
               "emergency")


def leave(reg, eng_key: int, by: str) -> None:
    """The administrator is done before the time is up."""
    with reg.write() as c:
        old = _open_row(c, eng_key, by)
        if old and old["valid"] and old["kind"] == "emergency":
            _end(c, old, by, "left")
            append_log(c, by, "emergency access ended", "", eng_key=eng_key, obj=by)


# ----------------------------------------------------------------- periodic review
def listing(reg, settings: dict, me: str | None = None, log: dict | None = None) -> list[dict]:
    """
    Every access to an active engagement, for the review; with me, those this
    person may review. Emergency access is not in it: it ends within hours.
    log: verify_log(), if it is at hand.

      state  due     nobody else has looked at it for access_review_days, or ever
                     (carried over from before V5.7), or since the log was altered
             ok      confirmed or given since then
             nobody  there is no other administrator or reviewer who could
      hints  unknown    no signed row of the log gives this access: it opens nothing (V6.1)
             altered    the log was altered since: the end of it may have been cut out
             inactive   the account is deactivated
             unused     not opened for unused_access_days
             lower      the account's role is lower than the one given here
             expires    ends within 14 days
    """
    allowed = None if me is None else manages(reg, me)
    bad, gap = doubtful(log or reg.verify_log())
    with reg._con() as c:
        said = from_log(c, bad) if gap > registry.NOWHERE else {}
        names = dict(c.execute("SELECT eng_key, name FROM engagements WHERE status='Active'"))
        born = dict(c.execute("SELECT username, created_at FROM users"))
        made = dict(c.execute("SELECT eng_key, created_at FROM engagements"))
        rows, used = _rows(c, "WHERE m.ended_at IS NULL"), _used(c)
        admins = registry.admins(c)
    deciders = defaultdict(set)
    for r in rows:
        if _decides(r):
            deciders[r["eng_key"]].add(r["username"])
    old, idle = (_in(days=-settings[k]) for k in ("access_review_days", "unused_access_days"))
    out = []
    for r in rows:
        k, u = r["eng_key"], r["username"]
        if not r["valid"] or r["kind"] == "emergency" or k not in names or (
                allowed is not None and k not in allowed):
            continue
        last = used.get((k, u))
        # Carried over: the access is as old as the account and the engagement, not as V5.7.
        since = max(born.get(u) or "", made[k] or "") if r["kind"] == "carried" else r["granted_at"]
        looked = r["confirmed_at"] or (None if r["kind"] == "carried" else r["granted_at"])
        altered = said.get((k, u), (None, registry.NOWHERE))[1] < gap
        hints = [h for h, on in (
            ("unknown", not r["log"]), ("altered", altered and r["log"]),
            ("inactive", not r["active"]), ("unused", (last or since) < idle),
            ("lower", r["log"] and r["rights"] != r["role"]),
            ("expires", bool(r["until"]) and r["until"] < _in(days=14))) if on]
        out.append({**r, "engagement": names[k], "used": last, "looked": looked, "hints": hints,
                    "state": "nobody" if not (admins | deciders[k]) - {u} else
                    "due" if looked is None or looked < old or altered or not r["log"] else "ok"})
    return out


def review(reg, eng_key: int, keep: list[str], drop: list[str], by: str) -> None:
    """Confirm or end the access of these people; the others stay as they are."""
    if not keep and not drop:
        raise ValueError("请至少对一名成员选择保留或移除")
    if by in keep or by in drop:
        raise ValueError("自己的权限须由其他人复核（职责分离）")
    with reg.write() as c:
        for u in [*keep, *drop]:
            row = _begin(c, eng_key, u, by)
            if not row or not row["valid"] or row["kind"] == "emergency":
                raise ValueError(f"{u} 已不是项目成员，请刷新页面")
            if u in keep and not row["log"]:
                raise ValueError(f"操作日志中没有给 {u} 的这次授权，不能保留。请移除；确实需要的，重新添加")
            if u in keep:
                c.execute("UPDATE engagement_members SET confirmed_by=?, confirmed_at=? WHERE "
                          "member_id=?", (by, registry._utc_now(), row["member_id"]))
            else:
                _end(c, row, by, "review")
                append_log(c, by, "member removed", "review", eng_key=eng_key, obj=u)
        append_log(c, by, "access reviewed", f"kept {', '.join(keep) or '-'}; removed "
                   f"{', '.join(drop) or '-'}", eng_key=eng_key)


# ----------------------------------------------------------------- the table against the log
_GRANT = re.compile(r"(Preparer|Reviewer)(?: until (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d))?: ")
_ENDS = {"member removed", "emergency access ended"}
_GIVES = {"access carried over", "member added", "member changed", "emergency access"}
RIGHTS = {*registry.ACCOUNT, *registry.MEMBER, "password changed", "password reset",
          "encryption on", "personal key created", "recovery key replaced"}


def granted(detail: str) -> tuple[str, str | None] | None:
    """(role, until) as written into the log, by _grant and by the registry itself."""
    m = _GRANT.match(detail or "")
    return (m[1], m[2]) if m else None


def doubtful(log: dict) -> tuple[set[int], tuple[str, int]]:
    """Of what verify_log() has found: the numbers of the rows that prove nothing, and the place
    (registry.in_order) of the last one that was altered or does not follow on from the one before
    (registry.NOWHERE if there is none). It, or some that are gone, may have ended what was given
    earlier. So may one on rights that was gone and that a computer has added again (V6.1): others
    may be missing with it. Rows of a master key that the workspace had before cannot be checked:
    they count if the first one of the present key follows on from them."""
    odd = {p["log_id"] for p in log["problems"]}
    start = None if log["first"] in odd else log["first"]
    late = {i for i in log["unchecked"] if start is None or i > start}
    again = {x["log_id"] for x in log["restored"] if x["event"] in RIGHTS}
    return late | {*log["altered"]}, max((log["places"][i] for i in odd | late | again),
                                         default=registry.NOWHERE)


def from_log(c, without=()) -> dict[tuple[int, str], tuple[tuple | None, tuple[str, int]]]:
    """{(engagement, person): ((role, until), place of the row)}: who has access, as the signed
    rows tell it, and when somebody last said so: gave it, changed it or kept it in a review.
    without: the numbers of rows that do not count."""
    return _given(registry.in_order(c, [r for r in _signed(c, registry.MEMBER)
                                        if r["log_id"] not in without], registry.MEMBER))


def proved(c) -> dict[tuple[int, str], tuple[str, str | None]]:
    """V6.1: {(engagement, person): (role, until)} by those rows that the key in use has signed."""
    rows = registry._rows(c, f"event IN ({', '.join('?' * (len(registry.MEMBER) + 1))})",
                          (*registry.MEMBER, registry.RESTORED))
    bad = registry.spoilt([x for x in rows if x[0]["event"] != "access reviewed"],
                          lambda r: (r["eng_key"], r["object"]), _GIVES)
    told = registry.once(registry.in_order(c, [r for r, sure in rows if sure], registry.MEMBER))
    return {k: x for k, (x, _) in _given(told).items() if x and k not in bad}


def note_again(c) -> None:
    """V6.1, when accounts are carried over: members of whom only rows of a lost key tell. Nobody
    can check these any more, but they have to say the same as the table."""
    known, told = proved(c), from_log(c)
    for (key, who), x in in_table(c).items():
        if (key, who) not in known and told.get((key, who), (None,))[0] == x:
            append_log(c, "system", "access carried over", x[0] + (
                f" until {x[1]}" if x[1] else "") + ": the key was replaced", eng_key=key, obj=who)


def _given(rows: list[dict]) -> dict:
    says: dict = {}
    for r in rows:
        event, key, who, detail = r["event"], r["eng_key"], r["object"], r["detail"]
        if event in _ENDS:
            says.pop((key, who), None)
        elif event == "access reviewed":
            for u in (detail or "").partition(";")[0].removeprefix("kept ").split(", "):
                if (key, u) in says:
                    says[key, u] = says[key, u][0], r["place"]
        else:
            says[key, who] = granted(detail), r["place"]
    return says


def _signed(c, events) -> list[dict]:
    """The rows of these events that have a signature. Whether it is right: see doubtful()."""
    cols = ["log_id", "at", "username", "event", "eng_key", "object", "detail", "hash"]
    return [dict(zip(cols, r)) for r in c.execute(
        f"SELECT {', '.join(cols)} FROM access_log WHERE hash IS NOT NULL AND event IN "
        f"({', '.join('?' * (len(events) + 1))})", (*events, registry.RESTORED))]


def in_table(c) -> dict[tuple[int, str], tuple]:
    return {(r["eng_key"], r["username"]): (r["role"], r["until"])
            for r in _rows(c, "WHERE m.ended_at IS NULL")}


def verify(reg) -> list[dict]:
    """Access in the table that the signed log does not know, or knows differently; and access the
    log has given that is not in the table. Whether the log itself is intact: verify_log(). A row in
    it that was altered or made up says nothing."""
    with reg._con() as c:
        says, has = proved(c), in_table(c)
    return [{"eng_key": k, "username": u, "table": has.get((k, u)), "log": says.get((k, u))}
            for k, u in sorted({*says, *has}) if says.get((k, u)) != has.get((k, u))]


SETTINGS = {"export_cap": ("单次导出上限", "Rows per export"), "timezone": ("时区", "Time zone"),
            "rule_params": ("规则参数", "Rule parameters"),
            "case_sla_days": ("风险案件处理期限", "Days to decide a case"),
            "access_review_days": ("权限复核间隔", "Days between access reviews"),
            "unused_access_days": ("多少天没有打开时提示", "Point out access not used for (days)"),
            "incident_hours": ("外流事件的内部目标", "Own target for leaks"),
            "idle_minutes": ("多久没有操作就锁定", "Minutes until the page is locked")}


def as_words(x: tuple[str, bool]) -> tuple[str, str]:
    """(role, active) of an account."""
    return (f"{_ROLE_ZH.get(x[0], x[0])}，{'启用' if x[1] else '停用'}",
            f"{x[0]}, {'active' if x[1] else 'inactive'}")


def to_confirm(reg, log: dict | None = None) -> dict[str, tuple[str, bool]]:
    """V6.1: {account: (role, active)}, as the table has them, that an administrator has to look at:
    the signed log says something else, or nothing that can be relied on. log: verify_log()."""
    gap = doubtful(log or reg.verify_log())[1]
    return {**(reg.not_named_since(gap) if gap > registry.NOWHERE else {}),
            **{x["username"]: x["table"] for x in reg.odd_accounts() if x["table"] != x["log"]
               and x["table"]}}


def past_the_program(reg, log: dict | None = None) -> list[tuple[str, str]]:
    """V6.1: accounts and settings that the registry has otherwise than the signed log, in words.
    Somebody has changed them with another tool."""
    def en(x):
        return as_words(x)[1]

    def zh(x):
        return as_words(x)[0]

    out = []
    gap = doubtful(log or reg.verify_log())[1]
    if old := gap > registry.NOWHERE and reg.not_named_since(gap):
        out.append((f"操作日志在第 {gap[1]} 条附近被删改过，少掉的可能正是停用账号或降低角色的记录。请重新核对这些账号："
                    + "、".join(f"{u}（{zh(x)}）" for u, x in old.items()),
                    f"Rows of the log are missing or were altered around no. {gap[1]}: they may "
                    f"have ended or lowered an account. Check these again: " + "; ".join(
                        f"{u} ({en(x)})" for u, x in old.items())))
    for x in reg.odd_accounts():
        u, table, log = x["username"], x["table"], x["log"]
        if table is None:
            out.append((f"账号 {u}：日志中有，账号表中没有，已被人删掉。请重新添加；不再需要的，添加后停用",
                        f"Account {u}: in the log, but gone from the table. Add it again; if it is "
                        f"not needed, deactivate it then"))
        elif log is None:
            pw = bool(x["password"])
            out.append((f"账号 {u}（{zh(table)}）：日志中没有能证明它的记录（没有，或被改过），所以不能登录。不需要的，请停用；"
                        "需要的，核对后确认" + "，再重置密码" * pw,
                        f"Account {u} ({en(table)}): no valid row of the log proves it (none, or "
                        f"altered), so it cannot sign in. Deactivate it if it is not needed, or "
                        f"check and confirm it" + ", then reset its password" * pw))
        elif table != log:
            out.append((f"账号 {u}：账号表写的是“{zh(table)}”，日志记的是“{zh(log)}”；系统按较低的一方执行。请改成"
                        "正确的角色和状态，账号表写得对的，核对后确认",
                        f"Account {u}: the table says {en(table)}, the log {en(log)}; the lower "
                        f"of the two counts. Set the right role and status, or confirm it if the "
                        f"table is right"))
        if x["password"] and not log:
            pass                                 # said above
        elif x["password"] == "other":
            out.append((f"账号 {u}：密码记录被换过，日志中没有这次修改，所以不能登录。请重置密码",
                        f"Account {u}: another password was put in and the log does not know of "
                        f"it, so it cannot sign in. Reset the password"))
        elif x["password"]:
            out.append((f"账号 {u}：密码记录是以前的，后来的修改在日志中被删改过或补记过（可能放回过旧文件）。请重置密码",
                        f"Account {u}: this is an earlier password; the rows on what came after it "
                        f"were gone or altered (an older file may have been put back). Reset the "
                        f"password"))
    for k in reg.odd_settings():
        out.append((f"设置“{SETTINGS[k][0]}”：现在的值与日志最后记录的不同。请核对后重新保存",
                    f"Setting '{SETTINGS[k][1]}': not the value that the log noted last. Check "
                    f"it and save it again"))
    return out


# ----------------------------------------------------------------- the log
def mark(reg, log: list[dict]) -> list[dict]:
    """Log rows with "member": could this person open the engagement then? None where nobody can
    tell: before V5.7, or not about an engagement. A program from before V5.7 on a shared folder
    does not ask, so it can be False."""
    spans, first = defaultdict(list), {}
    with reg._con() as c:
        for r in _rows(c):
            ends = [x for x in (r["until"], r["ended_at"]) if x]
            end = ends and (dt.datetime.strptime(min(ends), _FMT) + GRACE).strftime(_FMT)
            spans[r["eng_key"], r["username"]].append((r["granted_at"], end or "9"))
            first[r["eng_key"]] = min(first.get(r["eng_key"], "9"), r["granted_at"])
    return [{**x, "member": any(a <= x["at"] <= b for a, b in spans[x["eng_key"], x["username"]])
             if x["at"] >= first.get(x["eng_key"], "9") else None} for x in log]


def _about(row: dict) -> int | None:
    """Before V5.7 the rows on making, renaming or archiving an engagement named it in the text."""
    if row["eng_key"] is None and row["event"].startswith("engagement "):
        m = re.match(r"\d+", row["detail"] or "")
        return int(m[0]) if m else None
    return row["eng_key"]


def visible(log: list[dict], username: str, role: str, keys) -> list[dict]:
    """The rows this person may read. An Admin: all. A Reviewer: their own, those about their
    engagements, and those about none (sign-ins, accounts, settings), as they look into prompts
    about these. A Preparer: their own."""
    if role == "Admin":
        return log
    return [x for x in log if x["username"] == username or (
        role == "Reviewer" and (_about(x) is None or _about(x) in keys))]


def overseers(c, eng_key: int | None) -> list[str]:
    """By the same rule, who can look into what somebody else did in this engagement (V6.0)."""
    inside = {r["username"] for r in _rows(c, "WHERE m.eng_key=? AND m.ended_at IS NULL",
                                           (eng_key,)) if r["in_force"]}
    return [u for u, (role, active) in registry.accounts(c).items() if active and (
        role == "Admin" or role == "Reviewer" and (eng_key is None or u in inside))]


# ----------------------------------------------------------------- the list to keep
KINDS = {"creator": ("创建人", "Creator"), "member": ("成员", "Member"),
         "carried": ("升级前已有", "From before V5.7"),
         "emergency": ("临时进入", "Emergency access")}
HINTS = {"unknown": ("日志中没有这次授权，不能打开项目：请移除，需要时重新添加",
                     "Not in the log, so it opens nothing: remove it, and add it again if needed"),
         "altered": ("此后操作日志被改动过，须重新确认",
                     "The access log was altered since: to be confirmed again"),
         "inactive": ("账号已停用", "Account deactivated"),
         "unused": ("长期没有打开", "Not opened for long"),
         "lower": ("账号角色较低，按编制人", "Account role is lower: Preparer"),
         "expires": ("即将到期", "Ends soon")}
STATES = {"due": ("待复核", "To review"), "ok": ("已复核", "Reviewed"),
          "nobody": ("没有其他人可以复核", "Nobody else can review it")}
_ROLE_ZH = {"Preparer": "编制人", "Reviewer": "复核人", "Admin": "管理员"}


def report(rows: list[dict], tz: str) -> bytes:
    """Workbook of listing(): what was in force when, and on whose word."""
    def day(at):
        return f"{local(at, tz):%Y-%m-%d %H:%M}" if at else ""

    df = pd.DataFrame([{
        "项目编号": r["eng_key"], "审计项目": r["engagement"], "用户名": r["username"],
        "姓名": r["display_name"], "账号角色": _ROLE_ZH.get(r["account"], ""),
        "账号状态": "启用" if r["active"] else "停用", "项目角色": _ROLE_ZH[r["role"]],
        "来源": KINDS[r["kind"]][0], "授权理由": r["reason"] or "", "授权人": r["granted_by"],
        "授权时间": day(r["granted_at"]), "到期": day(r["until"]) or "长期",
        "最近打开": day(r["used"]) or "从未", "最近复核": day(r["confirmed_at"]),
        "复核人": r["confirmed_by"] or "", "状态": STATES[r["state"]][0],
        "提示": "；".join(HINTS[h][0] for h in r["hints"])} for r in rows])
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, sheet_name="项目权限清单", index=False)
        text_only(w.book)
    return buf.getvalue()
