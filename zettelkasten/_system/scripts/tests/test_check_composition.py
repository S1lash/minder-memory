"""Tests for scripts/check_composition.py — the PR 1 composition rows (PRE-FLIGHT PR1-D4).

Each row is computed from the tree; none restates a list. The rows active in
PR 1, by id:

- `skills-discovery` — skill sources ↔ `.claude/skills` ↔ manifest
- `skills-agents` — `.agents/skills` ↔ `.claude/skills` ↔ manifest
- `skill-set-source` — the skill set `check_update` expects, derived from the
  clone's skill sources (the probe itself is pinned in `test_check_update.py`)
- `legacy-skill-catalog` — `ownership.ENGINE_LEGACY_SKILL_NAMES` ⊇ every
  skill directory under the former product's prefix named in `retired:`
- `ticks-skills` — (a) every `/minder:mem:<name>` token anywhere in a tick
  prompt or the prompts README (brace form expanded) names a shipped skill;
  (b) a prompt's invocations are the tokens that open a numbered step line, in
  order, and the README row's arrow chain — tokens outside parentheses — equals
  that ordered list, with its `close-tick.sh scheduler/<tag>` step
- `lenses` — `AGENT_LENSES.md` ↔ lens folders ↔ prompt frontmatter ↔
  `ownership.SHIPPED_LENSES`; a folder that list does not know is the user's own lens
- `sources` — `SOURCES.template.md` (in a released tree, the seeded live
  `SOURCES.md`) families ↔ the routing table ↔ `metric_day_profiles._BY_SOURCE`
- `gates-verify-ci` — `scripts/check_*.py` ↔ `INVARIANTS` ↔ workflows ↔ red tests

Coverage: one red fixture per row (a planted defect in a throwaway copy, the
row exits 1 and names what it found) and an "accepts" sibling for every
unusual-but-legitimate shape the tree really holds (the nested-colon skill
name, a released tree's real discovery directories, a brace-form token, a
release-demoted draft lens, a released tree's live sources registry, a
reserved metric-day source with a profile, a `recap` row, a nested
`check_*.py`, a workflow that runs `verify`); the real tree green row by row
after G4, and `gates-verify-ci` on the real tree after G8.

Resolutions recorded in PRE-FLIGHT PR1-D4 "Resolutions during G4 test
authoring" govern where the plan text is silent.

Fixture discipline (AC2): every planted defect lives in a copy of the tracked
files (git's index, the working-tree bytes — G2's `_throwaway_tree` semantics)
under `tmp_path`, with `git init` + one commit and the plant staged with
`git add -A`, so a check that reads the index sees exactly what one that walks
the filesystem sees. Never a git worktree; the real tree is only read; the
environment is G2's `scrubbed_env`. G2's `throwaway_tree` itself is not used:
it copies the whole tracked tree per test (measured 7 s without git, 22 s with
it), and this file plants ~60 defects. Instead one pristine copy per module is
cloned per test, and it holds only what the rows read: everything outside
`zettelkasten/` except `platform/` and `presentation/`, plus
`zettelkasten/_system/{registries,scripts,docs,roles}/` — which keeps the
strip-seed registry templates, so the copy is an authoring tree.

Interface the tests pin (where PR1-D4 is silent, by the sibling convention of
`check_secrets.py`, PR1-D8 and PR1-D12 resolutions):
- `python3 scripts/check_composition.py --root PATH [--only ROW]`; the copy's
  own script is run against the copy.
- `--only ROW` runs exactly that row; an unknown row id is a usage error.
- exit codes per the PR1-D1 result protocol: 0 green, 1 red, 2 could not run.
- a red row names what it found (the planted dir, token, file, lens or source
  id) somewhere in stdout + stderr; the exact wording is the implementer's.

The `gates-verify-ci` fixtures follow G2's pinned registry interface
(PR1-D2 "Resolutions during G2 test authoring"): `lib.invariants.INVARIANTS`
read at call time, rows derivable by `dataclasses.replace` / `_replace`, a row
names its script through `run`, `red_test` is a pytest node id resolved against
the repository root or `zettelkasten/_system/scripts`, and `release_engine`
names no gate and restates no row of the registry.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS))

import _throwaway_tree as TT  # noqa: E402  (G2's copy helper: index set, scrubbed env)

_REPO = TT.REPO_ROOT
_SCRIPTS = _REPO / "scripts"
sys.path.insert(0, str(_SCRIPTS))

import check_update as _CU  # noqa: E402

# The former product name is never spelled in this file (a shipped file that does
# is clone residue, and 032 rewrites it on upgrade). Its home is the residue
# probe's own constant, `check_update.LEGACY_TOKEN`; the Cyrillic form is the
# second token that probe greps for.
_LEGACY = _CU.LEGACY_TOKEN
_LP = _LEGACY + "-"
_LEGACY_UPPER = _LEGACY.upper()
_LEGACY_CYRILLIC = "\u0417\u0422\u041d"
SCRIPT_REL = "scripts/check_composition.py"
MANIFEST = ".engine-manifest.yml"

ROW_IDS = (
    "skills-discovery",
    "skills-agents",
    "skill-set-source",
    "legacy-skill-catalog",
    "ticks-skills",
    "lenses",
    "sources",
    "gates-verify-ci",
)

SKILLS_SRC = "integrations/skills"
DISCOVERY = ".claude/skills"
AGENTS = ".agents/skills"
PROMPTS = "integrations/scheduler"
REGISTRIES = "zettelkasten/_system/registries"
LENSES_MD = f"{REGISTRIES}/AGENT_LENSES.md"
LENSES_DIR = f"{REGISTRIES}/lenses"
SOURCES_TEMPLATE = f"{REGISTRIES}/SOURCES.template.md"
WORKFLOWS = ".github/workflows"

_COPY_SYSTEM = (
    "zettelkasten/_system/registries/",
    "zettelkasten/_system/scripts/",
    "zettelkasten/_system/docs/",
    "zettelkasten/_system/roles/",
)
_COPY_SKIP_TOP = ("platform/", "presentation/")

_GIT_ENV = {
    "GIT_AUTHOR_NAME": "composition", "GIT_AUTHOR_EMAIL": "composition@example.invalid",
    "GIT_COMMITTER_NAME": "composition", "GIT_COMMITTER_EMAIL": "composition@example.invalid",
}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _env() -> dict:
    return TT.scrubbed_env()


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=True, env={**_env(), **_GIT_ENV},
    ).stdout


def _selected(rel: str) -> bool:
    if rel.startswith("zettelkasten/"):
        return rel.startswith(_COPY_SYSTEM)
    return not rel.startswith(_COPY_SKIP_TOP)


def _copy_working_tree(dst: Path) -> None:
    raw = subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", str(_REPO), "ls-files", "-z"],
        capture_output=True, check=True,
    ).stdout
    for rel in sorted({p.decode("utf-8") for p in raw.split(b"\0") if p}):
        if not _selected(rel):
            continue
        src = _REPO / rel
        target = dst / rel
        if os.path.islink(src):
            target.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.readlink(src), target)
        elif src.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)


@pytest.fixture(scope="module")
def pristine(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("composition-pristine") / "tree"
    root.mkdir()
    _copy_working_tree(root)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "pristine copy")
    return root


@pytest.fixture
def tree(pristine, tmp_path) -> Path:
    root = tmp_path / "tree"
    shutil.copytree(pristine, root, symlinks=True)
    if not (root / SCRIPT_REL).is_file():
        pytest.fail(f"{SCRIPT_REL} does not exist yet (PRE-FLIGHT PR1-D4)")
    return root


def _run(root: Path, *args: str) -> subprocess.CompletedProcess:
    script = root / SCRIPT_REL
    if not script.is_file():
        pytest.fail(f"{SCRIPT_REL} does not exist yet (PRE-FLIGHT PR1-D4)")
    return subprocess.run(
        [sys.executable, str(script), "--root", str(root), *args],
        capture_output=True, encoding="utf-8", errors="replace", cwd=str(root), timeout=600,
        env=_env(),
    )


def _row(root: Path, row: str) -> subprocess.CompletedProcess:
    _git(root, "add", "-A")
    return _run(root, "--only", row)


def _out(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + (proc.stderr or "")


def _assert_green(proc: subprocess.CompletedProcess) -> None:
    assert proc.returncode == 0, f"expected green (0), got {proc.returncode}:\n{_out(proc)}"


def _assert_red(proc: subprocess.CompletedProcess, *needles: str) -> None:
    out = _out(proc)
    assert proc.returncode == 1, f"expected red (1), got {proc.returncode}:\n{out}"
    for needle in needles:
        assert needle in out, f"the red report does not name {needle!r}:\n{out}"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _replace(path: Path, old: str, new: str) -> None:
    text = _read(path)
    assert text.count(old) == 1, f"fixture anchor {old!r} not found exactly once in {path}"
    _write(path, text.replace(old, new))


def _insert_after_line(path: Path, predicate, new_line: str) -> None:
    lines = _read(path).splitlines(keepends=True)
    for i, line in enumerate(lines):
        if predicate(line):
            lines.insert(i + 1, new_line)
            _write(path, "".join(lines))
            return
    raise AssertionError(f"fixture anchor not found in {path}")


def _listed(root: Path, line: str) -> None:
    """One more `engine:` line of the manifest."""
    _replace(root / MANIFEST, "\nengine:\n", f"\nengine:\n  - {line}\n")


def _skill(root: Path, dirname: str, name: str, *, link: bool = True, listed: bool = True) -> None:
    if listed:
        _listed(root, f"{DISCOVERY}/{dirname}/")
    _write(root / SKILLS_SRC / dirname / "SKILL.md",
           f"---\nname: {name}\ndescription: a planted skill\n---\n\n# Planted\n")
    if link:
        entry = root / DISCOVERY / dirname
        entry.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(f"../../{SKILLS_SRC}/{dirname}", entry)


def _materialise_discovery(root: Path) -> None:
    """What a released tree holds: real directories, not links into the sources."""
    for entry in sorted((root / DISCOVERY).iterdir()):
        if entry.is_symlink():
            target = entry.resolve()
            entry.unlink()
            shutil.copytree(target, entry)
    if (root / AGENTS).is_symlink():
        (root / AGENTS).unlink()
        shutil.copytree(root / DISCOVERY, root / AGENTS)


def _make_released(root: Path) -> None:
    """Strip-seed templates renamed as `release_engine` renames them — no longer authoring."""
    sys.path.insert(0, str(_SCRIPTS))
    from lib.manifest import read_section_lite  # noqa: PLC0415

    manifest = root / MANIFEST
    skill_seed = set(read_section_lite(manifest, "seed_skill"))
    for rel in read_section_lite(manifest, "template"):
        if rel in skill_seed:
            continue
        src = root / rel
        if src.exists():
            dst = src.with_name(src.name.replace(".template", "", 1))
            src.replace(dst)
    _materialise_discovery(root)
    _materialise_old_names(root)


def _materialise_old_names(root: Path) -> None:
    """The old names a release carries as files are links in the source."""
    for place in ("integrations/claude-code/skills", "integrations/claude-code/scheduler-prompts"):
        for entry in sorted((root / place).iterdir()) if (root / place).is_dir() else []:
            if entry.is_symlink():
                target = entry.resolve()
                entry.unlink()
                (shutil.copytree if target.is_dir() else shutil.copy2)(target, entry)


def _real_rows() -> list:
    sys.path.insert(0, str(_SCRIPTS))
    from lib import invariants  # noqa: PLC0415  (PR1-D1: scripts/lib/invariants.py)
    return list(invariants.INVARIANTS)


def _active_red_tests() -> list[tuple[str, str]]:
    return [(row.id, row.red_test) for row in _real_rows()
            if getattr(row, "kind", None) != "elsewhere" and row.status == "active"
            and row.red_test]


def _locate_test_file(root: Path, node_path: str) -> Path | None:
    """G2's resolution: a node id resolves against the root or `zettelkasten/_system/scripts`."""
    for base in (root, root / "zettelkasten/_system/scripts"):
        candidate = base / node_path
        if candidate.is_file():
            return candidate
    return None


