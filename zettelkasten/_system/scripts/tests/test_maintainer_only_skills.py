"""Maintainer-only skills never ship (PRE-FLIGHT PR 2, PR2-D16, PR2-D12; SDD §5.6, §5.10).

Failure it prevents. A skill the maintainer keeps for himself (the review skill)
is discovered through a `.claude/skills/<name>` link exactly like an engine
skill. Release dereferences every entry under `.claude/skills/` into real
files, so before the filter a link into `maintainer/skills/` would ship as a
real directory OUTSIDE `maintainer/` — where the "nothing under maintainer/"
refusal never looks — and land in every user's clone.

What is pinned here:

- **The release filter** (PR2-D16). `release_engine` dereferences a
  `.claude/skills/` entry only when its link target lies under the shared
  skills-source constant `lib.manifest.SKILLS_SOURCE_REL`; any other entry —
  one into `maintainer/skills/`, one anywhere else — is skipped and listed
  (named in the release's output). An engine entry still ships as real files
  (PR 1 behaviour unchanged), and the filter never drops every skill (F37:
  `check_seed_contract` already assembles a release in PRs 2–3). The filter
  reads the constant when it runs — PR 4 moves the source, and a filter keyed
  on a spelled-out path would then drop every skill.
- **The assembled-phase gate** `maintainer-only-not-shipped` (kind
  `elsewhere`, `release_phase: assembled`): green on a clean assembled tree,
  red when the tree holds a maintainer skill's discovery directory or any path
  under `maintainer/`; release's assembled phase runs it, `verify` never does.
- **The real release** of this repository holds exactly the source's skills
  (today the 20 engine skills) and no maintainer skill.
- **Composition** (`check_composition.py`, SDD §5.9 row "maintainer-only skills
  as their own class", PR2-D12): with the review skill's discovery entry in
  place `skills-discovery` stays green (the entry is not an engine skill with a
  missing source), and `skills-maintainer-class` is green; it is red on a
  discovery entry linking anywhere else, on a maintainer skill with no
  discovery entry, and on a maintainer skill whose name equals an engine
  skill's.

Resolutions where the plan is silent (findings for the orchestrator):

- "Skipped and listed" is pinned as: absent from the assembled tree, and the
  entry's name appears in the release's stdout + stderr. The exact wording and
  stream are the implementer's. A release whose only skipped entry is a
  maintainer one exits 0; the exit code for a stray entry (neither engine nor
  maintainer) is not pinned.
- The gate's red fixture names the maintainer skill `minder-mem-review`, so an
  adapter that reads the maintainer skill names from the authoring tree's
  `maintainer/skills/` and one that flags any discovery directory with no
  shipped source both go red on it.
- The real-build test asserts the assembled skill set equals the source set
  (non-empty), not a literal count: 20 is today's source, and a count would
  break on the next added skill while the equality keeps F37's guarantee.

Tests that need the authoring tree (composition, the real build, the gate's red
fixture) skip in a released clone.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS))

import _registry_rows as RR  # noqa: E402

REPO_ROOT = RR.REPO_ROOT
SCRIPTS = RR.SCRIPTS

ROW_ID = "maintainer-only-not-shipped"
DISCOVERY = ".claude/skills"
AGENTS = ".agents/skills"
REVIEW = "minder-mem-review"
REVIEW_NAME = "minder:mem:review"
MAINTAINER_SKILLS = "maintainer/skills"


def _authoring() -> bool:
    from lib.manifest import is_authoring_tree, load_manifest

    return is_authoring_tree(REPO_ROOT, load_manifest(REPO_ROOT))


needs_authoring = pytest.mark.skipif(
    not _authoring(),
    reason="released clone: maintainer-only skills exist only in the authoring tree")


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def _skill_md(name: str) -> str:
    return f"---\nname: {name}\ndescription: fixture skill {name}\n---\n\n# {name}\n"


def _link(root: Path, rel: str, target: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, path)


def _skills_source() -> str:
    from lib import manifest

    return manifest.SKILLS_SOURCE_REL


# --------------------------------------------------------------------------- #
# The release filter — a fixture source released through release_engine.main
# --------------------------------------------------------------------------- #

def _source_tree(root: Path, source_rel: str, *, extra_engine: tuple[str, ...] = ()) -> Path:
    """A minimal authoring source: one engine skill, the review skill, discovery links."""
    engine = [f"{DISCOVERY}/", f"{source_rel}/", *extra_engine]
    manifest = "engine:\n" + "".join(f"  - {e}\n" for e in engine) + \
        "exclude:\n  - maintainer/\n"
    _write(root, ".engine-manifest.yml", manifest)
    _write(root, f"{source_rel}/minder-mem-alpha/SKILL.md", _skill_md("minder:mem:alpha"))
    _write(root, f"{source_rel}/minder-mem-alpha/helper.py", "print('alpha')\n")
    _link(root, f"{DISCOVERY}/minder-mem-alpha", f"../../{source_rel}/minder-mem-alpha")
    _write(root, f"{MAINTAINER_SKILLS}/{REVIEW}/SKILL.md", _skill_md(REVIEW_NAME))
    _write(root, f"{MAINTAINER_SKILLS}/{REVIEW}/log.py", "print('log')\n")
    _link(root, f"{DISCOVERY}/{REVIEW}", f"../../{MAINTAINER_SKILLS}/{REVIEW}")
    return root


def _release_fixture(monkeypatch, capsys, source: Path, target: Path) -> tuple[int, str]:
    import release_engine

    monkeypatch.setattr(release_engine, "repo_root", lambda: source)
    monkeypatch.setattr(sys, "argv",
                        ["release_engine.py", "--target", str(target), "--skip-gates"])
    try:
        code = release_engine.main()
    except SystemExit as exc:
        code = exc.code
    captured = capsys.readouterr()
    return (0 if code is None else code), captured.out + captured.err


def test_release_ships_an_engine_skill_as_real_files(monkeypatch, capsys, tmp_path) -> None:
    source = _source_tree(tmp_path / "src", _skills_source())
    target = tmp_path / "skeleton"
    code, output = _release_fixture(monkeypatch, capsys, source, target)
    assert code == 0, output
    shipped = target / DISCOVERY / "minder-mem-alpha"
    assert shipped.is_dir() and not shipped.is_symlink(), output
    assert (shipped / "SKILL.md").read_text(encoding="utf-8") == _skill_md("minder:mem:alpha")
    assert (shipped / "helper.py").is_file() and not (shipped / "helper.py").is_symlink()


def test_release_skips_and_lists_a_maintainer_discovery_entry(monkeypatch, capsys,
                                                              tmp_path) -> None:
    source = _source_tree(tmp_path / "src", _skills_source())
    target = tmp_path / "skeleton"
    code, output = _release_fixture(monkeypatch, capsys, source, target)
    assert code == 0, output
    leaked = target / DISCOVERY / REVIEW
    assert not os.path.lexists(leaked), \
        f"the maintainer skill shipped as {DISCOVERY}/{REVIEW}:\n{output}"
    assert not any(p.name == "log.py" for p in target.rglob("log.py")), output
    assert REVIEW in output, f"the skipped entry is not listed:\n{output}"
    # F37: the filter did not drop the engine skill along with it.
    assert (target / DISCOVERY / "minder-mem-alpha" / "SKILL.md").is_file(), output


def test_release_skips_and_lists_an_entry_linking_anywhere_else(monkeypatch, capsys,
                                                                tmp_path) -> None:
    source = _source_tree(tmp_path / "src", _skills_source(), extra_engine=("tools/",))
    _write(source, "tools/stray-skill/SKILL.md", _skill_md("minder:mem:stray"))
    _link(source, f"{DISCOVERY}/stray-skill", "../../tools/stray-skill")
    target = tmp_path / "skeleton"
    _, output = _release_fixture(monkeypatch, capsys, source, target)
    assert not os.path.lexists(target / DISCOVERY / "stray-skill"), output
    assert "stray-skill" in output, f"the skipped entry is not listed:\n{output}"


def test_release_filter_is_keyed_on_the_shared_constant(monkeypatch, capsys, tmp_path) -> None:
    """PR 4 moves the skills source; the filter follows the constant, not a spelled path."""
    import release_engine
    from lib import manifest

    moved = "integrations/skills"
    monkeypatch.setattr(manifest, "SKILLS_SOURCE_REL", moved)
    monkeypatch.setattr(release_engine, "SKILLS_SOURCE_REL", moved, raising=False)
    old = "integrations/claude-code/skills"
    source = _source_tree(tmp_path / "src", moved, extra_engine=(f"{old}/",))
    _write(source, f"{old}/minder-mem-beta/SKILL.md", _skill_md("minder:mem:beta"))
    _link(source, f"{DISCOVERY}/minder-mem-beta", f"../../{old}/minder-mem-beta")
    target = tmp_path / "skeleton"
    code, output = _release_fixture(monkeypatch, capsys, source, target)
    assert code == 0, output
    assert (target / DISCOVERY / "minder-mem-alpha" / "SKILL.md").is_file(), output
    assert not os.path.lexists(target / DISCOVERY / "minder-mem-beta"), output


def test_release_engine_spells_no_skills_source_path() -> None:
    """One home for the source path: `lib.manifest.SKILLS_SOURCE_REL` (string literals only)."""
    tree = ast.parse((SCRIPTS / "release_engine.py").read_text(encoding="utf-8"))
    spelled = [node.value for node in ast.walk(tree)
               if isinstance(node, ast.Constant) and isinstance(node.value, str)
               and "claude-code/skills" in node.value]
    assert spelled == [], f"release_engine.py spells the skills source itself: {spelled}"


# --------------------------------------------------------------------------- #
# `.agents/skills`: one link in the source, the same real files in a release
# --------------------------------------------------------------------------- #

def _agents_source(root: Path) -> Path:
    source = _source_tree(root, _skills_source(), extra_engine=(f"{AGENTS}/",))
    _link(source, AGENTS, "../.claude/skills")
    return source


def _files(top: Path) -> dict:
    return {p.relative_to(top).as_posix(): p.read_bytes() for p in top.rglob("*") if p.is_file()}


@pytest.mark.parametrize("listed_by_git", [True, False])
def test_agents_skills_ship_as_the_real_files_of_the_discovery_folder(
        monkeypatch, capsys, tmp_path, listed_by_git) -> None:
    source, target = _agents_source(tmp_path / "src"), tmp_path / "skeleton"
    if listed_by_git:
        _git(source, "init", "-q")
        _commit(source)
    code, output = _release_fixture(monkeypatch, capsys, source, target)
    assert code == 0, output
    assert set(_files(target / AGENTS)) == {"minder-mem-alpha/SKILL.md",
                                            "minder-mem-alpha/helper.py"}, output
    assert _files(target / AGENTS) == _files(target / DISCOVERY)
    assert [p for p in target.rglob("*") if p.is_symlink()] == []
    assert not os.path.lexists(target / AGENTS / REVIEW), output


def _nothing(place: Path) -> None:
    """The name stays empty."""


def _elsewhere(place: Path) -> None:
    place.symlink_to("../maintainer/skills")


def _text(place: Path) -> None:
    place.write_text("../.claude/skills", encoding="utf-8")


def _folder(place: Path) -> None:
    _write(place, "minder-mem-alpha/SKILL.md", "an older text\n")


@pytest.mark.parametrize("plant", [_nothing, _elsewhere, _text, _folder])
def test_a_source_without_the_link_is_not_released(monkeypatch, capsys, tmp_path, plant) -> None:
    source, target = _agents_source(tmp_path / "src"), tmp_path / "skeleton"
    (source / AGENTS).unlink()
    plant(source / AGENTS)
    code, output = _release_fixture(monkeypatch, capsys, source, target)
    assert code == 2, output
    assert AGENTS in output and not target.exists(), output


def test_a_checkout_that_wrote_the_link_as_text_is_refused_with_the_setting(
        monkeypatch, capsys, tmp_path) -> None:
    source = _agents_source(tmp_path / "src")
    _git(source, "init", "-q")
    _commit(source)
    _git(source, "config", "core.symlinks", "false")
    (source / AGENTS).unlink()
    _text(source / AGENTS)
    code, output = _release_fixture(monkeypatch, capsys, source, tmp_path / "skeleton")
    assert code == 2, output
    assert AGENTS in output and "core.symlinks" in output, output


def test_a_manifest_that_does_not_name_the_folder_ships_none(monkeypatch, capsys,
                                                             tmp_path) -> None:
    source, target = _source_tree(tmp_path / "src", _skills_source()), tmp_path / "skeleton"
    code, output = _release_fixture(monkeypatch, capsys, source, target)
    assert code == 0, output
    assert not (target / ".agents").exists()


# --------------------------------------------------------------------------- #
# The assembled-phase gate `maintainer-only-not-shipped`
# --------------------------------------------------------------------------- #

def _row():
    rows = {r.id: r for r in RR.invariants().INVARIANTS}
    row = rows.get(ROW_ID)
    assert row is not None, f"no registry row `{ROW_ID}` (PR2-D16)"
    return row


def _assembled_tree(root: Path) -> Path:
    """A released-shaped tree: real discovery directories, no maintainer path."""
    source_rel = _skills_source()
    _write(root, ".engine-manifest.yml",
           f"engine:\n  - {DISCOVERY}/\n  - {source_rel}/\nexclude:\n  - maintainer/\n")
    for rel in (f"{source_rel}/minder-mem-alpha/SKILL.md",
                f"{DISCOVERY}/minder-mem-alpha/SKILL.md"):
        _write(root, rel, _skill_md("minder:mem:alpha"))
    return root


def test_gate_row_is_a_release_only_assembled_row() -> None:
    row = _row()
    assert getattr(row, "kind", None) == "elsewhere", "the gate runs in release only"
    assert row.release_phase == "assembled"
    assert callable(row.run), "release's assembled phase needs the row's adapter"
    assert (getattr(row, "red_test", None) or "").strip(), "the row names its red test"


def test_release_assembled_phase_runs_the_gate() -> None:
    import release_engine

    ids = [r.id for r in release_engine._phase_rows(release_engine.ASSEMBLED)]
    assert ROW_ID in ids, ids


def test_verify_never_runs_the_gate(capsys, monkeypatch, tmp_path) -> None:
    import verify

    calls: list = []
    gate = RR._derive(_row(), {
        "run": lambda root, *a, **k: calls.append(root) or RR.result(RR.RED, "planted")})
    RR.install(monkeypatch, [RR.invariant("alpha", RR.GREEN), gate])
    root = _assembled_tree(tmp_path / "tree")
    try:
        code = verify.main(["--root", str(root)])
    except SystemExit as exc:
        code = exc.code
    out = capsys.readouterr()
    assert calls == [], out.out + out.err
    assert (code or 0) == 0, out.out + out.err


def test_gate_green_on_a_clean_assembled_tree(tmp_path) -> None:
    result = RR.invariants().call(_row(), _assembled_tree(tmp_path / "tree"))
    assert RR.status_of(result) == RR.GREEN, result


@needs_authoring
def test_gate_red_on_a_maintainer_skill_in_the_assembled_tree(tmp_path) -> None:
    root = _assembled_tree(tmp_path / "tree")
    _write(root, f"{DISCOVERY}/{REVIEW}/SKILL.md", _skill_md(REVIEW_NAME))
    result = RR.invariants().call(_row(), root)
    assert RR.status_of(result) == RR.RED, result
    assert REVIEW in (result.reason or "") + (result.details or ""), result


@needs_authoring
def test_gate_red_on_a_maintainer_skill_in_agents_skills(tmp_path) -> None:
    root = _assembled_tree(tmp_path / "tree")
    _write(root, f"{AGENTS}/minder-mem-alpha/SKILL.md", _skill_md("minder:mem:alpha"))
    assert RR.status_of(RR.invariants().call(_row(), root)) == RR.GREEN
    _write(root, f"{AGENTS}/{REVIEW}/SKILL.md", _skill_md(REVIEW_NAME))
    result = RR.invariants().call(_row(), root)
    assert RR.status_of(result) == RR.RED, result
    assert f"{AGENTS}/{REVIEW}" in (result.reason or "") + (result.details or ""), result


def test_gate_red_on_a_path_under_maintainer(tmp_path) -> None:
    root = _assembled_tree(tmp_path / "tree")
    _write(root, "maintainer/lessons.md", "# parked\n")
    result = RR.invariants().call(_row(), root)
    assert RR.status_of(result) == RR.RED, result
    assert "maintainer/lessons.md" in (result.reason or "") + (result.details or ""), result


# --------------------------------------------------------------------------- #
# The real release of this repository (AC16)
# --------------------------------------------------------------------------- #

@needs_authoring
def test_real_release_ships_exactly_the_source_skills_and_no_maintainer_skill(
        monkeypatch, capsys, tmp_path) -> None:
    import release_engine

    source_rel = _skills_source()
    expected = sorted(p.name for p in (REPO_ROOT / source_rel).iterdir()
                      if p.is_dir() and (p / "SKILL.md").is_file())
    assert expected, f"{source_rel}/ holds no skill"
    maintainer = sorted(p.name for p in (REPO_ROOT / MAINTAINER_SKILLS).iterdir()
                        if p.is_dir()) if (REPO_ROOT / MAINTAINER_SKILLS).is_dir() else []
    target = tmp_path / "skeleton"
    monkeypatch.setattr(sys, "argv",
                        ["release_engine.py", "--target", str(target), "--skip-gates"])
    try:
        code = release_engine.main()
    except SystemExit as exc:
        code = exc.code
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert (code or 0) == 0, output[-4000:]
    shipped = sorted(p.name for p in (target / DISCOVERY).iterdir())
    assert shipped == expected, (shipped, expected)
    for name in maintainer:
        assert not os.path.lexists(target / DISCOVERY / name), name
    assert not (target / "maintainer").exists()
    for name in shipped:
        entry = target / DISCOVERY / name
        assert entry.is_dir() and not entry.is_symlink(), name
    assert not (target / AGENTS).is_symlink()
    assert _files(target / AGENTS) == _files(target / DISCOVERY)


@needs_authoring
def test_real_tree_has_the_review_skill_discovery_entry() -> None:
    entry = REPO_ROOT / DISCOVERY / REVIEW
    assert entry.is_symlink(), f"{DISCOVERY}/{REVIEW} is not a link (PR2-D15)"
    assert os.readlink(entry).replace("\\", "/") == f"../../{MAINTAINER_SKILLS}/{REVIEW}"
    text = (entry / "SKILL.md").read_text(encoding="utf-8")
    assert f"name: {REVIEW_NAME}" in text.split("---")[1], text[:300]


# --------------------------------------------------------------------------- #
# Composition: maintainer-only skills are their own class (check_composition)
# --------------------------------------------------------------------------- #

# The composition fixtures copy the real tracked tree once per module (G4's
# discipline: index set, scrubbed environment, a commit per plant); reused, not restated.
from test_check_composition import _git, _run, pristine, tree  # noqa: E402,F401


def _plant_review_skill(root: Path) -> None:
    skill = root / MAINTAINER_SKILLS / REVIEW / "SKILL.md"
    if not skill.is_file():
        _write(root, f"{MAINTAINER_SKILLS}/{REVIEW}/SKILL.md", _skill_md(REVIEW_NAME))
    if not os.path.lexists(root / DISCOVERY / REVIEW):
        _link(root, f"{DISCOVERY}/{REVIEW}", f"../../{MAINTAINER_SKILLS}/{REVIEW}")


def _commit(root: Path) -> None:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--allow-empty", "-m", "plant")


def _out(result: subprocess.CompletedProcess) -> str:
    return result.stdout + result.stderr


@needs_authoring
def test_skills_discovery_accepts_a_maintainer_discovery_entry(tree) -> None:
    _plant_review_skill(tree)
    _commit(tree)
    result = _run(tree, "--only", "skills-discovery")
    assert result.returncode == 0, _out(result)


@needs_authoring
def test_skills_maintainer_class_green_with_the_review_skill(tree) -> None:
    _plant_review_skill(tree)
    _commit(tree)
    result = _run(tree, "--only", "skills-maintainer-class")
    assert result.returncode == 0, _out(result)


@needs_authoring
def test_skills_maintainer_class_red_on_an_entry_linking_anywhere_else(tree) -> None:
    _plant_review_skill(tree)
    _write(tree, "tools/stray-skill/SKILL.md", _skill_md("minder:mem:stray"))
    _link(tree, f"{DISCOVERY}/stray-skill", "../../tools/stray-skill")
    _commit(tree)
    result = _run(tree, "--only", "skills-maintainer-class")
    assert result.returncode == 1, _out(result)
    assert "stray-skill" in _out(result)


@needs_authoring
def test_skills_maintainer_class_red_on_a_maintainer_skill_without_discovery(tree) -> None:
    _plant_review_skill(tree)
    _write(tree, f"{MAINTAINER_SKILLS}/minder-mem-orphan/SKILL.md",
           _skill_md("minder:mem:orphan"))
    _commit(tree)
    result = _run(tree, "--only", "skills-maintainer-class")
    assert result.returncode == 1, _out(result)
    assert "minder-mem-orphan" in _out(result)


@needs_authoring
def test_skills_maintainer_class_red_on_a_name_shared_with_an_engine_skill(tree) -> None:
    _plant_review_skill(tree)
    _write(tree, f"{MAINTAINER_SKILLS}/save-twin/SKILL.md", _skill_md("minder:mem:save"))
    _link(tree, f"{DISCOVERY}/save-twin", f"../../{MAINTAINER_SKILLS}/save-twin")
    _commit(tree)
    result = _run(tree, "--only", "skills-maintainer-class")
    assert result.returncode == 1, _out(result)
    assert "minder:mem:save" in _out(result)



@needs_authoring
def test_skills_maintainer_class_red_on_a_half_made_maintainer_skill(tree) -> None:
    """[PR2-review addendum H] A directory under `maintainer/skills/` with no
    `SKILL.md` is a half-made skill: red, named — not skipped as if absent. The
    sibling (a complete skill with its discovery entry is green) is
    `test_skills_maintainer_class_green_with_the_review_skill`."""
    _plant_review_skill(tree)
    _write(tree, f"{MAINTAINER_SKILLS}/minder-mem-half/notes.md", "# A skill not yet written\n")
    _commit(tree)
    result = _run(tree, "--only", "skills-maintainer-class")
    assert result.returncode == 1, _out(result)
    assert "minder-mem-half" in _out(result)
