"""The one standing question `roles_run.py log` keeps about a role.

Two equal bad outcomes in a row raise it, the next one refreshes it, a good run
closes it. Everything is asked through the command the runner calls after every
role, on a real queue file.
"""

from __future__ import annotations

import datetime as dt

import pytest

from tests.step_checks_fixtures import (  # type: ignore # noqa: F401
    OTHER_BASE, RolesRun, iso, make_world, read, write,
)

ROLE = "gardener"
TYPES = {"degraded": "role-repeated-degradation", "error": "role-repeated-error"}
NIGHTS = [dt.datetime(2026, 1, n, 5, 7, 11, tzinfo=dt.timezone.utc) for n in range(2, 9)]
BEGIN, END = "<!-- standing:begin -->", "<!-- standing:end -->"

OLD_ITEM = """### 2025-12-20 — role-repeated-degradation: gardener degraded two runs in a row

**Type:** role-repeated-degradation
**Subject:** gardener
**Source:** roles/gardener 2025-12-20T05:07:11Z
**Suggested action:** fix-role
**Confidence tier:** surfaced
**Applied:** no

**Context:** An older question, written by hand; the owner added: ask Vera first.

---
"""


class Queue:
    def __init__(self, world):
        self.runs = RolesRun(world)
        self.path = world.state / "CLARIFICATIONS.md"
        self.archive_path = world.state / "CLARIFICATIONS_ARCHIVE.md"
        self.runs.role(ROLE)
        self.night = 0

    def log(self, *outcomes: str, role: str = ROLE) -> None:
        for outcome in outcomes:
            self.runs.log(role, outcome, note=self.note(self.night), when=NIGHTS[self.night])
            self.night += 1

    @staticmethod
    def note(night: int) -> str:
        return f"насос молчит, ночь {night}"

    @staticmethod
    def blocks(path, kind: str, role: str = ROLE) -> list:
        text = read(path) if path.exists() else ""
        found = ["### " + part for part in text.split("\n### ")[1:]]
        return [b for b in found if f"**Type:** {kind}\n" in b and f"**Subject:** {role}\n" in b]

    def items(self, outcome: str = "degraded", role: str = ROLE) -> list:
        return self.blocks(self.path, TYPES[outcome], role)

    def archived(self, outcome: str = "degraded") -> list:
        return self.blocks(self.archive_path, TYPES[outcome])

    def add_old_item(self) -> None:
        text = read(self.path)
        assert "## Open Items\n" in text, "fixture: the queue has no open section"
        write(self.path, text.replace("## Open Items\n", f"## Open Items\n\n{OLD_ITEM}", 1))


@pytest.fixture
def queue(make_world):
    return Queue(make_world())


@pytest.mark.parametrize("outcome", ["degraded", "error"])
def test_two_equal_outcomes_raise_one_question(queue, outcome):
    queue.log("ok", outcome, outcome)
    items = queue.items(outcome)
    assert len(items) == 1
    inside = items[0].split(BEGIN)[1].split(END)[0]
    for night in (1, 2):
        assert queue.note(night) in inside
        assert iso(NIGHTS[night]) in inside
    assert "fix-role" in items[0]


@pytest.mark.parametrize("outcomes", [
    ["degraded"], ["error"], ["degraded", "error"], ["error", "degraded"],
    ["degraded", "ok", "degraded"], ["error", "idle", "error"], ["ok", "ok"], ["idle", "idle"]])
def test_anything_else_raises_none(queue, outcomes):
    queue.log(*outcomes)
    assert not queue.items("degraded") and not queue.items("error")


def test_two_roles_with_one_bad_night_each_are_not_a_repetition(queue):
    queue.runs.role("librarian")
    queue.log("degraded")
    queue.log("degraded", role="librarian")
    assert not queue.items() and not queue.items(role="librarian")


@pytest.mark.parametrize("outcome", ["degraded", "error"])
def test_the_third_night_refreshes_the_same_question(queue, outcome):
    queue.log(outcome, outcome, outcome)
    items = queue.items(outcome)
    assert len(items) == 1
    for night in (1, 2):
        assert queue.note(night) in items[0]
        assert iso(NIGHTS[night]) in items[0]
    assert iso(NIGHTS[0])[:10] in items[0], "since when it has been going on"


def test_a_refresh_leaves_what_the_owner_wrote(queue):
    queue.log("degraded", "degraded")
    mine = "\n\n> Моё: сначала спросить Веру.  \n"
    assert END in read(queue.path)
    write(queue.path, read(queue.path).replace(END, END + mine, 1))
    queue.log("degraded")
    items = queue.items()
    assert len(items) == 1
    assert mine in items[0] and queue.note(2) in items[0]


@pytest.mark.parametrize("bad", ["degraded", "error"])
@pytest.mark.parametrize("good", ["ok", "idle"])
def test_a_good_run_closes_the_question_with_the_owners_words(queue, bad, good):
    queue.log(bad, bad)
    write(queue.path, read(queue.path).replace(END, END + "\n\nMy remark.\n", 1))
    queue.log(good)
    assert not queue.items(bad)
    archived = queue.archived(bad)
    assert len(archived) == 1
    for part in ("My remark.", queue.note(1), "**Applied:**", "**Resolution-action:**",
                 "**Rationale:**"):
        assert part in archived[0]


def test_an_open_degraded_question_stays_when_the_role_starts_to_fail(queue):
    queue.log("degraded", "degraded", "error")
    assert len(queue.items("degraded")) == 1 and not queue.items("error")
    queue.log("error")
    assert len(queue.items("degraded")) == 1 and len(queue.items("error")) == 1
    queue.log("ok")
    for outcome in ("degraded", "error"):
        assert not queue.items(outcome)
        assert len(queue.archived(outcome)) == 1


def test_it_can_be_raised_again_after_it_was_closed(queue):
    queue.log("degraded", "degraded", "ok", "degraded")
    assert not queue.items()
    queue.log("degraded")
    assert len(queue.items()) == 1
    assert len(queue.archived()) == 1


def test_a_good_run_of_one_role_leaves_the_question_of_another(queue):
    queue.runs.role("librarian")
    queue.log("degraded", "degraded")
    queue.log("ok", role="librarian")
    assert len(queue.items()) == 1


def test_an_old_unmarked_item_stays_and_a_marked_one_stands_beside_it(queue):
    queue.add_old_item()
    queue.log("degraded", "degraded")
    assert OLD_ITEM in read(queue.path)
    assert len(queue.items()) == 2
    queue.log("degraded")
    assert len(queue.items()) == 2
    queue.log("ok")
    assert len(queue.items()) == 1
    assert OLD_ITEM in read(queue.path)
    assert OLD_ITEM.splitlines()[0] not in read(queue.archive_path)


def test_a_good_run_does_not_touch_an_old_unmarked_item(queue):
    queue.add_old_item()
    before = queue.path.read_bytes()
    queue.log("ok")
    assert queue.path.read_bytes() == before


def test_a_missing_queue_file_is_created(queue):
    queue.path.unlink()
    queue.log("degraded", "degraded")
    assert queue.path.exists() and "## Open Items" in read(queue.path)
    assert len(queue.items()) == 1


def test_in_a_base_with_another_name(make_world):
    queue = Queue(make_world(OTHER_BASE, processes=True))
    queue.log("degraded", "degraded")
    assert len(queue.items()) == 1
    queue.log("ok")
    assert not queue.items()
