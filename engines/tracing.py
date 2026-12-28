"""
tracing.py - What tells one exported table from all others (V5.9)
=================================================================
Pure functions over cells; exports.py keeps the register and the keys.

A mark never changes a value, a text or the order of rows: a table whose figures
were altered to carry it would be worthless as audit evidence. Two things are used:

  marks         the last two bits of red, green and blue of each cell's font colour,
                at most 3 of 255 away from the colour the cell had. They follow from a
                key of this export and the cell's own text, so every cell speaks for
                itself: a few cells are enough, in any order and in another workbook.
                Cells of another file fit by chance in 1 of 64 cases.
  fingerprint   for what has lost its colours (values only, CSV, typed in): keyed
                hashes of the texts, how often each occurs, and which two stand in
                one row. An amount on its day hardly fits by accident, a clerk on a
                day does. It says which exports held these rows. The client has the
                same data, so it is a clue, no proof.

Both look at a cell's text in one form (plain), whatever program it went through:
"1,265,100.00", 1265100 and -1265100.0 are the same. And both say how likely it is that
so much fits by accident (by_chance): below a limit the export is named, above it not.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import math
import re
import unicodedata
from functools import cached_property
from typing import NamedTuple

import numpy as np

_DATE = re.compile(r"(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})\s*日?"
                   r"(?:[ Tt](\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?)?")
_NUMBER = re.compile(r"[(]?[-+]?[¥$]?\s*[-+]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?%?[)]?")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_WHEN = re.compile(_DAY.pattern + r"( \d{2}:\d{2})?")
MAX_FONTS = 500              # Excel opens at most 512 different fonts in a workbook
MAGIC = b"ASFP1"
WIDE = 40                    # cells compared per row
RARE = 0.25                  # rows expected to have two texts by accident: up to here a pair says
                             # something, and only such pairs are kept
FITS = 0.75                  # of these pairs, for a row to count as found,
MOST = 0.5                   # and of all of its pairs, also of those with a date
ENOUGH = 0.3                 # of the rows, for an export to be named,
CHANCE = 0.02                # and at most this likely by accident
SAME = 0.95                  # of the best one's rows: as good as the best
_32, _36 = np.uint64(32), np.uint64(36)


# ----------------------------------------------------------------- one form for every cell
def _number(x: float) -> str:
    return f"{abs(x):.2f}".rstrip("0").rstrip(".") or "0"


def _time(year, month, day, hour=0, minute=0) -> str:
    """To the minute, as a spreadsheet shows it; a day has no time or midnight."""
    day = f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    hour, minute = int(hour or 0), int(minute or 0)
    return f"{day} {hour:02d}:{minute:02d}" if hour or minute else day


def written(v) -> str:
    """A cell's text without what a change of program or format alters; "" for an empty one."""
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (dt.datetime, dt.date)):
        return "" if v != v else _time(*v.timetuple()[:5])            # pandas' NaT
    if isinstance(v, (int, np.integer)):
        return str(abs(int(v)))
    if isinstance(v, (float, np.floating)):
        return _number(float(v)) if math.isfinite(v) else ""
    s = unicodedata.normalize("NFKC", str(v))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    s = " ".join(s.split())
    if m := _DATE.fullmatch(s):
        return _time(*m.groups())
    if m := _NUMBER.fullmatch(s):
        t = re.sub(r"[^\d.]", "", s)
        if "." not in t and len(t) > 15:                             # more than a float holds
            return t.lstrip("0") or "0"
        return _number(float(t) / 100 if s.rstrip(")").endswith("%") else float(t))
    return s


def plain(v) -> str:
    """The same as it is compared: capitals do not count."""
    return written(v).lower()


def figure(text: str) -> bool:
    return text.replace(".", "", 1).isdigit()


def telling(text: str) -> bool:
    """Is it rare enough to say something by itself? Not a date, a round figure or a short word."""
    if _DAY.fullmatch(text):
        return False
    return len(text.replace(".", "").strip("0")) >= 4 if figure(text) else len(text) >= 6


# ----------------------------------------------------------------- marks
def export_key(key: bytes, number: str) -> bytes:
    """The key of one export's marks, from the workspace's."""
    return hashlib.blake2b(number.encode(), key=key, digest_size=32).digest()


def mark(key: bytes, text: str) -> int:
    """The six bits that this text carries in the export with this key."""
    return hashlib.blake2b(text.encode("utf-8"), key=key, digest_size=1).digest()[0] & 63


def _rgb(color) -> tuple[int, int, int] | None:
    """None for a colour that depends on the workbook's theme, other than its plain black."""
    if color is None or color.type == "theme" and color.theme == 1 and not color.tint:
        return 0, 0, 0
    if color.type != "rgb" or not isinstance(color.rgb, str):
        return None
    return tuple(int(color.rgb[-6:][i:i + 2], 16) for i in (0, 2, 4))


