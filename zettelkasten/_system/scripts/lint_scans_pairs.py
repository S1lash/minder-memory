"""D.1: which two notes look most like one note told twice.

Comparing everything with everything is millions of pairs, and a model can weigh
a few dozen a night. So the choice is mechanical: among pairs that share a layer,
a type and two tags, those alike enough are candidates, the likeliest go first, and
what has been judged is not asked again while both notes stay as they were.

Likeness is the largest of three numbers, because each finds what the others miss:
the titles (the same event written up twice), the share of the shorter text's
three-word sequences found in the longer one (the same text under another title),
and, for two notes of one source, their file names: a recording worked through twice
gives notes that say the same in other words and are still called alike.
"""

from __future__ import annotations

import re
from collections import Counter

from _common import find_evidence_trail_bounds
from lint_scans_base import KNOWLEDGE, RECORD, Base, Note

# Measured on a base of six thousand notes: twins stand at 0.65 and above, and
# below this there are only notes on the same subject.
CANDIDATE = 0.5
# In a text shorter than this a stock phrase is half of all there is.
MIN_WORDS = 30

# Above this many words the sequences are gone through in four shares, one after
# another: the same result in a quarter of the memory.
_FULL_WORDS = 1_000_000
# Up to here every pair of titles is measured; above it, those whose pieces overlap
# at least this much. The distance is what costs, and on the measured base no title
# pair above CANDIDATE shared less than twice as much.
_ALL_PAIRS = 100_000
_TITLE_HINT = 0.05
# A sequence found in more notes than this is a template's, not a likeness.
_BOILERPLATE = 200
# So that two one-line notes sharing one phrase do not outrank everything.
_MIN_SEQUENCES = 5

_WORD_RE = re.compile(r"\w+")
_HEADING_RE = re.compile(r"(?m)^#{1,6}[ \t].*$")


def pair_names(base: Base) -> dict:
    """How a note is called in a pair: its file name, or its path when two files
    share the name."""
    seen = Counter(n.stem for n in base.notes)
    return {n.rel: n.stem if seen[n.stem] == 1 else n.rel for n in base.notes}


def words_of(note: Note) -> list:
    """The words of the text itself: headings come from a template, and the trail
    tells where a note came from, not what it says."""
    body, trail = note.body, find_evidence_trail_bounds(note.body)
    if trail:
        body = body[:trail[0]] + "\n" + body[trail[1]:]
    return _WORD_RE.findall(_HEADING_RE.sub("", body).lower())


def _title(note: Note) -> str:
    return " ".join(str(note.get("title") or note.stem).lower().split())


def _file_name(note: Note) -> str:
    """The words of the file name, without the day and the kind of note before them."""
    return re.sub(r"\A\d{8}-(?:[a-z]+-)?", "", note.stem).replace("-", " ").lower()


def _candidates(base: Base) -> list:
    return [n for n in base.of(RECORD, KNOWLEDGE)
            if n.fm is not None and not n.archived and n.get("status") not in ("archived", "merged-into")]


def _eligible_rows(notes: list) -> list:
    """For each note, a bit set of the later notes it may be a duplicate of."""
    tags: dict = {}
    layers: dict = {}
    types: dict = {}
    untyped = 0
    for i, note in enumerate(notes):
        for tag in set(note.items("tags")):
            tags[tag] = tags.get(tag, 0) | 1 << i
        layers[note.kind] = layers.get(note.kind, 0) | 1 << i
        for kind in note.items("types"):
            types[kind] = types.get(kind, 0) | 1 << i
        if not note.items("types"):
            untyped |= 1 << i
    rows = []
    for i, note in enumerate(notes):
        once = twice = 0
        for tag in set(note.items("tags")):
            twice |= once & tags[tag]
            once |= tags[tag]
        row = twice & layers[note.kind]
        if note.items("types"):
            alike = untyped
            for kind in note.items("types"):
                alike |= types[kind]
            row &= alike
        rows.append(row >> (i + 1) << (i + 1))
    return rows


class _Sequences:
    """Three-word sequences of notes as numbers, the same for the same words."""

    def __init__(self):
        self._numbers: dict = {}

    def of(self, words: list) -> set:
        numbers = self._numbers
        ids = [numbers.setdefault(w, len(numbers)) for w in words]
        return {a << 48 | b << 24 | c for a, b, c in zip(ids, ids[1:], ids[2:])}


def _share(shared: Counter, sizes: list) -> dict:
    return {p: k / max(min(sizes[p[0]], sizes[p[1]]), _MIN_SEQUENCES) for p, k in shared.items()}


def _count_shared(parts: list, rows: list, shared: Counter) -> None:
    """Add up what the eligible pairs have in common."""
    where: dict = {}
    for i, own in enumerate(parts):
        for part in own:
            where.setdefault(part, []).append(i)
    for places in where.values():
        if 1 < len(places) <= _BOILERPLATE:
            for n, i in enumerate(places):
                row = rows[i]
                shared.update((i, j) for j in places[n + 1:] if row >> j & 1)


