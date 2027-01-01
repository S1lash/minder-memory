"""A recording that arrives again: `repeated_uploads.py settle`, what `process`
owes for it, and the check of that step.

The world is the one of the step checks: the engine in a throwaway repository,
with `voice-notes` (a folder a recording), `notes` (a file a recording) and
`garmin` (metric days).
"""

from __future__ import annotations

import os
import re
import shutil

import pytest

import standing_items  # type: ignore

from tests.step_checks_fixtures import (  # type: ignore # noqa: F401
    ProcessRun, days_ago, make_world, matcher, read, self_review, write,
)

NAME = "2026-01-02T08-00-00Z"
OTHER = "2026-01-03T08-00-00Z_полив"
SAID = "Vera: we water the beds in the evening.\n"
ANEW = "Vera: we water the beds at dawn instead.\n"
AGAIN = r"__again-[0-9a-f]{8}"
PROCESSED = "_system/state/PROCESSED.md"
QUEUE = "_system/state/CLARIFICATIONS.md"


@pytest.fixture
def run(make_world):
    return ProcessRun(make_world())


def inbox(run, name=NAME):
    return run.w.base / "_sources/inbox/voice-notes" / name


def done(run, name=""):
    return run.w.base / "_sources/processed/voice-notes" / name


def original(run, name=NAME, *, listed=True, text=SAID, **companions):
    """A recording already in processed/, with its row unless told otherwise."""
    write(done(run, name) / "transcript.md", text)
    for stem, body in companions.items():
        write(done(run, name) / f"{stem}.md", body)
    if listed:
        run.w.append(PROCESSED, f"| _sources/processed/voice-notes/{name}/transcript.md | x.md | 1 | 2026-01-02 |")


def arrives(run, name=NAME, text=SAID, **companions):
    write(inbox(run, name) / "transcript.md", text)
    for stem, body in companions.items():
        write(inbox(run, name) / f"{stem}.md", body)


def command(run, *args):
    script = run.w.base / "_system/scripts/repeated_uploads.py"
    assert script.is_file(), "missing feature: _system/scripts/repeated_uploads.py"
    return run.w.run(script, *args)


def settle(run, *, locked=True):
    lock = run.w.base / "_sources/.processing.lock"
    if locked:
        write(lock, "test\n")
    try:
        result = command(run, "settle", "--lock", "process")
    finally:
        if lock.exists():
            lock.unlink()
    if locked:
        assert result.returncode == 0, result.stdout + result.stderr
    return result


def moved(run, name=NAME) -> list:
    return sorted(p.name for p in done(run).iterdir() if p.name.startswith(f"{name}__again-"))


def items(run) -> list:
    return [i for i in standing_items.items_of(run.w.base)
            if not i.resolved and i.subject.startswith("reupload:")]


def snapshot(run) -> dict:
    return {p.relative_to(run.w.base).as_posix(): p.read_bytes()
            for top in ("_sources", "_system/state") for p in (run.w.base / top).rglob("*") if p.is_file()}


def rows_of_repeats(run) -> list:
    return [line for line in read(run.w.base / PROCESSED).splitlines() if "__again-" in line]


# --- settle ------------------------------------------------------------------------


def test_the_same_recording_is_moved_aside_listed_and_asks_nothing(run):
    original(run)
    arrives(run)
    settle(run)
    (name,) = moved(run)
    assert re.fullmatch(re.escape(NAME) + AGAIN, name), name
    assert read(done(run, name) / "transcript.md") == SAID
    assert read(done(run, NAME) / "transcript.md") == SAID
    assert not inbox(run).exists()
    (row,) = rows_of_repeats(run)
    assert NAME in row.replace(name, ""), f"the row does not name the original: {row}"
    assert items(run) == []


def test_other_content_keeps_one_question_saying_where_both_lie(run):
    original(run)
    arrives(run, text=ANEW)
    settle(run)
    (name,) = moved(run)
    assert read(done(run, name) / "transcript.md") == ANEW
    assert read(done(run, NAME) / "transcript.md") == SAID
    (item,) = items(run)
    assert item.type == "process-compatibility"
    assert item.subject == f"reupload:voice-notes/{NAME}"
    text = "\n".join(item.lines)
    assert name in text and f"voice-notes/{NAME}/" in text.replace(f"voice-notes/{name}", "")
    assert "/minder:mem:process --file" in text


def test_one_question_over_several_repeats(run):
    original(run)
    for text in (ANEW, ANEW + "And mulch.\n", ANEW + "And shade.\n"):
        arrives(run, text=text)
        settle(run)
    assert len(moved(run)) == 3 and len(items(run)) == 1
    assert len(rows_of_repeats(run)) == 3


