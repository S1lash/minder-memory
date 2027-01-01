#!/usr/bin/env python3
"""Two questions of /minder:mem:maintain: the program lists, the model judges.

    run [--only threads|patterns] [--json]
                        which open threads may be closing, and which decisions of the
                        last thirty days nobody has compared yet
    judge --file F      take the answers: [{"id", "verdict", "evidence"}, …]

Threads (Step 5). A thread is worth a question to the owner when two of four signals
speak for closing it:

    tasks       every related task is done, cancelled or stale
    closure     a record or note of the batch says it is closed
    staleness   open for more than four weeks, and nobody of it in the batch
    hub         the conclusions of its hub already hold the answer

The program settles the first and the third. The other two need a reader. Closure can
be read only where the batch touches the thread: one of its notes names the thread, or
names one of its people and links its hub. A thread is offered when the signals that
fired and those a reader may still find make two. A thread without the field a signal
reads leaves that signal out. A related task that is nowhere in TASKS.md counts as open
and is reported.

Decisions (Step 7.5). A knowledge note with `decision` among its `types:`, created in
the last thirty days, is one question: is its rationale shared with another of them?
All of them are listed beside the questions, for a pattern shows when its second member
arrives.

What was answered is remembered in `maintain-judgements.jsonl` with a hash of what was
judged and, for a thread, the signals it was answered on. It is asked again only when
that text has changed or a signal fires that no answer was given on; one that goes out
asks nothing. A touched thread is asked about
always. Of the rest a run takes a portion, because a list nobody can work through is a
list nobody works through.

`run` changes no file of the base. Within a run opened by `run_steps.py begin maintain`
it remembers what it asked, offers the same list however often it is called, and `judge`
takes answers to nothing else; without one it only prints. In a dry run the answers are
not remembered. One bad answer refuses the whole file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

from _common import configure_std_streams, read_frontmatter, repo_root
from lint_scans_base import (
    HUBS_DIR, KNOWLEDGE, STATE, TASKS_REL, Base, batch_moment, batches_of, code_free_lines, day_in_id,
    day_of, kind_of, link_target, maintain_entries, norm, repo_of, utc_now, waiting_batches,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "scheduler"))

from tick_state import write_json  # noqa: E402

STALE_AFTER = timedelta(weeks=4)
DECISION_DAYS = 30
SIGNALS_NEEDED = 2
PORTION = 25
PRIVATE = ("hash", "signals", "touched")   # of a question: for the memory, not for the reader
MEMORY_REL = STATE + "maintain-judgements.jsonl"
KNOWLEDGE_FOLDERS = ("1_projects", "2_areas", "3_resources", "4_archive")

THREADS, PATTERNS = "threads", "patterns"
VERDICTS = {THREADS: ("raise", "clear", "unknown"),
            PATTERNS: ("grouped", "alone", "covered", "unknown")}

_TASK_LINE_RE = re.compile(r"^\s*[-*]\s+\[(.)\]")
_TASK_ID_RE = re.compile(r"\^([\w-]+)")
_TASK_NAME_RE = re.compile(r"[\w-]*\w")
_LINK_RE = re.compile(r"\[\[([^\[\]\n]+)\]\]")
_FM_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---", re.S)
_NAME_RE = re.compile(r"[\w.-]*\w")
_OVER_RE = re.compile(r"[(*]\s*(?:cancell?ed|stale)\b", re.I)   # a mark on the task, not its words
CONCLUSIONS = "Ключевые выводы"
_OVER_SECTIONS = ("done", "stale", "cancelled")


class Refused(Exception):
    """The command cannot be carried out as given; nothing was written."""


# --- what the batches brought, and what was judged before --------------------------------------


def _material(root: Path, batches) -> list:
    """Files of the records and notes the batches made, by their reports."""
    names: set = set()
    for batch in batches:
        folder = root / STATE / "batches"
        report = folder / f"{batch}-process.md"
        if report.is_file():
            text = report.read_text(encoding="utf-8", errors="replace")
            for title in ("Records Created", "Knowledge Notes Created"):
                names |= {norm(link_target(n)) for n in _LINK_RE.findall(_section(text, title))}
        try:
            made = json.loads((folder / f"{batch}-process.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for layer in ("records", "knowledge_notes"):
            section = made.get(layer) if isinstance(made, dict) else None
            for part in ("created", "updated"):
                for one in (section.get(part) or [] if isinstance(section, dict) else []):
                    names.add(norm(link_target(str(one.get("path") if isinstance(one, dict) else one))))
    return [path for folder in ("_records", *KNOWLEDGE_FOLDERS) for path in (root / folder).rglob("*.md")
            if norm(path.stem) in names] if names else []


def _section(text: str, title: str) -> str:
    """What stands under a heading, up to the next one of its level or above. A hub
    carries its conclusions as a section or inside the one on its understanding."""
    part = re.search(rf"(?ms)^(##|###) {title}[^\n]*\n(.*?)(?=^##? |^\1 |\Z)", text)
    return part.group(2) if part else ""


def _hash(*parts) -> str:
    whole = json.dumps(parts, ensure_ascii=False).replace("\\r\\n", "\\n")
    return hashlib.sha256(whole.encode("utf-8")).hexdigest()[:16]


def _judged_before(root: Path) -> dict:
    """Question id -> (the hash of what was judged last, every signal answered on for it)."""
    before: dict = {}
    rows = Base(root, notes=False).jsonl(MEMORY_REL)
    last = {row.get("id"): row.get("hash") for row in rows}
    for row in rows:
        if row.get("hash") == last[row.get("id")]:
            before.setdefault(row.get("id"), (row.get("hash"), set()))[1].update(row.get("signals") or ())
    return before


def _settled(question: dict, before: dict) -> bool:
    judged, signals = before.get(question["id"], (None, set()))
    return judged == question["hash"] and signals.issuperset(question.get("signals", ()))


def _portion(questions: list, before: dict, pinned) -> tuple:
    """(offered, how many wait). `pinned` is what this run has offered already."""
    if pinned is not None:
        kept = [q for q in questions if q["id"] in pinned]
        return kept, sum(not _settled(q, before) for q in questions if q["id"] not in pinned)
    new = [q for q in questions if not q.get("touched") and not _settled(q, before)]
    return [q for q in questions if q.get("touched")] + new[:PORTION], len(new[PORTION:])


# --- threads -------------------------------------------------------------------------------


def _tasks(base: Base) -> dict:
    """Task id -> whether it is over, from TASKS.md."""
    out: dict = {}
    section = ""
    for _, line, _ in code_free_lines(base.text(TASKS_REL)):
        if line.startswith("## "):
            section = line[3:].strip().lower()
        box = _TASK_LINE_RE.match(line)
        if box:
            over = box.group(1) in "xX-" or section.startswith(_OVER_SECTIONS) \
                or bool(_OVER_RE.search(line))
            for name in _TASK_ID_RE.findall(line):
                out[norm(name)] = over
    return out


def _task_refs(value: str) -> list:
    """The ids of a `Related Tasks` line; a dash or a remark in brackets is none."""
    refs = []
    for part in re.sub(r"\([^()]*\)", " ", value).split(","):
        word = part.strip().strip("`[]").lstrip("^").strip()
        if word and _TASK_NAME_RE.fullmatch(word):
            refs.append(word)
    return refs


def _people(value: str) -> set:
    return {norm(link_target(part.strip().strip("[]`"))) for part in re.split(r"[,;]", value) if part.strip(" —-")}


def _read(root: Path, batches) -> list:
    """(people of the frontmatter, every name in the text) of the batches' records and notes."""
    out = []
    for path in _material(root, batches):
        text = path.read_text(encoding="utf-8", errors="replace")
        head = _FM_RE.match(text)
        block = re.search(r"(?ms)^people:(.*?)(?=^\S|\Z)", (head.group(1) if head else "") + "\n")
        people = re.findall(r"[^\s,\[\]\"'`{}:]+", block.group(1)) if block else []
        out.append(({norm(word) for word in people}, {norm(link_target(word)) for word in _NAME_RE.findall(text)}))
    return out


