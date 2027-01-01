"""`repeated_uploads.py take`: an inbox item a run reads although its name is taken."""

from __future__ import annotations

import re

import pytest

from tests.step_checks_fixtures import make_world, matcher, read, self_review, write  # type: ignore # noqa: F401
from tests.test_repeated_uploads import ANEW, NAME, SAID, arrives, command, done, inbox, items, moved, original, run, settle  # type: ignore # noqa: E501,F401

ASKED = f"_sources/inbox/voice-notes/{NAME}/transcript.md"


def take(run, path=ASKED, locked=True):
    lock = run.w.base / "_sources/.processing.lock"
    if locked:
        write(lock, "test\n")
    try:
        return command(run, "take", "--lock", "process", "--file", path)
    finally:
        if lock.exists():
            lock.unlink()


def test_a_free_name_is_kept(run):
    arrives(run)
    assert take(run).stdout.split() == [f"_sources/processed/voice-notes/{NAME}/transcript.md"]
    assert not inbox(run).exists() and read(done(run, NAME) / "transcript.md") == SAID


@pytest.mark.parametrize("text, same", [(ANEW, False), (SAID, True)], ids=["other", "same"])
def test_a_taken_name_overwrites_nothing(run, text, same):
    original(run, listed=False)
    arrives(run, text=text)
    said = take(run).stdout.splitlines()
    (name,) = moved(run)
    assert said[0] == f"_sources/processed/voice-notes/{name}/transcript.md"
    assert said[1:] == ([f"same as _sources/processed/voice-notes/{NAME}"] if same else [])
    assert read(done(run, name) / "transcript.md") == text and read(done(run, NAME) / "transcript.md") == SAID


def test_without_the_lock_or_the_item_nothing_moves(run):
    arrives(run)
    assert take(run, locked=False).returncode == 3
    assert take(run, "_sources/inbox/voice-notes/nothing/transcript.md").returncode == 2
    assert inbox(run).is_dir()


@pytest.mark.parametrize("listed", [True, False], ids=["asked-for", "original-unfinished"])
def test_a_run_answers_for_the_copy_it_read_under_its_new_name(run, listed):
    original(run, listed=listed)
    arrives(run, text=ANEW)
    run.begin(*([f"file={ASKED}"] if listed else []))
    assert run.w.owe("process", "self-review") == [NAME]
    run.w.owe("process", "matcher")
    path = take(run).stdout.strip()
    run.answer("self-review", NAME, self_review())
    run.answer("matcher", NAME, matcher(["drip_irrigation"]))
    # The concept is one the matcher did not return: the check has to see this note, by its new source.
    note = run.w.record("20260102-meeting-garden", concepts=["mulch"], source=path)
    run.records.append(note)
    run.path_of = lambda name: path
    run.sources.append(NAME)
    run.finish()
    run.w.owe_rest("process")
    run.w.verify("process").incomplete(NAME, step="matcher")
    note.write_text(read(note).replace("mulch", "drip_irrigation"), encoding="utf-8")
    run.w.verify("process").complete()


def test_a_question_shows_only_the_copies_nobody_has_read(run):
    original(run)
    arrives(run, text=ANEW)
    settle(run)
    (first,) = moved(run)
    run.w.record("20260102-meeting-garden", source=f"_sources/processed/voice-notes/{first}/transcript.md")
    arrives(run, text=ANEW + "And mulch.\n")
    settle(run)
    (item,) = items(run)
    second = next(name for name in moved(run) if name != first)
    text = "\n".join(item.lines)
    assert re.search(re.escape(second), text) and first not in text


FOLDER = f"_sources/inbox/voice-notes/{NAME}"


@pytest.mark.parametrize("path", [f"{FOLDER}/missing.md", f"{FOLDER}/transcript_with_summary.md"],
                         ids=["no-such-file", "other-variant"])
def test_a_file_that_is_not_there_moves_nothing(run, path):
    arrives(run)
    result = take(run, path)
    assert result.returncode == 2, result.stdout + result.stderr
    assert inbox(run).is_dir() and not done(run, NAME).exists()


def test_a_companion_asked_for_is_that_file_or_nothing(run):
    arrives(run, summary="Summary: evening.\n")
    result = take(run, f"{FOLDER}/summary.md")
    if result.returncode:
        assert result.returncode == 2 and inbox(run).is_dir()
    else:
        assert result.stdout.splitlines()[0] == f"_sources/processed/voice-notes/{NAME}/summary.md"


@pytest.mark.parametrize("path", [FOLDER, f"{FOLDER}/"], ids=["bare", "trailing-slash"])
def test_a_folder_path_takes_the_recording(run, path):
    arrives(run)
    assert take(run, path).stdout.split() == [f"_sources/processed/voice-notes/{NAME}/transcript.md"]


def test_a_run_is_not_begun_for_a_file_that_is_not_there(run):
    arrives(run)
    result = run.w.steps("begin", "process", "--mode", f"file={FOLDER}/missing.md")
    assert result.returncode != 0, result.stdout
    assert "missing.md" in result.stdout + result.stderr


def test_a_run_is_begun_for_a_folder_path(run):
    arrives(run)
    run.begin(f"file={FOLDER}/")
    assert run.w.owe("process", "self-review") == [NAME]


def test_after_take_an_unfinished_original_and_its_copy_are_both_owed(run):
    run.w.git_init()
    original(run, listed=False)
    arrives(run, text=ANEW)
    path = take(run).stdout.strip()         # and the run stopped here
    run.begin()
    assert sorted(run.w.owe("process", "self-review")) == [NAME, path.split("/")[3]]


@pytest.mark.parametrize("came, aside", [("evening-walk", True), ("evening-talk", False)])
def test_take_sees_a_name_taken_in_other_case(run, came, aside):
    original(run, "Evening-Walk", listed=False)
    arrives(run, came, text=ANEW)
    said = take(run, f"_sources/inbox/voice-notes/{came}/transcript.md").stdout.strip()
    assert ("__again-" in said) is aside, said
    assert read(done(run, "Evening-Walk") / "transcript.md") == SAID
    assert read(run.w.base / said) == ANEW
