"""
security.py - Data security service (V4.5)
==========================================
Reads the databases and logs and feeds the pure engines:

  inventory   every column of the engagement database (and the users table
              of the registry) sampled for personal and sensitive data
              (engines/sensitive_scan.py), with its level, legal basis and
              whether its protection meets the level (data/classification.json)
  events      the workspace's own access log, the simulated demo log
              (demo_security.py) or another system's log file (CSV / Excel)
              with its columns and event names mapped, as events for
              engines/behaviour.py (DS-01..DS-10)
  exports     detail data (journal lines, bank transactions) for export,
              masked, refused above the per-export row limit
  operation   (V4.6) prompts with their cases (security_cases.py), what other
              parameters would have prompted, the report for a period, with the
              files that got out (V6.0, incidents.py)
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import itertools
import json
import os
import re
from collections import Counter
from functools import lru_cache
from zoneinfo import ZoneInfo

import pandas as pd
from pandas.tseries.api import guess_datetime_format

import access
import db
import protect
import security_cases as SC
from engines import behaviour as B
from engines import risk_ops as R
from engines import sensitive_scan as S
from engines import tokens as T
from engines.safe_export import text_only
from ingest import reader
from ingest.amounts import YEARS

HERE = os.path.dirname(os.path.abspath(__file__))
POLICY_PATH = os.path.join(HERE, "data", "classification.json")
SAMPLE = 5000
LETTERS = 3_000_000                        # and no more than this of one column
STATUS_ORDER = {"Failed": 0, "Warning": 1, "Passed": 2, "Not Applicable": 3}


@lru_cache(maxsize=1)
def policy() -> dict:
    with open(POLICY_PATH, encoding="utf-8") as f:
        return json.load(f)


# ----------------------------------------------------------------- inventory
def _example(t: str, v) -> str:
    s = str(v)
    if t == "person_name":
        return s[:1] + "*" * (len(s) - 1)
    if t == "email":
        user, _, dom = s.partition("@")
        return user[:1] + "***@" + dom
    if t == "uscc":
        return s
    return T.masked(s)


def _row(db_name, table, column, rows, sampled, t, level, status, protection, count,
         confidence, examples="", note="") -> dict:
    pol = policy()
    tp = pol["types"].get(t, {})
    lv = pol["levels"].get(level or "", {})
    return {"database": db_name, "table": table, "column": column, "rows": rows,
            "sampled": sampled, "type": t, "type_name": tp.get("name", t),
            "type_name_en": tp.get("name_en", t), "level": level,
            "level_name": lv.get("name", ""), "level_name_en": lv.get("name_en", ""),
            "confidence": confidence, "protection": protection, "status": status,
            "requirement": lv.get("requirement", ""), "requirement_en": lv.get("requirement_en", ""),
            "basis": tp.get("basis", ""), "matches": count, "examples": examples, "note": note}


def _known(c, db_name: str, table: str, column: str, spec: dict, n: int) -> dict:
    t = spec["type"]
    level = policy()["types"][t]["level"]
    if spec["check"] == "sealed" and table == "source_blobs":
        plain = c.execute(f"SELECT COUNT(*) FROM {table} WHERE substr({column}, 1, ?) <> ?",
                          (len(protect.MAGIC), protect.MAGIC)).fetchone()[0]
        prot = "encrypted" if not plain else ("plaintext" if plain == n else "partly encrypted")
        status = "Passed" if not plain else "Failed"
        note = f"{plain} 个文件未加密" if plain else "AES-256-GCM"
        return _row(db_name, table, column, n, n, t, level, status, prot, n, "high", note=note)
    if spec["check"] in ("sealed", "locked"):
        return _row(db_name, table, column, n, n, t, level, "Passed", "encrypted", n, "high",
                    note="AES-256-GCM，" + ("按令牌解密" if spec["check"] == "sealed" else
                                           "由本人的密码解开"))
    return _row(db_name, table, column, n, n, t, level, "Passed", "hashed", n, "high",
                note="PBKDF2-SHA256 或 scrypt 加盐哈希")


def scan_db(c, db_name: str = "engagement", tables: list[str] | None = None) -> list[dict]:
    known = policy()["known_columns"]
    out = []
    names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND "
                                     "name NOT LIKE 'sqlite_%' ORDER BY name")]
    for table in names:
        if tables is not None and table not in tables:
            continue
        n = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        if not n:
            continue
        for _cid, column, ctype, *_ in c.execute(f"PRAGMA table_info({table})").fetchall():
            key = f"{table}.{column}"
            if key in known:
                out.append(_known(c, db_name, table, column, known[key], n))
                continue
            if (ctype or "").upper() in ("INTEGER", "REAL", "BLOB"):
                continue
            vals = [r[0] for r in c.execute(
                f"SELECT DISTINCT {column} FROM {table} WHERE typeof({column})='text' AND "
                f"{column}<>'' LIMIT ?", (SAMPLE,))]
            if not vals:
                continue
            ends = itertools.accumulate(map(len, vals))
            vals = [v for v, end in zip(vals, ends) if end <= LETTERS] or [vals[0][:LETTERS]]
            col = S.classify_column(column, vals, n)
            if not col["types"]:
                continue
            a = S.assess(col, policy())
            t = a["type"]
            info = col["types"][t]
            ex = ""
            if not col["free_text"]:
                hits = [v for v in vals if t in {x.removeprefix("token_") for x in
                                                 S.detect(v, col["hint"], False)}][:2]
                ex = "、".join(_example(t, v) for v in hits)
            others = [x for x in col["types"] if x != t]
            out.append(_row(db_name, table, column, n, col["sampled"], t, a["level"], a["status"],
                            col["protection"], info["count"], info["confidence"], ex,
                            ("另含：" + "、".join(policy()["types"].get(x, {}).get("name", x)
                                               for x in others)) if others else
                            ("摘要等自由文本中出现" if col["free_text"] else "")))
    return out


def inventory(c, registry_path: str | None = None) -> pd.DataFrame:
    rows = scan_db(c, "engagement")
    if registry_path and os.path.exists(registry_path):
        import sqlite3
        rc = sqlite3.connect(registry_path)
        try:
            rows += scan_db(rc, "registry", ["users"])
        finally:
            rc.close()
    df = db.empty_as_none(pd.DataFrame(rows))
    if df.empty:
        return df
    lv = {k: i for i, k in enumerate(policy()["levels"])}
    return df.sort_values(["status", "level", "table", "column"],
                          key=lambda s: s.map(STATUS_ORDER) if s.name == "status" else
                          (s.map(lv) if s.name == "level" else s)).reset_index(drop=True)


DECISIONS = {"keep": ("保留：审计需要", "Keep: needed for the audit"),
             "remediate": ("待整改：删除或脱敏", "To fix: delete or mask")}


def decisions(c) -> dict[str, dict]:
    rows = c.execute("SELECT item, decision, reason, decided_by, decided_at FROM "
                     "data_inventory_reviews").fetchall()
    return {r[0]: dict(zip(["item", "decision", "reason", "decided_by", "decided_at"], r))
            for r in rows}


def decide(c, item: str, decision: str, reason: str, by: str) -> None:
    """Keep personal data with the reason it is needed, or mark it to be fixed."""
    if decision not in DECISIONS:
        raise ValueError(f"Decision must be one of {list(DECISIONS)}")
    reason = (reason or "").strip()
    if len(reason) < 4:
        raise ValueError("请写明理由（至少 4 个字）")
    old = decisions(c).get(item)
    c.execute("INSERT OR REPLACE INTO data_inventory_reviews (item, decision, reason, decided_by, "
              "decided_at) VALUES (?,?,?,?,?)", (item, decision, reason, by, protect._now()))
    eid = c.execute("SELECT MIN(engagement_id) FROM engagements").fetchone()[0]
    c.execute("INSERT INTO review_logs (engagement_id, object_type, object_key, from_status, "
              "to_status, note, changed_by) VALUES (?,?,?,?,?,?,?)",
              (eid, "data_inventory", item, old["decision"] if old else None, decision,
               reason, by))
    c.commit()


def apply_decisions(df: pd.DataFrame, dec: dict[str, dict]) -> pd.DataFrame:
    """A kept L3 column passes with its reason; a column to fix stays open. L4 must be protected."""
    if df.empty:
        return df.assign(item=[], decision=[], reason=[])
    df = df.copy()
    df["item"] = df["table"] + "." + df["column"]
    df["decision"] = df["item"].map(lambda i: (dec.get(i) or {}).get("decision"))
    df["reason"] = df["item"].map(lambda i: (dec.get(i) or {}).get("reason"))
    keep = (df["status"] == "Warning") & (df["level"] != "L4") & (df["decision"] == "keep") \
        & (df["database"] == "engagement")
    df.loc[keep, "status"] = "Passed"
    return db.empty_as_none(df)


def inventory_summary(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"columns": 0, "failed": 0, "warning": 0, "l4": 0, "l4_protected": 0}
    l4 = df[df["level"] == "L4"]
    return {"columns": len(df), "failed": int((df["status"] == "Failed").sum()),
            "warning": int((df["status"] == "Warning").sum()), "l4": len(l4),
            "l4_protected": int(l4["protection"].isin(["tokenised", "encrypted", "hashed"]).sum())}


# ----------------------------------------------------------------- events: live log
LIVE_KIND = {"sign-in": "login", "failed sign-in": "login_failed", "sign-out": "logout",
             "sign-in refused": "login_failed",
             "password confirmed": "login",            # V6.1: right after wrong ones only
             "view": "view", "export": "export", "reveal": "reveal",
             "role changed": "role_change", "user deactivated": "deactivate",
             "user activated": "activate", "engagement archived": "archive",
             "engagement active": "unarchive", "emergency access": "emergency",
             # Managing engagements and their members is not work in them (V5.7).
             **dict.fromkeys(("engagement created", "engagement registered", "engagement renamed",
                              "access carried over", "member added", "member changed",
                              "member removed", "emergency access ended", "access reviewed",
                              "check-out released", "key given", "file encrypted",
                              "file key replaced", "older file continued", "readable file accepted",
                              "opened with the recovery key", "incident step"), "admin"),
             "recovery key used": "recovery", "leak reported": "leak"}


def workspace_events(reg, settings: dict) -> list[dict]:
    """This workspace's own log, each event with whether the person could open the engagement."""
    return live_events(access.mark(reg, reg.access_log(limit=None)), settings["timezone"])