def threads(root: Path, batches) -> tuple:
    """(questions, findings, how many are active) about the open threads."""
    base = Base(root, notes=False)
    tasks, notes = _tasks(base), _read(root, batches)
    seen = set().union(*(people for people, _ in notes))
    upto = max(filter(None, map(batch_moment, batches)), default=base.now).date()
    asked = {item.subject for item in base.queue
             if item.type == "thread-closure-suggested" and not item.resolved}
    questions, findings, done = [], [], set()
    for thread in sorted(base.threads[0], key=lambda one: one.since or date.max):
        if thread.id in done:
            continue
        done.add(thread.id)
        refs = _task_refs(thread.fields.get("related tasks", ""))
        states = [tasks.get(norm(name)) for name in refs]
        lost = [name for name, state in zip(refs, states) if state is None]
        if lost:
            findings.append({"scan": THREADS, "class": "thread-dangling-task-ref", "subject": thread.id,
                             "detail": f"related tasks that are not in TASKS.md: {', '.join(lost)}"})
        people = _people(thread.fields.get("people", ""))
        hub = link_target(thread.fields.get("hub", "").strip().strip("[]`— "))
        touched = any(norm(thread.id) in names or (hub and norm(hub) in names and people & named)
                      for named, names in notes)
        old = bool(thread.since) and upto - thread.since > STALE_AFTER
        fired = ["tasks"] if refs and all(states) else []
        if old and not people & seen:
            fired.append("staleness")
        possible = (["closure"] if touched else []) + (["hub"] if hub else [])
        if len(fired) + len(possible) < SIGNALS_NEEDED:
            continue
        need = max(0, SIGNALS_NEEDED - len(fired))
        ask = (f"fired: {', '.join(fired) or 'none'}; to be read: {', '.join(possible) or 'nothing'}. "
               + (f"`raise` when {'one of these' if need == 1 and len(possible) > 1 else 'this' if need == 1 else 'both'} "
                  "speak(s) for closing it"
                  if need else "`raise`: two signals already speak for closing it")
               + ("; the owner has an open question about it already" if thread.id in asked else ""))
        state = _hash(thread.fingerprint, states,
                      _section(base.text(f"{HUBS_DIR}{hub}.md"), CONCLUSIONS).strip() if hub else "")
        questions.append({"id": f"thread/{thread.id}", "scan": THREADS, "ask": ask, "hash": state,
                          "signals": fired, "touched": touched, "refs": [thread.id, *([hub] if hub else []), *batches]})
    return questions, findings, len(done)