def put_marks(wb, key: bytes) -> int:
    """Mark every cell of an openpyxl workbook; the last step before it is saved. Returns the
    number of cells marked: past MAX_FONTS a cell stays as it is."""
    from openpyxl.styles.colors import Color
    styles, bits, n = {}, {}, 0
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                text = plain(cell.value)
                if not text:
                    continue
                if text not in bits:
                    bits[text] = mark(key, text)
                b = bits[text]
                look = tuple(cell._style or ()), b
                if look not in styles:
                    rgb = _rgb(cell.font.color)
                    if rgb is None or len(wb._fonts) >= MAX_FONTS:
                        styles[look] = None
                    else:
                        font = copy.copy(cell.font)
                        font.color = Color(rgb="FF" + "".join(
                            f"{v & ~3 | b >> shift & 3:02X}" for v, shift in zip(rgb, (4, 2, 0))))
                        cell.font = font
                        styles[look] = copy.copy(cell._style)
                if styles[look] is not None:
                    cell._style = copy.copy(styles[look])
                    n += 1
    return n


def seen_bits(color) -> int:
    """What a cell's font colour carries; 0 also for one without a mark, such as plain black.
    One in 64 marks is 0 as well: they are left out, and a file's own cells do not count."""
    if color is None or color.type != "rgb" or not isinstance(color.rgb, str):
        return 0
    r, g, b = _rgb(color)
    return (r & 3) << 4 | (g & 3) << 2 | b & 3


def by_chance(fits: int, of: int, each: float = 1 / 64) -> float:
    """At most this likely: so many of a file that does not come from the export fit, where each
    one does by accident as given; for a cell's mark that is 1/64."""
    if fits <= of * each:
        return 1.0
    p = fits / of                                                    # Chernoff's bound
    d = p * math.log(p / each) + ((1 - p) * math.log((1 - p) / (1 - each)) if p < 1 else 0)
    return math.exp(-of * d)


# ----------------------------------------------------------------- fingerprint
def entries(texts) -> list[tuple[str, ...]]:
    """What is compared of a table: each row once, without line numbers and other short ones.
    Nothing of a heading or a sentence, which have no figure or date, and nothing of a row in
    which no text is rare. texts: as written() gives them."""
    out = {}
    for row in texts:
        row = [t.lower() for t in row]
        some = tuple(t for t in dict.fromkeys(row) if len(t) > 3 or t and not figure(t))[:WIDE]
        if (len(some) > 1 and any(map(telling, some))
                and any(figure(t) or _WHEN.fullmatch(t) for t in row)):
            out[some] = True
    return list(out)


class Rows:
    """The cells of a table, row by row, as numbers that say nothing without the key."""

    def __init__(self, cells: list[tuple], size: list[int]):
        h, telling_, date, figure_ = zip(*cells) if cells else [()] * 4
        self.hash = np.array(h, np.uint64)
        self.telling, self.date, self.figure = (np.array(x, bool)
                                                for x in (telling_, date, figure_))
        self.size = np.array(size, int)                               # cells in each row
        self.row = np.repeat(np.arange(len(size)), self.size)         # and the row of each cell

    def __len__(self) -> int:
        return len(self.size)

    def blocks(self, n: int = 20_000):
        """Each two cells of one row, one of them telling, for some rows at a time."""
        start = np.cumsum(self.size) - self.size
        for k in np.unique(self.size):
            i, j = np.triu_indices(k, 1)
            first = start[self.size == k]
            for x in range(0, len(first), n):
                a, b = ((first[x:x + n, None] + y).ravel() for y in (i, j))
                use = self.telling[a] | self.telling[b]
                yield a[use], b[use]

    @cached_property
    def pairs(self) -> tuple[np.ndarray, np.ndarray]:
        return tuple(np.concatenate(x) for x in zip((np.zeros(0, int),) * 2, *self.blocks()))

    def both(self, a, b) -> np.ndarray:
        return ((self.hash[a] + self.hash[b]) >> _32).astype("<u4")


class Hashes:
    """Makes Rows out of entries, all with the same key."""

    def __init__(self, key: bytes):
        self.key, self.known = key, {}

    def _of(self, text: str) -> tuple[int, bool, bool, bool]:
        if text not in self.known:
            h = hashlib.blake2b(text.encode("utf-8"), key=self.key, digest_size=8).digest()
            says = telling(text)
            self.known[text] = (int.from_bytes(h, "little"), says, bool(_WHEN.fullmatch(text)),
                                says and figure(text))
        return self.known[text]

    def rows(self, rows) -> Rows:
        cells = [[self._of(t) for t in row] for row in rows]
        return Rows([c for row in cells for c in row], [len(row) for row in cells])


class Print(NamedTuple):
    rows: int                # of the export
    limit: int               # the pairs kept: often of the one text + often of the other, at most
    texts: np.ndarray        # 28 bits of each text's hash, sorted
    often: np.ndarray        # in how many rows it stands: 2 ** often, and less than twice that
    pairs: np.ndarray        # 32 bits for two texts that stand in one row, sorted


