#!/usr/bin/env python3
"""The note that was merged into another one goes to the archive.

Whether two notes tell the same thing is a judgement, and a judgement can be wrong. A
deleted note is then found only by someone who knows to look for it in git, so the note
merged away is kept: whole, under `4_archive/`, saying where its content went. The skill
that merged has moved the content before; this takes the emptied place out of use.

    python3 archive_duplicate.py --note PATH --into PATH --by lint|resolve
                                 [--lock-token T] [--reason TEXT] [--base DIR]
        → PATH of --note gets `status: archived`, `archived_at` and an Archive Note with
          `superseded_by`, moves to `4_archive/{its name}` and is printed with its new
          path. Its body stays as it was. A second call for the same pair finishes what a
          stopped one left, or says so and changes nothing.

It refuses, and removes nothing, while an open task of the note is not in the note kept (the
task list is gathered from active notes alone, so that task would be left without its note),
where the archive does not hold exactly what the note says now, and for a file that is not a
note of `_records/`, `1_projects/`, `2_areas/` or `3_resources/`: a source is never moved.

Exit status: 0; 2 bad arguments, a note that cannot be read, a task that would be lost, a note
that changed meanwhile or a taken name; 3 the lock is not held, or not by the run of that token.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[3] / "scripts"
if str(_ENGINE) not in sys.path:
    sys.path.append(str(_ENGINE))

import people_core as core  # noqa: E402
from _common import configure_std_streams, frontmatter_text, read_frontmatter, repo_root, today_iso  # noqa: E402
from lib.portable import write_bytes_atomic  # noqa: E402
from reconcile_tasks import open_task_ids  # noqa: E402

ARCHIVE = "4_archive"
NOTES = ("_records", "1_projects", "2_areas", "3_resources")
NOTE_HEAD = "\n\n## Archive Note\n\n"
_SUPERSEDED = re.compile(r"^- superseded_by: \[\[([^\]|#]+)\]\]", re.MULTILINE)


def _place(base: Path, given: str) -> Path:
    """The note, inside the base; ValueError for any other file, and for a link: what is
    moved is the file at this path, never one it leads to."""
    path = (base / given).resolve()
    if path.suffix != ".md" or base not in path.parents:
        raise ValueError(f"not a note of this base: {given}")
    if path != Path(os.path.normpath(base / given)):
        raise ValueError(f"a link leads there, name the note itself: {given}")
    if path.relative_to(base).parts[0] not in NOTES:
        raise ValueError(f"not a note that can be merged, only one of {', '.join(NOTES)}: {given}")
    return path


def _read(base: Path, path: Path) -> tuple[dict, str]:
    read = read_frontmatter(path)
    if read is None:
        raise ValueError(f"no such note, or its frontmatter cannot be read: {path.relative_to(base).as_posix()}")
    return read


def _archived_from(fm: dict, body: str, archived: tuple[dict, str]) -> bool:
    """Does the archive hold this very note: its body, and every field but the two set there?"""
    ours = ("status", "archived_at")
    there, text = archived
    return (text.rpartition(NOTE_HEAD)[0] == body.rstrip("\n")
            and {k: v for k, v in there.items() if k not in ours} == {k: v for k, v in fm.items() if k not in ours})


def archive(base: Path, given: str, into: str, by: str, reason: str = "", day: str = "") -> tuple[str, bool]:
    """(the new path of the note, was it moved now). ValueError when nothing may be written."""
    note, kept, day = _place(base, given), _place(base, into), day or today_iso()
    if note == kept:
        raise ValueError("a note is not merged into itself")
    _, kept_body = _read(base, kept)
    target = base / ARCHIVE / note.name
    name = target.relative_to(base).as_posix()
    if target.resolve() != target:
        raise ValueError(f"{name} leads out of the archive through a link")
    said = _SUPERSEDED.search(target.read_text(encoding="utf-8")) if target.is_file() else None
    ours = bool(said) and said.group(1) == kept.stem
    if ours and not note.exists():
        return name, False
    seen = note.read_bytes() if note.is_file() else b""
    fm, body = _read(base, note)
    if target.exists() and not ours:
        raise ValueError(f"{name} is another note already")
    if ours and not _archived_from(fm, body, _read(base, target)):
        raise ValueError(f"{name} holds an earlier text of {given}; both stay, compare them")
    lost = sorted(open_task_ids(body) - open_task_ids(kept_body))
    if lost:
        raise ValueError(f"open tasks not in {kept.relative_to(base).as_posix()} yet: {', '.join(lost)}")
    if not ours:
        why = " ".join((reason or f"told the same as {kept.stem} and was merged into it").split()).replace('"', "'")
        fm.update(status="archived", archived_at=day)
        text = frontmatter_text(fm, body.rstrip("\n") + NOTE_HEAD + (
            f"- date: {day}\n- reason: \"{why}\"\n"
            f"- triggered_by: {by}\n- superseded_by: [[{kept.stem}]]\n"))
        target.parent.mkdir(exist_ok=True)
        write_bytes_atomic(target, text.encode("utf-8"))
    if note.read_bytes() != seen:
        if not ours:
            target.unlink()
        raise ValueError(f"{given} changed while it was being archived; it stays, run this again")
    note.unlink()
    return name, True


def main(argv=None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--note", required=True, help="the note merged away, from the base")
    parser.add_argument("--into", required=True, help="the note that holds its content now")
    parser.add_argument("--by", choices=("lint", "resolve"), required=True, help="the skill, and its lock")
    parser.add_argument("--lock-token", help="the token `locks.py acquire` printed")
    parser.add_argument("--reason", default="", help="the owner's words, when they gave a reason")
    parser.add_argument("--base", type=Path, default=None)
    args = parser.parse_args(argv)
    base = (args.base or repo_root()).resolve()
    skill = {"lint": "/minder:mem:lint", "resolve": "/minder:mem:resolve-clarifications"}[args.by]
    try:
        core.require_lock(base, args.by, args.lock_token)
        path, moved = archive(base, args.note, args.into, skill, args.reason)
    except core.CoreError as exc:
        print(f"archive_duplicate: {exc.code}: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except ValueError as exc:
        print(f"archive_duplicate: {exc}", file=sys.stderr)
        return 2
    print(f"{args.note} → {path}" if moved else f"{path}: archived already")
    return 0


if __name__ == "__main__":
    sys.exit(main())
