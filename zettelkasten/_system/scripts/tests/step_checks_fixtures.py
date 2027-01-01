"""A throwaway repository the step checks run against, and the work of each routine.

The checks are driven as the skills drive them: by the command line of the real
`run_steps.py`, over real files. The engine is copied once per session and shared;
what a run may change (the base, the ledger) is put back before every test. A
command normally runs inside the test process, executed afresh
from the test's repository; a world made with `processes=True` starts a real
process for each one, which is what proves imports, encodings and exit codes.

Nothing here imports the programs under test, so collection never depends on
them. Every `do_*` method leaves exactly what the skill of that routine leaves;
a test that proves a refusal calls all of them but one.

Where the contract leaves a shape open, it is written in ONE place below and
marked `SHAPE`.
"""

from __future__ import annotations

import compileall
import contextlib
import datetime as dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
import types
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ENGINE_SCRIPTS = HERE.parent
ENGINE_BASE = ENGINE_SCRIPTS.parents[1]
ENGINE_REPO = ENGINE_BASE.parent

DEFAULT_BASE = "zettelkasten"
OTHER_BASE = "база знаний"

UTC = dt.timezone.utc
OLD = dt.datetime.now(UTC) - dt.timedelta(days=3)
ISO_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
LETTERED = re.compile(r"^[A-H]\.\d+")


# --------------------------------------------------------------------------
# small things
# --------------------------------------------------------------------------

def now() -> dt.datetime:
    return dt.datetime.now(UTC)


