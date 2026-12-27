"""Candidate markers in note text: placement, the forms P1–P5, and body edits.

Covers SDD §5.3 (forms and forbidden places) and the `body` rules of §5.6.2:
a fragment when the edit carries the marker on both sides, whole lines
otherwise, one edit per line per decision. Edits only ever run forwards; a
rollback is the inverted edit applied forwards. Every name is invented.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore


def _write(path, text):
    # `Path.write_text(newline=...)` needs Python 3.10; the engine runs on 3.9.
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


V = pl.NameVariants.empty()
X = "cand-20260911-1a2b3c4d-sasha-1"
Y = "cand-20260911-1a2b3c4d-sasha-2"
PID = "sasha-foreman-example"
M = f"<!--cand:{X}-->"


def _variants():
    with tempfile.TemporaryDirectory() as tmp:
        _write(Path(tmp) / "name_variants.template.yaml",
               "groups:\n  sasha: [саша]\ninflection_endings:\n  ru: [а, е, у, ей]\n")
        return pl.load_name_variants(Path(tmp))


INFL = _variants()


def _apply(text: str, edits: list[dict]) -> str:
    for edit in edits:
        text = pl.apply_body_edit(text, edit)
    return text


def _rollback(text: str, edits: list[dict]) -> str:
    return _apply(text, [pl.invert_body_edit(e) for e in reversed(edits)])


class PlaceMarkersTests(unittest.TestCase):
    def test_p1_prose(self):
        out, n = pl.place_markers("Саше надо закончить.\n", X, "Саша", variants=INFL)
        self.assertEqual(out, f"Саше{M} надо закончить.\n")
        self.assertEqual(n, 1)

    def test_p2_table_cell_open_form_is_plain(self):
        out, _ = pl.place_markers("| Саша | прораб |\n", X, "Саша", variants=V)
        self.assertEqual(out, f"| Саша{M} | прораб |\n")

    def test_p3_assignee(self):
        out, _ = pl.place_markers("- [ ] **@Саша** закончить стяжку\n", X, "Саша", variants=V)
        self.assertEqual(out, f"- [ ] **@Саша**{M} закончить стяжку\n")

    def test_p4_bold(self):
        out, _ = pl.place_markers("**Саша** сказал\n", X, "Саша", variants=V)
        self.assertEqual(out, f"**Саша**{M} сказал\n")

    def test_every_allowed_place_is_marked(self):
        out, n = pl.place_markers("Саша пришёл. Потом Саше позвонили.\n", X, "Саша", variants=INFL)
        self.assertEqual(n, 2)
        self.assertEqual(out.count(M), 2)

    def test_idempotent(self):
        once, _ = pl.place_markers("Саша пришёл.\n", X, "Саша", variants=V)
        twice, n = pl.place_markers(once, X, "Саша", variants=V)
        self.assertEqual(twice, once)
        self.assertEqual(n, 0)

    def test_markers_not_inside_wikilink(self):
        text = "Встреча с [[sasha-frontend-example|Саша]] и [[Саша]].\n"
        out, n = pl.place_markers(text, X, "Саша", variants=V)
        self.assertEqual(out, text)
        self.assertEqual(n, 0)

    def test_markers_not_inside_a_wikilink_wrapped_onto_the_next_line(self):
        """A producer wraps its prose, and a wrapped label is still a label: a
        marker in it would link a namesake inside another person's link."""
        text = "Пришёл [[sasha-frontend-example|Саша\n  Фронтендов]] и сказал.\n"
        self.assertEqual(pl.place_markers(text, X, "Саша", variants=V), (text, 0))

    def test_an_unclosed_wikilink_forbids_nothing_beyond_itself(self):
        for text in ("Обрыв [[sasha-frontend-example|\n\nСаша пришёл к [[note]].\n",
                     "Обрыв [[sasha-frontend-example|\nСаша пришёл к [[note]].\n",
                     "Обрыв [[sasha-frontend-example|\n\nСаша пришёл]] домой.\n"):
            with self.subTest(text=text):
                out, n = pl.place_markers(text, X, "Саша", variants=V)
                self.assertEqual(n, 1)
                self.assertIn(f"Саша<!--cand:{X}--> пришёл", out)

    def test_markers_skip_code_comments_urls(self):
        text = (
            "---\ntitle: Саша\npeople: []\n---\n"
            "Код `Саша` в строке.\n"
            "```\nСаша в блоке\n```\n"
            "<!-- Саша в комментарии -->\n"
            "https://example.com/Саша\n"
            "А здесь Саша.\n"
        )
        out, n = pl.place_markers(text, X, "Саша", variants=V)
        self.assertEqual(n, 1)
        self.assertTrue(out.endswith(f"А здесь Саша{M}.\n"))
        self.assertIn("title: Саша\n", out)
        self.assertIn("Саша в блоке", out)

    def test_accepts_name_next_to_a_marker_of_another_candidate(self):
        text = f"Саша<!--cand:{Y}--> и Саша.\n"
        out, n = pl.place_markers(text, X, "Саша", variants=V)
        self.assertEqual(n, 1)
        self.assertEqual(out, f"Саша<!--cand:{Y}--> и Саша{M}.\n")

    def test_offsets_select_matches(self):
        text = "Саша и снова Саша.\n"
        second = text.index("Саша", 1)
        out, n = pl.place_markers(text, X, "Саша", offsets=[second], variants=V)
        self.assertEqual(n, 1)
        self.assertEqual(out, f"Саша и снова Саша{M}.\n")

    def test_invalid_offset_refused(self):
        with self.assertRaises(pl.PeopleError) as ctx:
            pl.place_markers("Саша и снова Саша.\n", X, "Саша", offsets=[2], variants=V)
        self.assertEqual(ctx.exception.code, "E_OFFSET_INVALID")

    def test_offset_in_forbidden_place_refused(self):
        text = "`Саша` и Саша.\n"
        with self.assertRaises(pl.PeopleError) as ctx:
            pl.place_markers(text, X, "Саша", offsets=[1], variants=V)
        self.assertEqual(ctx.exception.code, "E_OFFSET_INVALID")

    def test_markers_crlf_input(self):
        out, n = pl.place_markers("Первая\r\nСаша пришёл.\r\n", X, "Саша", variants=V)
        self.assertEqual(n, 1)
        self.assertNotIn("\r", out)
        self.assertEqual(out, f"Первая\nСаша{M} пришёл.\n")


