#!/usr/bin/env python3
"""The clarifications queue in portions: what is asked, chosen questions in full, the answers.

    queue_items.py list                      one line per type: how many, how old
    queue_items.py list --type T | --mentions TEXT | --proposals | --all
                                             one line per question, the oldest first
    queue_items.py list --resolved …         the same for questions already answered
    queue_items.py show ID [ID …]            questions word for word
    queue_items.py answer --file FILE        write the owner's answers

The queue grows to megabytes; a session needs the list and the few questions it asks now.

An id is made of the heading, the type and the subject: it stays the same while the
session writes below them.

FILE holds a JSON list of `{"id", "lines", "archive"}`. `lines` are put at the end of the
question. With `"archive": true` it then goes to the archive, otherwise it stays open. All
ids are looked up before anything is written. The archive is written first and each file is
replaced whole: a stop between the two leaves a question in both files, never in none, and
the same call again finishes the work.

What an item is, is decided in `standing_items.py`. The caller holds its own lock.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import people_core as core
import standing_items as standing
from _common import configure_std_streams, repo_root

TYPES_REL = "_system/docs/clarifications.md"
NO_TYPE = "(no type)"
_HEAD = re.compile(r"^###\s+(?:(\d{4}-\d{2}-\d{2})\s*[—–-]*\s*)?(.*)$")
_DONE = re.compile(r"\bRESOLVED\b")
_REVIEWED = "**Last reviewed:**"
_ESSENCE = 160


class Question:
    def __init__(self, item, id: str):
        self.item, self.id = item, id
        self.type = item.type or NO_TYPE
        self.date, title = _HEAD.match(item.lines[0]).groups()
        self.date = self.date or ""
        title = title.removeprefix(f"{self.type}:").strip() or item.subject
        self.essence = title if len(title) <= _ESSENCE else title[:_ESSENCE - 1] + "…"
        tier = item.fields.get("Confidence tier", "").split()
        self.tier = tier[0].strip("`,.;") if tier else "-"
        self.marked_done = bool(_DONE.search(item.lines[0]) or _DONE.search(item.fields.get("Confidence tier", "")))
        # What the nightly sweep decides about: a question that carries an action.
        self.proposal = (item.type == "lens-action-proposed" or "Action type" in item.fields
                         or "Smart_resolve reasoning" in item.fields)

    @property
    def text(self) -> str:
        return "\n".join(self.item.lines).rstrip("\n")

    def age(self, today: date) -> str:
        try:
            return f"{(today - date.fromisoformat(self.date)).days}d"
        except ValueError:
            return "?"

    def line(self, today: date) -> str:
        return " | ".join((self.id, self.date or "no date", self.age(today), self.tier, self.type, self.essence))


def _questions(text: str, archive: bool = False) -> list:
    """Everything below the first section of questions. What stands above it explains the file."""
    lines, fenced = text.split("\n"), core.pl.fenced_lines(text.split("\n"))
    first = next((i for i, line in enumerate(lines) if line.strip() == core.OPEN_ITEMS and not fenced[i]), 0)
    seen: Counter = Counter()
    found = []
    for item in standing.parse(text, archive=archive):
        if item.start < first:
            continue
        id = hashlib.sha1("\n".join((item.lines[0].strip(), item.type, item.subject)).encode("utf-8")).hexdigest()[:8]
        seen[id] += 1
        found.append(Question(item, id if seen[id] == 1 else f"{id}-{seen[id]}"))
    return found


def questions(root: Path, resolved: bool = False) -> list:
    found = [q for q in _questions(standing._read(root, core.QUEUE_REL) or "") if q.item.resolved == resolved]
    if resolved:
        found += _questions(standing._read(root, core.ARCHIVE_REL) or "", archive=True)
    return found


def weights(root: Path) -> dict:
    """The weight each type has in the table of the contract document."""
    path = Path(root) / TYPES_REL
    out: dict = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else ():
        cells = [cell.strip() for cell in line.strip().strip("|").split(" | ")]
        weight = re.match(r"(light|medium|heavy)\b", cells[3]) if len(cells) == 5 else None
        if weight:
            out.update(dict.fromkeys(re.findall(r"`([^`]+)`", cells[0]), weight.group(1)))
    return out


def summary(found: list, root: Path, today: date) -> list:
    known, by_type = weights(root), {}
    for q in found:
        by_type.setdefault(q.type, []).append(q)
    lines = [f"{len(found)} question(s), {len(by_type)} type(s)", "type | questions | weight | oldest | newest"]
    for type, group in sorted(by_type.items(), key=lambda pair: (-len(pair[1]), pair[0])):
        days = sorted(q.date for q in group if q.date) or ["no date"]
        lines.append(f"{type} | {len(group)} | {known.get(type, 'medium')} | {days[0]} | {days[-1]}")
    done = [q.id for q in found if q.marked_done]
    if done:
        lines.append(f"marked RESOLVED by their producer, not archived: {' '.join(done)}")
    return lines


def _with(item, added: list) -> list:
    """The item with lines at its end, before the rule that closes it."""
    kept = list(item.lines)
    tail = []
    while kept and kept[-1].strip() in ("", "---"):
        tail.insert(0, kept.pop())
    return kept + (["", *added] if added else []) + (tail or [""])


def answer(root: Path, answers: list, today: str, reviewed: str = "") -> dict:
    """Archive what is answered, note what is put off. ValueError: nothing was written."""
    text = standing._read(root, core.QUEUE_REL)
    if text is None:
        raise ValueError("there is no queue")
    open_now = {q.id: q for q in _questions(text) if not q.item.resolved or q.marked_done}
    wanted: dict = {}
    for entry in answers:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise ValueError(f"an answer without an id: {entry!r}")
        added = entry.get("lines") or ""
        added = added if isinstance(added, str) else "\n".join(map(str, added))
        if entry["id"] in wanted:
            raise ValueError(f"two answers for {entry['id']}")
        if entry["id"] not in open_now:
            raise ValueError(f"no open question {entry['id']}")
        if not added.strip():
            raise ValueError(f"an answer without a word: {entry['id']}")
        wanted[entry["id"]] = (standing._own_text(added), entry.get("archive") is True)
    lines, archived = text.split("\n"), []
    for id, (added, away) in sorted(wanted.items(), key=lambda pair: -open_now[pair[0]].item.start):
        item = open_now[id].item
        block = _with(item, added)
        if away:
            archived.insert(0, block)
            end = item.end
            while end < len(lines) and not lines[end].strip():
                end += 1
            lines[item.start:end] = []
        else:
            lines[item.start:item.end] = block
    if archived:
        archive = (standing._read(root, core.ARCHIVE_REL) or standing._MINIMAL_ARCHIVE).split("\n")
        there = "\n".join(archive)
        block = []
        for one in archived:
            while one and one[-1].strip() in ("", "---"):
                one.pop()
            if "\n".join(one) not in there:
                block += [*one, "", "---", ""]
        if block:
            standing._insert(archive, f"## Archived {today} (resolve session)", block)
            standing._write(root, core.ARCHIVE_REL, archive)
    if reviewed:
        top = next((i for i, line in enumerate(lines) if line.startswith("## ")), len(lines))
        at = next((i for i in range(top) if lines[i].startswith(_REVIEWED)), None)
        if at is not None:
            lines[at] = f"{_REVIEWED} {today} ({' '.join(reviewed.split())})"
    standing._write(root, core.QUEUE_REL, lines)
    return {"archived": len(archived), "kept_open": len(wanted) - len(archived)}


def main(argv: list | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", type=Path, default=None, help="the base (default: this one)")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list")
    p.add_argument("--type", action="append", default=[], help="only this type; may be repeated")
    p.add_argument("--mentions", action="append", default=[], help="only questions with this text; may be repeated")
    p.add_argument("--proposals", action="store_true", help="only questions that carry an action of a lens")
    p.add_argument("--all", action="store_true", help="one line for every question")
    p.add_argument("--resolved", action="store_true", help="answered questions, the archive included")
    p = sub.add_parser("show")
    p.add_argument("ids", nargs="+")
    p = sub.add_parser("answer")
    p.add_argument("--file", type=Path, required=True)
    p.add_argument("--reviewed", default="", help="the summary for the `Last reviewed` line of the queue")
    args = parser.parse_args(argv)
    root, today = (args.base or repo_root()).resolve(), date.today()

    if args.command == "list":
        found = questions(root, args.resolved)
        if args.type:
            found = [q for q in found if q.type in args.type]
        if args.mentions:
            found = [q for q in found if any(text in q.text for text in args.mentions)]
        if args.proposals:
            found = [q for q in found if q.proposal]
        if args.all or args.type or args.mentions or args.proposals:
            print("\n".join(["id | date | age | tier | type | about",
                             *(q.line(today) for q in sorted(found, key=lambda q: q.date or "9999"))]))
        else:
            print("\n".join(summary(found, root, today)))
        return 0
    if args.command == "show":
        found = {q.id: q for q in questions(root, True) + questions(root)}
        for id in args.ids:
            if id in found:
                print(f"=== {id}\n{found[id].text}\n")
        lost = [id for id in args.ids if id not in found]
        if lost:
            print(f"no such question: {' '.join(lost)}", file=sys.stderr)
        return 1 if lost else 0
    try:
        answers = json.loads(args.file.read_text(encoding="utf-8"))
        if not isinstance(answers, list):
            raise ValueError("the file holds no list")
        print(json.dumps(answer(root, answers, today.isoformat(), args.reviewed)))
    except ValueError as exc:
        print(f"nothing was written: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"not finished, the queue is as it was; the same call again finishes it: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