def test_a_second_and_a_third_identical_repeat_overwrite_nothing(run):
    original(run)
    for _ in range(3):
        arrives(run)
        settle(run)
    names = moved(run)
    first = names[0]
    assert re.fullmatch(re.escape(NAME) + AGAIN, first), names
    assert names == [first, f"{first}-2", f"{first}-3"]
    assert all(read(done(run, n) / "transcript.md") == SAID for n in names)
    assert len(rows_of_repeats(run)) == 3


@pytest.mark.parametrize("companion, asks", [("Summary: evening.\n", False), ("Summary: dawn.\n", True)],
                         ids=["same-companion", "changed-companion"])
def test_every_file_of_a_recording_folder_is_compared(run, companion, asks):
    original(run, summary="Summary: evening.\n")
    arrives(run, summary=companion)
    settle(run)
    (name,) = moved(run)
    assert read(done(run, name) / "summary.md") == companion, "the folder moves whole"
    assert not inbox(run).exists()
    assert bool(items(run)) is asks


def test_a_flat_recording_is_moved_under_its_own_name(run):
    stem = "полив вечером"
    write(run.w.base / "_sources/processed/notes" / f"{stem}.md", SAID)
    run.w.append(PROCESSED, f"| _sources/processed/notes/{stem}.md | x.md | 1 | 2026-01-02 |")
    write(run.w.base / "_sources/inbox/notes" / f"{stem}.md", ANEW)
    settle(run)
    (found,) = (run.w.base / "_sources/processed/notes").glob("*__again-*.md")
    assert re.fullmatch(re.escape(stem) + AGAIN + r"\.md", found.name), found.name
    assert read(found) == ANEW
    assert read(run.w.base / "_sources/processed/notes" / f"{stem}.md") == SAID
    assert [i.subject for i in items(run)] == [f"reupload:notes/{stem}"]


def test_an_original_some_note_cites_is_accounted_for(run):
    original(run, listed=False)
    run.w.record("20260102-meeting-garden", source=f"_sources/processed/voice-notes/{NAME}/transcript.md")
    arrives(run)
    settle(run)
    assert len(moved(run)) == 1 and not inbox(run).exists()


def test_an_original_nobody_accounted_for_leaves_the_upload_as_ordinary_work(run):
    original(run, listed=False)
    arrives(run)
    before = snapshot(run)
    settle(run)
    after = snapshot(run)
    after.pop("_sources/.processing.lock", None)
    assert after == before
    run.begin()
    assert run.w.owe("process", "self-review") == [NAME]


def test_a_metric_day_sent_again_is_no_repeat(run):
    day = "2026-01-02"
    write(run.w.base / "_sources/processed/garmin" / f"{day}.md", f"# {day}\n")
    run.w.append(PROCESSED, f"| _sources/processed/garmin/{day}.md | x.md | 1 | {day} |")
    run.drop_metric(day)
    settle(run)
    assert (run.w.base / "_sources/inbox/garmin" / f"{day}.md").is_file()
    assert rows_of_repeats(run) == [] and items(run) == []
    run.begin()
    assert run.w.owed("process", "sources"), "the day is still to be taken"


def test_settle_without_the_lock_moves_nothing(run):
    original(run)
    arrives(run, text=ANEW)
    before = snapshot(run)
    result = settle(run, locked=False)
    assert result.returncode != 0
    assert ".processing.lock" in result.stdout + result.stderr or "E_LOCK" in result.stdout + result.stderr
    assert snapshot(run) == before


def test_the_next_settle_finishes_a_move_that_lost_its_row(run):
    original(run)
    arrives(run, text=ANEW)
    listed, queue = read(run.w.base / PROCESSED), read(run.w.base / QUEUE)
    settle(run)
    (name,) = moved(run)
    write(run.w.base / PROCESSED, listed)       # as if it stopped right after the move
    write(run.w.base / QUEUE, queue)
    settle(run)
    assert moved(run) == [name]
    assert len(rows_of_repeats(run)) == 1 and len(items(run)) == 1
    after = snapshot(run)
    settle(run)
    again = snapshot(run)
    after.pop("_sources/.processing.lock", None)
    again.pop("_sources/.processing.lock", None)
    assert again == after


def test_a_half_settled_repeat_is_not_read_as_a_new_recording(run):
    run.w.git_init()
    original(run)
    arrives(run, text=ANEW)
    listed = read(run.w.base / PROCESSED)
    settle(run)
    write(run.w.base / PROCESSED, listed)
    run.begin()
    assert run.w.owe("process", "self-review") == []