# Appended to the COPY's `scripts/lib/invariants.py`: one more active pre-copy row,
# derived from a real one (the derivation G2 pins), under a new id.
_PLANTED_RELEASE_ROW = """

def _planted_derive(base, **fields):
    import dataclasses as _dc
    if _dc.is_dataclass(base) and not isinstance(base, type):
        return _dc.replace(base, **fields)
    return base._replace(**fields)


INVARIANTS = tuple(INVARIANTS) + (_planted_derive(
    next(r for r in INVARIANTS if getattr(r, "kind", None) != "elsewhere"
         and r.status == "active" and r.release_phase == "pre-copy"),
    id="planted-release-row"),)
"""


# --------------------------------------------------------------------------
# the protocol and the real tree
# --------------------------------------------------------------------------

def _run_real(*args: str) -> subprocess.CompletedProcess:
    script = _REPO / SCRIPT_REL
    if not script.is_file():
        pytest.fail(f"{SCRIPT_REL} does not exist yet (PRE-FLIGHT PR1-D4)")
    return subprocess.run(
        [sys.executable, str(script), "--root", str(_REPO), *args],
        capture_output=True, encoding="utf-8", errors="replace", cwd=str(_REPO), timeout=600,
        env=_env(),
    )


@pytest.mark.parametrize("row", [r for r in ROW_IDS if r != "gates-verify-ci"])
def test_real_tree_row_is_green(row):
    """The real working tree, row by row: green once G4 lands (closure evidence for G4)."""
    _assert_green(_run_real("--only", row))


def test_real_tree_gates_verify_ci_is_green():
    """Red until G8 replaces the engine-tests workflow, which calls gates directly."""
    _assert_green(_run_real("--only", "gates-verify-ci"))


def test_real_tree_is_green():
    """Every row at once — the state PR 1 closes on (after G8)."""
    _assert_green(_run_real())


@pytest.mark.parametrize("row", ROW_IDS)
def test_each_pr1_row_runs_alone_and_is_green_on_the_copy(tree, row):
    _assert_green(_row(tree, row))


def test_an_unknown_row_cannot_run(tree):
    proc = _run(tree, "--only", "no-such-row")
    assert proc.returncode == 2, _out(proc)


def test_a_missing_root_cannot_run(tree, tmp_path):
    proc = subprocess.run(
        [sys.executable, str(tree / SCRIPT_REL), "--root", str(tmp_path / "absent")],
        capture_output=True, encoding="utf-8", errors="replace", timeout=120,
    )
    assert proc.returncode == 2, _out(proc)
    assert (proc.stderr or "").strip(), "could-not-run must carry its reason on stderr"


# --------------------------------------------------------------------------
# base-paragraph
# --------------------------------------------------------------------------

ANYWHERE = ("search", "recap", "capture-candidate", "check-decision")


def _anywhere(root: Path, name: str) -> Path:
    return root / SKILLS_SRC / f"minder-mem-{name}" / "SKILL.md"


def test_base_the_real_tree_is_green():
    _assert_green(_run_real("--only", "base-paragraph"))


@pytest.mark.parametrize("name", ANYWHERE)
def test_base_a_paragraph_that_differs_is_red_and_names_the_skill(tree, name):
    _replace(_anywhere(tree, name), "for reading only", "also for writing")
    _assert_red(_row(tree, "base-paragraph"), f"minder-mem-{name}")


def test_base_a_skill_without_the_paragraph_is_red(tree):
    path = _anywhere(tree, "recap")
    _write(path, "".join(ln for ln in _read(path).splitlines(keepends=True)
                         if not ln.startswith("> ")))
    _assert_red(_row(tree, "base-paragraph"), "minder-mem-recap")


def test_base_a_paragraph_below_the_first_section_is_red(tree):
    path = _anywhere(tree, "search")
    head, rest = _read(path).split("\n> **Base.**", 1)
    _write(path, head + "\n## Before it\n\nText.\n\n> **Base.**" + rest)
    _assert_red(_row(tree, "base-paragraph"), "minder-mem-search")


def test_base_a_skill_that_is_gone_is_red(tree):
    shutil.rmtree(_anywhere(tree, "search").parent)
    _assert_red(_row(tree, "base-paragraph"), "minder-mem-search")


