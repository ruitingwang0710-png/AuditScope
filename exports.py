"""
exports.py - Every file that is handed out, and where a found one came from (V5.9)
==================================================================================
V5.7 and V5.8 decide who can open an engagement. What was exported from it is an
ordinary file that can be passed on, and until now nothing told one from another.

hand_out   the one way out for data. It asks what the file is for, gives it a number,
           marks it, enters it in the register and in the signed log, and only then
           returns it: no file without its entry.
trace      a file found somewhere against all exports. The same file, its marks or its
           rows (engines/tracing.py) say which export it comes from. What has to be done
           about it is in incidents.py (V6.0).

What a file carries. In sight: the number in the file name, at the foot of each printed page
and on a sheet of its own with who, when and what for (a file for the client only has its number,
time and content). Out of sight: a mark in the font colour of every cell. No value, no text and
no order of rows is changed. A CSV file has no colours; there the rows have to do. A Word file has
its number only.

Since V6.0 the entry also says whom the file concerns: how many people, with how many numbers in
full, illnesses and wages (engines/exposure.py). Figures only: no name goes into the registry,
which everybody can read who has the workspace folder.

The register is a table beside the access log. The log row of an export holds a digest of its
entry, so the log's signatures cover the register, too (check). The fingerprint of the rows is a
file in the folder fingerprints; its key lies in the engagement's own database, so that only a
member can compare contents, and nobody else can try out guesses. Without the key it shows how
many different texts the export has and how often each of them occurs, but not what they are.

What it does not do. It names an export, not the person who passed the file on. Marks go when
somebody sets the font colour or copies the values only; then the rows are a clue, but the client
has the same rows. A photo or a printed page shows the number only. A colleague who can program
has the workspace's key and could forge a mark or a number. pipeline.py on the command line
writes its working paper without a number.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import uuid
import zipfile
from collections import Counter
from contextlib import closing

import numpy as np

import access
import protect
import registry
import security
from engines import docx, exposure
from engines import tracing as T
from engines.safe_export import text_only
from ingest import reader

FOLDER = "fingerprints"
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"              # none that is read as another one
NUMBER = re.compile(rf"EX-[{LETTERS}]{{4}}-[{LETTERS}]{{4}}")
_LOGGED = re.compile(rf"(?:; (\{{[^{{}}]*\}}))?; ({NUMBER.pattern}); \w+; ([0-9a-f]{{32}})$")
PURPOSES = {  # purpose: (label, label_en)
    "papers": ("编入审计底稿", "For the audit file"),
    "review": ("项目组内复核", "Review within the team"),
    "analysis": ("进一步分析", "Further analysis"),
    "client": ("发给客户", "For the client"),
    "authority": ("提供给监管或检查人员", "For a regulator or inspector"),
    "other": ("其他", "Other")}
OUTSIDE = {"client", "authority"}                         # leaves the team: no names inside
SAY_MORE = {*OUTSIDE, "other"}
COLS = ["number", "at", "username", "eng_key", "content", "file", "rows", "level", "purpose",
        "note", "cells", "file_hash", "print_hash", "trace_id", "key_id"]
SCOPE = "scope"                                           # V6.0, NULL in an entry from before
INFO = "导出信息"                                          # the sheet that hand_out adds
SAMPLE = 3000                                             # cells and rows compared per sheet,
FIRST = 600                                               # and cells at a first look
SURE = 1e-6                                               # at most this likely by chance
ALL = 0.98                                                # of a sheet: no other one is in it


# ----------------------------------------------------------------- the register
def register(reg) -> list[dict]:
    """All exports, the newest first."""
    cols = [*COLS, SCOPE]
    with reg._con() as c:
        rows = c.execute(f"SELECT {', '.join(cols)} FROM exports ORDER BY at DESC, rowid DESC")
        return [dict(zip(cols, r)) for r in rows]


def scope(row: dict) -> dict | None:
    """Whom an export concerns, as exposure.counts gives it, without what is 0; None if nobody has
    looked (before V6.0, or a file that cannot be read)."""
    return json.loads(row[SCOPE]) if row[SCOPE] else None


def _digest(row: dict) -> str:
    """Without the scope: a colleague's V5.9 on the same folder does not know it, and would take
    the entry for an altered one. The log has it in the clear."""
    text = json.dumps([row[k] for k in COLS], ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def check(reg, rows: list[dict] | None = None) -> list[tuple[str, str]]:
    """(number, problem): what in the register is not as the log has it. "changed" and "missing"
    are edits past the program; "lost" has a fingerprint but no entry: OneDrive put another
    computer's registry in place of the one it was entered in."""
    rows = register(reg) if rows is None else rows
    said = {m[2]: (m[3], m[1]) for r in reg.access_log(limit=None) if r["event"] == "export"
            and (m := _LOGGED.search(r["detail"] or ""))}
    have = {r["number"] for r in rows}
    folder = os.path.join(reg.home, FOLDER)
    kept = {f[:-3] for f in os.listdir(folder) if f.endswith(".fp")} \
        if os.path.isdir(folder) else set()
    return ([(r["number"], "changed") for r in rows
             if said.get(r["number"]) != (_digest(r), r[SCOPE])]
            + [(n, "missing") for n in sorted(said.keys() - have)]
            + [(n, "lost") for n in sorted(kept - have - said.keys())])


