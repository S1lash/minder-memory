"""What an answer moves aside comes back to its own place when the answer is taken
back: several mention lines `/minder:mem:process` wrote for one note, the
`people_pending:` key wherever the note had it, and a profile's mentions section
the answer had to make.

Every name is invented; the base is synthetic.
"""

from __future__ import annotations

import json
import tempfile
import unittest

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, JOURNAL, NOTE, NOTE_ID, X, Y, PeopleBase, note_text, occurrence,
)
import people_lib as pl  # type: ignore

PROFILE = f"3_resources/people/{FOREMAN}.md"
OLD = "- [[old-note|Старая]] — 2026-08-01\n"


def line(note_id: str, title: str = "Встреча") -> str:
    return f"- [[{note_id}|{title}]] — 2026-09-11\n"


class TwinLinesTests(unittest.TestCase):
    def base(self, mentions: str) -> PeopleBase:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b = PeopleBase(tmp.name)
        b.set_buffer([occurrence(X)])
        b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал.\n"))
        b.write(PROFILE, b.read(PROFILE).replace(OLD, mentions))
        self.assertEqual(b.core("recount", "--lock", "resolve")[0], 0)
        return b

    def files(self, b) -> dict[str, bytes]:
        return {rel: data for rel, data in b.snapshot().items() if rel != JOURNAL}

    def attach(self, b) -> tuple[int, dict]:
        return b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                      "--basis", "owner", "--by", "resolve")

    def test_equal_lines_leave_one_and_all_return_as_they_stood(self):
        own, other, a, c = line(NOTE_ID), line(NOTE_ID, "Другой заголовок"), line("a-note"), line("c-note")
        for label, mentions in {"side by side": a + own + own + c, "apart": own + a + own + c + own,
                                "titled differently": a + own + c + other, "around a blank line": own + "\n" + own,
                                "between equal neighbours": a + a + own + a + own}.items():
            with self.subTest(label):
                b = self.base(mentions)
                before = self.files(b)
                code, out = self.attach(b)
                self.assertEqual(code, 0, out)
                self.assertEqual(b.check(), {})
                about = [ln for ln in b.read(PROFILE).split("\n") if f"[[{NOTE_ID}|" in ln]
                # A second line that says something else keeps its words, so it stays beside ours.
                self.assertEqual([pl.marker(X) in ln for ln in about], [True, False] if other in mentions else [True])
                code, out = b.core("detach", "--lock", "resolve", "--candidate", X, "--by", "resolve")
                self.assertEqual(code, 0, out)
                self.assertEqual(b.check(), {})
                self.assertEqual(self.files(b), before)

    def test_an_interrupted_attach_is_finished(self):
        """The decision is written and one of the twin lines is still there."""
        own = line(NOTE_ID)
        b = self.base(own + line("a-note") + own)
        self.assertEqual(self.attach(b)[0], 0)
        done = b.read(PROFILE)
        b.write(PROFILE, done + own)
        [decision] = [d for d in map(json.loads, b.read(JOURNAL).splitlines()) if d["candidate_id"] == X]
        self.assertEqual(pl.decision_status(b.root, decision), "not_applied")
        code, out = b.core("apply-pending", "--lock", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.read(PROFILE), done)


class PendingKeyPlaceTests(unittest.TestCase):
    """`people_pending:` goes back where a note had it, wherever that was."""

    def test_the_key_returns_to_its_place(self):
        for cids, orders in (((X,), (((X,), (X,)),)), ((X, Y), (((X, Y), (X, Y)), ((X, Y), (Y, X)), ((Y, X), (Y, X))))):
            text = note_text(" и ".join(f"Саша<!--cand:{cid}-->" for cid in cids) + " обещали.\n", pending=cids)
            block = "people_pending:\n" + "".join(f"  - {cid}\n" for cid in cids)
            self.assertIn(block, text)
            bare = text.replace(block, "")
            for label, moved in {"where the core puts it": text,
                                 "first": bare.replace("---\n", "---\n" + block, 1),
                                 "before people": bare.replace("people:\n", block + "people:\n"),
                                 "last": bare.replace("\n---\n", "\n" + block + "---\n", 1)}.items():
                for answered, undone in orders:
                    with self.subTest(label, answered=answered, undone=undone), tempfile.TemporaryDirectory() as tmp:
                        b = PeopleBase(tmp)
                        b.set_buffer([occurrence(cid) for cid in cids])
                        b.write(NOTE, moved)
                        for cid in answered:
                            code, out = b.core("attach", "--lock", "resolve", "--candidate", cid, "--person", FOREMAN,
                                               "--basis", "owner", "--by", "resolve")
                            self.assertEqual(code, 0, out)
                        for cid in undone:
                            code, out = b.core("detach", "--lock", "resolve", "--candidate", cid, "--by", "resolve")
                            self.assertEqual(code, 0, out)
                            self.assertEqual(b.check(), {})
                        self.assertEqual(b.read(NOTE), moved)

    def test_a_dismissal_undone_returns_it_too(self):
        text = note_text(f"Саша<!--cand:{X}--> обещал.\n", pending=(X,))
        block = f"people_pending:\n  - {X}\n"
        moved = text.replace(block, "").replace("---\n", "---\n" + block, 1)
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(X)])
            b.write(NOTE, moved)
            for command in (("dismiss", "--reason", "one_off"), ("detach",)):
                code, out = b.core(command[0], "--lock", "resolve", "--candidate", X, *command[1:], "--by", "resolve")
                self.assertEqual(code, 0, out)
            self.assertEqual(b.read(NOTE), moved)