# --- decisions ---------------------------------------------------------------------------------


def patterns(root: Path, today: date) -> list:
    """One question per decision note of the last thirty days, newest first."""
    questions = []
    for folder in KNOWLEDGE_FOLDERS:
        for path in sorted((root / folder).rglob("*.md")):
            rel = path.relative_to(root).as_posix()
            if kind_of(rel) != KNOWLEDGE:
                continue
            # A full read of every frontmatter is what costs; most have no such word.
            text = path.read_text(encoding="utf-8", errors="replace")
            head = _FM_RE.match(text)
            if not head or "decision" not in head.group(1):
                continue
            fields = (read_frontmatter(path) or ({}, ""))[0]
            types = fields.get("types")
            created = day_of(fields.get("created")) or day_in_id(path.stem)
            if "decision" not in (types if isinstance(types, list) else [types]) \
                    or not created or (today - created).days > DECISION_DAYS:
                continue
            name = str(fields.get("id") or path.stem)
            # The evidence trail and the fields are written by the engine, not by whoever decided.
            body = re.sub(r"(?ms)^## Evidence Trail\b.*?(?=^## |\Z)", "", text[head.end():])
            questions.append({"id": f"decision/{name}", "scan": PATTERNS, "refs": [rel], "day": created,
                              "hash": _hash("\n".join(line.rstrip() for line in body.strip().splitlines())),
                              "ask": f"decided {created}: is its rationale shared with another decision "
                                     "of these days?"})
    return sorted(questions, key=lambda one: one.pop("day"), reverse=True)