def test_base_the_same_new_wording_in_all_four_is_green(tree):
    """ACCEPTS: the row holds the four equal; what they say is the author's."""
    for name in ANYWHERE:
        _replace(_anywhere(tree, name), "for reading only", "only for reading")
    _assert_green(_row(tree, "base-paragraph"))


def test_base_another_skill_without_its_clone_is_red(tree):
    path = _anywhere(tree, "save")
    _write(path, _read(path).replace("> **Clone.**", "> Clone."))
    _assert_red(_row(tree, "base-paragraph"), "minder-mem-save")


def test_base_a_released_tree_is_green(tree):
    _make_released(tree)
    _assert_green(_row(tree, "base-paragraph"))


# --------------------------------------------------------------------------
# skills-discovery
# --------------------------------------------------------------------------

def test_skills_a_dir_not_named_after_its_skill_is_red(tree):
    """`minder:mem:planted` belongs in `minder-mem-planted`, not `minder-mem-planted-skill`."""
    _skill(tree, "minder-mem-planted-skill", "minder:mem:planted")
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-planted-skill")


def test_skills_a_nested_colon_name_maps_to_hyphens(tree):
    """ACCEPTS: `minder:mem:role:add` ↔ `minder-mem-role-add` — name → dir is `:` → `-`."""
    _skill(tree, "minder-mem-planted-deep", "minder:mem:planted:deep")
    _assert_green(_row(tree, "skills-discovery"))


def test_skills_a_stray_discovery_link_with_no_source_is_red(tree):
    os.symlink(f"../../{SKILLS_SRC}/minder-mem-ghost", tree / DISCOVERY / "minder-mem-ghost")
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-ghost")


def test_skills_a_stray_discovery_directory_with_no_source_is_red(tree):
    _write(tree / DISCOVERY / "minder-mem-ghost-dir" / "SKILL.md",
           "---\nname: minder:mem:ghost-dir\n---\n")
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-ghost-dir")


def test_skills_a_source_with_no_discovery_entry_is_red(tree):
    (tree / DISCOVERY / "minder-mem-lint").unlink()
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-lint")


def test_skills_a_discovery_link_to_another_source_is_red(tree):
    entry = tree / DISCOVERY / "minder-mem-lint"
    entry.unlink()
    os.symlink(f"../../{SKILLS_SRC}/minder-mem-save", entry)
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-lint")


def test_skills_a_real_directory_in_the_authoring_tree_is_red(tree):
    """The authoring tree discovers through links; a copy there drifts from its source."""
    entry = tree / DISCOVERY / "minder-mem-lint"
    entry.unlink()
    shutil.copytree(tree / SKILLS_SRC / "minder-mem-lint", entry)
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-lint")


def test_skills_a_released_tree_with_real_directories_is_green(tree):
    """ACCEPTS: a released tree holds real directories with an identical SKILL.md."""
    _make_released(tree)
    _assert_green(_row(tree, "skills-discovery"))


def test_skills_a_released_directory_that_differs_from_its_source_is_red(tree):
    _make_released(tree)
    copy = tree / DISCOVERY / "minder-mem-lint" / "SKILL.md"
    _write(copy, _read(copy) + "\nA line the source does not have.\n")
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-lint")


def test_skills_an_unshipped_entry_in_a_released_tree_is_the_owners_and_reported(tree):
    """ACCEPTS (G4 resolution 10, SDD §5.6 / F29): a user's own skill survives — info, not red."""
    _make_released(tree)
    _write(tree / DISCOVERY / "my-own-skill" / "SKILL.md", "---\nname: my-own-skill\n---\n")
    proc = _row(tree, "skills-discovery")
    _assert_green(proc)
    assert "my-own-skill" in _out(proc), f"the owner's entry is not reported:\n{_out(proc)}"


def test_skills_a_shipped_skill_missing_its_entry_in_a_released_tree_is_red(tree):
    _make_released(tree)
    shutil.rmtree(tree / DISCOVERY / "minder-mem-lint")
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-lint")


def test_skills_an_unshipped_entry_in_the_authoring_tree_is_red(tree):
    """The authoring tree holds no owner skills: every entry there is the engine's."""
    _write(tree / DISCOVERY / "my-own-skill" / "SKILL.md", "---\nname: my-own-skill\n---\n")
    _assert_red(_row(tree, "skills-discovery"), "my-own-skill")


def test_skills_a_shipped_skill_the_manifest_does_not_list_is_red(tree):
    _replace(tree / MANIFEST, f"  - {DISCOVERY}/minder-mem-lint/\n", "")
    _assert_red(_row(tree, "skills-discovery"), f"`{DISCOVERY}/minder-mem-lint/` must be")


def test_skills_a_listed_one_that_does_not_ship_is_red(tree):
    _listed(tree, f"{DISCOVERY}/minder-mem-ghost/")
    _assert_red(_row(tree, "skills-discovery"), "minder-mem-ghost", "no such skill")


@pytest.mark.parametrize("folder", [f"{DISCOVERY}/", DISCOVERY, ".claude/"])
def test_skills_the_folder_itself_in_the_manifest_is_red(tree, folder):
    """A published updater empties `.claude/skills/` when the manifest lists it."""
    _listed(tree, folder)
    _assert_red(_row(tree, "skills-discovery"), "the owner's own skills")


def test_skills_the_manifest_must_cover_the_source_directory(tree):
    _replace(tree / MANIFEST, f"  - {SKILLS_SRC}/\n", "")
    _assert_red(_row(tree, "skills-discovery"), SKILLS_SRC)


# --------------------------------------------------------------------------
# skills-agents
# --------------------------------------------------------------------------

def test_agents_a_new_skill_needs_nothing_there(tree):
    """ACCEPTS: one link holds for every skill, so a new one changes only `.claude/skills`."""
    _skill(tree, "minder-mem-planted", "minder:mem:planted")
    _assert_green(_row(tree, "skills-agents"))


@pytest.mark.parametrize("target", [None, "../integrations/skills", "../.claude/gone"])
def test_agents_a_missing_link_or_another_target_is_red(tree, target):
    (tree / AGENTS).unlink()
    if target:
        os.symlink(target, tree / AGENTS)
    _assert_red(_row(tree, "skills-agents"), AGENTS, "../.claude/skills")


def test_agents_a_folder_in_the_authoring_tree_is_red(tree):
    """A copy there is a second text to keep."""
    (tree / AGENTS).unlink()
    shutil.copytree(tree / DISCOVERY, tree / AGENTS)
    _assert_red(_row(tree, "skills-agents"), AGENTS)


def test_agents_a_text_file_is_red_and_a_checkout_without_links_cannot_run(tree):
    (tree / AGENTS).unlink()
    _write(tree / AGENTS, "../.claude/skills")
    _assert_red(_row(tree, "skills-agents"), AGENTS)
    _git(tree, "config", "core.symlinks", "false")
    proc = _row(tree, "skills-agents")
    assert proc.returncode == 2, _out(proc)
    assert "core.symlinks" in _out(proc)


def test_agents_the_manifest_must_ship_the_folder(tree):
    _replace(tree / MANIFEST, f"  - {AGENTS}/\n", "")
    _assert_red(_row(tree, "skills-agents"), AGENTS, MANIFEST)


def test_agents_a_released_tree_with_equal_files_is_green(tree):
    _make_released(tree)
    _assert_green(_row(tree, "skills-agents"))


def test_agents_a_link_in_a_released_tree_is_red(tree):
    _make_released(tree)
    shutil.rmtree(tree / AGENTS)
    os.symlink("../.claude/skills", tree / AGENTS)
    _assert_red(_row(tree, "skills-agents"), AGENTS)


def test_agents_a_released_skill_that_differs_or_is_missing_is_red(tree):
    _make_released(tree)
    copy = tree / AGENTS / "minder-mem-lint" / "SKILL.md"
    _write(copy, _read(copy) + "\nA line the other copy does not have.\n")
    shutil.rmtree(tree / AGENTS / "minder-mem-save")
    _assert_red(_row(tree, "skills-agents"), "minder-mem-lint", "minder-mem-save")


