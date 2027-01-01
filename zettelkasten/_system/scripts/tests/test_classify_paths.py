"""The tick staging classifier — `scripts/scheduler/_classify_paths.py`.

A tick may stage a path only when it is labelled OWNER. Ticks write owner data,
and owner data lives only in the base (every `ownership.OWNER_DATA_PREFIXES`
entry starts with `zettelkasten/`), so the rule is (PR1-D3):

    OWNER  iff  the path is under `zettelkasten/`
                and `ownership.in_owner_space` says it is the owner's
                and its basename is not template-shaped — it neither
                contains `.template.` (`X.template.<ext>`, the strip-seed
                convention) nor ends with `.template` (`X.yaml.template`)
    ENGINE otherwise — never staged by a tick.

The hand-kept list of "safety-net" prefixes collapses into that rule, so a new
top-level directory (`dev/`, `.agents/`, `maintainer/`) is never stageable by a
tick without anyone remembering to add it.

The classifier runs inside the scheduler sandbox with a stock python (no
PyYAML), so it is exercised as a subprocess against the real manifest.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
CLASSIFIER = REPO_ROOT / "scripts" / "scheduler" / "_classify_paths.py"


def _classify(paths: list[str], *, isolated: bool = False) -> dict[str, str]:
    cmd = [sys.executable]
    if isolated:
        cmd.append("-S")   # no site-packages: the sandbox's stock python, no PyYAML
    cmd.append(str(CLASSIFIER))
    result = subprocess.run(cmd, input="\n".join(paths) + "\n", capture_output=True,
                            text=True, encoding="utf-8", cwd=str(REPO_ROOT))
    assert result.returncode == 0, result.stderr
    assert "\r" not in result.stdout
    got: dict[str, str] = {}
    for line in result.stdout.splitlines():
        label, path = line.split("\t", 1)
        got[path] = label
    return got


# Outside the base: never the owner's to stage, whatever the manifest says of it.
OUTSIDE_THE_BASE = [
    "dev/glossary.md",
    ".agents/skills/minder-mem-process/SKILL.md",
    "maintainer/MAINTAINER.md",
    "platform/canon-rework/SDD.md",
    "presentation/index.html",
    "README.md",
    # Ticks never write the migration ledgers; the updater does.
    ".engine-migrations.jsonl",
    ".engine-migrations-applied",
]


@pytest.mark.parametrize("path", OUTSIDE_THE_BASE)
def test_a_path_outside_the_base_is_never_staged_by_a_tick(path):
    assert _classify([path]) == {path: "ENGINE"}


# Inside the base and the owner's: stageable, in any alphabet.
OWNER_IN_THE_BASE = [
    "zettelkasten/_records/meetings/20261012-встреча.md",
    "zettelkasten/3_resources/people/иван-петров.md",
    "zettelkasten/_system/state/log_process.md",
    "zettelkasten/_system/roles/digest/state/notes.md",
    "zettelkasten/_system/SOUL.md",
    "zettelkasten/_system/views/INDEX.md",
    # `.templates` is not the template marker: an ordinary owner name.
    "zettelkasten/_records/observations/x.templates-notes.md",
    "zettelkasten/_records/observations/my.template-ideas.md",
    # A folder the engine has no name for — the base rule makes it the owner's.
    "zettelkasten/новая-папка/заметка.md",
]


@pytest.mark.parametrize("path", OWNER_IN_THE_BASE)
def test_an_owner_file_in_the_base_is_staged(path):
    assert _classify([path]) == {path: "OWNER"}


# Inside the base but the engine's: declared engine/template, or template-named.
ENGINE_IN_THE_BASE = [
    "zettelkasten/_system/views/INDEX.template.md",
    "zettelkasten/_system/SOUL.template.md",
    "zettelkasten/_system/state/batches/README.md",
    "zettelkasten/_system/roles/_run-frame.md",
    "zettelkasten/_system/scripts/emit_batch_manifest.py",
    "zettelkasten/_system/state/insights-config.yaml.template",
    # Template-named inside owner space: the name rule still holds the line.
    "zettelkasten/_records/meetings/agenda.template.md",
    "zettelkasten/_records/observations/draft.template.json",
]


@pytest.mark.parametrize("path", ENGINE_IN_THE_BASE)
def test_an_engine_or_template_file_in_the_base_is_never_staged(path):
    assert _classify([path]) == {path: "ENGINE"}


def _template_basenames() -> list[str]:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from lib.manifest import read_section_lite  # noqa: PLC0415
    names = sorted({Path(e.rstrip("/")).name
                    for section in ("template", "seed_skill")
                    for e in read_section_lite(REPO_ROOT / ".engine-manifest.yml", section)})
    assert any(n.endswith(".template") for n in names), "the bare-suffix form is real"
    assert any(".template." in n and not n.endswith(".md") for n in names)
    return names


def test_every_template_name_the_manifest_ships_is_engine_wherever_it_lands():
    """Written from the real `template:` names, so every shape they take is covered."""
    names = _template_basenames()
    paths = [f"zettelkasten/_records/observations/{name}" for name in names]
    assert _classify(paths) == {path: "ENGINE" for path in paths}


def test_the_rule_needs_no_pyyaml():
    """The sandbox has a stock python. Running without site-packages proves the
    classifier — and the ownership rule it now consults — reads the manifest
    with the dependency-free reader."""
    paths = ["dev/glossary.md", OWNER_IN_THE_BASE[0], ENGINE_IN_THE_BASE[2]]
    assert _classify(paths, isolated=True) == {
        "dev/glossary.md": "ENGINE",
        OWNER_IN_THE_BASE[0]: "OWNER",
        ENGINE_IN_THE_BASE[2]: "ENGINE",
    }


def test_the_hand_kept_prefix_list_is_gone():
    """The prefix list is what the rule replaces; a second answer drifts."""
    source = CLASSIFIER.read_text(encoding="utf-8")
    assert "ENGINE_PREFIXES" not in source
    assert "in_owner_space" in source


# --------------------------------------------------------------------------- #
# A renamed base — the rule reads the RESOLVED base directory, not a constant
# --------------------------------------------------------------------------- #
#
# The tick scripts find the base as the single top-level directory holding
# `_system/scripts/roles_run.py` (bash `*/`, so hidden directories are not
# candidates); none or more than one → `zettelkasten`. The classifier resolves
# it the same way (`lib.ownership.base_dir_name`) and evaluates ownership in
# canonical form — the base prefix replaced by `zettelkasten/`.

SCHEDULER = REPO_ROOT / "scripts" / "scheduler"
CYRILLIC_BASE = "база"          # база
MEETING = "_records/meetings/20261012-встреча.md"


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    import os  # noqa: PLC0415
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", env=env, check=True)


def _put(root: Path, rel: str, text: str = "x\n") -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _sandbox(tmp: Path, candidates: list[str], plain_dirs: list[str] = ()) -> Path:
    """A repository shaped like a clone whose base may be renamed.

    `candidates` get the runner that marks a base; `plain_dirs` get a `_system/`
    without it, which must not count.
    """
    import shutil  # noqa: PLC0415
    work = tmp / "work"
    (work / "scripts" / "scheduler").mkdir(parents=True)
    for name in ("stage.sh", "_classify_paths.py", "_resolve_conflicts.py"):
        shutil.copy(SCHEDULER / name, work / "scripts" / "scheduler" / name)
    shutil.copytree(REPO_ROOT / "scripts" / "lib", work / "scripts" / "lib",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(REPO_ROOT / ".engine-manifest.yml", work / ".engine-manifest.yml")
    for base in candidates:
        _put(work, f"{base}/_system/scripts/roles_run.py")
    for plain in plain_dirs:
        _put(work, f"{plain}/_system/README.md")
    _put(work, ".gitignore", ".scheduler-state/\n__pycache__/\n")
    _git(work, "init", "-q", "-b", "main")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "initial")
    return work


def _classify_in(work: Path, paths: list[str]) -> dict[str, str]:
    result = subprocess.run(
        [sys.executable, str(work / "scripts" / "scheduler" / "_classify_paths.py")],
        input="\n".join(paths) + "\n", capture_output=True, text=True, encoding="utf-8",
        cwd=str(work))
    assert result.returncode == 0, result.stderr
    return dict(reversed(line.split("\t", 1)) for line in result.stdout.splitlines())


@pytest.mark.parametrize("base", [CYRILLIC_BASE, "mybase"])
def test_a_renamed_base_is_the_one_a_tick_stages(tmp_path, base):
    work = _sandbox(tmp_path, [base])
    owner_record = f"{base}/{MEETING}"
    clarifications = f"{base}/_system/state/CLARIFICATIONS.md"
    engine_script = f"{base}/_system/scripts/new_tool.py"
    template = f"{base}/_system/views/INDEX.template.md"
    not_the_base = "zettelkasten/_records/x.md"
    assert _classify_in(work, [owner_record, clarifications, engine_script, template,
                               not_the_base]) == {
        owner_record: "OWNER",
        clarifications: "OWNER",
        engine_script: "ENGINE",
        template: "ENGINE",
        not_the_base: "ENGINE",
    }


def _engine_only(work: Path, paths: list[str]) -> list[str]:
    result = subprocess.run(
        [sys.executable, str(work / "scripts/scheduler/_classify_paths.py"), "--engine"],
        input="\n".join(paths) + "\n", capture_output=True, text=True, encoding="utf-8", cwd=str(work))
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


@pytest.mark.parametrize("base", ["zettelkasten", CYRILLIC_BASE, "mybase"])
def test_the_engine_files_of_a_renamed_base_are_known_by_the_name_they_were_given(tmp_path, base):
    """`/minder:mem:save` keeps them out of a commit of notes."""
    work = _sandbox(tmp_path, [base])
    engine = [f"{base}/_system/scripts/_common.py", f"{base}/_system/docs/SYSTEM_CONFIG.md", "scripts/lib/locks.py"]
    owners = [f"{base}/{MEETING}", f"{base}/_system/state/CLARIFICATIONS.md", "notes.txt"]
    assert _engine_only(work, [*owners, *engine]) == engine


# (layout description, candidates with the runner, plain `_system/` dirs, expected base)
LAYOUTS = [
    ("no candidate", [], ["notes"], "zettelkasten"),
    ("two candidates", ["mybase", CYRILLIC_BASE], [], "zettelkasten"),
    ("one candidate beside a plain _system dir", ["mybase"], ["notes"], "mybase"),
    ("a hidden directory is not a candidate", ["mybase", ".shadow"], [], "mybase"),
]


@pytest.mark.parametrize("layout, candidates, plain, expected", LAYOUTS,
                         ids=[row[0] for row in LAYOUTS])
def test_the_classifier_resolves_the_base_as_stage_sh_does(tmp_path, layout, candidates,
                                                           plain, expected):
    work = _sandbox(tmp_path, candidates, plain)
    others = sorted({"zettelkasten", "mybase", CYRILLIC_BASE} - {expected})
    paths = [f"{expected}/_records/r.md"] + [f"{other}/_records/r.md" for other in others]
    got = _classify_in(work, paths)
    assert got[f"{expected}/_records/r.md"] == "OWNER"
    for other in others:
        assert got[f"{other}/_records/r.md"] == "ENGINE", other


@pytest.mark.parametrize("layout, candidates, plain, expected", LAYOUTS,
                         ids=[row[0] for row in LAYOUTS])
def test_the_python_resolution_agrees_with_stage_sh(tmp_path, layout, candidates, plain,
                                                    expected):
    """One resolution, two languages: pinned equal on every layout.

    stage.sh shows which base it resolved by where it files the engine-drift
    note; the classifier must then call that note the owner's, or stage.sh's
    own re-classification of the index aborts the staging.
    """
    work = _sandbox(tmp_path, candidates, plain)
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from lib import ownership  # noqa: PLC0415
    assert ownership.base_dir_name(work) == expected

    _put(work, "scripts/drift.py")                       # engine drift outside the base
    _put(work, f"{expected}/_records/r.md")              # an owner write in the base
    result = subprocess.run(["bash", "scripts/scheduler/stage.sh"], cwd=str(work),
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    staged = set(_git(work, "-c", "core.quotepath=false", "diff", "--cached",
                      "--name-only").stdout.split("\n")) - {""}
    assert staged == {f"{expected}/_records/r.md",
                      f"{expected}/_system/state/CLARIFICATIONS.md"}


def test_a_renamed_base_stages_end_to_end(tmp_path):
    """The whole tick step on a Cyrillic base: owner data in, everything else out."""
    work = _sandbox(tmp_path, [CYRILLIC_BASE])
    _put(work, f"{CYRILLIC_BASE}/{MEETING}")
    _put(work, f"{CYRILLIC_BASE}/_system/scripts/new_tool.py")
    _put(work, "zettelkasten/_records/x.md")
    result = subprocess.run(["bash", "scripts/scheduler/stage.sh"], cwd=str(work),
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    staged = set(_git(work, "-c", "core.quotepath=false", "diff", "--cached",
                      "--name-only").stdout.split("\n")) - {""}
    clar = f"{CYRILLIC_BASE}/_system/state/CLARIFICATIONS.md"
    assert staged == {f"{CYRILLIC_BASE}/{MEETING}", clar}
    note = (work / clar).read_text(encoding="utf-8")
    assert f"{CYRILLIC_BASE}/_system/scripts/new_tool.py" in note
    assert "zettelkasten/_records/x.md" in note


@pytest.mark.parametrize("candidates, expected", [
    (["mybase", CYRILLIC_BASE], "zettelkasten"),
    ([CYRILLIC_BASE], CYRILLIC_BASE),
], ids=["two candidates", "one renamed base"])
def test_tick_telemetry_files_into_the_same_base(tmp_path, candidates, expected):
    """`record_tick_telemetry.py` resolves the base through the one home too."""
    repo = tmp_path / "repo"
    for base in candidates:
        _put(repo, f"{base}/_system/scripts/roles_run.py")
    result = subprocess.run(
        [sys.executable, str(SCHEDULER / "record_tick_telemetry.py"), "process",
         "--base", str(repo), "--session-id", ""],
        capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    written = sorted(p.relative_to(repo).as_posix()
                     for p in repo.rglob("tick-telemetry.jsonl"))
    assert written == [f"{expected}/_system/state/tick-telemetry.jsonl"]


@pytest.mark.skipif(sys.platform == "win32", reason="chmod 000 has no effect on Windows")
@pytest.mark.parametrize("candidates, expected", [
    (["mybase"], "mybase"),
    ([], "zettelkasten"),
], ids=["renamed base beside an unreadable dir", "only the unreadable dir"])
def test_an_unreadable_top_level_directory_is_not_a_candidate(tmp_path, candidates, expected):
    """stage.sh's `[ -f "$d/_system/scripts/roles_run.py" ]` is simply false for a
    directory it cannot read, so resolution continues; the Python side must not raise."""
    import os  # noqa: PLC0415
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root reads a chmod 000 directory")
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from lib import ownership  # noqa: PLC0415
    repo = tmp_path / "repo"
    for base in candidates:
        _put(repo, f"{base}/_system/scripts/roles_run.py")
    _put(repo, "locked/_system/scripts/roles_run.py")
    locked = repo / "locked"
    locked.chmod(0)
    try:
        assert ownership.base_dir_name(repo) == expected
    finally:
        locked.chmod(0o755)


# --------------------------------------------------------------------------- #
# review-fix round G (opus 8): the engine-drift note is not repeated
# --------------------------------------------------------------------------- #
#
# Every path outside the base is ENGINE to a tick, so a dirty root-level file
# (an interrupted update's leftover) is skipped by every tick. stage.sh appends
# its `scheduler-stage: engine drift skipped from auto-commit: <paths>` line
# only when CLARIFICATIONS.md holds no line whose text after `- <timestamp> ` is
# identical. A resolved line — resolve-clarifications removes it into the
# archive — no longer counts; a different set of paths is a new line.

DRIFT_MARK = "scheduler-stage: engine drift skipped from auto-commit:"


def _stage(work: Path) -> None:
    result = subprocess.run(["bash", "scripts/scheduler/stage.sh"], cwd=str(work),
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr


def _drift_lines(work: Path) -> list[str]:
    clar = work / "zettelkasten" / "_system" / "state" / "CLARIFICATIONS.md"
    if not clar.is_file():
        return []
    return [ln for ln in clar.read_text(encoding="utf-8").splitlines() if DRIFT_MARK in ln]


def _tick_commit(work: Path) -> None:
    """What finalize-tick.sh does with the staged note: commit it."""
    _git(work, "commit", "-qm", "tick")


def test_the_same_drift_is_noted_once_across_ticks(tmp_path):
    work = _sandbox(tmp_path, ["zettelkasten"])
    _put(work, ".engine-migrations.jsonl", '{"name": "interrupted"}\n')
    _stage(work)
    _tick_commit(work)
    assert len(_drift_lines(work)) == 1
    _stage(work)
    lines = _drift_lines(work)
    assert len(lines) == 1, lines
    assert ".engine-migrations.jsonl" in lines[0]


def test_the_same_drift_is_noted_once_within_a_tick(tmp_path):
    """stage.sh is called more than once per tick."""
    work = _sandbox(tmp_path, ["zettelkasten"])
    _put(work, ".engine-migrations.jsonl", '{"name": "interrupted"}\n')
    _stage(work)
    _stage(work)
    assert len(_drift_lines(work)) == 1, _drift_lines(work)


def test_a_different_drift_is_a_new_line(tmp_path):
    """SIBLING: another path set is new information."""
    work = _sandbox(tmp_path, ["zettelkasten"])
    _put(work, ".engine-migrations.jsonl", '{"name": "interrupted"}\n')
    _stage(work)
    _tick_commit(work)
    _put(work, "scripts/drift.py")
    _stage(work)
    lines = _drift_lines(work)
    assert len(lines) == 2, lines
    assert "scripts/drift.py" in lines[1]


def test_a_resolved_note_is_written_again_while_the_drift_persists(tmp_path):
    """SIBLING: once the owner resolved the line (it left CLARIFICATIONS.md),
    drift that is still there is reported again."""
    work = _sandbox(tmp_path, ["zettelkasten"])
    _put(work, ".engine-migrations.jsonl", '{"name": "interrupted"}\n')
    _stage(work)
    _tick_commit(work)
    clar = work / "zettelkasten" / "_system" / "state" / "CLARIFICATIONS.md"
    kept = [ln for ln in clar.read_text(encoding="utf-8").splitlines(keepends=True)
            if DRIFT_MARK not in ln]
    clar.write_text("".join(kept), encoding="utf-8")
    _git(work, "add", "--", str(clar.relative_to(work)))
    _git(work, "commit", "-qm", "owner resolved the note")
    _stage(work)
    assert len(_drift_lines(work)) == 1, _drift_lines(work)


# --------------------------------------------------------------------------- #
# Owner space outside the base — never staged, never reported as drift
# --------------------------------------------------------------------------- #
#
# `ownership.OWNER_SPACE_OUTSIDE_BASE` (`upstream-notes/`) is the owner's, but
# it lies outside the base, where a tick never stages. The classifier gives it
# a label of its own — neither OWNER (a tick would commit it) nor ENGINE (a tick
# would file the user's own note into CLARIFICATIONS.md as engine drift, again
# each time the owner resolved the line). stage.sh leaves it alone entirely.
# The label's name is the implementer's; these tests ask only what it is not
# and what stage.sh does with it.

def _outside_owner_paths() -> list[str]:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from lib import ownership  # noqa: PLC0415

    prefixes = list(getattr(ownership, "OWNER_SPACE_OUTSIDE_BASE", ()))
    assert prefixes, "ownership.OWNER_SPACE_OUTSIDE_BASE declares nothing"
    return [f"{prefix}2026-10-22-help-header.md" for prefix in prefixes] + \
           [f"{prefix}archive/2026-09-01-older-note.md" for prefix in prefixes]


def test_owner_space_outside_the_base_is_neither_engine_nor_owner():
    paths = _outside_owner_paths()
    got = _classify(paths)
    wrong = {p: label for p, label in got.items() if label in ("ENGINE", "OWNER")}
    assert set(got) == set(paths), got
    assert not wrong, f"owner space outside the base labelled as engine or stageable: {wrong}"


def test_an_engine_path_outside_the_base_is_still_engine():
    """SIBLING: the new label is not a blanket for everything outside the base."""
    assert _classify(["scripts/drift.py", "dev/glossary.md"]) == {
        "scripts/drift.py": "ENGINE", "dev/glossary.md": "ENGINE"}


def _staged(work: Path) -> list[str]:
    return [p for p in _git(work, "diff", "--cached", "--name-only").stdout.splitlines() if p]


def test_a_tick_neither_stages_nor_reports_a_contribution_note(tmp_path):
    work = _sandbox(tmp_path, ["zettelkasten"])
    for rel in _outside_owner_paths():
        _put(work, rel, "# A contribution note\n")
    _stage(work)
    assert _drift_lines(work) == [], _drift_lines(work)
    assert not [p for p in _staged(work) if not p.startswith("zettelkasten/")], _staged(work)
    clar = work / "zettelkasten" / "_system" / "state" / "CLARIFICATIONS.md"
    assert not clar.exists(), clar.read_text(encoding="utf-8")


def test_engine_drift_beside_a_note_is_reported_without_the_note(tmp_path):
    """SIBLING: real engine drift outside the base is still noted, and the note
    sitting beside it is neither named in that line nor staged."""
    work = _sandbox(tmp_path, ["zettelkasten"])
    notes = _outside_owner_paths()
    for rel in notes:
        _put(work, rel, "# A contribution note\n")
    _put(work, "scripts/drift.py")
    _stage(work)
    lines = _drift_lines(work)
    assert len(lines) == 1 and "scripts/drift.py" in lines[0], lines
    assert not [n for n in notes if n in lines[0]], lines
    assert not [p for p in _staged(work) if p in notes or p == "scripts/drift.py"], _staged(work)
