#!/usr/bin/env python3
"""The mechanical checks of /minder:mem:lint: the program looks, the model judges.

    run [--fix] [--only A.1,D.1] [--mode scope=fast]… [--json]
                        look at the base; every check leaves a result
    judge --file F      take the answers to the questions `run` asked:
                        [{"id", "verdict", "evidence"}, …]
    publish             turn what was found into questions of the queue
    show <class|check>  the full list behind one class, or one check's questions
    manifest-stats      scans_executed / scans_deferred for the lint manifest

`run` works anywhere and then only prints. The others need the run that
`run_steps.py begin lint` opened: what was found belongs to it and to no other
run. A check with an unanswered question is `failed`, never `done`.

The checks: lint_scans_notes (the notes), lint_scans_state (logs, threads,
queue, registries), lint_scans_rules (the constitution), lint_scans_helpers
(programs of their own, git).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import lint_scans_helpers as helpers
import lint_scans_notes as notes
import lint_scans_publish as publishing
import lint_scans_rules as rules
import lint_scans_state as state_checks
from _common import configure_std_streams, repo_root
from lint_scans_base import Base, digest, one_line, repo_of, utc_now
from lint_scans_run import LOOKED, PEOPLE_SCANS, SCANS, Run, scan_order, settled

CORE = {
    "A.1": notes.links, "A.2": notes.frontmatter, "A.3": notes.repeated_questions, "A.4": notes.repeated_threads,
    "A.5": notes.orphan_files, "A.6": state_checks.index_heartbeat, "A.6.2": state_checks.hub_index,
    "A.12": state_checks.unintegrated_batches, "A.14": state_checks.dead_selectors,
    "B.1": state_checks.stale_threads, "B.2": state_checks.homeless_threads, "B.3": state_checks.old_questions,
    "D.1": notes.duplicates, "D.2": notes.trails, "D.3": notes.orphan_notes, "D.4": notes.stale_hubs,
    "E.1": state_checks.focus, "F.1": rules.unreviewed, "F.2": rules.drift, "F.3": rules.candidate_batch,
    "F.4": rules.month, "F.5": rules.merges, "F.6": rules.core_size, "F.7": rules.long_trails,
    "G.1": notes.archive_notes, "G.2": state_checks.registry_reasons, "G.3": state_checks.stale_tasks,
    "G.4": state_checks.queue_reasons, "G.5": state_checks.paused_lenses,
}
# With --fix these write into the base, so they go one after another, before the
# helpers that only read it.
WRITERS = {"A.10a": helpers.split_names, "A.10": helpers.portable_names, "A.7": helpers.concepts,
           "A.11": helpers.content_markup, "C.1": helpers.people_consistency, "A.16": helpers.backfill}
READERS = {"A.6.1": helpers.tasks, "A.6.3": helpers.calendar, "A.8": helpers.identities, "A.9": helpers.hub_schema,
           "A.13": helpers.ticks, "A.15": helpers.reverted, "C.2": helpers.people_step, "F.8": helpers.axes,
           "H.1": helpers.manifests}
WORKERS = 6

VERDICTS = {"D.1": ("same", "different", "unknown"), "B.1": ("stale", "active", "unknown")}
_OTHER_VERDICTS = ("raise", "clear", "unknown")

NO_LEDGER = ("lint_scans: no lint run is open, so there is nothing to answer to. Open one with "
             "`python3 {steps} begin lint`, then `lint_scans.py run`.")


class Refused(Exception):
    """The command cannot be carried out as given; nothing was written."""


# --- the ledger and what the run keeps beside it -----------------------------------------


def _write_json(path: Path, data: dict) -> None:
    """Write-then-rename: the gate must never read half a ledger."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.stem}.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    os.replace(tmp, path)


