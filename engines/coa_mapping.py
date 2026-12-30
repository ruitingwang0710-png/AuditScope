"""
engines/coa_mapping.py - Client accounts -> reference CAS accounts (P0)
=======================================================================
Suggests, for each client account, the reference account of the Chinese
Accounting Standards chart (企业会计准则应用指南附录 plus commonly used
accounts under the current standards; data/reference/cas_accounts.csv).
The reference chart is a starting point, not a chart every company must
use - a client's own codes and names are matched on several kinds of
evidence, strongest first:

  history     the same client account was confirmed before        100
  peer        an account with this name was confirmed for
              another entity in the engagement                    96
  code+name   the client's first-level code is the reference code
              and the name agrees                                  99
  name        exact reference name                                95
  synonym     a listed synonym (产品销售收入 -> 主营业务收入,
              Sales revenue -> 主营业务收入)                        90
  normalised  name after removing spaces, brackets, 其中：, the
              parent's name and separators                         85
  code only   first-level code matches but the name does not       70
  fuzzy       character similarity x 80 (shown only from 50)

Nothing is ever confirmed here: a suggestion is only a suggestion. The
accounting nature of an account is decided by the auditor on the mapping
screen, because a similar name does not prove the same nature. No LLM.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

SCORES = {"history": 100, "code+name": 99, "peer": 96, "name": 95, "synonym": 90,
          "normalised": 85, "code only": 70}
METHOD_LABELS = {"history": "历史映射", "peer": "跨公司映射", "code+name": "科目编码+名称",
                 "name": "名称精确匹配", "synonym": "中文/英文同义词", "normalised": "标准化名称",
                 "code only": "科目编码（名称不一致）", "fuzzy": "模糊文本匹配",
                 "inherited": "继承上级科目", "manual": "人工映射"}
FUZZY_FLOOR = 50
LONGEST = 200                    # letters of a name that are compared; no account needs more
SUGGESTED, CONFIRMED, UNMAPPED, INHERITED = "Suggested", "Confirmed", "Unmapped", "Inherited"


def std_id(ref_row: dict) -> str:
    code = str(ref_row.get("code") or "").strip()
    return code if code else f"N-{ref_row['name']}"


def norm_name(s: Any) -> str:
    t = unicodedata.normalize("NFKC", str(s or "")[:LONGEST]).lower()
    t = re.sub(r"^(其中[:：]|减[:：]|加[:：])", "", t.strip())
    t = re.sub(r"[\(（\[【].*?[\)）\]】]", "", t)           # (暂估) [人民币]
    t = re.sub(r"[\s_·.,，、'\"&/-]+", "", t)
    return t


def name_variants(name: str, parent_name: str | None = None) -> list[str]:
    """Full name, last segment of '管理费用-研发费用', and without the parent's name."""
    raw = unicodedata.normalize("NFKC", str(name or ""))
    out = [norm_name(raw)]
    parts = [p for p in re.split(r"[-—_/\\｜|:：]", raw) if p.strip()]
    if len(parts) > 1:
        out.append(norm_name(parts[-1]))
    if parent_name:
        p = norm_name(parent_name)
        n = norm_name(raw)
        if p and n.startswith(p) and len(n) > len(p):
            out.append(n[len(p):])
    return [v for i, v in enumerate(out) if v and v not in out[:i]]


def build_index(ref: list[dict]) -> dict:
    """Lookup tables over the reference chart."""
    by_id, by_code, by_name, by_syn = {}, {}, {}, {}
    for r in ref:
        sid = std_id(r)
        by_id[sid] = r
        if str(r.get("code") or "").strip():
            by_code[str(r["code"]).strip()] = sid
        by_name[norm_name(r["name"])] = sid
        for s in str(r.get("synonyms") or "").split(";"):
            if s.strip():
                by_syn.setdefault(norm_name(s), sid)
    return {"by_id": by_id, "by_code": by_code, "by_name": by_name, "by_syn": by_syn}


def _first_level_code(code: str, segments: int = 4) -> str:
    key = re.sub(r"[.\-/ ]", "", str(code or ""))
    return key[:segments] if key[:segments].isdigit() else ""


