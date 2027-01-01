"""Shared ground for the tests of the run ledger and of the tick verdict.

Everything is real: the engine's own scripts copied into a throwaway tree, real
JSON files, real git repositories with a bare `origin`. A ledger is prepared by
writing the documented file, because the contract has no command that marks a step
as done, and a test that needed one would be asking for the very thing the
contract forbids.

The registry a scenario runs on is a small one (two lettered lint steps) so that a
"complete" run can be stated in two results; the shipped registry is used where the
subject is the shipped registry itself.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_scheduler_finalize as tsf  # noqa: E402

REPO_ROOT = tsf.REPO_ROOT
SCHEDULER_DIR = REPO_ROOT / "scripts" / "scheduler"
REGISTRY = SCHEDULER_DIR / "run-steps.json"
SKILLS_DIR = REPO_ROOT / "integrations" / "claude-code" / "skills"
LINT_SKILL = "minder-mem-lint"
ENGINE_BASE_SCRIPTS = REPO_ROOT / "zettelkasten" / "_system" / "scripts"

SESSION = "sess-tick-1"
OTHER_SESSION = "sess-tick-0"
TICKS = {
    "process": ["process", "maintain"],
    "lint": ["lint"],
    "agent-lens": ["agent-lens"],
    "roles": ["roles"],
    "content": ["content"],
}
QUESTION_TYPE = "routine-step-skipped"

GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def put_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def put_json(path: Path, data) -> Path:
    return put_text(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


# --- registries --------------------------------------------------------------


def step(step_id: str, title: str = "", phase: str = "scans", check: str = "lint_scan",
         **more) -> dict:
    return {
        "id": step_id,
        "title": title or f"Check {step_id}",
        "phase": phase,
        "check": check,
        "do": f"python3 _system/scripts/lint_scans.py run --only {step_id}",
        "gate": None,
        **more,
    }


def small_registry(*lint_steps: dict, version: int = 1) -> dict:
    steps = list(lint_steps) or [step("A.1", "Broken wikilinks"),
                                 step("A.2", "Frontmatter schema")]
    routines = {"lint": {"skill": LINT_SKILL, "steps": steps}}
    for name in ("process", "maintain", "agent-lens", "roles", "content"):
        routines[name] = {"skill": f"minder-mem-{name}", "steps": [step("A.1"), step("A.2")]}
    return {"version": version, "ticks": TICKS, "routines": routines}


# --- the parity between the registry and the skills ---------------------------

# A lettered check opens its paragraph (`**A.1 …`) or is a heading (`#### F.1 — …`).
_LETTERED_HEADING = re.compile(
    r"^(?:#{2,6}[ \t]+|\*\*)([A-H]\.\d+[a-z]?(?:\.\d+)*)(?![\w])", re.MULTILINE)
_LETTERED_ID = re.compile(r"[A-H](?:\.\d+[a-z]?(?:\.\d+)*)?")
_ANY_HEADING = re.compile(r"^(?:#{2,6}[ \t]+(.+?)|\*\*([A-H]\.\d.*?)\*\*.*)[ \t]*$",
                          re.MULTILINE)


def lettered_checks(skill_text: str) -> set[str]:
    return set(_LETTERED_HEADING.findall(skill_text))


def _plain(text: str) -> str:
    return re.sub(r"[`*«»\"]", "", text).strip(" .:")


def parity_problems(registry_path: Path, skills_dir: Path) -> list[str]:
    """Every way the registry and the skills disagree, one sentence each.

    A `do` names a heading in the form the engine's documents use everywhere:
    `<file> → <heading>`. The heading may be shortened from the right.
    """
    registry = read_json(registry_path)
    problems: list[str] = []
    for routine, spec in registry["routines"].items():
        skill = skills_dir / spec["skill"] / "SKILL.md"
        if not skill.is_file():
            problems.append(f"{routine}: skill {spec['skill']} does not exist")
            continue
        text = skill.read_text(encoding="utf-8")
        headings = [_plain(a or b) for a, b in _ANY_HEADING.findall(text)]
        for item in spec["steps"]:
            if "→" not in item["do"]:
                continue
            wanted = _plain(item["do"].rsplit("→", 1)[1])
            if not wanted or not any(h.startswith(wanted) for h in headings):
                problems.append(f"{routine}/{item['id']}: no heading {wanted!r}")
        if routine != "lint":
            continue
        in_skill = lettered_checks(text)
        in_registry = {s["id"] for s in spec["steps"] if _LETTERED_ID.fullmatch(s["id"])}
        problems += [f"{c}: in the skill, not in the registry"
                     for c in sorted(in_skill - in_registry)]
        problems += [f"{c}: in the registry, not in the skill"
                     for c in sorted(in_registry - in_skill)]
    return problems


# --- a throwaway instance ------------------------------------------------------

OWNER_LINE = "Owner's own remark that no program may touch."
EMPTY_QUEUE = f"# Clarifications Needed\n\n{OWNER_LINE}\n\n---\n\n## Open Items\n"

OPEN_QUESTION = f"""
### 2026-12-20 — {QUESTION_TYPE}: lint