class MarkerFormsTests(unittest.TestCase):
    def test_reads_open_and_attached_forms(self):
        text = (
            f"Саше{M} надо.\n"
            f"| [[{PID}\\|Саша]]{M} | x |\n"
            f"- [ ] **@{PID}**{M} стяжка\n"
            f"**[[{PID}|Саша]]**{M} сказал\n"
        )
        forms = pl.marker_forms(text, X, "Саша", variants=INFL)
        self.assertEqual([(f.form, f.state, f.pid) for f in forms], [
            ("P1", "open", None),
            ("P2", "attached", PID),
            ("P3", "attached", PID),
            ("P4", "attached", PID),
        ])
        self.assertEqual(forms[0].span, "Саше")

    def test_marker_of_other_candidate_ignored(self):
        self.assertEqual(pl.marker_forms(f"Саша<!--cand:{Y}-->\n", X, "Саша", variants=V), [])


class AttachEditsTests(unittest.TestCase):
    def _roundtrip(self, open_text: str, attached_text: str, display: str = "Саша",
                   variants=V):
        edits = pl.marker_edits(open_text, "_records/meetings/n.md", X, display,
                                to="attached", pid=PID, variants=variants)
        self.assertTrue(all(e["kind"] == "body" for e in edits))
        self.assertTrue(all(M in e["before"] and M in e["after"] for e in edits))
        applied = _apply(open_text, edits)
        self.assertEqual(applied, attached_text)
        self.assertEqual(_rollback(applied, edits), open_text)
        return edits

    def test_p1_fragment_as_in_the_example(self):
        edits = self._roundtrip(f"Саше{M} надо до пятницы.\n",
                                f"[[{PID}|Саше]]{M} надо до пятницы.\n", variants=INFL)
        self.assertEqual(edits, [{
            "kind": "body", "path": "_records/meetings/n.md",
            "before": f"Саше{M}", "after": f"[[{PID}|Саше]]{M}", "count": 1,
        }])

    def test_markers_table_cell_escaped(self):
        self._roundtrip(f"| Саша{M} | прораб |\n", f"| [[{PID}\\|Саша]]{M} | прораб |\n")

    def test_markers_assignee_roundtrip(self):
        self._roundtrip(f"- [ ] **@Саша**{M} стяжка\n", f"- [ ] **@{PID}**{M} стяжка\n")

    def test_markers_bold_name(self):
        self._roundtrip(f"**Саша**{M} сказал\n", f"**[[{PID}|Саша]]**{M} сказал\n")

    def test_identical_fragments_share_one_edit(self):
        edits = self._roundtrip(f"Саша{M} пришёл.\nСаша{M} ушёл.\n",
                                f"[[{PID}|Саша]]{M} пришёл.\n[[{PID}|Саша]]{M} ушёл.\n")
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["count"], 2)

    def test_different_spans_get_separate_edits(self):
        edits = self._roundtrip(f"Саша{M} пришёл, Саше{M} сказали.\n",
                                f"[[{PID}|Саша]]{M} пришёл, [[{PID}|Саше]]{M} сказали.\n",
                                variants=INFL)
        self.assertEqual(sorted(e["before"] for e in edits), sorted([f"Саша{M}", f"Саше{M}"]))

    def test_other_candidate_untouched(self):
        text = f"Саша{M} и Саша<!--cand:{Y}-->.\n"
        edits = pl.marker_edits(text, "n.md", X, "Саша", to="attached", pid=PID, variants=V)
        out = _apply(text, edits)
        self.assertEqual(out, f"[[{PID}|Саша]]{M} и Саша<!--cand:{Y}-->.\n")