def iso(moment: dt.datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def batch_id(moment: dt.datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y%m%d-%H%M%S")


def day(moment: dt.datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%d")


def days_ago(count: int) -> dt.datetime:
    return now() - dt.timedelta(days=count)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def write_json(path: Path, payload) -> Path:
    return write(path, json.dumps(payload, ensure_ascii=False, indent=1) + "\n")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def age(path: Path, moment: dt.datetime = OLD) -> Path:
    """Make a file look written at `moment`, by its clock and by its own stamp."""
    write(path, ISO_RE.sub(iso(moment), read(path)))
    os.utime(path, (moment.timestamp(), moment.timestamp()))
    return path


def yaml_list(values) -> str:
    return "[" + ", ".join(values) + "]"


PRIVACY = "origin: personal\naudience_tags: []\nis_sensitive: false\n"
TRIO = {"origin": "personal", "audience_tags": [], "is_sensitive": False}

SOURCES = """# Sources Registry

## Active Sources

| ID | Inbox Path | Family | Layout | Default Domain | Skip Subdirs | Description | Status |
|---|---|---|---|---|---|---|---|
| voice-notes | `_sources/inbox/voice-notes/` | transcript | dir-per-item | auto | — | Voice notes. | active |
| notes | `_sources/inbox/notes/` | transcript | flat-md | auto | — | Plain notes. | active |
| garmin | `_sources/inbox/garmin/` | metric-day | flat-md | health | raw | Daily snapshots. | active |

---

## Reserved Sources

| ID | Inbox Path | Family | Layout | Default Domain | Skip Subdirs | Description | Status |
|---|---|---|---|---|---|---|---|
| _(empty)_ | | | | | | | |

---

## Deprecated Sources

| ID | Inbox Path | Family | Layout | Default Domain | Skip Subdirs | Description | Status | Reason |
|---|---|---|---|---|---|---|---|---|
| _(empty)_ | | | | | | | | |
"""

PRINCIPLE = """---
id: axiom-identity-001
title: Leave the place clearer than you found it
type: axiom
domain: identity
statement: Leave every shared surface at least as clear as you found it.
priority_tier: 1
framing: positive
binding: hard
core: true
scope: shared
applies_to: [claude-code, minder-memory]
derived_from: []
contradicts: []
confidence: proven
status: active
created: 2026-01-01
last_reviewed: 2026-01-01
last_applied: null
---

# Leave the place clearer than you found it

## Statement
Leave it clearer.

## Evidence Trail
- **2026-01-01** | landing | — seeded for test
"""

SEEDS = (
    "_system/state/BATCH_LOG.template.md",
    "_system/state/CLARIFICATIONS.template.md",
    "_system/state/OPEN_THREADS.template.md",
    "_system/state/PROCESSED.template.md",
    "_system/state/content-pipeline-state.template.json",
    "_system/state/log_agent_lens.template.md",
    "_system/state/log_lint.template.md",
    "_system/state/log_maintenance.template.md",
    "_system/state/log_process.template.md",
    "_system/registries/AUDIENCES.template.md",
    "_system/registries/DOMAINS.template.md",
    "_system/registries/TAGS.template.md",
    "_system/CALENDAR.template.md",
    "_system/POSTS.template.md",
    "_system/SOUL.template.md",
    "_system/TASKS.template.md",
)
# Registries the engine's programs read as they ship.
ENGINE_REGISTRIES = ("_system/registries/CONCEPT_TYPES.md",)

FOLDERS = (
    "_records/meetings", "_records/observations", "_sources/inbox/voice-notes",
    "_sources/inbox/garmin", "_sources/inbox/notes",
    "_sources/processed/voice-notes", "_sources/processed/notes",
    "_sources/processed/garmin", "_system/state/batches",
    "_system/agent-lens", "_system/roles", "_system/registries/lenses",
    "0_constitution/axiom", "0_constitution/principle", "0_constitution/rule",
    "1_projects", "2_areas", "3_resources/people", "3_resources/tech",
    "4_archive", "5_meta/mocs", "6_posts/drafts",
)


def _clean_env() -> dict:
    return {key: value for key, value in os.environ.items()
            if not key.startswith("MINDER_MEMORY")}


def _git(repo: Path, *args: str, when: dt.datetime | None = None) -> str:
    dates = {} if when is None else {"GIT_AUTHOR_DATE": iso(when), "GIT_COMMITTER_DATE": iso(when)}
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=Test", "-c",
         "user.email=test@example.invalid", "-c", "core.autocrlf=false",
         "-c", "commit.gpgsign=false", *args],
        env={**os.environ, **dates}, capture_output=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def build_template(root: Path, base_name: str) -> Path:
    """One seeded repository per base name; every test copies it."""
    repo = root / "repo"
    base = repo / base_name
    junk = shutil.ignore_patterns("__pycache__", "tests", "migrations", ".pytest_cache", "*.pyc")
    shutil.copytree(ENGINE_REPO / "scripts", repo / "scripts", ignore=junk)
    shutil.copytree(ENGINE_SCRIPTS, base / "_system" / "scripts", ignore=junk)
    shutil.copytree(ENGINE_BASE / "_system" / "docs", base / "_system" / "docs", ignore=junk)
    for folder in FOLDERS:
        (base / folder).mkdir(parents=True, exist_ok=True)
    for seed in SEEDS:
        text = read(ENGINE_BASE / seed).replace("REPLACE_WITH_DATE", day(OLD))
        write(base / seed.replace(".template", ""), text)
    for shipped in ENGINE_REGISTRIES:
        write(base / shipped, read(ENGINE_BASE / shipped))
    write(base / "_system/registries/SOURCES.md", SOURCES)
    write(base / "0_constitution/axiom/axiom-identity-001.md", PRINCIPLE)
    write(base / "3_resources/people/PEOPLE.md",
          "# People\n\n## People\n\n| ID | Name | Role | Org | Profile | Tier | Mentions | Last |\n"
          "|---|---|---|---|---|---|---|---|\n")
    write(base / "1_projects/PROJECTS.md",
          "# Projects\n\n## Active Projects\n\n| ID | Name | Scope | Status |\n|---|---|---|---|\n")
    write(base / "_system/views/HUB_INDEX.md", "# Hub Index\n\n## Cross-link state\n\n_none_\n")
    write(repo / ".gitignore", f".scheduler-state/\n__pycache__/\n/scripts/\n/{base_name}/_system/scripts/\n")
    # Compiled once, whatever the environment says about writing byte code.
    for folder in (base / "_system/scripts", repo / "scripts"):
        compileall.compile_dir(str(folder), quiet=2)
    world = World(repo, base)
    for command in RENDERS.values():
        world.engine(*command)
    world.engine("gen_constitution_index.py")
    world.engine("build_concept_registry.py")
    world.current_context()
    for view in list((base / "_system/views").glob("*.md")) + [base / "_system/registries/TAGS.md"]:
        age(view)
    return repo


def _remove(entry: Path) -> None:
    def writable(again, path, _error) -> None:
        # Git leaves its objects read-only, and Windows refuses to delete those.
        os.chmod(path, 0o700)
        again(path)

    if entry.is_dir():
        shutil.rmtree(entry, onerror=writable)
    else:
        entry.unlink()


class Engine:
    """A repository with the engine in it, whose data is put back on demand."""

    def __init__(self, root: Path, base_name: str):
        self.repo = build_template(root, base_name)
        self.base = self.repo / base_name
        self.seed = root / "seed"
        shutil.copytree(self.base, self.seed, ignore=self._engine)
        self.known = {path.relative_to(self.base): self._stamp(path) for path in self._data()}

    def _engine(self, folder: str, names) -> set:
        return {"scripts", "docs"} & set(names) if Path(folder).name == "_system" else set()

    @staticmethod
    def _stamp(path: Path):
        found = path.stat()
        return "folder" if path.is_dir() else (found.st_mtime_ns, found.st_size)

    def _data(self) -> list:
        """Every file and folder of the base but the engine's, deepest last."""
        found: list = []
        for folder, inner, files in os.walk(self.base):
            inner[:] = sorted(set(inner) - self._engine(folder, inner))
            found += [Path(folder) / name for name in [*inner, *files]]
        return found

    def reset(self) -> None:
        """Remove what a test added; bring back what it changed or removed."""
        for entry in (self.repo / ".git", self.repo / ".scheduler-state"):
            if entry.exists():
                _remove(entry)
        intact = set()
        for path in self._data():
            rel = path.relative_to(self.base)
            if rel not in self.known:
                if path.exists():
                    _remove(path)
            elif self._stamp(path) == self.known[rel]:
                intact.add(rel)
        for rel in self.known:
            if rel in intact:
                continue
            if self.known[rel] == "folder":
                (self.base / rel).mkdir(exist_ok=True)
            else:
                shutil.copy2(self.seed / rel, self.base / rel)
                self.known[rel] = self._stamp(self.base / rel)


# --------------------------------------------------------------------------
# a command, inside this process
# --------------------------------------------------------------------------

_CODE: dict = {}
_TOOL_MODULES: dict = {}


def run_here(script: Path, args, cwd: Path, tool: bool = False) -> subprocess.CompletedProcess:
    """`python3 script args` without a new process.

    The script and every engine module it imports are executed anew from the
    test's repository; whatever modules, paths, environment and streams the test
    session had are put back. A `tool` is an engine program the fixture itself
    leans on, not one under test: its imports are kept for the next tool.
    """
    source = script.read_bytes()
    if source not in _CODE:
        _CODE[source] = compile(source, str(script), "exec", dont_inherit=True)
    main = types.ModuleType("__main__")
    main.__file__ = str(script)
    folders = [folder for folder in (cwd / "scripts", cwd / "scripts/scheduler",
                                     *cwd.glob("*/_system/scripts")) if folder.is_dir()]
    engine = {path.stem for folder in folders for path in folder.glob("*.py")} | {"__main__"}

    def take_engine() -> dict:
        return {name: sys.modules.pop(name) for name in list(sys.modules)
                if name.split(".")[0] in engine}

    out, err = (io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="") for _ in range(2))
    before = (os.getcwd(), dict(os.environ), list(sys.path), sys.argv)
    modules = take_engine()
    kept = _TOOL_MODULES.setdefault(str(cwd), {}) if tool else {}
    sys.modules.update(kept)
    code = 0
    try:
        os.chdir(cwd)
        clean = _clean_env()
        for key in set(os.environ) - set(clean):
            del os.environ[key]
        sys.argv = [str(script), *map(str, args)]
        sys.path[:] = [str(script.parent)] + [
            entry for entry in sys.path
            if entry and ENGINE_REPO not in (Path(entry).resolve(), *Path(entry).resolve().parents)]
        sys.modules["__main__"] = main
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                exec(_CODE[source], main.__dict__)  # noqa: S102
            except SystemExit as stop:
                code = stop.code
                if code is None:
                    code = 0
                elif not isinstance(code, int):
                    print(code, file=sys.stderr)
                    code = 1
            except Exception:  # noqa: BLE001 - what the interpreter itself would do
                traceback.print_exc()
                code = 1
    finally:
        kept.update(take_engine())
        kept.pop("__main__", None)
        sys.modules.update(modules)
        os.chdir(before[0])
        os.environ.clear()
        os.environ.update(before[1])
        sys.path[:] = before[2]
        sys.argv = before[3]
    texts = []
    for stream in (out, err):
        stream.flush()
        texts.append(stream.buffer.getvalue().decode("utf-8").replace("\r\n", "\n"))
    return subprocess.CompletedProcess([str(script), *map(str, args)], code, *texts)


# The renders of maintain's post-loop, by the file each one writes.
RENDERS = {
    "INDEX.md": ("render_index.py",),
    "hub-maps": ("render_hub_maps.py", "--apply"),
    "CONTENT_MAP.md": ("render_content_map.py",),
    "hub-cognitive-model.md": ("render_cognitive_model_hub.py",),
    "TAGS.md": ("render_tags.py",),
    "HUB_INDEX.md": ("render_hub_index.py",),
}


# --------------------------------------------------------------------------
# what `verify` said
# --------------------------------------------------------------------------

class Verdict:
    """`verify` as SPEC section 2 prints it."""

    LINE = re.compile(r"^MISSING\s+(\S+)\s+(.*)$")

    def __init__(self, done: subprocess.CompletedProcess):
        self.code = done.returncode
        self.out = done.stdout
        self.err = done.stderr
        self.missing: dict = {}
        self.do: dict = {}
        last = None
        for line in done.stdout.splitlines():
            match = self.LINE.match(line)
            if match:
                last = match.group(1)
                self.missing[last] = self.missing.get(last, "") + match.group(2) + "\n"
            elif last and line.strip().startswith("do:"):
                self.do[last] = line.strip()[3:].strip()

    def __repr__(self) -> str:
        return f"exit {self.code}\n{self.out}\n{self.err}"

    def ran(self) -> "Verdict":
        assert self.code in (0, 1), f"verify itself broke: {self!r}"
        return self

    def complete(self) -> "Verdict":
        assert self.code == 0 and not self.missing and "REPEAT USED" not in self.out, repr(self)
        return self

    def incomplete(self, *named: str, step: str | None = None) -> "Verdict":
        """Exit 1, with every name in the lines of `step` (or in some line)."""
        assert self.code == 1 and self.missing, f"expected something missing: {self!r}"
        if step is not None:
            assert step in self.missing, f"{step} is not named: {self!r}"
        text = self.missing[step] if step else "\n".join(self.missing.values())
        for name in named:
            assert name in text, f"{name!r} is not named: {self!r}"
        return self


# --------------------------------------------------------------------------
# the world
# --------------------------------------------------------------------------

class World:
    def __init__(self, repo: Path, base: Path, processes: bool = False):
        self.repo = repo
        self.processes = processes
        self.base = base
        self.state = base / "_system" / "state"

    # -- running things ----------------------------------------------------

    def run(self, script: Path, *args) -> subprocess.CompletedProcess:
        if not self.processes:
            return run_here(script, args, self.repo)
        return subprocess.run(
            [sys.executable, str(script), *map(str, args)], cwd=str(self.repo),
            env=_clean_env(), capture_output=True, encoding="utf-8", check=False)

    def engine(self, name: str, *args) -> str:
        """An existing engine script that has to work; its failure is the fixture's."""
        done = run_here(self.base / "_system/scripts" / name, args, self.repo, tool=True)
        assert done.returncode == 0, f"fixture: {name} failed\n{done.stdout}\n{done.stderr}"
        return done.stdout

    def steps(self, *args) -> subprocess.CompletedProcess:
        script = self.repo / "scripts/scheduler/run_steps.py"
        assert script.is_file(), "scripts/scheduler/run_steps.py does not exist"
        return self.run(script, *args)

    def begin(self, routine: str, *modes: str) -> dict:
        args = [part for mode in modes for part in ("--mode", mode)]
        done = self.steps("begin", routine, *args)
        assert done.returncode == 0, f"begin {routine}: {done.stdout}\n{done.stderr}"
        return self.ledger(routine)

    def ledger(self, routine: str) -> dict:
        return json.loads(read(self.repo / ".scheduler-state/steps" / f"{routine}.json"))

    def registry(self, routine: str) -> list:
        data = json.loads(read(self.repo / "scripts/scheduler/run-steps.json"))
        return data["routines"][routine]["steps"]

    def phase_of(self, routine: str, step: str) -> str:
        for row in self.registry(routine):
            if row["id"] == step:
                return row["phase"]
        raise AssertionError(f"the registry has no step {step!r} in {routine}")

    def owe(self, routine: str, step: str) -> list:
        """Freeze the phase a step belongs to; return what the step owes."""
        phase = self.phase_of(routine, step)
        done = self.steps("owe", routine, phase)
        assert done.returncode == 0, f"owe {routine} {phase}: {done.stdout}\n{done.stderr}"
        return self.owed(routine, step)

    def owed(self, routine: str, step: str) -> list:
        return list(self.ledger(routine)["owed"][step]["items"] or [])

    def owe_rest(self, routine: str) -> None:
        """Freeze what is still open, in the registry's order, as the skill would."""
        phases = []
        for row in self.registry(routine):
            if row["phase"] not in phases and row["phase"] != "start" and not row.get("after_gate"):
                phases.append(row["phase"])
        for phase in phases:
            done = self.steps("owe", routine, phase)
            assert done.returncode == 0, f"owe {routine} {phase}: {done.stdout}\n{done.stderr}"

    def verify(self, routine: str, phase: str | None = None) -> Verdict:
        extra = ("--phase", phase) if phase else ()
        return Verdict(self.steps("verify", routine, *extra)).ran()

    def verify_after_gate(self, routine: str) -> list:
        """The steps a bare `verify` leaves out, asked for by their phase."""
        phases = sorted({row["phase"] for row in self.registry(routine) if row.get("after_gate")})
        assert phases, f"the registry marks no step of {routine} as after_gate"
        return [self.verify(routine, phase) for phase in phases]

    def status(self, routine: str, step: str) -> str:
        return self.ledger(routine)["results"][step]["status"]

    def statuses(self, routine: str) -> set:
        return {row["status"] for row in self.ledger(routine)["results"].values()}

    def git_init(self, when: dt.datetime | None = None) -> None:
        _git(self.repo, "init", "-q", "-b", "main")
        self.commit(when)

    def commit(self, when: dt.datetime | None = None) -> None:
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "--allow-empty", "-m", "a day", when=when)

    def git_shallow(self, depth: int, tmp: Path) -> None:
        """The repository as a cloud tick gets it: a shallow clone of its own history."""
        origin, clone = tmp / "origin.git", tmp / "clone"
        _git(self.repo, "clone", "-q", "--bare", str(self.repo), str(origin))
        _git(self.repo, "clone", "-q", "--no-checkout", "--depth", str(depth),
             origin.as_uri(), str(clone))
        _remove(self.repo / ".git")
        shutil.move(str(clone / ".git"), str(self.repo / ".git"))
        _git(self.repo, "reset", "-q")
        assert _git(self.repo, "rev-parse", "--is-shallow-repository") == "true"
        assert _git(self.repo, "rev-list", "--count", "HEAD") == str(depth)

    # -- shared artefacts --------------------------------------------------

    def prepend(self, log: str, entry: str) -> None:
        """Newest first, under the marker every engine log carries."""
        path = self.state / log
        mark = "<!-- Entries append BELOW this line, newest first -->"
        head, _, tail = read(path).partition(mark)
        write(path, f"{head}{mark}\n\n{entry.rstrip()}\n{tail}")

    def append(self, rel: str, text: str) -> None:
        path = self.base / rel
        before = read(path) if path.exists() else ""
        write(path, before.rstrip("\n") + ("\n" if before else "") + text.rstrip("\n") + "\n")

    def manifest(self, name: str, payload: dict) -> Path:
        """Written by the engine's emitter, so it is a manifest it would accept."""
        source = write_json(self.repo / ".scheduler-state" / "tmp" / name, payload)
        target = self.state / "batches" / name
        self.engine("emit_batch_manifest.py", "--input", source, "--output", target)
        return target

    def current_context(self) -> None:
        write(self.base / "_system/views/CURRENT_CONTEXT.md",
              "---\nid: current-context\nlayer: system\n"
              f"generated: {iso(now())}\ngenerated_by: minder:mem:maintain\n"
              "batch_id: none\n---\n\n# Current Context\n\n## Focus (from SOUL.md)\n\n- garden\n")

    def note(self, note_id: str, *, folder: str = "3_resources/tech", types=("insight",),
             source: str | None = None, concepts=(), tags=("topic/garden",), created=None,
             threads=(), people=(), extra: str = "", body: str = "") -> Path:
        origin = f"source: {source}\n" if source else ""
        linked = f"threads: {yaml_list(threads)}\n" if threads else ""
        return write(self.base / folder / f"{note_id}.md", (
            f"---\nid: {note_id}\ntitle: \"{note_id}\"\ndescription: \"A note\"\n"
            f"created: {created or day(now())}\nmodified: {created or day(now())}\n"
            f"layer: knowledge\ntypes: {yaml_list(types)}\ndomains: [work]\n{origin}{linked}"
            f"people: {yaml_list(people)}\nconcepts: {yaml_list(concepts)}\n"
            f"tags: {yaml_list(tags)}\n{extra}{PRIVACY}---\n\n# {note_id}\n\n{body or 'Text.'}\n\n"
            f"## Evidence Trail\n\n- **{created or day(now())}** | started | — first capture\n\n"
            "## Source\n\n- transcript\n"))

    def record(self, record_id: str, *, kind: str = "meeting", source: str | None = None,
               concepts=(), created=None, threads=(), people=(), projects=(),
               body: str = "") -> Path:
        folder = "meetings" if kind == "meeting" else "observations"
        origin = f"source: {source}\n" if source else ""
        linked = f"threads: {yaml_list(threads)}\n" if threads else ""
        return write(self.base / "_records" / folder / f"{record_id}.md", (
            f"---\nid: {record_id}\ntitle: \"{record_id}\"\ncreated: {created or day(now())}\n"
            f"layer: record\nkind: {kind}\n{origin}{linked}people: {yaml_list(people)}\n"
            f"projects: {yaml_list(projects)}\nconcepts: {yaml_list(concepts)}\ntags: [record/{kind}]\n{PRIVACY}---\n\n"
            f"# {record_id}\n\n## Summary\n\n{body or 'A talk about beds and watering.'}\n\n"
            "## Source\n\n- transcript\n"))

    def relative(self, path: Path) -> str:
        return path.relative_to(self.base).as_posix()