def _text_likeness(notes: list, rows: list) -> dict:
    """(i, j) -> share of the shorter text's sequences that the longer one has too."""
    sequences, shared = _Sequences(), Counter()
    words = [words_of(n) for n in notes]
    words = [text if len(text) >= MIN_WORDS else [] for text in words]
    sizes = [0] * len(notes)
    shares = 1 if sum(map(len, words)) < _FULL_WORDS else 4
    for turn in range(shares):
        parts = [{s for s in sequences.of(text) if (s * 0x9E3779B97F4A7C15 >> 40) % shares == turn} for text in words]
        sizes = [size + len(own) for size, own in zip(sizes, parts)]
        _count_shared(parts, rows, shared)
    return _share(shared, sizes)


def _title_grams(title: str) -> set:
    """The whole title and its five-letter pieces: what a near twin shares."""
    return {title} | {title[n:n + 5] for n in range(len(title) - 4)}


class _Title:
    """A title ready to be compared many times (bit-parallel edit distance)."""

    __slots__ = ("text", "size", "places")

    def __init__(self, text: str):
        self.text, self.size = text, len(text)
        self.places: dict = {}
        for n, ch in enumerate(text):
            self.places[ch] = self.places.get(ch, 0) | 1 << n

    def distance(self, other: "_Title") -> int:
        if not self.size:
            return other.size
        full, top = (1 << self.size) - 1, 1 << (self.size - 1)
        plus, minus, score = full, 0, self.size
        for ch in other.text:
            eq = self.places.get(ch, 0)
            diagonal = (((eq & plus) + plus) ^ plus) | eq | minus
            up = minus | ~(diagonal | plus) & full
            down = plus & diagonal
            if up & top:
                score += 1
            elif down & top:
                score -= 1
            up = (up << 1 | 1) & full
            down = (down << 1) & full
            plus = down | ~(diagonal | up) & full
            minus = up & diagonal
        return score


def _later(row: int):
    """The positions of the set bits of a row."""
    bits = format(row, "b")[::-1]
    at = bits.find("1")
    while at >= 0:
        yield at
        at = bits.find("1", at + 1)


def _name_likeness(notes: list, rows: list) -> dict:
    """(i, j) -> likeness of the file names of two notes made from one source."""
    sources: dict = {}
    for i, note in enumerate(notes):
        source = str(note.get("source") or "").strip()
        if source:
            sources[source] = sources.get(source, 0) | 1 << i
    own = [row & sources.get(str(note.get("source") or "").strip(), 0) for note, row in zip(notes, rows)]
    return _title_likeness(notes, own, _file_name)


def _title_likeness(notes: list, rows: list, name=_title) -> dict:
    """(i, j) -> likeness of the titles, where a title says anything. A meeting that
    repeats keeps its title and is another meeting, so two records are compared only
    within a day."""
    plain = [name(n) for n in notes]
    rows = list(rows)
    days: dict = {}
    for i, note in enumerate(notes):
        if note.kind == RECORD and note.created:
            days[note.created] = days.get(note.created, 0) | 1 << i
    for i, note in enumerate(notes):
        if note.kind == RECORD:
            rows[i] &= days.get(note.created, 0)
    if sum(bin(row).count("1") for row in rows) <= _ALL_PAIRS:
        pool = [(i, j) for i, row in enumerate(rows) for j in _later(row)]
    else:
        pieces, shared = [_title_grams(t) for t in plain], Counter()
        _count_shared(pieces, rows, shared)
        pool = [p for p, share in _share(shared, list(map(len, pieces))).items() if share >= _TITLE_HINT]
    titles = [_Title(t) for t in plain]
    out = {}
    for i, j in pool:
        longest = max(titles[i].size, titles[j].size, 1)
        # The distance is at least the difference in length: no need to measure it.
        if min(titles[i].size, titles[j].size) >= CANDIDATE * longest:
            out[i, j] = 1 - titles[i].distance(titles[j]) / longest
    return out


_MEASURES = (_title_likeness, _text_likeness, _name_likeness)


def likeness(a: Note, b: Note) -> float:
    """How alike two given notes are, whatever their tags say."""
    pair, row = [a, b], [0b10, 0]
    return max((score for measure in _MEASURES for score in measure(pair, row).values()), default=0.0)


def likeliest(base: Base) -> list:
    """`(a, b, likeness, note_a, note_b)` of every pair alike enough, `a` before `b`,
    the likeliest first."""
    names = pair_names(base)
    notes = sorted(_candidates(base), key=lambda n: names[n.rel])
    rows = _eligible_rows(notes)
    scores: dict = {}
    for measure in _MEASURES:
        for pair, score in measure(notes, rows).items():
            if score >= CANDIDATE:
                scores[pair] = max(round(score, 6), scores.get(pair, 0))
    return [(names[notes[i].rel], names[notes[j].rel], scores[i, j], notes[i], notes[j])
            for i, j in sorted(scores, key=lambda p: (-scores[p], p))]
