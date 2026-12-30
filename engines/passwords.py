"""
engines/passwords.py - Passwords that are guessed first (V6.1)
==============================================================
Pure. NIST SP 800-63B-4 (Sec. 3.1.1.2) has a new password compared with a list of common, expected
and leaked ones, and gives up rules such as "one capital and one symbol", which end in Password1!.
The program brings no list of leaked passwords along. It knows the patterns that make up most of
such a list: a common word or a name with digits around it, also as p@ssw0rd; digits only; keys
that lie side by side; a short piece repeated.

It says why a password is refused, and knows nothing about one that has leaked elsewhere.
"""
from __future__ import annotations

import re
from functools import lru_cache

WORDS = set("""a abc abcd abcde access account accountant accounting admin administrator
ai alibaba angel apple april asdf ashley audit auditing auditor august autumn baby baidu
bailey bank baobao baobei baseball basketball batman beijing best big boss cat changeme
charlie cheese china chongqing chris company computer cookie cpa daniel data database
december default demo dog donald dragon excel family february finance first flower
football freedom friday friend game george ginger god good google group guangzhou guest
hangzhou happy hello help home huawei hunter i iloveyou internet january jennifer
jessica jordan july june killer king kuaiji laogong laopo letmein link linux lisi liwei
login love lovely lover mac magic manager march master may me michael microsoft mima
monday money monkey mother mustang my name nanjing naruto network new ninja november
number october office ok one oracle orange pass passcode passwd password pepper phone
please pokemon princess project qazwsx qq qwe qwer qwerty report robert root sales
samsung secret security september server service shadow shanghai shenji shenzhen
shiwusuo soccer spring star starwars student summer sunday sunshine super superman
support system taobao teacher temp tencent test tester thomas tianjin tiger time today
trust trustno tvxq user wang wangwei wangwu wechat weixin welcome whatever windows
winter with woaini woaiwo wodemima work world wuhan xiaomi year you your zhang zhangsan
zhangwei zhifubao zhongguo""".split())
LEET = str.maketrans("0134578@$!+", "oleastbasit")
ROWS = ("`1234567890-=", "qwertyuiop[]\\", "asdfghjkl;'", "zxcvbnm,./")
SHIFTED = str.maketrans("~!@#$%^&*()_+{}|:\"<>?", "`1234567890-=[]\\;',./")
KEYS = {ch: (r, c) for r, row in enumerate(ROWS) for c, ch in enumerate(row)}


def _beside(a: str, b: str) -> bool:
    """The same, the next in the alphabet or the next on the keyboard."""
    if a == b or a.isalnum() and b.isalnum() and abs(ord(a) - ord(b)) == 1:
        return True
    p, q = KEYS.get(a), KEYS.get(b)
    return bool(p and q) and abs(p[0] - q[0]) <= 1 and abs(p[1] - q[1]) <= 1


def _runs(p: str) -> int:
    """1 for 12345678 and for qwertyui, 2 for qwer1234, as many as letters for a random one."""
    p = p.translate(SHIFTED)
    return 1 + sum(not _beside(a, b) for a, b in zip(p, p[1:]))


@lru_cache(maxsize=1000)
def _words(s: str, most: int) -> bool:
    """Is it made of so many common words, or fewer?"""
    return s in WORDS or most > 1 and any(s[:i] in WORDS and _words(s[i:], most - 1)
                                          for i in range(1, len(s)))


def guessed_first(password: str, names=()) -> tuple[str, str] | None:
    """Why this password is among the first that are tried (Chinese, English), else None. names:
    what stands to reason here, such as the username."""
    p = (password or "").casefold()
    if not re.search(r"[^\d\W_]", p):
        return ("只有数字的密码很快就能试完，生日和手机号更是最先被试的",
                "Digits only are soon tried; birthdays and telephone numbers come first")
    if re.fullmatch(r"(.{1,7}?)\1+", p, re.S):
        return "密码只是把一小段重复了几遍", "The password only repeats a short piece"
    letters, digits = re.sub(r"[\W\d_]", "", p), re.sub(r"\D", "", p)
    if _runs(p) <= max(3, len(p) // 3) or (len(letters) > 2 and _runs(letters) == 1
                                           and (not digits or _runs(digits) == 1)):
        return ("密码是键盘上相邻的键或连续的字符，例如 qwer1234",
                "The password is made of keys side by side or characters in a row, as qwer1234 is")
    core = re.sub(r"^[\W\d_]+|[\W\d_]+$", "", p)
    if any(_words(re.sub(r"[^a-z]", "", x), 2) for x in (core, core.translate(LEET)) if x):
        return ("密码是常见的词加数字或符号，例如 Password1!，属于最先被试的一批",
                "The password is a common word with digits or symbols, as Password1! is: those are "
                "tried first")
    for name in {"auditscope", *names}:
        n = re.sub(r"[\W_]", "", (name or "").casefold())
        flat = re.sub(r"[\W_]", "", p)
        if len(n) >= 3 and n in flat and not re.search(r"[^\d]{4}", flat.replace(n, "|", 1)
                                                       .replace("|", "")):
            return ("密码只是在用户名或系统名称上加了几个字符",
                    "The password only adds some characters to the username or the program's name")
    return None
