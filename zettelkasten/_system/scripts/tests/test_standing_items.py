"""Tests for `standing_items.py` — one open question per type and subject.

A pipeline that raises the same condition every night must keep one question
current instead of adding another, and must never touch what the owner wrote
into it. Real queue files in temporary bases; every subject is invented.
"""

from __future__ import annotations

import importlib
import inspect
import re

import pytest

from tests.lint_scans_fixtures import (
    ARCHIVE, QUEUE, day, item_text, open_items, put, queue_items, queue_text, resolved_text,
)

BEGIN, END = "<!-- standing:begin -->", "<!-- standing:end -->"
KIND = "orphan-file"
OWN = "Спросить Веру -- [[lamp]]   \n\tвторая строка <!-- мой комментарий -->\n"


def body(text: str) -> str:
    return (f"**Source:** lint\n**Suggested action:** dismiss\n**Confidence tier:** surfaced\n\n"
            f"**Context:** {text}")


@pytest.fixture
def si():
    try:
        return importlib.import_module("standing_items")
    except ImportError as exc:
        pytest.fail(f"standing_items.py does not exist yet: {exc}")


@pytest.fixture(params=["notes-base", "мои заметки"])
def root(tmp_path, request):
    base = tmp_path / request.param
    put(base / QUEUE, queue_text(item_text("process-compatibility", "neighbour", context="Не трогать.")))
    put(base / ARCHIVE, "# Clarifications Archive\n\n---\n\n## Resolved Items\n\n"
                        + resolved_text("orphan-note", "long closed", action="dismiss"))
    return base


def read(root, rel: str = QUEUE) -> str:
    return (root / rel).read_bytes().decode("utf-8")


def with_own_words(root) -> str:
    """The owner adds a note below the engine's text; returns the queue as it now stands."""
    text = read(root)
    assert text.count(END + "\n") == 1
    put(root / QUEUE, text.replace(END + "\n", END + "\n" + OWN))
    return read(root)


def outside(text: str) -> tuple:
    head, rest = text.split(BEGIN, 1)
    return head, rest.split(END, 1)[1]


# --- the signature the callers are written against ---

def test_the_functions_take_what_the_contract_says(si):
    assert list(inspect.signature(si.upsert).parameters)[:5] == ["root", "type", "subject", "body", "date"]
    assert list(inspect.signature(si.close).parameters)[:5] == ["root", "type", "subject", "rationale", "action"]
    assert list(inspect.signature(si.is_suppressed).parameters)[:3] == ["root", "type", "subject"]


# --- add ---

def test_a_new_question_is_added_among_the_open_ones(si, root):
    neighbour = open_items(read(root))[0]["text"]
    assert si.upsert(root, KIND, "лампа-1", body("Two notes."), day(0)) == "added"
    items = open_items(read(root), KIND)
    assert [i["subject"] for i in items] == ["лампа-1"]
    item = items[0]["text"]
    assert item.index(BEGIN) < item.index("Two notes.") < item.index(END)
    assert day(0) in item.split("\n", 1)[0]
    assert neighbour in read(root)


def test_the_same_call_twice_leaves_one_question(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(0))
    before = read(root)
    assert si.upsert(root, KIND, "lamp", body("Two notes."), day(0)) == "unchanged"
    assert read(root) == before


def test_another_day_alone_is_no_reason_to_write(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(1))
    before = read(root)
    assert si.upsert(root, KIND, "lamp", body("Two notes."), day(0)) == "unchanged"
    assert read(root) == before


def test_type_and_subject_together_make_the_question(si, root):
    for kind, subject in ((KIND, "lamp"), (KIND, "lamp-2"), ("orphan-note", "lamp")):
        assert si.upsert(root, kind, subject, body("Text."), day(0)) == "added"
    assert sorted((i["type"], i["subject"]) for i in open_items(read(root)) if i["subject"] != "neighbour") == [
        (KIND, "lamp"), (KIND, "lamp-2"), ("orphan-note", "lamp")]


def test_a_resolved_question_does_not_count_as_open(si, root):
    put(root / QUEUE, queue_text(resolved=resolved_text(KIND, "lamp", action="dismiss")))
    assert si.upsert(root, KIND, "lamp", body("Again."), day(0)) == "added"
    assert len(open_items(read(root), KIND)) == 1


def test_an_example_in_a_code_fence_is_not_a_question(si, root):
    example = f"```markdown\n### {day(1)} — {KIND}: lamp\n\n**Type:** {KIND}\n**Subject:** lamp\n```\n\n"
    put(root / QUEUE, queue_text(example))
    assert si.upsert(root, KIND, "lamp", body("Real."), day(0)) == "added"
    assert example in read(root)
    assert len(open_items(read(root), KIND)) == 1


