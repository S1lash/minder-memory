#!/usr/bin/env python3
"""Deterministic task-aggregation reconciler for TASKS.md.

Splits the deterministic part of task aggregation — finding which note
``- [ ]`` items never reached the ``TASKS.md`` aggregate — from the judgment
part (classifying orphans into Action / Waiting / Delegate). Walking notes and
diffing task-ids is cheap and unbounded; only the orphans it surfaces need LLM
classification. This is the safety net that makes the aggregation silent-drop
recoverable and self-checking: the failure mode is a full "scan ALL notes" that
the autonomous ``/minder:mem:process`` tick quietly downgrades to a per-batch append at
scale, so tasks accumulate un-aggregated (a full-scan regen once recovered 452).

Task identity for the aggregate-presence check is the ``^task-id`` string. The
same id intentionally recurs across a meeting record and its derived knowledge
notes (one logical task, many notes), so an id present anywhere in TASKS.md is
aggregated. Keying by (note, id) would false-flag every derived copy as orphan.

A note's task may be wrapped: its item goes on over the indented lines below it, and
the id may stand at the end of the last of them. The next bullet, an empty line or a
line that is not indented ends the item. ``TASKS.md`` holds a task on one line.

An orphan is only reported: filing it takes a judgement, and it is always
re-derivable from the notes, so there is nothing to materialise.

An executor is the one thing written here, because it takes no judgement. It stands
right after the checkbox, in the aggregate and in the notes; a bold ``@`` further on is
somebody the task mentions, and is never read or changed. A line
of the aggregate that still calls its executor by a plain name (``**@Name**``),
while every note that holds its task names one and the same person of the
registry, is behind the notes: ``--apply`` puts the person's id in place of that
name and touches nothing else. An id is unique only within its file, so one of those
notes has to be a note the line links to; for a line that links to none, one whose
task is told in the same words. The line keeps a name that cannot be that person's — another first name, another
surname, by the registry and the profile's aliases — and the report says so
(``fits``): one of the two is wrong, and which is not the program's to decide.
A line with several tasks or several executors, a
name still marked as a candidate, notes that disagree, a note that names nobody,
and the owner's ``## Stale`` section are left as they are. A note that cannot be read
could be the one that disagrees, so with one nothing is written.

CLI:
  --report [--json]       reconciliation status, orphans, executors behind the notes
  --apply --lock process  name those executors by their ids, under the process lock

Exit status: 0 on success (a backlog is not an error); 2 when the reconciler
itself could not run (bad paths, unreadable TASKS.md, under ``--apply`` an
unreadable note); 3 when the aggregate has
open-task lines but none parsed — a parser mismatch, which must never be
reported as a clean or fully-orphaned result; 4 when ``--apply`` runs without
the lock.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

_ENGINE = str(Path(__file__).resolve().parents[3] / "scripts")
if _ENGINE not in sys.path:
    sys.path.append(_ENGINE)

import people_core as core  # noqa: E402
import people_lib as pl  # noqa: E402
from _common import configure_std_streams  # type: ignore  # noqa: E402
from lib.portable import write_bytes_atomic  # noqa: E402

# Note roots scanned for tasks. 4_archive is intentionally excluded — an
# archived note's `- [ ]` items must not be resurrected as orphans (mirrors the
# Stale-preservation philosophy: manual review is not overridden).
DEFAULT_ROOTS = ("_records", "1_projects", "2_areas", "3_resources")

# An OPEN task line. `- [x]` (done) is deliberately not matched: completed
# tasks are not orphans.
_OPEN_TASK_RE = re.compile(r"^\s*- \[ \] (.*)$")
# The `^{id}` anchor, ANYWHERE on the line — never pinned to end-of-line.
#
# The line is written by a model following a prose spec, and two real bases
# diverged on where the record reference sits relative to the anchor:
#
#     - [ ] {text} — [[record]] ^task-id
#     - [ ] {text} ^task-id — `record-id`
#
# A regex anchored to `$` matches the first shape and misses the second — and
# because the miss looks exactly like "this base has no tasks", one clone
# reported 100% of its 859 note task-ids as orphans while the completeness gate
# treated that as truth. Both shapes now parse identically.
#
# The leading `(?:^|\s)` keeps an arithmetic `2^10` in task text from reading as
# an anchor: a real anchor is always its own whitespace-separated token.
_TASK_ANCHOR_RE = re.compile(r"(?:^|\s)\^([\w-]+)\b")
_HEADING_RE = re.compile(r"^## (.+?)\s*$")
_STALE_HEADING_RE = re.compile(r"^## Stale\b")
# A fenced code block delimiter (``` or ~~~, any indent) — task-like lines
# inside a fence are documentation examples, not real tasks.
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
# A task line of a note, open or done, and the executor it begins with.
_TASK_LINE_RE = re.compile(r"^\s*- \[[ xX]\] ")
_EXECUTOR_RE = re.compile(r"^\s*- \[[ xX]\]\s+\*\*@([^*@]+?)[\s:,.]*\*\*")
# What a line points at: a link, or an id between backticks.
_REFERENCE_RE = re.compile(r"\[\[([^\]|#\n]+)[^\]\n]*\]\]|`([^`\s]+)`")
# What joins a second executor to the first.
_ONE_MORE_RE = re.compile(r"\s*(?:[,/+&]|and\b|or\b|и\b|или\b)?\s*\*\*@")
# A line that goes on with the item above it: indented, and no bullet of its own.
_WRAPPED_RE = re.compile(r"^[ \t]+(?!(?:[-*+]|\d+[.)])(?:\s|$))\S")

EXIT_LOCK = 4


def parse_task_line(line: str) -> tuple[list[str], str]:
    """`(task_ids, text)` for an open task line, `([], "")` for anything else.

    ALL anchors on the line are returned, not just one. A line carrying two ids
    is a real shape in owner data — one utterance that resolved into two tracked
    tasks — and picking either end of the line silently drops the other, which
    then reads as an orphan forever.

    The text is the line with every anchor token removed, so the same task
    renders identically whichever serialisation a note used.
    """
    m = _OPEN_TASK_RE.match(line)
    if not m:
        return [], ""
    body = m.group(1)
    matches = list(_TASK_ANCHOR_RE.finditer(body))
    if not matches:
        return [], ""
    text = _TASK_ANCHOR_RE.sub(" ", body).strip()
    return [a.group(1) for a in matches], text


def count_open_task_lines(lines: list[str]) -> int:
    """Open-task lines regardless of whether an anchor was found.

    The denominator for the parser self-check: a file full of `- [ ]` lines
    from which zero ids parse is a broken parser, not an empty aggregate.
    """
    return sum(1 for line in lines if _OPEN_TASK_RE.match(line))


class ParserMismatch(RuntimeError):
    """The aggregate has open-task lines but none yielded an id."""


class UnreadNotes(RuntimeError):
    """Some notes could not be read, so what they say of a task is not known."""


class Orphan:
    __slots__ = ("task_id", "note_id", "text")

    def __init__(self, task_id: str, note_id: str, text: str) -> None:
        self.task_id = task_id
        self.note_id = note_id
        self.text = text

    def as_dict(self) -> dict:
        return {"task_id": self.task_id, "note_id": self.note_id, "text": self.text}


def scan_note_tasks(base: Path, roots=DEFAULT_ROOTS, unread: list | None = None) -> dict[str, Orphan]:
    """Map every open-task ``^task-id`` found in notes to a representative note.

    First occurrence wins for the representative note/text (deterministic by
    sorted path). Multiple notes sharing an id collapse to one entry — that is
    the intended one-task-many-notes shape. Notes that cannot be read go to `unread`.
    """
    found: dict[str, Orphan] = {}
    for note_id, item in _note_tasks(base, roots, unread):
        task_ids, text = parse_task_line(item)
        for task_id in task_ids:
            found.setdefault(task_id, Orphan(task_id, note_id, text))
    return found


def _unfenced(lines):
    """(index, line) of the lines outside fenced code: a `- [ ]` inside a ```
    example is not a real task."""
    in_fence = False
    for n, line in enumerate(lines):
        if _FENCE_RE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            yield n, line


def _task_items(lines):
    """Every task of a note, open or done, with its wrapped lines joined into one."""
    item, last = "", -1
    for n, line in _unfenced(lines):
        if item and n == last + 1 and _WRAPPED_RE.match(line):
            item, last = f"{item.rstrip()} {line.strip()}", n
            continue
        if item:
            yield item
        item, last = (line, n) if _TASK_LINE_RE.match(line) else ("", -1)
    if item:
        yield item


def open_task_ids(text: str) -> set[str]:
    """The ids of the open tasks one note holds."""
    return {task_id for item in _task_items(text.splitlines()) for task_id in parse_task_line(item)[0]}


def _note_tasks(base: Path, roots, unread: list | None = None):
    """(note id, task item) of every note, notes in sorted order; the paths of those
    that cannot be read go to `unread`."""
    for root in roots:
        root_dir = base / root
        if not root_dir.is_dir():
            continue
        for path in sorted(root_dir.rglob("*.md")):
            if path.name == "README.md":
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                if unread is not None:
                    unread.append(path.relative_to(base).as_posix())
                continue
            for item in _task_items(lines):
                yield path.stem, item


def _executor(line: str) -> str:
    """The one executor a task begins with; "" when it begins with none or several."""
    m = _EXECUTOR_RE.match(line)
    return m.group(1).strip() if m and not _ONE_MORE_RE.match(line, m.end()) else ""


def _references(line: str) -> set:
    """The names of the notes a line points at, as `Path.stem` gives them."""
    named = (link or code for link, code in _REFERENCE_RE.findall(line))
    return {_note_name(re.sub(r"\.md$", "", name.strip().rstrip("\\").rpartition("/")[2])) for name in named}


def _note_name(stem: str) -> str:
    return unicodedata.normalize("NFC", stem).casefold()


def _words(line: str) -> list[str]:
    """What a task says: its words, without the executor, the ids and the references."""
    text = _REFERENCE_RE.sub(" ", _TASK_ANCHOR_RE.sub(" ", _TASK_LINE_RE.sub("", _EXECUTOR_RE.sub("", line))))
    return re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold())


def _can_be(written: str, person: pl.PersonRecord) -> bool:
    """Whether a written name can be this person's: the name or an alias shares its
    first name, and no surname written beside both says otherwise."""
    first, rest = pl.written_name(written, None)
    answer = pl.compare_names(first, rest, person)
    if answer != "possible":
        return answer == "same"
    known = [name.split() for name in (person.name, *person.aliases) if name.split()]
    return any(pl.share_key(first, own[0]) and not pl.distinct_names(first, own[0])
               and not (rest and len(own) > 1) for own in known)


def find_assignees_behind(base: Path, lines: list[str], roots=DEFAULT_ROOTS) -> list[dict]:
    """Lines of the aggregate that call by a plain name an executor whom every note
    holding the task already names by one id of the registry, a note of the line's own
    (`_references`, `_words`) among them. Raises `UnreadNotes` when
    it cannot be told that every note was heard."""
    plain: dict[str, tuple[int, str]] = {}
    rows = pl.live_registry_rows(base)
    ids = {row.id for row in rows}
    known = ids | {person.id for person in pl.registry_people(base, [])} | pl.removed_ids(base)
    in_stale = False
    for n, line in _unfenced(lines):
        if _HEADING_RE.match(line):
            in_stale = bool(_STALE_HEADING_RE.match(line))
            continue
        task_ids, _ = parse_task_line(line)
        named = _executor(line)
        if in_stale or len(task_ids) != 1 or not named or pl.MARKER_RE.search(line):
            continue
        # Two words joined by a hyphen in the shape of an id are somebody's id,
        # even when the registry has no such row.
        if named in known or ("-" in named and pl.REGISTRY_ID_SHAPE.match(named)):
            continue
        plain[task_ids[0]] = (n, named) if task_ids[0] not in plain else (-1, "")
    said: dict[str, set] = {task_id: set() for task_id, (n, _) in plain.items() if n >= 0}
    own: dict[str, bool] = {}
    unread: list = []
    for note, item in _note_tasks(base, roots, unread) if said else ():
        for m in _TASK_ANCHOR_RE.finditer(item):
            task_id = m.group(1)
            if task_id in said:
                said[task_id].add(_executor(item))
                line = lines[plain[task_id][0]]
                linked = _references(line)
                own[task_id] = own.get(task_id, False) or (
                    _note_name(note) in linked if linked else _words(item) == _words(line))
    if unread:
        raise UnreadNotes(f"{len(unread)} note(s) cannot be read: {', '.join(unread[:10])}")
    names = {row.id: row.cells.get("Name", "") for row in rows}
    behind = []
    for task_id, who in said.items():
        if len(who) == 1 and who <= ids and own[task_id]:
            person, (n, name) = next(iter(who)), plain[task_id]
            aliases = pl.fm_items(core.profile_text(base, person) or "", "aliases") or ()
            behind.append({"task_id": task_id, "line": n + 1, "name": name, "person": person,
                           "fits": _can_be(name, pl.PersonRecord(person, names[person], tuple(aliases)))})
    return behind


def apply_assignees(base: Path, tasks_path: Path, roots=DEFAULT_ROOTS) -> list[dict]:
    """Put the ids in place of those names; every other byte of the file stays."""
    lines = tasks_path.read_bytes().decode("utf-8").split("\n")
    behind = [each for each in find_assignees_behind(base, lines, roots) if each["fits"]]
    for each in behind:
        n = each["line"] - 1
        start, end = _EXECUTOR_RE.match(lines[n]).span(1)
        lines[n] = lines[n][:start] + each["person"] + lines[n][end:]
    if behind:
        write_bytes_atomic(tasks_path, "\n".join(lines).encode("utf-8"))
    return behind


def _parse_ids(lines: list[str]) -> tuple[set[str], set[str]]:
    """Split aggregate task-ids into (active, stale) over already-read lines.

    Active = task-ids under any heading before ``## Stale`` (Action / Waiting /
    Delegate / Someday / Personal / Unaggregated). Stale = ids under the
    ``## Stale`` section (owner's manual review — never resurrected).
    """
    active: set[str] = set()
    stale: set[str] = set()
    in_stale = False
    for line in lines:
        if _HEADING_RE.match(line):
            in_stale = bool(_STALE_HEADING_RE.match(line))
            continue
        task_ids, _ = parse_task_line(line)
        (stale if in_stale else active).update(task_ids)
    return active, stale


def parse_tasks_md(path: Path) -> tuple[set[str], set[str]]:
    """Return (active_ids, stale_ids) from TASKS.md on disk.

    Raises `ParserMismatch` when the file plainly HAS open-task lines and none
    of them yielded an id. That state is not an empty aggregate — it is this
    module failing to read a format it is supposed to own, and reporting it as
    "0 aggregated, everything is an orphan" is how a load-bearing completeness
    gate returns garbage confidently. Silence here is the actual defect; the
    regex that caused it was only the occasion.
    """
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return set(), set()
    active, stale = _parse_ids(lines)
    if not active and not stale:
        candidates = count_open_task_lines(lines)
        if candidates:
            sample = [ln.strip() for ln in lines if _OPEN_TASK_RE.match(ln)][:3]
            raise ParserMismatch(
                f"{path}: {candidates} open-task line(s) present, 0 task-ids parsed. "
                "The aggregate is not empty — this parser cannot read it. "
                "First lines: " + " | ".join(sample)
            )
    return active, stale


def find_orphans(base: Path, tasks_path: Path, roots=DEFAULT_ROOTS) -> list[Orphan]:
    """Note task-ids present in no active/stale section of TASKS.md, sorted."""
    note_tasks = scan_note_tasks(base, roots)
    active, stale = parse_tasks_md(tasks_path)
    aggregated = active | stale
    return [note_tasks[tid] for tid in sorted(note_tasks) if tid not in aggregated]


def _dangling_lines(lines: list[str], note_ids: set) -> int:
    """How many lines of the active sections no note answers for: none of a line's
    tasks is open in one."""
    count, in_stale = 0, False
    for line in lines:
        if _HEADING_RE.match(line):
            in_stale = bool(_STALE_HEADING_RE.match(line))
        task_ids, _ = parse_task_line(line)
        count += bool(task_ids) and not in_stale and not note_ids.intersection(task_ids)
    return count


def reconcile(base: Path, tasks_path: Path, roots=DEFAULT_ROOTS) -> dict:
    unread: list = []
    note_tasks = scan_note_tasks(base, roots, unread)
    active, stale = parse_tasks_md(tasks_path)
    aggregated = active | stale
    orphans = [note_tasks[tid] for tid in sorted(note_tasks) if tid not in aggregated]
    # Reverse direction (informational): active aggregate ids no longer present
    # as an open task in any note — completion / deletion candidates.
    note_ids = set(note_tasks)
    dangling = sorted(active - note_ids)
    lines = tasks_path.read_bytes().decode("utf-8").split("\n") if active else []
    # Nobody can be said to be behind notes that were not all heard.
    behind = find_assignees_behind(base, lines, roots) if lines and not unread else []
    return {
        "note_task_count": len(note_tasks),
        "active_count": len(active),
        "stale_count": len(stale),
        "orphan_count": len(orphans),
        "orphans": [o.as_dict() for o in orphans],
        "dangling_active_count": len(dangling),
        "dangling_active": dangling,
        "dangling_lines": _dangling_lines(lines, note_ids),
        "unread_notes": unread,
        "assignee_behind": behind,
        "consistent": len(orphans) == 0,
    }


def _default_tasks_path(base: Path) -> Path:
    return base / "_system" / "TASKS.md"


def main(argv: list[str] | None = None) -> int:
    # Owner text is not ASCII; std streams must not use the platform default.
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True, help="zettelkasten base dir")
    parser.add_argument("--tasks", type=Path, default=None, help="TASKS.md path")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--report", action="store_true",
                      help="print reconciliation status (read-only)")
    what.add_argument("--apply", action="store_true",
                      help="name by id the executors every note already names so")
    parser.add_argument("--lock", choices=("process",), help="the lock --apply runs under")
    parser.add_argument("--json", action="store_true", help="machine-readable report")
    args = parser.parse_args(argv)
    if args.apply and not args.lock:
        parser.error("--apply runs under a lock: --lock process")

    base = args.base
    tasks_path = args.tasks or _default_tasks_path(base)
    if not tasks_path.is_file():
        print(f"error: TASKS.md not found at {tasks_path}", file=sys.stderr)
        return 2

    if args.apply:
        try:
            core.require_lock(base, args.lock)
        except core.CoreError as exc:
            print(f"error: {exc.code}: {exc.message}", file=sys.stderr)
            return EXIT_LOCK
    try:
        if args.apply:
            done = apply_assignees(base, tasks_path)
            if args.json:
                print(json.dumps({"assignee_named": done}, ensure_ascii=False))
            else:
                print(f"executors named by id: {len(done)}")
                for each in done:
                    print(f"  ^{each['task_id']}  @{each['name']} → @{each['person']}")
            return 0
        result = reconcile(base, tasks_path)
    except core.CoreError as exc:
        print(f"error: {exc.code}: {exc.message}", file=sys.stderr)
        return 2
    except (UnreadNotes, OSError, UnicodeDecodeError) as exc:
        print(f"error: {exc}; nothing was written", file=sys.stderr)
        return 2
    except ParserMismatch as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    for path in result["unread_notes"]:
        print(f"warning: {path} cannot be read; its tasks are not counted", file=sys.stderr)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"note tasks: {result['note_task_count']} | active: {result['active_count']} "
              f"| stale: {result['stale_count']} | orphans: {result['orphan_count']} "
              f"| dangling-active: {result['dangling_active_count']} on {result['dangling_lines']} line(s) "
              f"| assignee-behind: {len(result['assignee_behind'])} "
              f"| consistent: {result['consistent']}")
        for o in result["orphans"]:
            print(f"  orphan ^{o['task_id']}  [[{o['note_id']}]]  {o['text'][:70]}")
        for each in result["assignee_behind"]:
            print(f"  behind ^{each['task_id']}  @{each['name']} → @{each['person']}"
                  f"{'' if each['fits'] else ' (not a name of that person; left as it is)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