class ReleaseEditsTests(unittest.TestCase):
    """`dismiss`/`forget`: `after` carries no marker, so edits are whole lines."""

    def test_dismiss_uses_whole_lines(self):
        text = f"Саша{M} пришёл.\n"
        edits = pl.marker_edits(text, "n.md", X, "Саша", to="released", variants=V)
        self.assertEqual(edits, [{
            "kind": "body", "path": "n.md",
            "before": f"Саша{M} пришёл.", "after": "Саша пришёл.", "count": 1,
        }])

    def test_rollback_leaves_unmarked_name_elsewhere(self):
        text = f"Саша{M} пришёл.\nПотом Саша ушёл.\n"
        edits = pl.marker_edits(text, "n.md", X, "Саша", to="released", variants=V)
        released = _apply(text, edits)
        self.assertEqual(released, "Саша пришёл.\nПотом Саша ушёл.\n")
        self.assertEqual(_rollback(released, edits), text)

    def test_inverted_release_is_whole_line_not_substring(self):
        # D24: the inverted edit has the marker only in `after`; it must still
        # match the line, not the same words inside a longer line.
        text = f"Саша{M} пришёл.\nПотом Саша пришёл.\n"
        edits = pl.marker_edits(text, "n.md", X, "Саша", to="released", variants=V)
        released = _apply(text, edits)
        self.assertEqual(_rollback(released, edits), text)

    def test_several_replacements_in_one_line_are_one_edit(self):
        text = f"**@Саша**{M} и Саша{M} тоже.\n"
        edits = pl.marker_edits(text, "n.md", X, "Саша", to="released", variants=V)
        self.assertEqual(len(edits), 1)
        self.assertEqual(edits[0]["after"], "**@Саша** и Саша тоже.")

    def test_release_attached_forms(self):
        text = (
            f"[[{PID}|Саше]]{M} надо.\n"
            f"| [[{PID}\\|Саша]]{M} |\n"
            f"- [ ] **[[{PID}|Саша]]**{M}\n"
        )
        edits = pl.marker_edits(text, "n.md", X, "Саша", to="released", variants=INFL)
        self.assertEqual(_apply(text, edits), "Саше надо.\n| Саша |\n- [ ] **Саша**\n")


class BodyEditTests(unittest.TestCase):
    def test_invert_swaps_before_and_after(self):
        edit = {"kind": "body", "path": "n.md", "before": "a", "after": "b", "count": 2}
        self.assertEqual(pl.invert_body_edit(edit),
                         {"kind": "body", "path": "n.md", "before": "b", "after": "a", "count": 2})
        self.assertEqual(edit["before"], "a")

    def test_drift_when_count_differs(self):
        edit = {"kind": "body", "path": "n.md", "before": f"Саша{M}",
                "after": f"[[{PID}|Саша]]{M}", "count": 2}
        with self.assertRaises(pl.EditDrift):
            pl.apply_body_edit(f"Саша{M}\n", edit)

    def test_drift_when_the_expected_text_is_gone(self):
        edit = {"kind": "body", "path": "n.md", "before": f"[[{PID}|Саша]]{M}",
                "after": f"Саша{M}", "count": 1}
        with self.assertRaises(pl.EditDrift):
            pl.apply_body_edit(f"Саша{M}\n", edit)

    def test_no_reverse_mode(self):
        edit = {"kind": "body", "path": "n.md", "before": "a", "after": "b", "count": 1}
        with self.assertRaises(TypeError):
            pl.apply_body_edit("a\n", edit, reverse=True)