class Ledger:
    """The open lint run: `.scheduler-state/steps/lint.json` and its findings."""

    def __init__(self, root: Path):
        self.path = (repo_of(root) or root.parent) / ".scheduler-state/steps/lint.json"
        self.data: dict = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if isinstance(data, dict) and re.fullmatch(r"[\w.-]+", str(data.get("run_id") or "")) \
                and isinstance(data.get("results"), dict):
            self.data = data

    def __bool__(self) -> bool:
        return bool(self.data)

    @property
    def modes(self) -> set:
        return {str(m) for m in self.data.get("mode") or []}

    @property
    def _home(self) -> Path:
        return self.path.parent / "lint" / self.data["run_id"] / "scans.json"

    def state(self) -> dict:
        """What this run has found and been told so far."""
        empty = {"results": {}, "findings": [], "questions": [], "repairs": [], "answers": {}, "marks": {},
                 "over": []}
        try:
            kept = json.loads(self._home.read_text(encoding="utf-8")) if self else {}
        except FileNotFoundError:
            kept = {}
        except (OSError, ValueError) as exc:
            raise Refused(f"lint_scans: what this run found cannot be read ({type(exc).__name__}): {self._home}. "
                          "Run the checks again after removing it.")
        return {**empty, **kept, "started": str(self.data.get("started_at") or "")}

    def save(self, state: dict, scans) -> None:
        """Findings first, results second: a result whose findings were lost would
        let the run pass with nothing to publish."""
        _write_json(self._home, {**state, "run_id": self.data["run_id"]})
        at = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
        # Read again: the gate may have frozen a phase while the checks ran.
        fresh = Ledger.__new__(Ledger)
        fresh.path = self.path
        fresh.data = json.loads(self.path.read_text(encoding="utf-8"))
        if fresh.data.get("run_id") != self.data["run_id"]:
            raise Refused("lint_scans: another lint run was opened meanwhile; its ledger is left alone.")
        for scan in scans:
            result = {k: v for k, v in state["results"][scan].items() if k not in ("note", "then")}
            fresh.data["results"][scan] = {**result, "at": at}
        _write_json(self.path, fresh.data)
        self.data = fresh.data


# --- run --------------------------------------------------------------------------------------


def _look(run: Run, scan: str, check) -> Run:
    """One check in a run of its own: one that breaks takes nothing with it."""
    own = run.branch()
    try:
        check(own)
    except helpers.HelperFailed as exc:
        own.fail(scan, str(exc))
    except Exception as exc:  # noqa: BLE001 — a broken check is a result, not the end of the run
        own.fail(scan, one_line(f"the check broke: {type(exc).__name__}: {exc}", 300))
    return own


def look(base: Base, asked: list, *, fix: bool, modes, prior: dict) -> Run:
    run = Run(base, fix=fix, modes=modes, prior=prior)
    due = []
    for scan in asked:
        if "people-backfill" in run.modes and scan not in PEOPLE_SCANS:
            run.close_gate(scan, "a people backfill looks at people only")
        else:
            due.append(scan)
    core = [(scan, CORE[scan]) for scan in due if scan in CORE]
    writers = [(scan, check) for scan, check in WRITERS.items() if scan in due]
    readers = [(scan, check) for scan, check in READERS.items() if scan in due]
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        if run.fix:
            for scan, check in core + writers:
                run.take(_look(run, scan, check))
            waiting = [pool.submit(_look, run, *each) for each in readers]
        else:
            waiting = [pool.submit(_look, run, *each) for each in readers + writers]
            for scan, check in core:
                run.take(_look(run, scan, check))
        for each in waiting:
            run.take(each.result())
    return run


def _scans_asked(text: str | None) -> list:
    if not text:
        return list(SCANS)
    asked = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [scan for scan in asked if scan not in SCANS]
    if unknown or not asked:
        raise Refused(f"lint_scans: no such check: {', '.join(unknown) or text}. There are: {', '.join(SCANS)}")
    return sorted(set(asked), key=scan_order)


def cmd_run(args) -> int:
    root = Path(args.root)
    asked, ledger = _scans_asked(args.only), Ledger(root)
    state = ledger.state()
    run = look(Base(root), asked, fix=args.fix, modes={*args.mode, *ledger.modes}, prior=state)

    def in_order(kept: list, new: list) -> list:
        return sorted([x for x in kept if x["scan"] not in asked] + new, key=lambda x: scan_order(x["scan"]))

    mine = {"results": run.results, "findings": in_order([], run.findings), "questions": in_order([], run.questions),
            "repairs": in_order([], run.repairs)}
    if ledger:
        done = {r["id"] for r in run.repairs}
        # What an earlier run answered is read from the journal each time a check looks.
        told = {k: a for k, a in state["answers"].items() if not (a.get("carried") and a["question"]["scan"] in asked)}
        state.update(results={**state["results"], **run.results}, marks=run.marks,
                     answers={**run.carried, **told}, over=in_order(state["over"], run.over),
                     findings=in_order(state["findings"], run.findings),
                     questions=in_order(state["questions"], run.questions),
                     repairs=[r for r in state["repairs"] if r["id"] not in done] + run.repairs)
        ledger.save(state, asked)
    if args.json:
        print(json.dumps(mine, ensure_ascii=False, indent=1))
    else:
        _print_run(mine)
    return 0


