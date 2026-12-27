"""One answer never signs a namesake, and a marker never enters a block id.

A first name written in a note may name several people. The place whose next word
is another person's surname takes no link; `correct` takes a single place out of a
standing answer and nothing puts it back. Every name is invented.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE, NOTE_ID, OWNER, X, PeopleBase, occurrence,
)
import people_core  # type: ignore
import people_lib as pl  # type: ignore

M = f"<!--cand:{X}-->"
LINK = f"[[{FOREMAN}|Саша]]{M}"
DERIVED = "2_areas/renovation/20260911-insight-example.md"


def derived(body: str) -> str:
    return (f"---\nid: 20260911-insight-example\ntitle: Вывод\nlayer: knowledge\ncreated: 2026-09-11\n"
            f"tags:\n  - x\npeople_pending:\n  - {X}\n---\n\n{body}")


def attach(b, person=FOREMAN):
    return b.core("attach", "--lock", "resolve", "--candidate", X, "--person", person,
                  "--basis", "owner", "--by", "resolve")


def detach(b):
    return b.core("detach", "--lock", "resolve", "--candidate", X, "--by", "resolve")


def correct(b, *places):
    doc = b.json_file("correct", [{"candidate_id": X, "places": list(places)}])
    return b.core("correct", "--lock", "resolve", "--by", "resolve", "--json-file", doc)


def line_of(b, rel, fragment):
    return next(i for i, line in enumerate(b.read(rel).split("\n"), 1) if fragment in line)


class Case(unittest.TestCase):
    def base(self, body, second=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        b = PeopleBase(tmp.name, body=body)
        if second is not None:
            b.write(DERIVED, derived(second))
            b.set_buffer([occurrence(files=(NOTE, DERIVED))])
        return b


class BlockIdTests(unittest.TestCase):
    def test_no_marker_inside_or_right_after_a_block_id(self):
        for text in ("- [ ] Отдать ^task-ivan-gives-alex-the-role\n", "- [ ] Письмо ^task-letter-to-alex\n"):
            with self.subTest(text=text):
                self.assertEqual(pl.place_markers(text, X, "Alex"), (text, 0))

    def test_a_name_beside_a_block_id_is_marked(self):
        out, n = pl.place_markers("- [ ] Отдать Alex ^task-ivan-gives-alex\n", X, "Alex")
        self.assertEqual((out, n), (f"- [ ] Отдать Alex{M} ^task-ivan-gives-alex\n", 1))

    def test_a_caret_in_prose_is_not_a_block_id(self):
        self.assertEqual(pl.place_markers("x^2 Alex\n", X, "Alex")[1], 1)

    def test_check_names_a_marker_in_a_block_id(self):
        for tail in (f"^task-ask-alex{M}-the-ba", f"^task-ask-alex{M}"):
            with self.subTest(tail=tail), tempfile.TemporaryDirectory() as tmp:
                b = PeopleBase(tmp, body=f"- [ ] Спросить {tail}\n")
                b.set_buffer([occurrence(name_written="Alex", name_display="Alex", quote="Alex обещал.")])
                found = b.check()
                self.assertEqual(found.get("marker-misplaced"), [f"{NOTE}:{X}"])
                self.assertTrue(pl.gate_failed(found))


class CheckTests(Case):
    """`check` names a place signed for a namesake, before the answer and after."""

    def test_an_open_mention_that_also_marks_a_namesake(self):
        b = self.base(f"Саша{M} обещал, а Саша{M} Фронтендов спорил.\n")
        self.assertEqual(b.check(), {"marker-on-namesake": [f"{NOTE}:{X}"]})
        self.assertFalse(pl.gate_failed(b.check()))
        correct(b, {"path": NOTE, "line": line_of(b, NOTE, "спорил"), "n": 2, "person": FRONTEND})
        self.assertEqual(b.check(), {})

    def test_an_open_mention_of_one_person_is_not_a_finding(self):
        b = self.base(f"Саша{M} Фронтендов спорил.\n")
        self.assertEqual(b.check(), {})

    def test_a_link_on_a_namesake(self):
        b = self.base(f"Саша{M} Фронтендов спорил.\n")
        attach(b)
        self.assertEqual(b.check(), {"marker-on-namesake": [f"{NOTE}:{X}"]})
        detach(b)
        attach(b, person=FRONTEND)
        self.assertEqual(b.check(), {})


class SpellingTests(unittest.TestCase):
    def test_cases_of_an_adjectival_surname_are_one(self):
        self.assertTrue(pl.spells("Плиточинского", "Плиточинский"))
        self.assertTrue(pl.spells("Плиточинским", "Плиточинский"))

    def test_different_surnames_are_two(self):
        self.assertFalse(pl.spells("Фронтендов", "Прорабов"))

    def test_the_next_word_is_a_surname_only_when_capitalised(self):
        self.assertEqual(pl.next_surname("Саша Прорабов", 4), "Прорабов")
        for text in ("Саша пришёл", "Саша, Прорабов", "Саша QA", "Саша Ян"):
            self.assertIsNone(pl.next_surname(text, 4), text)


class AttachTests(Case):
    def test_a_place_with_a_namesakes_surname_takes_no_link(self):
        b = self.base(f"Саша{M} обещал.\nСаша{M} Фронтендов спорил.\n")
        before = b.snapshot()
        self.assertEqual(attach(b)[0], 0)
        self.assertIn(f"{LINK} обещал.\nСаша Фронтендов спорил.\n", b.read(NOTE))
        self.assertEqual(b.check(), {})
        self.assertEqual(detach(b)[0], 0)
        self.assertEqual(b.read(NOTE), before[NOTE].decode("utf-8"))

    def test_the_persons_own_surname_in_any_case_keeps_the_link(self):
        b = self.base(f"Саша{M} Прорабов обещал.\nСаша{M} Прорабову верит.\nСаша{M} пришёл.\n")
        attach(b)
        self.assertEqual(b.read(NOTE).count(LINK), 3)

    def test_an_unknown_capitalised_word_keeps_the_link(self):
        b = self.base(f"Саша{M} Виталию помог.\nСаша{M} пришёл.\n")
        attach(b)
        self.assertEqual(b.read(NOTE).count(LINK), 2)

    def test_the_only_place_stays_with_the_answer(self):
        b = self.base(f"Саша{M} Фронтендов обещал.\n")
        attach(b)
        self.assertIn(f"{LINK} Фронтендов", b.read(NOTE))

    def test_a_note_about_the_namesake_only_is_left_alone(self):
        b = self.base(f"Саша{M} обещал.\n", second=f"Саша{M} Фронтендов спорил.\n")
        before = b.read(DERIVED)
        attach(b)
        text = b.read(DERIVED)
        self.assertIn("Саша Фронтендов спорил.", text)
        self.assertNotIn(FOREMAN, text)
        self.assertEqual(b.journal()[-1]["dropped"], [DERIVED])
        self.assertNotIn("20260911-insight-example", b.read(f"3_resources/people/{FOREMAN}.md"))
        self.assertEqual(b.check(), {})
        detach(b)
        self.assertEqual(b.read(DERIVED), before)
        # Reopened with places of both people: the next answer would sign them all.
        self.assertEqual(b.check(), {"marker-on-namesake": [f"{DERIVED}:{X}"]})


class CorrectTests(Case):
    BODY = f"Саша{M} обещал закончить.\n- про Сашу: мы Саша{M} повысили\n| Саша{M} | прораб |\n"

    def test_one_place_becomes_prose_and_the_rest_stands(self):
        b = self.base(self.BODY)
        attach(b)
        code, out = correct(b, {"path": NOTE, "line": line_of(b, NOTE, "повысили")})
        self.assertEqual((code, out), (0, {"corrected": [X], "refused": []}))
        text = b.read(NOTE)
        self.assertIn("мы Саша повысили", text)
        self.assertIn(f"{LINK} обещал", text)
        self.assertIn(f"| [[{FOREMAN}\\|Саша]]{M} |", text)
        self.assertEqual([d["action"] for d in b.journal()[-3:]], ["attach", "detach", "attach"])
        self.assertEqual(b.check(), {})

    def test_nothing_puts_the_link_back(self):
        b = self.base(self.BODY)
        attach(b)
        correct(b, {"path": NOTE, "line": line_of(b, NOTE, "повысили")})
        before = b.snapshot()
        for args in (("apply-pending", "--lock", "lint"), ("apply-known", "--lock", "lint", "--by", "lint")):
            self.assertEqual(b.core(*args)[0], 0)
        self.assertEqual(b.snapshot(), before)

    def test_a_place_goes_to_the_person_it_names(self):
        b = self.base(self.BODY)
        attach(b)
        correct(b, {"path": NOTE, "line": line_of(b, NOTE, "повысили"), "person": FRONTEND})
        text = b.read(NOTE)
        self.assertIn(f"мы [[{FRONTEND}|Саша]] повысили", text)
        self.assertEqual(set(pl.fm_items(text, "people")), {OWNER, FOREMAN, FRONTEND})
        self.assertIn(NOTE_ID, b.read(f"3_resources/people/{FRONTEND}.md"))
        self.assertEqual(b.check(), {})
        detach(b)
        self.assertIn(f"мы [[{FRONTEND}|Саша]] повысили", b.read(NOTE))
        self.assertIn(FRONTEND, pl.fm_items(b.read(NOTE), "people"))

    def test_the_second_name_on_a_line(self):
        b = self.base(f"Саша{M} сказал, что Саша{M} уйдёт.\n")
        attach(b)
        correct(b, {"path": NOTE, "line": line_of(b, NOTE, "уйдёт"), "n": 2})
        self.assertIn(f"{LINK} сказал, что Саша уйдёт.", b.read(NOTE))
        self.assertEqual(b.check(), {})

    def test_places_the_answer_itself_released_do_not_shift_the_count(self):
        b = self.base(f"Саша{M} Фронтендов и Саша{M} спорили, Саша{M} ушёл.\n")
        attach(b)
        correct(b, {"path": NOTE, "line": line_of(b, NOTE, "спорили"), "n": 2})
        self.assertIn(f"Саша Фронтендов и {LINK} спорили, Саша ушёл.", b.read(NOTE))
        self.assertEqual(b.check(), {})

    def test_a_released_place_never_becomes_the_answer(self):
        b = self.base(f"Саша{M} ушёл.\nСаша{M} Фронтендов спорил.\n")
        attach(b)
        before = b.snapshot()
        out = correct(b, {"path": NOTE, "line": line_of(b, NOTE, "ушёл")})[1]
        self.assertEqual(out["refused"][0]["error"], "E_NOTHING_LEFT")
        self.assertEqual(b.snapshot(), before)

    def test_two_people_on_one_line(self):
        b = self.base(f"Саша{M}, Саша{M} и Саша{M} спорили.\n")
        attach(b)
        line = line_of(b, NOTE, "спорили")
        code, out = correct(b, {"path": NOTE, "line": line, "n": 1, "person": FRONTEND},
                            {"path": NOTE, "line": line, "n": 3})
        self.assertEqual(out["refused"], [])
        self.assertIn(f"[[{FRONTEND}|Саша]], {LINK} и Саша спорили.", b.read(NOTE))
        self.assertEqual(b.check(), {})

    def test_a_line_changed_later_is_not_drift(self):
        b = self.base(f"- [ ] Саша{M} Фронтендов и Саша{M} спорят ^task-argue\nСаша{M} ушёл.\n")
        attach(b)
        b.write(NOTE, b.read(NOTE).replace("- [ ]", "- [x]"))
        self.assertEqual(b.check(), {})
        self.assertEqual(detach(b)[0], 0)
        self.assertEqual(b.read(NOTE).count(M), 3)
        self.assertEqual(b.check(), {"marker-on-namesake": [f"{NOTE}:{X}"]})

    def test_an_interrupted_correction_is_finished(self):
        for stop in (1, 2, 4, 7, 9, 11):
            with self.subTest(stop=stop):
                b = self.base(self.BODY)
                attach(b)
                doc = b.json_file("correct", [{"candidate_id": X, "places": [
                    {"path": NOTE, "line": line_of(b, NOTE, "повысили")}]}])
                args = SimpleNamespace(root=str(b.root), lock="resolve", by="resolve", json_file=str(doc))
                real, calls = pl.apply_edit, []

                def killed(root, edit):
                    if Path(root) == b.root:
                        calls.append(edit)
                        if len(calls) == stop:
                            raise KeyboardInterrupt
                    return real(root, edit)

                with mock.patch.object(pl, "apply_edit", killed), self.assertRaises(KeyboardInterrupt):
                    people_core.cmd_correct(args)
                self.assertEqual(b.core("apply-pending", "--lock", "lint")[1]["drift"], [])
                self.assertIn("мы Саша повысили", b.read(NOTE))
                self.assertEqual(b.read(NOTE).count(M), 2)
                self.assertEqual(b.check(), {})

    def test_a_note_with_no_place_left_drops_the_person(self):
        b = self.base(f"Саша{M} обещал.\n", second=f"Саша{M} спорил.\n")
        attach(b)
        correct(b, {"path": DERIVED, "line": line_of(b, DERIVED, "спорил")})
        self.assertNotIn(FOREMAN, b.read(DERIVED))
        self.assertNotIn("20260911-insight-example", b.read(f"3_resources/people/{FOREMAN}.md"))
        self.assertEqual(b.check(), {})
        detach(b)
        self.assertNotIn(X, b.read(DERIVED))
        self.assertEqual(attach(b, FRONTEND)[0], 0)
        self.assertNotIn(FRONTEND, b.read(DERIVED))
        self.assertEqual(b.check(), {})

    def test_an_executor(self):
        b = self.base(f"Саша{M} обещал.\n- [ ] **@Саша**{M} закончить ^task-finish\n")
        attach(b)
        correct(b, {"path": NOTE, "line": line_of(b, NOTE, "^task-finish"), "person": FRONTEND})
        self.assertIn(f"- [ ] **@{FRONTEND}** закончить ^task-finish", b.read(NOTE))
        self.assertEqual(b.check(), {})

    def test_an_open_mention_loses_a_place_and_the_answer_skips_it(self):
        b = self.base(self.BODY)
        correct(b, {"path": NOTE, "line": line_of(b, NOTE, "повысили"), "person": FRONTEND})
        text = b.read(NOTE)
        self.assertIn(f"мы [[{FRONTEND}|Саша]] повысили", text)
        self.assertEqual(text.count(M), 2)
        self.assertIn(X, pl.fm_items(text, "people_pending"))
        self.assertEqual(b.check(), {})
        self.assertEqual(b.core("apply-pending", "--lock", "lint")[1], {"applied": [], "drift": []})
        attach(b)
        self.assertIn(f"мы [[{FRONTEND}|Саша]] повысили", b.read(NOTE))
        self.assertEqual(b.read(NOTE).count(M), 2)
        self.assertEqual(b.check(), {})
        detach(b)
        self.assertEqual(b.read(NOTE).count(M), 2)
        self.assertEqual(b.check(), {})

    def test_an_open_mention_leaves_a_note_that_is_not_about_it(self):
        b = self.base(f"Саша{M} обещал.\n", second=f"Саша{M} спорил.\n")
        correct(b, {"path": DERIVED, "line": line_of(b, DERIVED, "спорил")})
        self.assertNotIn(X, b.read(DERIVED))
        attach(b)
        self.assertNotIn(FOREMAN, b.read(DERIVED))
        self.assertEqual(b.check(), {})

    def test_lines_of_a_batch_count_from_the_text_before_it(self):
        other = X[:-1] + "2"
        mark = f"<!--cand:{other}-->"
        b = self.base(f"Саша{M} обещал.\nСаша{M} спорил.\nСаша{mark} ушёл.\nСаша{mark} пришёл.\nСаша{mark} ждал.\n")
        b.set_buffer([occurrence(), occurrence(other)])
        doc = b.json_file("correct", [
            {"candidate_id": X, "places": [{"path": NOTE, "line": line_of(b, NOTE, "спорил"), "person": FRONTEND}]},
            {"candidate_id": other, "places": [{"path": NOTE, "line": line_of(b, NOTE, "пришёл")}]}])
        before = b.read(NOTE).count("\n")
        out = b.core("correct", "--lock", "resolve", "--by", "resolve", "--json-file", doc)[1]
        self.assertEqual(out, {"corrected": [X, other], "refused": []})
        self.assertGreater(b.read(NOTE).count("\n"), before)
        self.assertIn("\nСаша пришёл.\n", b.read(NOTE))
        self.assertEqual(b.read(NOTE).count(mark), 2)

    def test_refusals_change_nothing(self):
        b = self.base(f"Саша{M} обещал.\n")
        out = correct(b, {"path": NOTE, "line": line_of(b, NOTE, "обещал")})[1]
        self.assertEqual(out["refused"][0]["error"], "E_NOTHING_LEFT")
        attach(b)
        before = b.snapshot()
        line = line_of(b, NOTE, "обещал")
        for place, error in (({"path": NOTE, "line": 1}, "E_PLACE_INVALID"),
                             ({"path": NOTE, "line": line, "n": 2}, "E_PLACE_INVALID"),
                             ({"path": "none.md", "line": 1}, "E_PLACE_INVALID"),
                             ({"path": NOTE}, "E_SCHEMA"),
                             ({"path": NOTE, "line": line, "person": "nobody"}, "E_PERSON_NOT_LIVE"),
                             ({"path": NOTE, "line": line, "person": FOREMAN}, "E_SCHEMA"),
                             ({"path": NOTE, "line": line}, "E_NOTHING_LEFT")):
            with self.subTest(error=error, place=place):
                self.assertEqual(correct(b, place)[1]["refused"][0]["error"], error)
                self.assertEqual(b.snapshot(), before)


class HandUndoTests(Case):
    """What the owner took out of a note by hand stays out."""

    def test_a_link_taken_out_by_hand_is_not_put_back(self):
        b = self.base(f"Саша{M} обещал.\n")
        attach(b)
        text = b.read(NOTE).replace(LINK, f"Саша{M}")
        text = pl.fm_remove(pl.fm_remove(text, "people", FOREMAN), "tags", f"person/{FOREMAN}")
        b.write(NOTE, text)
        self.assertEqual(b.core("apply-pending", "--lock", "lint")[1],
                         {"applied": [], "drift": [b.journal()[-1]["decision_id"]]})
        self.assertEqual(b.read(NOTE), text)
        self.assertIn("decision-drift", b.check())
        self.assertEqual(detach(b)[0], 0)
        self.assertIn(X, pl.fm_items(b.read(NOTE), "people_pending"))
        self.assertNotIn("20260911", b.read(f"3_resources/people/{FOREMAN}.md"))
        self.assertEqual(b.check(), {})

    def test_a_decision_undone_whole_is_told_by_a_later_one(self):
        b = self.base(f"Саша{M} обещал.\n")
        other = X[:-1] + "2"
        b.write(DERIVED, derived(f"Саша{M} ушёл.\n").replace(X, other))
        b.set_buffer([occurrence(), occurrence(other, files=(DERIVED,))])
        before = {rel: b.read(rel) for rel in (NOTE, f"3_resources/people/{FOREMAN}.md")}
        attach(b)
        b.core("attach", "--lock", "resolve", "--candidate", other, "--person", FRONTEND,
               "--basis", "owner", "--by", "resolve")
        for rel, text in before.items():
            b.write(rel, text)
        self.assertEqual(b.core("apply-pending", "--lock", "lint")[1]["applied"], [])
        self.assertEqual(b.read(NOTE), before[NOTE])

    def test_one_of_two_links_taken_out_by_hand(self):
        b = self.base(f"Саша{M} обещал.\nСаша{M} ушёл.\n")
        attach(b)
        b.write(NOTE, b.read(NOTE).replace(f"{LINK} ушёл", f"Саша{M} ушёл"))
        self.assertEqual(detach(b)[0], 0)
        self.assertEqual(b.read(NOTE).count(f"Саша{M}"), 2)
        self.assertNotIn(FOREMAN, b.read(NOTE))


if __name__ == "__main__":
    unittest.main()
