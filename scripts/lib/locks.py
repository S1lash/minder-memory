#!/usr/bin/env python3
"""Who holds the base: the one place that takes, reads and frees a pipeline lock.

Why this exists. Two runs that write into the base at one time corrupt a diff neither
can see. While each skill looked at the lock files and then made its own, two that
started in one moment both saw an empty folder and both went on; and a run that slept
through the age of its lock freed the base under the run that had replaced it. Looking
and taking are one act here, behind one gate, and a lock is freed by the token its
taker was given.

    python3 scripts/lib/locks.py acquire <skill> [--under TOKEN]
        prints the token of the lock it took. 1: the base is taken, by whom is said
    python3 scripts/lib/locks.py release <skill> --token TOKEN
        frees the lock of that token, and a lock of the old form, which has none
    python3 scripts/lib/locks.py check [--for READER]
        what blocks, changing nothing. 0 free, 1 held
    python3 scripts/lib/locks.py clear <skill>
        removes a lock, and the open tick record of that skill, on a person's word
    python3 scripts/lib/locks.py sweep
        `check` of a pipeline that also removes what is dead (`lock-check.sh`)
    python3 scripts/lib/locks.py start-tick <tag>
        opens the record of a tick, or answers 1 and changes nothing (`pin-main.sh`)
    python3 scripts/lib/locks.py closing <tag or tick name>
        asked by every script that ends a tick: 4 when the base is another run's. It
        has then said so and closed this run's own record as skipped
    python3 scripts/lib/locks.py release-run <tag or tick name>
        frees what the skills of the session that ends here forgot, and no other lock

Everywhere 2 means that it could not be done: the question has no answer, or a dead lock
cannot be removed, and then the text names the path.

The rules, each in one function:

- What blocks (`survey`) is a young lock, and the open record of another run's tick
  (`tick_state.py`): between a tick's last skill and its delivery no lock is held, and
  its files are not committed yet. A start and a close ask this same question.
- Whose it is: a lock is the run's of the session it names (`_of_run`). Whose a record
  is has one answer for all that write, deliver or judge (`Run.whose`).
- When it is dead: after `STALE_AFTER_S`, by the time written in it, or by its file's
  time when that one is missing or cannot be true (`begun`). So every lock ends.
- What proves another run (`other_run`) is what blocks, is not one's own and says for
  certain when it began. A young lock that cannot be read refuses a start and holds no
  delivery back.
- Who writes a record: under the gate, and only its own (`tick_state.amend`), a dead one
  that is replaced and one a person clears apart.

A pipeline replaces what is dead once nothing young is left. A skill a person runs
never does: it names the holder, asks, and calls `clear` after a yes.

The lock file: the time and a few words, which is all an older skill reads, then
`token`, `session`, `host`, `skill`. Session and host explain; only the token frees.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import socket
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, NamedTuple, Optional

ROOT = Path(__file__).resolve().parents[2]
for _entry in (str(ROOT / "scripts" / "scheduler"), str(ROOT / "scripts")):
    if _entry not in sys.path:
        sys.path.append(_entry)

from lib.ownership import base_dir_name  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

# The longest credible tick on record took 168 minutes; process slots lie four hours
# apart, so a crash costs no later process tick on the usual schedule.
STALE_AFTER_S = 3 * 3600
# A time further ahead of this clock than two machines differ is no time at all.
CLOCK_AHEAD_S = 10 * 60
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"
# When the record that lay here was opened, "none" for none, as `tick_state.py opened`
# printed it before a close began. The two closing scripts hand it to all they start.
OPENED_ENV = "MINDER_TICK_OPENED"
OWN, OTHERS = "own", "another's"
# "true" in a cloud session (DOCS 2026-12-29, code.claude.com/docs/en/env-vars). Such a
# clone belongs to one run, so nothing in it is another's, whatever ids the platform
# gave: there a delivery held back for a rival would lose the work with the sandbox.
REMOTE_ENV = "CLAUDE_CODE_REMOTE"

# Skill -> (its lock file, the command a person knows it by). An older skill looks for
# these names. `person-add` writes under the lock of resolve.
LOCKS = {
    "process": (".processing.lock", "/minder:mem:process"),
    "maintain": (".maintain.lock", "/minder:mem:maintain"),
    "lint": (".lint.lock", "/minder:mem:lint"),
    "agent-lens": (".agent-lens.lock", "/minder:mem:agent-lens"),
    "content": (".content.lock", "/minder:mem:content"),
    "roles": (".roles.lock", "/minder:mem:roles"),
    "resolve": (".resolve.lock", "/minder:mem:resolve-clarifications"),
    "person-add": (".resolve.lock", "/minder:mem:person:add"),
}
PIPELINES = ("process", "maintain", "lint", "agent-lens", "content", "roles")
# What a person runs and a tick runs too. Everything else a person runs is part of no tick.
IN_A_TICK = ("sync-data",)
# Child -> the one skill it may run under, by that skill's token.
UNDER = {"resolve": "lint", "person-add": "resolve"}

# The gate is held for milliseconds; an older one was left by a killed process.
GATE_DEAD_S = 60
GATE_WAIT_S = 15
# How long after its close a record still says which run it was: a failure note closes
# it before the note is delivered.
JUST_CLOSED_S = 15 * 60

HELD, COULD_NOT, ANOTHERS = 1, 2, 4
SELF = "python3 scripts/lib/locks.py"


class CouldNot(Exception):
    """There is no answer, or no way to act on it; says why."""


class Holder(NamedTuple):
    """A lock or the record of a tick, as it was found."""
    skill: str
    where: str                  # the lock's path from the root, or the tick's tag
    path: Optional[Path]        # None for a record
    since: float                # 0 when nobody can say
    words: str = ""             # the first line of a lock
    token: str = ""
    session: str = ""
    host: str = ""
    unsure: str = ""            # why it does not prove that a run is at work

    @property
    def dead(self) -> bool:
        return time.time() - self.since > STALE_AFTER_S


def begun(written: object, changed: Optional[float]) -> float:
    """When a lock was taken or a tick opened: the time it names, else the time of its
    file. One that lies ahead of the clock proves nothing. With neither the answer is 0,
    which is long ago: what nobody can date must not hold the base for good."""
    for moment in (written, changed):
        try:
            if moment is not None and float(moment) - time.time() <= CLOCK_AHEAD_S:
                return max(0.0, float(moment))
        except (TypeError, ValueError, OverflowError):
            continue
    return 0.0


def is_remote() -> bool:
    return os.environ.get(REMOTE_ENV, "").strip().lower() == "true"


class Run(NamedTuple):
    """The run that asks."""
    who: str = ""               # its tick, by tag (`scheduler/lint`) or name (`lint-nightly`)
    session: str = ""
    opened: str = ""            # when the record that lay here at its close was opened

    def whose(self, record: dict) -> str:
        """OWN, OTHERS, or "" when nobody can say.

        A record opened since this run began to close is another's, whatever it names.
        Else the session decides where both are known, and without one the pipeline:
        ticks of different pipelines share a clone and its one record. A record without
        a session is nobody's to hold a run up with."""
        name, theirs = self.who.split("/", 1)[-1], str(record.get("session_id") or "")
        pipeline = _pipeline(record)
        same = not name or bool(pipeline) and (name == pipeline or name.startswith(pipeline + "-"))
        if is_remote():
            return OWN if same else ""
        if self.opened and self.opened != str(record.get("opened_at")):
            return OTHERS
        if theirs and self.session and theirs != self.session:
            return OTHERS
        if same:
            return OWN
        return OTHERS if theirs and not self.session else ""