def fingerprint(t: Rows) -> bytes:
    """What is kept for an export: 20 to 100 bytes per row. A pair that is left out would stand
    in many rows anyway: of n rows with x of the one text and y of the other, x * y / n."""
    texts, at, count = np.unique(t.hash >> _36, return_inverse=True, return_counts=True)
    often = np.minimum(np.frexp(count)[1] - 1, 15)
    limit = max(0, math.frexp(RARE * len(t))[1] - 1)
    kept = [np.zeros(0, "<u4")]
    for a, b in t.blocks():
        rare = often[at[a]] + often[at[b]] <= limit
        kept.append(np.unique(t.both(a[rare], b[rare])))
    texts = (texts.astype("<u4") << 4 | often.astype("<u4")).astype("<u4")
    return (MAGIC + bytes([limit]) + len(t).to_bytes(4, "little") + len(texts).to_bytes(4, "little")
            + texts.tobytes() + np.unique(np.concatenate(kept)).tobytes())


def read_fingerprint(data: bytes) -> Print:
    n = int.from_bytes(data[10:14], "little")
    if data[:5] != MAGIC or len(data) < 14 + 4 * n or len(data) % 4 != 2:
        raise ValueError("不是指纹文件，或已损坏")
    texts = np.frombuffer(data, "<u4", n, 14)
    return Print(int.from_bytes(data[6:10], "little"), data[5], texts >> 4,
                 (texts & 15).astype(int), np.frombuffer(data, "<u4", -1, 14 + 4 * n))


def _find(kept: np.ndarray, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where in a sorted list, and whether at all."""
    if not len(kept):
        return np.zeros(len(x), int), np.zeros(len(x), bool)
    at = np.minimum(np.searchsorted(kept, x), len(kept) - 1)
    return at, kept[at] == x


def compare(t: Rows, export: Print) -> tuple[np.ndarray, np.ndarray]:
    """
    For each row of a file: whether it stands in the export, as far as can be seen, and how likely
    it would fit by accident: 1 if there is nothing in it to tell by.

    MOST of a row has to be in the export, also with its date: what recurs every month is the
    same but for the date. In a large export that is not enough, as its days, people, accounts
    and companies stand together in some row anyway; so FITS of the pairs that say something have
    to be in it. How likely this is by accident tells the rarest of them, an amount or a date
    being one of the two: a company and its account number always go together.
    """
    a, b = t.pairs
    at, known = _find(export.texts, (t.hash >> _36).astype("<u4"))
    often, both = export.often[at] if len(export.texts) else at, known[a] & known[b]
    rare = both & (often[a] + often[b] <= export.limit)
    stands = both & ~rare                                             # in some row or other
    stands[rare] = _find(export.pairs, t.both(a[rare], b[rare]))[1]
    dated = t.date[a] | t.date[b]

    def count(which):
        return np.bincount(t.row[a[which]], minlength=len(t))

    fits = ((count(stands) >= MOST * count(slice(None)))
            & (count(stands & dated) >= MOST * count(dated))
            & (count(stands & rare) >= FITS * count(rare)))
    says = stands & rare & (dated | t.figure[a] | t.figure[b])
    a, b, rows = a[says], b[says], 1.5 * 2.0 ** often - 0.5           # the middle of its range
    chance = np.ones(len(t))
    np.minimum.at(chance, t.row[a], rows[a] * rows[b] / max(1, export.rows))
    return fits, np.where(fits, chance, 1)


def holders(fits: list[np.ndarray], chance: list[np.ndarray], sheet: np.ndarray
            ) -> list[list[int]]:
    """Which exports hold the rows of a file; fits and chance are from compare, one per export,
    and sheet says where a row stands. All exports that hold the same rows form a group: the rows
    cannot tell them apart. What the first group does not hold may come from another export."""
    groups: list[list[int]] = []
    left = np.ones(len(sheet), bool)
    found = [f & (c < 1) for f, c in zip(fits, chance)]
    while len(groups) < 5:
        named = [i for i, f in enumerate(fits) if _named(f[left], chance[i][left], sheet[left])]
        if not named:
            break
        best = max((found[i] & left for i in named), key=np.count_nonzero)
        # Not only those that are named by themselves. A row that says enough in a year's export
        # may say too little in that of its month, where every fifth row is of the same day; and
        # that was the source.
        groups.append([i for i, f in enumerate(fits)
                       if np.count_nonzero(f & best) >= SAME * np.count_nonzero(best)])
        for i in groups[-1]:
            left &= ~found[i]
    return groups


def _named(fits: np.ndarray, chance: np.ndarray, sheet: np.ndarray) -> bool:
    """Of a sheet, or of all: a good part of the rows that can be told, and not by accident."""
    found = fits & (chance < 1)
    got, of, by = (np.append(x, x.sum()) for x in (
        np.bincount(sheet, w) for w in (found, found | ~fits, found * chance)))
    return any(g and g >= ENOUGH * n and by_chance(g, n, c / g) <= CHANCE
               for g, n, c in zip(got, of, by))