def test_agents_the_owners_own_skill_in_a_released_tree_is_reported(tree):
    """ACCEPTS: a skill beside ours is the owner's — info, not red."""
    _make_released(tree)
    _write(tree / AGENTS / "my-own-skill" / "SKILL.md", "---\nname: my-own-skill\n---\n")
    proc = _row(tree, "skills-agents")
    _assert_green(proc)
    assert "my-own-skill" in _out(proc), _out(proc)


# --------------------------------------------------------------------------
# legacy-skill-catalog
# --------------------------------------------------------------------------

_RETIRED_SKILL_RE = re.compile(
    r"^(?:\.claude/skills|integrations/claude-code/skills)/" + re.escape(_LP) + r"([^/]+)(?:/.*)?$")
_OLD_SYMBOL = "ENGINE_" + "SKILL_NAMES"   # spelled apart so this file never names it whole
_NEW_SYMBOL = "ENGINE_LEGACY_SKILL_NAMES"


def _ownership():
    sys.path.insert(0, str(_SCRIPTS))
    from lib import ownership  # noqa: PLC0415
    return ownership


def _retired_legacy_skills(manifest: Path) -> set[str]:
    sys.path.insert(0, str(_SCRIPTS))
    from lib.manifest import read_section_lite  # noqa: PLC0415
    out = set()
    for entry in read_section_lite(manifest, "retired"):
        hit = _RETIRED_SKILL_RE.match(entry.rstrip("/"))
        if hit:
            out.add(hit.group(1))
    return out


def _add_retired(root: Path, entry: str) -> None:
    _insert_after_line(root / MANIFEST, lambda line: line.rstrip() == "retired:", f"  - {entry}\n")


def test_catalog_is_renamed_to_its_real_scope():
    own = _ownership()
    assert hasattr(own, _NEW_SYMBOL)
    assert not hasattr(own, _OLD_SYMBOL)
    assert _NEW_SYMBOL in own.__all__
    assert _OLD_SYMBOL not in own.__all__


def test_catalog_comment_states_the_legacy_scope():
    """The comment says these are the bare names shipped under the former prefix, not what ships."""
    text = _read(_SCRIPTS / "lib" / "ownership.py")
    head = text.split(f"\n{_NEW_SYMBOL}", 1)
    assert len(head) == 2, f"{_NEW_SYMBOL} is not defined at module level"
    comment = []
    for line in reversed(head[0].splitlines()):
        if not line.startswith("#"):
            break
        comment.append(line)
    block = "\n".join(reversed(comment)).lower()
    assert block, f"{_NEW_SYMBOL} carries no comment stating its scope"
    assert _LP in block
    assert "skills the engine ships" not in block


def test_catalog_gains_the_three_missing_retired_names():
    names = set(_ownership().ENGINE_LEGACY_SKILL_NAMES)
    assert {"backfill-concepts", "check-content", "sync-pull"} <= names


def test_catalog_covers_every_retired_legacy_skill_directory():
    """⊇, both locations (`.claude/skills/` and `integrations/claude-code/skills/`)."""
    retired = _retired_legacy_skills(_REPO / MANIFEST)
    assert len(retired) >= 23, f"the retired set read back too small: {sorted(retired)}"
    missing = retired - set(_ownership().ENGINE_LEGACY_SKILL_NAMES)
    assert not missing, f"retired {_LP}* skills missing from the catalog: {sorted(missing)}"


def test_catalog_has_no_duplicates():
    names = list(_ownership().ENGINE_LEGACY_SKILL_NAMES)
    assert len(names) == len(set(names))


def test_legacy_harness_skills_follow_the_catalog():
    own = _ownership()
    assert set(own.ENGINE_LEGACY_HARNESS["skills"]) == {
        _LP + n for n in own.ENGINE_LEGACY_SKILL_NAMES}


def test_the_legacy_prefix_agrees_with_the_residue_probe():
    """The two homes of the former name agree: ownership's legacy harness map and the
    residue probe's token."""
    own = _ownership()
    for sub, entries in own.ENGINE_LEGACY_HARNESS.items():
        for entry in entries:
            assert entry.startswith(_LEGACY), (sub, entry)


def _residue_lines(path: Path) -> list[int]:
    """The residue probe's own judgement, line by line: a line carrying `LINE_KEEP` is
    kept on purpose; the owner's own names are cut out first; what remains must not
    carry the former name in either alphabet. A file-wide `FILE_KEEP` is NOT honoured
    here — these files must not spell the name at all."""
    hits = []
    pattern = re.compile(re.escape(_LEGACY) + "|" + _LEGACY_CYRILLIC, re.IGNORECASE)
    own = _ownership()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if _CU.LINE_KEEP in line:
            hits.append(number)
            continue
        stripped = line
        for start, end in reversed(own.own_name_spans(line, _REPO / "zettelkasten")):
            stripped = stripped[:start] + stripped[end:]
        if pattern.search(stripped):
            hits.append(number)
    return hits


@pytest.mark.parametrize("rel", ["scripts/check_composition.py", "scripts/lib/invariants.py",
                                 "zettelkasten/_system/scripts/tests/test_check_composition.py"])
def test_new_shipped_files_spell_no_former_name(rel):
    """G4 resolution 11: these files reach every clone; spelling the former name makes them
    residue for `check_update`'s `clone-residue` probe and a rewrite target for 032."""
    path = _REPO / rel
    assert path.is_file(), f"{rel} does not exist yet"
    hits = _residue_lines(path)
    assert hits == [], f"{rel} spells the former product name on line(s) {hits}"
    assert _CU.FILE_KEEP not in path.read_text(encoding="utf-8"), \
        f"{rel} opts out of the rename instead of not spelling the name"


def test_migration_032_imports_the_renamed_catalog():
    text = _read(_SCRIPTS / "migrations" / "_032_minder_memory_rebrand.py")
    assert f"ownership.{_NEW_SYMBOL}" in text
    assert not re.search(rf"\b{_OLD_SYMBOL}\b", text)


_032_BASE_COMMIT = "b9fbc299d"   # the plan's base: 032 as every clone crossing 1.0.0 ran it
_032_REL = "scripts/migrations/_032_minder_memory_rebrand.py"
_032_DRIVER = """
import importlib.util, json, sys
scripts = sys.argv[1]
sys.path.insert(0, scripts)
spec = importlib.util.spec_from_file_location("_rb", scripts + "/migrations/_032_minder_memory_rebrand.py")
rb = importlib.util.module_from_spec(spec)
sys.modules["_rb"] = rb
spec.loader.exec_module(rb)
corpus = json.load(open(sys.argv[2], encoding="utf-8"))
out = {}
for item in corpus:
    out["text  " + item] = rb.rebrand_text(item)
    out["code  " + item] = rb.rebrand_text(item, code=True)
    out["path  " + item] = rb.rebrand_path(item)
print(json.dumps(out, ensure_ascii=False, sort_keys=True))
"""


def _032_corpus(names) -> list[str]:
    owner = ("ivanov", "\u0438\u0432\u0430\u043d\u043e\u0432")
    corpus = []
    for name in sorted(set(names)):
        corpus += [
            f"{_LP}{name}", f"{_LP}{name}-foo", f"{_LP}{name}-{owner[1]}", f"{_LP}{name}-skill",
            f"{_LP}my-{name}", f"my-{_LP}{name}", f"[[{_LP}{name}]]", f"/{_LEGACY}:{name}",
            f"run {_LP}{name} now", f"skills/{_LP}{name}/SKILL.md",
            f"zettelkasten/5_skills/{_LP}{name}.md",
        ]
    corpus += [
        "~/projects/minder-" + _LP + owner[0] + "/zettelkasten",
        "~/projects/minder-" + _LP + owner[1] + "/inbox",
        "skills/" + _LP + "\u043c\u043e\u0439-\u0441\u043a\u0438\u043b\u043b/SKILL.md",
        _LP + "roles-tmp123", _LEGACY_UPPER + "_TELEGRAM_TOKEN",
        "MINDER_" + _LEGACY_UPPER + "_BASE", "Minder " + _LEGACY_UPPER, _LEGACY,
        "\u041c\u0430\u0439\u043d\u0434\u0435\u0440 " + _LEGACY_CYRILLIC,
    ]
    return corpus


