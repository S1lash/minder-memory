"""`check` reads each file once, and remembers nothing it should not.

It runs several times a night over the whole base; every note used to be opened by each
of its parts. A memory of the texts is safe only while nothing it covers changes: a file
edited between two checks, a check that failed half-way, and the scratch copies on which
an unfinished decision is tried must all be read from the disk.

The count is taken by the interpreter's own `open` event, not by a stub of a reader.
Every name is invented.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from collections import Counter
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    DONE, FOREMAN, FRONTEND, FRONTEND_NOTE, JOURNAL, NOTE, NOTE_ID, OWNER, REG, X, Y,
    PeopleBase, note_text, occurrence,
)
import people_backfill as pb  # type: ignore
import people_lib as pl  # type: ignore

_opened: list[str] | None = None


def _on_open(event: str, args) -> None:
    # `os.open` raises the event with no mode. Up to Python 3.9 `Path.read_text` opens through
    # it, so one read would be counted twice.
    if _opened is not None and event == "open" and args[1] is not None and isinstance(args[0], (str, os.PathLike)):
        _opened.append(os.fspath(args[0]))


sys.addaudithook(_on_open)  # cannot be removed: it listens only while `_opened` is a list


def reads(b: PeopleBase, **kw) -> tuple[dict, Counter]:
    """The answer of one `check` and how many times it opened each `.md` of the base."""
    global _opened
    _opened = []
    try:
        answer = b.check(**kw)
        opened = _opened
    finally:
        _opened = None
    root = str(b.root)
    return answer, Counter(os.path.relpath(p, root).replace(os.sep, "/") for p in opened
                           if p.startswith(root + os.sep) and p.endswith(".md"))


UNFINISHED = "_records/meetings/20260911-meeting-example-unfinished.md"
STRAY = "2_areas/work/stray.md"
GHOST, LOST = "cand-20260911-1a2b3c4d-ghost-1", "cand-20260911-1a2b3c4d-lost-1"


def attach_unfinished(b: PeopleBase) -> None:
    """The journal holds an attach none of whose edits reached the files. Its edits share
    one line and one frontmatter, so each is judged on what the earlier ones leave."""
    b.write(NOTE, note_text(f"Саша<!--cand:{X}--> Фронтендов и Саша<!--cand:{X}--> спорили.\n"))
    before = b.snapshot()
    code, out = b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                       "--basis", "owner", "--by", "resolve")
    assert code == 0, out
    for rel, data in before.items():
        if rel != JOURNAL:
            (b.root / rel).write_bytes(data)


def broken_base(tmp: str) -> tuple[PeopleBase, dict]:
    """A base that raises many classes at once, and what `check` says of it."""
    b = PeopleBase(tmp)
    attach_unfinished(b)
    pending = b.journal()[-1]["decision_id"]
    b.write(STRAY, f"---\nid: stray\ncreated: 2026-09-12\npeople_pending:\n  - {GHOST}\n---\n\n"
                   f"Саша<!--cand:{GHOST}--> и `Саша<!--cand:{Y}-->`.\n")
    b.write(UNFINISHED, f"---\nid: unfinished\nlayer: record\ncreated: 2026-09-12\npeople:\n  - {OWNER}\n---\n\n"
                        f"[[{FRONTEND}|Саша]]<!--cand:{Y}--> пришёл.\n")
    b.set_buffer(b.buffer() + [occurrence(Y, files=[UNFINISHED]), occurrence(LOST, files=[STRAY])])
    (b.root / f"3_resources/people/{FRONTEND}.md").unlink()
    b.write("3_resources/people/nobody-example.md", "---\nid: nobody-example\n---\n")
    b.write(REG, b.read(REG).replace(
        "\n## Removed", "| oleg-new-example | Олег Новиков | | | [[oleg-new-example]] | 3 | 2026-09-01 |\n\n## Removed", 1)
        .replace("\n\n| oleg", "\n| oleg"))
    return b, {
        "decision-not-applied": [pending],
        "marker-misplaced": [f"{STRAY}:{Y}"],
        "marker-without-occurrence": [f"{STRAY}:{GHOST}"],
        "mentions-stale": ["oleg-new-example"],
        "occurrence-without-surface": [LOST],
        "pending-without-occurrence": [f"{STRAY}:{GHOST}"],
        "person-without-mentions": ["oleg-new-example"],
        "profile-missing": ["oleg-new-example", FRONTEND],
        "profile-without-row": ["nobody-example"],
        "registry-row-without-provenance": ["oleg-new-example"],
        "state-form-mismatch": [f"{UNFINISHED}:{Y}"],
    }


class CheckReadsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def assertReadOnce(self, counts: Counter) -> None:
        self.assertIn(NOTE, counts)  # the counter sees the reads it counts
        self.assertEqual({rel: n for rel, n in counts.items() if n > 1}, {})

    def test_a_clean_base_is_read_once(self):
        answer, counts = reads(PeopleBase(self.tmp), backfill_status=pb.status)
        self.assertEqual(answer, {})
        self.assertReadOnce(counts)

    def test_a_base_after_answers_is_read_once(self):
        """Standing decisions are compared with the files they wrote."""
        b = PeopleBase(self.tmp)
        for args in (("attach", "--person", FOREMAN, "--basis", "owner"), ("detach",)):
            code, out = b.core(args[0], "--lock", "resolve", "--candidate", X, "--by", "resolve", *args[1:])
            self.assertEqual(code, 0, out)
            answer, counts = reads(b, backfill_status=pb.status)
            self.assertEqual(answer, {})
            self.assertReadOnce(counts)

    def test_the_gate_reads_its_files_once(self):
        answer, counts = reads(PeopleBase(self.tmp), scope="files", files=[NOTE])
        self.assertEqual(answer, {})
        self.assertReadOnce(counts)

    def test_many_findings_at_once(self):
        b, expected = broken_base(self.tmp)
        before = b.snapshot()
        self.assertEqual(b.check(), expected)
        self.assertEqual(b.check(), expected)
        self.assertEqual(b.snapshot(), before)

    def test_a_scratch_folder_inside_the_base_changes_nothing(self):
        b, expected = broken_base(self.tmp)
        scratch = b.root / "_tmp"
        scratch.mkdir()
        with mock.patch.object(tempfile, "tempdir", str(scratch)):
            self.assertEqual(b.check(), expected)
        self.assertEqual(list(scratch.iterdir()), [])

    def test_a_file_changed_between_two_checks_is_read_again(self):
        """The same size and the same time: nothing but the text tells them apart."""
        b = PeopleBase(self.tmp)
        self.assertEqual(b.check(), {})
        path, text = b.root / FRONTEND_NOTE, b.read(FRONTEND_NOTE)
        stat = path.stat()
        b.write(FRONTEND_NOTE, text.replace(FRONTEND, FRONTEND[:-1] + "f"))
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(b.check(), {"mentions-stale": [FRONTEND], "person-without-mentions": [FRONTEND]})
        b.write(FRONTEND_NOTE, text)
        self.assertEqual(b.check(), {})

    def test_nothing_is_remembered_after_a_check(self):
        b = PeopleBase(self.tmp)
        b.check()
        b.write(FRONTEND_NOTE, "другой текст\n")
        self.assertEqual(pl._safe_text(b.root, FRONTEND_NOTE), "другой текст\n")
        self.assertNotIn(FRONTEND, pl.count_mentions(b.root))

    def test_nothing_is_remembered_after_a_check_that_failed(self):
        b = PeopleBase(self.tmp)

        def broken(root):
            raise RuntimeError("the status could not be read")

        with self.assertRaises(RuntimeError):
            b.check(backfill_status=broken)
        b.write(FRONTEND_NOTE, "другой текст\n")
        self.assertEqual(pl._safe_text(b.root, FRONTEND_NOTE), "другой текст\n")
        self.assertEqual(b.check(backfill_status=DONE),
                         {"mentions-stale": [FRONTEND], "person-without-mentions": [FRONTEND]})

    def test_two_bases_are_not_mixed(self):
        with tempfile.TemporaryDirectory() as other:
            a, b = PeopleBase(self.tmp), PeopleBase(other)
            b.write(FRONTEND_NOTE, f"---\nid: {NOTE_ID}-x\ncreated: 2026-09-01\n---\n\nx\n")
            self.assertEqual(a.check(), {})
            self.assertEqual(b.check(), {"mentions-stale": [FRONTEND], "person-without-mentions": [FRONTEND]})
            self.assertEqual(a.check(), {})


if __name__ == "__main__":
    unittest.main()
