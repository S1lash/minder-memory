#!/usr/bin/env python3
"""The ledger of a routine's mandatory steps: owed before, compared after.

Why this exists. A step that exists only as a sentence in a skill is optional in
practice: a run can leave it out, write a good report, and look like every other
run. So each routine's steps are listed once (`run-steps.json`), what a run owes is
frozen before the work starts, and the proof of each step is read from what the
work left behind (`step_checks.py`) — never from a claim. There is deliberately no
command that marks a step as done.

The ledger lives in `.scheduler-state/steps/<routine>.json`, ignored by git: it
describes this clone's current run and is meaningless anywhere else.

Usage:
  run_steps.py begin <routine> [--token T] [--mode k[=v]]...
                                                   open this run's ledger, freeze `start`
  run_steps.py owe <routine> <phase>               freeze what that phase owes, now
  run_steps.py verify <routine> [--phase P]        what is missing, and what to do about it
  run_steps.py seal <tick> [--session-id S]        the tick's verdict as JSON (telemetry)
  run_steps.py show <routine>                      the ledger

`begin` may be repeated inside one run and changes nothing then. While another run holds
the base (`scripts/lib/locks.py`) it opens none and leaves the one that lies here alone:
it says so on stderr, prints no run id and exits 3 — whoever asked stops there. `--token`
is the token of the lock this run has taken: it has to stand in the lock of <routine>,
else this run has lost it and gets the same answer. The run began when that lock was taken. A skill that takes its lock after
this call gives none. `--mode force` asks for the token only.

`verify`: 0 — complete, or the one repeat is used and the run goes on as incomplete;
1 — something is missing, do it and ask again; 2 — the verification itself broke,
carry on. `seal` always exits 0.

Steps marked `after_gate` can only be proven once the skill's gate has passed (a
manifest written from the results). They form a group with a verdict and a repeat of
its own, asked for by `verify --phase`. `--phase` on any other phase only reports.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[1]
for _entry in (str(SCRIPT_DIR.parent), str(SCRIPT_DIR)):
    if _entry not in sys.path:
        sys.path.insert(0, _entry)

import tick_state  # noqa: E402
from lib import locks, ownership  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

REGISTRY = SCRIPT_DIR / "run-steps.json"
SESSION_ENV = "CLAUDE_CODE_SESSION_ID"
QUESTION_TYPE = "routine-step-skipped"
COUNTS = ("done", "nothing", "degraded")
UNDER_WAY = 3                           # what `begin` returns when another run holds the base
REPEAT_USED = "REPEAT USED — continue and finish; the run is recorded as incomplete"


class Broken(Exception):
    """The verification itself cannot be trusted; says which part broke."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(moment: datetime | None = None) -> str:
    return (moment or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- registry ------------------------------------------------------------------


def load_registry() -> dict:
    try:
        data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Broken(f"registry run-steps.json is unreadable ({type(exc).__name__})")
    if not isinstance(data, dict) or "version" not in data \
            or not all(isinstance(data.get(key), dict) for key in ("ticks", "routines")):
        raise Broken("registry run-steps.json does not have the documented shape")
    return data


def steps_of(registry: dict, routine: str) -> list:
    try:
        return registry["routines"][routine]["steps"]
    except (KeyError, TypeError):
        raise Broken(f"registry has no routine {routine!r}")


def _functions(steps: list):
    """`step_checks`, with every name these steps use known to exist."""
    try:
        import step_checks  # noqa: PLC0415 — its failure is a verdict, not a crash
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        raise Broken(f"step_checks.py cannot be loaded ({type(exc).__name__}: {exc})")
    for step in steps:
        for name in (step["check"], step.get("gate")):
            if name and not callable(getattr(step_checks, name, None)):
                raise Broken(f"registry: step {step['id']} names {name!r}, "
                             f"which step_checks.py does not have")
    return step_checks


# --- ledger --------------------------------------------------------------------


def ledger_path(routine: str) -> Path:
    return ROOT / ".scheduler-state" / "steps" / f"{routine}.json"


def load_ledger(routine: str) -> dict | None:
    """The ledger on disk, None when there is none for this routine."""
    try:
        data = json.loads(ledger_path(routine).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise Broken(f"ledger of {routine} is unreadable ({type(exc).__name__})")
    if not isinstance(data, dict) or not isinstance(data.get("owed"), dict) \
            or not isinstance(data.get("results"), dict):
        raise Broken(f"ledger of {routine} does not have the documented shape")
    if data.get("routine") != routine:
        return None
    data.setdefault("repeats", 0)
    data.setdefault("verdict", None)
    data.setdefault("after_gate", {"verdict": None, "repeats": 0})
    return data


def _session() -> str | None:
    return os.environ.get(SESSION_ENV, "").strip() or None


def _open_tick(registry: dict, routine: str, session: str | None) -> float | None:
    """When the tick running now opened, if this routine is one of its own."""
    record = tick_state.read(ROOT)
    if not record or record.get("state") == "closed" or tick_state.is_gone(record, ROOT, session or ""):
        return None
    pipeline = str(record.get("tag", "")).split("/", 1)[-1]
    return record.get("opened_at") if routine in registry["ticks"].get(pipeline, ()) else None


def _bound(ledger: dict, session: str | None, opened: float | None) -> bool:
    """Whether the ledger is this run's. One session can run several ticks, so where
    both opening times are known they decide; the session only fills the gap."""
    began = ledger.get("tick_opened_at")
    if opened is not None and began is not None:
        return began == opened
    if opened is not None and not _at_or_after(ledger.get("started_at"), opened):
        return False                    # by hand, before this tick
    return bool(session and ledger.get("session_id") == session)


def _at_or_after(stamp, opened: float) -> bool:
    """Whether a ledger's own start is not before the opening of the tick."""
    try:
        began = datetime.strptime(str(stamp), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return began.timestamp() >= int(opened)     # the stamp has whole seconds


def _start(routine: str, token: str | None) -> str:
    """When this run began: with the lock it holds, whose second is also in its batch id.
    Dated by the ledger, a batch would read as older than its own run."""
    held = locks.taken_at(tick_state.base_dir(ROOT), routine) if token else 0
    return _stamp(min(_now(), datetime.fromtimestamp(held, timezone.utc)) if held else None)


def _under_way(registry: dict, routine: str, token: str | None, own: bool) -> str:
    """Who else holds the base, "" when nobody does. `own`: this session has an unfinished
    ledger of the routine here, and gave no token. An older skill opens it first and takes
    its lock after, so a lock of that routine that names no session is then its own."""
    tick = next((name for name, routines in registry["ticks"].items() if routine in routines), "")
    holder = locks.other_run(ROOT, locks.this_run(tick), token or "")
    if not holder or own and holder.path and not holder.session and holder.skill == routine:
        return ""
    return locks.describe(holder)


def _dry(ledger: dict) -> bool:
    return "dry-run" in (ledger.get("mode") or ())


def _command(*words: str) -> str:
    """This script as the skills can call it: they work in the base, not beside it.
    Forward slashes, which Git Bash needs and every other shell takes."""
    script = Path(os.path.relpath(Path(__file__).resolve(), tick_state.base_dir(ROOT)))
    return " ".join(["python3", script.as_posix(), *words])


def _this_runs(registry: dict, routine: str) -> dict | None:
    """The ledger, unless it is known to belong to another run."""
    ledger = load_ledger(routine)
    session = _session()
    opened = _open_tick(registry, routine, session)
    if ledger and (session or opened is not None) and not _bound(ledger, session, opened):
        return None
    if ledger and ledger.get("registry_version") != registry["version"]:
        raise Broken(f"registry is version {registry['version']}, the ledger of {routine} "
                     f"was begun on {ledger.get('registry_version')}")
    return ledger


def open_run(routine: str) -> dict | None:
    """The ledger of the run going on here, for a program that run calls; None when
    there is none or its gate has given its verdict."""
    ledger = _this_runs(load_registry(), routine)
    return ledger if ledger and ledger["verdict"] is None else None


def _groups(steps: list) -> list:
    """(where its verdict is kept, its steps): the gate's group, then the later one."""
    late = [s for s in steps if s.get("after_gate")]
    return [("gate", [s for s in steps if not s.get("after_gate")])] \
        + ([("after_gate", late)] if late else [])


def _holder(ledger: dict, group: str) -> dict:
    return ledger if group == "gate" else ledger["after_gate"]


def _context(ledger: dict) -> SimpleNamespace:
    return SimpleNamespace(root=ROOT, base=tick_state.base_dir(ROOT), ledger=ledger, now=_now())


def _call(function, ctx, step: dict):
    """Run one function of `step_checks`; whatever it does wrong becomes `Broken`.
    Its prints go to stderr: `seal` answers in JSON on stdout."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            return function(ctx, step)
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        raise Broken(f"{step['id']}: {function.__name__} raised {type(exc).__name__}: {exc}")


def _gate(functions, ctx, step: dict) -> tuple:
    return _call(getattr(functions, step["gate"]), ctx, step)


def freeze(ledger: dict, steps: list, phase: str) -> None:
    """Write down what `phase` owes. What is already written stays as it is.

    The gate is asked here too, and its answer kept: a weekly step closes its own
    gate by running, so asked afterwards a half-done one would read as not due.
    """
    steps = [s for s in steps if s["phase"] == phase]
    functions = _functions(steps)
    ctx = _context(ledger)
    for step in steps:
        if step["id"] in ledger["owed"]:
            continue
        entry: dict = {"items": None, "frozen_at": _stamp()}
        if step.get("gate"):
            entry["due"], entry["why"] = _gate(functions, ctx, step)
        owed = getattr(functions, f"{step['check']}_owed", None)
        if owed and entry.get("due", True):
            items = _call(owed, ctx, step)
            entry["items"] = None if items is None else list(items)
        ledger["owed"][step["id"]] = entry


# --- evaluation ------------------------------------------------------------------


def _found_no_work(ledger: dict, steps: list) -> bool:
    """The run's first phase looked and there was nothing to take: it ends early, and
    owes nothing after that. An empty list further on says nothing about the rest."""
    frozen = [ledger["owed"].get(s["id"]) for s in steps if s["phase"] == steps[0]["phase"]]
    lists = [entry.get("items") for entry in frozen if entry and entry.get("due", True)]
    return all(frozen) and bool(lists) and all(items == [] for items in lists)


def _judge(ledger: dict, steps: list, step: dict, functions, ctx) -> tuple:
    """(result, why it does not count or "") for one step."""
    owed = ledger["owed"].get(step["id"])
    if owed and "due" in owed:
        due, why = owed["due"], owed.get("why", "")
    elif step.get("gate"):
        due, why = _gate(functions, ctx, step)
    else:
        due, why = True, ""
    if not due:
        return {"status": "not-applicable", "items": {}, "detail": why}, ""
    if owed is None:
        phase = step["phase"]
        if _found_no_work(ledger, steps):
            return {"status": "nothing", "items": {}, "detail": "nothing to work on"}, ""
        if not step.get("after_gate"):
            return None, (f"phase {phase!r} was never started: its list is not frozen "
                          f"({_command('owe', ledger['routine'], phase)})")

    result = _call(getattr(functions, step["check"]), ctx, step)
    if result is None:
        return None, "no result in this run"
    if not isinstance(result, dict) or "status" not in result:
        raise Broken(f"{step['id']}: {step['check']} gave no readable answer")
    result = {"status": result["status"], "items": result.get("items") or {},
              "detail": result.get("detail") or ""}

    open_items = []
    for item in (owed or {}).get("items") or ():
        answer = result["items"].get(item)
        answer = answer if isinstance(answer, dict) else {"detail": "no result"}
        if answer.get("status") not in COUNTS:
            open_items.append(f"{item}: {answer.get('detail') or answer.get('status')}")
        elif answer["status"] == "degraded" and result["status"] == "done":
            result["status"] = "degraded"
    status, detail = result["status"], result["detail"]
    if status in COUNTS:
        return result, "; ".join(open_items)
    if status == "failed":
        return result, "; ".join(filter(None, [detail, *open_items])) or "failed"
    if status == "not-applicable":
        return result, "recorded as not applicable, but no gate and no mode says so"
    return result, f"unknown status {status!r}"


def evaluate(ledger: dict, steps: list, group: list) -> SimpleNamespace:
    """Every step of `group` against the ledger and the disk; results are kept in it."""
    functions, ctx = _functions(group), _context(ledger)
    out = SimpleNamespace(missing=[], degraded=[], errors=[])
    for step in group:
        try:
            result, why = _judge(ledger, steps, step, functions, ctx)
        except Broken as exc:
            out.errors.append(str(exc))
            continue
        if why:
            out.missing.append((step, why))
        elif result["status"] == "degraded":
            out.degraded.append((step, result["detail"]))
        kept = ledger["results"].get(step["id"])
        # A closed gate says nothing against what a program did record.
        if result and result != {k: (kept or {}).get(k) for k in result} \
                and not (kept and result["status"] == "not-applicable"):
            ledger["results"][step["id"]] = {**result, "at": _stamp()}
    return out


def _verdict(found: SimpleNamespace, by: str) -> dict:
    return {"complete": not found.missing and not found.errors,
            "missing": [step["id"] for step, _ in found.missing],
            "degraded": [step["id"] for step, _ in found.degraded],
            "reason": "; ".join(found.errors), "by": by, "at": _stamp()}


# --- the standing question ----------------------------------------------------------


def is_dry_run(routine: str, session: str | None) -> bool:
    """Whether the run being closed is a dry one, by its own ledger. An unreadable
    ledger is not proof of that."""
    record = tick_state.read(ROOT) or {}
    opened = None if record.get("state") == "closed" else record.get("opened_at")
    try:
        ledger = load_ledger(routine)
    except Broken:
        return False
    return ledger is not None and _dry(ledger) and _bound(ledger, session, opened)


def raise_question(routine: str, missing: list, reason: str = "") -> bool:
    """Add or refresh the one open question about this routine. Never raises: a
    question that could not be written must not cost the run its delivery. Not for a
    dry run, which writes nothing: the callers see to that."""
    try:
        try:
            titles = {s["id"]: s["title"] for s in steps_of(load_registry(), routine)}
        except Broken:
            titles = {}
        base = tick_state.base_dir(ROOT)
        scripts = str(base / "_system" / "scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        import standing_items  # noqa: PLC0415
        what = [f"- `{sid}` {titles.get(sid, '')}".rstrip() for sid in missing]
        if reason:
            what.append(f"- the verification itself did not work: {reason}")
        body = "\n".join([
            f"**Source:** the step ledger of `{routine}`",
            "**Suggested action:** fix-process",
            "**Confidence tier:** surfaced",
            "",
            f"**Context:** The latest run of `{routine}` ended without proof of every mandatory "
            "step. What it did do was delivered, and the run is recorded as partial. "
            "Not proven:",
            "",
            *what,
            "",
            "**To resolve:** nothing by hand if the next run is complete — the nightly lint then "
            "archives this question. If it stays, the named step is what to look at.",
        ])
        with contextlib.redirect_stdout(sys.stderr):
            standing_items.upsert(base, QUESTION_TYPE, routine, body, _now().strftime("%Y-%m-%d"))
        return True
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        print(f"run_steps: question about {routine} not written "
              f"({type(exc).__name__}: {exc})", file=sys.stderr)
        return False


# --- commands --------------------------------------------------------------------


def cmd_begin(routine: str, modes: list, token: str | None = None) -> int:
    registry = load_registry()
    steps = steps_of(registry, routine)
    session = _session()
    opened = _open_tick(registry, routine, session)
    try:
        ledger = load_ledger(routine)
    except Broken as exc:
        print(f"run_steps: {exc}; starting a new one", file=sys.stderr)
        ledger = None
    unfinished = bool(ledger) and any(
        _holder(ledger, group)["verdict"] is None for group, _ in _groups(steps))
    # By hand no tick tells runs apart; a dry run must not lend its ledger to a real one.
    same_run = ledger and _bound(ledger, session, opened) \
        and ledger.get("tick_opened_at") == opened \
        and (opened is not None or ledger.get("mode") == modes) \
        and ("force" not in modes or "force" in ledger.get("mode", ())) \
        and not (session and ledger.get("session_id") and ledger["session_id"] != session) \
        and unfinished
    rival = "" if "force" in modes else \
        _under_way(registry, routine, token, bool(same_run) and token is None)
    stop = f"another run is under way: {rival}" if rival else \
        locks.token_problem(tick_state.base_dir(ROOT), routine, token) if token is not None else ""
    if stop:
        print(f"run_steps: {stop}. No ledger is opened here, and one "
              f"that lies here is left alone. Stop: nothing of this start may be done or "
              f"verified", file=sys.stderr)
        return UNDER_WAY
    if not same_run:
        ledger = {
            "routine": routine,
            "run_id": f"{routine}-{_now().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:4]}",
            "registry_version": registry["version"], "started_at": _start(routine, token),
            "session_id": session, "tick_opened_at": opened, "mode": modes, "repeats": 0,
            "owed": {}, "results": {}, "verdict": None,
            "after_gate": {"verdict": None, "repeats": 0},
        }
    # Kept before the lists are frozen: a list that cannot be made leaves its phase
    # visibly unfrozen, not the run without a ledger.
    tick_state.write_json(ledger_path(routine), ledger)
    print(ledger["run_id"])
    return _freeze_and_keep(ledger, steps, "start")


def _freeze_and_keep(ledger: dict, steps: list, phase: str) -> int:
    try:
        freeze(ledger, steps, phase)
    finally:
        tick_state.write_json(ledger_path(ledger["routine"]), ledger)
    return 0


def cmd_owe(routine: str, phase: str) -> int:
    registry = load_registry()
    steps = steps_of(registry, routine)
    if phase not in {s["phase"] for s in steps}:
        raise Broken(f"registry: {routine} has no phase {phase!r}")
    ledger = _this_runs(registry, routine)
    if ledger is None:
        raise Broken(f"no ledger of this run: {_command('begin', routine)}")
    return _freeze_and_keep(ledger, steps, phase)


def cmd_verify(routine: str, phase: str | None) -> int:
    registry = load_registry()
    steps = steps_of(registry, routine)
    if phase and phase not in {s["phase"] for s in steps}:
        raise Broken(f"registry: {routine} has no phase {phase!r}")
    ledger = _this_runs(registry, routine)
    if ledger is None:
        print("MISSING begin The ledger of this run — none was opened")
        print(f"  do: {_command('begin', routine)}")
        return 1

    late = {s["phase"] for s in steps if s.get("after_gate")}
    if phase and phase not in late:
        found = evaluate(ledger, steps, [s for s in steps if s["phase"] == phase])
        _print_found(found)
        return 2 if found.errors else 1 if found.missing else 0

    name = "after_gate" if phase else "gate"
    holder = _holder(ledger, name)
    if holder["verdict"] is not None:
        verdict = holder["verdict"]
        print(f"run_steps: {routine} already has its verdict — "
              + ("complete" if verdict["complete"] else
                 "incomplete: " + ", ".join(verdict["missing"] or [verdict["reason"]])))
        if not verdict["complete"]:
            print(REPEAT_USED)
        return 0
    found = evaluate(ledger, steps, dict(_groups(steps))[name])
    _print_found(found)
    code = 0
    if found.errors:
        code = 2
    elif found.missing:
        holder["repeats"] += 1
        code = 1 if holder["repeats"] < 2 else 0
    if code == 0:
        holder["verdict"] = _verdict(found, "gate")
    tick_state.write_json(ledger_path(routine), ledger)
    if code == 0 and found.missing:
        if not _dry(ledger):
            raise_question(routine, _all_missing(ledger))
        print(REPEAT_USED)
    elif code == 0:
        print(f"run_steps: {routine} — every step has its proof")
    return code


def _all_missing(ledger: dict) -> list:
    return [sid for holder in (ledger, ledger["after_gate"])
            for sid in (holder["verdict"] or {}).get("missing", ())]


def _where(do: str) -> str:
    """The step's pointer (`../<path> → <heading>`, read from the base), its path as this
    clone has it."""
    path, arrow, heading = do.partition(" → ")
    if not path.startswith("../"):
        return do
    return "../" + ownership.resolve(ROOT, path[len("../"):]) + arrow + heading


def _print_found(found: SimpleNamespace) -> None:
    for step, why in found.missing:
        print(f"MISSING {step['id']} {step['title']} — {' '.join(why.split())}")
        print(f"  do: {_where(step['do'])}")
    for step, detail in found.degraded:
        print(f"DEGRADED {step['id']} {step['title']} — {' '.join(detail.split())}")
    for error in found.errors:
        print(f"run_steps: the verification broke — {error}", file=sys.stderr)


def seal(tick: str, session: str | None) -> dict:
    """The verdict of a whole tick. What a gate decided stands; what no gate decided
    is judged now, once, from what the run left behind.

    `ask` names the routines whose question nobody has raised yet.
    """
    out: dict = {"complete": True, "missing": [], "degraded": [], "reason": "", "ask": []}
    reasons = []
    try:
        registry = load_registry()
        routines = registry["ticks"].get(tick)
        if not routines:
            raise Broken(f"registry has no tick {tick!r}")
    except Broken as exc:
        return {**out, "complete": False, "reason": str(exc), "ask": [tick]}
    record = tick_state.read(ROOT) or {}
    opened = record.get("opened_at") if locks.this_run(tick, session or "").whose(record) == locks.OWN else None
    for routine in routines:
        try:
            verdicts = _seal_routine(registry, routine, session, opened)
        except Exception as exc:  # noqa: BLE001 — a verdict, whatever happened
            text = str(exc) if isinstance(exc, Broken) else f"{type(exc).__name__}: {exc}"
            verdicts = [{"missing": [], "degraded": [], "by": "seal", "reason": text}]
        for verdict in verdicts:
            out["missing"] += [f"{routine}/{sid}" for sid in verdict["missing"]]
            out["degraded"] += [f"{routine}/{sid}" for sid in verdict["degraded"]]
            if verdict["reason"]:
                reasons.append(f"{routine}: {verdict['reason']}")
            if verdict["by"] == "seal" and (verdict["missing"] or verdict["reason"]) \
                    and routine not in out["ask"]:
                out["ask"].append(routine)
    out["reason"] = "; ".join(reasons)
    out["complete"] = not out["missing"] and not reasons
    return out


def _seal_routine(registry: dict, routine: str, session: str | None,
                  opened: float | None) -> list:
    steps = steps_of(registry, routine)
    ledger = load_ledger(routine)
    if ledger is None or not _bound(ledger, session, opened):
        return [{"missing": ["begin"], "degraded": [], "by": "seal", "reason": ""}]
    if ledger.get("registry_version") != registry["version"]:
        raise Broken(f"registry is version {registry['version']}, the ledger was begun on "
                     f"{ledger.get('registry_version')}")
    verdicts = []
    for name, group in _groups(steps):
        holder = _holder(ledger, name)
        if holder["verdict"] is None:
            holder["verdict"] = _verdict(evaluate(ledger, steps, group), "seal")
            tick_state.write_json(ledger_path(routine), ledger)
        verdicts.append(holder["verdict"])
    return verdicts


def cmd_show(routine: str) -> int:
    ledger = load_ledger(routine)
    if ledger is None:
        print(f"run_steps: {routine} has no ledger")
        return 1
    print(json.dumps(ledger, ensure_ascii=False, indent=1))
    return 0


def main(argv: list | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("begin", "owe", "verify", "show"):
        sub.add_parser(name).add_argument("routine")
    sub.choices["begin"].add_argument("--mode", action="append", default=[])
    sub.choices["begin"].add_argument("--token")
    sub.choices["owe"].add_argument("phase")
    sub.choices["verify"].add_argument("--phase")
    sealing = sub.add_parser("seal")
    sealing.add_argument("tick", nargs="?", default="unknown")
    sealing.add_argument("--session-id", default=None)
    args = parser.parse_args(argv)

    if args.command == "seal":
        session = _session() if args.session_id is None else args.session_id.strip() or None
        try:
            verdict = seal(args.tick, session)
        except Exception as exc:  # noqa: BLE001 — the close must always get an answer
            verdict = {"complete": False, "missing": [], "degraded": [],
                       "reason": f"{type(exc).__name__}: {exc}", "ask": [args.tick]}
        print(json.dumps(verdict, ensure_ascii=False))
        return 0
    try:
        if args.command == "begin":
            return cmd_begin(args.routine, args.mode, args.token)
        if args.command == "owe":
            return cmd_owe(args.routine, args.phase)
        if args.command == "verify":
            return cmd_verify(args.routine, args.phase)
        return cmd_show(args.routine)
    except Exception as exc:  # noqa: BLE001 — exit 2 is "the tool broke", said in one line
        text = str(exc) if isinstance(exc, Broken) else f"{type(exc).__name__}: {exc}"
        print(f"run_steps: {text}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
