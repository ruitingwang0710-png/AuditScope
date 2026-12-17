"""
tokens.py - The shape of a protected identifier (V4.5)
======================================================
Pure helpers, no keys: recognising a token and showing it. Tokens are made
by protect.py with a keyed hash, so the same number always gives the same
token (matching, grouping and saved reviews keep working) while the number
itself cannot be recovered from the token.

    AC-<12 hex>-<last 4>   a bank account or card number
    ID-<12 hex>-<last 4>   an 18-character PRC resident ID number
    CD-<12 hex>-<last 4>   another certificate number (e.g. an organisation code)

The last four characters are kept on purpose: auditors and clients refer to
bank accounts by them, and they are what the pages showed before V4.5.
"""
from __future__ import annotations

import re

TOKEN_RE = re.compile(r"^(AC|ID|CD)-[0-9a-f]{12}-[0-9A-Z]{1,4}$")
KINDS = {"AC": "account", "ID": "person_id", "CD": "certificate"}


def is_token(v) -> bool:
    return isinstance(v, str) and bool(TOKEN_RE.match(v))


def kind(v) -> str | None:
    return KINDS.get(v[:2]) if is_token(v) else None


def last4(v) -> str:
    s = str(v or "")
    if is_token(s):
        return s.rsplit("-", 1)[1]
    return s[-4:]


def masked(v) -> str:
    """Any identifier, token or not, as ****1234; short values keep only one character."""
    if not v:
        return ""
    s = str(v)
    if is_token(s):
        return "****" + last4(s)
    if len(s) <= 4:
        return s[:1] + "*" * (len(s) - 1)
    return "****" + s[-4:]
