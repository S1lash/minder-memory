#!/usr/bin/env python3
"""Add one label of the user's own to DOMAINS.md or AUDIENCES.md.

`/minder:mem:resolve-clarifications` runs it after the owner said yes. It writes one
`active` row at the end of the table and, with `--note`, puts the label into the
frontmatter field of the note it was dropped from. Rows that are there are never
changed.

Exit codes: 0 the label is in · 1 refused: the label is taken or not in the
registry's form · 2 it could not be done (the table, the note, a write). On 1 nothing
is written. On 2 neither, or what was written is put back; a file that could not be
put back is named.

Usage:
    python3 add_extension.py --base PATH --registry domains|audiences
                             --name LABEL --purpose TEXT [--note PATH]
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

from _common import (
    ALLOWED_DOMAINS,
    AUDIENCE_CANONICAL,
    configure_std_streams,
    extension_rows,
    frontmatter_text,
    normalize_audience_tag,
    normalize_domain,
    read_extensions,
    read_frontmatter,
    repo_root,
)
from lib.portable import write_bytes_atomic

# registry -> (file, the field of a note, the engine's words, the form of a label)
REGISTRIES = {
    "domains": ("DOMAINS.md", "domains", ALLOWED_DOMAINS, normalize_domain),
    "audiences": ("AUDIENCES.md", "audience_tags", AUDIENCE_CANONICAL, normalize_audience_tag),
}


class Refused(Exception):
    """The label cannot be added; the message says why."""


class CouldNotDecide(Exception):
    """A file this needs cannot be read; the message names it."""


class HalfDone(Exception):
    """A write failed and an earlier one could not be put back; the message names both."""


def _check_label(label: str, words, normalise, rows) -> None:
    if normalise(label) in words:
        raise Refused(f"`{label}` is a word of the engine, or differs from one only in its spelling")
    if normalise(label) != label:
        raise Refused(f"`{label}` is not in the form of a label: 2-32 characters of a-z, 0-9 and `-`")
    for line, cells in rows:
        if normalise(cells[0].strip("`")) == label:
            state = cells[2] if len(cells) > 2 else "unknown"
            raise Refused(f"`{label}` has a row already, line {line}, with the status `{state}`")


def _note_with(base: Path, note: str, field: str, label: str) -> tuple[Path, bytes, bytes]:
    """(the note, its text, its text with the label)."""
    path = (base / note).resolve()
    if base.resolve() not in path.parents or not path.is_file():
        raise CouldNotDecide(f"{note} is not a note of this base")
    read = read_frontmatter(path)
    if read is None:
        raise CouldNotDecide(f"the frontmatter of {note} cannot be read")
    fields, body = read
    carried = [] if fields.get(field) is None else fields[field]
    if not isinstance(carried, list):
        raise CouldNotDecide(f"`{field}` of {note} is not a list")
    old = path.read_bytes()
    if label in carried:
        return path, old, old
    fields[field] = [*carried, label]
    new = frontmatter_text(fields, body).encode("utf-8")
    return path, old, new.replace(b"\n", b"\r\n") if b"\r\n" in old else new


def _with_row(text: str, row: str) -> str:
    """The text with the row after the last one of the table; the row that says
    there are none yet makes room for it."""
    end = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(end)
    begin = next(i for i, line in enumerate(lines) if line.strip() == "<!-- BEGIN extensions -->")
    close = next(i for i, line in enumerate(lines) if line.strip() == "<!-- END extensions -->")
    table = [i for i in range(begin, close) if lines[i].strip().startswith("|")]
    if re.match(r"\s*\|\s*_\(", lines[table[-1]]):
        lines[table[-1]] = row
    else:
        lines.insert(table[-1] + 1, row)
    return end.join(lines)


def _write_all(files: list) -> None:
    """Write every (path, old text, new text), or put back what was written."""
    if len({path.resolve() for path, _, _ in files}) < len(files):
        raise CouldNotDecide(f"the note is {files[0][0].name} itself")
    for n, (path, _, new) in enumerate(files):
        try:
            write_bytes_atomic(path, new)
        except OSError as exc:
            why = f"{path.name} cannot be written ({type(exc).__name__})"
            break
    else:
        return
    left = []
    for path, old, _ in files[:n]:
        try:
            write_bytes_atomic(path, old)
        except OSError:
            left.append(path.name)
    same = [path.name for path, _, _ in files if path.name not in left]
    if left:
        raise HalfDone(f"{why}, and {', '.join(left)} could not be put back: the label stays in it. "
                       f"As before: {', '.join(same)}")
    raise CouldNotDecide(f"{why}. As before: {', '.join(same)}")


def add(base: Path, registry: str, label: str, purpose: str, note: str | None, today: str) -> None:
    name, field, words, normalise = REGISTRIES[registry]
    path = base / "_system" / "registries" / name
    _, problem = read_extensions(path)
    if problem and problem.whole:
        raise CouldNotDecide(str(problem))
    text = path.read_bytes().decode("utf-8")
    _check_label(label, words, normalise, extension_rows(text))
    said = " ".join(purpose.replace("|", "/").split()) or "—"
    files = [(path, text.encode("utf-8"),
              _with_row(text, f"| {label} | {today} | active | {said} | — |").encode("utf-8"))]
    if note:
        files.append(_note_with(base, note, field, label))
    _write_all(files)


def main(argv: list[str] | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", type=Path, default=None)
    parser.add_argument("--registry", choices=sorted(REGISTRIES), required=True)
    parser.add_argument("--name", required=True, help="the label, as it will stand in notes")
    parser.add_argument("--purpose", required=True, help="what the label is for, in the owner's words")
    parser.add_argument("--note", help="the note, relative to the base, the label goes back into")
    args = parser.parse_args(argv)
    try:
        add(args.base or repo_root(), args.registry, args.name, args.purpose, args.note, date.today().isoformat())
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    except HalfDone as exc:
        print(f"half added: {exc}", file=sys.stderr)
        return 2
    except (CouldNotDecide, OSError) as exc:
        print(f"nothing added: {exc}", file=sys.stderr)
        return 2
    print(f"added `{args.name}` to {REGISTRIES[args.registry][0]}" + (f" and to {args.note}" if args.note else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