def test_a_missing_queue_file_is_created_with_its_sections(si, tmp_path):
    root = tmp_path / "новая база"
    root.mkdir()
    assert si.upsert(root, KIND, "lamp", body("First ever."), day(0)) == "added"
    lines = read(root).split("\n")
    assert lines.count("## Open Items") == 1
    assert len(open_items(read(root), KIND)) == 1


# --- refresh ---

def test_a_refresh_replaces_the_engines_text_and_keeps_the_owners(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(1))
    before = with_own_words(root)
    assert si.upsert(root, KIND, "lamp", body("Seven notes."), day(0)) == "refreshed"
    after = read(root)
    assert "Seven notes." in after and "Two notes." not in after
    assert outside(after) == outside(before)
    assert OWN in after


def test_a_refresh_touches_only_its_own_question(si, root):
    si.upsert(root, KIND, "lamp", body("About the lamp."), day(0))
    si.upsert(root, KIND, "chair", body("About the chair."), day(0))
    chair = next(i["text"] for i in open_items(read(root), KIND) if i["subject"] == "chair")
    assert si.upsert(root, KIND, "lamp", body("About two lamps."), day(0)) == "refreshed"
    assert next(i["text"] for i in open_items(read(root), KIND) if i["subject"] == "chair") == chair
    assert "Не трогать." in read(root)


# --- an item from before the markers ---

def test_an_older_question_is_left_alone_and_counts_as_open(si, root):
    put(root / QUEUE, queue_text(item_text(KIND, "lamp", ago=40, context="Старый вопрос.")))
    before = read(root)
    assert si.upsert(root, KIND, "lamp", body("Newer."), day(0)) == "unchanged"
    assert si.close(root, KIND, "lamp", "Done.", "dismiss") is False
    assert read(root) == before


@pytest.mark.parametrize("kind", ["role-repeated-degradation", "role-repeated-error"])
def test_a_role_question_stands_beside_the_older_ones(si, root, kind):
    old = item_text(kind, "gardener", ago=40, context="Первый.") + item_text(kind, "gardener", ago=30,
                                                                           context="Второй.")
    put(root / QUEUE, queue_text(old))
    assert si.upsert(root, kind, "gardener", body("Two nights."), day(1)) == "added"
    assert si.upsert(root, kind, "gardener", body("Three nights."), day(0)) == "refreshed"
    text = read(root)
    assert old in text and len(open_items(text, kind)) == 3 and text.count(BEGIN) == 1
    assert si.close(root, kind, "gardener", "The last run was clean.", "fix-role") is True
    assert old in read(root) and len(open_items(read(root), kind)) == 2


# --- close ---

def test_closing_moves_the_whole_block_with_the_reason(si, root):
    earlier = read(root, ARCHIVE)
    si.upsert(root, KIND, "лампа", body("Two notes."), day(0))
    with_own_words(root)
    assert si.close(root, KIND, "лампа", "Both notes are linked now.", "dismiss") is True
    assert open_items(read(root), KIND) == []
    assert "Не трогать." in read(root) and OWN not in read(root)
    archived = [i for i in queue_items(read(root, ARCHIVE)) if i["type"] == KIND]
    assert [(i["section"], i["subject"]) for i in archived] == [("## Resolved Items", "лампа")]
    block = archived[0]["text"] + "\n"
    assert OWN in block and "Two notes." in block
    for field, value in (("Applied", "yes"), ("Resolution-action", "dismiss"),
                         ("Rationale", "Both notes are linked now.")):
        assert re.search(rf"^\*\*{field}:\*\* {re.escape(value)}$", block, re.M), field
    assert "long closed" in read(root, ARCHIVE) and earlier.split("## Resolved Items")[0] in read(root, ARCHIVE)


def test_closing_what_is_not_open_changes_nothing(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(0))
    before = read(root), read(root, ARCHIVE)
    assert si.close(root, KIND, "chair", "No such thing.", "dismiss") is False
    assert (read(root), read(root, ARCHIVE)) == before


def test_closing_without_an_archive_file_creates_it(si, root):
    (root / ARCHIVE).unlink()
    si.upsert(root, KIND, "lamp", body("Two notes."), day(0))
    assert si.close(root, KIND, "lamp", "Done.", "dismiss") is True
    assert [i["section"] for i in queue_items(read(root, ARCHIVE))] == ["## Resolved Items"]