def unnumbered(reg) -> int:
    """Exports from before V5.9: the log has their file name and rows, and no more."""
    return sum(r["event"] == "export" and not _LOGGED.search(r["detail"] or "")
               for r in reg.access_log(limit=None))


def number_in(text: str) -> str | None:
    """A number as somebody types it off a print: "ex k7m2 9qxd"."""
    t = re.sub(r"[^0-9A-Z]", "", (text or "").upper()).translate(str.maketrans("OIL", "011"))
    t = t.removeprefix("EX")
    n = f"EX-{t[:4]}-{t[4:]}"
    return n if NUMBER.fullmatch(n) else None


def trace_id(key: bytes) -> str:
    """Which key a fingerprint was made with, without giving the key away."""
    return hashlib.sha256(b"trace key" + key).hexdigest()[:12]


def _print_path(reg, number: str) -> str:
    return os.path.join(reg.home, FOLDER, number + ".fp")


# ----------------------------------------------------------------- out
def _new_number(reg) -> str:
    """Random, not the next one: two computers that save at the same time in a shared folder
    must not give the same number."""
    with reg._con() as c:
        while True:
            t = "".join(secrets.choice(LETTERS) for _ in range(8))
            number = f"EX-{t[:4]}-{t[4:]}"
            if not c.execute("SELECT 1 FROM exports WHERE number=?", (number,)).fetchone():
                return number