**Type:** {QUESTION_TYPE}
**Subject:** lint
**Source:** scheduler/lint
**Suggested action:** review
**Confidence tier:** surfaced
**Applied:** no

<!-- standing:begin -->
**Context:** The last night left a step out.
<!-- standing:end -->

{OWNER_LINE}
"""


def put_off(until: str, subject: str = "lint") -> str:
    """The archive after the owner asked not to hear of this question before a date."""
    return (f"# Clarifications Archive\n\n---\n\n## Resolved Items\n\n"
            f"### 2026-12-20 — {QUESTION_TYPE}: {subject}\n\n"
            f"**Type:** {QUESTION_TYPE}\n**Subject:** {subject}\n\n**Applied:** yes\n"
            f"**Resolution-action:** suppress-until\n"
            f'**Resolution-payload:** date: {until}, reason: "later"\n\n---\n')


BATCH_LOG = (
    "# Batch Log\n\n"
    "| batch_id | timestamp | sources | records | notes | tasks | events "
    "| threads_opened | threads_resolved |\n|---|---|---|---|---|---|---|---|---|\n")


def build_tree(root: Path, base_name: str, registry: dict | None) -> None:
    """The engine's scripts and an empty base. `registry=None` keeps the shipped one."""
    ignore = shutil.ignore_patterns("__pycache__", "tests")
    shutil.copytree(SCHEDULER_DIR, root / "scripts" / "scheduler", ignore=ignore)
    shutil.copytree(REPO_ROOT / "scripts" / "lib", root / "scripts" / "lib", ignore=ignore)
    base = root / base_name
    shutil.copytree(ENGINE_BASE_SCRIPTS, base / "_system" / "scripts", ignore=ignore)
    hooks = root / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    shutil.copy(REPO_ROOT / ".claude" / "hooks" / "tick_guard.py", hooks / "tick_guard.py")
    shutil.copy(REPO_ROOT / ".engine-manifest.yml", root / ".engine-manifest.yml")
    for rel in ("_records/meetings", "_records/observations", "_sources/inbox",
                "_sources/processed", "0_constitution", "1_projects", "2_areas",
                "3_resources/people", "4_archive", "5_meta/mocs", "_system/registries",
                "_system/state/batches", "_system/views"):
        (base / rel).mkdir(parents=True)
    state = base / "_system" / "state"
    put_text(state / "CLARIFICATIONS.md", EMPTY_QUEUE)
    put_text(state / "BATCH_LOG.md", BATCH_LOG)
    put_text(state / "log_maintenance.md", "# Maintenance log\n")
    put_text(state / "PROCESSED.md", "# Processed\n")
    put_text(root / ".gitignore", ".scheduler-state/\n__pycache__/\n")
    if registry is not None:
        put_json(root / "scripts" / "scheduler" / "run-steps.json", registry)


