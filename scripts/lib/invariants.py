#!/usr/bin/env python3
"""The invariant registry — every check the engine runs over its own tree, declared once.

Failure it prevents. A check that is listed in several places — a CI workflow
step, the release's gate list, a doc's "run these before you finish" block —
drifts: one copy gains a gate the others never learn about, a gate is retired
in one and keeps running in another, and nothing reports the divergence. A
check that exists only in CI cannot be run before a push; a check that exists
only in a doc runs on goodwill and quietly stops. This module is the one home,
and `scripts/verify.py`, `scripts/release_engine.py`, the composition check and
CI all read it at call time instead of restating it.

Two tables, at the bottom of the file:

- `INVARIANTS` — one row per invariant. `status` is `active` (it runs) or
  `pending` (the PR named by `pr` activates it; `verify` lists it as
  `pending (PR n)` and never as passing). `scope` says which tree it means
  something in: `authoring` (the repository the engine is authored in,
  recognised by its strip-seed template sources), `released` (an assembled
  skeleton or a user's clone) or `both`. `release_phase` says whether the
  release runs it over the source before copying (`pre-copy`), over the
  assembled tree after copying (`assembled`), or not by phase (`none` — the
  release still runs every active `both`-scope row over the assembled tree).
  `fast: false` rows are skipped by `verify --fast`, which then says it is not
  closure evidence. `red_test` names the pytest test that plants the defect and
  proves the row turns red. A row of kind `elsewhere` declares a check that is
  not a `verify` invariant and says where it runs and why.
- `PRINTS` — one row per growth print. A print compares this change against
  the merge base with `origin/main` and never changes an exit code; a print
  whose subject does not exist yet says which PR brings it.

The adapter protocol. Every active row's `run(root)` returns
`Result(status, reason, details)` with `status` one of `green`, `red`,
`could_not_run`; `reason` is required for the last two. A gate script answers
by exit code alone — `0` green, `1` red (a real violation), `2` could not run
with the reason on stderr — and its adapter maps that; any other exit, a
missing script, a missing dependency or a timeout is could-not-run, never
green. "Could not look" is not "clean".

Stdlib only, Python 3.9: `verify` runs in users' clones, where nothing but a
stock interpreter is guaranteed.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from lib.manifest import MAINTAINER_SKILLS_REL as _MAINTAINER_SKILLS_REL
from lib.manifest import MAINTAINER_LAYER_REL as _MAINTAINER_LAYER_REL

GREEN = "green"
RED = "red"
COULD_NOT_RUN = "could_not_run"
STATUSES = (GREEN, RED, COULD_NOT_RUN)

ACTIVE = "active"
PENDING = "pending"
ELSEWHERE = "elsewhere"

AUTHORING = "authoring"
RELEASED = "released"
BOTH = "both"

PHASE_NONE = "none"
PRE_COPY = "pre-copy"
ASSEMBLED = "assembled"

# Seconds a gate may take before it counts as unable to finish. Generous on
# purpose: a timeout is reported as could-not-run, so a slow machine costs a
# re-run, never a false green.
DEFAULT_TIMEOUT = 900
SLOW_TIMEOUT = 3600

# pytest's documented exit codes beyond pass/fail. Each means the suite did not
# give a verdict, so none of them can read as red or as green.
_PYTEST_NO_VERDICT = {
    2: "pytest was interrupted (a collection error or a keyboard interrupt)",
    3: "pytest hit an internal error",
    4: "pytest was invoked wrongly (usage error)",
    5: "pytest collected no tests — an empty suite proves nothing",
}


# --------------------------------------------------------------------------- #
# Row types
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Result:
    """One adapter's answer. A non-green answer always says why."""

    status: str
    reason: Optional[str] = None
    details: str = ""

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"Result.status must be one of {STATUSES}, got {self.status!r}")
        if self.status != GREEN and not (self.reason or "").strip():
            raise ValueError(f"a {self.status} Result needs a reason")


@dataclass(frozen=True)
class Invariant:
    """One row of `INVARIANTS`. `script` names the gate script the row runs, so the
    composition check can tell every `scripts/check_*.py` has its row; `where` is
    the declaration of a row of kind `elsewhere`; `maintainer_layer` marks a row
    that asks something only a tree holding the maintainer layer has
    (`lib.manifest.holds_maintainer_layer`) — not applicable in any other tree."""

    id: str
    title: str
    status: str
    pr: int
    scope: str
    run: Optional[Callable[[Path], Result]]
    red_test: Optional[str]
    release_phase: str = PHASE_NONE
    fast: bool = True
    kind: str = "invariant"
    script: Optional[str] = None
    where: str = ""
    maintainer_layer: bool = False


@dataclass(frozen=True)
class Print:
    """One row of `PRINTS`. `provider(root, merge_base_commit_id) -> str`.
    `local` prints run only under `verify --local` (machine state, maintainer only)."""

    id: str
    subject: str
    status: str
    pr: int
    provider: Optional[Callable[[Path, Optional[str]], str]]
    local: bool = False


@dataclass(frozen=True)
class Option:
    """A `verify` option beyond the row runner: its flag, the PR that brings it,
    what it does. `OPTIONS` holds the live ones, `PENDING_OPTIONS` those whose
    subject arrives in a later PR (listed, never run)."""

    flag: str
    pr: int
    subject: str


# --------------------------------------------------------------------------- #
# Adapters
# --------------------------------------------------------------------------- #

def _clean_env() -> Dict[str, str]:
    """The environment a gate runs in. `MINDER_MEMORY_BASE` would point a gate at
    another base than the tree it is asked about, so it never passes through."""
    env = {k: v for k, v in os.environ.items() if k != "MINDER_MEMORY_BASE"}
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _last_line(text: str) -> str:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    return lines[-1] if lines else ""


def _run_python(root: Path, argv: List[str], *, cwd: Path, timeout: int,
                label: str) -> Tuple[Optional[subprocess.CompletedProcess], Optional[Result]]:
    try:
        proc = subprocess.run(
            [sys.executable, *argv], cwd=str(cwd), capture_output=True,
            encoding="utf-8", errors="replace", timeout=timeout, env=_clean_env(),
        )
    except subprocess.TimeoutExpired:
        return None, Result(COULD_NOT_RUN, f"{label} did not finish within {timeout} s")
    except OSError as exc:
        return None, Result(COULD_NOT_RUN, f"{label} could not start: {exc}")
    return proc, None