def live_events(log_rows: list[dict], tz: str = "Asia/Shanghai") -> list[dict]:
    """The registry's access log (UTC) as events in local time, in the order they were written:
    the log is read newest first, and within one second a look at a page before the account was
    deactivated counted as one after it (V5.7)."""
    zone = ZoneInfo(tz)
    out = []
    for r in sorted(log_rows, key=lambda r: r.get("log_id") or 0):
        at = pd.Timestamp(r["at"]).tz_localize("UTC").tz_convert(zone).tz_localize(None)
        kind = LIVE_KIND.get(r["event"], "other")
        e = {"at": at.to_pydatetime(), "user": r["username"], "kind": kind,
             "engagement": r.get("eng_key"), "rows": r.get("rows"), "cap": r.get("cap"),
             "object": r.get("object"), "ref": r.get("log_id"), "detail": r.get("detail"),
             "target": None, "role": None, "member": r.get("member")}
        d = r.get("detail") or ""
        given = access.granted(d) if r["event"] in ("emergency access", "member added",
                                                    "member changed") else None
        if given:
            if kind == "emergency":
                e["until"] = SC.to_local(dt.datetime.fromisoformat(given[1]), tz)
            elif r["object"] == r["username"] and d != f"{given[0]}: creator":
                e["kind"] = "own_access"
            e["detail"] = d.split(": ", 1)[1]
        if kind == "role_change":
            m = re.match(r"(\S+) -> (\S+)", d)
            if m:
                e["target"], e["role"] = m[1], m[2]
        elif kind in ("deactivate", "activate"):
            e["target"] = d.strip()
        elif kind in ("archive", "unarchive"):
            e["target"] = d.strip()
        elif kind == "leak":
            e["target"], e["detail"] = (*d.split(": ", 1), "")[:2]
        out.append(e)
    return out


