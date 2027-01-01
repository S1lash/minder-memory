"""The open/closed record of one scheduler tick.

Why this exists. A tick ends only when its closing step has delivered its work,
and the one thing that walked away from that step was the model running it: a
tick finished its skills, wrote a fine report, and ended its turn with nothing
committed — the platform marked the run a success and a whole batch was gone.
A promise in a prompt cannot hold that line. A record the closing step writes,
read by a guard the model cannot talk past (`.claude/hooks/tick_guard.py`), can.

The record lives in `.scheduler-state/tick.json`, which is ignored by git: it
describes this clone's current run and is meaningless anywhere else.

States:
  open           — `pin-main.sh <tag>` started the tick; nothing closed it yet
  conflict       — delivery stopped on a conflict the tick has to resolve
  needs-mcp      — gh cannot reach the repository; delivery belongs to Step 5b
  failed         — delivery failed for another reason; failure handling is due
  closed         — delivered, or ended through failure handling

`verdict` is what the closing step sealed about the routines' mandatory steps
(`run_steps.py`), kept here so that the telemetry line, the commit and the final
status all repeat one answer. Opening the next tick writes a new record, so a
verdict never reaches a run it was not made for.

`session_id` binds the record to the session that opened it, so the guard never
acts on a session that is not running this tick — an owner working in the same
clone, or a later tick reading a record a crashed one left behind.

A tick opens through `scripts/lib/locks.py start-tick`; the guard binds it.

Usage (every subcommand exits 0: bookkeeping must never fail a tick):
  python3 scripts/scheduler/tick_state.py [--for <tag|name>] set <state> [detail]
  python3 scripts/scheduler/tick_state.py [--for <tag|name>] resolved
  python3 scripts/scheduler/tick_state.py [--for <tag|name>] checkpoint
  python3 scripts/scheduler/tick_state.py opened

`set closed` prints the line the tick ends with: `final status: success`, or
`final status: partial (…)` with the missing steps, the failure, or `unverified`.

`--for` goes right after the subcommand: `set --for scheduler/lint closed x`. With it
a call reads and writes the record of its own run only (`locks.Run.whose`): a tick that closes
late leaves alone the record of the one that took its place. `opened` prints when the record
that lies here was opened, whoever's it is, `none` when there is none; the closing
scripts ask it first and pass the answer on in `MINDER_TICK_OPENED`.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

STATE_FILE = Path(".scheduler-state") / "tick.json"
STATES = ("open", "conflict", "needs-mcp", "failed", "closed")

# `lib/locks.py` keeps the one age after which another run's lock or record is dead. A
# run's own record has none: a tick of four hours is still held to its close.
_SCRIPTS = str(Path(__file__).resolve().parents[1])
if _SCRIPTS not in sys.path:
    sys.path.append(_SCRIPTS)
from lib.locks import OWN, SESSION_ENV, STALE_AFTER_S, CouldNot, Run, begun, gate, this_run  # noqa: E402
from lib.ownership import base_dir_name  # noqa: E402

# Binding happens right after `pin-main.sh` returns; a record that waited longer
# than this for its session was not opened by the session now claiming it.
BIND_WINDOW_S = 15 * 60


def _now() -> float:
    return time.time()


def read(root: Path | None = None) -> dict | None:
    path = (root or Path.cwd()) / STATE_FILE
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write(data: dict, root: Path | None = None) -> None:
    write_json((root or Path.cwd()) / STATE_FILE, data)


def amend(seen: dict, changes: dict, root: Path | None = None) -> bool:
    """Write into the record while it is still the one that was `seen`. Another run may
    have opened its own since, and that one is left alone."""
    def look_and_write() -> bool:
        data = read(root)
        if not data or any(data.get(key) != seen.get(key) for key in ("opened_at", "session_id")):
            return False
        write({**data, **changes}, root)
        return True
    try:
        with gate(root or Path.cwd()):
            return look_and_write()
    except CouldNot:            # a gate a killed process left must not keep a run from its end
        return look_and_write()


def write_json(path: Path, data: dict) -> None:
    """Write-then-rename, so a reader never sees half a record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.stem}.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    os.replace(tmp, path)


def base_dir(root: Path) -> Path:
    """The folder with the notes, the one `locks.py` takes its locks in."""
    return root / base_dir_name(root)


def opened(data: dict, root: Path | None = None) -> float:
    """When the tick of this record opened. A record is dated like a lock."""
    try:
        changed = os.stat((root or Path.cwd()) / STATE_FILE).st_mtime
    except OSError:
        changed = None
    return begun(data.get("opened_at"), changed)