def _gate(script: str, *args: str, root_flag: bool = False,
          timeout: int = DEFAULT_TIMEOUT) -> Callable[[Path], Result]:
    """An adapter running the TREE's own `script` (repository-relative) by the
    exit-code protocol. Running the tree's own copy is what makes `verify` in a
    throwaway copy, or over an assembled skeleton, check that tree and nothing
    else."""

    def run(root: Path) -> Result:
        root = Path(root)
        path = root / script
        if not path.is_file():
            return Result(COULD_NOT_RUN, f"{script} is not in this tree")
        argv = [str(path), *args]
        if root_flag:
            argv += ["--root", str(root)]
        proc, failed = _run_python(root, argv, cwd=root, timeout=timeout, label=script)
        if failed is not None:
            return failed
        output = (proc.stdout + proc.stderr).strip()
        if proc.returncode == 0:
            return Result(GREEN, None, output)
        if proc.returncode == 1:
            return Result(RED, _last_line(proc.stdout) or _last_line(proc.stderr)
                          or f"{script} reported a violation", output)
        if proc.returncode == 2:
            return Result(COULD_NOT_RUN, _last_line(proc.stderr) or _last_line(proc.stdout)
                          or f"{script} could not run", output)
        return Result(COULD_NOT_RUN, f"{script} exited {proc.returncode}, outside the "
                      f"0/1/2 protocol: {_last_line(proc.stderr) or _last_line(proc.stdout)}",
                      output)

    return run


def _pytest(tests_rel: str, cwd_rel: str) -> Callable[[Path], Result]:
    """An adapter running one pytest suite of the tree: `0` green, `1` red,
    `2`–`5` could not run (no verdict), anything else could not run."""

    def run(root: Path) -> Result:
        root = Path(root)
        tests = root / tests_rel
        cwd = root / cwd_rel
        if not tests.is_dir():
            return Result(COULD_NOT_RUN, f"{tests_rel}/ is not in this tree")
        if importlib.util.find_spec("pytest") is None:
            return Result(COULD_NOT_RUN, f"pytest is not installed for {sys.executable} "
                          "(pip install -r zettelkasten/_system/scripts/requirements.txt)")
        rel_to_cwd = os.path.relpath(str(tests), str(cwd))
        proc, failed = _run_python(
            root, ["-m", "pytest", rel_to_cwd, "-q", "-p", "no:cacheprovider"],
            cwd=cwd, timeout=SLOW_TIMEOUT, label=f"pytest {tests_rel}")
        if failed is not None:
            return failed
        output = (proc.stdout + proc.stderr).strip()
        if proc.returncode == 0:
            return Result(GREEN, None, output)
        if proc.returncode == 1:
            return Result(RED, _last_line(proc.stdout) or "pytest reported failures", output)
        reason = _PYTEST_NO_VERDICT.get(proc.returncode,
                                        f"pytest exited {proc.returncode}")
        return Result(COULD_NOT_RUN, f"{reason}: {_last_line(proc.stdout)}".rstrip(": "), output)

    return run


# The maintainer test directories `maintainer-tests` runs, and the switch that
# would turn on the fleet harness's slow end-to-end tests: those build releases
# and drive installers for minutes, and run in the fleet workflow, never here.
# The suite's two directories are always part of an authoring tree; the
# maintainer-only skills directory holds one `tests/` directory per skill, and a
# skill without one is missing, named — a skill whose tests nobody runs would
# otherwise leave the row green over code no check has looked at.
_MAINTAINER_TEST_DIRS = ("maintainer/suite/tests", "maintainer/suite/crossing/tests",
                         _MAINTAINER_SKILLS_REL)
_FLEET_SLOW_SWITCH = "MINDER_FLEET_SLOW"


def _maintainer_test_runs(root: Path) -> Tuple[List[str], List[str]]:
    """(test directories to run, directories missing). A suite directory missing
    is missing; the skills directory expands to each skill's `tests/`, missing
    when a skill has none."""
    runs: List[str] = []
    missing: List[str] = []
    for tests_rel in _MAINTAINER_TEST_DIRS:
        if tests_rel == _MAINTAINER_SKILLS_REL:
            skills = root / tests_rel
            if skills.is_dir():
                for skill in sorted(p for p in skills.iterdir() if p.is_dir()
                                    and not p.name.startswith((".", "__"))):
                    rel = f"{tests_rel}/{skill.name}/tests"
                    (runs if (root / rel).is_dir() else missing).append(rel)
            continue
        (runs if (root / tests_rel).is_dir() else missing).append(tests_rel)
    return runs, missing


def _maintainer_pytest(root: Path) -> Result:
    """Each maintainer test directory in its own pytest process (each carries
    its own `conftest`), the slow tests never enabled. A failure in any present
    directory is red; otherwise a missing suite directory, or a run without a
    verdict, is could-not-run."""
    root = Path(root)
    if importlib.util.find_spec("pytest") is None:
        return Result(COULD_NOT_RUN, f"pytest is not installed for {sys.executable} "
                      "(pip install -r zettelkasten/_system/scripts/requirements.txt)")
    env = {k: v for k, v in _clean_env().items() if k != _FLEET_SLOW_SWITCH}
    red: List[str] = []
    outputs: List[str] = []
    runs, missing = _maintainer_test_runs(root)
    no_verdict: List[str] = [f"{rel}/ is not in this tree" for rel in missing]
    for tests_rel in runs:
        tests = root / tests_rel
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", str(tests), "-q", "-p", "no:cacheprovider"],
                cwd=str(tests), capture_output=True, encoding="utf-8", errors="replace",
                timeout=SLOW_TIMEOUT, env=env)
        except subprocess.TimeoutExpired:
            no_verdict.append(f"pytest {tests_rel} did not finish within {SLOW_TIMEOUT} s")
            continue
        except OSError as exc:
            no_verdict.append(f"pytest {tests_rel} could not start: {exc}")
            continue
        outputs.append(f"--- {tests_rel}\n" + (proc.stdout + proc.stderr).strip())
        if proc.returncode == 1:
            red.append(f"{tests_rel}: {_last_line(proc.stdout) or 'pytest reported failures'}")
        elif proc.returncode != 0:
            reason = _PYTEST_NO_VERDICT.get(proc.returncode, f"pytest exited {proc.returncode}")
            no_verdict.append(f"{tests_rel}: {reason}: {_last_line(proc.stdout)}".rstrip(": "))
    details = "\n".join(outputs)
    if red:
        return Result(RED, "; ".join(red), details)
    if no_verdict:
        return Result(COULD_NOT_RUN, "; ".join(no_verdict), details)
    return Result(GREEN, None, details)


def _git_out(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
        capture_output=True, check=True,
    ).stdout.decode("utf-8", "replace")


def _git_bytes(root: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(root), *args],
        capture_output=True, check=True,
    ).stdout


def _extract_tar(data: bytes, dest: Path) -> None:
    """Extract a `git archive` tar. The `data` filter (refusing absolute paths and
    links out of `dest`) is used wherever this Python has it."""
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(str(dest), filter="data")
        else:
            tar.extractall(str(dest))