def test_a_settled_repeat_is_not_owed_again(run):
    run.w.git_init()
    original(run)
    run.w.commit()
    arrives(run)
    settle(run)
    run.begin()
    assert run.w.owed("process", "sources") == []


# --- what process owes, and the check ----------------------------------------------


def test_an_inbox_of_repeats_only_is_work_until_it_is_settled(run):
    original(run)
    arrives(run)
    run.begin()
    assert any(NAME in item for item in run.w.owed("process", "sources"))
    assert run.w.owe("process", "self-review") == [], "a repeat is not read again"
    assert run.w.owe("process", "matcher") == []
    run.w.owe_rest("process")
    run.w.verify("process").incomplete(NAME, step="sources")
    settle(run)
    run.finish()
    run.w.verify("process").complete()


def test_repeats_are_owed_outside_the_transcript_limit(run):
    repeats = ("2025-12-01T08-00-00Z", "2025-12-02T08-00-00Z")
    for name in repeats:
        original(run, name)
        arrives(run, name)
    run.drop(NAME)
    run.drop(OTHER)
    run.begin("limit=1")
    owed = run.w.owed("process", "sources")
    assert all(any(name in item for item in owed) for name in (*repeats, NAME)), owed
    assert not any(OTHER in item for item in owed), owed
    assert run.w.owe("process", "self-review") == [NAME]


def process_asked(run, path):
    """One transcript asked for by its path, gone through where it lies."""
    run.begin(f"file={path}")
    assert run.w.owe("process", "self-review") == [NAME]
    run.w.owe("process", "matcher")
    run.answer("self-review", NAME, self_review())
    run.answer("matcher", NAME, matcher(["drip_irrigation"]))
    run.records.append(run.w.record("20260102-meeting-garden", concepts=["drip_irrigation"],
                                    source=f"_sources/processed/voice-notes/{NAME}/transcript.md"))
    run.sources.append(NAME)
    run.finish()
    run.w.owe_rest("process")
    return run.w.verify("process")


@pytest.mark.parametrize("separator", ["/", "\\"], ids=["slashes", "backslashes"])
def test_the_processed_path_asked_for_takes_exactly_that_file(run, separator):
    original(run)
    arrives(run, text=ANEW)
    process_asked(run, f"_sources/processed/voice-notes/{NAME}/transcript.md".replace("/", separator)).complete()
    assert read(inbox(run) / "transcript.md") == ANEW


def test_the_inbox_path_asked_for_takes_the_upload(run):
    original(run)
    arrives(run, text=ANEW)
    run.begin(f"file=_sources/inbox/voice-notes/{NAME}/transcript.md")
    assert run.w.owe("process", "self-review") == [NAME], "asked for by name, it is read"
    run.w.owe_rest("process")
    run.w.verify("process").incomplete(NAME, step="sources")


def test_the_new_recording_is_taken_from_where_the_question_points(run):
    original(run)
    arrives(run, text=ANEW)
    settle(run)
    (name,) = moved(run)
    run.begin(f"file=_sources/processed/voice-notes/{name}/transcript.md")
    (owed,) = run.w.owe("process", "self-review")
    assert name in owed, owed


# --- the source column alone names a source ----------------------------------------


@pytest.mark.parametrize("column, accounted", [("source", True), ("note", False)])
def test_only_the_source_column_accounts_for_an_original(run, column, accounted):
    original(run, listed=False)
    path = f"_sources/processed/voice-notes/{NAME}/transcript.md"
    run.w.append(PROCESSED, f"| {path} | x.md | 2026-01-02 |" if column == "source" else
                 f"| _sources/processed/voice-notes/{OTHER}/transcript.md | repeat of {path} | 2026-01-02 |")
    arrives(run)
    settle(run)
    assert inbox(run).exists() is not accounted
    assert len(moved(run)) == int(accounted)


# --- the file of the rows ----------------------------------------------------------


def test_settle_replaces_the_list_whole_and_keeps_its_mode(run, tmp_path):
    original(run)
    arrives(run)
    path = run.w.base / PROCESSED
    path.chmod(0o640)
    mode, before = path.stat().st_mode, path.read_bytes()
    held = tmp_path / "the-list-as-it-was"
    os.link(path, held)
    beside = sorted(p.name for p in path.parent.iterdir())
    settle(run)
    assert held.read_bytes() == before, "the list was written over in place"
    assert len(rows_of_repeats(run)) == 1
    assert path.stat().st_mode == mode
    assert sorted(p.name for p in path.parent.iterdir()) == beside


# --- which repeats a run takes -----------------------------------------------------


def test_standalone_settle_takes_every_repeat(run):
    for name in (NAME, OTHER):
        original(run, name)
        arrives(run, name)
    settle(run)
    assert len(moved(run, NAME)) == 1 and len(moved(run, OTHER)) == 1


