"""Standing questions: one open item per type and subject in the clarifications queue.

A condition that holds for a month is one question with today's numbers, not
thirty identical ones. So a program that raises the same thing every run goes
through here instead of appending text:

    upsert(root, type, subject, body, date) -> "added" | "refreshed" | "unchanged"
    close(root, type, subject, rationale, action) -> bool
    is_suppressed(root, type, subject) -> bool

The program owns only what lies between the two markers. Whatever the owner
adds to the item outside them survives every refresh byte for byte and goes to
the archive with the item. An item without the markers was written by somebody
else: it is never edited or closed here, and it counts as open, so nothing is
added beside it.

A question the owner put off with `suppress-until` is not raised before its date,
whoever asks: `upsert` looks for that answer itself.

The caller holds its own pipeline lock; this module takes none.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from datetime import date as _date
from pathlib import Path

import people_core as core
import people_lib as pl

_ENGINE = str(Path(__file__).resolve().parents[3] / "scripts")
if _ENGINE not in sys.path:
    sys.path.append(_ENGINE)

from lib.portable import write_bytes_atomic  # noqa: E402

BEGIN = "<!-- standing:begin -->"
END = "<!-- standing:end -->"
AS_OF = "**As of:** "
CLOSED_HERE = "**Closed-by:** program"    # what tells such an item from one the owner answered

# These two were appended one per occurrence, so a base may hold a pile of old
# ones; the standing question has to be able to start beside them.
MAY_STAND_BESIDE = ("role-repeated-degradation", "role-repeated-error")

TEMPLATE_REL = "_system/state/CLARIFICATIONS.template.md"
_MINIMAL_QUEUE = f"# Clarifications Needed\n\n---\n\n{core.OPEN_ITEMS}\n\n---\n\n{core.RESOLVED_ITEMS}\n"
_MINIMAL_ARCHIVE = f"# Clarifications Archive\n\n---\n\n{core.RESOLVED_ITEMS}\n"

_FIELD_RE = re.compile(r"^\*\*([^*\n]+?):\*\*[ \t]*(.*)$")
_DATE_RE = re.compile(r"\bdate:\s*[\"'`]?(\d{4}-\d{2}-\d{2})")


@dataclass(frozen=True)
class Item:
    """One `###` item. `end` is past its closing `---`: what a program appended
    below that line (a log bullet, a new group) is not part of the item."""

    start: int
    end: int
    resolved: bool
    fields: dict
    lines: tuple

    @property
    def type(self) -> str:
        return self.fields.get("Type", "").strip("`").strip()

    @property
    def subject(self) -> str:
        return plain(self.fields.get("Subject", ""))

    @property
    def span(self) -> tuple | None:
        """Offsets of the two marker lines, or None when the pair is not whole:
        a half-deleted pair says somebody edited there, and guessing where the
        program's text ends would cost them their words."""
        begins = [i for i, line in enumerate(self.lines) if line.strip() == BEGIN]
        ends = [i for i, line in enumerate(self.lines) if line.strip() == END]
        if len(begins) == len(ends) == 1 and begins[0] < ends[0]:
            return begins[0], ends[0]
        return None

    @property
    def written_in(self) -> bool:
        """Whether anybody but the program has left a word in a marked item."""
        begin, end = self.span or (0, 0)
        outside = [line.strip() for line in self.lines[1:begin] + self.lines[end + 1:]]
        return any(line not in ("", "---") and not line.startswith(("**Type:**", "**Subject:**")) for line in outside)


def plain(subject: str) -> str:
    """A subject as it is compared: one line, without the code quotes some
    producers put around identifiers."""
    return " ".join(str(subject).split()).strip("`").strip()


