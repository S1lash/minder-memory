"""The clarifications queue in portions (queue_items.py)."""

from __future__ import annotations

import json

import pytest
import queue_items as qi
import standing_items as standing

QUEUE = """# Clarifications Needed

**Last reviewed:** 2026-01-01 (first)

## How to use

### Item format

**Type:** an-example

---

## Open Items

### 2026-02-03 — person-note: is Ada the same Ada

**Type:** person-note
**Subject:** ada
**Confidence tier:** surfaced (two readings)
**Quote:** "Ada called."

---

### 2026-01-02 — pump link

**Type:** lens-action-proposed
**Subject:** `pumps`
**Action type:** wikilink_add

---

## roles 2026-01-05 (1 item)

### 2026-01-05 — RESOLVED: nothing left

**Type:** person-note
**Subject:** ben

---

## Resolved Items

### 2025-12-01 — an old one

**Type:** person-note
**Subject:** ada-old
"""


@pytest.fixture
def base(tmp_path):
    path = tmp_path / qi.core.QUEUE_REL
    path.parent.mkdir(parents=True)
    path.write_text(QUEUE, encoding="utf-8")
    docs = tmp_path / qi.TYPES_REL
    docs.parent.mkdir(parents=True)
    docs.write_text("| Type | Raised by | Meaning | Weight and round | What ends it |\n|---|---|---|---|---|\n"
                    "| `person-note`, `person-more` | lint | Who | light, 20 | An answer |\n", encoding="utf-8")
    return tmp_path


def read(base, rel):
    return (base / rel).read_text(encoding="utf-8")


def ids(base):
    return {q.item.subject: q.id for q in qi.questions(base)}


def call(base, capsys, *args):
    code = qi.main(["--base", str(base), *args])
    done = capsys.readouterr()
    return code, done.out, done.err


def answer(base, capsys, entries, *args):
    path = base / "answers.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return call(base, capsys, "answer", "--file", str(path), *args)


def test_the_list_by_type_and_by_question(base, capsys):
    _, out, _ = call(base, capsys, "list")
    assert out.splitlines()[0] == "3 question(s), 2 type(s)"
    assert "person-note | 2 | light | 2026-01-05 | 2026-02-03" in out
    assert "lens-action-proposed | 1 | medium | 2026-01-02 | 2026-01-02" in out
    assert ids(base)["ben"] in out.splitlines()[-1]
    _, out, _ = call(base, capsys, "list", "--type", "person-note")
    rows = [line.split(" | ") for line in out.splitlines()[1:]]
    assert [row[1] for row in rows] == ["2026-01-05", "2026-02-03"]
    assert rows[1][3:] == ["surfaced", "person-note", "is Ada the same Ada"]


def test_filters(base, capsys):
    count = lambda *args: len(call(base, capsys, "list", *args)[1].splitlines()) - 1
    assert (count("--proposals"), count("--mentions", "Ada called"), count("--all")) == (1, 1, 3)
    assert count("--resolved", "--mentions", "ada-old") == 1


def test_show_is_word_for_word(base, capsys):
    code, out, _ = call(base, capsys, "show", ids(base)["ada"])
    assert code == 0 and QUEUE[QUEUE.index("### 2026-02-03"):QUEUE.index("### 2026-01-02")].strip() in out
    code, _, err = call(base, capsys, "show", "00000000")
    assert code == 1 and "00000000" in err


def test_answers_move_and_put_off(base, capsys):
    known = ids(base)
    code, out, _ = answer(base, capsys, [
        {"id": known["ada"], "archive": True, "lines": "**Resolution:** the same person"},
        {"id": known["ben"], "archive": True, "lines": "**Resolution:** done before"},
        {"id": known["pumps"], "archive": False, "lines": "**Last reviewed:** 2026-02-04 — deferred"},
    ], "--reviewed", "closed 2")
    assert code == 0 and json.loads(out) == {"archived": 2, "kept_open": 1}
    queue, archive = read(base, qi.core.QUEUE_REL), read(base, qi.core.ARCHIVE_REL)
    assert ids(base) == {"pumps": known["pumps"]}
    assert "**Action type:** wikilink_add\n\n**Last reviewed:** 2026-02-04 — deferred\n\n---\n" in queue
    assert "(closed 2)" in queue.split("## ")[0] and "### Item format" in queue and "ada-old" in queue
    moved = archive[archive.index("(resolve session)"):]
    assert '**Quote:** "Ada called."\n\n**Resolution:** the same person\n\n---\n' in moved
    assert moved.index("ada") < moved.index("ben")
    assert all(item.resolved for item in standing.parse(archive, archive=True))


@pytest.mark.parametrize("entries", [
    [{"id": "ada", "archive": True, "lines": "x"}, {"id": "ffffffff", "archive": True, "lines": "x"}],
    [{"id": "ada", "archive": True, "lines": " "}],
    [{"id": "ada", "lines": "x"}, {"id": "ada", "lines": "y"}],
    [{"archive": True}],
])
def test_a_wrong_answer_writes_nothing(base, capsys, entries):
    known = ids(base)
    for entry in entries:
        entry.update({"id": known["ada"]} if entry.get("id") == "ada" else {})
    code, _, err = answer(base, capsys, entries)
    assert code == 1 and "nothing was written" in err
    assert read(base, qi.core.QUEUE_REL) == QUEUE and not (base / qi.core.ARCHIVE_REL).exists()


def test_a_stop_between_the_files_loses_nothing(base, capsys, monkeypatch):
    entries = [{"id": ids(base)["ada"], "archive": True, "lines": "**Resolution:** the same person"}]
    whole = standing.write_bytes_atomic

    def broken(path, data):
        if path.name == "CLARIFICATIONS.md":
            raise OSError("disk full")
        whole(path, data)

    monkeypatch.setattr(standing, "write_bytes_atomic", broken)
    code, _, err = answer(base, capsys, entries)
    assert code == 1 and "not finished" in err
    assert read(base, qi.core.QUEUE_REL) == QUEUE
    assert "Ada called" in read(base, qi.core.ARCHIVE_REL)
    monkeypatch.setattr(standing, "write_bytes_atomic", whole)
    assert answer(base, capsys, entries)[0] == 0
    assert read(base, qi.core.ARCHIVE_REL).count("Ada called") == 1
    assert "Ada called" not in read(base, qi.core.QUEUE_REL)


def test_a_line_of_an_answer_cannot_open_another_question(base, capsys):
    known = ids(base)
    answer(base, capsys, [{"id": known["ada"], "lines": ["### 2026-02-04 — no question", "---", "words"]}])
    assert ids(base) == known


def test_a_failed_write_leaves_the_old_file(tmp_path, monkeypatch):
    """The same way of writing serves the standing questions."""
    path = tmp_path / qi.core.QUEUE_REL
    path.parent.mkdir(parents=True)
    path.write_text(QUEUE, encoding="utf-8")

    def broken(*args):
        raise OSError("no rename")

    monkeypatch.setattr("os.replace", broken)
    with pytest.raises(OSError):
        standing.upsert(tmp_path, "some-type", "x", "body", "2026-02-02")
    assert path.read_text(encoding="utf-8") == QUEUE
    assert [p.name for p in path.parent.iterdir()] == [path.name]