# --------------------------------------------------------------------------
# process
# --------------------------------------------------------------------------

def self_review(fixes=(), tradeoffs=()) -> dict:
    return {
        "coverage_manifest": {
            "people": ["Vera — participant"], "topics": ["watering the beds"],
            "decisions": [], "actions": [],
        },
        "fixes_applied": list(fixes),
        "tradeoff_framing_records": list(tradeoffs),
    }


def matcher(concepts=(), new=()) -> dict:
    """The matcher's output format, verbatim from its prompt in the skill."""
    return {
        "concepts": list(concepts),
        "new_concepts": [{"name": name, "type": "theme", "justification": "new"} for name in new],
        "domain_resolutions": [],
        "needs_decision_check": [],
    }


def no_candidates() -> dict:
    return {"no_candidates": True}


def fallback() -> dict:
    return {"fallback": True, "reason": "two answers did not parse"}


class ProcessRun:
    """One `/minder:mem:process` run. `S` is what lay in the inbox at `begin`."""

    def __init__(self, world: World):
        self.w = world
        self.sources: list = []
        self.metric: list = []
        self.records: list = []
        self.notes: list = []
        self.checked = 0

    def drop(self, name: str) -> str:
        write(self.w.base / "_sources/inbox/voice-notes" / name / "transcript.md",
              "Vera: we water the beds in the evening.\n")
        return name

    def drop_flat(self, stem: str) -> str:
        write(self.w.base / "_sources/inbox/notes" / f"{stem}.md", "Water the beds in the evening.\n")
        return stem

    def left_behind(self, name: str, listed: bool = False) -> str:
        """Moved by an earlier run; listed in PROCESSED.md if that run finished it."""
        write(self.w.base / self.path_of(name), "Vera: we water the beds in the evening.\n")
        if listed:
            self.w.append("_system/state/PROCESSED.md",
                          f"| {self.path_of(name)} | {self.w.base.name}/x.md | 2026-01-01 |")
        return name

    def drop_metric(self, date: str) -> str:
        write(self.w.base / "_sources/inbox/garmin" / f"{date}.md",
              f"---\ndate: {date}\nsource: garmin\nstatus: ok\n---\n\n# {date}\n\n- Resting HR: 50\n")
        return date

    def begin(self, *modes: str) -> dict:
        ledger = self.w.begin("process", *modes)
        self.run_id = ledger["run_id"]
        self.batch = batch_id(now())
        self.stamp = iso(now())
        return ledger

    def path_of(self, name: str) -> str:
        flat = f"_sources/processed/notes/{name}.md"
        if (self.w.base / flat).exists():
            return flat
        return f"_sources/processed/voice-notes/{name}/transcript.md"

    def answer_file(self, step: str, name: str) -> Path:
        """The path the orchestrator gives the sub-agent, by the ledger's own item id."""
        owed = (self.w.owed if step in self.w.ledger("process")["owed"] else self.w.owe)(
            "process", step)
        assert name in owed, f"{step} owes {owed}, not {name}"
        folder = self.w.repo / ".scheduler-state/steps/process" / self.run_id / step
        return folder / f"{name}.json"

    def answer(self, step: str, name: str, payload) -> Path:
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        return write(self.answer_file(step, name), text)

    def transcript(self, name: str, *, concepts=("drip_irrigation",), note_types=None,
                   note_id=None, review=None, verdict=None, kind="meeting") -> str:
        """Everything the sub-agent leaves for one transcript; returns the note id."""
        # The orchestrator freezes the lists before it sends the first sub-agent.
        for step in ("self-review", "matcher"):
            self.w.owe("process", step)
        inbox, done = self.w.base / "_sources/inbox", self.w.base / "_sources/processed"
        for item in (f"voice-notes/{name}", f"notes/{name}.md"):
            if (inbox / item).exists():
                shutil.move(str(inbox / item), str(done / item))
        serial = len(self.records) + 1
        record_id = f"{day(now()).replace('-', '')}-{kind}-garden-{serial}"
        self.records.append(self.w.record(
            record_id, kind=kind, source=self.path_of(name), concepts=concepts))
        note_id = note_id or f"{day(now()).replace('-', '')}-insight-garden-{serial}"
        if note_types is not None:
            self.notes.append(self.w.note(
                note_id, types=note_types, source=self.path_of(name), concepts=concepts,
                extra=f"extracted_from: {record_id}\n"))
        self.answer("self-review", name, self_review() if review is None else review)
        self.answer("matcher", name, matcher(concepts) if verdict is None else verdict)
        self.sources.append(name)
        return note_id if note_types is not None else record_id

    def metric_day(self, date: str) -> None:
        shutil.move(str(self.w.base / "_sources/inbox/garmin" / f"{date}.md"),
                    str(self.w.base / "_sources/processed/garmin" / f"{date}.md"))
        self.records.append(write(
            self.w.base / "_records/biometric/garmin" / f"{date}.md",
            f"---\nid: {date}-biometric-garmin\nlayer: record\nkind: biometric\ncreated: {date}\n"
            f"source: _sources/processed/garmin/{date}.md\nconcepts: []\n{PRIVACY}---\n\n# {date}\n"))
        self.metric.append(date)

    def check_decision(self, ref: str, when: dt.datetime | None = None) -> None:
        stamp = iso(when or now())
        self.w.engine(
            "record_decision_run.py", "--kind", "run", "--no-commit",
            "--jsonl", self.w.state / "check-decision-runs.jsonl",
            "--run-id", f"{stamp}-{len(ref):08x}", "--status", "ok",
            "--from-pipeline", "/minder:mem:process", "--situation", "Water in the evening",
            "--record-ref", f"[[{ref}]]", "--tree-size", "1", "--verdict", "aligned")
        self.checked += 1

    def paths(self, listed=None) -> list:
        names = self.sources if listed is None else listed
        return ([self.path_of(name) for name in names]
                + [f"_sources/processed/garmin/{date}.md" for date in self.metric])

    def finish(self, *, listed=None, processed=None, manifest=True, report=True, row=True,
               log=True, considered: int | None = None, noise=()) -> None:
        """Steps 3.9 to 5.5. `listed` / `processed` narrow what each one names."""
        skipped = "".join(f"- SKIPPED (noise): {self.path_of(name)} — a pocket recording\n"
                          for name in noise)
        rows = "\n".join(f"| {path} | {self.w.base.name}/x.md | {day(now())} |"
                         for path in self.paths(processed))
        if rows:
            self.w.append("_system/state/PROCESSED.md", rows)
        if log:
            self.w.prepend("log_process.md", (
                f"## {day(now())} — Processing: garden batch {self.batch}\n\n"
                f"**Sources:** {len(self.paths())}\n**Records created:** {len(self.records)}\n"
                f"**Self-review fixes:** 0\n**Batches:** 1 — {self.batch}\n{skipped}"))
        decisions = [p for p in self.notes if "types: [decision" in read(p)]
        payload = {
            "batch_id": self.batch, "timestamp": self.stamp, "format_version": "2.6",
            "processor": "minder:mem:process",
            "sources_processed": [{"path": path} for path in self.paths(listed)],
            "records": {"created": [{"path": self.w.relative(p), "id": p.stem, **TRIO}
                                    for p in self.records], "updated": []},
            "knowledge_notes": {"created": [
                {"path": self.w.relative(p), "id": p.stem,
                 "types": ["decision"] if p in decisions else ["insight"], **TRIO}
                for p in self.notes], "updated": []},
            "hubs": {"created": [], "updated": []},
            "concepts": {"upserts": []},
            "constitution": {"alignment": {
                "candidates_considered": {"typed_decision":
                                          len(decisions) if considered is None else considered,
                                          "tradeoff_observation": 0},
                "checked": self.checked}},
            "stats": {"sources": len(self.paths())},
        }
        if manifest:
            self.w.manifest(f"{self.batch}-process.json", payload)
        if report:
            write(self.w.state / "batches" / f"{self.batch}-process.md",
                  batch_report(self.batch, self.stamp, self.paths(),
                               [p.stem for p in self.records], [p.stem for p in self.notes]))
        if row:
            self.w.append("_system/state/BATCH_LOG.md", (
                f"| {self.batch} | {self.stamp} | {len(self.paths())} | {len(self.records)} "
                f"| {len(self.notes)} | 0 | 0 | 0 | 0 |"))