class MissingSectionTests(unittest.TestCase):
    """A profile without `## Упоминания` takes the person's mentions all the same."""

    HEADING = "## Упоминания"
    WHOLE = f"\n{HEADING}\n\n{OLD}"

    def base(self, tmp: str, profile=None) -> PeopleBase:
        b = PeopleBase(tmp)
        b.set_buffer([occurrence(X), occurrence(Y)])
        b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}--> обещали.\n", pending=(X, Y)))
        text = b.read(PROFILE)
        self.assertTrue(text.endswith(self.WHOLE))
        b.write(PROFILE, (profile or (lambda t: t))(text.replace(self.WHOLE, "")))
        self.assertEqual(b.core("recount", "--lock", "resolve")[0], 0)
        return b

    def call(self, b, command: str, cid: str, *extra: str) -> None:
        code, out = b.core(command, "--lock", "resolve", "--candidate", cid, *extra, "--by", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})

    def attach(self, b, cid: str, basis: str = "owner") -> None:
        self.call(b, "attach", cid, "--person", FOREMAN, "--basis", basis)

    def section(self, b) -> list[str]:
        lines = b.read(PROFILE).split("\n")
        start, end = pl.section_bounds(lines, self.HEADING)
        return [ln for ln in lines[start + 1:end] if ln]

    def test_the_section_is_made_and_taken_away(self):
        for label, change in {"ends with a line": None, "no newline at the end": lambda t: t.rstrip("\n"),
                              "blank lines at the end": lambda t: t + "\n\n",
                              "the heading only in a fenced block": lambda t: t + f"\n```\n{self.HEADING}\n```\n",
                              "a mention line elsewhere": lambda t: t + line(NOTE_ID)}.items():
            for undone in ((X, Y), (Y, X)):
                with self.subTest(label, undone=undone), tempfile.TemporaryDirectory() as tmp:
                    b = self.base(tmp, change)
                    before = {rel: data for rel, data in b.snapshot().items() if rel != JOURNAL}
                    self.attach(b, X)
                    self.attach(b, Y)
                    self.assertEqual(len(self.section(b)), 2)
                    self.assertTrue(b.read(PROFILE).endswith("\n"))
                    self.call(b, "detach", undone[0])
                    self.assertEqual([pl.marker(undone[1]) in ln for ln in self.section(b)], [True])
                    self.call(b, "detach", undone[1])
                    self.assertEqual({rel: data for rel, data in b.snapshot().items() if rel != JOURNAL}, before)

    def test_every_basis_makes_it(self):
        for basis in ("owner", "context"):
            with self.subTest(basis), tempfile.TemporaryDirectory() as tmp:
                b = self.base(tmp)
                self.attach(b, X, basis)
                self.assertEqual(len(self.section(b)), 1)

    def test_what_the_owner_wrote_since_stays(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            before = b.read(PROFILE)
            self.attach(b, X)
            b.write(PROFILE, b.read(PROFILE) + "\n## Заметки\n\nЛюбит точность.\n")
            self.call(b, "detach", X)
            self.assertEqual(b.read(PROFILE), before + "\n## Заметки\n\nЛюбит точность.\n")
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            self.attach(b, X)
            b.write(PROFILE, b.read(PROFILE) + "Своя строка.\n")
            self.call(b, "detach", X)
            self.assertEqual(self.section(b), ["Своя строка."])

    def test_an_empty_section_of_the_profile_is_not_ours_to_take(self):
        for heading in (self.HEADING, self.HEADING + "  "):
            with self.subTest(heading), tempfile.TemporaryDirectory() as tmp:
                b = self.base(tmp, lambda t: t + f"\n{heading}\n\n")
                before = b.read(PROFILE)
                self.attach(b, X)
                self.assertEqual(b.read(PROFILE).count(self.HEADING), 1)
                self.call(b, "detach", X)
                self.assertEqual(b.read(PROFILE), before)

    def test_an_interrupted_attach_is_finished(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            before = b.read(PROFILE)
            self.attach(b, X)
            done = b.read(PROFILE)
            b.write(PROFILE, before)
            code, out = b.core("apply-pending", "--lock", "resolve")
            self.assertEqual(code, 0, out)
            self.assertEqual(b.read(PROFILE), done)


class UnreadableProfileOnAttachTests(unittest.TestCase):
    def test_nothing_is_written_while_a_profile_cannot_be_read(self):
        for person, basis in ((FOREMAN, "owner"), (FOREMAN, "context")):
            with self.subTest(basis=basis), tempfile.TemporaryDirectory() as tmp:
                b = PeopleBase(tmp)
                b.set_buffer([occurrence(X)])
                b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал.\n"))
                (b.root / (PROFILE if basis == "owner" else f"3_resources/people/{FRONTEND}.md")).write_bytes(
                    "---\nid: x\naliases:\n  - Саша\n---\n".encode("cp1251"))
                before = b.snapshot()
                code, out = b.core("attach", "--lock", "resolve", "--candidate", X, "--person", person,
                                   "--basis", basis, "--by", "resolve")
                self.assertEqual((code, out.get("error")), (6, "E_PROFILE_UNREADABLE"))
                self.assertEqual(b.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
