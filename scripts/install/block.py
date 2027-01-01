"""The managed block in a runtime's instruction file — text in, text out; no file is touched here.

The file is the user's and the span between our two markers is the engine's. Everything
hangs on telling the two apart, so a layout in which that is a guess is a problem to
report, never one to repair: a splice over a wrong span deletes the user's words, or
another tool's.
"""

import re
from typing import Dict, Iterator, List, NamedTuple, Optional, Sequence, Tuple

from .tables import GlobalFile

# Other tools and older clones look for these literals: they never change.
BEGIN = "<!-- MINDER-MEMORY BEGIN — managed by install.sh, do not edit by hand -->"
END = "<!-- MINDER-MEMORY END -->"

# `<!-- BEGIN X … -->` and `<!-- X BEGIN … -->`, whole lines.
_FOREIGN = re.compile(r"<!--\s*(?:(?P<verb>BEGIN|END)\s+(?P<after>\S+)"
                      r"|(?P<before>\S.*?)\s+(?P<verb2>BEGIN|END))(?=\s|$).*-->$")
_BASE = re.compile(r"\*\*Minder Memory base:\*\* `([^`\r\n]+)`")
_FENCE = re.compile(r" {0,3}(?P<run>`{3,}|~{3,})(?P<info>[^\r\n]*)")


class Marker(NamedTuple):
    line: int
    name: Optional[str]     # None for ours
    opens: bool


def base_line(base: str) -> str:
    """The line every reader finds the base by; `base` is the folder, POSIX, without a slash."""
    return f"**Minder Memory base:** `{base}/`\n"


def base_in(text: str) -> Optional[str]:
    """The base a text names on that line, without the slash; None when it names none."""
    found = _BASE.search(text)
    return found[1].rstrip("/") if found else None


def render(rows: Sequence[GlobalFile], prefix: str, base: str) -> str:
    """The block of a runtime that follows imports; `prefix` is the folder they go through."""
    imports = "".join(f"- @{prefix}/{row.name}\n" for row in rows)
    return wrap(f"{base_line(base)}\n{imports}")


def wrap(body: str) -> str:
    """`body`, LF and with its last line ended, between our markers."""
    return f"{BEGIN}\n{body}{END}\n"


def is_one(body: str) -> bool:
    """Is `body` between our markers read back as one block, with nothing in it that ends it?"""
    return not problems(wrap(body)) and current(wrap(body)) == [wrap(body)]


def _lines(text: str) -> List[str]:
    return re.findall(r"[^\n]*\n|[^\n]+", text)


def _fenced(lines: Sequence[str]) -> Iterator[int]:
    """Indexes of the lines inside a closed code fence. An unclosed fence quotes nothing here."""
    at = 0
    while at < len(lines):
        opened = _FENCE.match(lines[at])
        if opened and not (opened["run"][0] == "`" and "`" in opened["info"]):
            for end in range(at + 1, len(lines)):
                closing = _FENCE.match(lines[end])
                if closing and closing["run"].startswith(opened["run"]) \
                        and not closing["info"].strip():
                    yield from range(at, end + 1)
                    at = end
                    break
        at += 1


def _markers(lines: Sequence[str]) -> List[Marker]:
    quoted = set(_fenced(lines))
    found = []
    for number, line in enumerate(lines):
        line = line.rstrip()
        if number in quoted or not line.startswith("<!--"):
            continue
        if line in (BEGIN, END):
            found.append(Marker(number, None, line == BEGIN))
            continue
        foreign = _FOREIGN.match(line)
        if foreign:
            found.append(Marker(number, foreign["after"] or foreign["before"],
                                (foreign["verb"] or foreign["verb2"]) == "BEGIN"))
    return found


def _spans(markers: Sequence[Marker]) -> Tuple[List[Tuple[int, int]], List[str]]:
    """Our spans as (first, last) line, and what keeps them from being told apart."""
    spans, problems, open_at = [], [], None
    for mark in markers:
        if mark.name is not None:
            continue
        if mark.opens and open_at is None:
            open_at = mark.line
        elif not mark.opens and open_at is not None:
            spans.append((open_at, mark.line))
            open_at = None
        else:
            problems.append(f"line {mark.line + 1}: a {'BEGIN' if mark.opens else 'END'} marker "
                            "of ours without its pair")
    if open_at is not None:
        problems.append(f"line {open_at + 1}: a BEGIN marker of ours that is never closed")
    return spans, problems


def problems(text: str) -> List[str]:
    """Why our span cannot be told from someone else's text; empty when it can."""
    markers = _markers(_lines(text))
    spans, found = _spans(markers)
    opened: Dict[str, int] = {}
    for mark in markers:
        if mark.name is None:
            continue
        for first, last in spans:
            if first < mark.line < last:
                found.append(f"line {mark.line + 1}: a marker of {mark.name} inside our block")
        if mark.opens:
            opened[mark.name] = mark.line
        elif mark.name in opened:
            start = opened.pop(mark.name)
            found += [f"line {first + 1}: our block stands inside the block of {mark.name}"
                      for first, last in spans if start < first and last < mark.line]
    return found


def current(text: str) -> List[str]:
    """Our blocks as they stand, line ends normalised to LF and the last one present."""
    lines = _lines(text)
    return ["".join(lines[first:last + 1]).replace("\r\n", "\n").rstrip("\n") + "\n"
            for first, last in _spans(_markers(lines))[0]]


def eol(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def put(text: str, block: str) -> str:
    """`text` with one block of ours: in place of the first one, or after the user's text."""
    lines = _lines(text)
    spans, _ = _spans(_markers(lines))
    block = block.replace("\n", eol(text))
    if not spans:
        return text + eol(text) + block
    for index, (first, last) in reversed(list(enumerate(spans))):
        lines[first:last + 1] = [] if index else [block]
    return "".join(lines)


def take_out(text: str, separator: str) -> str:
    """`text` without our blocks, and without the separator `put` is known to have added.

    The separator stays when removing it would join two of the user's lines.
    """
    lines = _lines(text)
    spans, _ = _spans(_markers(lines))
    if not spans:
        return text
    before, after = "".join(lines[:spans[0][0]]), lines[spans[0][0]:]
    offset = spans[0][0]
    for first, last in reversed(spans):
        del after[first - offset:last + 1 - offset]
    rest = "".join(after)
    if separator and before.endswith(separator):
        bare = before[:-len(separator)]
        if not rest or not bare or bare.endswith("\n"):
            before = bare
    return before + rest