def batch_report(batch: str, stamp: str, sources, records, notes) -> str:
    def section(title: str, lines) -> str:
        return f"## {title}\n" + ("\n".join(lines) if lines else "(none)") + "\n\n"

    counts = {"sources": len(sources), "records": len(records), "notes": len(notes)}
    zeros = ("tasks", "events", "threads_opened", "threads_resolved", "clarifications_raised",
             "people_occurrences_appended", "concepts_upserted", "sensitive_entities",
             "concept_type_conflicts", "concept_translations_dropped")
    return (
        f"---\nbatch_id: {batch}\ntimestamp: {stamp}\nprocessor: minder:mem:process\n"
        "format_version: 2.5\n"
        + "".join(f"{key}: {value}\n" for key, value in counts.items())
        + "".join(f"{key}: 0\n" for key in zeros) + "---\n\n"
        + section("Sources Processed", [f"- {path} (voice-notes)" for path in sources])
        + section("Records Created", [f"- [[{r}]] | {r}\n  - People: —\n  - Projects: —"
                                      for r in records])
        + section("Knowledge Notes Created",
                  [f"- [[{n}]] | {n}\n  - Types: insight\n  - Domains: work\n"
                   "  - Evidence Trail: started" for n in notes])
        + section("Tasks Extracted", []) + section("Events Extracted", [])
        + section("People Updates", [])
        + "## Threads\n\n### Opened\n(none)\n\n### Resolved\n(none)\n\n"
        + section("Hubs Updated", []) + section("CLARIFICATIONS Raised", [])
        + section("People Occurrences", []) + section("Concepts Upserted", [])
        + section("Sensitive Entities", []))