def _regen_smoke(root: Path) -> Result:
    """`regen_all` over an archive of the committed `zettelkasten/` — a smoke, not a
    diff check: red only when it exits non-zero. It regenerates a throwaway
    extraction, never the tree it checks."""
    root = Path(root)
    if importlib.util.find_spec("yaml") is None:
        return Result(COULD_NOT_RUN, f"PyYAML is not installed for {sys.executable}")
    try:
        archive = _git_bytes(root, "archive", "--format=tar", "HEAD", "--", "zettelkasten")
    except FileNotFoundError:
        return Result(COULD_NOT_RUN, "git is not available")
    except subprocess.CalledProcessError as exc:
        return Result(COULD_NOT_RUN, "cannot archive HEAD's zettelkasten/: "
                      + (exc.stderr or b"").decode("utf-8", "replace").strip())
    tmp = Path(tempfile.mkdtemp(prefix="minder-regen-smoke-"))
    try:
        _extract_tar(archive, tmp)
        base = tmp / "zettelkasten"
        script = base / "_system" / "scripts" / "regen_all.py"
        if not script.is_file():
            return Result(COULD_NOT_RUN, "zettelkasten/_system/scripts/regen_all.py is not at HEAD")
        env = _clean_env()
        env["MINDER_MEMORY_BASE"] = str(base)
        try:
            proc = subprocess.run([sys.executable, str(script)], cwd=str(base),
                                  capture_output=True, encoding="utf-8", errors="replace",
                                  timeout=DEFAULT_TIMEOUT, env=env)
        except subprocess.TimeoutExpired:
            return Result(COULD_NOT_RUN, f"regen_all did not finish within {DEFAULT_TIMEOUT} s")
        output = (proc.stdout + proc.stderr).strip()
        if proc.returncode == 0:
            return Result(GREEN, None, output)
        return Result(RED, f"regen_all exited {proc.returncode} on HEAD: "
                      f"{_last_line(proc.stderr) or _last_line(proc.stdout)}", output)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --------------------------------------------------------------------------- #
# Growth prints
# --------------------------------------------------------------------------- #
# Each print measures a metric over the current tree and over the merge-base
# tree (a `git archive` extraction of the canon surfaces, made once per run and
# removed by `release_snapshots`), and reports the growth. A print never fails.

# The surfaces every print reads, extracted once from the merge base.
_SNAPSHOT_PATHS = (
    "AGENTS.md", "README.template.md", "CONTRIBUTING.md",
    "dev", "docs", "integrations", "scripts",
    "zettelkasten/_system/docs", "zettelkasten/_system/scripts",
    "zettelkasten/_system/roles/_run-frame.md", "zettelkasten/_system/registries/lenses",
    "zettelkasten/5_meta/PROCESSING_PRINCIPLES.md", "zettelkasten/5_meta/CONCEPT.md",
    "zettelkasten/0_constitution/CONSTITUTION.md",
)
_SNAPSHOTS: Dict[Tuple[str, str], Path] = {}


def base_snapshot(root: Path, base: str) -> Path:
    """The merge-base tree's canon surfaces, extracted into a temp dir (cached)."""
    key = (str(Path(root).resolve()), base)
    if key in _SNAPSHOTS:
        return _SNAPSHOTS[key]
    present = []
    for rel in _SNAPSHOT_PATHS:
        probe = subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{base}:{rel}"],
                               capture_output=True)
        if probe.returncode == 0:
            present.append(rel)
    tmp = Path(tempfile.mkdtemp(prefix="minder-verify-base-"))
    if present:
        data = _git_bytes(root, "archive", "--format=tar", base, "--", *present)
        _extract_tar(data, tmp)
    _SNAPSHOTS[key] = tmp
    return tmp


def release_snapshots() -> None:
    """Remove every merge-base extraction this process made."""
    for path in list(_SNAPSHOTS.values()):
        shutil.rmtree(path, ignore_errors=True)
    _SNAPSHOTS.clear()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _files(root: Path, rel: str, pattern: str) -> List[Path]:
    base = root / rel
    if base.is_file():
        return [base]
    if not base.is_dir():
        return []
    return sorted(p for p in base.rglob(pattern) if p.is_file() and "__pycache__" not in p.parts)


def _delta(now: int, before: int, unit: str = "") -> str:
    sign = "+" if now >= before else "-"
    return f"{now}{unit} ({sign}{abs(now - before)}{unit} vs base)"


def _section_bytes(text: str, heading_word: str) -> Optional[int]:
    """Bytes of the first Markdown section whose heading contains `heading_word`,
    up to the next heading of the same or a higher level."""
    lines = text.splitlines(keepends=True)
    start = level = None
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if not m:
            continue
        if start is None and heading_word.lower() in m.group(2).lower():
            start, level = i, len(m.group(1))
            continue
        if start is not None and len(m.group(1)) <= level:
            return len("".join(lines[start:i]).encode("utf-8"))
    if start is None:
        return None
    return len("".join(lines[start:]).encode("utf-8"))


_ENTRY_FILES = ("AGENTS.md",)
_GLOBAL_CORE = "integrations/claude-code/rules"


def _print_sizes(root: Path, base: Optional[str]) -> str:
    """Design-estimate sizes: each entry point, the Authorship section, the global core."""
    before = base_snapshot(root, base)
    parts = []
    for rel in _ENTRY_FILES:
        now = root / rel
        if not now.is_file():
            parts.append(f"{rel} n/a — not in this tree")
            continue
        old = before / rel
        parts.append(f"{rel} {_delta(now.stat().st_size, old.stat().st_size if old.is_file() else 0, ' B')}")
    section_now = _section_bytes(_read(root / "AGENTS.md"), "Authorship")
    if section_now is None:
        parts.append("Authorship section n/a — AGENTS.md has no Authorship section")
    else:
        section_before = _section_bytes(_read(before / "AGENTS.md"), "Authorship") or 0
        parts.append(f"Authorship section {_delta(section_now, section_before, ' B')}")
    core_now = sum(p.stat().st_size for p in _files(root, _GLOBAL_CORE, "*.md"))
    core_before = sum(p.stat().st_size for p in _files(before, _GLOBAL_CORE, "*.md"))
    parts.append(f"global core ({_GLOBAL_CORE}/) {_delta(core_now, core_before, ' B')}")
    return "; ".join(parts)


_CODEX_FILES = ("AGENTS.override.md", "AGENTS.md")


def _check_canon():
    """`scripts/check_canon.py` of this tree: the canon's readers (the chain
    arithmetic, the part kinds, the closure and router rows) have their one home
    there, and the prints ask it rather than restate it."""
    scripts = str(Path(__file__).resolve().parents[1])
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import check_canon  # noqa: PLC0415
    return check_canon


def changed_paths(root: Path, base: str) -> List[str]:
    """Every path changed since the merge base: committed, staged, unstaged
    (deletions included), and untracked files git does not ignore."""
    diff = _git_out(root, "diff", "--name-only", "-z", base, "--")
    untracked = _git_out(root, "ls-files", "-z", "--others", "--exclude-standard")
    return sorted({p for p in (diff + "\0" + untracked).split("\0") if p})


def _codex_chain(sizes: Dict[str, int]) -> Tuple[int, str]:
    """`check_canon.codex_chain_maximum` — the chain arithmetic has one home, the
    `codex-chain` rule; this print reports the same number for two trees."""
    maximum, where = _check_canon().codex_chain_maximum(sizes)
    return maximum, where or "."


