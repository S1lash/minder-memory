#!/usr/bin/env python3
"""A recording that arrives a second time.

A delivery in the inbox is a repeat when an item of its name already lies in
`processed/` and is accounted for: a row of PROCESSED.md, or a note that names it.
Nothing is extracted from a repeat, and nothing of it is thrown away. An item in
`processed/` nobody accounts for makes the delivery ordinary work — being named in the
row of a repeat accounts for nothing, and a copy beside such an item is work too, not a
repeat. Names are compared without case. A metric day
is never a repeat: its new version replaces the old one in its own way.

    python3 repeated_uploads.py settle --lock process [--lock-token T] [--base DIR]
        → every repeat moves whole to `processed/{type}/{name}__again-{digest}`
          (`-2`, `-3` when that is taken) and gets its row in PROCESSED.md, which
          names the original. When the two differ, one standing question per
          original says where both lie. Inside a run of the process routine it takes
          the repeats that run began with; a later one waits for the next run.
    python3 repeated_uploads.py take --lock process [--lock-token T] --file PATH [--base DIR]
        → moves one inbox item to `processed/` for a run that reads it, under its
          own name or, when that is taken, under its `__again-…` one, and prints
          the path of the file to read. PATH is that file or its folder. A second line, `same as PATH`, says that
          the item which holds the name has the very same content.

The move comes first. What a stopped run left — an `__again-…` item with no row that
no note names, beside an original that is accounted for — is finished by the next `settle`, from what lies in `processed/`.

Exit status: 0; 2 bad arguments, no such item, or a run ledger nobody can read; 3 the
lock is not held, or not by the run of that token.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

_ENGINE = Path(__file__).resolve().parents[3] / "scripts"
for _entry in (str(_ENGINE / "scheduler"), str(_ENGINE)):
    if _entry not in sys.path:
        sys.path.append(_entry)

import people_core as core  # noqa: E402
import source_items as si  # noqa: E402
import standing_items  # noqa: E402
from _common import configure_std_streams, repo_root, table_cells  # noqa: E402
from lib.portable import write_bytes_atomic  # noqa: E402

COMMAND = "python3 _system/scripts/repeated_uploads.py settle --lock process"
QUESTION = "process-compatibility"
AGAIN = re.compile(r"^(.+)__again-[0-9a-f]{8}(?:-\d+)?$")
_LITTER = ("thumbs.db", "desktop.ini")
_NEW_LIST = "# Processed Files\n\n| Source | Main Note | Date |\n|---|---|---|\n"


def original_of(key: tuple) -> tuple | None:
    """The key a repeat repeats, None for a name that is not a repeat's."""
    match = AGAIN.match(key[1])
    return si.key(key[0], match.group(1)) if match else None


def copies(key: tuple, moved: dict, but=()) -> list:
    """The repeats of `key` that lie in `processed/`, without the names in `but`."""
    # A name in `but` may come from a ledger, as plain text.
    return [each for each in moved if original_of(each) == key and all(each[1] != name for name in but)]


def frozen(base: Path) -> dict | None:
    """The repeats the open run of the process routine began with: key -> the names of
    the copies that lay there already. None when no run is open."""
    import run_steps  # noqa: PLC0415 — only a settlement asks
    if run_steps.tick_state.base_dir(run_steps.ROOT).resolve() != base:
        return None                     # the ledger is kept for the base beside it
    try:
        ledger = run_steps.open_run("process")
    except run_steps.Broken as exc:
        raise ValueError(f"which repeats this run took cannot be told: {exc}")
    if ledger is None:
        return None
    items = ((ledger.get("taken") or {}).get("items") or {}).values()
    return {si.key(*entry["key"]): entry.get("beside") or [] for entry in items if entry.get("repeat")}


