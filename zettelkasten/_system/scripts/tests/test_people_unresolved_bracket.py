"""«Саша (не разрешён)» after the owner said who it is: the bracket that says a name is
unresolved leaves with the attach, and only it.

The bracket goes when it stands directly after the mention's marker, holds nothing but
such a phrase, is on a line with one marker, and the edit can be undone to the same
bytes. In every other shape the line is the author's and stays as written.

Every name is invented.
"""

from __future__ import annotations

import tempfile
import unittest

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, JOURNAL, NOTE, X, Y,
    PeopleBase, note_text, occurrence,
)

M = f"<!--cand:{X}-->"
LINK = f"[[{FOREMAN}|Саша]]{M}"


def interrupted(b, before: dict[str, bytes]) -> None:
    """The base as a run leaves it that stopped right after its journal line."""
    for rel in b.snapshot():
        if rel != JOURNAL and rel not in before:
            (b.root / rel).unlink()
    for rel, data in before.items():
        if rel != JOURNAL:
            (b.root / rel).write_bytes(data)


class BracketTests(unittest.TestCase):
    def run_through(self, body: str, pending=(X,), other: dict | None = None) -> str:
        """Attach, prove the undo and the finished-after-a-crash run, and return the
        body the attach left."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(body + "\n", pending=pending))
            if other:
                b.set_buffer([occurrence(), other])
            before, base = b.read(NOTE), b.snapshot()

            def core(*args):
                code, out = b.core(*args)
                self.assertEqual(code, 0, out)
                self.assertEqual(b.check(), {})

            attach = ("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                      "--basis", "owner", "--by", "resolve")
            core(*attach)
            after = b.read(NOTE)
            interrupted(b, base)
            core("apply-pending", "--lock", "resolve")
            self.assertEqual(b.read(NOTE), after)
            core("detach", "--lock", "resolve", "--candidate", X, "--by", "resolve")
            self.assertEqual(b.read(NOTE), before)
            core(*attach)
            self.assertEqual(b.read(NOTE), after)
            return after.split("\n---\n\n", 1)[1][:-1]

    def test_the_bracket_leaves_with_the_answer(self):
        for body, expected in (
                (f"Саша{M} (не разрешён) обещал.", f"{LINK} обещал."),
                (f"Саша{M} (best-guess) обещал.", f"{LINK} обещал."),
                (f"Обещал Саша{M} (не разрешён), и ждём.", f"Обещал {LINK}, и ждём."),
                (f"Обещал Саша{M} (не разрешён)", f"Обещал {LINK}"),
                (f"**Саша**{M} (не разрешён) обещал.", f"**[[{FOREMAN}|Саша]]**{M} обещал."),
                (f"| Саша{M} (не разрешён) | стяжка |", f"| [[{FOREMAN}\\|Саша]]{M} | стяжка |")):
            with self.subTest(body=body):
                self.assertEqual(self.run_through(body), expected)

    def test_every_phrase_of_the_list(self):
        for phrase in ("не разрешен", "не разрешена", "не разрешено", "не определён", "не определен",
                       "не определена", "unresolved", "not resolved"):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.run_through(f"Саша{M} ({phrase}) обещал."), f"{LINK} обещал.")

    def test_other_brackets_of_the_line_stay(self):
        self.assertEqual(self.run_through(f"Саша{M} (не разрешён) привёз смесь (две пачки)."),
                         f"{LINK} привёз смесь (две пачки).")

    def test_one_line_written_twice_loses_both(self):
        """Two identical lines become two identical lines: the undo is exact."""
        line = f"- Саша{M} (не разрешён) обещал."
        self.assertEqual(self.run_through(f"{line}\n\n{line}"), f"- {LINK} обещал.\n\n- {LINK} обещал.")

    def test_a_bracket_that_says_more_stays(self):
        for bracket in ("(не разрешён, плиточник из бригады)", "(плиточник)", "(не разрешён вопрос со стяжкой)",
                        "(не пришёл)", "(срок не определён)", "(resolved)"):
            with self.subTest(bracket=bracket):
                self.assertEqual(self.run_through(f"Саша{M} {bracket} обещал."), f"{LINK} {bracket} обещал.")

    def test_a_bracket_further_on_stays(self):
        for body in (f"Саша{M} обещал (не разрешён).", f"Саша{M}, прораб (не разрешён), обещал."):
            with self.subTest(body=body):
                self.assertEqual(self.run_through(body), body.replace(f"Саша{M}", LINK))

    def test_two_markers_on_the_line_keep_it(self):
        body = f"Саша{M} (не разрешён) и Оля<!--cand:{Y}--> обещали."
        olya = occurrence(Y, name_written="Оля", name_display="Оля", quote="Оля обещала.",
                          captured_at="2026-09-11T23:05:00Z", proposed_id=None, proposal_evidence=None)
        self.assertEqual(self.run_through(body, (X, Y), olya), body.replace(f"Саша{M}", LINK))
        twice = f"Саша{M} (не разрешён) обещал, и Саша{M} привёз."
        self.assertEqual(self.run_through(twice), twice.replace(f"Саша{M}", LINK))

    def test_a_removal_that_could_not_be_undone_does_not_happen(self):
        """Without the bracket the first line would read as the second, and an undo
        could not tell which of the two had it."""
        body = f"- Саша{M} (не разрешён) обещал.\n- Саша{M} обещал."
        self.assertEqual(self.run_through(body), body.replace(f"Саша{M}", LINK))

    def test_a_dismissal_leaves_the_text_of_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp, body=f"Саша{M} (не разрешён) обещал.\n")
            code, out = b.core("dismiss", "--lock", "resolve", "--candidate", X, "--reason", "one_off", "--by", "resolve")
            self.assertEqual(code, 0, out)
            self.assertIn("\nСаша (не разрешён) обещал.\n", b.read(NOTE))


if __name__ == "__main__":
    unittest.main()