# --------------------------------------------------------------------------
# maintain
# --------------------------------------------------------------------------

class MaintainRun:
    def __init__(self, world: World):
        self.w = world
        self.batches: list = []
        self.integrated: set = set()

    def batch(self, minutes_ago: int = 60, records=(), notes=()) -> str:
        """A process batch waiting to be integrated."""
        moment = now() - dt.timedelta(minutes=minutes_ago)
        made = batch_id(moment)
        write(self.w.state / "batches" / f"{made}-process.md",
              batch_report(made, iso(moment), ["_sources/processed/voice-notes/x/transcript.md"],
                           list(records), list(notes)))
        self.w.append("_system/state/BATCH_LOG.md",
                      f"| {made} | {iso(moment)} | 1 | {len(records)} | {len(notes)} | 0 | 0 | 0 | 0 |")
        self.batches.append(made)
        return made

    def begin(self, *modes: str) -> dict:
        return self.w.begin("maintain", *modes)

    def tasks(self, **sections) -> None:
        """TASKS.md with the given ids under each heading."""
        text = f"# Tasks\n\n**Last Updated:** {day(now())}\n\n"
        for title in ("Action", "Waiting", "Delegate", "Someday", "Personal", "Done", "Stale"):
            mark = "x" if title == "Done" else " "
            lines = [f"- [{mark}] Something — [[some-note]] ^{task}"
                     + (" *(no longer needed)*" if title == "Stale" else "")
                     for task in sections.get(title.lower(), ())]
            text += f"---\n\n## {title}\n\n" + ("\n".join(lines) or "_(empty)_") + "\n\n"
        write(self.w.base / "_system/TASKS.md", text)

    def threads(self, *blocks: str, newline: str = "\n") -> None:
        text = (f"---\nid: open-threads\nlayer: system\nmodified: {day(now())}\n---\n\n"
                f"# Open Threads\n\n**Last Updated:** {day(now())}\n"
                f"**Active:** {len(blocks)} | **Resolved:** 0\n\n---\n\n## Active\n\n"
                + "\n".join(blocks) + "\n---\n\n## Resolved\n\n_(empty)_\n")
        path = self.w.state / "OPEN_THREADS.md"
        path.write_bytes(text.replace("\n", newline).encode("utf-8"))

    def hub(self, hub_id: str, conclusion: str = "The pump question was settled with the supplier.",
            question: str = "None.") -> None:
        write(self.w.base / "5_meta/mocs" / f"{hub_id}.md", (
            f"---\nid: {hub_id}\ntitle: \"Hub: {hub_id}\"\nlayer: hub\nstatus: active\n"
            f"hub_kind: domain\nchronological_map_mode: curated\ncreated: {day(OLD)}\n"
            f"modified: {day(OLD)}\ndomains: [work]\ntags: [topic/garden]\n{PRIVACY}---\n\n"
            f"# Hub: {hub_id}\n\n## Текущее понимание\n\nText.\n\n## Ключевые выводы\n\n"
            f"- {conclusion}\n\n## Открытые вопросы\n\n- {question}\n"))

    def program(self, *args) -> subprocess.CompletedProcess:
        script = self.w.base / "_system/scripts/thread_signals.py"
        assert script.is_file(), "_system/scripts/thread_signals.py does not exist"
        return self.w.run(script, *args)

    # `thread_signals.py` has the command line of `lint_scans.py`.
    # One `run` prints the questions of both steps, threads and decisions.
    def scan(self, *options: str) -> dict:
        done = self.program("run", "--root", self.w.base, "--json", *options)
        assert done.returncode == 0, f"{done.stdout}\n{done.stderr}"
        found: dict = {"questions": [], "findings": [], "remaining": 0}

        def count(left) -> int:
            """`remaining` as a number, a list of what is left, or either of them by kind."""
            if isinstance(left, dict):
                return sum(map(count, left.values()))
            return len(left) if isinstance(left, list) else int(left or 0)

        def walk(node) -> None:
            if isinstance(node, dict):
                found["remaining"] += count(node.get("remaining"))
                if "id" in node and "ask" in node:
                    found["questions"].append(node)
                elif "class" in node and "subject" in node:
                    found["findings"].append(node)
                else:
                    for value in node.values():
                        walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)

        walk(json.loads(done.stdout))
        return found

    def judge(self, answers: list) -> subprocess.CompletedProcess:
        path = write_json(self.w.repo / ".scheduler-state/tmp/answers.json", answers)
        return self.program("judge", "--root", self.w.base, "--file", path)

    @staticmethod
    def answers(scan: dict, skip: str | None = None) -> list:
        """An answer to every question but the ones about `skip`."""
        return [{"id": question["id"],
                 "verdict": "alone" if about(question, "-decision-") else "clear",
                 "evidence": "Nothing in the notes of these days speaks of the same thing."}
                for question in scan["questions"] if not (skip and about(question, skip))]

    def judge_all(self) -> None:
        answers = self.answers(self.scan())
        if answers:
            done = self.judge(answers)
            assert done.returncode == 0, f"{done.stdout}\n{done.stderr}"

    def integrate(self, batch: str, *, log=True, manifest=True) -> None:
        """Steps 6.5 and 6.6 for one batch."""
        self.integrated.add(batch)
        if log:
            self.w.prepend("log_maintenance.md", (
                f"## {iso(now())} | maintain | by: minder:mem:maintain | batch: {batch}\n\n"
                "### Updates\n- Threads: +0 opened, 0 existing threads received new batch-records "
                "(via Source+back-ref merge), 0 closed (closure is manual — see Suggestions)\n"
                "- CURRENT_CONTEXT.md: pending (regenerated post-loop; see last-batch entry for "
                "confirmation)\n- INDEX.md: pending (regenerated post-loop; see last-batch entry "
                "for confirmation)\n\n### Auto-Fixes\n- (none — maintain does not auto-fix, "
                "suggest-only)\n\n### Suggestions → CLARIFICATIONS\n- 0 items raised\n\n"
                "### Errors / Warnings\n- (none)\n"))
        if manifest:
            self.w.manifest(f"{batch}-maintain.json", {
                "batch_id": batch, "timestamp": iso(now()), "format_version": "2.6",
                "processor": "minder:mem:maintain", "hubs": {"created": [], "updated": []},
                "threads_opened": [], "threads_resolved": [], "stats": {"batches": 1}})

    def memory(self) -> list:
        """The lines of maintain-judgements.jsonl, oldest first."""
        path = self.w.state / "maintain-judgements.jsonl"
        return [json.loads(line) for line in read(path).splitlines()] if path.is_file() else []

    def close(self) -> Verdict:
        """The rest of the run, whatever its questions got for an answer."""
        for batch in self.batches:
            if batch not in self.integrated:
                self.integrate(batch)
        self.post_loop()
        self.w.owe_rest("maintain")
        return self.w.verify("maintain")

    def next(self, records=(), notes=()) -> dict:
        """The next run: this one is closed, a new batch waits. What it prints."""
        self.close().complete()
        self.batch(60 - len(self.batches), records, notes)
        self.begin()
        self.w.owe("maintain", "threads")
        self.w.owe("maintain", "patterns")
        return self.scan()

    def post_loop(self, skip: str | None = None) -> None:
        """Steps 7 to 8: every render but `skip`, then the patch of the last entry.

        `skip="all"` renders nothing and still writes the patch, as a run would
        that only says it did the work."""
        if skip not in ("CURRENT_CONTEXT.md", "all"):
            self.w.current_context()
        for name, command in RENDERS.items():
            if skip not in (name, "all"):
                self.w.engine(*command)
        log = self.w.state / "log_maintenance.md"
        text = read(log)
        for view in ("CURRENT_CONTEXT.md", "INDEX.md"):
            if view != skip:
                text = text.replace(
                    f"{view}: pending (regenerated post-loop; see last-batch entry for confirmation)",
                    f"{view}: regenerated (generated: {iso(now())})", 1)
        trace = "" if skip == "all" else ("- principle-candidates.jsonl: +0 (no recurring rationale patterns)\n"
                 "- hub-cognitive-model.md: skipped (hub not found) — "
                 "cognitive-model-hub-render-skipped\n"
                 "- TAGS.md: no-change\n- HUB_INDEX.md: no-change\n")
        write(log, text.replace("\n### Auto-Fixes", f"{trace}\n### Auto-Fixes", 1))