def owed(base: Path, types: dict, inbox: dict, moved: dict) -> tuple:
    """(repeats still in the inbox, repeats moved and not finished), as keys."""
    twice = {key for key in inbox if key in moved and types[key[0]]["family"] != "metric-day"}
    aside = {key: original_of(key) for key in moved if original_of(key)}
    known = si.accounted(base, twice | set(aside) | set(aside.values()))
    return ([key for key in sorted(twice) if key in known],
            [key for key in sorted(aside) if key not in known and aside[key] in known])


def _whole(base: Path, area: str, key: tuple, file: Path) -> Path:
    """The folder or the file an item is, from the file of it that is read."""
    return file if file.parent == base / "_sources" / area / key[0] else file.parent


def digest(item: Path) -> str:
    """Of all an item holds. A folder's file names count, its own name does not."""
    said = hashlib.sha256()
    files = [("", item)] if item.is_file() else sorted(
        (unicodedata.normalize("NFC", path.relative_to(item).as_posix()), path) for path in item.rglob("*")
        if path.is_file() and not path.name.startswith(".") and path.name.lower() not in _LITTER)
    for rel, path in files:
        held = path.read_bytes()
        said.update(f"{rel}\0{len(held)}\0".encode("utf-8") + held)
    return said.hexdigest()


def _move(base: Path, key: tuple, file: Path, aside: bool) -> Path:
    """Move an inbox item whole; answers where the file to read now is."""
    item = _whole(base, "inbox", key, file)
    tail = ".md" if item == file else ""
    home = base / "_sources/processed" / key[0]
    home.mkdir(parents=True, exist_ok=True)
    first = f"{key[1]}__again-{digest(item)[:8]}" if aside else key[1]
    name, n = first, 1
    while (home / f"{name}{tail}").exists():
        n += 1
        name = f"{first}-{n}"
    target = home / f"{name}{tail}"
    item.rename(target)
    return target if tail else target / file.name


def _rel(base: Path, path: Path) -> str:
    return path.relative_to(base).as_posix()


def _list(base: Path, rows: list) -> None:
    """Add rows to PROCESSED.md above the newest one, in its columns and line ends."""
    path = base / si.PROCESSED_REL
    text = path.read_bytes().decode("utf-8") if path.is_file() else _NEW_LIST
    eol = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").rstrip("\n").split("\n")
    table = [n for n, line in enumerate(lines) if line.startswith("|")]
    if not table:
        lines += _NEW_LIST.rstrip("\n").split("\n")[1:]
        table = [len(lines) - 1]
    at = next((n for n in table if "_sources/" in lines[n]), table[-1] + 1)
    empty = max(len(table_cells(lines[table[0]])) - 3, 0)
    new = ["| " + " | ".join([source, said, *["—"] * empty, day]) + " |" for source, said, day in rows]
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, (eol.join([*lines[:at], *new, *lines[at:]]) + eol).encode("utf-8"))


def _ask(base: Path, key: tuple, original: str, unread: list, today: str) -> None:
    said = "\n".join([
        "**Source:** /minder:mem:process, a repeated upload", "",
        "**Context:** A recording came again under a name the base already knows, and what it holds is different. "
        "Nothing was extracted from the new copy; both are kept.", "",
        f"- processed before: `{original}`", *(f"- came again: `{path}`" for path in unread), "",
        "**To resolve:** if the new copy says more, or says it right, `/minder:mem:process --file <path>` with its "
        "path above takes it. If it adds nothing, dismiss the question: the copy stays where it is."])
    standing_items.upsert(base, QUESTION, f"reupload:{key[0]}/{key[1]}", said, today)


