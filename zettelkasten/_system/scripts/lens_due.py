#!/usr/bin/env python3
"""Decide which agent lenses are due tonight.

WHY THIS EXISTS

Worked out from prose in a model's head, the due rule lets a daily lens run
twice in one day and leaves a weekly lens that failed on its day waiting a
whole week, its finding lost for no reason but a transient error. Decided here, the same rule holds on
every night and every machine, and the runner has nothing to improvise.

THE RULE (canonical prose: `AGENT_LENSES.md` → Cadence semantics)

- A lens with any run today other than `error` (`ok`, `empty`, `rejected`,
  `skipped`) is not due again today.
- Scheduled: `daily` every day; `weekly` and `monthly` on their anchor
  (weekday, or day of the month clamped to 28) unless an `ok`/`empty` run
  happened within the last 3 days — a run made by hand just before the
  anchor is not repeated on it, and a retry that succeeded on its last night
  is never mistaken for the next turn. `biweekly` is the same with 10 days,
  which is what makes it alternate weeks: its cycle follows its last
  `ok`/`empty` run. With no such run ever, the anchor alone decides.
- Retry: a lens that ended `error` on an anchor day within the last two
  days (the thinker never answered — a transient failure), and has had only
  `error` runs since, is due again tonight. A `rejected` run is a verdict on
  the output, not a transient failure; it is never retried early, so retries
  do not run a lens into its pause. A daily lens needs no retry.
- Paused by its runs: the last three verdicts of the validator up to that day
  (`ok`, `empty`, `rejected`; `error` and `skipped` are no verdict) are all
  `rejected`. Such a lens is not due, on schedule or for a retry, until a run
  made by name ends `ok` or `empty`. Nothing is written anywhere for it: the
  runs are the pause. `status: paused` in the prompt is the owner's own switch.

A lens whose frontmatter cannot be read, or two lens folders declaring the
same `id`, are reported on stderr and left out — the runner's registry
validation raises the CLARIFICATION, and `unreadable` names the active ones to
the step check, which counts them as lenses that did not run. A history that is there
and cannot be read decides nothing: it is refused, never taken for an empty one.

Usage:
    python3 lens_due.py due --base <zettelkasten dir> [--today YYYY-MM-DD]
        → one line per due lens, `<lens-id> <scheduled|retry>`, sorted by
          lens folder name (Step 4 orders the run); nothing when none is due
    python3 lens_due.py --paused --base <zettelkasten dir> [--today YYYY-MM-DD]
        → one line per active lens its runs have paused:
          `<lens-id> <day of the third rejection>`
    python3 lens_due.py --list --base <zettelkasten dir>
        → every lens: `<lens-id> <status> (<whence>) <description> [— <reason>]`
    python3 lens_due.py --lens ID [--include-draft] --base <zettelkasten dir>
        → whether this lens may be run by name; its line, and exit 0 or 1

WHETHER A LENS IS ON

`lens_state` is the one answer, for the night, a run by name, the list and the
checks. First the owner's switch, `lenses:` in `insights-config.yaml`; then a row
of `AGENT_LENSES.md` that is `paused` or `archived`; then a `draft` row, unless the
lens ships as a draft, for there the row is the engine's default and nobody's
choice; then the prompt. A switch without a usable status costs its own lens, which
does not run; an id no lens has costs nothing. `--list` names both. A file nobody can
read stops every lens, for a guess could start one its owner had stopped.

Only lenses that are on are due. Dates are UTC calendar days, taken from
`run_at`. Exit status: 0; 1 when `--lens` may not run; 2 when the registry, the
switch or the history of runs cannot be read.
"""

from __future__ import annotations

import argparse
import datetime as dt
import difflib
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yaml  # noqa: E402

from _common import configure_std_streams, read_frontmatter  # noqa: E402
from lib.ownership import SHIPPED_LENSES  # noqa: E402

LENSES_DIR = Path("_system/registries/lenses")
RUNS = Path("_system/state/agent-lens-runs.jsonl")
TABLE = Path("_system/registries/AGENT_LENSES.md")
CONFIG = Path("_system/state/insights-config.yaml")
SWITCHED = ("active", "paused", "draft")
RETRY_DAYS = 2
VERDICTS = ("ok", "empty", "rejected")
PAUSE_AFTER = 3
# A good run within this many days suppresses an anchor run. It must exceed
# RETRY_DAYS, or a late retry would be taken for the next turn; biweekly's is
# what makes it skip alternate anchors.
MIN_GAP_DAYS = {"weekly": RETRY_DAYS + 2, "monthly": RETRY_DAYS + 2,
                "biweekly": 14 - RETRY_DAYS - 1}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday",
            "saturday", "sunday")
STATUS = re.compile(r"(?m)^status:[ \t]*['\"]?([\w-]+)")
DATED = re.compile(r"^(\d{4}-\d{2}-\d{2})")


