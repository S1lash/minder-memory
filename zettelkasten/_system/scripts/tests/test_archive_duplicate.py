"""The note merged away is kept: `archive_duplicate.py`, and the texts that call it."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

import archive_duplicate  # type: ignore
import lint_scans_base  # type: ignore
import reconcile_tasks  # type: ignore

SCRIPTS = Path(__file__).resolve().parents[1]
REPO = SCRIPTS.parents[2]
KEPT, TWIN, GONE = "2_areas/home/lamp-a.md", "2_areas/home/lamp-b.md", "4_archive/lamp-b.md"
BODY = "\n# Лампа\n\nThe lamp in the hall flickers.\n\n- [x] Buy a bulb ^task-buy-bulb\n"


@pytest.fixture
def base(tmp_path):
    root = (tmp_path / "base").resolve()
    write(root, "_sources/.lint.lock", "")
    write(root, KEPT, note("lamp-a"))
    write(root, TWIN, note("lamp-b"))
    return root


def note(name, body=BODY):
    return f"---\nid: {name}\nlayer: knowledge\ntags:\n- topic/lamp\n---\n{body}"


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def call(root, *more, twin=TWIN, kept=KEPT, by="lint"):
    done = subprocess.run([sys.executable, str(SCRIPTS / "archive_duplicate.py"), "--base", str(root), "--note", twin,
                           "--into", kept, "--by", by, *more], capture_output=True, text=True, encoding="utf-8")
    return done.returncode, done.stdout + done.stderr


def refused(root, code, saying, **kw):
    before = files(root)
    got, out = call(root, **kw)
    assert (got, saying in out, files(root) == before) == (code, True, True), out


def test_the_second_note_moves_whole_and_says_where_it_went(base):
    kept = (base / KEPT).read_bytes()
    code, out = call(base)
    assert code == 0, out
    assert not (base / TWIN).exists() and (base / KEPT).read_bytes() == kept
    text = (base / GONE).read_text(encoding="utf-8")
    assert BODY.rstrip("\n") in text
    note_ = lint_scans_base.Note(rel=GONE, text=text, kind="knowledge")
    note_.parse()
    assert note_.get("status") == "archived" and lint_scans_base.day_of(note_.get("archived_at"))
    archive_note = text.partition("## Archive Note\n")[2]
    for line in ("- date: ", "- reason: \"", "- triggered_by: /minder:mem:lint", "- superseded_by: [[lamp-a]]"):
        assert line in archive_note


def test_a_second_call_changes_nothing(base):
    call(base)
    before = files(base)
    code, out = call(base)
    assert (code, files(base)) == (0, before) and "already" in out


def test_a_stopped_move_is_finished(base):
    twin = (base / TWIN).read_bytes()
    call(base)
    (base / TWIN).write_bytes(twin)
    archived = (base / GONE).read_bytes()
    assert call(base)[0] == 0
    assert not (base / TWIN).exists() and (base / GONE).read_bytes() == archived


@pytest.mark.parametrize("now", [note("lamp-b").replace("layer:", "is_sensitive: true\nlayer:"),
                                 note("lamp-b", BODY + "\nA line added later.\n"), note("lamp-b", "\n")])
def test_a_note_changed_after_a_stopped_move_stays(base, now):
    call(base)
    write(base, TWIN, now)
    refused(base, 2, "holds an earlier text")


def test_a_stopped_move_still_keeps_an_open_task(base):
    task = "- [ ] Call the electrician ^task-call\n"
    write(base, KEPT, note("lamp-a", BODY + task))
    write(base, TWIN, note("lamp-b", BODY + task))
    twin = (base / TWIN).read_bytes()
    call(base)
    (base / TWIN).write_bytes(twin)
    write(base, KEPT, note("lamp-a"))
    refused(base, 2, "task-call")


def test_a_note_saved_during_the_move_stays_with_its_new_text(base, monkeypatch):
    later, real = note("lamp-b", BODY + "\nSaved a moment later.\n"), archive_duplicate.write_bytes_atomic

    def write_and_save(path, data):
        real(path, data)
        write(base, TWIN, later)

    monkeypatch.setattr(archive_duplicate, "write_bytes_atomic", write_and_save)
    with pytest.raises(ValueError, match="changed while"):
        archive_duplicate.archive(base, TWIN, KEPT, "test")
    assert (base / TWIN).read_text(encoding="utf-8") == later and not (base / GONE).exists()


def test_a_note_behind_a_link_is_not_moved(base):
    write(base, "_sources/processed/a.md", note("a"))
    try:
        (base / "2_areas/home/link.md").symlink_to(base / "_sources/processed/a.md")
    except OSError:
        pytest.skip("this machine makes no links")
    refused(base, 2, "a link leads there", twin="2_areas/home/link.md")


def test_another_note_of_that_name_in_the_archive_is_not_overwritten(base):
    write(base, GONE, note("lamp-b", "\nAn older lamp.\n"))
    refused(base, 2, "another note")


@pytest.mark.parametrize("line", ["", "- [x] Call the electrician ^task-call\n"])
def test_an_open_task_the_kept_note_lacks_stops_the_move(base, line):
    write(base, TWIN, note("lamp-b", BODY + "- [ ] Call the\n  electrician ^task-call\n"))
    write(base, KEPT, note("lamp-a", BODY + line))
    refused(base, 2, "task-call")


def test_an_open_task_that_was_carried_over_does_not(base):
    write(base, TWIN, note("lamp-b", BODY + "- [ ] Call the electrician ^task-call\n"))
    write(base, KEPT, note("lamp-a", BODY + "- [ ] Ring the electrician ^task-ring ^task-call\n"))
    assert call(base)[0] == 0
    assert set(reconcile_tasks.scan_note_tasks(base)) == {"task-ring", "task-call"}


def test_nothing_is_written_without_the_lock(base):
    (base / "_sources/.lint.lock").unlink()
    refused(base, 3, "lock")


@pytest.mark.parametrize("pair", [dict(twin=KEPT), dict(twin="../outside.md"), dict(twin="2_areas/home/none.md"),
                                  dict(kept="4_archive/x.md"),
                                  dict(twin="_sources/processed/talk.md"), dict(twin="0_constitution/rule/r.md")])
def test_a_pair_that_cannot_be_is_refused(base, pair):
    write(base, "_sources/processed/talk.md", note("talk"))
    write(base, "0_constitution/rule/r.md", note("r"))
    refused(base, 2, "archive_duplicate:", **pair)


def test_the_owners_reason_is_kept(base):
    write(base, "_sources/.resolve.lock", "")
    assert call(base, "--reason", 'the same "evening"\ntold twice', by="resolve")[0] == 0
    text = (base / GONE).read_text(encoding="utf-8")
    assert "- reason: \"the same 'evening' told twice\"\n- triggered_by: /minder:mem:resolve-clarifications\n" in text


@pytest.mark.parametrize("skill, by", [("minder-mem-lint", "lint"), ("minder-mem-resolve-clarifications", "resolve")])
def test_both_skills_archive_and_none_deletes(skill, by):
    text = (REPO / "integrations/skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert f"--by {by} --lock-token {{token}}" in " ".join(text.split("archive_duplicate.py", 1)[1][:200].split())
    assert "delete secondary" not in text and "{deleted-id}" not in text