def _stamp(data: bytes, row: dict, name: str, engagement: str, tz: str, key: bytes) -> tuple:
    """The workbook with its number and marks, its texts as they were, and the cells marked."""
    from openpyxl import load_workbook
    from openpyxl.packaging.custom import StringProperty
    from openpyxl.styles import Alignment, Font
    wb = load_workbook(io.BytesIO(data))
    texts = [[[T.written(v) for v in r] for r in ws.iter_rows(values_only=True)]
             for ws in wb.worksheets]
    number, at = row["number"], f"{access.local(row['at'], tz):%Y-%m-%d %H:%M}"
    level = security.policy()["levels"][row["level"]]
    said = [("导出编号 / Export number", number), ("导出时间 / Time", at),
            ("内容 / Content", row["content"]), ("审计项目 / Engagement", engagement)]
    if row["purpose"] in OUTSIDE:
        foot = f"{number}  {at}"
        notice = ("本文件由审计项目组提供，仅供收件人用于约定的用途。\nProvided by the audit team, for the "
                  "recipient and the agreed purpose only.")
    else:
        foot = f"{number}  {row['username']}  {at}  {row['level']}"
        said += [("导出人 / Exported by", f"{name}（{row['username']}）"),
                 ("用途 / Purpose", " / ".join(PURPOSES[row["purpose"]])),
                 ("说明 / Note", row["note"]), ("数据行数 / Rows", row["rows"]),
                 ("数据级别 / Level", f"{row['level']} {level['name']} / {level['name_en']}")]
        notice = ("本文件带有编号和看不见的标记：流到外面以后，只剩一部分也能查出是哪一次导出。"
                  "请只交给有权查看的人，用完删除。\nThis file carries a number and marks out of "
                  "sight: from a part of it, the export can be found. Pass it on only to people "
                  "who may see it, and delete it after use.")
    ws = wb.create_sheet(INFO)
    for r in [*((k, v) for k, v in said if v not in ("", None)), (notice,)]:
        ws.append(r)
    for r in ws.iter_rows():
        r[0].font = Font(bold=len(r) > 1 and r[1].value is not None)
        for cell in r:
            cell.alignment = Alignment(wrap_text=True, vertical="top", horizontal="left")
    ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=2)
    ws.row_dimensions[ws.max_row].height = 80
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 26, 60
    for ws in wb.worksheets:
        ws.oddFooter.left.text, ws.oddFooter.left.size = foot, 8
        ws.oddFooter.right.text, ws.oddFooter.right.size = "&P / &N", 8
    wb.custom_doc_props.append(StringProperty(name="AuditScope export", value=number))
    if row["purpose"] not in OUTSIDE:                     # for a mail gateway to go by
        wb.custom_doc_props.append(StringProperty(name="AuditScope level", value=row["level"]))
    text_only(wb)                                         # a note may begin with "=", too
    cells = T.put_marks(wb, T.export_key(key, number))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), texts, cells


def _tables(data: bytes) -> list[list] | None:
    """The texts of an engagement's database, each table with its headings; None if it is none."""
    out = []
    with closing(sqlite3.connect(":memory:")) as c:
        try:
            c.deserialize(data)
            for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name "
                                     "NOT LIKE 'sqlite_%'").fetchall():
                rows = c.execute(f'SELECT * FROM "{name}"')
                out.append([[d[0] for d in rows.description], *([
                    "" if isinstance(v, bytes) else T.written(v) for v in r] for r in rows)])
        except sqlite3.Error:
            return None
    return out


def ask(purpose: str | None, note: str) -> str:
    """The note as it is kept. Refuses an export that does not say what it is for."""
    note = " ".join((note or "").split())
    if purpose not in PURPOSES:
        raise ValueError("请选择用途")
    if purpose in SAY_MORE and len(note) < protect.MIN_REASON:
        raise ValueError(f"请说明给谁、做什么（至少 {protect.MIN_REASON} 个字）")
    return note


def on_hold(reg, by: str, eng_key: int | None) -> None:
    """Refuses an export that is stopped while a leak is dealt with (V6.0)."""
    import incidents                                      # it needs this module as well
    if held := incidents.hold_on(reg, by, eng_key):
        raise ValueError(f"导出已暂停：正在处置外流事件 {held['number']}，"
                         f"{'你' if held['user'] else '这个项目'}的导出要等解除后才能继续。"
                         f"设置人：{held['by']}")