def settle(base: Path, chosen: dict | None = None) -> tuple:
    """Dispose of the repeats, of all or of the `chosen` ones as `frozen` gives them;
    answers (path, original, whether they differ) of each, and the keys left alone."""
    types = si.source_types(base)
    inbox, moved = si.lying(base, "inbox", types), si.lying(base, "processed", types)
    waiting, half = owed(base, types, inbox, moved)
    found, left = waiting, []
    if chosen is not None:
        # One delivery a key: once its copy lies there, another one is the next run's.
        waiting = [key for key in found if key in chosen and not copies(key, moved, chosen[key])]
        left = [key for key in found if key not in waiting]
    for key in waiting:
        _move(base, key, inbox[key], aside=True)
    if waiting:
        moved = si.lying(base, "processed", types)
        half = owed(base, types, {}, moved)[1]
    if chosen is not None:
        mine = set(chosen).union(*(copies(key, moved, beside) for key, beside in chosen.items()))
        left += [key for key in half if key not in mine]
        half = [key for key in half if key in mine]
    today = datetime.now(timezone.utc).date().isoformat()
    done, differing = [], {}
    for key in half:
        first = original_of(key)
        # As the original spells it, so that every copy asks the same question.
        first = next((each for each in moved if each == first), first)
        there = moved.get(first)
        same = there is not None and digest(_whole(base, "processed", key, moved[key])) \
            == digest(_whole(base, "processed", first, there))
        original = _rel(base, there) if there else f"_sources/processed/{first[0]}/{first[1]}"
        done.append((_rel(base, moved[key]), original, not same))
        if not same:
            differing.setdefault(first, original)
    if differing:
        # One question per original: it shows every other copy nobody has read yet.
        others = {key for key in moved if original_of(key) in differing}
        others -= si.cited(base, others)
        for first, original in differing.items():
            was = digest(_whole(base, "processed", first, moved[first])) if first in moved else ""
            unread = [_rel(base, moved[key]) for key in sorted(others) if original_of(key) == first
                      and digest(_whole(base, "processed", key, moved[key])) != was]
            _ask(base, first, original, unread, today)
    if done:
        _list(base, [(path, f"repeat of {original}", today) for path, original, _ in done])
    return done, left


def take(base: Path, asked: str) -> list:
    """Move one inbox item for the run that reads it; answers the lines to print."""
    types = si.source_types(base)
    inbox, moved = si.lying(base, "inbox", types), si.lying(base, "processed", types)
    place = si.asked(asked, {("inbox", key): path for key, path in inbox.items()})
    if place is None:
        raise ValueError(f"no recording in the inbox is read from there: {asked}")
    key = place[1]
    item = _whole(base, "inbox", key, inbox[key])
    # The name is taken in whichever spelling the older item is kept.
    holder = _whole(base, "processed", key, moved[key]) if key in moved \
        else base / "_sources/processed" / key[0] / (key[1] + (".md" if item == inbox[key] else ""))
    same = holder.exists() and digest(holder) == digest(item)
    said = [_rel(base, _move(base, key, inbox[key], aside=holder.exists()))]
    return said + ([f"same as {_rel(base, holder)}"] if same else [])


def main(argv=None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=("settle", "take"))
    parser.add_argument("--lock", choices=("process",), required=True)
    parser.add_argument("--lock-token", help="the token `locks.py acquire` printed")
    parser.add_argument("--file", help="the inbox item `take` moves")
    parser.add_argument("--base", type=Path, default=None)
    args = parser.parse_args(argv)
    if (args.command == "take") != bool(args.file):
        parser.error("--file goes with take, and take needs it")
    base = (args.base or repo_root()).resolve()
    try:
        core.require_lock(base, args.lock, args.lock_token)
        if args.command == "take":
            print("\n".join(take(base, args.file)))
            return 0
        chosen = frozen(base)
    except core.CoreError as exc:
        print(f"repeated_uploads: {exc.code}: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except ValueError as exc:
        print(f"repeated_uploads: {exc}", file=sys.stderr)
        return 2
    done, left = settle(base, chosen)
    for path, original, differs in done:
        print(f"{path} — repeat of {original}: {'other content, a question is open' if differs else 'the same'}")
    if not done:
        print("no repeated upload")
    if left:
        print(f"not of this run, left for the next one: {', '.join(name for _, name in left)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