def about(entry: dict, name: str) -> bool:
    """Whether a printed question or finding is about `name`, whichever field says so."""
    return name in json.dumps(entry, ensure_ascii=False)


def thread(thread_id: str, *, age_days: int, today: str, tasks=None, hub=None,
           people=("vera-lind",)) -> str:
    since = dt.date.fromisoformat(today) - dt.timedelta(days=age_days)
    lines = [f"### {thread_id}: Waiting for a reply\n", "- Status: waiting-for-response",
             f"- Since: {since.isoformat()}", f"- People: {', '.join(people)}",
             "- Source: [[20260101-meeting-first-talk]]",
             "- Context: We asked and nobody has answered yet."]
    if tasks is not None:
        lines.append(f"- Related Tasks: {', '.join(tasks)}")
    if hub is not None:
        lines.append(f"- hub: [[{hub}]]")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# roles
# --------------------------------------------------------------------------

class RolesRun:
    def __init__(self, world: World):
        self.w = world

    def role(self, role_id: str, cadence: str = "daily", status: str = "active") -> str:
        write(self.w.base / "_system/roles" / role_id / "role.md", (
            f"---\nid: {role_id}\nname: Садовник\ncadence: {cadence}\nstatus: {status}\n---\n\n"
            "## Задача\n\nПроверь полив.\n"))
        return role_id

    def log(self, role_id: str, outcome: str, note: str = "a note",
            when: dt.datetime | None = None) -> None:
        done = self.w.run(self.w.base / "_system/scripts/roles_run.py", "log",
                          "--base", self.w.base, "--role", role_id, "--outcome", outcome,
                          "--ms", "1000", "--note", note, "--ts", iso(when or now()))
        assert (done.returncode, done.stdout) == (0, ""), f"{done.stdout}\n{done.stderr}"

    def command(self, verb: str, role_id: str) -> subprocess.CompletedProcess:
        """`role-begin` or `context`, as the runner calls them before a dispatch."""
        return self.w.run(self.w.base / "_system/scripts/roles_run.py", verb,
                          "--base", self.w.base, "--repo", self.w.repo, "--role", role_id)

    def frame(self) -> None:
        for name in ("_run-frame.md", "_minder.md"):
            write(self.w.base / "_system/roles" / name, read(ENGINE_BASE / "_system/roles" / name))