def _tracked_codex_sizes_now(root: Path) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for rel in _git_out(root, "ls-files", "-z").split("\0"):
        if rel.rpartition("/")[2] in _CODEX_FILES and (root / rel).is_file():
            out[rel] = (root / rel).stat().st_size
    return out


def _tracked_codex_sizes_at(root: Path, base: str) -> Dict[str, int]:
    out: Dict[str, int] = {}
    for line in _git_out(root, "ls-tree", "-r", "-l", "-z", base).split("\0"):
        if not line:
            continue
        meta, _, rel = line.partition("\t")
        fields = meta.split()
        if rel.rpartition("/")[2] in _CODEX_FILES and len(fields) >= 4 and fields[3].isdigit():
            out[rel] = int(fields[3])
    return out


def _print_codex_chain(root: Path, base: Optional[str]) -> str:
    now, where = _codex_chain(_tracked_codex_sizes_now(root))
    before, _ = _codex_chain(_tracked_codex_sizes_at(root, base))
    return f"max Codex chain {_delta(now, before, ' B')} at {where}; limit 32768 B"


_REGISTRY_REL = "scripts/lib/invariants.py"
_DUMP_ROWS = (
    "import json, sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from lib import invariants as registry\n"
    "print(json.dumps({r.id: [r.status, r.red_test] for r in registry.INVARIANTS}))\n"
)


def _registry_rows_of(scripts_dir: Path) -> Dict[str, Tuple[str, Optional[str]]]:
    """id → (status, red_test) of the registry under `scripts_dir`, read by importing
    it in a child process — the rows as that version builds them, whatever its
    code shape."""
    proc = subprocess.run([sys.executable, "-c", _DUMP_ROWS, str(scripts_dir)],
                          capture_output=True, encoding="utf-8", errors="replace",
                          timeout=60, env=_clean_env())
    if proc.returncode != 0:
        raise RuntimeError(f"cannot read the registry under {scripts_dir}: "
                           f"{_last_line(proc.stderr)}")
    return {k: (v[0], v[1]) for k, v in json.loads(proc.stdout).items()}


def _print_weakening(root: Path, base: Optional[str]) -> str:
    """Weakening candidates: registry rows removed, deactivated or stripped of
    their red test since the merge base."""
    snapshot = base_snapshot(root, base)
    tail = _canon_weakening(Path(root), snapshot)
    if not (snapshot / _REGISTRY_REL).is_file():
        return f"invariants: n/a — no registry at the merge base; {tail}"
    now = _registry_rows_of(Path(root) / "scripts")
    before = _registry_rows_of(snapshot / "scripts")
    found = []
    for ident, (status, red) in sorted(before.items()):
        if ident not in now:
            found.append(f"{ident} removed")
        elif status == ACTIVE and now[ident][0] != ACTIVE:
            found.append(f"{ident} {status} → {now[ident][0]}")
        elif red and not now[ident][1]:
            found.append(f"{ident} lost its red test")
    head = "invariants: none" if not found else "invariants: " + ", ".join(found)
    return f"{head}; {tail}"


def _canon_weakening(root: Path, snapshot: Path) -> str:
    """Review checks, router rows and recipes present at the merge base and gone now."""
    canon = _check_canon()
    before = canon.canon_parts(snapshot)
    label = "review checks, router rows, recipes"
    if before is None:
        return f"{label}: n/a — no dev/ at the merge base"
    now = canon.canon_parts(root) or {}
    removed = [f"{kind} removed: {', '.join(sorted(names - now.get(kind, set())))}"
               for kind, names in sorted(before.items()) if names - now.get(kind, set())]
    return f"{label}: none removed" if not removed else "; ".join(removed)


def _print_co_movers(root: Path, base: Optional[str]) -> str:
    """Co-movers a `dev/closure.md` row names by path, for each part kind the change
    touches, that the change did not move."""
    canon = _check_canon()
    paths = changed_paths(Path(root), base)
    if not paths:
        return "no change since the merge base"
    try:
        change = canon.change_map(Path(root), paths)
    except canon.CouldNotRun as exc:
        return f"n/a — {exc}"
    if not change.kinds:
        return "no changed path falls under a part kind of dev/map.md"
    kinds = ", ".join(sorted(change.kinds))
    if not change.not_moved:
        return f"kinds touched: {kinds}; every co-mover their closure rows name by path moved"
    missing = "; ".join(f"{kind}: {', '.join(paths)}"
                        for kind, paths in sorted(change.not_moved.items()))
    return f"kinds touched: {kinds}; named co-movers that did not move — {missing}"


_LESSONS_REL = "maintainer/lessons.md"


def _print_parked_lessons(root: Path, base: Optional[str]) -> str:
    """Parked lessons: the `###` entries of the maintainer's lesson file, outside
    fences (the file's format example sits in one)."""
    path = Path(root) / _LESSONS_REL
    if not path.is_file():
        return f"n/a — no {_LESSONS_REL} in this tree"
    canon = _check_canon()
    lines = canon._lines(_read(path))
    layout = canon.markdown_layout(lines)
    count = sum(1 for i, line in enumerate(lines)
                if i not in layout.in_fence and re.match(r"^###\s+\S", line))
    return (f"{count} parked lesson(s) in {_LESSONS_REL} — a second independent case, the "
            f"owner's word or a user hit promotes one into dev/")


_CONVENTION_PATTERNS = (
    re.compile(r"\bv\d+\.\d+(?:\.\d+)?\b"),           # a version reference
    re.compile(r"\bVersion:\s*\d"),                   # a version header
    re.compile(r"\(Phase \d+\)|\bPhase \d+\+"),        # a phase reference
    re.compile(r"\b(?:previously|renamed from|used to be)\b", re.IGNORECASE),  # history
)


def _skill_bodies(root: Path) -> List[Path]:
    """Each skill's body at its place in THIS tree: two trees are compared, and the one from
    before the move holds the same bodies under their older names."""
    from lib import ownership  # noqa: PLC0415

    found: List[Path] = []
    for places in ownership.skill_sources(root).values():
        found += _files(root, places[0], "SKILL.md")
    return found


def _tick_prompts(root: Path) -> List[Path]:
    from lib import manifest, ownership  # noqa: PLC0415

    folder = manifest.PROMPTS_SOURCE_REL
    if not (Path(root) / folder).is_dir():
        folder = next(old.rpartition("/")[0] for old, new in ownership.MOVED.items()
                      if new.startswith(folder + "/"))
    return _files(root, folder, "*.md")


def _named_now(rel: str) -> str:
    """A path of the tree from before a move, spelled as the present one spells it."""
    from lib import ownership  # noqa: PLC0415

    return next((new + rel[len(old):] for old, new in ownership.MOVED.items()
                 if rel == old or rel.startswith(old + "/")), rel)


def _convention_hits(root: Path) -> int:
    total = 0
    for path in _skill_bodies(root) + _files(root, "zettelkasten/_system/docs", "*.md"):
        if path.name == "batch-format.md":
            continue  # its `version:` IS the spec's content
        text = _read(path)
        total += sum(len(rx.findall(text)) for rx in _CONVENTION_PATTERNS)
    return total