def this_run(who: str = "", session: Optional[str] = None) -> Run:
    """The run of this process, or of the `session` the caller was told."""
    return Run(who, (os.environ.get(SESSION_ENV, "") if session is None else session).strip(),
               os.environ.get(OPENED_ENV, ""))


def _base(root: Path) -> Path:
    return root / base_dir_name(root)


# --- reading ---------------------------------------------------------------------

_TIME = re.compile(
    r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(:\d{2})?(?:\.\d+)?\s*(Z|[+-]\d{2}:?\d{2})", re.IGNORECASE)


def _written_time(line: str) -> Optional[float]:
    """The moment a lock names. A time without its zone names none: the hour it means
    is known only to whoever wrote it."""
    found = _TIME.search(line)
    if not found:
        return None
    day, clock, seconds, zone = found.groups()
    zone = "+0000" if zone in "Zz" else zone.replace(":", "")
    try:
        return datetime.strptime(f"{day}T{clock}{seconds or ':00'}{zone}",
                                 "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except ValueError:
        return None


def _plain(text: str, limit: int = 160) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:limit]


def read_lock(path: Path, skill: str, root: Path = ROOT) -> Optional[Holder]:
    """The lock at `path`, None when there is none."""
    try:
        where = path.relative_to(root).as_posix()
    except ValueError:
        where = path.as_posix()
    changed = None
    try:
        changed = os.lstat(path).st_mtime
        text = path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        return Holder(skill, where, path, begun(None, changed),
                      unsure=f"it cannot be read ({type(exc).__name__})")
    first, _, rest = text.partition("\n")
    fields = dict(re.findall(r"(?m)^(token|session|host|skill):[ \t]*(\S*)[ \t]*\r?$", rest))
    named = _written_time(first)
    if skill == "resolve" and (fields.get("skill") == "person-add" or "person:add" in first):
        skill = "person-add"
    since = begun(named, changed)
    return Holder(skill, where, path, since, _plain(first), fields.get("token", ""),
                  fields.get("session", ""), fields.get("host", ""),
                  "" if named in (None, since) else "it is dated in the future")


def _locks(root: Path) -> list:
    folder = _base(root) / "_sources"
    found = (read_lock(folder / LOCKS[skill][0], skill, root)
             for skill in LOCKS if skill != "person-add")
    return [lock for lock in found if lock]


def _pipeline(record: dict) -> str:
    return str(record.get("tag", "")).split("/", 1)[-1]


def _record_holder(root: Path, run: Run, outside: bool) -> Optional[Holder]:
    """The open record of another run's tick. A run's own never holds it up, at any age.
    One that is part of no tick (`outside`) has none of its own, but for its session's."""
    import tick_state  # noqa: PLC0415 — it takes its one age from here
    record = tick_state.read(root)
    if not record or record.get("state") == "closed":
        return None
    if outside and not is_remote():
        if run.session and run.session == str(record.get("session_id") or ""):
            return None
    elif run.whose(record) != OTHERS:
        return None
    since = tick_state.opened(record, root)
    return Holder(_pipeline(record), str(record.get("tag", "")), None, since,
                  session=str(record.get("session_id") or ""),
                  unsure="" if since == record.get("opened_at") else "it does not say since when")


def survey(root: Path, run: Run, *, person: bool = False, outside: bool = False) -> tuple:
    """(what blocks, what is dead and may be replaced), locks before the record."""
    record = _record_holder(root, run, outside)
    found = _locks(root) + ([record] if record else [])
    blocking = [h for h in found if person or not h.dead]
    return blocking, [h for h in found if h not in blocking]


def describe(holder: Holder) -> str:
    text = f"{holder.skill}, {'tick ' if holder.path is None else ''}{holder.where}, "
    if holder.since:
        stamp = datetime.fromtimestamp(holder.since, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        minutes = max(0, int((time.time() - holder.since) // 60))
        text += f"since {stamp} ({minutes // 60} h {minutes % 60:02d} min)"
    else:
        text += "nobody can say since when"
    text += "".join(f" — {part}" for part in (holder.words, holder.unsure) if part)
    who = [f"{name} {value}" for name, value in
           (("session", holder.session), ("host", holder.host)) if value]
    return text + (f" [{', '.join(who)}]" if who else "")


def _refusal(blocking: list) -> str:
    """Who holds the base, since when, and the way out with its condition."""
    lines = [f"the base is held: {describe(h)}" for h in blocking]
    for skill in dict.fromkeys(h.skill for h in blocking):
        old = all(h.dead for h in blocking if h.skill == skill)
        likely = f" (older than {STALE_AFTER_S // 3600} hours, so most likely it is not)" if old else ""
        lines.append(f"if the run of {skill} is no longer at work{likely}, after the owner's yes: "
                     f"{SELF} clear {skill}")
    return "\n".join(f"locks: {line}" for line in lines)


# --- the gate ----------------------------------------------------------------------


def _create(path: Path, text: str) -> bool:
    """Make the file, or answer False when it is there."""
    try:
        handle = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
    except (FileExistsError, PermissionError):
        # Windows refuses a name that is being removed with the second of the two.
        return False
    with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    return True


def _text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _unlink(path: Path) -> None:
    for attempt in range(20):
        try:
            os.unlink(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:             # Windows, while somebody reads it
            if path.is_dir() or attempt == 19:
                raise
            time.sleep(0.02)


def _left_behind(path: Path) -> bool:
    try:
        return abs(time.time() - os.lstat(path).st_mtime) > GATE_DEAD_S
    except OSError:
        return False


def _drop_dead_gate(path: Path) -> None:
    """Remove a gate its process did not live to remove.

    Two starters may both have seen the dead one, and the slower must not remove the
    gate the faster has made since. So removing is itself exclusive, and the gate is
    looked at again, by its text, once it is.
    """
    seen = _text(path)
    if seen is None or not _left_behind(path):
        return
    takeover = path.with_name(path.name + ".takeover")
    if not _create(takeover, uuid.uuid4().hex):
        if _left_behind(takeover):
            _unlink(takeover)
        return
    try:
        if _text(path) == seen and _left_behind(path):
            _unlink(path)
    finally:
        _unlink(takeover)


@contextlib.contextmanager
def gate(root: Path) -> Iterator:
    """One at a time may look and act. Yields a question: is the gate still ours?"""
    path = root / ".scheduler-state" / "locks.gate"
    mark = f"{uuid.uuid4().hex} {os.getpid()}\n"
    until = time.monotonic() + GATE_WAIT_S
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        while not _create(path, mark):
            _drop_dead_gate(path)
            if time.monotonic() > until:
                raise CouldNot(f"{path.relative_to(root).as_posix()} could not be taken in "
                               f"{GATE_WAIT_S} seconds: another start holds it, or the folder "
                               f"cannot be written")
            time.sleep(0.01)
        try:
            yield lambda: _text(path) == mark
        finally:
            if _text(path) == mark:
                _unlink(path)
    except OSError as exc:
        raise CouldNot(f"{type(exc).__name__}: {exc}")


# --- acting --------------------------------------------------------------------------


def _remove(holder: Holder) -> None:
    if holder.path is None:
        return
    try:
        if holder.path.is_dir() and not holder.path.is_symlink():
            os.rmdir(holder.path)
        else:
            _unlink(holder.path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise CouldNot(f"{holder.where} belongs to no run that is at work, and it cannot be removed "
                       f"({type(exc).__name__}). Remove it by hand; until then no run starts")


def _close_record(root: Path, detail: str) -> None:
    """Close whatever record is open. The caller holds the gate and has looked at it."""
    import tick_state  # noqa: PLC0415
    record = tick_state.read(root)
    if record and record.get("state") != "closed":
        tick_state.write({**record, "state": "closed", "detail": detail,
                          "closed_at": time.time()}, root)


def _replace(root: Path, dead: list, by: str) -> None:
    for holder in dead:
        _remove(holder)
        if holder.path is None:
            _close_record(root, f"its run is gone; replaced by {by}")
        print(f"locks: removed what a dead run left — {describe(holder)}", file=sys.stderr)


def acquire(root: Path, skill: str, under: str = "") -> int:
    run, person = this_run(), skill not in PIPELINES
    parent = UNDER.get(skill) if under else None
    if under and not parent:
        print(f"locks: {skill} runs under no other skill", file=sys.stderr)
        return HELD
    with gate(root) as ours:
        blocking, dead = survey(root, run, person=person, outside=person and not parent)
        if parent:
            # A parent whose skill an older release wrote has a lock without a token.
            theirs = [h for h in blocking if h.path is not None and h.skill == parent
                      and h.token in ("", under) and not h.unsure]
            if not theirs:
                print(f"locks: {parent} does not hold a lock with that token", file=sys.stderr)
                print(_refusal(blocking), file=sys.stderr)
                return HELD
            blocking = [h for h in blocking if h not in theirs]
        if blocking:
            print(_refusal(blocking), file=sys.stderr)
            return HELD
        if not ours():
            raise CouldNot("this process was asleep while another one decided; try again")
        _replace(root, dead, skill)
        name, command = LOCKS[skill]
        if parent and LOCKS[parent][0] == name:
            print(under)                    # one file: the child writes under the parent's lock
            return 0
        token = uuid.uuid4().hex
        path = _base(root) / "_sources" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not _create(path, f"{stamp} — {command}\ntoken: {token}\nsession: {run.session}\n"
                             f"host: {_plain(socket.gethostname(), 60).replace(' ', '-')}\nskill: {skill}\n"):
            lock = read_lock(path, skill, root)
            if lock is None:
                raise CouldNot(f"{path.relative_to(root).as_posix()} cannot be written")
            print(_refusal([lock]), file=sys.stderr)
            return HELD
        print(token)
        return 0


def release(root: Path, skill: str, token: str) -> int:
    path = _base(root) / "_sources" / LOCKS[skill][0]
    with gate(root):
        lock = read_lock(path, "resolve" if skill == "person-add" else skill, root)
        if lock is None:
            print(f"locks: {skill} holds no lock", file=sys.stderr)
            return 0
        if skill == "person-add" and lock.skill == "resolve":
            print("locks: the lock is the resolve session's and stays with it", file=sys.stderr)
            return 0
        if lock.unsure and not lock.words or lock.token and lock.token != token:
            print(f"locks: not released, it does not carry this token — {describe(lock)}", file=sys.stderr)
            return HELD
        _remove(lock)
        print(f"locks: {skill} released the base", file=sys.stderr)
        return 0


def release_run(root: Path, run: Run) -> int:
    """Free the locks of the session that ends here. One that names no session cannot be
    proven its own and grows old instead."""
    session = run.session or str((_own_record(root, run) or {}).get("session_id") or "")
    if not session:
        return 0
    with gate(root):
        for lock in _locks(root):
            if lock.session == session:
                _remove(lock)
                print(f"locks: freed what this run left — {describe(lock)}", file=sys.stderr)
    return 0


def check(root: Path, reader: str = "") -> int:
    person = bool(reader) and reader not in PIPELINES
    blocking, dead = survey(root, this_run(), person=person,
                            outside=person and reader not in IN_A_TICK)
    if blocking:
        print(_refusal(blocking))
        return HELD
    for holder in dead:
        print(f"locks: left by a dead run, the next start replaces it — {describe(holder)}")
    print("locks: the base is free")
    return 0


def sweep(root: Path) -> int:
    with gate(root):
        blocking, dead = survey(root, this_run())
        if blocking:
            print(_refusal(blocking), file=sys.stderr)
            return HELD
        _replace(root, dead, "a check")
    return 0


def clear(root: Path, skill: str) -> int:
    path = _base(root) / "_sources" / LOCKS[skill][0]
    import tick_state  # noqa: PLC0415
    with gate(root):
        lock = read_lock(path, skill, root)
        if lock:
            _remove(lock)
            print(f"locks: removed — {describe(lock)}")
        record = tick_state.read(root)
        if record and record.get("state") != "closed" and _pipeline(record) == skill:
            _close_record(root, "cleared on the owner's word")
            print(f"locks: closed the open record of {record.get('tag')}")
        elif not lock:
            print(f"locks: {skill} holds nothing")
    return 0


def start_tick(root: Path, tag: str) -> int:
    """Open the record of a tick. In a taken base nothing at all is written."""
    import tick_state  # noqa: PLC0415
    run = this_run(tag)
    blocking, _ = survey(root, run)
    if not blocking:
        with gate(root):
            blocking, dead = survey(root, run)
            if not blocking:
                _replace(root, dead, tag.split("/", 1)[-1])
                tick_state.write(tick_state.new_record(tag, run.session or None), root)
                return 0
    _skipped(blocking)
    return HELD


# --- whose turn it is ----------------------------------------------------------------


def _own_record(root: Path, run: Run) -> Optional[dict]:
    """The record of the run that asks, open or closed a moment ago."""
    import tick_state  # noqa: PLC0415
    record = tick_state.read(root)
    if not record or not run.who or run.whose(record) != OWN:
        return None
    if record.get("state") == "closed":
        try:
            if time.time() - float(record.get("closed_at", 0)) > JUST_CLOSED_S:
                return None
        except (TypeError, ValueError):
            return None
    return record


def _of_run(lock: Holder, run: Run, record: Optional[dict]) -> bool:
    """Whether a lock belongs to the run that asks, whose record is `record`. A lock that
    names no session is its own when it was taken after its record was opened."""
    if lock.session:
        return lock.session == run.session
    try:
        # The lock names whole seconds, the record fractions.
        return bool(record) and not lock.unsure \
            and lock.since >= int(float(record["opened_at"]))
    except (KeyError, TypeError, ValueError):
        return False


def other_run(root: Path, run: Run, token: str = "") -> Optional[Holder]:
    """The first of what blocks a start here that proves another run at work, or None.
    With a token, only the lock of that token is the asking run's own."""
    if is_remote():
        return None
    record = _own_record(root, run)
    for holder in survey(root, run)[0]:
        own = holder.path is not None and (
            holder.token == token if token else _of_run(holder, run, record))
        if not own and not holder.unsure:
            return holder
    return None


def run_holds_a_lock(root: Path, run: Run, record: dict) -> bool:
    """Whether a skill of the asking run, whose record this is, is still under way or
    crashed."""
    return any(_of_run(lock, run, record) for lock in _locks(root))


def _skipped(blocking: list) -> None:
    print(_refusal(blocking))
    first = blocking[0]
    print(f"final status: skipped ({first.skill} holds the base: {first.where})")


def closing(root: Path, run: Run) -> int:
    """Whether a run may end here. Its record is read once, first, and written only while
    it is still that one: whoever took its place since keeps theirs."""
    import tick_state  # noqa: PLC0415
    record = _own_record(root, run)
    holder = other_run(root, run)
    if not holder:
        if record and record.get("state") == "closed" \
                and str(record.get("detail", "")).startswith("skipped"):
            # It stepped back for a run that is gone, so its work is still to be delivered.
            tick_state.amend(record, {"state": "open", "detail": ""}, root)
        return 0
    _skipped([holder])
    if record and record.get("state") != "closed":
        try:
            tick_state.amend(record, {
                "state": "closed", "closed_at": time.time(),
                "detail": f"skipped ({holder.skill} holds the base: {holder.where})"}, root)
        except OSError as exc:              # the answer stands: the base is another run's
            print(f"locks: this run could not be marked as skipped ({type(exc).__name__})", file=sys.stderr)
    return ANOTHERS


def taken_at(base: Path, skill: str) -> float:
    """When the lock of `skill` was taken, 0 when nobody can say."""
    lock = read_lock(base / "_sources" / LOCKS[skill][0], skill, base)
    return lock.since if lock else 0.0


def token_problem(base: Path, skill: str, token: Optional[str]) -> str:
    """Why a program may not write under the lock of `skill`, "" when it may. Without a
    token it is enough that the lock is there."""
    path = base / "_sources" / LOCKS[skill][0]
    lock = read_lock(path, skill, base)
    if lock is None:
        return f"{path.relative_to(base).as_posix()} is not held; run under the {skill} lock"
    if token == "":
        return "the token is empty; give the one `locks.py acquire` printed"
    if token is not None and lock.token != token:
        return f"this run lost its lock, it is another run's now: {describe(lock)}"
    return ""


def main(argv: Optional[list] = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("acquire", "release", "clear"):
        sub.add_parser(name).add_argument("skill", choices=sorted(LOCKS))
    sub.choices["acquire"].add_argument("--under", default="", metavar="TOKEN")
    sub.choices["release"].add_argument("--token", required=True)
    sub.add_parser("check").add_argument("--for", dest="reader", default="")
    sub.add_parser("sweep")
    sub.add_parser("start-tick").add_argument("tag")
    sub.add_parser("closing").add_argument("who")
    sub.add_parser("release-run").add_argument("who")
    args = parser.parse_args(argv)
    try:
        if args.command == "acquire":
            return acquire(ROOT, args.skill, args.under)
        if args.command == "release":
            return release(ROOT, args.skill, args.token)
        if args.command == "clear":
            return clear(ROOT, args.skill)
        if args.command == "sweep":
            return sweep(ROOT)
        if args.command == "start-tick":
            return start_tick(ROOT, args.tag)
        if args.command == "closing":
            return closing(ROOT, this_run(args.who))
        if args.command == "release-run":
            return release_run(ROOT, this_run(args.who))
        return check(ROOT, args.reader)
    except Exception as exc:  # noqa: BLE001 — python's own exit 1 would read as "held"
        text = str(exc) if isinstance(exc, CouldNot) else f"{type(exc).__name__}: {exc}"
        print(f"locks: could not go on — {text}", file=sys.stderr)
        return COULD_NOT


if __name__ == "__main__":
    raise SystemExit(main())