class P5LineTests(unittest.TestCase):
    def test_format(self):
        self.assertEqual(pl.p5_line("note-id", "Заголовок заметки", "2026-09-11", X),
                         f"- [[note-id|Заголовок заметки]] — 2026-09-11{M}")

    def test_without_marker_for_recognised_people(self):
        self.assertEqual(pl.p5_line("note-id", "Заголовок", "2026-09-11"),
                         "- [[note-id|Заголовок]] — 2026-09-11")



class MarkerInteriorTests(unittest.TestCase):
    """A name spelled like the slug inside another candidate's marker is not a
    mention there: a marker is never placed inside a marker (§19.3 acceptance)."""

    def test_latin_name_does_not_match_inside_a_marker(self):
        text = "Саша<!--cand:cand-20260911-1a2b3c4d-sasha-1--> и sasha пришли.\n"
        at = text.rindex("sasha")
        self.assertEqual(pl.allowed_name_matches(text, "sasha", V), [(at, at + 5)])
        placed, n = pl.place_markers(text, "cand-20260911-9f9f9f9f-sasha-1", "sasha", variants=V)
        self.assertEqual(n, 1)
        self.assertIn("<!--cand:cand-20260911-1a2b3c4d-sasha-1--> и sasha<!--cand:cand-20260911-9f9f9f9f-sasha-1-->", placed)

    def test_a_marker_is_still_a_legal_place(self):
        text = "Саша<!--cand:cand-20260911-1a2b3c4d-sasha-1--> пришёл.\n"
        at = text.index("<!--cand:")
        self.assertFalse(pl._overlaps(at, at + 10, pl.forbidden_spans(text)))


class FenceTests(unittest.TestCase):
    """§9.1: a fence opened by ``` closes only on ``` at least as long; same for ~~~."""

    def test_tilde_inside_backtick_fence_does_not_close_it(self):
        text = "```\n~~~\nЛёша\n```\nЛёша\n"
        last = text.rindex("Лёша")
        self.assertEqual(pl.allowed_name_matches(text, "Лёша", V), [(last, last + 4)])

    def test_longer_fence_needs_a_longer_close(self):
        text = "````\n```\nЛёша\n````\nЛёша\n"
        last = text.rindex("Лёша")
        self.assertEqual(pl.allowed_name_matches(text, "Лёша", V), [(last, last + 4)])

    def test_sections_use_the_same_rule(self):
        lines = ["## A", "```", "~~~", "## B", "```", "## C"]
        self.assertEqual(pl.section_headers(lines), [0, 5])

class SoftWrappedNameTests(unittest.TestCase):
    """A name the producer wrapped across two lines carries no marker: a marker
    there reads as no form at all (`check` class `state-form-mismatch`), and the
    name cannot become a wikilink label without rewriting the owner's line. The
    occurrence stays surfaced by its `people_pending` link."""

    TEXT = "Обсудили с (общая база) и Владимир\n  Дудников «и его парни».\n"

    def test_a_wrapped_name_is_not_an_allowed_match(self):
        self.assertEqual(pl.allowed_name_matches(self.TEXT, "Владимир Дудников", INFL), [])

    def test_no_marker_is_placed_on_it(self):
        text, placed = pl.place_markers(self.TEXT, "cand-20260910-1a2b3c4d-vladimir-1",
                                        "Владимир Дудников", variants=INFL)
        self.assertEqual((placed, text), (0, self.TEXT))

    def test_the_same_name_on_one_line_still_matches(self):
        text = "Обсудили с Владимир Дудников «и его парни».\n"
        self.assertEqual(len(pl.allowed_name_matches(text, "Владимир Дудников", INFL)), 1)


if __name__ == "__main__":
    unittest.main()