def is_gone(data: dict, root: Path, session: str) -> bool:
    """Whether the run of this record is gone. Never true for the run of `session`, which
    asks."""
    return _now() - opened(data, root) > STALE_AFTER_S and not (session and data.get("session_id") == session)


def new_record(tag: str, session: str | None) -> dict:
    """An open tick. Its session is written at once where it is known, so that the hook
    has no unbound record to give to another one."""
    return {"tag": tag, "state": "open", "opened_at": _now(), "session_id": session,
            "nudges": 0, "checkpoints": 0, "detail": ""}


def cmd_bind(session_id: str) -> None:
    data = read()
    if not data or data.get("session_id") or not session_id:
        return
    try:
        if _now() - float(data.get("opened_at", 0)) > BIND_WINDOW_S:
            return
    except (TypeError, ValueError):
        return
    amend(data, {"session_id": session_id})


def _mine(data: dict, run: Run) -> bool:
    """Whether the run may read and write this record as its own. A call that names no
    pipeline takes whatever record lies here."""
    return not run.who or run.whose(data) == OWN


def cmd_opened() -> None:
    print((read() or {}).get("opened_at", "none"))


def cmd_set(state: str, detail: str, run: Run) -> None:
    data = read()
    if not data or state not in STATES or not _mine(data, run):
        return
    # A tick that ended stays ended: a failure note's own delivery or a resumed conflict
    # does not reopen it. Only one that stepped back is opened again, by `locks.closing`.
    if data.get("state") == "closed" and state != "closed":
        return
    changes = {"state": state, "detail": detail}
    if state == "open":
        changes["nudges"] = 0
    if state == "closed":
        changes["closed_at"] = _now()
    amend(data, changes)


def cmd_resolved(run: Run) -> None:
    """A conflict was settled: back to open — only from `conflict`."""
    data = read()
    if not data or data.get("state") != "conflict" or not _mine(data, run):
        return
    amend(data, {"state": "open", "detail": ""})


def cmd_checkpoint(run: Run) -> None:
    data = read()
    if not data or data.get("state") == "closed" or not _mine(data, run):
        return
    amend(data, {"checkpoints": int(data.get("checkpoints", 0)) + 1, "state": "open", "detail": ""})


def live_verdict(root: Path, run: Run) -> dict | None:
    """The sealed verdict of the tick running now, if it is the run's and has one."""
    data = read(root)
    if not data or data.get("state") == "closed" or is_gone(data, root, run.session) or not _mine(data, run):
        return None
    return data.get("verdict") or None


def keep_verdict(verdict: dict, root: Path, run: Run) -> None:
    data = read(root)
    if data and data.get("state") != "closed" and _mine(data, run):
        amend(data, {"verdict": verdict}, root)


def shortfall(verdict: dict) -> str:
    """What an incomplete verdict lacks, as the commit names it; "" when complete."""
    if verdict.get("complete") is True:
        return ""
    missing = list(verdict.get("missing") or ())
    return ", ".join(missing + ([] if missing and not verdict.get("reason") else ["unverified"]))


def final_status(run: Run) -> str:
    """How the tick that just closed ended. Success only when it was proven."""
    data = read() or {}
    if not _mine(data, run):
        data = {}
    verdict, detail = data.get("verdict"), " ".join(str(data.get("detail", "")).split())
    if detail.startswith("skipped"):
        return detail
    if detail.startswith("failure"):
        return f"partial ({detail})"
    lacks = shortfall(verdict) if isinstance(verdict, dict) else "unverified"
    if not lacks:
        return "success"
    return f"partial ({lacks})" if lacks == "unverified" else f"partial (missing: {lacks})"


def main(argv: list[str]) -> int:
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from lib.portable import configure_std_streams  # noqa: PLC0415
        configure_std_streams()
    except Exception:  # noqa: BLE001 — bookkeeping never fails a tick
        pass
    try:
        if not argv:
            return 0
        sub, rest = argv[0], argv[1:]
        # `--for <tag-or-name>` scopes a write to its own pipeline's record.
        who = ""
        if len(rest) >= 2 and rest[0] == "--for":
            who, rest = rest[1], rest[2:]
        run = this_run(who)
        if sub == "set" and rest:
            cmd_set(rest[0], " ".join(rest[1:]), run)
            # Here and not in `cmd_set`: the closing guard calls that one from a
            # hook, whose stdout is an answer in JSON.
            if rest[0] == "closed":
                print(f"final status: {final_status(run)}")
        elif sub == "opened":
            cmd_opened()
        elif sub == "resolved":
            cmd_resolved(run)
        elif sub == "checkpoint":
            cmd_checkpoint(run)
    except Exception as exc:  # noqa: BLE001 — bookkeeping never fails a tick
        print(f"tick_state: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
