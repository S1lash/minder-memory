"""The tables of the contract documents against the programs and skills they describe.

`test_question_types.py` holds the questions; here stand the other four comparisons, each
with what it refuses and, beside it, what it accepts."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO / "scripts"))

from lib import contract_tables as CT  # noqa: E402

TERRITORY = CT.WRITE_TERRITORY
PROCESS = "integrations/skills/minder-mem-process/SKILL.md"
SAVE = "integrations/skills/minder-mem-save/SKILL.md"


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    """The parts of this repository the comparisons read."""
    def only(*suffixes):
        def ignore(folder, names):
            return [n for n in names if n in ("tests", "__pycache__", "migrations")
                    or (Path(folder) / n).is_file() and not n.endswith(suffixes)]
        return ignore

    for rel in ("integrations/skills", "zettelkasten/_system/docs", "zettelkasten/_system/registries",
                "zettelkasten/_system/scripts", "scripts"):
        shutil.copytree(REPO / rel, tmp_path / rel, ignore=only(".md", ".py", ".sh"))
    shutil.copy2(REPO / ".engine-manifest.yml", tmp_path / ".engine-manifest.yml")
    (tmp_path / CT.LIVE_SOURCES).unlink(missing_ok=True)      # the owner's rows are each test's own
    return tmp_path


def _change(tree: Path, rel: str, old: str, new: str) -> None:
    path = tree / rel
    text = path.read_text(encoding="utf-8")
    assert old in text, f"{rel} no longer holds {old!r}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _row(tree: Path, row: str) -> None:
    line = "| `_system/registries/CONCEPTS.md` |"
    _change(tree, TERRITORY, line, row + "\n" + line)


def _red(found) -> list:
    return [f for f in found if not isinstance(f, CT.Note)]


def test_the_tables_of_this_tree_agree(tree: Path) -> None:
    for compare in (CT.write_territory, CT.question_types, CT.sources_routing, CT.telemetry_labels, CT.skill_loads):
        assert _red(compare(tree)) == [], compare.__name__


# --- who writes what


@pytest.mark.parametrize("row, said", [
    ("| `_system/TASKS.md` | x | `lens_due.py` | — | view |", "lens_due.py"),
    ("| `_system/state/never-written.json` | x | `/minder:mem:save` | — | state |", "never-written.json"),
    ("| `_system/TASKS.md` | x | `no_such_program.py` | — | view |", "does not exist"),
    ("| `_system/TASKS.md` | x | `/minder:mem:no-such-skill` | — | view |", "does not exist"),
    ("| `_system/scripts/people_core.py` | x | the owner | — | state |", "gives it to the engine"),
])
def test_a_writer_that_does_not_write_the_file_is_refused(tree: Path, row: str, said: str) -> None:
    _row(tree, row)
    found = _red(CT.write_territory(tree))
    assert len(found) == 1 and said in found[0], found


def test_an_operation_names_a_program_that_exists(tree: Path) -> None:
    _change(tree, TERRITORY, "| Close a thread | `/minder:mem:resolve-clarifications`",
            "| Close a thread | `/minder:mem:close-thread`")
    assert any("minder-mem-close-thread" in f for f in _red(CT.write_territory(tree)))


@pytest.mark.parametrize("row", [
    "| `my-own-folder/plan.md` | x | the owner | — | state |",                          # in no list of ownership.py
    "| `_system/TASKS.md` | x | written by hand | — | view |",                           # names nobody
    "| `_system/scripts/anything.local.yaml` | x | the owner | — | state |",             # an override
    "| `_system/TASKS.md`, `_system/state/OPEN_THREADS.md` | x | `/minder:mem:maintain` | — | state |",
])
def test_rows_that_are_true_pass(tree: Path, row: str) -> None:
    _row(tree, row)
    assert _red(CT.write_territory(tree)) == []


def test_files_of_one_row_may_have_one_writer_each_and_none_may_have_no_writer(tree: Path) -> None:
    pair = ("| `_system/views/CONSTITUTION_INDEX.md`, `_system/views/constitution-core.md`{} | x | "
            "`gen_constitution_index.py`, `gen_constitution_core.py` | — | view |")
    _row(tree, pair.format(""))
    assert _red(CT.write_territory(tree)) == []
    _row(tree, pair.format(", `_system/views/orphan-view.md`"))
    assert ["orphan-view.md" in f for f in _red(CT.write_territory(tree))] == [True]


# --- sources


def _source(tree: Path, rel: str, name: str, family: str) -> None:
    if not (tree / rel).is_file():
        shutil.copy2(tree / CT.SOURCES, tree / rel)
    text = (tree / rel).read_text(encoding="utf-8").splitlines(keepends=True)
    at = next(i for i, line in enumerate(text) if line.startswith("| plaud |"))
    text.insert(at, f"| {name} | `_sources/inbox/{name}/` | {family} | flat-md | auto | — | x | active |\n")
    (tree / rel).write_text("".join(text), encoding="utf-8")


def test_a_family_without_a_branch_is_refused(tree: Path) -> None:
    _source(tree, CT.SOURCES, "scanner", "image")
    assert any("`image`" in f for f in _red(CT.sources_routing(tree)))


def test_a_branch_that_left_the_skill_is_missed(tree: Path) -> None:
    _change(tree, PROCESS, "`Family: recap`", "The recap family")
    assert any("`recap`" in f for f in _red(CT.sources_routing(tree)))


def test_a_shipped_metric_day_source_needs_a_profile(tree: Path) -> None:
    _source(tree, CT.SOURCES, "scale", "metric-day")
    assert any("`scale`" in f for f in _red(CT.sources_routing(tree)))


@pytest.mark.parametrize("family", ["metric-day", "image"])
def test_the_owners_own_source_is_told_and_not_refused(tree: Path, family: str) -> None:
    _source(tree, CT.LIVE_SOURCES, "my-scale", family)
    found = CT.sources_routing(tree)
    assert _red(found) == [] and any("my-scale" in f for f in found)


# --- telemetry


def test_an_id_nobody_can_resolve_is_refused(tree: Path) -> None:
    _change(tree, CT.RECORDER, 'return "role:unattributed"', 'return "someone:else"')
    assert any("someone:else" in f for f in _red(CT.telemetry_labels(tree)))


def test_a_field_its_writer_does_not_know_is_refused(tree: Path) -> None:
    _change(tree, TERRITORY, "| `lens_id` |", "| `lens_number` |")
    assert any("lens_number" in f for f in _red(CT.telemetry_labels(tree)))


# --- what a skill opens


@pytest.mark.parametrize("text", [
    "Read `_system/docs/SYSTEM_CONFIG.md` before Step 1.",
    "Stop when `.process.lock`, `.maintain.lock` or `.lint.lock` is there.",
])
def test_a_skill_that_opens_the_index_or_lists_the_locks_is_refused(tree: Path, text: str) -> None:
    _change(tree, SAVE, "\n## ", f"\n{text}\n\n## ")
    assert len(_red(CT.skill_loads(tree))) == 1


@pytest.mark.parametrize("text", [
    "Read `_system/docs/formats.md` (if that file is\nnot there: the same section of `_system/docs/SYSTEM_CONFIG.md`).",
    "Take `.process.lock`; `.resolve.lock` stops this run too.",
])
def test_the_fallback_sentence_and_a_skills_own_lock_pass(tree: Path, text: str) -> None:
    _change(tree, SAVE, "\n## ", f"\n{text}\n\n## ")
    assert _red(CT.skill_loads(tree)) == []