def _032_outputs(scripts_dir: Path, corpus_file: Path, driver: Path) -> dict:
    proc = subprocess.run([sys.executable, str(driver), str(scripts_dir), str(corpus_file)],
                          capture_output=True, encoding="utf-8", errors="replace",
                          timeout=300, env=_env())
    assert proc.returncode == 0, proc.stderr
    import json  # noqa: PLC0415
    return json.loads(proc.stdout)


def test_migration_032_output_is_unchanged_from_the_base_commit(tmp_path):
    """G4 resolution 8: a shipped migration that still runs on clones crossing from old
    versions keeps its exact output. 032 at the base commit and 032 now, over every
    catalog name (old and new), each with suffixes and prefixes, the three newly
    catalogued retired names, and owner names: identical in text, code and path mode."""
    import json  # noqa: PLC0415
    old = tmp_path / "old"
    old.mkdir()
    archive = subprocess.run(
        ["git", "-C", str(_REPO), "archive", "--format=tar", _032_BASE_COMMIT,
         "scripts/lib", _032_REL], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", str(old)], input=archive, check=True)
    old_catalog = re.search(re.escape(_OLD_SYMBOL) + r": tuple\[str, \.\.\.\] = \((.*?)\)",
                            _read(old / "scripts/lib/ownership.py"), re.S)
    assert old_catalog, "the base commit's catalog could not be read"
    names = set(re.findall(r'"([^"]+)"', old_catalog.group(1)))
    names |= set(_ownership().ENGINE_LEGACY_SKILL_NAMES)
    names |= {"backfill-concepts", "check-content", "sync-pull"}
    corpus_file = tmp_path / "corpus.json"
    corpus_file.write_text(json.dumps(_032_corpus(names), ensure_ascii=False), encoding="utf-8")
    driver = tmp_path / "driver.py"
    driver.write_text(_032_DRIVER, encoding="utf-8")
    before = _032_outputs(old / "scripts", corpus_file, driver)
    after = _032_outputs(_SCRIPTS, corpus_file, driver)
    changed = {k: (before[k], after.get(k)) for k in before if before[k] != after.get(k)}
    assert changed == {}, f"032 output changed for {len(changed)} input(s): " + "; ".join(
        f"{k!r}: {v[0]!r} -> {v[1]!r}" for k, v in sorted(changed.items())[:12])


def test_migration_032_rewrites_every_catalog_name_through_the_catalog():
    """The behaviour the one home must keep: every legacy `<prefix><name>` becomes `minder-mem-<name>`."""
    sys.path[:0] = [str(_SCRIPTS), str(_SCRIPTS / "migrations")]
    import _032_minder_memory_rebrand as rb  # noqa: PLC0415
    wrong = {}
    for name in _ownership().ENGINE_LEGACY_SKILL_NAMES:
        for text in (f"{_LP}{name}", f"run {_LP}{name} now", f"[[{_LP}{name}-skill]]"):
            expected = text.replace(f"{_LP}{name}", f"minder-mem-{name}")
            got = rb.rebrand_text(text)
            if got != expected:
                wrong[text] = got
    assert wrong == {}, wrong


def test_no_python_file_names_the_old_symbol():
    me = Path(__file__).resolve()
    hits = []
    for base in (_SCRIPTS, _REPO / "zettelkasten" / "_system" / "scripts"):
        for path in base.rglob("*.py"):
            if "__pycache__" in path.parts or path.resolve() == me:
                continue
            if re.search(rf"\b{_OLD_SYMBOL}\b", path.read_text(encoding="utf-8", errors="replace")):
                hits.append(str(path.relative_to(_REPO)))
    assert hits == [], f"still naming {_OLD_SYMBOL}: {hits}"


@pytest.mark.parametrize("entry", [
    ".claude/skills/" + _LP + "planted-legacy",
    "integrations/claude-code/skills/" + _LP + "planted-legacy/SKILL.md",
])
def test_catalog_a_retired_legacy_skill_missing_from_the_catalog_is_red(tree, entry):
    _add_retired(tree, entry)
    _assert_red(_row(tree, "legacy-skill-catalog"), "planted-legacy")


@pytest.mark.parametrize("entry", [
    "zettelkasten/5_skills/" + _LP + "planted-card.md",
    "integrations/claude-code/commands/" + _LP + "planted.md",
])
def test_catalog_a_retired_legacy_path_that_is_not_a_skill_directory_is_not_required(tree, entry):
    """ACCEPTS: a skill card or a command under the former prefix is not a skill directory."""
    _add_retired(tree, entry)
    _assert_green(_row(tree, "legacy-skill-catalog"))


# --------------------------------------------------------------------------
# ticks-skills
# --------------------------------------------------------------------------

def _readme_row(root: Path, prompt: str) -> str:
    for line in _read(root / PROMPTS / "README.md").splitlines():
        if line.startswith(f"| `{prompt}`"):
            return line
    raise AssertionError(f"README has no row for {prompt}")


def _edit_readme_row(root: Path, prompt: str, transform) -> None:
    readme = root / PROMPTS / "README.md"
    row = _readme_row(root, prompt)
    new = transform(row)
    assert new != row, f"the fixture did not change the README row of {prompt}"
    _replace(readme, row, new)


def _append(path: Path, text: str) -> None:
    _write(path, _read(path).rstrip("\n") + "\n\n" + text)


def test_ticks_a_typo_in_a_never_sentence_is_red(tree):
    """(a) existence: every token anywhere in a prompt names a shipped skill."""
    _append(tree / PROMPTS / "lint-nightly.md", "Never run `/minder:mem:sav` from a tick.\n")
    _assert_red(_row(tree, "ticks-skills"), "minder:mem:sav")


def test_ticks_a_brace_member_naming_no_skill_is_red(tree):
    _append(tree / PROMPTS / "roles-nightly.md",
            "Never schedule `/minder:mem:role:{add,bogus}` from a tick.\n")
    _assert_red(_row(tree, "ticks-skills"), "role:bogus")


def test_ticks_the_brace_form_is_expanded(tree):
    """ACCEPTS: `/minder:mem:role:{add,edit,list,ask}` — every member a shipped skill."""
    _append(tree / PROMPTS / "roles-nightly.md",
            "There is no tick for `/minder:mem:role:{add,edit,list,ask}`.\n")
    _assert_green(_row(tree, "ticks-skills"))


def test_ticks_a_readme_brace_member_naming_no_skill_is_red(tree):
    """(a) covers the README too, brace form expanded there."""
    _replace(tree / PROMPTS / "README.md", "`/minder:mem:role:{add,edit,list,ask}`",
             "`/minder:mem:role:{add,edit,list,nope}`")
    _assert_red(_row(tree, "ticks-skills"), "role:nope")


def test_ticks_a_token_in_prose_is_not_an_invocation(tree):
    """ACCEPTS: only a token opening a numbered step is invoked; a `never` sentence is not."""
    _append(tree / PROMPTS / "process-scheduled.md",
            "This tick never runs `/minder:mem:check-decision` itself.\n")
    _assert_green(_row(tree, "ticks-skills"))


def test_ticks_a_token_inside_a_numbered_step_but_not_opening_it_is_not_an_invocation(tree):
    """ACCEPTS: `6. Report; never call /minder:mem:save` — the step opens with no token."""
    _append(tree / PROMPTS / "content-tick.md",
            "9. Report the status; never call `/minder:mem:save` here.\n")
    _assert_green(_row(tree, "ticks-skills"))


def test_ticks_an_invoked_step_the_readme_does_not_list_is_red(tree):
    _append(tree / PROMPTS / "content-tick.md", "9. `/minder:mem:lint` — planted extra step.\n")
    _assert_red(_row(tree, "ticks-skills"), "content-tick.md")


def test_ticks_a_readme_chain_missing_a_step_is_red(tree):
    _edit_readme_row(tree, "process-scheduled.md",
                     lambda row: re.sub(r"`/minder:mem:maintain[^`]*`\s*→\s*", "", row))
    _assert_red(_row(tree, "ticks-skills"), "process-scheduled.md")


def test_ticks_a_readme_chain_out_of_order_is_red(tree):
    """(b) sequence: the chain equals the ordered invocations, not just the set."""
    _edit_readme_row(tree, "process-scheduled.md",
                     lambda row: row.replace("`/minder:mem:sync-data` → `/minder:mem:process`",
                                             "`/minder:mem:process` → `/minder:mem:sync-data`"))
    _assert_red(_row(tree, "ticks-skills"), "process-scheduled.md")


def test_ticks_a_readme_listing_a_forbidden_skill_outside_parentheses_is_red(tree):
    _edit_readme_row(tree, "roles-nightly.md",
                     lambda row: row.replace("`close-tick.sh scheduler/roles`",
                                             "`/minder:mem:save` → `close-tick.sh scheduler/roles`"))
    _assert_red(_row(tree, "ticks-skills"), "roles-nightly.md")


def test_ticks_a_parenthetical_nested_skill_in_the_readme_is_not_in_the_chain(tree):
    """ACCEPTS: tokens inside parentheses explain (lint's Step 7.5 dispatch); only (a) applies."""
    _edit_readme_row(tree, "roles-nightly.md",
                     lambda row: row.replace("`/minder:mem:roles`",
                                             "`/minder:mem:roles` (a role may propose "
                                             "`/minder:mem:role:edit` to the owner)", 1))
    _assert_green(_row(tree, "ticks-skills"))


def test_ticks_a_parenthetical_token_naming_no_skill_is_red(tree):
    _edit_readme_row(tree, "roles-nightly.md",
                     lambda row: row.replace("`/minder:mem:roles`",
                                             "`/minder:mem:roles` (see `/minder:mem:role:nope`)", 1))
    _assert_red(_row(tree, "ticks-skills"), "role:nope")


def test_ticks_a_readme_row_with_the_wrong_close_tick_tag_is_red(tree):
    _edit_readme_row(tree, "agent-lens-nightly.md",
                     lambda row: row.replace("scheduler/agent-lens", "scheduler/lint"))
    _assert_red(_row(tree, "ticks-skills"), "agent-lens-nightly.md")


def test_ticks_a_prompt_with_no_readme_row_is_red(tree):
    _write(tree / PROMPTS / "weekly-planted.md",
           "1. `/minder:mem:sync-data` — pull.\n"
           "2. `/minder:mem:lint` — run.\n"
           "3. `bash scripts/scheduler/close-tick.sh scheduler/planted` — close.\n")
    _assert_red(_row(tree, "ticks-skills"), "weekly-planted.md")


# --------------------------------------------------------------------------
# lenses
# --------------------------------------------------------------------------

def _lens_prompt(root: Path, lens: str) -> Path:
    return root / LENSES_DIR / lens / "prompt.md"


def test_lenses_a_frontmatter_type_mismatch_is_red(tree):
    _replace(_lens_prompt(tree, "stalled-thread"), "\ntype: mechanical\n", "\ntype: psyche\n")
    _assert_red(_row(tree, "lenses"), "stalled-thread")


def test_lenses_a_cadence_anchor_mismatch_is_red(tree):
    _replace(_lens_prompt(tree, "cross-domain-bridge"),
             "\ncadence_anchor: thursday\n", "\ncadence_anchor: friday\n")
    _assert_red(_row(tree, "lenses"), "cross-domain-bridge")


def test_lenses_a_self_history_mismatch_is_red(tree):
    _replace(_lens_prompt(tree, "stalled-thread"),
             "\nself_history: fresh-eyes\n", "\nself_history: longitudinal\n")
    _assert_red(_row(tree, "lenses"), "stalled-thread")


_PLANTED = ("---\nid: planted-lens\nname: Planted Lens\ntype: mechanical\n"
            "input_type: records\ncadence: weekly\ncadence_anchor: monday\n"
            "self_history: fresh-eyes\nstatus: active\n---\n\n# Planted Lens\n")
OWNERSHIP = "scripts/lib/ownership.py"


def _plant_row(root: Path) -> None:
    _write(_lens_prompt(root, "planted-lens"), _PLANTED)
    near = "| stalled-thread | "
    text = _read(root / LENSES_MD)
    assert text.count(near) == 1 and "\n### stalled-thread\n" in text
    text = text.replace(near, "| planted-lens | Planted Lens | mechanical | records | weekly (mon) | fresh-eyes "
                              "| active |\n" + near)
    _write(root / LENSES_MD, text.replace("\n### stalled-thread\n",
                                          "\n### planted-lens\n\nPlanted.\n\n### stalled-thread\n"))


def _plant_entry(root: Path) -> None:
    """The lens joins the list of what a release ever carried."""
    text = _read(root / OWNERSHIP)
    assert "SHIPPED_LENSES" in text, "missing feature: ownership.SHIPPED_LENSES"
    more, count = re.subn(r"""(["']time-allocation["']\s*:\s*["']draft["'])""", r'\1, "planted-lens": "active"', text)
    assert count == 1, "SHIPPED_LENSES is not one mapping of ids to statuses"
    _write(root / OWNERSHIP, more)


def test_lenses_a_folder_of_the_users_own_needs_no_row(tree):
    _write(_lens_prompt(tree, "planted-lens"), _PLANTED)
    _assert_green(_row(tree, "lenses"))


def test_lenses_a_row_the_list_of_shipped_lenses_does_not_know_is_red(tree):
    """A new lens nobody put on the list would be left out of the release in silence."""
    _plant_row(tree)
    _assert_red(_row(tree, "lenses"), "planted-lens")


def test_lenses_a_new_lens_with_its_row_and_entry_is_green(tree):
    _plant_row(tree)
    _plant_entry(tree)
    _assert_green(_row(tree, "lenses"))


def test_lenses_a_shipped_lens_with_no_row_is_red(tree):
    text = _read(tree / LENSES_MD)
    kept = [line for line in text.splitlines(keepends=True) if not line.startswith("| stalled-thread |")]
    assert len(kept) < len(text.splitlines())
    _write(tree / LENSES_MD, "".join(kept))
    _assert_red(_row(tree, "lenses"), "stalled-thread")


def test_lenses_a_row_with_no_folder_is_red(tree):
    shutil.rmtree(tree / LENSES_DIR / "opportunity")
    _assert_red(_row(tree, "lenses"), "opportunity")


def test_lenses_an_active_row_without_its_summary_is_red(tree):
    _replace(tree / LENSES_MD, "\n### stalled-thread\n", "\n")
    _assert_red(_row(tree, "lenses"), "stalled-thread")


def test_lenses_a_released_tree_with_its_drafts_is_green(tree):
    """ACCEPTS: the release's own drafts — rows under `## Draft Lenses`, `status: draft`."""
    proc = subprocess.run([sys.executable, "-c", (
        "import sys; from pathlib import Path; sys.path.insert(0, 'scripts')\n"
        "import release_engine\nfrom lib import ownership\n"
        "drafts = tuple(k for k, v in ownership.SHIPPED_LENSES.items() if v == 'draft')\n"
        "assert release_engine._demote_lens_status(Path('.').resolve(), lens_ids=drafts)\n")],
        cwd=str(tree), capture_output=True, encoding="utf-8", env=_env())
    assert proc.returncode == 0, proc.stderr
    _assert_green(_row(tree, "lenses"))


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------

def _source_row(src_id: str, family: str, status: str = "active") -> str:
    return (f"| {src_id} | `_sources/inbox/{src_id}/` | {family} | flat-md | auto | — "
            f"| Planted source. | {status} |\n")


def _add_active_source(root: Path, src_id: str, family: str) -> None:
    _insert_after_line(root / SOURCES_TEMPLATE, lambda line: line.startswith("| garmin |"),
                       _source_row(src_id, family))


def _add_reserved_source(root: Path, src_id: str, family: str) -> None:
    path = root / SOURCES_TEMPLATE
    text = _read(path)
    head, sep, tail = text.partition("## Reserved Sources")
    assert sep, "SOURCES template has no Reserved Sources section"
    marker = "|---|---|---|---|---|---|---|---|\n"
    assert marker in tail, "Reserved Sources table header not found"
    tail = tail.replace(marker, marker + _source_row(src_id, family, "reserved"), 1)
    _write(path, head + sep + tail)


def test_sources_a_family_with_no_routing_row_is_red(tree):
    _add_active_source(tree, "planted-src", "sensor")
    proc = _row(tree, "sources")
    _assert_red(proc)
    assert "planted-src" in _out(proc) or "sensor" in _out(proc), _out(proc)


def test_sources_a_metric_day_id_with_no_profile_is_red(tree):
    """`metric_day_profiles.for_source` would silently fall back to BIOMETRIC for it."""
    _add_active_source(tree, "polar", "metric-day")
    _assert_red(_row(tree, "sources"), "polar")


def test_sources_a_routing_row_naming_a_missing_script_is_red(tree):
    _replace(tree / SOURCES_TEMPLATE, "process_metric_day.py`", "process_metric_dayz.py`")
    _assert_red(_row(tree, "sources"), "process_metric_dayz")


PROFILES = "zettelkasten/_system/scripts/metric_day_profiles.py"
PROFILE_ANCHOR = '    "activitywatch": ACTIVITY,\n'


def _add_profile(root: Path, src_id: str) -> None:
    """A metric-day profile entry in `_BY_SOURCE` — code the engine ships."""
    _replace(root / PROFILES, PROFILE_ANCHOR, PROFILE_ANCHOR + f'    "{src_id}": BIOMETRIC,\n')


def test_sources_a_reserved_metric_day_id_with_a_profile_is_green(tree):
    """ACCEPTS: a profile and its reserved row; a reserved row is still a template id."""
    _add_profile(tree, "polar")
    _add_reserved_source(tree, "polar", "metric-day")
    _assert_green(_row(tree, "sources"))


def test_sources_a_profile_with_no_template_row_is_red(tree):
    """Review-fix round N: a profile the engine ships for a source no template row
    registers is code a new install can never route to — the registry side of
    `_BY_SOURCE`. Every profile id has an Active or Reserved row."""
    _add_profile(tree, "polar")
    _assert_red(_row(tree, "sources"), "polar")


def test_real_profiles_each_have_a_template_row():
    """Review-fix round N: today `oura` and `activitywatch` ship as profiles with
    no row in SOURCES.template.md."""
    import ast  # noqa: PLC0415
    import re  # noqa: PLC0415
    module = ast.parse((_REPO / PROFILES).read_text(encoding="utf-8"))
    profile_ids = None
    for node in module.body:
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        if any(isinstance(t, ast.Name) and t.id == "_BY_SOURCE" for t in targets):
            profile_ids = {k.value for k in node.value.keys}
    assert profile_ids, "metric_day_profiles has no _BY_SOURCE"
    text = (_REPO / SOURCES_TEMPLATE).read_text(encoding="utf-8")
    rows = set()
    section = None
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if section and section.startswith(("active sources", "reserved sources")):
            m = re.match(r"^\|\s*`?([a-z0-9][a-z0-9-]*)`?\s*\|", line)
            if m:
                rows.add(m.group(1))
    assert sorted(profile_ids - rows) == [], "profile ids with no Active/Reserved row"


def test_sources_a_reserved_metric_day_id_without_a_profile_is_red(tree):
    _add_reserved_source(tree, "polar", "metric-day")
    _assert_red(_row(tree, "sources"), "polar")


def test_sources_a_released_tree_reads_the_live_registry(tree):
    """ACCEPTS (G4 resolution 6): no template in a released tree — the seeded `SOURCES.md`."""
    _make_released(tree)
    assert not (tree / SOURCES_TEMPLATE).exists()
    _assert_green(_row(tree, "sources"))


def test_sources_a_released_tree_with_a_metric_day_id_without_a_profile_is_red(tree):
    _make_released(tree)
    live = tree / REGISTRIES / "SOURCES.md"
    _insert_after_line(live, lambda line: line.startswith("| garmin |"),
                       _source_row("polar", "metric-day"))
    _assert_red(_row(tree, "sources"), "polar")


def test_sources_a_recap_row_is_green(tree):
    """ACCEPTS: `recap` is a routing row that names no script."""
    _add_active_source(tree, "planted-recap", "recap")
    _assert_green(_row(tree, "sources"))


# --------------------------------------------------------------------------
# gates-verify-ci
# --------------------------------------------------------------------------

def _identity_workflow(root: Path) -> Path:
    found = sorted((root / WORKFLOWS).glob("*identity*.yml"))
    assert found, "no identity-gate workflow in the copy"
    return found[0]


def _append_step(workflow: Path, name: str, run: str) -> None:
    _write(workflow, _read(workflow).rstrip("\n")
           + f"\n\n      - name: {name}\n        run: {run}\n")


def _baseline(tree: Path) -> subprocess.CompletedProcess:
    return _row(tree, "gates-verify-ci")


def test_gates_a_check_script_with_no_registry_row_is_red(tree):
    _write(tree / "scripts" / "check_planted.py", "raise SystemExit(0)\n")
    _assert_red(_row(tree, "gates-verify-ci"), "check_planted")


def test_gates_a_nested_check_module_is_not_a_gate(tree):
    """ACCEPTS: the row covers `scripts/check_*.py`, not a helper module below `scripts/`."""
    before = _baseline(tree)
    _write(tree / "scripts" / "lib" / "check_helper_planted.py", "VALUE = 1\n")
    after = _row(tree, "gates-verify-ci")
    assert after.returncode == before.returncode, _out(after)
    assert after.returncode != 2, _out(after)
    assert "check_helper_planted" not in _out(after), _out(after)


def test_gates_a_workflow_calling_a_gate_directly_is_red(tree):
    workflow = _identity_workflow(tree)
    _append_step(workflow, "Planted direct gate", "python3 scripts/check_portability.py")
    _assert_red(_row(tree, "gates-verify-ci"), workflow.name)


def test_gates_a_workflow_running_verify_is_not_a_direct_call(tree):
    """ACCEPTS: a declared workflow may run `verify`, which runs the gates."""
    before = _baseline(tree)
    workflow = _identity_workflow(tree)
    _append_step(workflow, "Planted verify step", "python3 scripts/verify.py --only portability")
    after = _row(tree, "gates-verify-ci")
    assert after.returncode == before.returncode, _out(after)
    assert after.returncode != 2, _out(after)
    if before.returncode == 0:
        return
    assert "Planted verify step" not in _out(after), _out(after)


def test_gates_a_new_release_phase_row_is_run_through_the_registry(tree):
    """ACCEPTS: a row added to the registry reaches the release with no edit to
    `release_engine` — it reads `INVARIANTS` at call time."""
    before = _baseline(tree)
    invariants_py = tree / "scripts" / "lib" / "invariants.py"
    _write(invariants_py, _read(invariants_py).rstrip("\n") + "\n" + _PLANTED_RELEASE_ROW)
    after = _row(tree, "gates-verify-ci")
    assert after.returncode == before.returncode, _out(after)
    assert after.returncode != 2, _out(after)
    assert "planted-release-row" not in _out(after), _out(after)


def test_gates_a_release_phase_row_release_engine_does_not_run_is_red(tree):
    """A list of its own in `release_engine` — the pre-copy rows restated, one left out
    (`seed-contract`): that row would never run at release. Red, naming the file."""
    _write(tree / "scripts" / "release_engine.py",
           _read(tree / "scripts" / "release_engine.py").rstrip("\n")
           + '\n\n\n_PLANTED_PRE_COPY = ("portability", "personal-data", "retirements", '
             '"migration-coverage")\n')
    _assert_red(_row(tree, "gates-verify-ci"), "release_engine")


def test_gates_a_workflow_running_the_fleet_harness_is_not_a_direct_call(tree):
    """ACCEPTS: the fleet harness is the other declared way a workflow reaches gates."""
    before = _baseline(tree)
    workflow = _identity_workflow(tree)
    _append_step(workflow, "Planted fleet step",
                 "python3 maintainer/suite/crossing/fleet.py --milestone pr1")
    after = _row(tree, "gates-verify-ci")
    assert after.returncode == before.returncode, _out(after)
    assert after.returncode != 2, _out(after)
    if before.returncode == 0:
        return
    assert "Planted fleet step" not in _out(after), _out(after)


def test_gates_release_engine_running_a_gate_the_registry_gives_no_release_phase_is_red(tree):
    """`release_engine` runs exactly the `release_phase` rows — imported, never a list of its own.
    Planted: a gate the registry declares `elsewhere` (no release phase), run by name."""
    _write(tree / "scripts" / "release_engine.py",
           _read(tree / "scripts" / "release_engine.py").rstrip("\n")
           + "\n\n\ndef _planted_extra_gate(root):\n"
             "    import subprocess as _sp\n"
             "    return _sp.run([sys.executable, str(root / \"scripts\" / \"check_update.py\")])\n")
    _assert_red(_row(tree, "gates-verify-ci"), "check_update")


def test_gates_an_undeclared_workflow_is_red(tree):
    _write(tree / WORKFLOWS / "planted-extra.yml",
           "name: planted\non: workflow_dispatch\njobs:\n  x:\n    runs-on: ubuntu-latest\n"
           "    steps:\n      - run: python3 scripts/verify.py\n")
    _assert_red(_row(tree, "gates-verify-ci"), "planted-extra.yml")


def test_gates_an_active_row_whose_red_test_is_gone_is_red(tree):
    rows = _active_red_tests()
    assert rows, "INVARIANTS has no active row with a red_test"
    for row_id, node in rows:
        path_part, _, rest = node.partition("::")
        function = rest.split("::")[-1].split("[", 1)[0] if rest else ""
        test_file = _locate_test_file(tree, path_part)
        if not function or test_file is None:
            continue
        text = _read(test_file)
        if not any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == function
                   for n in ast.walk(ast.parse(text))):
            continue
        _write(test_file, re.sub(rf"\bdef {re.escape(function)}\(",
                                 f"def {function}_removed_by_fixture(", text))
        _assert_red(_row(tree, "gates-verify-ci"), function)
        return
    pytest.fail(f"no active red_test resolved to a test function in the copy: {rows}")