def test_a_question_that_cannot_be_archived_stays_in_the_queue(si, root):
    """Stopped between the two files, a base may hold the question twice, never nowhere."""
    si.upsert(root, KIND, "lamp", body("Two notes."), day(0))
    was = with_own_words(root)
    (root / ARCHIVE).unlink()
    (root / ARCHIVE).mkdir()
    with pytest.raises(OSError):
        si.close(root, KIND, "lamp", "Done.", "dismiss")
    assert read(root) == was
    (root / ARCHIVE).rmdir()
    assert si.close(root, KIND, "lamp", "Done.", "dismiss") is True
    assert open_items(read(root), KIND) == [] and OWN in read(root, ARCHIVE)


def test_a_closed_question_can_be_raised_again(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(1))
    si.close(root, KIND, "lamp", "Done.", "dismiss")
    assert si.upsert(root, KIND, "lamp", body("One more."), day(0)) == "added"
    assert len(open_items(read(root), KIND)) == 1


# --- line endings ---

def test_a_crlf_queue_is_read_and_written_back_with_lf(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(1))
    lf = with_own_words(root)
    put(root / QUEUE, lf.replace("\n", "\r\n"))
    assert si.upsert(root, KIND, "lamp", body("Seven notes."), day(0)) == "refreshed"
    after = read(root)
    assert "\r" not in after
    assert outside(after) == outside(lf) and "Seven notes." in after


def test_a_crlf_question_is_closed_into_an_lf_archive(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(0))
    for rel in (QUEUE, ARCHIVE):
        put(root / rel, read(root, rel).replace("\n", "\r\n"))
    assert si.close(root, KIND, "lamp", "Done.", "dismiss") is True
    assert "\r" not in read(root) + read(root, ARCHIVE)
    assert len([i for i in queue_items(read(root, ARCHIVE)) if i["type"] == KIND]) == 1


# --- suppression ---

@pytest.mark.parametrize("home", [QUEUE, ARCHIVE])
@pytest.mark.parametrize("until,expected", [("2099-01-01", True), ("2026-01-01", False)])
def test_a_suppression_holds_until_its_date(si, root, until, expected, home):
    put(root / home, queue_text(resolved=resolved_text(
        KIND, "lamp", action="suppress-until", payload=f'date: {until}, reason: "later"')))
    assert bool(si.is_suppressed(root, KIND, "lamp")) is expected
    assert not si.is_suppressed(root, KIND, "lamp-2")
    assert not si.is_suppressed(root, "orphan-note", "lamp")


@pytest.mark.parametrize("home", [QUEUE, ARCHIVE])
@pytest.mark.parametrize("until,quiet", [("2099-01-01", True), ("2026-01-01", False), ("2099-13-45", False),
                                         ("later", False)], ids=["ahead", "past", "no-such-day", "no-date"])
def test_nothing_is_raised_before_the_date_the_owner_named(si, root, until, quiet, home):
    put(root / home, queue_text(resolved=resolved_text(
        KIND, "lamp", action="suppress-until", payload=f'date: {until}, reason: "later"')))
    was = read(root), read(root, ARCHIVE)
    said = si.upsert(root, KIND, "lamp", body("Two notes."), day(0))
    if quiet:
        assert said not in ("added", "refreshed") and (read(root), read(root, ARCHIVE)) == was
    else:
        assert said == "added"
    assert len(open_items(read(root), KIND)) == (0 if quiet else 1)
    assert si.upsert(root, KIND, "lamp-2", body("Two notes."), day(0)) == "added"
    assert si.upsert(root, "orphan-note", "lamp", body("Two notes."), day(0)) == "added"


def test_an_open_question_is_kept_current_under_a_suppression(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(1))
    put(root / ARCHIVE, read(root, ARCHIVE) + resolved_text(
        KIND, "lamp", action="suppress-until", payload='date: 2099-01-01, reason: "later"'))
    assert si.upsert(root, KIND, "lamp", body("Seven notes."), day(0)) == "refreshed"
    items = open_items(read(root), KIND)
    assert len(items) == 1 and "Seven notes." in items[0]["text"]


def test_an_open_question_is_not_a_suppression(si, root):
    si.upsert(root, KIND, "lamp", body("Two notes."), day(0))
    assert not si.is_suppressed(root, KIND, "lamp")


def test_a_base_without_a_queue_suppresses_nothing(si, tmp_path):
    assert not si.is_suppressed(tmp_path, KIND, "lamp")