class Unreadable(ValueError):
    """What the rule is read from is not there or cannot be read."""


class State(NamedTuple):
    status: str
    source: str     # "switch", "row" or "prompt"
    reason: str


class Switches(NamedTuple):
    usable: dict    # lens_id → {status, reason, since}
    unusable: dict  # lens_id → why
    lines: dict     # lens_id → the lines to look at


def _switch_lines(text: str) -> tuple:
    """(lens_id → the lines that switch it, the lines on which a `lenses:` begins). Read
    from the text, for a map keeps only the last of two equal keys."""
    def entries(node) -> list:
        return node.value if isinstance(node, yaml.MappingNode) else []
    blocks = [(key, value) for key, value in entries(yaml.compose(text, yaml.SafeLoader)) if key.value == "lenses"]
    lines: dict = {}
    for key, _ in (entry for _, block in blocks for entry in entries(block)):
        if isinstance(key, yaml.ScalarNode):
            lens_id = str(yaml.safe_load(key.value)) if key.style is None else key.value
            lines.setdefault(lens_id, []).append(key.start_mark.line + 1)
    return lines, [key.start_mark.line + 1 for key, _ in blocks]


def switches(base: Path) -> Switches:
    """The owner's switches, the good ones and those that say nothing or say it twice."""
    try:
        text = (base / CONFIG).read_text(encoding="utf-8-sig")
        config = yaml.safe_load(text)
        lines, blocks = _switch_lines(text)
    except FileNotFoundError:
        return Switches({}, {}, {})
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise Unreadable(f"{CONFIG.as_posix()} cannot be read ({type(exc).__name__}), so no lens is started")
    lenses = config.get("lenses") if isinstance(config, dict) else config
    if not isinstance(lenses, (dict, type(None))):
        raise Unreadable(f"{CONFIG.as_posix()}: `lenses:` is not a map of lens ids, so no lens is started")
    usable, unusable = {str(lens_id): value for lens_id, value in (lenses or {}).items()}, {}
    if len(blocks) > 1:
        unusable = {lens_id: "there is more than one `lenses:`, so it does not run" for lens_id in lines}
        lines = {lens_id: blocks for lens_id in lines}
    for lens_id in dict.fromkeys((*usable, *lines)):
        said = usable.get(lens_id)
        if len(lines.get(lens_id, ())) > 1:
            unusable.setdefault(lens_id, "it is switched more than once, so it does not run")
        elif not isinstance(said, dict) or said.get("status") not in SWITCHED:
            unusable[lens_id] = f"its switch has no status that is one of {', '.join(SWITCHED)}, so it does not run"
        if lens_id in unusable:
            usable.pop(lens_id, None)
    return Switches(usable, unusable, lines)


def _rows(base: Path) -> dict:
    """lens_id → {column: cell} of the registry's tables."""
    try:
        lines = (base / TABLE).read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError) as exc:
        raise Unreadable(f"{TABLE.as_posix()} cannot be read ({type(exc).__name__})")
    rows, header = {}, None
    for line in lines:
        if not line.lstrip().startswith("|"):
            header = None
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if header is None:
            header = [cell.lower() for cell in cells]
        elif header[0] == "id" and "status" in header:
            rows[cells[0]] = dict(zip(header, cells))
    return rows


class Registry:
    """Whether each lens is on, from one reading of the switch, the table and the prompts."""

    def __init__(self, base: Path):
        self.switches, self.rows = switches(base), _rows(base)
        self.lenses, self.broken = definitions(base)

    def declared(self, lens_id: str) -> State | None:
        """What stands above the prompt, None when nothing does."""
        if lens_id in self.switches.unusable:
            return State("unreadable", "switch", self.switches.unusable[lens_id])
        said = self.switches.usable.get(lens_id)
        if said:
            return State(said["status"], "switch", " ".join(str(said.get("reason") or "").split()))
        row = self.rows.get(lens_id, {})
        status = row.get("status", "")
        if status in ("paused", "archived") or (status == "draft" and SHIPPED_LENSES.get(lens_id) != "draft"):
            return State(status, "row", row.get("reason", ""))
        return None

    def state(self, lens_id: str) -> State:
        meta = next((meta for _, known, meta in self.lenses if known == lens_id), None)
        if meta is None:
            why = next((why for name, why, _ in self.broken if name == lens_id), "there is no such lens")
            return State("unreadable" if why != "there is no such lens" else "absent", "prompt", why)
        return self.declared(lens_id) or State(str(meta.get("status") or "unset"), "prompt", "")

    def on(self) -> list:
        """(id, frontmatter) of the lenses that are on."""
        return [(lens_id, meta) for _, lens_id, meta in self.lenses if self.state(lens_id).status == "active"]


