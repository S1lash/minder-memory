#!/usr/bin/env python3
"""The lens outputs `/minder:mem:resolve-clarifications` has not looked at yet.

    lens_hints.py fresh     their action hints, checked against the base (JSON)
    lens_hints.py done      they have been looked at: move the marker

The marker is `_system/state/last-resolve-tick.txt`. Its first line is the moment of
the last look; below it stand the outputs of the last thirty days that were there then,
each with its own `run_at`. An output is fresh when it is not among them. Neither the
time a file has on this disk nor its age alone can say that: in a fresh clone every
file is new, and an output can arrive days after it was written. One written again has
another `run_at` and is fresh again.

A marker without the list answers by `run_at`, one that is missing by the last day.

`done` belongs under the lock of the skill: no lens writes while it is held, so what
`done` finds is what `fresh` showed.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

_ENGINE = str(Path(__file__).resolve().parents[3] / "scripts")
if _ENGINE not in sys.path:
    sys.path.append(_ENGINE)

from _common import configure_std_streams, parse_action_hints, repo_root
from lens_action_handlers import VALIDATORS
from lib.portable import write_bytes_atomic  # noqa: E402

MARKER_REL = "_system/state/last-resolve-tick.txt"
OUTPUTS_REL = "_system/agent-lens"
KEPT = timedelta(days=30)
WITHOUT_MARKER = timedelta(hours=24)
_LIST_HEAD = "# lens outputs of the last 30 days that were looked at"
_RUN_AT = re.compile(r"(?m)^run_at:[ \t]*['\"]?([^\s'\"]+)")


def _moment(text: str) -> datetime | None:
    try:
        value = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def read_marker(base: Path) -> tuple:
    """(moment of the last look or None, the outputs named then or None)"""
    path = Path(base) / MARKER_REL
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    moment = _moment(lines[0]) if lines else None
    if moment is None or _LIST_HEAD not in lines:
        return moment, None
    return moment, set(lines[lines.index(_LIST_HEAD) + 1:])


def _outputs(base: Path, since: date) -> list:
    """(path, text, its line in the marker) of every output dated `since` or later."""
    found = []
    for path in sorted((Path(base) / OUTPUTS_REL).glob("*/*.md")):
        day = _day(path.stem)
        if day and day >= since:
            text = path.read_text(encoding="utf-8")
            stamp = _RUN_AT.search(text[:4000])
            found.append((path, text, f"{path.parent.name}/{path.stem} {stamp.group(1) if stamp else '-'}"))
    return found


def _written_after(path: Path, line: str, moment: datetime) -> bool:
    """By its own stamp; one without a stamp counts to the end of its day."""
    stamp = _moment(line.split(" ", 1)[1])
    return stamp > moment if stamp else _day(path.stem) >= moment.date()


def fresh(base: Path, now: datetime | None = None) -> list:
    """(path, text) of every output nobody has looked at."""
    now = now or datetime.now(timezone.utc)
    moment, seen = read_marker(base)
    since = moment or now - WITHOUT_MARKER
    if seen is None:
        # A day of slack: the name is the owner's calendar day, the stamp is UTC.
        return [(path, text) for path, text, line in _outputs(base, since.date() - timedelta(days=1))
                if _written_after(path, line, since)]
    return [(path, text) for path, text, line in _outputs(base, (since - KEPT).date()) if line not in seen]


def hints(base: Path, now: datetime | None = None) -> dict:
    files, kept, dropped = [], [], []
    for path, text in fresh(base, now):
        lens = f"{path.parent.name}/{path.stem}"
        files.append(path.relative_to(base).as_posix())
        parsed, malformed = parse_action_hints(text)
        dropped += [{"lens": lens, "index": drop["raw_index"], "reason": drop["reason"]} for drop in malformed]
        for hint in parsed:
            try:
                ok, reason = VALIDATORS[hint.type](hint.params, base)
            except Exception as exc:  # one hint nobody can check must not hide the others
                ok, reason = False, f"cannot be checked: {exc}"
            if ok:
                kept.append({"lens": lens, "index": hint.raw_index, "type": hint.type, "params": hint.params,
                             "confidence": hint.confidence, "brief_reasoning": hint.brief_reasoning})
            else:
                dropped.append({"lens": lens, "index": hint.raw_index, "type": hint.type, "reason": reason})
    return {"files": files, "hints": kept, "dropped": dropped}


def done(base: Path, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    lines = [line for _, _, line in _outputs(base, (now - KEPT).date())]
    path = Path(base) / MARKER_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join([now.strftime("%Y-%m-%dT%H:%M:%SZ"), _LIST_HEAD, *lines]) + "\n"
    write_bytes_atomic(path, text.encode("utf-8"))
    return len(lines)


def main(argv: list | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("fresh", "done"))
    parser.add_argument("--base", type=Path, default=None, help="the base (default: this one)")
    args = parser.parse_args(argv)
    base = (args.base or repo_root()).resolve()
    if args.command == "done":
        print(f"{done(base)} lens output(s) of the last {KEPT.days} days are marked as looked at")
    else:
        print(json.dumps(hints(base), ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