# ----------------------------------------------------------------- events: a log file
FIELDS = {   # field: (label, label_en, header pattern, required)
    "at": ("时间", "Time", r"^(时间|日期时间|操作时间|发生时间|日志时间|time|timestamp|datetime|date ?time|"
                         r"event ?time|at)$", True),
    "user": ("用户", "User", r"^(用户|用户名|账号|操作人|操作员|user|username|user ?name|account|operator)$", True),
    "kind": ("操作", "Event", r"^(操作|动作|事件|操作类型|event|action|activity|operation|type)$", True),
    "object": ("对象", "Object", r"^(对象|操作对象|文件|目标|object|target|file|resource)$", False),
    "engagement": ("项目", "Engagement", r"^(项目|项目编号|engagement|project)$", False),
    "rows": ("行数", "Rows", r"^(行数|条数|记录数|导出行数|rows|records|row ?count|count)$", False),
    "cap": ("单次上限", "Row limit", r"^(单次上限|上限|导出上限|cap|limit|row ?limit)$", False),
    "detail": ("说明", "Detail", r"^(说明|详情|备注|描述|detail|details|message|note|description)$", False),
}
EVENT_PATTERNS = [   # first match wins: the order matters
    ("login_failed", r"登录失败|认证失败|密码错误|fail|denied|invalid"),
    ("logout", r"退出|登出|注销|logout|log out|sign.?out"),
    ("emergency", r"临时进入|应急访问|紧急访问|break.?glass|emergency access"),
    ("login", r"登录|login|log in|sign.?in|logon"),
    ("export", r"导出|下载|export|download"),
    ("reveal", r"完整号码|明文|查看敏感|解密|reveal|unmask|decrypt"),
    ("role_change", r"角色|权限|role|privilege|grant"),
    ("deactivate", r"停用|禁用|离职|deactivat|disable|lock"),
    ("activate", r"启用|激活|activat|enable|unlock"),
    ("unarchive", r"取消归档|恢复项目|unarchiv|restore"),
    ("archive", r"归档|archiv"),
    ("view", r"查看|浏览|打开|访问|view|open|read|access"),
]
SECOND = {"at": r"^(日期|date)$", "object": r"^(文件名|file ?name)$"}   # when nothing else fits
NOBODY = {"null", "(null)", "none", "n/a", "-"}       # what databases write for no user
_DAY = re.compile(r"(\d{4}-\d\d-\d\d)(?:T(.+))?")
ROLE_WORDS = {"Admin": r"admin|管理员", "Reviewer": r"reviewer|复核", "Preparer": r"preparer|编制"}


def _moment(v):
    """The reader leaves the time out at midnight: among other times that is no time at all."""
    m = _DAY.fullmatch(v) if isinstance(v, str) else None
    return f"{m[1]} {m[2] or '00:00:00'}" if m else v


AS_TEXT = {"dtype": str, "keep_default_na": False, "na_values": [""]}   # "nan" may be a name


def read_log_file(content: bytes, name: str) -> pd.DataFrame:
    """The first sheet, or the csv. V6.1: a workbook is read as a client's file is, with the same
    limits: one of 5 KB kept pandas busy for minutes."""
    ext = os.path.splitext(name)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        sheet, text = reader.read_workbook(content, name).sheets[0], io.StringIO()
        wide = min(sheet.width, 200)                      # no log has more columns
        csv.writer(text).writerows([_moment(v) for v in (r + [None] * wide)[:wide]]
                                   for r in sheet.rows)
        return pd.read_csv(io.StringIO(text.getvalue()), **AS_TEXT)
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return pd.read_csv(io.BytesIO(content), encoding=enc, **AS_TEXT)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法识别文件编码（支持 UTF-8 和 GB18030）")


def suggest_columns(df: pd.DataFrame) -> dict[str, str | None]:
    out = {}
    for f, (_l, _e, pat, _req) in FIELDS.items():
        out[f] = next((col for want in (pat, SECOND.get(f)) if want for col in df.columns
                       if re.match(want, str(col).strip(), re.I)), None)
    return out


def event_kind(text) -> str:
    s = str(text or "")
    for kind, pat in EVENT_PATTERNS:
        if re.search(pat, s, re.I):
            return kind
    return "other"


def _num(v) -> int | None:
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError, OverflowError):                  # V6.1: 1E999 is no number
        return None


_ZONED = re.compile(r"(.*:\d\d(?:[.,]\d+)?)\s*(?:(Z|UTC|GMT)|([+-]\d\d:?\d\d))", re.I)
_SINCE = re.compile(r"1\d{9}(?:\.\d+)?|1\d{12}")          # seconds or milliseconds since 1970
_NUMBERS = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(.*)")                 # 3/4/2026
_CHINESE = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*(.*)")
_CLOCKS = ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p", "%H:%M:%S.%f", "")