def _print_run(said: dict) -> None:
    for scan in sorted(said["results"], key=scan_order):
        result = said["results"][scan]
        print(f"{scan:<6} {result['status']:<15} {result['detail']}".rstrip())
    groups: dict = {}
    for finding in said["findings"]:
        groups.setdefault((finding["scan"], finding["class"]), []).append(publishing.told(finding))
    for question in said["questions"]:
        groups.setdefault((question["scan"], "questions"), []).append(_question_line(question))
    for repair in said["repairs"]:
        groups.setdefault((repair["scan"], "repaired"), []).append(f"- {repair['id']} — {repair['detail']}")
    for (scan, cls), lines in groups.items():
        print(f"\n{scan} {cls}: {len(lines)}")
        print("\n".join(lines[:publishing.LISTED]))
        if len(lines) > publishing.LISTED:
            shown = scan if cls in ("questions", "repaired") else cls
            print(f"… and {len(lines) - publishing.LISTED} more: lint_scans.py show {shown}")


def _question_line(question: dict) -> str:
    return f"- {question['id']} — {question['ask']} [{', '.join(question['refs'])}]"


# --- judge -------------------------------------------------------------------------------------


def _checked(answers, known: dict) -> list:
    """The answers, all of them good; one bad answer refuses the file, so a half
    of it can never pass for the whole."""
    if not isinstance(answers, list):
        raise Refused('lint_scans: the file holds a list of {"id", "verdict", "evidence"}')
    wrong, seen = [], set()
    for n, answer in enumerate(answers, 1):
        if not isinstance(answer, dict):
            wrong.append(f"answer {n}: not an object")
            continue
        name = str(answer.get("id"))
        if name not in known:
            wrong.append(f"{name}: no such question in this run")
            continue
        allowed = VERDICTS.get(known[name]["scan"], _OTHER_VERDICTS)
        if name in seen:
            wrong.append(f"{name}: answered twice")
        elif answer.get("verdict") not in allowed:
            wrong.append(f"{name}: the verdict is one of {' | '.join(allowed)}")
        elif not isinstance(answer.get("evidence"), str) or not re.search(r"\w", answer["evidence"]):
            wrong.append(f"{name}: no evidence, one sentence is needed")
        seen.add(name)
    if wrong:
        raise Refused("lint_scans: nothing was recorded.\n" + "\n".join(f"  {w}" for w in wrong))
    return answers


def _rows(base: Base, taken: list) -> list:
    """The answers a later run has to know, each with the state of what it was given
    on. A note is read now, not when it was asked about: a repair of this very run
    may have come in between, and the answer is about the note as it was read."""
    rows = []
    for each in taken:
        question = each["question"]
        about = question["about"]
        if about.get("state"):
            state = digest(*(base.text(rel) for rel in about["paths"])) if about.get("paths") else about["state"]
            rows.append({"scan": question["scan"], "subject": question["id"].partition(":")[2], "hash": state,
                         "verdict": each["verdict"], "evidence": each["evidence"]})
    return rows


def cmd_judge(args) -> int:
    root = Path(args.root)
    ledger = _open_ledger(root)
    state = ledger.state()
    try:
        given = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise Refused(f"lint_scans: {args.file} cannot be read as JSON ({type(exc).__name__})")
    known = {name: a["question"] for name, a in state["answers"].items()}
    known.update((q["id"], q) for q in state["questions"])
    answers = _checked(given, known)
    taken = [{"question": known[a["id"]], "verdict": a["verdict"], "evidence": a["evidence"].strip()} for a in answers]
    if "dry-run" not in ledger.modes:
        base = Base(root, notes=False)
        base.remember(_rows(base, taken))
    state["answers"].update((t["question"]["id"], t) for t in taken)
    state["questions"] = [q for q in state["questions"] if q["id"] not in state["answers"]]
    touched = sorted({t["question"]["scan"] for t in taken}, key=scan_order)
    for scan in touched:
        waiting = sum(q["scan"] == scan for q in state["questions"])
        state["results"][scan] = settled(state["results"][scan], waiting)
    ledger.save(state, touched)
    for scan in touched:
        result = state["results"][scan]
        print(f"{scan:<6} {result['status']:<15} {result['detail']}".rstrip())
    return 0