def wrong_switches(base: Path) -> dict:
    """lens_id → what is wrong with its switch, the line first: no usable status, or no
    lens of that id."""
    said = switches(base)
    wrong = dict(said.unusable)
    if (base / LENSES_DIR).is_dir():
        lenses, broken = definitions(base)
        known = [lens_id for _, lens_id, _ in lenses] + [name for name, _, _ in broken]
        for lens_id in (*said.usable, *said.unusable):
            if lens_id in known or any(why.startswith(f"id {lens_id} ") for _, why, _ in broken):
                continue
            near = difflib.get_close_matches(lens_id, known, n=1)
            wrong[lens_id] = "there is no such lens" + (f"; the nearest is `{near[0]}`" if near else "")
    def place(lens_id: str) -> str:
        lines = [str(line) for line in said.lines.get(lens_id, ())]
        return f"line{'s' if len(lines) > 1 else ''} {' and '.join(lines)} of " if lines else ""
    return {lens_id: f"{place(lens_id)}`{CONFIG.as_posix()}`: {why}" for lens_id, why in wrong.items()}


def lens_state(base: Path, lens_id: str) -> State:
    """(status, where it comes from, reason) of one lens."""
    return Registry(base).state(lens_id)


def _day(value) -> dt.date | None:
    match = DATED.match(str(value or ""))
    if not match:
        return None
    try:
        return dt.date.fromisoformat(match.group(1))
    except ValueError:
        return None


def load_runs(base: Path) -> dict:
    """lens_id → list of (date, status), in file order."""
    runs: dict = {}
    path = base / RUNS
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return runs
    except (OSError, UnicodeDecodeError) as exc:
        raise Unreadable(f"{RUNS.as_posix()} cannot be read ({type(exc).__name__})")
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        day = _day(entry.get("run_at"))
        if day is None or not isinstance(entry.get("lens_id"), str):
            continue
        runs.setdefault(entry["lens_id"], []).append((day, entry.get("status")))
    for history in runs.values():
        history.sort(key=lambda item: item[0])
    return runs


def _on_anchor(cadence: str, anchor, today: dt.date) -> bool:
    if cadence == "monthly":
        try:
            return today.day == min(int(anchor), 28)
        except (TypeError, ValueError):
            return False
    return str(anchor).strip().lower() == WEEKDAYS[today.weekday()]


def _scheduled(cadence: str, anchor, today: dt.date, last_good: dt.date | None) -> bool:
    if cadence == "daily":
        return True
    if cadence not in MIN_GAP_DAYS or not _on_anchor(cadence, anchor, today):
        return False
    return last_good is None or (today - last_good).days >= MIN_GAP_DAYS[cadence]


def paused_since(history: list, today: dt.date) -> dt.date | None:
    """The day a lens's runs paused it — the last of the rejections that did — or
    None when they did not."""
    verdicts = [(day, status) for day, status in history if day <= today and status in VERDICTS]
    row = []
    for day, status in reversed(verdicts):
        if status != "rejected":
            break
        row.append(day)
    return row[-PAUSE_AFTER] if len(row) >= PAUSE_AFTER else None


def why_due(meta: dict, history: list, today: dt.date) -> str | None:
    """`scheduled`, `retry` or None for one lens."""
    if paused_since(history, today):
        return None
    past = [(day, status) for day, status in history if day <= today]
    if any(day == today and status != "error" for day, status in past):
        return None
    good = [day for day, status in past if status in ("ok", "empty")]
    last_good = max(good) if good else None
    cadence = str(meta.get("cadence") or "")
    anchor = meta.get("cadence_anchor")
    if _scheduled(cadence, anchor, today, last_good):
        return "scheduled"
    if cadence not in MIN_GAP_DAYS:
        return None
    for back in range(1, RETRY_DAYS + 1):
        failed_on = today - dt.timedelta(days=back)
        if not _on_anchor(cadence, anchor, failed_on):
            continue
        ran_then = any(day == failed_on for day, _ in past)
        since = [status for day, status in past if day >= failed_on]
        if ran_then and all(status == "error" for status in since):
            return "retry"
    return None


def definitions(base: Path) -> tuple:
    """(readable, broken): (folder, id, frontmatter) of every lens that can be told
    apart, and (folder, why, whether it may be active) of every other."""
    found, broken = [], []
    if not (base / LENSES_DIR).is_dir():
        raise Unreadable(f"no lens registry at {base / LENSES_DIR}")
    for folder in sorted(p for p in (base / LENSES_DIR).iterdir() if p.is_dir()):
        parsed = read_frontmatter(folder / "prompt.md")
        if parsed:
            found.append((folder.name, str(parsed[0].get("id") or folder.name), parsed[0]))
        else:
            broken.append((folder.name, "prompt.md frontmatter unreadable", _may_be_active(folder / "prompt.md")))
    ids = [lens_id for _, lens_id, _ in found]
    for name, lens_id, meta in found:
        if ids.count(lens_id) > 1:
            broken.append((name, f"id {lens_id} declared by more than one folder", meta.get("status") == "active"))
    return [lens for lens in found if ids.count(lens[1]) == 1], broken