def _print_convention_hits(root: Path, base: Optional[str]) -> str:
    return (f"version / phase / history wording in SKILLs and engine docs: "
            f"{_delta(_convention_hits(root), _convention_hits(base_snapshot(root, base)))}")


_LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
_LINK_SURFACES = ("AGENTS.md", "README.template.md", "CONTRIBUTING.md",
                  "dev", "docs", "integrations", "zettelkasten/_system/docs")


def _dead_links(root: Path) -> Set[str]:
    dead: Set[str] = set()
    for rel in _LINK_SURFACES:
        for path in _files(root, rel, "*.md"):
            if path.is_symlink():
                continue    # an old name of a file that is read at its place
            for target in _LINK_RE.findall(_read(path)):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE) or target.startswith("#"):
                    continue
                target_path = target.split("#", 1)[0]
                if not target_path:
                    continue
                if not (path.parent / target_path).exists():
                    dead.add(f"{_named_now(path.relative_to(root).as_posix())} → {target_path}")
    return dead


def _print_dead_anchors(root: Path, base: Optional[str]) -> str:
    now, before = _dead_links(root), _dead_links(base_snapshot(root, base))
    new = sorted(now - before)
    shown = "; new: " + ", ".join(new[:10]) + (" …" if len(new) > 10 else "") if new else ""
    return f"dead relative links outside the contract anchors: {_delta(len(now), len(before))}{shown}"


_GOTCHA_RE = re.compile(r"#.*\b(workaround|gotcha|hack)\b", re.IGNORECASE)
_REMOVAL_RE = re.compile(r"\b(remove|removed|until|once|drop (it|this)|delete (it|this))\b",
                         re.IGNORECASE)
_CODE_SURFACES = (("scripts", "*.py"), ("scripts", "*.sh"), ("zettelkasten/_system/scripts", "*.py"),
                  ("integrations", "*.sh"))


def _gotchas(root: Path) -> int:
    count = 0
    for rel, pattern in _CODE_SURFACES:
        for path in _files(root, rel, pattern):
            if "tests" in path.relative_to(root).parts:
                continue
            lines = _read(path).splitlines()
            for i, line in enumerate(lines):
                if _GOTCHA_RE.search(line) and not any(
                        _REMOVAL_RE.search(ln) for ln in lines[i:i + 4]):
                    count += 1
    return count


def _print_gotchas(root: Path, base: Optional[str]) -> str:
    return (f"workaround / gotcha comments without a removal condition: "
            f"{_delta(_gotchas(root), _gotchas(base_snapshot(root, base)))}")


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n\s*\n")
_MIN_SHARED_WORDS = 8
_POINTER_LINE = "Not here →"


def _canon_homes(root: Path) -> List[Path]:
    homes = _files(root, "dev", "*.md") + _files(root, "AGENTS.md", "*")
    homes += _skill_bodies(root)
    homes += _files(root, "zettelkasten/_system/docs", "*.md")
    for rel in ("zettelkasten/5_meta/PROCESSING_PRINCIPLES.md", "zettelkasten/5_meta/CONCEPT.md",
                "zettelkasten/0_constitution/CONSTITUTION.md"):
        homes += _files(root, rel, "*")
    return homes


_USER_DOC_FILES = ("README.template.md", "CONTRIBUTING.md")


def _user_docs(root: Path) -> List[Path]:
    """The shipped user docs that hold declared one-home facts: `docs/*.md`, the
    public README and CONTRIBUTING."""
    docs = root / "docs"
    found = sorted(p for p in docs.glob("*.md") if p.is_file()) if docs.is_dir() else []
    return found + [root / rel for rel in _USER_DOC_FILES if (root / rel).is_file()]


def _without_pointer_lines(text: str) -> str:
    """The text with each `Not here → <question>: <home>` line blanked: a pointer,
    which neighbouring files carry by design, is not rule text."""
    return "\n".join("" if line.lstrip().startswith(_POINTER_LINE) else line
                     for line in text.splitlines())


def _shared_sentences(root: Path) -> Dict[str, Set[str]]:
    """Sentence → the files sharing it: a sentence of eight words or more that a
    `dev/` file shares with another canon home, or that a user doc
    shares with another user doc or a canon home. `Not here →` pointer lines
    are not sentences of the file."""
    users = {p.relative_to(root).as_posix() for p in _user_docs(root)}
    seen: Dict[str, Set[str]] = {}
    paths = {p.relative_to(root).as_posix(): p for p in _canon_homes(root) + _user_docs(root)}
    for rel, path in sorted(paths.items()):
        for raw in _SENTENCE_SPLIT.split(_without_pointer_lines(_read(path))):
            words = re.findall(r"[\w'-]+", raw.lower())
            if len(words) >= _MIN_SHARED_WORDS:
                seen.setdefault(" ".join(words), set()).add(rel)
    return {s: owners for s, owners in seen.items()
            if len(owners) > 1 and any(o.startswith("dev/") or o in users for o in owners)}


def _print_shared_sentences(root: Path, base: Optional[str]) -> str:
    now, before = _shared_sentences(root), _shared_sentences(base_snapshot(root, base))
    line = (f"sentences a dev/ file or a user doc shares with another canon home or user doc: "
            f"{_delta(len(now), len(before))}")
    new = sorted({", ".join(sorted(owners)) for s, owners in now.items() if s not in before})
    return line + ("; new, in: " + "; ".join(new) if new else "")


_GENERAL_FILES = ("AGENTS.md", "README.template.md", "CONTRIBUTING.md",
                  "dev/README.md")


def _component_names(root: Path) -> Set[str]:
    from lib import ownership  # noqa: PLC0415

    names = set(ownership.skill_sources(root))
    for rel in ("scripts", "zettelkasten/_system/scripts"):
        directory = root / rel
        if directory.is_dir():
            names |= {p.name for p in directory.glob("*.py")}
    lenses = root / "zettelkasten" / "_system" / "registries" / "lenses"
    if lenses.is_dir():
        names |= {p.name for p in lenses.iterdir() if p.is_dir()}
    return names


def _names_in_general_files(root: Path, names: Set[str]) -> Set[str]:
    found: Set[str] = set()
    for rel in _GENERAL_FILES:
        text = _read(root / rel)
        if not text:
            continue
        for name in names:
            if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text):
                found.add(f"{name} in {rel}")
    return found


def _print_new_names(root: Path, base: Optional[str]) -> str:
    names = _component_names(root)
    new = sorted(_names_in_general_files(root, names)
                 - _names_in_general_files(base_snapshot(root, base), names))
    if not new:
        return "skill, script or lens names newly in general files: none"
    return f"skill, script or lens names newly in general files: {len(new)} — " + ", ".join(new[:10])


_DEV_POINTER_RE = re.compile(r"(?<![\w/.-])dev/[\w./-]+")