# --------------------------------------------------------------------------
# agent-lens
# --------------------------------------------------------------------------

class LensRun:
    def __init__(self, world: World):
        self.w = world
        self.made: list = []

    def lens(self, lens_id: str, status: str = "active") -> str:
        write(self.w.base / "_system/registries/lenses" / lens_id / "prompt.md", (
            f"---\nid: {lens_id}\nname: {lens_id}\ntype: mechanical\ninput_type: records\n"
            f"cadence: daily\ncadence_anchor: monday\nself_history: longitudinal\n"
            f"status: {status}\n---\n\n# {lens_id}\n\nLook at the beds.\n"))
        return lens_id

    def result(self, lens_id: str, status: str, *, output: bool = True,
               when: dt.datetime | None = None) -> None:
        moment = when or now()
        rel = f"_system/agent-lens/{lens_id}/{day(moment)}.md"
        if status == "ok" and output:
            write(self.w.base / rel, (
                f"---\nid: {lens_id}-{day(moment)}\nlens_id: {lens_id}\n"
                f"run_at: {iso(moment)}\nstatus: ok\n---\n\n# {lens_id}\n\nThe beds are dry.\n"))
        self.w.append("_system/state/agent-lens-runs.jsonl", json.dumps({
            "lens_id": lens_id, "run_at": iso(moment), "status": status,
            "hits": 1 if status == "ok" else 0, "mode": "all-due",
            "output_path": rel if status == "ok" else None,
            "rejection_reason": "no evidence" if status == "rejected" else None,
            "duration_seconds": 5}, ensure_ascii=False))
        if status == "ok":
            self.made.append((lens_id, moment, rel))

    def finish(self, *, without: str | None = None) -> None:
        """The tick's log block and manifest, `without` one lens's entry."""
        stamp = now()
        self.w.prepend("log_agent_lens.md",
                       f"## {iso(stamp).replace('T', ' ')} — agent-lens run\n\n- ran: all due\n")
        entries = [{
            "id": f"lens-obs-{lens}-{day(moment).replace('-', '')}", "lens_name": lens,
            "observed_on": day(moment), "generated_by_lens_run": iso(moment), "path": rel,
            "checksum_sha256": "0" * 64, **TRIO}
            for lens, moment, rel in self.made if lens != without]
        if self.made:
            self.w.manifest(f"{batch_id(stamp)}-agent-lens.json", {
                "batch_id": batch_id(stamp), "timestamp": iso(stamp), "format_version": "2.6",
                "processor": "minder:mem:agent-lens",
                "tier2_objects": {"lens_observation": {"upserts": entries}},
                "stats": {"lenses_run": len(self.made)}})


# --------------------------------------------------------------------------
# content
# --------------------------------------------------------------------------