def log_times(values: pd.Series, tz: str, order: str | None = None) -> tuple[pd.Series, dict]:
    """
    A column of times as local times, NaT where there is none, and what was done to them (V6.2):
    {"zoned": rows converted, "order": "dmy" | "mdy" | None, "sure": bool}

    Each row is read by itself: 10:05 among times with seconds was dropped. A time with an offset,
    or counted in seconds since 1970, is converted: 14:30Z is 22:30 in Shanghai, and night. Whether
    3/4/2026 is in March or in April a number above 12 elsewhere in the column tells, or else the
    order in which the log goes back in time less often; "sure" is False when neither does. The
    order can also be given.
    """
    s = values.astype("string").str.strip()
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[us]")
    info = {"zoned": 0, "order": None, "sure": True}

    def local(t: pd.Series) -> pd.Series:
        return t.dt.tz_convert(ZoneInfo(tz)).dt.tz_localize(None)

    def left(pat: re.Pattern | None = None) -> pd.Series:
        x = s[out.isna() & s.notna()]
        return x[x.str.fullmatch(pat)] if pat and len(x) else x

    if len(x := left(_SINCE)):
        n = x.astype(float)
        n = (n.where(n < 1e11, n / 1000) * 1e6).round().astype("int64")
        out[x.index] = local(pd.to_datetime(n, unit="us", utc=True))
    if len(x := left(_ZONED)):                                 # 10:05Z, 10:05 UTC, 10:05+08:00
        x = x.str.replace(_ZONED, lambda m: m[1].replace(",", ".") + (m[3] or "Z"), regex=True)
        for form in ("ISO8601", "%d/%b/%Y:%H:%M:%S%z"):        # the second: of a web server
            if len(x := x[out[x.index].isna()]):
                out[x.index] = local(pd.to_datetime(x, format=form, utc=True, errors="coerce"))
    info["zoned"] = int(out.notna().sum())
    if len(x := left()):
        out[x.index] = pd.to_datetime(x, format="ISO8601", errors="coerce")
    if len(x := left(_NUMBERS)):
        out[x.index], info["order"], info["sure"] = _numbers(x, order)
    if len(x := left(_CHINESE)):
        x = x.str.replace(_CHINESE, r"\1-\2-\3 \4", regex=True).str.strip()
        out[x.index] = pd.to_datetime(x, format="ISO8601", errors="coerce")
    x = left()
    guess = guess_datetime_format(x.iloc[0]) if len(x) else None
    if guess or 0 < x.nunique() <= 5000:                       # one by one takes its time
        try:
            out[x.index] = pd.to_datetime(x, format=guess or "mixed", errors="coerce")
        except (ValueError, TypeError):                        # with zones pandas cannot tell
            pass
    return out, info


def _numbers(x: pd.Series, order: str | None) -> tuple[pd.Series, str, bool]:
    """3/4/2026 10:05: the order of day and month is one for the whole column."""
    part = x.str.extract(_NUMBERS)
    a, b = part[0].astype(int), part[1].astype(int)
    clock = part[3].str.strip(" T,").str.upper()

    def read(first: pd.Series, second: pd.Series) -> pd.Series:   # year-month-day: months, days
        day = part[2] + "-" + first.astype(str) + "-" + second.astype(str)
        got = pd.Series(pd.NaT, index=x.index, dtype="datetime64[us]")
        for form in _CLOCKS:
            todo = got.isna() & (clock == "" if not form else clock != "")
            if todo.any():
                got[todo] = pd.to_datetime((day + " " + clock)[todo].str.strip(),
                                           format=f"%Y-%m-%d {form}".strip(), errors="coerce")
        return got

    if order:
        return (read(b, a) if order == "dmy" else read(a, b)), order, True
    days_first, months_first = int((a > 12).sum()), int((b > 12).sum())
    if days_first != months_first:
        dmy = days_first > months_first
        return read(b, a) if dmy else read(a, b), "dmy" if dmy else "mdy", True
    mdy, dmy = read(a, b), read(b, a)
    back = [int((t.diff() < pd.Timedelta(0)).sum()) for t in (mdy, dmy)]
    return (dmy, "dmy", True) if back[1] < back[0] else (mdy, "mdy", back[0] < back[1])


def file_events(df: pd.DataFrame, mapping: dict[str, str | None], tz: str = "Asia/Shanghai",
                every: str | None = None, order: str | None = None,
                names: dict[str, str] | None = None) -> tuple[list[dict], dict]:
    """
    Rows as events; returns them with counts of rows skipped and of each event kind, what
    log_times says, and how often each name came up that EVENT_PATTERNS does not know ("unknown",
    the most frequent first). V6.2: every is the kind of every row, for a file that holds one kind
    only and has no column to say so, such as a list of files copied to drives; names says of
    which kind an unknown name is ("Connect" in a list of drives: an export).
    """
    missing = [FIELDS[f][0] for f, v in FIELDS.items()
               if v[3] and not mapping.get(f) and not (f == "kind" and every)]
    if missing:
        raise ValueError("请指定以下列：" + "、".join(missing))
    df = df.reset_index(drop=True)

    def texts(f: str) -> list:
        if not mapping.get(f):
            return [None] * len(df)
        return [None if v is None or v != v else str(v).strip() or None
                for v in df[mapping[f]].tolist()]

    at, info = log_times(df[mapping["at"]], tz, order)
    at = at.where(at.dt.year.isin(YEARS)).dt.to_pydatetime().tolist()
    known: dict[str | None, str] = {None: every or "other"}
    unknown: Counter = Counter()
    failed = re.compile(EVENT_PATTERNS[0][1], re.I)
    out, kinds = [], {}
    for i, (t, user, what, obj, eng, rows, cap, detail) in enumerate(zip(
            at, *map(texts, ("user", "kind", "object", "engagement", "rows", "cap", "detail")))):
        if t != t or not user or user.lower() in NOBODY:
            continue
        if what not in known:
            known[what] = event_kind(what)
            if known[what] == "other":
                unknown[what] = 0
                known[what] = (names or {}).get(what, "other")
        kind = known[what]
        if what in unknown:
            unknown[what] += 1
        if kind == "login" and detail and failed.search(detail):
            kind = "login_failed"
        e = {"at": t, "user": user, "kind": kind, "object": obj, "engagement": eng,
             "rows": _num(rows), "cap": _num(cap), "detail": detail, "ref": i + 2,
             "target": None, "role": None}
        if kind in ("role_change", "deactivate", "activate", "archive", "unarchive"):
            e["target"] = obj
        if kind == "role_change":
            text = " ".join(x for x in (what, detail) if x)
            e["role"] = next((r_ for r_, pat in ROLE_WORDS.items()
                              if re.search(pat, text, re.I)), None)
        kinds[kind] = kinds.get(kind, 0) + 1
        out.append(e)
    return out, {"skipped": len(df) - len(out), "kinds": kinds,
                 "unknown": dict(unknown.most_common()), **info}