class Instance:
    """One clone: its tree, its tick record, its ledgers and its queue."""

    def __init__(self, root: Path, base_name: str = "zettelkasten", origin: Path | None = None):
        self.root = root
        self.base = root / base_name
        self.base_name = base_name
        self.origin = origin

    # files ------------------------------------------------------------------
    @property
    def telemetry(self) -> Path:
        return self.base / "_system" / "state" / "tick-telemetry.jsonl"

    @property
    def queue(self) -> Path:
        return self.base / "_system" / "state" / "CLARIFICATIONS.md"

    @property
    def archive(self) -> Path:
        return self.base / "_system" / "state" / "CLARIFICATIONS_ARCHIVE.md"

    def ledger_path(self, routine: str = "lint") -> Path:
        return self.root / ".scheduler-state" / "steps" / f"{routine}.json"

    def ledger(self, routine: str = "lint") -> dict:
        path = self.ledger_path(routine)
        assert path.is_file(), f"missing feature: `run_steps.py begin {routine}` left no ledger"
        return read_json(path)

    def lines(self) -> list[dict]:
        if not self.telemetry.exists():
            return []
        return [json.loads(x) for x in
                self.telemetry.read_text(encoding="utf-8").splitlines() if x.strip()]

    def open_questions(self, routine: str = "lint") -> int:
        """How many open items of the standing question there are for `routine`."""
        text = self.queue.read_text(encoding="utf-8")
        blocks = re.split(r"(?m)^(?=#{2,3} )", text.partition("## Open Items")[2])
        return sum(1 for b in blocks
                   if re.search(rf"(?m)^\*\*Type:\*\* *`?{QUESTION_TYPE}`?\s*$", b)
                   and re.search(rf"(?m)^\*\*Subject:\*\* *`?{re.escape(routine)}`?\s*$", b))

    # commands ---------------------------------------------------------------
    def run(self, *cmd: str, session: str | None = SESSION, env: dict | None = None,
            cwd: Path | None = None, stdin: str | None = None) -> subprocess.CompletedProcess:
        full = {k: v for k, v in os.environ.items()
                if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PROJECT_DIR")}
        full.update(GIT_IDENTITY)
        if session:
            full["CLAUDE_CODE_SESSION_ID"] = session
        full.update(env or {})
        return subprocess.run(list(cmd), cwd=cwd or self.root, env=full, input=stdin,
                              capture_output=True, text=True, encoding="utf-8")

    def git(self, *args: str) -> str:
        res = self.run("git", *args)
        assert res.returncode == 0, res.stderr
        return res.stdout

    def steps(self, *args: str, **kw) -> subprocess.CompletedProcess:
        # Asserted first: python answers a missing script with exit 2, which is
        # also what `verify` answers when it breaks.
        script = self.root / "scripts" / "scheduler" / "run_steps.py"
        assert script.is_file(), "missing feature: scripts/scheduler/run_steps.py"
        return self.run(sys.executable, str(script), *args, **kw)

    def begin(self, routine: str = "lint", *args: str, **kw) -> dict:
        res = self.steps("begin", routine, *args, **kw)
        assert res.returncode == 0, res.stdout + res.stderr
        return self.ledger(routine)

    def begin_scans(self, **by_id: str) -> dict:
        """A lint run up to its scans, with the results the programs left so far."""
        self.begin()
        res = self.steps("owe", "lint", "scans")
        assert res.returncode == 0, res.stdout + res.stderr
        self.set_results(**by_id)
        return self.ledger()

    def checks(self, source: str) -> None:
        """Give this copy its own `step_checks.py`."""
        put_text(self.root / "scripts" / "scheduler" / "step_checks.py", source)

    def seal(self, tick: str = "lint", session: str | None = SESSION) -> dict:
        args = ["seal", tick] + (["--session-id", session] if session else [])
        res = self.steps(*args, session=session)
        assert res.returncode == 0 and "Traceback" not in res.stderr, res.stderr
        try:
            verdict = json.loads(res.stdout)
        except ValueError:
            pytest.fail(f"seal printed no JSON: {res.stdout!r} {res.stderr!r}")
        assert {"complete", "missing", "degraded", "reason"} <= set(verdict), verdict
        return verdict

    def record_telemetry(self, tick: str = "lint", **kw) -> subprocess.CompletedProcess:
        return self.run(sys.executable, "scripts/scheduler/record_tick_telemetry.py", tick, **kw)

    def close(self, tag: str = "scheduler/lint", *flags: str, **kw) -> subprocess.CompletedProcess:
        return self.run("bash", "scripts/scheduler/close-tick.sh", tag, *flags, **kw)

    # state ------------------------------------------------------------------
    def open_tick(self, tag: str = "scheduler/lint", session: str | None = SESSION,
                  opened_at: float | None = None) -> float:
        opened = time.time() if opened_at is None else opened_at
        put_json(self.root / ".scheduler-state" / "tick.json",
                   {"tag": tag, "state": "open", "opened_at": opened, "session_id": session,
                    "nudges": 0, "checkpoints": 0, "detail": ""})
        return opened

    def tick(self) -> dict:
        return read_json(self.root / ".scheduler-state" / "tick.json")

    def put_ledger(self, results: dict[str, str], *, routine: str = "lint",
                   file_routine: str | None = None, session: str | None = SESSION,
                   opened_at: float | None = None, items: dict | None = None,
                   version: int = 1, mode: tuple = ()) -> dict:
        """Write a ledger in the documented format; every lettered step is owed."""
        stamp = now_iso()
        data = {
            "routine": routine,
            "run_id": f"{routine}-20261228T033300Z-1a2b",
            "registry_version": version,
            "started_at": stamp,
            "session_id": session,
            "tick_opened_at": opened_at,
            "mode": list(mode),
            "repeats": 0,
            "owed": {sid: {"items": (items or {}).get(sid), "frozen_at": stamp}
                     for sid in ("A.1", "A.2")},
            "results": {sid: {"status": status, "items": {}, "detail": "", "at": stamp}
                        for sid, status in results.items()},
            "verdict": None,
        }
        put_json(self.ledger_path(file_routine or routine), data)
        return data

    def set_results(self, routine: str = "lint", **by_id: str) -> None:
        """What the working program writes: results in the ledger of this run.

        Keyword names use `_` for the dot: `A_1="done"`.
        """
        data = self.ledger(routine)
        for key, status in by_id.items():
            sid = key.replace("_", ".")
            data["results"][sid] = {"status": status, "items": {}, "detail": "", "at": now_iso()}
        put_json(self.ledger_path(routine), data)

    def waiting_batch(self, batch_id: str) -> None:
        """A process batch maintain has not integrated yet."""
        state = self.base / "_system" / "state"
        with open(state / "BATCH_LOG.md", "a", encoding="utf-8", newline="\n") as handle:
            handle.write(f"| {batch_id} | 2026-12-28T01:00:00Z | 1 | 1 | 0 | 0 | 0 | 0 | 0 |\n")
        put_text(state / "batches" / f"{batch_id}-process.md",
                   f"---\nbatch_id: {batch_id}\n---\n\n# Batch {batch_id}\n")

    # delivery ---------------------------------------------------------------
    def delivered_message(self) -> str:
        assert self.origin is not None
        return self.run("git", "log", "-1", "--format=%B", "main", cwd=self.origin).stdout

    def delivered(self, rel: str) -> str:
        assert self.origin is not None
        res = self.run("git", "show", f"main:{self.base_name}/{rel}", cwd=self.origin)
        return res.stdout if res.returncode == 0 else ""


def trailer(message: str) -> str | None:
    """The value of the one `Tick-Incomplete` line, or None. Never in the subject."""
    found = re.findall(r"(?m)^Tick-Incomplete:(.*)$", message.partition("\n\n")[2])
    assert len(found) <= 1, message
    return found[0].strip() if found else None


def final_status(output: str) -> list[str]:
    return [x for x in output.splitlines() if x.startswith("final status:")]


# --- fixtures -------------------------------------------------------------------


@pytest.fixture(scope="session")
def _trees(tmp_path_factory):
    """Prepared trees, built once per kind and copied per test."""
    cache: dict = {}

    def tree(kind: str, base_name: str) -> Path:
        key = (kind, base_name)
        if key not in cache:
            root = tmp_path_factory.mktemp("tree") / "work"
            build_tree(root, base_name, None if kind == "shipped" else small_registry())
            if kind == "git":
                origin = root.parent / "origin.git"
                subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)],
                               check=True)
                tsf._git(root, "init", "-q", "-b", "main")
                tsf._git(root, "remote", "add", "origin", str(origin))
                tsf._git(root, "add", "-A")
                tsf._git(root, "commit", "-q", "-m", "initial")
                tsf._git(root, "push", "-q", "-u", "origin", "main")
            cache[key] = root
        return cache[key]

    return tree