def _may_be_active(path: Path) -> bool:
    """Whether a file nobody can parse is meant to run: unless its status line says
    otherwise. A folder without a prompt is no lens."""
    if not path.is_file():
        return False
    status = STATUS.search(path.read_bytes().decode("utf-8", errors="replace"))
    return status is None or status.group(1).lower() == "active"


def unreadable(base: Path) -> dict:
    """Folder → why, for the lenses that are on and nobody can say are due or not."""
    registry = Registry(base)
    return {name: why for name, why, by_prompt in registry.broken
            if (registry.declared(name) or State("active" if by_prompt else "", "", "")).status == "active"}


def due(base: Path, today: dt.date) -> list:
    runs = load_runs(base)
    registry = Registry(base)
    for name, why, _ in registry.broken:
        print(f"lens_due: {name}: {why}", file=sys.stderr)
    result = []
    for lens_id, meta in registry.on():
        reason = why_due(meta, runs.get(lens_id, []), today)
        if reason:
            result.append((lens_id, reason))
    return result


def paused(base: Path, today: dt.date) -> list:
    """(lens id, day it was paused) of the active lenses their own runs paused."""
    runs = load_runs(base)
    found = [(lens_id, paused_since(runs.get(lens_id, []), today))
             for lens_id, _ in Registry(base).on()]
    return [(lens_id, since) for lens_id, since in found if since]


def pause_over(base: Path, lens_id: str, today: dt.date) -> str:
    """Why a lens is surely not paused by its runs, "" when nothing says so. A lens
    that is merely not found among the paused ones may be one nobody can read."""
    registry = Registry(base)
    state = registry.state(lens_id)
    if state.status in ("absent", "unreadable"):
        return "there is no such lens any more" if state.status == "absent" and not registry.broken else ""
    if state.status != "active":
        return f"the lens is set to {state.status}"
    verdicts = [status for day, status in load_runs(base).get(lens_id, []) if day <= today and status in VERDICTS]
    return "a run of the lens was accepted" if verdicts and verdicts[-1] != "rejected" else ""


def _line(registry: Registry, lens_id: str, meta: dict) -> str:
    state = registry.state(lens_id)
    about = " ".join(str(meta.get("description") or meta.get("name") or "").split())
    return f"{lens_id} {state.status} ({state.source}) {about}".rstrip() + (f" — {state.reason}" if state.reason else "")


def listing(base: Path) -> list:
    registry, wrong = Registry(base), wrong_switches(base)
    known = {lens_id for _, lens_id, _ in registry.lenses}
    return ([_line(registry, lens_id, meta) + (f" ({wrong[lens_id].partition('`:')[0]}`)" if lens_id in wrong else "")
             for _, lens_id, meta in registry.lenses]
            + [f"{name} unreadable (prompt) — {why}" for name, why, _ in registry.broken]
            + [f"{lens_id} absent (switch) — {why}" for lens_id, why in wrong.items() if lens_id not in known])


def by_name(base: Path, lens_id: str, include_draft: bool) -> tuple:
    """(may it run, the line that says so). What its runs say does not matter here:
    one accepted run by name is what ends such a pause."""
    registry = Registry(base)
    meta = next((meta for _, known, meta in registry.lenses if known == lens_id), {})
    status = registry.state(lens_id).status
    return status == "active" or (include_draft and status == "draft"), _line(registry, lens_id, meta)


def main(argv=None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("command", nargs="?", choices=("due",), help="the lenses to run tonight")
    what.add_argument("--paused", action="store_true", help="the active lenses their own runs have paused")
    what.add_argument("--list", action="store_true", help="every lens and whether it is on")
    what.add_argument("--lens", metavar="ID", help="whether this lens may be run by name")
    parser.add_argument("--include-draft", action="store_true", help="with --lens: a draft may run too")
    parser.add_argument("--base", required=True)
    parser.add_argument("--today", type=dt.date.fromisoformat, default=None)
    args = parser.parse_args(argv)
    base = Path(args.base).resolve()
    today = args.today or dt.datetime.now(dt.timezone.utc).date()
    try:
        if args.list:
            print("\n".join(listing(base)))
            return 0
        if args.lens:
            may_run, said = by_name(base, args.lens, args.include_draft)
            print(said)
            return 0 if may_run else 1
        answer = (paused if args.paused else due)(base, today)
    except Unreadable as exc:
        print(f"lens_due: {exc}", file=sys.stderr)
        return 2
    for lens_id, said in answer:
        print(f"{lens_id} {said}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