def demo_events() -> tuple[list[dict], dict]:
    import demo_security
    df = demo_security.frame()
    return file_events(df, suggest_columns(df))


# ----------------------------------------------------------------- rules
def problems(reg, source: str) -> list[tuple]:
    """Who and when, for every prompt confirmed as a problem: nobody's usual work (V6.2). Else a
    person's fifth night of it would be the last one prompted."""
    second = dt.timedelta(seconds=1)                       # records are kept to the second
    return [(x["user"], x["at"], (x["until"] or x["at"]) + second)
            for x in SC.records(reg, source) if x["outcome"] == "confirmed" and x["at"]]


def run_rules(events: list[dict], source: str, settings: dict | None = None,
              known_users: set[str] | None = None, bad: list[tuple] = ()) -> dict:
    """DS-01..DS-10; flag keys carry the source so reviews of the demo never mix with real ones.
    bad: from problems()."""
    params = dict((settings or {}).get("rule_params") or {})
    res = B.run(events, params, known_users, bad)
    for f in res["flags"]:
        f["flag_key"] = f"{source}|{f['flag_key']}"
    return res


def workspace_prompts(reg, settings: dict) -> dict:
    """The rules on this workspace's own log."""
    return run_rules(workspace_events(reg, settings), "live", settings,
                     {u["username"] for u in reg.list_users()}, problems(reg, "live"))


def rule_params(settings: dict) -> dict:
    return {**B.DEFAULTS, **(settings.get("rule_params") or {})}


# ----------------------------------------------------------------- cases (V4.6)
def case_views(reg, flags: list[dict], source: str, settings: dict,
               simulated: bool = False) -> tuple[list[dict], dt.date]:
    """
    Prompts with their cases, and the date they are seen from. simulated (demo
    only) adds the fictional team's handling where no real record exists, seen
    from the end of the demo log.
    """
    tz = settings["timezone"]
    recs = SC.localise(SC.records(reg, source), tz)
    day = SC.today(tz)
    if simulated and source == "demo":
        import demo_security
        have = {r["flag_key"] for r in recs}
        recs += [r for r in demo_security.handled(flags) if r["flag_key"] not in have]
        day = demo_security.AS_OF
    return SC.views(flags, recs, day), day


def backtest(events: list[dict], source: str, settings: dict, candidate: dict, cases: list[dict],
             known_users: set[str] | None = None, bad: list[tuple] = ()) -> dict:
    """Today's parameters against candidate ones on the same events; per rule and in total."""
    now = run_rules(events, source, settings, known_users, bad)["flags"]
    then = run_rules(events, source, {"rule_params": candidate}, known_users, bad)["flags"]
    out = R.compare(now, then, cases)
    out["rules"] = {r: R.compare([f for f in now if f["rule"] == r],
                                 [f for f in then if f["rule"] == r], cases) for r in B.RULES}
    return out


SWEEPS = {   # parameter: values to try (the one in force is added)
    "fail_count": [3, 4, 5, 6, 8], "night_start": [19, 20, 21, 22, 23],
    "export_multiple": [1.5, 2.0, 3.0, 5.0, 10.0, 25.0],
    "export_min_rows": [1000, 2000, 5000, 10_000, 20_000],
    "near_cap_low": [0.7, 0.8, 0.9, 0.95, 0.98], "near_cap_count": [2, 3, 4, 5],
    "escalation_hours": [1, 8, 24, 72], "reveal_per_day": [2, 5, 10, 15, 20],
    "night_habit": [0, 3, 5, 8, 15], "export_min_count": [0, 3, 5, 8, 12],
    "first_export_days": [0, 10, 20, 40, 60],                      # 0: not used (V6.2)
}
SWEEP_RULE = {"fail_count": "DS-01", "night_start": "DS-02", "export_multiple": "DS-03",
              "export_min_rows": "DS-03", "near_cap_low": "DS-04", "near_cap_count": "DS-04",
              "escalation_hours": "DS-06", "reveal_per_day": "DS-07", "night_habit": "DS-02",
              "export_min_count": "DS-03", "first_export_days": "DS-10"}


def sweep(events: list[dict], source: str, settings: dict, param: str, cases: list[dict],
          known_users: set[str] | None = None, bad: list[tuple] = ()) -> list[dict]:
    """The parameter's rule alone, for a range of values."""
    cur = rule_params(settings)
    rule = SWEEP_RULE[param]

    def run(v):
        res = run_rules(events, source, {"rule_params": {**cur, param: v}}, known_users, bad)
        return [f for f in res["flags"] if f["rule"] == rule]

    values = sorted({*SWEEPS[param], cur[param]})
    return R.sweep(run, run(cur[param]), cases, values)


# ----------------------------------------------------------------- the report (V4.6)
def _on(x, start: dt.date, end: dt.date) -> bool:
    return x is not None and start <= x.date() <= end


def period_figures(cases: list[dict], start: dt.date, end: dt.date) -> dict:
    """The position at the end of the period, rebuilt from the times of each step."""
    filed = [x for x in cases if x["filed"] and x.get("opened_at")]
    known = [x for x in filed if x["opened_at"].date() <= end]
    open_ = [x for x in known if not x.get("reviewed_at") or x["reviewed_at"].date() > end]
    acts = [x for x in known if x.get("action") and x.get("reviewed_at")
            and x["reviewed_at"].date() <= end]
    todo = [x for x in acts if not x.get("action_done_at") or x["action_done_at"].date() > end]
    decided = [x for x in filed if _on(x.get("reviewed_at"), start, end)]
    return {"opened": sum(_on(x["opened_at"], start, end) for x in filed),
            "decided": len(decided),
            **{o: sum(x.get("outcome") == o for x in decided) for o in R.OUTCOMES},
            "open": len(open_), "overdue": sum(bool(x.get("due") and x["due"] < end)
                                               for x in open_),
            "actions_open": len(todo),
            "actions_overdue": sum(x["action_due"] < end for x in todo),
            "actions_closed": sum(_on(x.get("verified_at"), start, end) for x in filed),
            "unfiled": sum(not x["filed"] for x in cases)}