# --- publish, show, manifest-stats -----------------------------------------------------------------


def _open_ledger(root: Path) -> Ledger:
    ledger = Ledger(root)
    if not ledger:
        steps = (repo_of(root) or root.resolve().parent) / "scripts/scheduler/run_steps.py"
        # The skills work inside the base, so that is where the advice has to run.
        raise Refused(NO_LEDGER.format(steps=Path(os.path.relpath(steps, root.resolve())).as_posix()))
    return ledger


def cmd_publish(args) -> int:
    root = Path(args.root)
    ledger = _open_ledger(root)
    state = ledger.state()
    if "dry-run" in ledger.modes:
        print("a dry run: the queue is left as it is")
    else:
        print("\n".join(publishing.publish(Base(root, notes=False), state)) or "the queue is already up to date")
        ledger.save({**state, "published": publishing.shown_state(state)}, ())
    left = publishing.left_to_the_skill(state)
    if left:
        print("\nleft to the skill's own routing:")
        for (scan, cls), count in sorted(left.items(), key=lambda e: (scan_order(e[0][0]), e[0][1])):
            print(f"  {scan} {cls}: {count}")
    return 0


def cmd_show(args) -> int:
    state = _open_ledger(Path(args.root)).state()
    name = args.what
    if name in SCANS:
        lines = [_question_line(q) for q in state["questions"] if q["scan"] == name] \
            + [publishing.told(f) for f in state["findings"] if f["scan"] == name] \
            + [f"- repaired {r['id']} — {r['detail']}" for r in state["repairs"] if r["scan"] == name]
        looked = name in state["results"]
    else:
        lines = [publishing.told(m) for m in publishing.members(state, name)]
        scans = publishing.AGGREGATES.get(name, ((),))[0]
        looked = bool(lines) or any(state["results"].get(s, {}).get("status") in LOOKED for s in scans)
    if not looked:
        print(f"lint_scans: this run has not looked for {name}")
        return 1
    print("\n".join(lines) or f"{name}: nothing in this run")
    return 0


def cmd_manifest_stats(args) -> int:
    """From the ledger alone: what ran is what left a result in this run."""
    data = _open_ledger(Path(args.root)).data
    results, owed = data["results"], data.get("owed") or {}
    scans = {s for s in {*SCANS, *results, *owed} if re.fullmatch(r"[A-H]\.\d+[a-z]?(?:\.\d+)*", s)}
    executed, reasons = [], {}
    for scan in sorted(scans, key=scan_order):
        result = results.get(scan) if isinstance(results.get(scan), dict) else {}
        if result.get("status") in LOOKED:
            executed.append(scan)
            continue
        why = result.get("detail") or (owed.get(scan) or {}).get("why") or "no reason recorded"
        reasons[scan] = f"{result['status']}: {why}" if result else (owed.get(scan) or {}).get("why") \
            or "no result in this run"
    print(json.dumps({"scans_executed": executed, "scans_deferred": list(reasons), "scans_deferred_reasons": reasons},
                     ensure_ascii=False, indent=1))
    return 0


def main(argv: list | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {}
    for name, action in (("run", cmd_run), ("judge", cmd_judge), ("publish", cmd_publish), ("show", cmd_show),
                         ("manifest-stats", cmd_manifest_stats)):
        commands[name] = sub.add_parser(name)
        commands[name].set_defaults(action=action)
        commands[name].add_argument("--root", default=None, help="the base; found by itself when left out")
    commands["run"].add_argument("--fix", action="store_true", help="make the repairs that need no judgement")
    commands["run"].add_argument("--only", metavar="IDS", help="checks, separated by commas")
    commands["run"].add_argument("--mode", action="append", default=[], metavar="K[=V]")
    commands["run"].add_argument("--json", action="store_true")
    commands["judge"].add_argument("--file", required=True)
    commands["show"].add_argument("what", metavar="class|check")
    args = parser.parse_args(argv)
    args.root = args.root or str(repo_root())
    try:
        return args.action(args)
    except Refused as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