def parse(text: str, archive: bool = False) -> list:
    """Every item of a queue (or archive) file, headings in code fences ignored.

    A group heading such as `## lint 2026-01-31 …` holds open items wherever it
    stands, below `## Resolved Items` too: only that section itself is closed."""
    lines = text.split("\n")
    fenced = pl.fenced_lines(lines)
    heads = [i for i, line in enumerate(lines)
             if not fenced[i] and line.startswith(("## ", "### "))]
    items, resolved = [], archive
    for n, start in enumerate(heads):
        if lines[start].startswith("## "):
            resolved = archive or lines[start].strip() == core.RESOLVED_ITEMS
            continue
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        rule = next((i for i in range(end - 1, start, -1)
                     if lines[i].strip() == "---" and not fenced[i]), None)
        end = end if rule is None else rule + 1
        fields: dict = {}
        for i in range(start + 1, end):
            m = None if fenced[i] else _FIELD_RE.match(lines[i])
            if m:
                fields.setdefault(m.group(1).strip(), m.group(2).strip())
        items.append(Item(start, end, resolved or fields.get("Applied", "").lower() == "yes",
                          fields, tuple(lines[start:end])))
    return items


def _read(root: Path, rel: str) -> str | None:
    """None only when there is no file. One that cannot be decoded raises: taking
    it for a missing file would replace the owner's queue with an empty one."""
    path = Path(root) / rel
    return pl._read_text(path) if path.is_file() else None


def items_of(root: Path) -> list:
    """The items of the queue, open and resolved."""
    text = _read(root, core.QUEUE_REL)
    return [] if text is None else parse(text)


def _find(items: list, type: str, subject: str) -> Item | None:
    """The open item, a marked one first: beside it older ones may stand."""
    same = [i for i in items if not i.resolved and i.type == type and i.subject == plain(subject)]
    return next((i for i in same if i.span), same[0] if same else None)


def _own_text(body: str) -> list:
    """The body as lines that cannot end the item or the marked part early."""
    out = []
    for line in body.replace("\r\n", "\n").strip("\n").split("\n"):
        if line.strip() in (BEGIN, END, "---"):
            continue
        out.append(" " + line if line.startswith(("## ", "### ")) else line)
    return out


def _block(type: str, subject: str, own: list, date: str, title: str | None) -> list:
    subject = " ".join(str(subject).split())
    return [f"### {date} — {type}: {title or subject}", "",
            f"**Type:** {type}", f"**Subject:** {subject}",
            BEGIN, AS_OF + date, *own, END, "", "---", ""]


def _new_queue(root: Path, date: str) -> str:
    for base in (Path(root), Path(__file__).resolve().parents[2]):
        text = _read(base, TEMPLATE_REL)
        if text is not None and text.split("\n").count(core.OPEN_ITEMS) == 1:
            return text.replace("REPLACE_WITH_DATE", date)
    return _MINIMAL_QUEUE


def _insert(lines: list, heading: str, block: list) -> None:
    """Put a block first under a heading; the `_(empty …)_` line that stood
    there stops being true and leaves."""
    fenced = pl.fenced_lines(lines)
    at = next((i for i, line in enumerate(lines) if line.strip() == heading and not fenced[i]), None)
    if at is None:
        lines[:] = core._core(lines) + ["", heading, ""]
        at = len(lines) - 2
    at += 1
    while at < len(lines) and not lines[at].strip():
        at += 1
    if at < len(lines) and lines[at].strip().startswith("_(empty"):
        del lines[at]
        while at < len(lines) and not lines[at].strip():
            del lines[at]
    if lines[at - 1].strip():
        block = [""] + block
    lines[at:at] = block


def _write(root: Path, rel: str, lines: list) -> None:
    """Whole or not at all: a stopped run must not leave half of the owner's queue."""
    path, text = Path(root) / rel, "\n".join(lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, pl._lf(text if text.endswith("\n") else text + "\n").encode("utf-8"))