FIGURES = [("opened", "本期新建案件", "Cases opened"), ("decided", "本期处置", "Decided"),
           ("false_alarm", "其中：误报", "of which false alarms"),
           ("explained", "其中：异常但已解释", "of which explained"),
           ("confirmed", "其中：确认问题", "of which confirmed"),
           ("open", "期末未处置", "Undecided at the end"),
           ("overdue", "其中：已超期", "of which overdue"),
           ("actions_open", "期末整改未完成", "Actions not done at the end"),
           ("actions_overdue", "其中：已超期", "of which overdue"),
           ("actions_closed", "本期验证关闭", "Closed after a check"),
           ("unfiled", "尚未建案的提示", "Prompts not filed as cases")]


def summary_text(fig: dict, start: dt.date, end: dt.date, simulated: bool = False) -> str:
    """Three sentences for a message or a meeting."""
    return (("【模拟数据】" if simulated else "")
            + f"{start} 至 {end}：新建案件 {fig['opened']} 件，处置 {fig['decided']} 件（误报 "
            f"{fig['false_alarm']}，异常但已解释 {fig['explained']}，确认问题 {fig['confirmed']}）。"
            f"期末未处置 {fig['open']} 件，其中超期 {fig['overdue']} 件；整改未完成 "
            f"{fig['actions_open']} 项，其中超期 {fig['actions_overdue']} 项。"
            + (f"另有 {fig['unfiled']} 条提示尚未建案。" if fig["unfiled"] else ""))


def _pct(v) -> str:
    return "样本不足" if v is None else f"{v:.0%}"


def ops_report(reg, res: dict, cases: list[dict], source: str, settings: dict, start: dt.date,
               end: dt.date, simulated: bool = False) -> bytes:
    """Workbook: figures, cases, how each rule does, remediation, parameters, the log check."""
    if end < start:
        raise ValueError("结束日期早于开始日期")
    fig = period_figures(cases, start, end)
    m = R.metrics(cases, list(B.RULES) + ["DS-ML"])
    chain = reg.verify_log()

    def when(x):
        return f"{x:%Y-%m-%d %H:%M}" if x else ""

    def out(o):
        return R.OUTCOMES[o][0] if o else ""

    head = [("报告期间", f"{start} 至 {end}"),
            ("日志来源", {"live": "本工作区操作日志", "demo": "演示日志（模拟数据）",
                      "file": "导入的日志文件"}[source]),
            ("处理记录", "模拟（虚构团队的处理）" if simulated else "本工作区登记")]
    head += [(zh, fig[k]) for k, zh, _ in FIGURES]
    state = [f"{len(chain['problems'])} 处问题"] * bool(chain["problems"]) + [
        f"{len(chain['unchecked'])} 条由另一把密钥签名，无法校验"] * bool(chain["unchecked"])
    state = ["；".join(state) or "完整"] + [
        f"{len(chain['restored'])} 条是原记录消失后补记的"] * bool(chain["restored"])
    leaks = _leaks(reg, settings, start, end) if source == "live" else []
    if leaks:
        real = [x for x in leaks if not x[0]["演练"]]
        head += [("外流事件", f"本期 {sum(new for _x, new, _o in real)} 件，期末未结案 "
                          f"{sum(left for _x, _n, left in real)} 件"),
                 ("外流事件演练", f"本期 {sum(new for x, new, _o in leaks if x['演练'])} 次")]
    head += [("操作日志校验", "；".join(state)),
             ("最新一条日志的签名", chain["head"] or "")]
    head += [("说明", "概览为期末时点的数字；案件清单、规则效果、整改跟踪和外流事件为导出时的状态。提示不是结论。误报率只在已处置满 "
              f"{R.MIN_DECIDED} 件时计算；期限按周一至周五计，未考虑法定节假日。")]
    listed = [x for x in cases if not x.get("opened_at") or x["opened_at"].date() <= end]
    case_rows = [{
        "规则": x["rule"], "规则名称": x["rule_name"], "风险": x["severity"], "用户": x["user"],
        "发生时间": when(x["at"]), "说明": x["message"], "状态": x["status"],
        "负责人": x["owner"] or "", "建案时间": when(x["opened_at"]),
        "处理期限": str(x["due"] or ""), "超期": "是" if x["overdue"] else "",
        "处置结论": out(x["outcome"]), "处置理由": x["rationale"] or "",
        "处置人": x["reviewed_by"] or "", "处置时间": when(x["reviewed_at"]),
        "处置后又有新活动": "是" if x["grown"] else ""} for x in listed]
    rule_rows = [{
        "规则": r, "名称": B.RULES[r][0] if r in B.RULES else "异常用户日（模型）",
        "提示": v["prompts"], "未处置": v["open"], "误报": v["false_alarm"],
        "异常但已解释": v["explained"], "确认问题": v["confirmed"],
        "误报率": _pct(v["false_rate"]), "确认率": _pct(v["confirmed_rate"]),
        "处置用时中位数（自然小时）": None if v["median_hours"] is None else round(v["median_hours"], 1),
        "按期处置": f"{v['on_time']}/{v['timed']}" if v["timed"] else ""}
        for r, v in [*m["rules"].items(), ("合计", m["total"])]]
    rule_rows[-1]["名称"] = ""
    act_rows = [{
        "规则": x["rule"], "用户": x["user"], "问题": x["rationale"], "整改措施": x["action"],
        "整改负责人": x["action_owner"], "整改期限": str(x["action_due"] or ""),
        "超期": "是" if x["action_overdue"] else "", "完成情况": x["action_note"] or "",
        "完成人": x["action_done_by"] or "", "完成时间": when(x["action_done_at"]),
        "验证人": x["verified_by"] or "", "验证时间": when(x["verified_at"]),
        "验证情况": x["verify_note"] or ""} for x in listed if x.get("action")]
    p = rule_params(settings)
    par_rows = [{"参数": k, "当前值": str(v), "默认值": str(B.DEFAULTS[k]),
                 "已调整": "是" if v != B.DEFAULTS[k] else ""} for k, v in p.items()]
    tz = settings["timezone"]
    chg = [{"时间": when(t), "用户": r["username"], "变更": r["detail"]}
           for r in reg.access_log(limit=None) if r["event"] == "security setting changed"
           for t in [SC.to_local(dt.datetime.fromisoformat(r["at"]), tz)] if _on(t, start, end)]
    cov = [{"规则": x["rule"], "名称": x["rule_name"], "已运行": "是" if x["ran"] else "数据不足",
            "依据": x["basis"]} for x in res["coverage"]] if res else []
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, rows, cols in (
                ("概览", head, ["项目", "内容"]), ("案件清单", case_rows, None),
                ("规则效果", rule_rows, None), ("整改跟踪", act_rows, None),
                *([("外流事件", [x for x, *_ in leaks], None)] if leaks else []),
                ("规则覆盖", cov, None), ("参数", par_rows, None), ("参数变更", chg, None)):
            df = pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame({"说明": ["本期没有记录"]})
            df.to_excel(w, sheet_name=name, index=False)
            ws = w.sheets[name]
            ws.freeze_panes = "A2"
            for col in ws.columns:
                width = max(sum(2 if ord(ch) > 255 else 1 for ch in str(c.value or ""))
                            for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 8), 60)
        text_only(w.book)
    return buf.getvalue()