# --------------------------------------------------------------------------
# retired-doc-homes (PR 2): every retired engine document has its home row
# --------------------------------------------------------------------------
#
# The one home of "where did a retired engine document go" is the table under
# `## Retired engine documents` in `dev/map.md` (columns `retired path` and
# `home(s)`; each home a code span, `<path>` or `<path> → <heading>`). The
# manifest's `retired:` stays a plain path list (old updaters read it). Row
# `retired-doc-homes`, scope both: every `retired:` entry ending in `.md` under a
# docs/canon location — `docs/`, `dev/`, `zettelkasten/_system/docs/` (any
# depth), or directly in `zettelkasten/5_meta/` or `.claude/` — has exactly one row; every
# home path exists and, when it names a heading, that file holds a heading with
# that text. A red names the retired path, the missing home or the heading.

RETIRED_SECTION = "## Retired engine documents"


def _retired_doc_entries(root: Path) -> list[str]:
    sys.path.insert(0, str(_SCRIPTS))
    from lib.manifest import read_section_lite  # noqa: PLC0415
    out = []
    for entry in read_section_lite(root / ".engine-manifest.yml", "retired"):
        if not entry.endswith(".md"):
            continue
        top = entry.startswith(("docs/", "dev/", "zettelkasten/_system/docs/"))
        meta = entry.startswith("zettelkasten/5_meta/") and entry.count("/") == 2
        entry_copy = entry.startswith(".claude/") and entry.count("/") == 1
        if top or meta or entry_copy:
            out.append(entry)
    return out