@pytest.fixture(scope="session")
def make_instance(_trees):
    """`make(where, registry=None, base_name=…, shipped=False)` — files, no git."""

    def make(where: Path, registry: dict | None = None, base_name: str = "zettelkasten",
             shipped: bool = False) -> Instance:
        if shipped:
            assert REGISTRY.is_file(), "missing feature: scripts/scheduler/run-steps.json"
        root = where / "work"
        shutil.copytree(_trees("shipped" if shipped else "small", base_name), root)
        if registry is not None:
            put_json(root / "scripts" / "scheduler" / "run-steps.json", registry)
        return Instance(root, base_name)

    return make


@pytest.fixture(scope="session")
def make_clone(_trees):
    """`make(where, base_name=…)` — the same tree as a clone of a bare origin."""

    def make(where: Path, base_name: str = "zettelkasten") -> Instance:
        source = _trees("git", base_name)
        where.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, where / "work", symlinks=True)
        shutil.copytree(source.parent / "origin.git", where / "origin.git")
        inst = Instance(where / "work", base_name, where / "origin.git")
        inst.git("remote", "set-url", "origin", str(where / "origin.git"))
        return inst

    return make


@pytest.fixture(autouse=True)
def _no_outer_session(monkeypatch):
    """These tests are often run from inside a session, a cloud one too; neither its id
    nor its kind may leak in."""
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
