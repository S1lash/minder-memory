"""An executor the aggregate still calls by a plain name, and the dangling count of A.6.1."""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import pytest

import reconcile_tasks as rt  # type: ignore

from tests.lint_scans_fixtures import LintBase  # type: ignore

PEOPLE = ("# People Registry\n\n## People\n\n"
          "| ID | Name | Role | Org | Profile | Mentions | Last |\n|---|---|---|---|---|---|---|\n"
          "| tarin-quill | Тарин Квилл | | | | 1 | 2026-10-01 |\n"
          "| ruta-vale | Рута Вейл | | | | 1 | 2026-10-01 |\n")
PLAIN = "- [ ] **@Тарин** Send the seed list — [[n1]] ^task-seeds"
NAMED = "- [ ] **@tarin-quill** Send the seed list ^task-seeds"


def _base(tmp: Path, notes: dict, waiting: str = PLAIN, *, stale: str = "", eol: str = "\n",
          lock: bool = True) -> Path:
    base = Path(tmp) / "zettelkasten"
    files = {f"_records/meetings/{name}.md": f"# {name}\n\n{body}\n" for name, body in notes.items()}
    files["3_resources/people/PEOPLE.md"] = PEOPLE
    files["_system/TASKS.md"] = ("# Tasks\n\n## Action\n\n## Waiting\n\n### Garden\n\n"
                                 f"{waiting}\n\n## Delegate\n\n## Stale\n\n{stale}\n")
    if lock:
        files["_sources/.processing.lock"] = "2026-10-08 — test\n"
    for rel, text in files.items():
        path = base / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        data = text.replace("\n", eol) if rel == "_system/TASKS.md" else text
        path.write_bytes(data.encode("utf-8"))
    return base


def _report(base: Path) -> dict:
    return rt.reconcile(base, base / "_system/TASKS.md")


def _apply(base: Path):
    try:
        return rt.main(["--base", str(base), "--apply", "--lock", "process"])
    except SystemExit as stop:
        return stop.code


def _tasks_bytes(base: Path) -> bytes:
    return (base / "_system/TASKS.md").read_bytes()


@pytest.mark.parametrize("waiting, notes", [
    pytest.param(PLAIN, {"n1": NAMED}, id="one-note"),
    pytest.param(PLAIN, {"n1": NAMED, "n2": NAMED}, id="record-and-derived-note"),
    pytest.param("- [ ] **@Тарин Квилл** Send the seed list ^task-seeds — `n1`", {"n1": NAMED},
                 id="two-word-name-and-anchor-first"),
])
def test_report_names_a_line_whose_person_the_notes_already_know(tmp_path, waiting, notes):
    base = _base(tmp_path, notes, waiting)
    before = _tasks_bytes(base)
    behind = _report(base)["assignee_behind"]
    assert len(behind) == 1
    said = json.dumps(behind, ensure_ascii=False)
    assert "task-seeds" in said and "tarin-quill" in said
    assert _tasks_bytes(base) == before, "the report writes nothing"


@pytest.mark.parametrize("waiting, notes", [
    pytest.param(PLAIN + " ^task-bulbs", {"n1": NAMED, "n2": "- [ ] **@tarin-quill** Bulbs ^task-bulbs"},
                 id="two-ids-on-the-line"),
    pytest.param(PLAIN, {"n1": NAMED, "n2": NAMED.replace("tarin-quill", "ruta-vale")}, id="notes-disagree"),
    pytest.param(PLAIN, {"n1": "- [ ] **@Тарин** Send the seed list ^task-seeds"}, id="note-has-a-plain-name"),
    pytest.param(PLAIN, {"n1": NAMED, "n2": "- [ ] **@Тарин** Send the seed list ^task-seeds"},
                 id="one-note-still-plain"),
    pytest.param(PLAIN, {"n1": NAMED, "n2": "- [ ] Send the seed list ^task-seeds"},
                 id="one-note-names-nobody"),
    pytest.param(PLAIN, {"n1": NAMED.replace("tarin-quill", "nobody-here")}, id="not-in-the-registry"),
    pytest.param(NAMED.replace("tarin-quill", "ruta-vale"), {"n1": NAMED}, id="line-names-a-person-already"),
])
def test_report_and_apply_leave_an_unsettled_line(tmp_path, waiting, notes):
    base = _base(tmp_path, notes, waiting)
    before = _tasks_bytes(base)
    assert _report(base)["assignee_behind"] == []
    assert _apply(base) == 0
    assert _tasks_bytes(base) == before


def test_a_line_under_stale_is_the_owners(tmp_path):
    base = _base(tmp_path, {"n1": NAMED}, waiting="", stale=PLAIN)
    before = _tasks_bytes(base)
    assert _report(base)["assignee_behind"] == []
    assert _apply(base) == 0
    assert _tasks_bytes(base) == before