# --- the run --------------------------------------------------------------------------------------


class Ledger:
    """The open maintain run: its ledger, and beside it what was asked and answered."""

    def __init__(self, root: Path):
        folder = (repo_of(root) or root.parent) / ".scheduler-state/steps"
        try:
            data = json.loads((folder / "maintain.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        ok = isinstance(data, dict) and re.fullmatch(r"[\w.-]+", str(data.get("run_id") or ""))
        self.data: dict = data if ok else {}
        self.path = folder / "maintain" / self.data["run_id"] / "signals.json" if ok else None

    @property
    def batches(self) -> list | None:
        """What the run integrates; None when no list was made."""
        return ((self.data.get("owed") or {}).get("batches") or {}).get("items")

    def offered(self, scan: str):
        """The ids this run has offered already, or has to answer; None before either."""
        kept = [name for name, question in self.state()["questions"].items() if question["scan"] == scan]
        return kept or ((self.data.get("owed") or {}).get(scan) or {}).get("items")

    def state(self) -> dict:
        if not self.path:
            return {"questions": {}, "answers": {}}
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            kept = {}
        except (OSError, ValueError) as exc:
            raise Refused(f"thread_signals: what this run asked cannot be read ({type(exc).__name__}): {self.path}")
        return {"questions": {}, "answers": {}, **kept}


def look(root: Path, only: str | None = None, ledger: Ledger | None = None) -> dict:
    """What a run is asked. Outside a run: about the waiting batches, or the newest."""
    ledger = ledger or Ledger(root)
    base = Base(root, notes=False)
    batches = ledger.batches or waiting_batches(base) \
        or [batch for entry in maintain_entries(base)[-1:] for batch in batches_of(entry)]
    before = _judged_before(root)
    out: dict = {"questions": [], "findings": [], "there": {}, "remaining": {}}
    if only != PATTERNS:
        found, out["findings"], out["there"][THREADS] = threads(root, batches)
        out["questions"], out["remaining"][THREADS] = _portion(found, before, ledger.offered(THREADS))
    if only != THREADS:
        found = patterns(root, utc_now().date())
        out["there"][PATTERNS] = len(found)
        out["decisions"] = [question["refs"][0] for question in found]
        offered, out["remaining"][PATTERNS] = _portion(found, before, ledger.offered(PATTERNS))
        out["questions"] = out["questions"] + offered
    return out


def cmd_run(args) -> int:
    root = Path(args.root).resolve()
    ledger = Ledger(root)
    found = look(root, args.only, ledger)
    if ledger.path:
        state = ledger.state()
        state["questions"].update((q["id"], q) for q in found["questions"])
        write_json(ledger.path, state)
    found["questions"] = [{key: value for key, value in question.items() if key not in PRIVATE}
                          for question in found["questions"]]
    if args.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return 0
    for question in found["questions"]:
        print(f"- {question['id']} — {question['ask']} [{', '.join(question['refs'])}]")
    for finding in found["findings"]:
        print(f"! {finding['class']}: {finding['subject']} — {finding['detail']}")
    if found["questions"] and found.get("decisions"):
        print("every decision of these days, newest first:")
        print("\n".join(f"  {rel}" for rel in found["decisions"]))
    later = ", ".join(f"{count} of {scan}" for scan, count in found["remaining"].items() if count)
    print(f"{len(found['questions'])} question(s), {len(found['findings'])} finding(s)"
          + (f"; left for the next runs: {later}" if later else ""))
    return 0


def _checked(answers, known: dict) -> list:
    if not isinstance(answers, list):
        raise Refused('thread_signals: the file holds a list of {"id", "verdict", "evidence"}')
    wrong, seen = [], set()
    for number, answer in enumerate(answers, 1):
        name = str(answer.get("id")) if isinstance(answer, dict) else f"answer {number}"
        if not isinstance(answer, dict):
            wrong.append(f"{name}: not an object")
        elif name not in known:
            wrong.append(f"{name}: no such question in this run")
        elif name in seen:
            wrong.append(f"{name}: answered twice")
        elif answer.get("verdict") not in VERDICTS[known[name]["scan"]]:
            wrong.append(f"{name}: the verdict is one of {' | '.join(VERDICTS[known[name]['scan']])}")
        elif not isinstance(answer.get("evidence"), str) or not re.search(r"\w", answer["evidence"]):
            wrong.append(f"{name}: no evidence, one sentence is needed")
        seen.add(name)
    if wrong:
        raise Refused("thread_signals: nothing was recorded.\n" + "\n".join(f"  {w}" for w in wrong))
    return answers


def _remember(root: Path, questions: dict, answers: list, run: str) -> None:
    """Append what is new; answering twice leaves one line."""
    before = _judged_before(root)
    said = {row.get("id"): row.get("verdict") for row in Base(root, notes=False).jsonl(MEMORY_REL)}
    at = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = []
    for one in answers:
        question = questions[one["id"]]
        if _settled(question, before) and said.get(one["id"]) == one["verdict"]:
            continue
        row = {"id": one["id"], "hash": question["hash"], "verdict": one["verdict"], "at": at, "run": run}
        if "signals" in question:
            row["signals"] = question["signals"]
        lines.append(json.dumps(row, ensure_ascii=False) + "\n")
    if not lines:
        return
    path = root / MEMORY_REL
    old = path.read_bytes() if path.is_file() else b""
    # A line cut off by a killed run must not swallow the next one.
    with open(path, "ab") as out:
        out.write((b"\n" if old and not old.endswith(b"\n") else b"") + "".join(lines).encode("utf-8"))


def cmd_judge(args) -> int:
    root = Path(args.root).resolve()
    ledger = Ledger(root)
    if not ledger.path:
        raise Refused("thread_signals: no maintain run is open, so there is nothing to answer to. Open one with "
                      "`python3 ../scripts/scheduler/run_steps.py begin maintain`, "
                      "then `thread_signals.py run`.")
    try:
        given = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise Refused(f"thread_signals: {args.file} cannot be read as JSON ({type(exc).__name__})")
    state = ledger.state()
    for answer in _checked(given, state["questions"]):
        state["answers"][answer["id"]] = {"verdict": answer["verdict"], "evidence": answer["evidence"].strip()}
    if "dry-run" not in (ledger.data.get("mode") or ()):
        _remember(root, state["questions"], given, ledger.data["run_id"])
    write_json(ledger.path, state)
    left = [name for name in state["questions"] if name not in state["answers"]]
    print(f"{len(given)} answer(s) taken, {len(left)} question(s) open"
          + (": " + ", ".join(left[:10]) + (" …" if len(left) > 10 else "") if left else ""))
    return 0


def main(argv: list | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run, judge = sub.add_parser("run"), sub.add_parser("judge")
    for command, action in ((run, cmd_run), (judge, cmd_judge)):
        command.set_defaults(action=action)
        command.add_argument("--root", default=None, help="the base; found by itself when left out")
    run.add_argument("--only", choices=(THREADS, PATTERNS))
    run.add_argument("--json", action="store_true")
    judge.add_argument("--file", required=True)
    args = parser.parse_args(argv)
    args.root = args.root or str(repo_root())
    try:
        return args.action(args)
    except Refused as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