def hand_out(reg, *, by: str, name: str, content: str, file: str, data: bytes,
             rows: int | None, purpose: str | None, note: str = "", level: str = "L3",
             cap: int | None = None, eng_key: int | None = None, engagement: str = "",
             key: bytes | None = None, concerns: dict | None = None) -> dict:
    """
    The file as it may leave: its entry with "data". content: what it is, as the log names it;
    key: protect.trace_key of the engagement, None in a copy that has none (then no fingerprint
    is kept, and only the marks tell where the file came from). concerns: whom a letter about a
    leak concerns; it may leave while other exports are stopped. Raises ValueError if anything is
    missing or cannot be recorded: then there is no file.
    """
    if concerns is None:
        on_hold(reg, by, eng_key)
    note, k = ask(purpose, note), protect.keys()
    number = _new_number(reg)
    stem, ext = os.path.splitext(file)
    row = {"number": number, "at": registry._utc_now(), "username": by, "eng_key": eng_key,
           "content": content, "file": f"{stem}_{number}{ext}", "rows": rows, "level": level,
           "purpose": purpose, "note": note, "cells": 0, "file_hash": None, "print_hash": None,
           "trace_id": None, "key_id": k.fingerprint}
    texts, entries, tz = None, [], reg.security_settings()["timezone"]
    if ext == ".xlsx":
        data, texts, row["cells"] = _stamp(data, row, name, engagement, tz, k.mark_key)
    elif ext == ".csv":
        texts = [s["texts"] for s in _read(data, file)[0]]
    elif ext == ".docx":
        data = docx.with_foot(data, f"{number}  {access.local(row['at'], tz):%Y-%m-%d %H:%M}")
    elif ext == ".db":
        texts = _tables(data)
    if ext in (".xlsx", ".csv"):
        entries = T.entries(r for some in texts for r in some)
    if concerns is None and texts is not None:
        concerns = exposure.counts(exposure.concerns(texts))
    row[SCOPE] = None if concerns is None else json.dumps(
        {x: n for x, n in concerns.items() if n and x != "rows"})
    row["file_hash"] = hashlib.sha256(data).hexdigest()
    key = key if eng_key is not None else k.trace_key
    kept = T.fingerprint(T.Hashes(key).rows(entries)) if key and entries else None
    path = _print_path(reg, number)
    if kept:
        row["print_hash"], row["trace_id"] = hashlib.sha256(kept).hexdigest(), trace_id(key)
    try:
        if kept:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            part = f"{path}.{uuid.uuid4().hex[:8]}.tmp"
            with open(part, "wb") as f:
                f.write(kept)
            os.replace(part, path)
        with reg.write() as c:
            c.execute(f"INSERT INTO exports ({', '.join(row)}) VALUES "
                      f"({', '.join('?' * len(row))})", [*row.values()])
            registry.append_log(c, by, "export", "; ".join(
                [content, *([row[SCOPE]] if row[SCOPE] else []), number, purpose, _digest(row)]),
                eng_key=eng_key, obj=row["file"], rows=rows, cap=cap)
    except (OSError, sqlite3.Error) as e:
        if os.path.exists(path):
            os.remove(path)
        raise ValueError(f"没有导出：这次导出无法登记（{e}）") from e
    return {**row, "data": data}


# ----------------------------------------------------------------- a file that was found
def _pasted(text: str) -> list[list[str]]:
    """Lines somebody copied or typed: cells apart by tabs, or else by commas or wider gaps."""
    out = []
    for line in text.splitlines():
        if "\t" not in line:
            line = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", line)            # 1,265,100.00
            line = re.sub(r"\s*[,;|，；]\s*|\s{2,}", "\t", line.strip())
        out.append([T.written(v) for v in line.split("\t")])
    return out


def _read(content: bytes, name: str) -> tuple[list[dict], set[str]]:
    """The sheets of a file, each with its texts, its entries and what its cells carry, and the
    numbers written anywhere in it: in a cell, at the foot of a page, in the properties or in the
    file name. A Word file has no sheets."""
    numbers = set(NUMBER.findall(name.upper()))
    pattern = NUMBER.pattern.encode()
    if not content.startswith(b"PK"):
        numbers |= {n.decode() for n in re.findall(pattern, content)}
        ext = os.path.splitext(name)[1].lower()
        book = reader.read_workbook(content, name if ext in (".xls", ".csv") else name + ".txt")
        return [_sheet(s.name, [[T.written(v) for v in r] for r in s.rows])
                for s in book.sheets], numbers
    from openpyxl import load_workbook
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        reader.check_sizes(z)                             # a found file is anybody's
        for i in z.infolist():
            if i.filename.endswith(".xml"):
                numbers |= {n.decode() for n in re.findall(pattern, z.read(i))}
        if docx.BODY in z.namelist():
            return [], numbers
    wb = load_workbook(io.BytesIO(reader.check_package(content)), read_only=True, data_only=True,
                       keep_links=False)
    sheets, left = [], reader.Limits()
    try:
        for ws in wb.worksheets:
            ws.reset_dimensions()                         # other programs write wrong ones
            texts, seen = [], set()
            for r in ws.iter_rows(max_row=reader.MAX_ROWS):
                texts.append([T.written(cell.value) for cell in r])
                left.spend(len(r) + 1, sum(map(len, texts[-1])))
                for cell, text in zip(r, texts[-1]):
                    if text and (bits := T.seen_bits(cell.font.color)):
                        seen.add((text.lower(), bits))
            sheets.append(_sheet(ws.title, texts, seen))
    finally:
        wb.close()
    return sheets, numbers


