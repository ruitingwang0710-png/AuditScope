"""
engines/unseen.py - What a text holds and nobody sees (V6.1)
============================================================
Pure helpers. Two texts can look the same to a person and be different to a program: 华辰科技 with
a zero-width character in it is no longer the related party 华辰科技, and a card number in
full-width digits is no longer sixteen digits. Somebody who wants to be missed uses that; more
often it has come along with something copied from a web page.

  UNSEEN    control characters, and those Unicode calls "default ignorable": zero width, soft
            hyphen, direction marks, tags, variation selectors
  plain()   a text as a person reads it: without them, and with one form for every digit
"""
from __future__ import annotations

import re
import unicodedata

UNSEEN = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f"
    "\u200b-\u200f\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb"
    "\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]+")
_OTHER_DIGIT = re.compile(r"[^\D0-9]")


def plain(s: str) -> str:
    if s.isascii():
        return s if s.isprintable() else UNSEEN.sub("", s)
    s = UNSEEN.sub("", unicodedata.normalize("NFKC", s))
    return _OTHER_DIGIT.sub(lambda m: str(unicodedata.decimal(m[0])), s)