def _leaks(reg, settings: dict, start: dt.date, end: dt.date) -> list[tuple[dict, bool, bool]]:
    """(its row, reported in the period?, open at its end?) for each incident that was reported by
    then. The row has it as it stands now."""
    import exports
    import incidents                             # both need this module as well
    made, tz, out = {r["number"]: r for r in exports.register(reg)}, settings["timezone"], []

    def when(at):
        return f"{access.local(at, tz):%Y-%m-%d %H:%M}" if at else ""

    for x in incidents.listing(reg):
        opened = access.local(x["opened_at"], tz)
        if opened.date() > end:
            continue
        ds = incidents.duties(x, made.get(x["export"]), settings)
        far = incidents.progress(ds)
        most = incidents.figures(x, made.get(x["export"]))["most"]
        ended = x["closed"] or {}
        out.append(({
            "事件": x["number"], "演练": "是" if x["drill"] else "", "导出编号": x["export"],
            "导出人": x["exporter"], "发现时间": when(x["found_at"]), "登记时间": when(x["opened_at"]),
            "整份文件涉及人数": "未知" if most is None else most, "负责人": x["handler"] or "",
            "已办理的义务": f"{far['all'] - far['left']}/{far['all']}",
            "超期": sum(d["late"] for d in ds), "结案时间": when(ended.get("at")),
            "原因": ended.get("cause", ""), "教训和改进": ended.get("lessons", "")},
            _on(opened, start, end), not ended or access.local(ended["at"], tz).date() > end))
    return out


# ----------------------------------------------------------------- controlled exports
DETAIL_SETS = {"journal": ("序时账明细", "Journal lines"),
               "bank": ("银行流水", "Bank transactions")}


def detail_frame(c, eid: int, dataset: str, entity_id: int | None = None,
                 start: str | None = None, end: str | None = None) -> pd.DataFrame:
    """Detail rows for export: current versions only; account and ID numbers masked."""
    if dataset == "journal":
        q = ("SELECT e.entity_name AS 公司, l.voucher_date AS 日期, l.voucher_no AS 凭证号, "
             "l.account_code AS 科目编码, l.account_name AS 科目名称, l.description AS 摘要, "
             "l.debit AS 借方, l.credit AS 贷方, l.counterparty AS 往来单位, "
             "l.preparer AS 制单人, l.reviewer AS 审核人 FROM journal_lines l "
             "JOIN journal_datasets d ON d.jds_id=l.jds_id AND d.is_current=1 "
             "LEFT JOIN legal_entities e ON e.entity_id=l.entity_id WHERE l.engagement_id=?")
        date = "l.voucher_date"
        ent = "l.entity_id"
        order = " ORDER BY l.entity_id, l.voucher_date, l.voucher_no, l.jline_id"
    elif dataset == "bank":
        q = ("SELECT e.entity_name AS 公司, t.txn_date AS 日期, t.account_number AS 本方账号, "
             "t.counterparty AS 对方名称, t.counterparty_account AS 对方账号, t.summary AS 摘要, "
             "t.inflow AS 收入, t.outflow AS 支出, t.balance AS 余额, t.serial AS 流水号 "
             "FROM bank_txns t JOIN bank_statements s ON s.statement_id=t.statement_id AND "
             "s.is_current=1 LEFT JOIN legal_entities e ON e.entity_id=t.entity_id "
             "WHERE t.engagement_id=?")
        date = "t.txn_date"
        ent = "t.entity_id"
        order = " ORDER BY t.entity_id, t.account_number, t.txn_date, t.seq"
    else:
        raise ValueError(f"Unknown dataset {dataset}")
    args: list = [eid]
    if entity_id:
        q += f" AND {ent}=?"
        args.append(int(entity_id))
    if start:
        q += f" AND {date}>=?"
        args.append(start)
    if end:
        q += f" AND {date}<=?"
        args.append(end)
    df = db.read_sql(q + order, c, params=args)
    for colname in ("本方账号", "对方账号"):
        if colname in df:
            df[colname] = df[colname].map(lambda v: T.masked(v) if v else v)
    return df