def _dev_pointers(root: Path) -> Set[str]:
    bodies = _skill_bodies(root) + _tick_prompts(root)
    bodies += _files(root, "zettelkasten/_system/roles/_run-frame.md", "*")
    found: Set[str] = set()
    for path in bodies:
        for pointer in _DEV_POINTER_RE.findall(_read(path)):
            found.add(f"{_named_now(path.relative_to(root).as_posix())} → {pointer.rstrip('.')}")
    return found


def _print_dev_pointers(root: Path, base: Optional[str]) -> str:
    new = sorted(_dev_pointers(root) - _dev_pointers(base_snapshot(root, base)))
    if not new:
        return "new pointers into dev/ from runtime bodies: none"
    return f"new pointers into dev/ from runtime bodies: {len(new)} — " + ", ".join(new[:10])


def _claude_memory_dir(root: Path) -> Path:
    """Claude keys a project's private memory by the MAIN checkout's path (a
    worktree shares it), with every non-alphanumeric character replaced by `-`."""
    common = Path(_git_out(root, "rev-parse", "--git-common-dir").strip())
    if not common.is_absolute():
        common = Path(root) / common
    main_checkout = common.resolve().parent
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(main_checkout))
    config = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(config) / "projects" / slug / "memory"


def _print_local_memory(root: Path, base: Optional[str]) -> str:
    since = int(_git_out(root, "show", "-s", "--format=%ct", base).strip())
    memory = _claude_memory_dir(root)
    if not memory.is_dir():
        return f"private memory: none at {memory}"
    changed = sorted(p.name for p in memory.rglob("*")
                     if p.is_file() and p.stat().st_mtime > since)
    if not changed:
        return "private memory entries changed since the merge base: none"
    return (f"private memory entries changed since the merge base: {len(changed)} — "
            + ", ".join(changed) + " (promote each durable one to its home)")


def _print_local_overrides(root: Path, base: Optional[str]) -> str:
    tracked = set(_git_out(root, "ls-files", "-z").split("\0"))
    found = []
    for path in sorted(Path(root).rglob("AGENTS.override.md")):
        rel = path.relative_to(root).as_posix()
        if ".git" in path.relative_to(root).parts or rel in tracked:
            continue
        found.append(f"{rel} ({path.stat().st_size} B)")
    if not found:
        return "untracked AGENTS.override.md files: none"
    return ("untracked AGENTS.override.md files (they add to the Codex chain on this machine): "
            + ", ".join(found))


# --------------------------------------------------------------------------- #
# The tables
# --------------------------------------------------------------------------- #

_RED = "tests/test_verify_red.py"
_OUTCOMES = "tests/test_gate_outcomes.py"


_MAINTAINER_DIR = _MAINTAINER_LAYER_REL
# This repository — the one whose `maintainer/skills/` names the maintainer-only skills.
_ENGINE_ROOT = Path(__file__).resolve().parents[2]


def _maintainer_only_not_shipped(root: Path) -> Result:
    """An assembled tree holds nothing under `maintainer/` and no maintainer-only
    skill: no entry of a discovery folder, `.claude/skills` or `.agents/skills`, named
    like a skill under this repository's `maintainer/skills/`, and none without a skill
    source in the tree itself (only engine skills, each with its source, ship)."""
    from lib import manifest  # noqa: PLC0415 — the skill paths are read at call time

    root = Path(root)
    found: List[str] = []
    top = root / _MAINTAINER_DIR
    if manifest.holds_maintainer_layer(root):
        paths = sorted(p.relative_to(root).as_posix() for p in top.rglob("*")
                       if p.is_file() or p.is_symlink()) if top.is_dir() else []
        found += [f"{rel} is under {_MAINTAINER_DIR}/, which never ships"
                  for rel in (paths or [_MAINTAINER_DIR + "/"])]
    own = _ENGINE_ROOT / manifest.MAINTAINER_SKILLS_REL
    maintainer_names = {p.name for p in own.iterdir() if p.is_dir()} if own.is_dir() else set()
    source = root / manifest.SKILLS_SOURCE_REL
    for folder in (manifest.DISCOVERY_REL, manifest.AGENTS_SKILLS_REL):
        discovery = root / folder
        for entry in sorted(discovery.iterdir(), key=lambda p: p.name) if discovery.is_dir() else ():
            if entry.name.startswith("."):
                continue
            label = f"{folder}/{entry.name}"
            if entry.name in maintainer_names:
                found.append(f"{label} is the maintainer-only skill {entry.name} "
                             f"({manifest.MAINTAINER_SKILLS_REL}/{entry.name})")
            elif not (source / entry.name / "SKILL.md").is_file():
                found.append(f"{label} has no skill source under {manifest.SKILLS_SOURCE_REL}/ "
                             "— only engine skills ship")
    if found:
        return Result(RED, f"{len(found)} maintainer-only path(s) in the assembled tree: "
                      + "; ".join(found[:5]) + ("; …" if len(found) > 5 else ""),
                      "\n".join(found))
    return Result(GREEN, None, "no maintainer-only path or skill in the assembled tree")


def _row(**fields) -> Invariant:
    return Invariant(**fields)


def _elsewhere(row_id: str, title: str, where: str, script: Optional[str] = None) -> Invariant:
    return Invariant(id=row_id, title=title, status=ELSEWHERE, pr=1, scope=BOTH, run=None,
                     red_test=None, kind=ELSEWHERE, script=script, where=where)


def _real_copy(row_id: str) -> str:
    """The row's red test: plant its defect in a copy of the real tree, `verify --only`
    red; restore, green (AC2)."""
    return f"{_RED}::test_red_{row_id.replace('-', '_')}"


def _composition(row: str, title: str, scope: str = BOTH, pr: int = 1) -> Invariant:
    return _row(id=row, title=title, status=ACTIVE, pr=pr, scope=scope,
                run=_gate("scripts/check_composition.py", "--only", row, root_flag=True),
                red_test=_real_copy(row), script="scripts/check_composition.py")


def _registries(rule: str, title: str, scope: str = BOTH, pr: int = 1) -> Invariant:
    return _row(id=rule, title=title, status=ACTIVE, pr=pr, scope=scope,
                run=_gate("scripts/check_registries.py", "--rule", rule, root_flag=True),
                red_test=_real_copy(rule), script="scripts/check_registries.py")


def _canon(rule: str, title: str, row_id: Optional[str] = None, pr: int = 1) -> Invariant:
    """A `check_canon.py` rule as a row; `row_id` names the row when it differs
    from the rule (the author-canon rows read `canon-<subject>`)."""
    ident = row_id or rule
    return _row(id=ident, title=title, status=ACTIVE, pr=pr, scope=BOTH,
                run=_gate("scripts/check_canon.py", "--rule", rule, root_flag=True),
                red_test=_real_copy(ident), script="scripts/check_canon.py")


def _runtimes(rule: str, title: str, scope: str = BOTH) -> Invariant:
    return _row(id=rule, title=title, status=ACTIVE, pr=3, scope=scope,
                run=_gate("scripts/check_runtimes.py", "--rule", rule, root_flag=True),
                red_test=_real_copy(rule), script="scripts/check_runtimes.py")