class ContentRun:
    LEDGER = "_system/state/content-pipeline-state.json"

    def __init__(self, world: World):
        self.w = world

    def theme(self, slug: str, notes: int = 2) -> str:
        """A hub with content notes; the real renderer puts it on the map."""
        hub = f"hub-{slug}"
        MaintainRun(self.w).hub(hub)
        for index in range(notes):
            self.grow(slug, index)
        return hub

    def grow(self, slug: str, index: int) -> None:
        self.w.note(f"20260101-insight-{slug}-{index}", body=f"See [[hub-{slug}]].",
                    extra="content_potential: high\ncontent_type: insight\n")
        self.w.engine("render_content_map.py")

    def ripeness(self, hub: str) -> dict:
        found = re.search(rf"^### \[\[{re.escape(hub)}\]\].*ripeness ([\d.]+) · (\d+) note",
                          read(self.w.base / "_system/views/CONTENT_MAP.md"), re.MULTILINE)
        assert found, f"fixture: {hub} is not on the map"
        return {"note_count": int(found.group(2)), "score": float(found.group(1))}

    def synthesis(self, *hubs, when: dt.datetime | None = None) -> None:
        """This week's candidates: a hub each, or a hub with the verdict on it."""
        date = day(when or now())
        chosen = [(one, "strengthened") if isinstance(one, str) else one for one in hubs]
        blocks = "".join(
            f"## Candidate {number} — {hub} · single-theme\n\n**Verdict:** {verdict}\n"
            f"**theme_ids:** [{hub}]\n**Ripeness:** ready\n\nThe argument.\n\n"
            for number, (hub, verdict) in enumerate(chosen, 1))
        path = write(self.w.base / "_system/agent-lens/content-synthesis" / f"{date}.md", (
            f"---\nid: content-synthesis-{date}\nlens_id: content-synthesis\n"
            f"run_at: {iso(when or now())}\nstatus: ok\n---\n\n# Content synthesis\n\n{blocks}"))
        if when:
            os.utime(path, (when.timestamp(), when.timestamp()))

    def drafts(self) -> list:
        return json.loads(read(self.w.base / self.LEDGER))["drafts"]

    def put(self, entry: dict) -> None:
        state = json.loads(read(self.w.base / self.LEDGER))
        state["drafts"] = [d for d in state["drafts"] if d["draft_id"] != entry["draft_id"]]
        state["drafts"].append(entry)
        write_json(self.w.base / self.LEDGER, state)

    def draft(self, hub: str, when: dt.datetime | None = None, angle: str = "") -> dict:
        """The maintainer writes a draft (or writes it again) and its ledger entry."""
        slug = hub[len("hub-"):] + angle
        rel = f"6_posts/drafts/20260101-draft-{slug}.md"
        path = write(self.w.base / rel, (
            f"---\nid: 20260101-draft-{slug}\nstatus: auto\ntheme_ids: [{hub}]\n---\n\n"
            f"# {slug}\n\nWritten at {iso(when or now())}.\n"))
        entry = {
            "draft_id": slug, "theme_ids": [hub], "last_surfaced": day(when or now()),
            "last_surfaced_ripeness": {hub: self.ripeness(hub)}, "draft_path": rel,
            "draft_status": "auto", "owner_touched": False, "new_insight_available": False,
            "last_auto_hash": self.w.engine("content_draft_hash.py", path).strip(),
            "published_post_ids": []}
        self.put(entry)
        return entry


# --------------------------------------------------------------------------
# lint, the steps without a letter
# --------------------------------------------------------------------------

class LintRun:
    """What `/minder:mem:lint` leaves besides the results of its lettered checks."""

    def __init__(self, world: World):
        self.w = world
        old = days_ago(4)
        self.daily = world.state / "lint-context/daily"
        self.monthly = world.state / "lint-context/monthly"
        first = now().date().replace(day=1)
        self.last_month = (first - dt.timedelta(days=1)).strftime("%Y-%m")
        before = (first - dt.timedelta(days=1)).replace(day=1) - dt.timedelta(days=1)
        write(self.daily / f"{day(old)}.md", "# Day\n")
        write(self.monthly / f"{before.strftime('%Y-%m')}.md", "# Month\n")
        write(world.state / "last-resolve-tick.txt", iso(old) + "\n")
        self.log_entry(old)
        self.manifest(old)

    def log_entry(self, moment: dt.datetime) -> None:
        self.w.prepend("log_lint.md", (
            f"## {iso(moment)} | lint | by: minder:mem:lint | batch: "
            f"lint-{day(moment).replace('-', '')}-001 | manifest: {batch_id(moment)}\n\n"
            "### Auto-fixes\n- (none)\n"))

    def manifest(self, moment: dt.datetime) -> None:
        self.w.manifest(f"{batch_id(moment)}-lint.json", {
            "batch_id": batch_id(moment), "timestamp": iso(moment), "format_version": "2.6",
            "processor": "minder:mem:lint", "stats": {"scans": 1}})

    def scans(self, *args) -> subprocess.CompletedProcess:
        done = self.w.run(self.w.base / "_system/scripts/lint_scans.py", *args, "--root", self.w.base)
        assert done.returncode == 0, f"{done.stdout}\n{done.stderr}"
        return done

    def questions(self, scan: str) -> list:
        """What one check asks, run by itself."""
        return json.loads(self.scans("run", "--json", "--only", scan).stdout)["questions"]

    def judge(self, question: dict, verdict: str) -> None:
        path = write_json(self.w.repo / ".scheduler-state/tmp/lint-answers.json", [
            {"id": question["id"], "verdict": verdict, "evidence": "Nobody wrote about it since."}])
        self.scans("judge", "--file", path)

    def queue(self) -> str:
        return read(self.w.state / "CLARIFICATIONS.md")

    def lens_output(self) -> None:
        """Something for the nightly resolver, so its early exit does not hold."""
        write(self.w.base / "_system/agent-lens/quiet-corners" / f"{day(now())}.md",
              f"---\nid: quiet-corners\nrun_at: {iso(now())}\nstatus: ok\n---\n\nText.\n")

    def night(self, skip: str = "") -> set:
        """The whole night but `skip`; the ids of the steps verify calls missing,
        without the lettered checks, which have their own suite."""
        self.w.begin("lint")
        if skip != "regeneration":
            # Of all the views of a regeneration, the step is proven by this one.
            self.w.engine("gen_constitution_index.py")
        for ago in (3, 2, 1):
            if skip != f"day-{ago}":
                write(self.daily / f"{day(days_ago(ago))}.md", "# Day\n")
        # The owner's calendar may already be one day ahead of UTC.
        yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
        if skip != "day-1":
            write(self.daily / f"{yesterday}.md", "# Day\n")
        if skip != "month":
            write(self.monthly / f"{self.last_month}.md", "# Month\n")
        if skip != "auto-resolve":
            write(self.w.state / "last-resolve-tick.txt", iso(now()) + "\n")
        if skip != "publish":
            self.scans("publish")
        if skip != "log":
            self.log_entry(now())
        if skip != "manifest":
            self.manifest(now())
        self.w.owe_rest("lint")
        return {step for step in self.w.verify("lint").missing if not LETTERED.match(step)}


# --------------------------------------------------------------------------
# the pytest fixture; a suite imports `make_world`
# --------------------------------------------------------------------------

_ENGINES: dict = {}


@pytest.fixture
def make_world(tmp_path_factory):
    def make(base_name: str = DEFAULT_BASE, processes: bool = False) -> World:
        # Kept here and not in a session fixture, which every importing suite
        # would build for itself.
        if base_name not in _ENGINES:
            _ENGINES[base_name] = Engine(tmp_path_factory.mktemp("engine"), base_name)
        engine = _ENGINES[base_name]
        engine.reset()
        return World(engine.repo, engine.base, processes)

    return make
