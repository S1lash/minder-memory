"""A row of PROCESSED.md that was there at the run's start is still there at its end."""

from __future__ import annotations

import re

import pytest

from tests.step_checks_fixtures import ProcessRun, make_world, read, write  # type: ignore # noqa: F401

LOG = "_system/state/PROCESSED.md"
TAKEN = "walk-by-the-pond"
OLD = ["lost-alder", "lost-birch", "lost-cedar"]


@pytest.fixture
def process(make_world):
    return ProcessRun(make_world())


def start(run: ProcessRun, old=OLD) -> None:
    for name in old:
        run.left_behind(name, listed=True)
    run.drop(TAKEN)
    run.w.git_init()
    run.begin()
    run.transcript(TAKEN)


def close(run: ProcessRun):
    run.finish()
    run.w.owe_rest("process")
    return run.w.verify("process")


def rewrite(run: ProcessRun, change) -> None:
    """Change the file's rows: `change` takes and returns the list of its lines."""
    path = run.w.base / LOG
    write(path, "\n".join(change(read(path).splitlines())) + "\n")


def drop_rows(run: ProcessRun, *names) -> None:
    rewrite(run, lambda lines: [each for each in lines if not any(f"/{n}/" in each for n in names)])


def rows(lines):
    return [each for each in lines if "_sources/" in each]


def test_a_lost_row_leaves_the_step_undone_and_is_named(process):
    start(process)
    drop_rows(process, "lost-birch")
    verdict = close(process).incomplete("lost-birch", step="sources")
    assert "lost-alder" not in verdict.missing["sources"]


def test_the_starting_commit_is_compared_not_the_last_one(process):
    start(process)
    drop_rows(process, "lost-cedar")
    process.w.commit()
    close(process).incomplete("lost-cedar", step="sources")


def test_many_lost_rows_are_named_up_to_ten_with_their_number(process):
    names = [f"lost-{tree}" for tree in ("alder", "birch", "cedar", "elm", "fir", "hazel", "larch",
                                         "lime", "maple", "oak", "pine", "rowan")]
    start(process, names)
    drop_rows(process, *names)
    said = close(process).incomplete(step="sources").missing["sources"]
    assert 0 < sum(name in said for name in names) <= 10, said
    assert re.search(r"(?<![\w-])12(?![\w-])", said), said


@pytest.mark.parametrize("change", [
    pytest.param(lambda lines: [e for e in lines if e not in rows(lines)] + rows(lines)[::-1],
                 id="reordered"),
    pytest.param(lambda lines: [e.replace("/lost-alder/transcript.md", "/lost-alder/") for e in lines],
                 id="path-moved-same-key"),
    pytest.param(lambda lines: [e.replace("2026-01-01", "2026-02-02") for e in lines],
                 id="note-columns-changed"),
    pytest.param(lambda lines: lines + ["| _sources/processed/voice-notes/new-yew/transcript.md | a.md | |"],
                 id="row-added"),
])
def test_a_file_that_keeps_every_source_passes(process, change):
    start(process)
    before = read(process.w.base / LOG)
    rewrite(process, change)
    assert read(process.w.base / LOG) != before
    close(process).complete()


def test_a_file_the_starting_commit_did_not_have_passes(process):
    (process.w.base / LOG).unlink()
    process.drop(TAKEN)
    process.w.git_init()
    write(process.w.base / LOG, "| Source Path | Note IDs | Batch | Date |\n|---|---|---|---|\n")
    process.begin()
    process.transcript(TAKEN)
    close(process).complete()


def test_a_repeat_row_naming_an_original_does_not_stand_for_its_row(process):
    original = "_sources/processed/voice-notes/lost-alder/transcript.md"
    again = "_sources/processed/voice-notes/lost-alder__again-0badc0de/transcript.md"
    process.left_behind("lost-alder", listed=True)
    process.w.append(LOG, f"| {again} | repeat of {original} | 2026-01-02 |")
    start(process, old=[])
    rewrite(process, lambda lines: [e for e in lines if not e.startswith(f"| {original} ")])
    close(process).incomplete("lost-alder", step="sources")


def test_a_repeat_row_beside_its_original_passes(process):
    original = "_sources/processed/voice-notes/lost-alder/transcript.md"
    process.left_behind("lost-alder", listed=True)
    process.w.append(LOG, f"| _sources/processed/voice-notes/lost-alder__again-0badc0de/transcript.md "
                          f"| repeat of {original} | 2026-01-02 |")
    start(process, old=[])
    close(process).complete()
