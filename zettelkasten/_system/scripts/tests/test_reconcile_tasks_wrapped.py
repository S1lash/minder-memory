"""A note's task that continues on indented lines is one item, its id included."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_reconcile_tasks_assignee import _base, _report  # type: ignore

WRAPPED = "- [ ] **@tarin-quill** Send the seed list\n  to the neighbours by the pond ^task-seeds"
LISTED = "- [ ] **@tarin-quill** Send the seed list ^task-seeds"


def _orphans(base: Path) -> dict:
    return {each["task_id"]: each for each in _report(base)["orphans"]}


@pytest.mark.parametrize("body", [
    pytest.param(WRAPPED, id="second-line"),
    pytest.param(WRAPPED.replace(" ^task-seeds", "\n  before the frost ^task-seeds"), id="third-line"),
    pytest.param(WRAPPED.replace("\n  ", "\n\t"), id="tab-indent"),
])
def test_a_wrapped_id_is_an_orphan_when_the_aggregate_lacks_it(tmp_path, body):
    orphans = _orphans(_base(tmp_path, {"n1": body}, waiting=""))
    assert list(orphans) == ["task-seeds"]
    assert orphans["task-seeds"]["note_id"] == "n1"
    text = orphans["task-seeds"]["text"]
    assert "Send the seed list" in text and "by the pond" in text and "^" not in text


def test_a_wrapped_id_is_not_dangling(tmp_path):
    report = _report(_base(tmp_path, {"n1": WRAPPED}, waiting=LISTED))
    assert report["dangling_active"] == []
    assert report["orphans"] == []


def test_a_crlf_note_is_read_the_same(tmp_path):
    base = _base(tmp_path, {"n1": WRAPPED}, waiting="")
    note = base / "_records/meetings/n1.md"
    note.write_bytes(note.read_bytes().replace(b"\n", b"\r\n"))
    assert list(_orphans(base)) == ["task-seeds"]


def test_the_executor_of_a_wrapped_item_is_read(tmp_path):
    plain = "- [ ] **@Тарин** Send the seed list — [[n1]] ^task-seeds"
    behind = _report(_base(tmp_path, {"n1": WRAPPED}, waiting=plain))["assignee_behind"]
    assert [(each["task_id"], each["person"]) for each in behind] == [("task-seeds", "tarin-quill")]


@pytest.mark.parametrize("tail", [
    pytest.param("\n- The packets came in ^task-other", id="next-bullet"),
    pytest.param("\n\n  The packets came in ^task-other", id="empty-line"),
    pytest.param("\nThe packets came in ^task-other", id="unindented-line"),
    pytest.param("\r\n\r\n  The packets came in ^task-other", id="empty-line-crlf"),
])
def test_what_ends_an_item_keeps_a_later_id_out_of_it(tmp_path, tail):
    other = "- [ ] Count the packets ^task-other"
    report = _report(_base(tmp_path, {"n1": "- [ ] Send the seed list" + tail}, waiting=other))
    assert report["orphans"] == []
    assert report["dangling_active"] == ["task-other"]


def test_a_nested_child_with_its_own_id_is_its_own_task(tmp_path):
    body = WRAPPED + "\n  - [ ] **@ruta-vale** Label the packets ^task-labels"
    orphans = _orphans(_base(tmp_path, {"n1": body}, waiting=""))
    assert sorted(orphans) == ["task-labels", "task-seeds"]
    assert "Label" not in orphans["task-seeds"]["text"]
    assert "seed list" not in orphans["task-labels"]["text"]
    plain = "- [ ] **@Тарин** Send the seed list — [[n1]] ^task-seeds"
    behind = _report(_base(tmp_path / "again", {"n1": body}, waiting=plain))["assignee_behind"]
    assert [each["person"] for each in behind] == ["tarin-quill"], "the child's executor is not the parent's"


def test_a_child_does_not_give_its_id_to_a_parent_without_one(tmp_path):
    body = "- [ ] Prepare the beds\n  - [ ] Label the packets ^task-labels"
    orphans = _orphans(_base(tmp_path, {"n1": body}, waiting=""))
    assert list(orphans) == ["task-labels"]
    assert "Prepare" not in orphans["task-labels"]["text"]