INVARIANTS: List[Invariant] = [
    # The existing gates. Release runs the pre-copy ones over the source before it
    # copies anything; a release that cannot run one of them does not ship.
    _row(id="portability", title="no portability violation (dev/scripts.md → Portability) "
                                 "in a shipped file",
         status=ACTIVE, pr=1, scope=BOTH, run=_gate("scripts/check_portability.py"),
         red_test=_real_copy("portability"), release_phase=PRE_COPY,
         script="scripts/check_portability.py"),
    _row(id="personal-data", title="no owner identity in a shipped file",
         status=ACTIVE, pr=1, scope=BOTH,
         run=_gate("scripts/check_no_personal_data.py", timeout=SLOW_TIMEOUT),
         red_test=_real_copy("personal-data"), release_phase=PRE_COPY,
         script="scripts/check_no_personal_data.py"),
    _row(id="retirements", title="every shipped path deleted is declared in retired:",
         status=ACTIVE, pr=1, scope=AUTHORING, run=_gate("scripts/check_retirements.py"),
         red_test=_real_copy("retirements"), release_phase=PRE_COPY,
         script="scripts/check_retirements.py"),
    _row(id="migration-coverage", title="every migration has a suite that runs it",
         status=ACTIVE, pr=1, scope=AUTHORING, run=_gate("scripts/check_migration_coverage.py"),
         red_test=_real_copy("migration-coverage"), release_phase=PRE_COPY,
         script="scripts/check_migration_coverage.py"),
    _row(id="seed-contract", title="an assembled release honours the seed contract",
         status=ACTIVE, pr=1, scope=AUTHORING, run=_gate("scripts/check_seed_contract.py"),
         red_test=_real_copy("seed-contract"), release_phase=PRE_COPY,
         script="scripts/check_seed_contract.py"),
    # Release only: a user's clone legitimately holds owner overrides, so `verify`
    # never runs this; release's assembled phase does, over the tree it just built.
    Invariant(id="skeleton-leaks", title="an assembled tree leaks no template seed or owner override",
              status=ELSEWHERE, pr=1, scope=RELEASED, kind=ELSEWHERE,
              run=_gate("scripts/check_seed_contract.py", "--scan-assembled", root_flag=True),
              red_test=f"{_OUTCOMES}::test_skeleton_leaks_adapter_red_on_a_leaked_override",
              release_phase=ASSEMBLED, script="scripts/check_seed_contract.py",
              where="release only — release_engine's assembled phase runs it over the tree it "
                    "just assembled; verify never runs it, because a user's clone legitimately "
                    "holds owner overrides such as *.local.yaml"),
    # Release only: the authoring tree holds maintainer-only skills by design, and a
    # user's clone holds the user's own skills, so `verify` never runs this either.
    Invariant(id="maintainer-only-not-shipped",
              title="an assembled tree holds no maintainer-only skill and nothing under maintainer/",
              status=ELSEWHERE, pr=2, scope=RELEASED, kind=ELSEWHERE,
              run=_maintainer_only_not_shipped,
              red_test="tests/test_maintainer_only_skills.py::"
                       "test_gate_red_on_a_maintainer_skill_in_the_assembled_tree",
              release_phase=ASSEMBLED,
              where="release only — release_engine's assembled phase runs it over the tree it "
                    "just assembled; verify never runs it, because the authoring tree holds the "
                    "maintainer-only skills and a user's clone holds the user's own"),
    _row(id="constitution-placeholders", title="every principle parses and validates",
         status=ACTIVE, pr=1, scope=AUTHORING,
         run=_gate("scripts/check_constitution_placeholders.py", root_flag=True),
         red_test=_real_copy("constitution-placeholders"),
         script="scripts/check_constitution_placeholders.py"),
    _row(id="regen-smoke", title="regen_all runs on the committed tree",
         status=ACTIVE, pr=1, scope=AUTHORING, run=_regen_smoke,
         red_test=f"{_RED}::test_red_regen_smoke_and_it_never_writes_the_tree", fast=False),
    # A real-copy red test of the suite would run it twice and recurse into
    # test_verify_red, so its red test is the adapter's.
    _row(id="pytest", title="the pipeline test suite passes",
         status=ACTIVE, pr=1, scope=AUTHORING,
         run=_pytest("zettelkasten/_system/scripts/tests", "zettelkasten/_system/scripts"),
         red_test=f"{_OUTCOMES}::test_pytest_adapter_red_on_a_failing_test", fast=False),
    # Kept in the edit loop: the maintainer suite's tests read engine text that is
    # not code (the entry, the arm patches built against them), so a
    # canon edit can break them with no touched test leading there; they run in
    # minutes. Only the engine's own full pytest is left to the full run.
    _row(id="maintainer-tests", title="the maintainer suite's own tests pass",
         status=ACTIVE, pr=1, scope=AUTHORING,
         run=_maintainer_pytest, maintainer_layer=True,
         red_test=_real_copy("maintainer-tests")),

    # Composition: each row computed from the tree, none restating a list.
    _composition("skills-discovery", "skill sources ↔ .claude/skills ↔ manifest"),
    _composition("skills-agents", ".agents/skills ↔ .claude/skills ↔ manifest", pr=5),
    _composition("skill-set-source",
                 "the skill set check_update expects is derived from the skill sources"),
    _composition("base-paragraph",
                 "the skills that run from any folder say the same about their base", pr=5),
    _composition("legacy-skill-catalog", "the legacy skill catalog covers every retired skill under the former prefix"),
    _composition("ticks-skills", "tick prompts ↔ the skills they call ↔ the prompts README"),
    _composition("lenses", "lens table ↔ lens folders ↔ prompt frontmatter"),
    _composition("sources", "SOURCES families ↔ the routing table ↔ metric-day profiles"),
    _composition("moved-forwarders",
                 "every older name of a moved path answers with the text of its new place", pr=4),
    _composition("published-interfaces", "the table of published interfaces ↔ the tree", pr=4),
    _composition("gates-verify-ci", "gates ↔ verify ↔ release ↔ CI; every active row has its red test",
                 scope=AUTHORING),
    _composition("skills-maintainer-class", "maintainer-only skills are their own class",
                 scope=AUTHORING, pr=2),
    _composition("docs-reachable", "every engine doc is reachable from the router or the map",
                 pr=2),
    _composition("retired-doc-homes",
                 "every retired engine document has its home row, every home live", pr=2),

    # Registries.
    _registries("manifest-completeness", "every tracked path outside the base is classified once",
                scope=AUTHORING),
    _registries("registry-headers", "every registry: header is complete"),
    _registries("concept-types", "concept types have one home and the schema follows it"),
    _registries("telemetry-ids", "telemetry ids resolve in their registries (registry side)",
                scope=AUTHORING),
    _registries("template-live", "declared spec sections of a template equal its live sibling's",
                scope=AUTHORING),
    _row(id="spec-history", title="the shipped spec-section history holds every template version",
         status=ACTIVE, pr=1, scope=AUTHORING,
         run=_gate("scripts/lib/spec_sections.py", "--check-history"),
         red_test=_real_copy("spec-history"), script="scripts/lib/spec_sections.py"),

    # What the contract documents' tables say, held against programs and skills.
    _registries("write-territory", "every writer the table names exists and writes that path", pr=6),
    _registries("registry-completeness", "every type of question raised has a row", pr=6),
    _registries("sources-routing", "every source family has a branch, every metric-day source a "
                                   "profile", AUTHORING, pr=6),
    _registries("telemetry-ids-guard", "every id a program writes is in the table of ids", pr=6),
    _registries("skill-loads", "no skill loads the index of the contract or lists the locks", pr=6),

    # The author canon.
    _canon("glossary", "banned synonyms absent outside the declared sites"),
    _canon("contract-anchors", "no dead anchor into a contract document"),
    _canon("codex-chain", "the Codex project chain stays within 32 KiB"),
    _canon("dev-references", "every path, pointer and command named in dev/ exists",
           row_id="canon-dev-paths", pr=2),
    _canon("owns-not-here", "every Not here is claimed back by an Owns", row_id="canon-not-here",
           pr=2),
    _canon("kind-coverage", "every shipped path falls under exactly one kind",
           row_id="canon-kind-coverage", pr=2),
    _canon("review-bijection", "review checks ↔ dev/ rule sections",
           row_id="canon-review-checks", pr=2),
    _canon("hot-facts", "hot facts of AGENTS.md point home", row_id="canon-hot-facts", pr=2),
    _canon("decisions", "decisions.md entries are valid and uncited by operational files",
           row_id="canon-decisions", pr=2),
    _canon("write-zones", "dev/ lies outside every unattended write zone",
           row_id="canon-write-zones", pr=2),
    _canon("one-entry", "AGENTS.md is the one entry: nothing ships or names another", pr=5),

    _row(id="tracked-secrets", title="no secret-bearing path or content in git's index",
         status=ACTIVE, pr=1, scope=BOTH, run=_gate("scripts/check_secrets.py", root_flag=True),
         red_test=_real_copy("tracked-secrets"), fast=True, script="scripts/check_secrets.py"),

    # `portability` runs this rule with every other; the row reports it by its own name.
    _row(id="portability-bare-python", title="no bare python3 / python command in a shipped .sh "
                                             "that runs on a user's machine",
         status=ACTIVE, pr=3, scope=BOTH,
         run=_gate("scripts/check_portability.py", "--rule", "bare-python"),
         red_test=_real_copy("portability-bare-python"), script="scripts/check_portability.py"),
    # The installer's tables, the page that shows them, and the runtime facts delivery rests on.
    _runtimes("global-table", "every global file has a shipped source, every global rule a row"),
    _runtimes("runtimes-table", "the runtime table in docs/runtimes.md equals the installer's"),
    # Authoring only: it compares with origin/main and asks for probes only the author runs.
    _runtimes("stale-stamps", "no stale runtime stamp in a delivery-touching diff", AUTHORING),

    # Checks that are not verify invariants, with where they run.
    _elsewhere("check-update", "a user's clone after an update",
               "scripts/check_update.py — needs a clone plus a harness home; run by the fleet "
               "harness and by the update skill", script="scripts/check_update.py"),
    _elsewhere("identity-residue", "owner-data identity residue",
               "zettelkasten/_system/scripts/identity_audit.py — owner-data health, its own "
               "workflow (minder-memory-identity-gate.yml)"),
    _elsewhere("fresh-equals-upgraded", "a fresh install equals an upgraded one",
               "the fleet harness — needs a built skeleton and the public previous release; its "
               "own CI workflow"),
]