def test_settle_in_a_run_leaves_a_repeat_that_came_after_its_start(run):
    for name in (NAME, OTHER):
        original(run, name)
    arrives(run, NAME)
    run.begin()
    arrives(run, OTHER)
    settle(run)
    assert len(moved(run, NAME)) == 1
    assert inbox(run, OTHER).is_dir() and moved(run, OTHER) == []
    assert len(rows_of_repeats(run)) == 1
    run.w.owe_rest("process")
    run.finish()
    run.w.verify("process").complete()


def test_settle_after_the_run_is_over_takes_what_came_since(run):
    original(run)
    arrives(run)
    run.begin()
    settle(run)
    run.w.owe_rest("process")
    run.finish()
    run.w.verify("process").complete()
    arrives(run)
    settle(run)
    assert len(moved(run)) == 2 and not inbox(run).exists()


# --- done only by a copy moved in this run -----------------------------------------


def settled_once(run):
    original(run)
    arrives(run)
    settle(run)
    arrives(run)
    run.begin()
    run.w.owe_rest("process")


def test_an_older_copy_does_not_settle_a_delivery_that_vanished(run):
    settled_once(run)
    shutil.rmtree(inbox(run))
    run.finish()
    run.w.verify("process").incomplete(NAME, step="sources")


def test_a_copy_moved_in_this_run_settles_the_delivery(run):
    settled_once(run)
    settle(run)
    run.finish()
    run.w.verify("process").complete()
    assert len(moved(run)) == 2


# --- an original is accounted for by its own row or a note -------------------------

COPY = f"{NAME}__again-0badc0de"


def left_by_a_crash(run, *, listed):
    """An original and a copy of it in processed/, the copy with no row."""
    run.w.git_init()
    original(run, listed=listed)
    write(done(run, COPY) / "transcript.md", ANEW)


@pytest.mark.parametrize("listed, read_now", [(False, [NAME, COPY]), (True, [])],
                         ids=["original-unfinished", "original-listed"])
def test_a_copy_is_a_repeat_only_of_an_accounted_original(run, listed, read_now):
    left_by_a_crash(run, listed=listed)
    run.begin()
    assert sorted(run.w.owe("process", "self-review")) == read_now


@pytest.mark.parametrize("listed", [False, True], ids=["original-unfinished", "original-listed"])
def test_settle_lists_no_copy_of_an_unfinished_original(run, listed):
    left_by_a_crash(run, listed=listed)
    settle(run)
    assert len(rows_of_repeats(run)) == int(listed)
    run.begin()
    assert sorted(run.w.owe("process", "self-review")) == ([] if listed else [NAME, COPY])


# --- item names are compared without case ------------------------------------------

CASES = [("Evening-Walk", "evening-walk"), ("Прогулка-вечером", "прогулка-вечером")]


def repeats_in(run) -> list:
    return [p.name for p in done(run).iterdir() if "__again-" in p.name]


@pytest.mark.parametrize("kept, came", CASES, ids=["latin", "cyrillic"])
def test_a_name_in_other_case_is_a_repeat(run, kept, came):
    original(run, kept)
    arrives(run, came)
    run.begin()
    assert run.w.owe("process", "self-review") == []
    settle(run)
    assert not inbox(run, came).exists()
    (copy,) = repeats_in(run)
    assert copy.lower().startswith(f"{came}__again-".lower())
    assert read(done(run, kept) / "transcript.md") == SAID


@pytest.mark.parametrize("row, a_repeat", [("evening-walk", True), ("evening-talk", False)])
def test_a_row_in_other_case_accounts_for_the_original(run, row, a_repeat):
    original(run, "Evening-Walk", listed=False)
    run.w.append(PROCESSED, f"| _sources/processed/voice-notes/{row}/transcript.md | x.md | 2026-01-02 |")
    arrives(run, "Evening-Walk")
    settle(run)
    assert len(repeats_in(run)) == int(a_repeat)
    assert inbox(run, "Evening-Walk").exists() is not a_repeat


@pytest.mark.parametrize("row, finished", [("evening-walk", True), ("evening-talk", False)])
def test_the_sources_step_reads_a_row_in_other_case(run, row, finished):
    run.drop("Evening-Walk")
    run.begin()
    run.transcript("Evening-Walk")
    run.path_of = lambda name: f"_sources/processed/voice-notes/{row}/transcript.md"
    run.finish()
    run.w.owe_rest("process")
    verdict = run.w.verify("process")
    if finished:
        verdict.complete()
    else:
        verdict.incomplete("Evening-Walk", step="sources")