def detail_export(df: pd.DataFrame, cap: int, sheet: str = "明细") -> bytes:
    if len(df) > cap:
        raise ValueError(f"共 {len(df):,} 行，超过单次导出上限 {cap:,} 行：请按公司或日期缩小范围")
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        df.to_excel(w, sheet_name=sheet[:31], index=False)
        text_only(w.book)
    return buf.getvalue()


def workbook_rows(content: bytes) -> int:
    """Data rows in an exported workbook (for the access log)."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(content), read_only=True)
    try:
        return sum(max((ws.max_row or 1) - 1, 0) for ws in wb.worksheets)
    finally:
        wb.close()


# ----------------------------------------------------------------- dashboard
def open_items(c, reg, settings: dict | None = None, me: str | None = None) -> list[dict]:
    """For reviewers: unprotected values, a broken log, prompts and actions still to deal with,
    access to review."""
    items = []

    def item(priority, text, en):
        items.append({"priority": priority, "area": "数据安全", "area_en": "Data security",
                      "item": text, "item_en": en, "page": 15})

    plain = protect.plaintext_counts(c)
    if plain:
        n = sum(plain.values())
        item("High", f"{n} 个敏感值或原始文件未加密保护（{'、'.join(plain)}）",
             f"Sensitive values or files not protected: {n} ({', '.join(plain)})")
    v = reg.verify_log()
    if v["problems"]:
        item("High", f"操作日志校验未通过：{len(v['problems'])} 处被改动或删除",
             f"Access log check failed: {len(v['problems'])} problem(s)")
    if v["unchecked"]:
        n = len(v["unchecked"])
        item("Medium", f"操作日志有 {n} 条由另一把密钥签名，无法校验",
             f"Access log rows signed with another key, cannot be checked: {n}")
    since = f"{dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=7):%Y-%m-%d %H:%M:%S}"
    if back := [x for x in v["restored"] if x["at"] >= since]:                           # V6.1
        rights = any(x["event"] in access.RIGHTS for x in back)
        item("High" if rights else "Medium",
             f"最近 7 天有 {len(back)} 条操作日志消失后由电脑自动补记，请查明原因"
             + "（其中有账号或权限的变更）" * rights,
             f"Access log rows that had disappeared and were added again in the last 7 days: "
             f"{len(back)}" + " (some on accounts or access)" * rights + "; find out why")
    if by := [r["username"] for r in reg.access_log(None)
              if r["event"] == "key created" and r["at"] >= since]:
        item("High", f"{by[0]} 最近 7 天新建过工作区密钥，之前的操作日志无法再校验：请核对账号和项目权限",
             f"{by[0]} made a new workspace key in the last 7 days, and the log up to then cannot "
             f"be checked any more: look at the accounts and the access")
    import exports                               # it needs this module as well
    wrong = exports.check(reg)
    if wrong:
        item("High", f"{len(wrong)} 次导出的登记与操作日志不一致",
             f"Exports whose entry differs from the access log: {len(wrong)}")
    st_ = settings or reg.security_settings()
    import incidents
    if odd := incidents.check(reg):
        item("High", f"{len(odd)} 起外流事件的记录与操作日志不一致",
             f"Incidents whose steps differ from the access log: {len(odd)}")
    for x in incidents.pending(reg, st_, me) if me else ():
        says = [("未指定负责人", "nobody assigned")] * (not x["handler"]) + [
            (f"超期 {x['late']} 项", f"{x['late']} overdue")] * bool(x["late"]) + [
            (f"{x['waits']} 项等第二人同意", f"{x['waits']} to be agreed")] * bool(x["waits"])
        if x["next"]:
            says.append((f"下一个时限 {x['next']:%m-%d %H:%M}", f"next due {x['next']:%m-%d %H:%M}"))
        item("High", f"外流事件 {x['number']} 处置中：" + "，".join(zh for zh, _en in says),
             f"Leak {x['number']} being dealt with: " + ", ".join(en for _zh, en in says))
    res = workspace_prompts(reg, st_)
    cases, _ = case_views(reg, res["flags"], "live", st_)
    todo = [x for x in cases if x["status"] in R.ACTIVE or x["grown"]]
    if todo:
        hi = sum(x["severity"] == "High" for x in todo)
        late = sum(x["overdue"] for x in todo)
        mine = sum(bool(me) and x["owner"] == me for x in todo)
        item("High" if hi or late else "Medium",
             f"{len(todo)} 条行为风险提示待处理（高 {hi} 条，超期 {late} 条"
             + (f"，分派给你 {mine} 条" if mine else "") + "）",
             f"Behaviour prompts to deal with: {len(todo)} ({hi} high, {late} overdue"
             + (f", {mine} assigned to you" if mine else "") + ")")
    acts = [x for x in cases if x["status"] == "Escalated"]
    if acts:
        late = sum(x["action_overdue"] for x in acts)
        check = sum(bool(x["action_done_at"]) for x in acts)
        item("High" if late else "Medium",
             f"{len(acts)} 项数据安全整改未关闭（超期 {late} 项，待验证 {check} 项）",
             f"Data security actions not closed: {len(acts)} ({late} overdue, {check} to check)")
    odd = access.verify(reg)
    if odd:
        item("High", f"{len(odd)} 项项目权限与操作日志不一致，可能有人绕过系统修改了数据库",
             f"Access that differs from the log, perhaps written straight into the database: "
             f"{len(odd)}")
    if past := access.past_the_program(reg, v):
        item("High", f"{len(past)} 处账号或设置与操作日志不一致，可能有人绕过系统修改了数据库",
             f"Accounts or settings that differ from the log, perhaps written straight into the "
             f"database: {len(past)}")
    due = [x for x in access.listing(reg, st_, me, v) if x["state"] == "due"
           and x["username"] != me] if me else []
    if due:
        n = len({x["eng_key"] for x in due})
        item("Medium", f"{len(due)} 项项目权限待复核（{n} 个项目）",
             f"Access to engagements to review: {len(due)} (in {n})")
    return items