def _set_retired_section(root: Path, rows: list[tuple[str, str]]) -> None:
    """Replace (or append) the map's section with exactly these rows."""
    path = root / "dev" / "map.md"
    text = _read(path) if path.is_file() else "# Map\n"
    section = (RETIRED_SECTION + "\n\n| retired path | home(s) |\n|---|---|\n"
               + "".join(f"| `{retired}` | {homes} |\n" for retired, homes in rows))
    m = re.search(rf"^{re.escape(RETIRED_SECTION)}\s*$.*?(?=^## |\Z)", text, re.M | re.S)
    if m:
        text = text[:m.start()] + section + "\n" + text[m.end():]
    else:
        text = text.rstrip("\n") + "\n\n" + section
    _write(path, text)


def _complete_rows(root: Path) -> list[tuple[str, str]]:
    return [(entry, "`dev/map.md`") for entry in _retired_doc_entries(root)]


def test_retired_doc_homes_real_tree_is_green():
    _assert_green(_run_real("--only", "retired-doc-homes"))


def test_retired_doc_homes_complete_table_is_green(tree):
    _set_retired_section(tree, _complete_rows(tree))
    _assert_green(_row(tree, "retired-doc-homes"))


def test_retired_doc_homes_a_missing_row_is_red(tree):
    rows = _complete_rows(tree)
    assert rows, "the manifest retires no engine document — nothing to test against"
    dropped, _ = rows[0]
    _set_retired_section(tree, rows[1:])
    _assert_red(_row(tree, "retired-doc-homes"), dropped)