def _sheet(name: str, texts: list[list[str]], seen=()) -> dict:
    return {"name": name, "texts": texts, "rows": T.entries(texts), "seen": set(seen)}


def _found(content: bytes | str, name: str) -> tuple[list[dict], set[str]]:
    """As _read, also for text that somebody has pasted."""
    if isinstance(content, str):
        return [_sheet(name, _pasted(content))], set(NUMBER.findall(content.upper()))
    try:
        return _read(content, name)
    except Exception as e:                                # noqa: BLE001 - a file from anywhere
        raise ValueError(f"无法读取这个文件（{e}）：文件可能已损坏或设有密码") from e


def concerns(content: bytes | str, name: str) -> dict:
    """Whom and what a file concerns that was found, with names (engines/exposure.py). They are
    shown to whoever deals with the leak, and nowhere kept."""
    return _concerns(_found(content, name)[0])


def _concerns(sheets: list[dict]) -> dict:
    return exposure.concerns(s["texts"] for s in sheets if s["name"] != INFO)


def _even(items: list, n: int) -> list:
    """At most n of them, spread evenly."""
    return items if len(items) <= n else [items[int(i * len(items) / n)] for i in range(n)]


def _by_marks(sheets: list[dict], exps: list[dict], k, written: set[str]) -> dict[str, dict]:
    """{number: hit}. Each sheet by itself: one copied into another workbook is found as well.
    The export whose number is written in the file comes first: if it fits, that is all."""
    out: dict[str, dict] = {}
    exps = sorted((e for e in exps if e["cells"] and e["key_id"] == k.fingerprint),
                  key=lambda e: e["number"] not in written)
    keys = {e["number"]: T.export_key(k.mark_key, e["number"]) for e in exps}

    def fitting(number, cells):
        return sum(T.mark(keys[number], t) == b for t, b in cells)

    def add(number, s, fits, chance):
        h = out.setdefault(number, {"how": "marks", "fits": 0, "of": 0, "sheets": [],
                                    "chance": 1.0})
        h.update(fits=h["fits"] + fits, of=h["of"] + len(s["seen"]),
                 sheets=[*h["sheets"], s["name"]], chance=min(h["chance"], chance))
        s["known"] = True

    marked = [s for s in sheets if s["seen"]]
    for s in marked:
        some = _even(sorted(s["seen"]), SAMPLE)
        few = _even(some, FIRST)
        for n in sorted(keys, key=lambda n: n not in out):
            if T.by_chance(fitting(n, few), len(few)) > 0.05:
                continue
            chance = T.by_chance(fitting(n, some), len(some)) * len(keys) * len(marked)
            if chance <= SURE:
                fits = fitting(n, s["seen"])
                add(n, s, fits, chance)
                if fits >= ALL * len(s["seen"]):
                    break
    for s in marked:                                      # too few cells to tell by themselves
        for n in [n for n in out if not s.get("known") and fitting(n, s["seen"]) == len(s["seen"])]:
            add(n, s, len(s["seen"]), 1.0)
    return out