OTHER = "- [ ] **@tarin-quill** Order the bulbs ^task-seeds"
UNLINKED = PLAIN.replace(" — [[n1]]", "")


@pytest.mark.parametrize("waiting, notes, applied", [
    pytest.param(PLAIN, {"n1": "nothing", "n2": OTHER}, False, id="the-task-has-left-its-note"),
    pytest.param(PLAIN, {"n2": NAMED}, False, id="same-words-in-a-note-it-does-not-link"),
    pytest.param(UNLINKED, {"n2": OTHER}, False, id="no-link-and-other-words"),
    pytest.param(UNLINKED, {"n2": NAMED}, True, id="no-link-and-the-same-words"),
    pytest.param(PLAIN, {"n1": OTHER}, True, id="its-own-note-words-it-anew"),
    pytest.param(PLAIN.replace("[[n1]]", "[[_records/meetings/n1|that day]]"), {"n1": NAMED}, True, id="path-and-label"),
    pytest.param(PLAIN.replace("[[n1]]", "`n1.md`"), {"n1": NAMED}, True, id="file-name"),
])
def test_only_a_note_of_the_line_says_who_its_task_is_for(tmp_path, waiting, notes, applied):
    """The id of a task is unique within its file: another note may use it for another task."""
    base = _base(tmp_path, notes, waiting)
    before = _tasks_bytes(base)
    assert len(_report(base)["assignee_behind"]) == applied
    assert _apply(base) == 0
    assert _tasks_bytes(base) == (before.replace("**@Тарин**".encode(), b"**@tarin-quill**") if applied else before)


@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_apply_replaces_that_one_token_and_nothing_else(tmp_path, eol):
    other = "- [ ] **@Тарин** Water the ferns ^task-ferns"
    base = _base(tmp_path, {"n1": NAMED, "n2": other}, PLAIN + "\n" + other, stale=PLAIN.replace(
        "task-seeds", "task-old"), eol=eol)
    before = _tasks_bytes(base)
    assert _apply(base) == 0
    expected = before.replace("**@Тарин** Send".encode(), b"**@tarin-quill** Send", 1)
    assert _tasks_bytes(base) == expected
    assert _report(base)["assignee_behind"] == []
    assert _apply(base) == 0 and _tasks_bytes(base) == expected, "a second apply changes nothing"


def test_apply_without_the_lock_writes_nothing(tmp_path, capsys):
    base = _base(tmp_path, {"n1": NAMED}, lock=False)
    before = _tasks_bytes(base)
    assert _apply(base) not in (0, None)
    said = capsys.readouterr()
    text = said.out + said.err
    assert "unrecognized arguments" not in text
    assert ".processing.lock" in text or "E_LOCK_NOT_HELD" in text, text
    assert _tasks_bytes(base) == before


def _lint_tasks(tmp_path: Path, extra: int) -> str:
    base = LintBase(tmp_path).skeleton()
    base.record("20260901-meeting-garden", body="- [ ] Dig the bed ^task-bed\n- [ ] Buy twine ^task-twine\n")
    lines = ["- [ ] Dig the bed ^task-bed", "- [ ] Buy twine ^task-twine"]
    lines += [f"- [ ] Gone {n} ^task-gone-{n}" for n in range(extra)]
    base.put("_system/TASKS.md", "# Tasks\n\n## Action\n\n" + "\n".join(lines)
             + "\n\n## Stale\n\n- [ ] Old ^task-old-gone *(dropped)*\n")
    return base.only("A.6.1").results["A.6.1"]["detail"]


def test_a61_names_a_task_the_aggregate_lacks(tmp_path):
    base = LintBase(tmp_path).skeleton()
    base.record("20260901-meeting-garden", body="- [ ] Dig the bed ^task-bed\n- [ ] Buy twine ^task-twine\n")
    base.put("_system/TASKS.md", "# Tasks\n\n## Action\n\n- [ ] Dig the bed ^task-bed\n")
    run = base.only("A.6.1")
    assert run.results["A.6.1"]["status"] == "done", run.results["A.6.1"]
    [told] = [f for f in run.findings if f["scan"] == "A.6.1"]
    assert "task-twine" in json.dumps(told) and "task-bed" not in json.dumps(told)


def test_a61_says_how_many_lines_lost_their_task(tmp_path):
    detail = _lint_tasks(tmp_path, 3)
    assert re.search(r"\b3\b", detail) and "dangling" in detail.lower(), detail


def test_a61_does_not_count_lines_whose_task_is_open(tmp_path):
    detail = _lint_tasks(tmp_path, 0)
    assert not re.search(r"\b[1-9]\d*\b", detail), detail


ASKING = "- [ ] Ask **@Тарин** for the report — [[n1]] ^task-seeds"