PRINTS: List[Print] = [
    Print(id="sizes", subject="entry points, the Authorship section and the global core",
          status=ACTIVE, pr=1, provider=_print_sizes),
    Print(id="codex-chain-size", subject="the Codex project chain", status=ACTIVE, pr=1,
          provider=_print_codex_chain),
    Print(id="weakening", subject="weakening candidates", status=ACTIVE, pr=1,
          provider=_print_weakening),
    Print(id="convention-hits", subject="documentation-convention hits", status=ACTIVE, pr=1,
          provider=_print_convention_hits),
    Print(id="shared-sentences", subject="sentences shared across canon homes and user docs",
          status=ACTIVE, pr=1, provider=_print_shared_sentences),
    Print(id="new-names", subject="component names newly in general files", status=ACTIVE, pr=1,
          provider=_print_new_names),
    Print(id="dev-pointers", subject="pointers into dev/ from runtime bodies", status=ACTIVE, pr=1,
          provider=_print_dev_pointers),
    Print(id="dead-anchors", subject="other dead anchors", status=ACTIVE, pr=1,
          provider=_print_dead_anchors),
    Print(id="gotchas", subject="gotchas without a removal condition", status=ACTIVE, pr=1,
          provider=_print_gotchas),
    Print(id="co-movers", subject="listed co-movers of the changed kinds that did not move",
          status=ACTIVE, pr=2, provider=_print_co_movers),
    Print(id="local-memory", subject="private Claude memory of this repository", status=ACTIVE,
          pr=1, provider=_print_local_memory, local=True),
    Print(id="local-overrides", subject="untracked AGENTS.override.md files", status=ACTIVE,
          pr=1, provider=_print_local_overrides, local=True),
    Print(id="parked-lessons", subject="parked lessons in maintainer/lessons.md", status=ACTIVE,
          pr=2, provider=_print_parked_lessons, local=True),
]

# `verify` options whose subject exists: listed by `--list` as active.
OPTIONS: List[Option] = [
    Option(flag="--pr-draft", pr=2,
                  subject="maps the diff to its part kinds, closure rows, router rows and proofs "
                          "and pre-fills the change description's lines"),
]

# `verify` options whose subject arrives in a later PR — listed, never run.
PENDING_OPTIONS: List[Option] = []


def rows_by_id(rows: Optional[Iterable[Invariant]] = None) -> Dict[str, Invariant]:
    return {row.id: row for row in (INVARIANTS if rows is None else rows)}


def runnable(row) -> bool:
    """An active invariant this process can execute (not pending, not elsewhere)."""
    return getattr(row, "kind", "invariant") != ELSEWHERE and row.status == ACTIVE \
        and callable(row.run)


def call(row, root: Path) -> Result:
    """Run one row's adapter; an adapter that raises could not run — never green."""
    started = time.monotonic()
    try:
        outcome = row.run(root)
    except Exception as exc:  # noqa: BLE001 — any failure to look is could-not-run
        return Result(COULD_NOT_RUN, f"the adapter raised {type(exc).__name__}: {exc}")
    status = str(getattr(getattr(outcome, "status", None), "value",
                         getattr(outcome, "status", None)))
    if status not in STATUSES:
        return Result(COULD_NOT_RUN, f"the adapter returned no Result ({outcome!r}) after "
                      f"{time.monotonic() - started:.1f} s")
    reason = getattr(outcome, "reason", None)
    if status != GREEN and not (reason or "").strip():
        reason = "the adapter gave no reason"
    return Result(status, reason, getattr(outcome, "details", "") or "")