def _by_rows(reg, sheets: list[dict], exps: list[dict], keys: list[bytes], skipped: Counter
             ) -> list[tuple[str, dict]]:
    """Exports that hold the rows of the sheets without marks. Those in one group hold the same
    ones: "whole", how much of an export is in the file, tells which fits best."""
    left = [(i, s["rows"]) for i, s in enumerate(sheets) if not s.get("known")]
    each = max(100, min(SAMPLE, 4 * SAMPLE // max(1, len(left))))
    rows = [(i, r) for i, some in left for r in _even(some, each)]
    part = len(rows) / max(1, sum(len(some) for _i, some in left))
    ids, hashes, seen = {trace_id(x): x for x in keys}, {}, []
    for e in exps:
        if not e["print_hash"]:
            skipped["no fingerprint"] += 1
        elif e["trace_id"] not in ids:
            skipped["other engagement"] += 1
        else:
            try:
                with open(_print_path(reg, e["number"]), "rb") as f:
                    kept = f.read()
            except OSError:
                kept = b""
            if hashlib.sha256(kept).hexdigest() != e["print_hash"]:
                skipped["fingerprint gone"] += 1
                continue
            if e["trace_id"] not in hashes:
                hashes[e["trace_id"]] = T.Hashes(ids[e["trace_id"]]).rows([r for _i, r in rows])
            export = T.read_fingerprint(kept)
            fits, chance = T.compare(hashes[e["trace_id"]], export)
            whole = np.count_nonzero(fits) / max(part * export.rows, 1)
            seen.append((e["number"], fits, chance, min(1.0, whole)))
    if not seen or not rows:
        return []
    sheet = np.array([i for i, _r in rows])
    out = []
    for g, group in enumerate(T.holders([x[1] for x in seen], [x[2] for x in seen], sheet), 1):
        for number, fits, _chance, whole in sorted((seen[i] for i in group), key=lambda x: -x[3]):
            out.append((number, {"how": "rows", "fits": int(np.count_nonzero(fits)),
                                 "of": len(rows), "group": g, "whole": whole,
                                 "sheets": [sheets[i]["name"] for i in np.unique(sheet[fits])]}))
    return out


def trace(reg, content: bytes | str, name: str, by: str, keys: list[bytes],
          received: dict[str, str] | None = None) -> dict:
    """
    Where a file, or a piece of text, came from. keys: the trace keys at hand, of the engagement
    that is open; the workspace's own is added. received: {SHA-256: name} of the files that the
    client gave: one of these was not exported, though its rows stand in exports. Returns
    {"hits": [...], "received": the name if it is one of them, "unknown": numbers that are not in
    the register, "skipped": exports that could not be compared, "rows", "marked"};
    a hit is the export's entry with
      how     file: the very same file; marks; rows: a clue; number: only its number is written
      fits/of cells or rows; sheets; whole; group; chance
    and, if there are any, "concerns": whom the file concerns. Each search is logged before its
    result is returned.
    """
    k, exps, skipped = protect.keys(), register(reg), Counter()
    entry = {e["number"]: e for e in exps}
    sheets, numbers = _found(content, name)
    if isinstance(content, str):
        typed = number_in(content)
        if typed in entry or typed and "EX" in content.upper():      # not each date typed alone
            numbers.add(typed)
        content = content.encode("utf-8")
    sha = hashlib.sha256(content).hexdigest()
    hits = {e["number"]: {"how": "file", "fits": 1, "of": 1, "sheets": []} for e in exps
            if e["file_hash"] == sha}
    given = None if hits else (received or {}).get(sha)
    if not hits and not given:
        hits = _by_marks(sheets, exps, k, numbers)
        skipped["other key"] = sum(e["cells"] > 0 and e["key_id"] != k.fingerprint for e in exps)
        for number, h in _by_rows(reg, sheets, exps, [*keys, k.trace_key], skipped):
            hits.setdefault(number, h)
    for number in sorted(numbers & entry.keys() - hits.keys()):
        hits[number] = {"how": "number", "fits": 0, "of": 0, "sheets": []}
    found = [{**entry[n], **h, "written": n in numbers} for n, h in hits.items()]
    unknown = sorted(numbers - entry.keys())
    reg.log(by, "file traced", "; ".join(
        f"{h['number']} by {h['how']}" + (f" {h['fits']}/{h['of']}" if h["of"] > 1 else "")
        for h in found[:5]) or ("a file of the client's" if given else "no match"), obj=name)
    return {"hits": found, "received": given, "unknown": unknown, "skipped": +skipped, "hash": sha,
            "rows": sum(len(s["rows"]) for s in sheets),
            "marked": sum(len(s["seen"]) for s in sheets),
            "concerns": _concerns(sheets) if found and sheets else None}