@pytest.mark.parametrize("waiting, note", [
    pytest.param(ASKING, NAMED, id="mention-in-the-aggregate"),
    pytest.param(PLAIN, "- [ ] Ask **@tarin-quill** for the report ^task-seeds", id="mention-in-the-note"),
])
def test_a_mention_that_is_not_the_executor_is_never_touched(tmp_path, waiting, note):
    base = _base(tmp_path, {"n1": note}, waiting)
    before = _tasks_bytes(base)
    assert _report(base)["assignee_behind"] == []
    assert _apply(base) == 0
    assert _tasks_bytes(base) == before


def test_the_executor_is_named_and_another_mention_is_left(tmp_path):
    waiting = "- [ ] **@Тарин** Ask **@Рута** for the seed list ^task-seeds"
    base = _base(tmp_path, {"n1": "- [ ] **@tarin-quill** Ask **@Рута** for the seed list ^task-seeds"}, waiting)
    before = _tasks_bytes(base)
    assert _apply(base) == 0
    assert _tasks_bytes(base) == before.replace("**@Тарин**".encode(), b"**@tarin-quill**")


def test_apply_refuses_while_a_note_cannot_be_read(tmp_path, capsys):
    base = _base(tmp_path, {"n1": NAMED, "n2": NAMED})
    spoilt = base / "_records/meetings/n2.md"
    good = spoilt.read_bytes()
    spoilt.write_bytes(b"\xff\xfe- [ ] **@ruta-vale** Send the seed list ^task-seeds\n")
    before = _tasks_bytes(base)
    assert _apply(base) not in (0, None)
    said = capsys.readouterr()
    assert "n2.md" in said.out + said.err, said
    assert _tasks_bytes(base) == before
    spoilt.write_bytes(good)
    assert _apply(base) == 0 and _tasks_bytes(base) != before


@pytest.mark.parametrize("line, lines", [
    pytest.param("- [ ] Gone ^task-gone-a ^task-gone-b", 1, id="two-lost-ids-one-line"),
    pytest.param("- [ ] Half ^task-bed ^task-gone-a", 0, id="one-id-still-open"),
])
def test_a61_counts_lines_not_ids(tmp_path, line, lines):
    base = LintBase(tmp_path).skeleton()
    base.record("20260901-meeting-garden", body="- [ ] Dig the bed ^task-bed\n")
    base.put("_system/TASKS.md", f"# Tasks\n\n## Action\n\n- [ ] Dig the bed ^task-bed\n{line}\n\n## Stale\n")
    detail = base.only("A.6.1").results["A.6.1"]["detail"]
    assert re.findall(r"\b[1-9]\d*\b", detail) == ([str(lines)] if lines else []), detail


def _alias(base: Path, pid: str, alias: str) -> None:
    path = base / f"3_resources/people/{pid}.md"
    path.write_bytes(f"---\nid: {pid}\nname: \"{pid}\"\naliases: [\"{alias}\"]\n---\n\n# {pid}\n".encode("utf-8"))


@pytest.mark.parametrize("name, alias, applied", [
    pytest.param("Тарин", None, False, id="another-persons-name"),
    pytest.param("Рута", None, True, id="first-name"),
    pytest.param("Тарин", "Тарин", True, id="alias"),
])
def test_apply_replaces_only_a_name_that_can_be_the_persons(tmp_path, name, alias, applied):
    base = _base(tmp_path, {"n1": "- [ ] **@ruta-vale** Send the seed list ^task-seeds"},
                 PLAIN.replace("Тарин", name))
    if alias:
        _alias(base, "ruta-vale", alias)
    before = _tasks_bytes(base)
    assert _apply(base) == 0
    expected = before.replace(f"**@{name}**".encode(), b"**@ruta-vale**") if applied else before
    assert _tasks_bytes(base) == expected


@pytest.mark.parametrize("person", ["tarin-quill", "ruta-vale"], ids=["can-be-theirs", "cannot"])
def test_a61_counts_the_lines_whose_name_is_behind(tmp_path, person):
    base = LintBase(tmp_path).skeleton()
    base.put("3_resources/people/PEOPLE.md", PEOPLE)
    base.record("20260901-meeting-garden", body="".join(
        f"- [ ] **@{person}** Water bed {n} ^task-bed-{n}\n" for n in ("a", "b")))
    lines = "".join(f"- [ ] **@Тарин** Water bed {n} ^task-bed-{n}\n" for n in ("a", "b"))
    base.put("_system/TASKS.md", f"# Tasks\n\n## Action\n\n{lines}\n## Stale\n")
    detail = base.only("A.6.1").results["A.6.1"]["detail"]
    assert re.findall(r"\b[1-9]\d*\b", detail) == ["2"], detail
