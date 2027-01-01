"""Every existing gate tells "red" from "could not run" by its exit code alone (PRE-FLIGHT AC21).

A gate that exits `1` both for a violation and for "I could not look" makes
`verify` unable to honour its contract: a shallow checkout would read as a
defect, and — worse — a gate that silently skips what it cannot read would read
as clean. The protocol (PR1-D1): `0` green, `1` red (a real violation), `2`
could not run, with the reason on stderr (a reason, not a traceback). An
authoring-scope gate invoked directly on a released tree exits `2` (PR1-D2);
a `both`-scope gate runs there normally.

Each gate runs as the maintainer runs it — `python3 scripts/<gate>.py` inside a
small fixture tree whose `scripts/` holds a copy of the tooling — so the test
reads the gate's real exit code, not one function's signature. The shapes:

| Gate | green | red | could not run (`2`) |
|---|---|---|---|
| retirements | clean history | an undeclared deletion | shallow clone, not a repo, released tree, PyYAML missing, malformed manifest |
| portability | clean tree, also released | a bash-4 construct | PyYAML missing, malformed manifest, unreadable shipped file |
| personal data | clean tree, also released | a planted owner pattern | PyYAML missing, malformed manifest, missing manifest |
| seed contract | clean release | a leaked `.local.yaml` | released tree, PyYAML missing, malformed manifest |
| skeleton leaks (adapter) | clean assembled tree | a leaked `.local.yaml` or `*.template.*` | malformed manifest |
| migration coverage | every migration covered | an uncovered migration | unparseable test module, missing tests or migrations directory, released tree |

"PyYAML missing" is a stub `yaml` module that raises `ImportError`, placed first
on the gate's import path in a subprocess.

The registry adapters (`lib.invariants`, row `run(root) -> Result`) are pinned
on the same fixtures: each maps `0` → `green`, `1` → `red`, `2` → `could_not_run`
with a reason; the pytest adapters map `0` green, `1` red, `2`–`5` (interrupted,
internal error, usage error, nothing collected) could not run.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS))

import _registry_rows as RR  # noqa: E402

REPO_ROOT = RR.REPO_ROOT
SCRIPTS = RR.SCRIPTS

MANIFEST = textwrap.dedent("""\
    engine:
      - shipped/
    template:
      - seed/NOTE.template.md
    exclude:
      - private/
    """)
MALFORMED_MANIFEST = "engine: [shipped/\ntemplate:\n  - seed/NOTE.template.md\n"


def _git(root: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
         "-c", "gc.auto=0", "-c", "user.email=t@t", "-c", "user.name=t",
         "-C", str(root), *args],
        capture_output=True, encoding="utf-8", check=True, env=env,
    ).stdout


# The personal-data gate reads the owner's registries through the pipeline's reader.
REGISTRY_READER = "zettelkasten/_system/scripts/_common.py"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def _tree(base: Path, *, released: bool = False, git: bool = False) -> Path:
    """A tree with the gate tooling in `scripts/`, one shipped dir and one strip-seed template."""
    root = base / ("released" if released else "authoring")
    (root / "scripts").mkdir(parents=True)
    for script in SCRIPTS.glob("*.py"):
        shutil.copy2(script, root / "scripts" / script.name)
    shutil.copytree(SCRIPTS / "lib", root / "scripts" / "lib",
                    ignore=shutil.ignore_patterns("__pycache__"))
    reader = root / REGISTRY_READER
    reader.parent.mkdir(parents=True)
    shutil.copy2(SCRIPTS.parent / REGISTRY_READER, reader)
    _write(root, ".engine-manifest.yml", MANIFEST)
    _write(root, "shipped/tool.sh", "#!/usr/bin/env bash\necho ok\n")
    _write(root, "shipped/notes.md", "# Notes\n\nNothing personal here.\n")
    _write(root, "seed/NOTE.md" if released else "seed/NOTE.template.md", "# Note\n")
    if git:
        _git(root, "init", "--quiet")
        _git(root, "add", "-A")
        _git(root, "commit", "--quiet", "-m", "seed")
    return root


def _yaml_stub(base: Path) -> dict:
    stub = base / "stub-no-yaml"
    stub.mkdir(exist_ok=True)
    (stub / "yaml.py").write_text(
        "raise ImportError('stub: PyYAML is not installed')\n", encoding="utf-8")
    return {"PYTHONPATH": str(stub)}


def _gate(root: Path, script: str, *args: str, env: dict | None = None,
          timeout: int = 300) -> subprocess.CompletedProcess:
    full_env = {k: v for k, v in os.environ.items()
                if k not in ("MINDER_MEMORY_BASE", "PYTHONPATH", "GIT_DIR",
                             "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    full_env["PYTHONIOENCODING"] = "utf-8"
    full_env.update(env or {})
    return subprocess.run(
        [sys.executable, str(root / "scripts" / script), *args],
        cwd=str(root), capture_output=True, encoding="utf-8", errors="replace",
        timeout=timeout, env=full_env,
    )


def _assert_green(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, result.stdout + result.stderr


def _assert_red(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 1, (
        f"expected 1 (a real violation), got {result.returncode}:\n"
        f"{result.stdout}{result.stderr}")


def _assert_could_not_run(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 2, (
        f"expected 2 (could not run), got {result.returncode}:\n"
        f"{result.stdout}{result.stderr}")
    assert result.stderr.strip(), "a could-not-run exit must carry its reason on stderr"
    assert "Traceback" not in result.stderr, (
        "a could-not-run exit reports a reason, not a crash:\n" + result.stderr)


# --------------------------------------------------------------------------- #
# check_retirements.py
# --------------------------------------------------------------------------- #

RETIREMENTS = "check_retirements.py"


def test_retirements_green_on_a_clean_history(tmp_path: Path) -> None:
    _assert_green(_gate(_tree(tmp_path, git=True), RETIREMENTS))


def test_retirements_red_on_an_undeclared_deletion(tmp_path: Path) -> None:
    root = _tree(tmp_path, git=True)
    _git(root, "rm", "--quiet", "shipped/tool.sh")
    _git(root, "commit", "--quiet", "-m", "delete a shipped file")
    result = _gate(root, RETIREMENTS)
    _assert_red(result)
    assert "shipped/tool.sh" in result.stdout


def test_retirements_could_not_run_on_a_shallow_clone(tmp_path: Path) -> None:
    root = _tree(tmp_path, git=True)
    (root / "shipped" / "more.sh").write_text("echo more\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "second commit")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "--quiet", "--depth", "1", root.as_uri(), str(shallow))
    assert _git(shallow, "rev-parse", "--is-shallow-repository").strip() == "true"
    _assert_could_not_run(_gate(shallow, RETIREMENTS))


def test_retirements_could_not_run_outside_a_repository(tmp_path: Path) -> None:
    _assert_could_not_run(_gate(_tree(tmp_path, git=False), RETIREMENTS))


def test_retirements_could_not_run_on_a_released_tree(tmp_path: Path) -> None:
    _assert_could_not_run(_gate(_tree(tmp_path, released=True, git=True), RETIREMENTS))


def test_retirements_could_not_run_without_pyyaml(tmp_path: Path) -> None:
    root = _tree(tmp_path, git=True)
    _assert_could_not_run(_gate(root, RETIREMENTS, env=_yaml_stub(tmp_path)))


def test_retirements_could_not_run_on_a_malformed_manifest(tmp_path: Path) -> None:
    root = _tree(tmp_path, git=True)
    _write(root, ".engine-manifest.yml", MALFORMED_MANIFEST)
    _git(root, "commit", "--quiet", "-am", "break the manifest")
    _assert_could_not_run(_gate(root, RETIREMENTS))


# --------------------------------------------------------------------------- #
# check_portability.py
# --------------------------------------------------------------------------- #

PORTABILITY = "check_portability.py"


def test_portability_green_on_a_clean_tree(tmp_path: Path) -> None:
    _assert_green(_gate(_tree(tmp_path), PORTABILITY))


def test_portability_runs_on_a_released_tree(tmp_path: Path) -> None:
    _assert_green(_gate(_tree(tmp_path, released=True), PORTABILITY))


def test_portability_red_on_a_planted_construct(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "shipped/tool.sh", "#!/usr/bin/env bash\nmapfile -t lines < input.txt\n")
    result = _gate(root, PORTABILITY)
    _assert_red(result)
    assert "shipped/tool.sh" in result.stdout


def test_portability_could_not_run_without_pyyaml(tmp_path: Path) -> None:
    _assert_could_not_run(_gate(_tree(tmp_path), PORTABILITY, env=_yaml_stub(tmp_path)))


def test_portability_could_not_run_on_a_malformed_manifest(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, ".engine-manifest.yml", MALFORMED_MANIFEST)
    _assert_could_not_run(_gate(root, PORTABILITY))


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                    reason="file modes do not deny reads here")
def test_portability_could_not_run_on_an_unreadable_shipped_file(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    locked = _write(root, "shipped/locked.sh", "#!/usr/bin/env bash\nmapfile -t x < y\n")
    os.chmod(locked, 0)
    try:
        _assert_could_not_run(_gate(root, PORTABILITY))
    finally:
        os.chmod(locked, stat.S_IRUSR | stat.S_IWUSR)


# --------------------------------------------------------------------------- #
# check_no_personal_data.py
# --------------------------------------------------------------------------- #

PERSONAL = "check_no_personal_data.py"


def test_personal_data_could_not_run_without_the_registry_reader(tmp_path):
    root = _tree(tmp_path)
    (root / REGISTRY_READER).unlink()
    _assert_could_not_run(_gate(root, PERSONAL))

PLANTED = "Plantedownername Zzyzx"


def _with_owner_pattern(root: Path) -> Path:
    _write(root, "personal-data-blacklist.txt", "# planted\nPlantedownername\n")
    return root


def test_personal_data_green_on_a_clean_tree(tmp_path: Path) -> None:
    _assert_green(_gate(_with_owner_pattern(_tree(tmp_path)), PERSONAL))


def test_personal_data_runs_on_a_released_tree(tmp_path: Path) -> None:
    _assert_green(_gate(_with_owner_pattern(_tree(tmp_path, released=True)), PERSONAL))


def test_personal_data_red_on_a_planted_pattern(tmp_path: Path) -> None:
    root = _with_owner_pattern(_tree(tmp_path))
    _write(root, "shipped/notes.md", f"# Notes\n\nWritten by {PLANTED}.\n")
    result = _gate(root, PERSONAL)
    _assert_red(result)
    assert "shipped/notes.md" in result.stdout


def test_personal_data_could_not_run_without_pyyaml(tmp_path: Path) -> None:
    _assert_could_not_run(_gate(_tree(tmp_path), PERSONAL, env=_yaml_stub(tmp_path)))


def test_personal_data_could_not_run_on_a_malformed_manifest(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, ".engine-manifest.yml", MALFORMED_MANIFEST)
    _assert_could_not_run(_gate(root, PERSONAL))


def test_personal_data_could_not_run_without_a_manifest(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    (root / ".engine-manifest.yml").unlink()
    _assert_could_not_run(_gate(root, PERSONAL))


# --------------------------------------------------------------------------- #
# check_seed_contract.py
# --------------------------------------------------------------------------- #

SEED = "check_seed_contract.py"


def test_seed_contract_green_on_a_clean_release(tmp_path: Path) -> None:
    _assert_green(_gate(_tree(tmp_path), SEED))


def test_seed_contract_red_on_a_leaked_override(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, "shipped/tuning.local.yaml", "threshold: 3\n")
    result = _gate(root, SEED)
    _assert_red(result)
    assert "tuning.local.yaml" in result.stdout + result.stderr


def test_seed_contract_could_not_run_on_a_released_tree(tmp_path: Path) -> None:
    _assert_could_not_run(_gate(_tree(tmp_path, released=True), SEED))


def test_seed_contract_could_not_run_without_pyyaml(tmp_path: Path) -> None:
    _assert_could_not_run(_gate(_tree(tmp_path), SEED, env=_yaml_stub(tmp_path)))


def test_seed_contract_could_not_run_on_a_malformed_manifest(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _write(root, ".engine-manifest.yml", MALFORMED_MANIFEST)
    _assert_could_not_run(_gate(root, SEED))


# --------------------------------------------------------------------------- #
# check_migration_coverage.py
# --------------------------------------------------------------------------- #

COVERAGE = "check_migration_coverage.py"
TESTS_REL = "zettelkasten/_system/scripts/tests"
SUITE = textwrap.dedent('''\
    import subprocess
    import unittest


    def _run(name):
        return subprocess.run(["bash", name], check=False)


    class Migration040(unittest.TestCase):
        NAME = "040-sample.sh"

        def test_runs(self):
            _run(self.NAME)
    ''')


def _coverage_tree(tmp_path: Path, *, released: bool = False) -> Path:
    root = _tree(tmp_path, released=released)
    _write(root, "scripts/migrations/040-sample.sh", "#!/usr/bin/env bash\nexit 0\n")
    _write(root, f"{TESTS_REL}/test_migration_040.py", SUITE)
    return root


def test_migration_coverage_green_when_every_migration_is_covered(tmp_path: Path) -> None:
    _assert_green(_gate(_coverage_tree(tmp_path), COVERAGE))


def test_migration_coverage_red_on_an_uncovered_migration(tmp_path: Path) -> None:
    root = _coverage_tree(tmp_path)
    _write(root, "scripts/migrations/041-uncovered.sh", "#!/usr/bin/env bash\nexit 0\n")
    result = _gate(root, COVERAGE)
    _assert_red(result)
    assert "041-uncovered.sh" in result.stdout


def test_migration_coverage_could_not_run_on_an_unparseable_test_module(tmp_path: Path) -> None:
    root = _coverage_tree(tmp_path)
    _write(root, f"{TESTS_REL}/test_broken.py", "def broken(:\n    pass\n")
    _assert_could_not_run(_gate(root, COVERAGE))


def test_migration_coverage_could_not_run_without_the_tests_directory(tmp_path: Path) -> None:
    root = _coverage_tree(tmp_path)
    shutil.rmtree(root / TESTS_REL)
    _assert_could_not_run(_gate(root, COVERAGE))


def test_migration_coverage_could_not_run_without_the_migrations_directory(tmp_path: Path) -> None:
    root = _coverage_tree(tmp_path)
    shutil.rmtree(root / "scripts" / "migrations")
    _assert_could_not_run(_gate(root, COVERAGE))


def test_migration_coverage_could_not_run_on_a_released_tree(tmp_path: Path) -> None:
    _assert_could_not_run(_gate(_coverage_tree(tmp_path, released=True), COVERAGE))


# --------------------------------------------------------------------------- #
# The registry adapters over the same fixtures
# --------------------------------------------------------------------------- #

def _row(row_id: str):
    for row in RR.invariants().INVARIANTS:
        if row.id == row_id:
            return row
    raise AssertionError(f"no registry row `{row_id}`")


def _adapt(row_id: str, root: Path):
    outcome = _row(row_id).run(root)
    status = RR.status_of(outcome)
    if status != RR.GREEN:
        assert getattr(outcome, "reason", None), f"{row_id}: a {status} result needs a reason"
    return status


@pytest.fixture
def clean_env(monkeypatch):
    for name in ("MINDER_MEMORY_BASE", "PYTHONPATH"):
        monkeypatch.delenv(name, raising=False)


def _red_tree(row_id: str, tmp_path: Path) -> Path:
    if row_id == "retirements":
        root = _tree(tmp_path, git=True)
        _git(root, "rm", "--quiet", "shipped/tool.sh")
        _git(root, "commit", "--quiet", "-m", "delete")
        return root
    if row_id == "portability":
        root = _tree(tmp_path)
        _write(root, "shipped/tool.sh", "mapfile -t x < y\n")
        return root
    if row_id == "personal-data":
        root = _with_owner_pattern(_tree(tmp_path))
        _write(root, "shipped/notes.md", f"{PLANTED}\n")
        return root
    if row_id == "seed-contract":
        root = _tree(tmp_path)
        _write(root, "shipped/tuning.local.yaml", "x: 1\n")
        return root
    root = _coverage_tree(tmp_path)
    _write(root, "scripts/migrations/041-uncovered.sh", "exit 0\n")
    return root


def _green_tree(row_id: str, tmp_path: Path) -> Path:
    if row_id == "retirements":
        return _tree(tmp_path, git=True)
    if row_id == "personal-data":
        return _with_owner_pattern(_tree(tmp_path))
    if row_id == "migration-coverage":
        return _coverage_tree(tmp_path)
    return _tree(tmp_path)


GATE_ROWS = ["retirements", "portability", "personal-data", "seed-contract",
             "migration-coverage"]


@pytest.mark.parametrize("row_id", GATE_ROWS)
def test_adapter_maps_a_clean_tree_to_green(row_id: str, tmp_path: Path, clean_env) -> None:
    assert _adapt(row_id, _green_tree(row_id, tmp_path)) == RR.GREEN


@pytest.mark.parametrize("row_id", GATE_ROWS)
def test_adapter_maps_a_violation_to_red(row_id: str, tmp_path: Path, clean_env) -> None:
    assert _adapt(row_id, _red_tree(row_id, tmp_path)) == RR.RED


# Migration coverage reads the manifest only to tell the tree's kind, which the
# dependency-free reader can still answer from a manifest PyYAML refuses; it
# is not pinned on this shape.
MANIFEST_READERS = ["retirements", "portability", "personal-data", "seed-contract"]


@pytest.mark.parametrize("row_id", MANIFEST_READERS)
def test_adapter_maps_a_malformed_manifest_to_could_not_run(row_id: str, tmp_path: Path,
                                                            clean_env) -> None:
    root = _green_tree(row_id, tmp_path)
    _write(root, ".engine-manifest.yml", MALFORMED_MANIFEST)
    if (root / ".git").exists():
        _git(root, "commit", "--quiet", "-am", "break the manifest")
    assert _adapt(row_id, root) == RR.COULD_NOT_RUN


# --------------------------------------------------------------------------- #
# skeleton-leaks: check_seed_contract's leak scan over an EXISTING assembled tree
# --------------------------------------------------------------------------- #
# check_seed_contract is build + scan; the scan alone is the `skeleton-leaks`
# row (scope `released`), which release's assembled phase runs on its output
# and `verify` runs in a released clone. It never builds anything.


def test_skeleton_leaks_adapter_green_on_a_clean_assembled_tree(tmp_path: Path,
                                                                clean_env) -> None:
    assert _adapt("skeleton-leaks", _tree(tmp_path, released=True)) == RR.GREEN


def test_skeleton_leaks_adapter_red_on_a_leaked_override(tmp_path: Path, clean_env) -> None:
    root = _tree(tmp_path, released=True)
    _write(root, "shipped/tuning.local.yaml", "threshold: 3\n")
    assert _adapt("skeleton-leaks", root) == RR.RED


def test_skeleton_leaks_adapter_red_on_an_unmaterialised_template(tmp_path: Path,
                                                                  clean_env) -> None:
    root = _tree(tmp_path, released=True)
    _write(root, "shipped/extra.template.md", "# leaked seed\n")
    assert _adapt("skeleton-leaks", root) == RR.RED


def test_skeleton_leaks_adapter_could_not_run_on_a_malformed_manifest(tmp_path: Path,
                                                                      clean_env) -> None:
    root = _tree(tmp_path, released=True)
    _write(root, ".engine-manifest.yml", MALFORMED_MANIFEST)
    assert _adapt("skeleton-leaks", root) == RR.COULD_NOT_RUN


# --------------------------------------------------------------------------- #
# The pytest adapters: 0 green, 1 red, 2–5 could not run
# --------------------------------------------------------------------------- #

PYTEST_ROWS = {
    "pytest": "zettelkasten/_system/scripts/tests",
    "maintainer-tests": "maintainer/suite/tests",
}
PASSING = "def test_passes():\n    assert True\n"
FAILING = "def test_fails():\n    assert False\n"


# `maintainer-tests` runs a second directory beside its first (PR1-D14, G8
# resolution 4); a tree is green only when every directory it runs is present.
EXTRA_TEST_DIRS = {
    "pytest": (),
    "maintainer-tests": ("maintainer/suite/crossing/tests",),
}


def _pytest_tree(tmp_path: Path, row_id: str, modules: dict, *, complete: bool = False) -> Path:
    """`modules` in the row's first test directory; with `complete`, every
    other directory the row runs holds one passing test."""
    root = _tree(tmp_path)
    tests = root / PYTEST_ROWS[row_id]
    tests.mkdir(parents=True)
    for name, body in modules.items():
        _write(root, f"{PYTEST_ROWS[row_id]}/{name}", body)
    if complete:
        for index, extra in enumerate(EXTRA_TEST_DIRS[row_id]):
            _write(root, f"{extra}/test_extra_{index}_ok.py", PASSING)
    return root


@pytest.mark.parametrize("row_id", sorted(PYTEST_ROWS))
def test_pytest_adapter_green_on_passing_tests(row_id: str, tmp_path: Path, clean_env) -> None:
    root = _pytest_tree(tmp_path, row_id, {"test_ok.py": PASSING}, complete=True)
    assert _adapt(row_id, root) == RR.GREEN


def test_pytest_adapter_red_on_a_failing_test(tmp_path: Path, clean_env) -> None:
    root = _pytest_tree(tmp_path, "pytest", {"test_ok.py": PASSING, "test_bad.py": FAILING})
    assert _adapt("pytest", root) == RR.RED


def test_maintainer_tests_adapter_red_on_a_failing_test(tmp_path: Path, clean_env) -> None:
    root = _pytest_tree(tmp_path, "maintainer-tests",
                        {"test_ok.py": PASSING, "test_bad.py": FAILING})
    assert _adapt("maintainer-tests", root) == RR.RED


@pytest.mark.parametrize("row_id", sorted(PYTEST_ROWS))
def test_pytest_adapter_could_not_run_on_a_collection_error(row_id: str, tmp_path: Path,
                                                           clean_env) -> None:
    # pytest exits 2: a module that cannot be imported interrupts the session.
    root = _pytest_tree(tmp_path, row_id, {"test_ok.py": PASSING,
                                           "test_broken.py": "def broken(:\n"})
    assert _adapt(row_id, root) == RR.COULD_NOT_RUN


@pytest.mark.parametrize("row_id", sorted(PYTEST_ROWS))
def test_pytest_adapter_could_not_run_when_nothing_is_collected(row_id: str, tmp_path: Path,
                                                               clean_env) -> None:
    # pytest exits 5: an empty suite proves nothing.
    root = _pytest_tree(tmp_path, row_id, {"helper.py": "VALUE = 1\n"})
    assert _adapt(row_id, root) == RR.COULD_NOT_RUN


# `maintainer-tests` expands `maintainer/skills/` into each skill's `tests/`. A
# maintainer skill with no `tests/` is a directory the row would run and cannot:
# the same could-not-run, named, that a missing suite directory gets — never a
# silent omission that leaves the row green.

def _maintainer_skill(root: Path, name: str, *, tests: bool) -> None:
    _write(root, f"maintainer/skills/{name}/SKILL.md", f"---\nname: minder:mem:{name}\n---\n")
    if tests:
        _write(root, f"maintainer/skills/{name}/tests/test_{name.replace('-', '_')}.py", PASSING)


def test_maintainer_tests_names_a_maintainer_skill_without_tests(tmp_path: Path,
                                                                 clean_env) -> None:
    """[PR2-review addendum H] A maintainer skill with no `tests/` is reported:
    could not run, the reason naming the skill."""
    root = _pytest_tree(tmp_path, "maintainer-tests", {"test_ok.py": PASSING}, complete=True)
    _maintainer_skill(root, "untested", tests=False)
    outcome = _row("maintainer-tests").run(root)
    assert RR.status_of(outcome) == RR.COULD_NOT_RUN, outcome
    assert "maintainer/skills/untested" in (getattr(outcome, "reason", "") or ""), outcome


def test_maintainer_tests_green_with_every_maintainer_skill_tested(tmp_path: Path,
                                                                   clean_env) -> None:
    """[PR2-review addendum H] SIBLING: each maintainer skill carries its tests."""
    root = _pytest_tree(tmp_path, "maintainer-tests", {"test_ok.py": PASSING}, complete=True)
    _maintainer_skill(root, "tested", tests=True)
    assert _adapt("maintainer-tests", root) == RR.GREEN