def _cand(idx: dict, sid: str, method: str, score: float, reason: str) -> dict:
    r = idx["by_id"][sid]
    return {"std_id": sid, "std_code": r.get("code") or "", "std_name": r["name"],
            "fs_line": r.get("fs_line"), "category": r.get("category"),
            "method": method, "method_label": METHOD_LABELS[method],
            "score": round(float(score), 1), "reason": reason}


def suggest(account: dict, idx: dict, history: dict | None = None,
            peers: dict | None = None, top: int = 3) -> list[dict]:
    """
    account: {account_code, account_name, parent_name?, root_code?}
    history: {(code, norm name): std_id} confirmed for this entity before
    peers:   {norm name: std_id} confirmed for other entities
    Returns up to `top` candidates, best first (empty list if nothing fits).
    """
    code = str(account.get("account_code") or "")
    name = account.get("account_name") or ""
    variants = name_variants(name, account.get("parent_name"))
    cands: dict[str, dict] = {}

    def add(sid, method, reason, score=None):
        sc = SCORES.get(method, 0) if score is None else score
        if sid in idx["by_id"] and (sid not in cands or cands[sid]["score"] < sc):
            cands[sid] = _cand(idx, sid, method, sc, reason)

    nn = norm_name(name)
    if history and (code, nn) in history:
        add(history[(code, nn)], "history", "本项目此前已确认相同科目编码及名称")
    if peers and nn in peers:
        add(peers[nn], "peer", "项目内其他公司已确认同名科目")
    flc = _first_level_code(account.get("root_code") or code)
    code_sid = idx["by_code"].get(flc)
    for v in variants:
        if v in idx["by_name"]:
            sid = idx["by_name"][v]
            add(sid, "code+name" if sid == code_sid else "name",
                f"名称与参考科目“{idx['by_id'][sid]['name']}”一致"
                + ("，一级编码相同" if sid == code_sid else ""))
        if v in idx["by_syn"]:
            sid = idx["by_syn"][v]
            add(sid, "code+name" if sid == code_sid else "synonym",
                f"“{name}”是“{idx['by_id'][sid]['name']}”的常见名称")
    if code_sid and code_sid not in cands:
        add(code_sid, "code only", f"一级编码 {flc} 对应参考科目“"
                                   f"{idx['by_id'][code_sid]['name']}”，但名称“{name}”不同，需确认")
    if not any(c["score"] >= SCORES["synonym"] for c in cands.values()):
        best = {}
        for sid, r in idx["by_id"].items():
            names = [r["name"]] + [s for s in str(r.get("synonyms") or "").split(";") if s]
            for v in variants:
                for n in names:
                    k = norm_name(n)
                    if 160 * min(len(v), len(k)) < FUZZY_FLOOR * (len(v) + len(k)):
                        continue                     # too different in length to reach the floor
                    ratio = SequenceMatcher(None, v, k).ratio()
                    if ratio > best.get(sid, (0, ""))[0]:
                        best[sid] = (ratio, n)
        for sid, (ratio, n) in best.items():
            sc = round(ratio * 80, 1)
            if sc >= FUZZY_FLOOR:
                add(sid, "fuzzy", f"与“{n}”文本相似度 {ratio:.0%}", sc)
    return sorted(cands.values(), key=lambda c: (-c["score"], c["std_id"]))[:top]


def effective_mappings(lines: list[dict], mapped: dict[str, dict]) -> dict[str, dict]:
    """
    Each line's mapping: its own (confirmed / suggested) entry, else the
    nearest ancestor's (status Inherited). mapped: {client code: mapping row}.
    """
    by_code: dict[str, dict] = {}
    for ln in lines:                       # the account row, not its auxiliary rows
        if ln["account_code"] not in by_code or not ln.get("auxiliary"):
            by_code[ln["account_code"]] = ln
    out = {}
    for ln in lines:
        code, seen = ln["account_code"], set()
        cur = code
        while cur and cur not in seen:
            seen.add(cur)
            m = mapped.get(cur)
            if m and m.get("std_id") and m.get("status") != UNMAPPED:
                out[code] = dict(m, inherited_from=None if cur == code else cur,
                                 effective_status=m.get("status") if cur == code
                                 else INHERITED)
                break
            cur = (by_code.get(cur) or {}).get("parent_code")
        else:
            out[code] = {"std_id": None, "effective_status": UNMAPPED}
        out.setdefault(code, {"std_id": None, "effective_status": UNMAPPED})
    return out