def upsert(root, type: str, subject: str, body: str, date: str, *,
           title: str | None = None, owned: bool = False) -> str:
    """Raise the question, or bring the open one up to date.

    `title` replaces the subject in the heading. `owned` is for an item that has
    only ever been written whole by its program: an open one without markers is
    then replaced instead of being left alone. Only the date having moved is no
    reason to write: a file that changes every night is a commit every night. A
    subject the owner put off is not raised until its day; a question that is open
    all the same is kept current."""
    text = _read(root, core.QUEUE_REL)
    if text is None:
        text = _new_queue(root, date)
    lines, own = text.split("\n"), _own_text(body)
    item = _find(parse(text), type, subject)
    if item is not None and item.span:
        begin, end = item.span
        present = [line for line in item.lines[begin + 1:end] if not line.startswith(AS_OF)]
        if present == own:
            return "unchanged"
        lines[item.start + begin + 1:item.start + end] = [AS_OF + date, *own]
        _write(root, core.QUEUE_REL, lines)
        return "refreshed"
    if item is not None and owned:
        lines[item.start:item.end] = _block(type, subject, own, date, title)[:-1]
        _write(root, core.QUEUE_REL, lines)
        return "refreshed"
    if item is not None and type not in MAY_STAND_BESIDE:
        return "unchanged"
    if (type, plain(subject)) in suppressed(root, date):
        return "unchanged"
    _insert(lines, core.OPEN_ITEMS, _block(type, subject, own, date, title))
    _write(root, core.QUEUE_REL, lines)
    return "added"


def close(root, type: str, subject: str, rationale: str, action: str, *, owned: bool = False) -> bool:
    """Move the program's own open item, the owner's words included, to the
    archive with the reason. The archive is written first: stopped between the
    two writes, a base holds the item twice rather than nowhere."""
    text = _read(root, core.QUEUE_REL)
    item = None if text is None else _find(parse(text), type, subject)
    if item is None or not (item.span or owned):
        return False
    begin, end = item.span or (0, len(item.lines))
    # The program's own «not applied yet» would contradict the line added below.
    kept = [line for i, line in enumerate(item.lines)
            if not (begin <= i <= end and line.strip() == "**Applied:** no")]
    while kept and kept[-1].strip() in ("", "---"):
        kept.pop()
    block = kept + ["", "**Applied:** yes", f"**Resolution-action:** {action}", CLOSED_HERE,
                    f"**Rationale:** {' '.join(rationale.split())}", "", "---", ""]
    archive = (_read(root, core.ARCHIVE_REL) or _MINIMAL_ARCHIVE).split("\n")
    _insert(archive, core.RESOLVED_ITEMS, block)
    _write(root, core.ARCHIVE_REL, archive)
    lines = text.split("\n")
    del lines[item.start:item.end]
    while item.start < len(lines) and not lines[item.start].strip():
        del lines[item.start]
    _write(root, core.QUEUE_REL, lines)
    return True


def _real_day(text: str) -> bool:
    try:
        return bool(_date.fromisoformat(text))
    except ValueError:
        return False


def put_off_until(item: Item) -> str:
    """The date a `suppress-until` answer names, "" when the item is no such answer."""
    if not item.resolved or not item.fields.get("Resolution-action", "").strip("`").startswith("suppress-until"):
        return ""
    until = _DATE_RE.search(item.fields.get("Resolution-payload", "")) or _DATE_RE.search("\n".join(item.lines))
    return until.group(1) if until and _real_day(until.group(1)) else ""


def suppressed(root, today: str | None = None) -> set:
    """(type, subject) of everything the owner asked not to hear about until a
    date still ahead. For a caller with many subjects: the archive is long."""
    today = today or _date.today().isoformat()
    out = set()
    for rel in (core.QUEUE_REL, core.ARCHIVE_REL):
        for item in parse(_read(root, rel) or "", archive=rel == core.ARCHIVE_REL):
            if put_off_until(item) <= today:
                continue
            for kind in {item.type, item.fields.get("Original-type", "").strip("`")}:
                for subject in {item.subject, plain(item.fields.get("Original-subject", ""))}:
                    out.add((kind, subject))
    return out


def is_suppressed(root, type: str, subject: str) -> bool:
    return (type, plain(subject)) in suppressed(root)