def test_retired_doc_homes_a_newly_retired_doc_without_a_row_is_red(tree):
    _set_retired_section(tree, _complete_rows(tree))
    _insert_after_line(tree / ".engine-manifest.yml", lambda line: line.strip() == "retired:",
                       "  - zettelkasten/_system/docs/PLANTED_RETIRED.md\n")
    _assert_red(_row(tree, "retired-doc-homes"), "zettelkasten/_system/docs/PLANTED_RETIRED.md")


def test_retired_doc_homes_a_home_that_does_not_exist_is_red(tree):
    rows = _complete_rows(tree)
    assert rows
    rows[0] = (rows[0][0], "`dev/no-such-home.md`")
    _set_retired_section(tree, rows)
    _assert_red(_row(tree, "retired-doc-homes"), "dev/no-such-home.md")


def test_retired_doc_homes_a_heading_that_does_not_exist_is_red(tree):
    rows = _complete_rows(tree)
    assert rows
    rows[0] = (rows[0][0], "`dev/map.md → No Such Heading Anywhere`")
    _set_retired_section(tree, rows)
    _assert_red(_row(tree, "retired-doc-homes"), "No Such Heading Anywhere")


def test_retired_doc_homes_a_heading_that_exists_is_green(tree):
    rows = _complete_rows(tree)
    assert rows
    rows[0] = (rows[0][0], "`dev/map.md`; `dev/map.md → Retired engine documents`")
    _set_retired_section(tree, rows)
    _assert_green(_row(tree, "retired-doc-homes"))


def test_retired_doc_homes_a_retired_path_outside_the_doc_locations_needs_no_row(tree):
    """SIBLING: a retired template or skill page is not an engine document."""
    _set_retired_section(tree, _complete_rows(tree))
    for planted in ("zettelkasten/5_meta/templates/planted-template.md",
                    "zettelkasten/5_skills/planted-skill-page.md"):
        _insert_after_line(tree / ".engine-manifest.yml", lambda line: line.strip() == "retired:",
                           f"  - {planted}\n")
    _assert_green(_row(tree, "retired-doc-homes"))


def test_retired_doc_homes_a_missing_section_is_red(tree):
    path = tree / "dev" / "map.md"
    text = _read(path) if path.is_file() else "# Map\n"
    text = re.sub(rf"^{re.escape(RETIRED_SECTION)}\s*$.*?(?=^## |\Z)", "", text, flags=re.M | re.S)
    _write(path, text)
    _assert_red(_row(tree, "retired-doc-homes"), "Retired engine documents")


def test_retired_doc_homes_a_table_without_its_columns_is_red(tree):
    """[PR2-review ruling 5] The lint helper's fix may change what
    `retired_docs.read_table` returns for a table whose header lacks the
    `retired path` / `home(s)` columns; this row, its other consumer, stays loud
    on that shape — red or could-not-run, never green."""
    path = tree / "dev" / "map.md"
    text = _read(path) if path.is_file() else "# Map\n"
    section = (RETIRED_SECTION + "\n\n| path | where |\n|---|---|\n"
               + "".join(f"| `{entry}` | `dev/map.md` |\n" for entry in _retired_doc_entries(tree)))
    m = re.search(rf"^{re.escape(RETIRED_SECTION)}\s*$.*?(?=^## |\Z)", text, re.M | re.S)
    text = (text[:m.start()] + section + "\n" + text[m.end():]) if m else text + "\n" + section
    _write(path, text)
    proc = _row(tree, "retired-doc-homes")
    assert proc.returncode in (1, 2), f"a column-less table read as green:\n{_out(proc)}"
