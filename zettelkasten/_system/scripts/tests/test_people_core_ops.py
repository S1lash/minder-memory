"""Core operations of S5 (SDD §9.2, §16.2 B5, §8.1 C.2): `fix-people-values`,
`place-markers`, `match`, and `apply-pending` reporting drift.

Every name is invented; each base is a synthetic `TemporaryDirectory`.
"""

from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    BUFFER, FOREMAN, FRONTEND, NOTE, NOTE_ID, OWNER, X, Y,
    PeopleBase, decision, legacy_creates, note_text, occurrence,
)
import people_core  # type: ignore
import people_lib as pl  # type: ignore


def fix(b):
    return b.core("fix-people-values", "--lock", "lint")


class FixPeopleValuesInterruptedTests(unittest.TestCase):
    def test_a_run_that_dies_leaves_nothing_unanswerable(self):
        """The buffer is what the queue asks about; the note is what an answer
        edits. An occurrence written before its surface survives the crash as a
        question nobody can answer — so the surface goes first."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал.\n",
                                    people=(OWNER, "petya-NEW", "vasya-unknown")))
            before = {o["candidate_id"] for o in b.buffer()}
            with mock.patch.object(people_core.pl, "_write_text", side_effect=RuntimeError("disk")):
                with self.assertRaises(RuntimeError):
                    people_core.fix_people_values(b.root)
            added = [o for o in b.buffer() if o["candidate_id"] not in before]
            self.assertEqual(added, [])


class FixPeopleValuesTests(unittest.TestCase):
    def test_id_with_text_becomes_the_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал.\n",
                                    people=(OWNER, f"{FOREMAN} (прораб, ремонт)")))
            buffer = b.read(BUFFER)
            self.assertEqual(fix(b), (0, {"fixed": 1, "occurrences": 0, "undated": []}))
            self.assertEqual(pl.fm_items(b.read(NOTE), "people"), [OWNER, FOREMAN])
            self.assertEqual(b.read(BUFFER), buffer)

    def test_new_and_unknown_values_become_historical_occurrences(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал.\n",
                                    people=(OWNER, "petya-NEW", "vasya-unknown")))
            self.assertEqual(fix(b), (0, {"fixed": 0, "occurrences": 2, "undated": []}))
            text = b.read(NOTE)
            self.assertEqual(pl.fm_items(text, "people"), [OWNER])
            added = [o for o in b.buffer() if o["candidate_id"] not in (X,)]
            self.assertEqual(sorted((o["name_written"], o["name_display"]) for o in added),
                             [("petya-NEW", "petya"), ("vasya-unknown", "vasya")])
            for occ in added:
                self.assertEqual(pl.validate_occurrence(occ), [])
                self.assertEqual((occ["captured_by"], occ["quote"], occ["quote_origin"], occ["files"],
                                  occ["record_id"], occ["record_date"]),
                                 ("backfill", "", "none", [NOTE], NOTE_ID, "2026-09-11"))
                self.assertIn(occ["candidate_id"], pl.fm_items(text, "people_pending"))
            self.assertEqual(len(b.journal()), len(legacy_creates()))

    def test_second_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал.\n", people=(OWNER, "petya-NEW")))
            fix(b)
            before = b.snapshot()
            self.assertEqual(fix(b), (0, {"fixed": 0, "occurrences": 0, "undated": []}))
            self.assertEqual(b.snapshot(), before)

    def test_registry_ids_and_the_owner_are_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал.\n", people=(OWNER, FRONTEND)))
            before = b.snapshot()
            self.assertEqual(fix(b), (0, {"fixed": 0, "occurrences": 0, "undated": []}))
            self.assertEqual(b.snapshot(), before)

    def test_only_the_lint_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(b.run("fix-people-values", "--lock", "resolve").returncode, 2)


class PlaceMarkersTests(unittest.TestCase):
    BODY = "Саша пришёл, потом Саша ушёл.\n"

    def _base(self, tmp):
        b = PeopleBase(tmp)
        b.write(NOTE, note_text(self.BODY, pending=()))
        b.set_buffer([occurrence(Y, captured_by="backfill", quote="", quote_origin="none",
                                 proposed_id=None, proposal_evidence=None)])
        return b

    def _marks(self, b, marks):
        text = b.read(NOTE)
        first = text.index("Саша")
        second = text.index("Саша", first + 1)
        offsets = {"first": first, "second": second}
        doc = [{"candidate_id": Y, "path": NOTE,
                "marks": [{"offset": offsets.get(k, k), "verdict": v} for k, v in marks]}]
        return b.core("place-markers", "--lock", "lint", "--json-file", b.json_file("marks", doc))

    def test_this_places_a_marker_and_the_pending_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self._base(tmp)
            self.assertEqual(self._marks(b, [("first", "this"), ("second", "other")]), (0, {"placed": 1}))
            self.assertEqual(b.read(NOTE), note_text(f"Саша<!--cand:{Y}--> пришёл, потом Саша ушёл.\n",
                                                     pending=(Y,)))
            self.assertEqual(b.journal(), legacy_creates())

    def test_other_and_unknown_add_only_the_pending_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self._base(tmp)
            self.assertEqual(self._marks(b, [("first", "other"), ("second", "unknown")]), (0, {"placed": 0}))
            self.assertEqual(b.read(NOTE), note_text(self.BODY, pending=(Y,)))

    def test_offset_that_is_not_a_match_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self._base(tmp)
            before = b.snapshot()
            code, out = self._marks(b, [(3, "this")])
            self.assertEqual((code, out["error"]), (6, "E_OFFSET_INVALID"))
            self.assertEqual(b.snapshot(), before)

    def test_candidate_must_be_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self._base(tmp)
            b.set_journal(legacy_creates() + [decision("dismiss", cid=Y, reason="one_off")])
            before = b.snapshot()
            code, out = self._marks(b, [("first", "this")])
            self.assertEqual((code, out["error"]), (6, "E_NOT_OPEN"))
            self.assertEqual(b.snapshot(), before)


class PlaceMarkersOverlapTests(unittest.TestCase):
    def test_offset_inside_another_candidates_marked_name_is_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            full = "cand-20260911-1a2b3c4d-sasha-prorabov-1"
            b.write(NOTE, note_text(f"Саша Прорабов<!--cand:{full}--> пришёл.\n", pending=(full,)))
            b.set_buffer([
                occurrence(full, name_written="Саша Прорабов", name_display="Саша Прорабов",
                           surname_display="Прорабов", quote="Саша Прорабов пришёл.",
                           proposed_id=None, proposal_evidence=None),
                occurrence(Y, captured_by="backfill", quote="", quote_origin="none",
                           proposed_id=None, proposal_evidence=None),
            ])
            before = b.snapshot()
            doc = [{"candidate_id": Y, "path": NOTE,
                    "marks": [{"offset": b.read(NOTE).index("Саша"), "verdict": "this"}]}]
            code, out = b.core("place-markers", "--lock", "lint", "--json-file", b.json_file("marks", doc))
            self.assertEqual((code, out["error"]), (6, "E_OFFSET_INVALID"))
            self.assertEqual(b.snapshot(), before)


class MatchTests(unittest.TestCase):
    def _base(self, tmp):
        b = PeopleBase(tmp)
        z = "cand-20260911-1a2b3c4d-ivan-1"
        w = "cand-20260911-1a2b3c4d-shurik-stroev-1"
        b.write(NOTE, note_text(f"Саша<!--cand:{X}-->, Саша<!--cand:{Y}-->, Иван<!--cand:{z}-->, "
                                f"Шурик Строев<!--cand:{w}-->.\n", pending=(X, Y, z, w)))
        b.set_buffer([
            occurrence(X),
            occurrence(Y, captured_by="backfill", quote="", quote_origin="none", proposed_id=None,
                       proposal_evidence=None, captured_at="2026-09-11T23:05:00Z"),
            occurrence(z, name_written="Иван", name_display="Иван", quote="Иван пришёл.",
                       proposed_id=None, proposal_evidence=None),
            occurrence(w, name_written="Шурик Строев", name_display="Шурик Строев", quote="Шурик Строев пришёл.",
                       proposed_id=None, proposal_evidence=None),
        ])
        path = f"3_resources/people/{FOREMAN}.md"
        b.write(path, b.read(path).replace("aliases: []", "aliases:\n  - Шурик Строев"))
        return b, z, w

    def test_match_by_first_key_and_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, z, w = self._base(tmp)
            code, out = b.core("match", "--person", FOREMAN)
            self.assertEqual(code, 0, out)
            self.assertEqual(sorted((c["anchor"], tuple(c["candidates"]), c["reason"]) for c in out["clusters"]),
                             sorted([(X, (X,), "first_key"), (Y, (Y,), "first_key"), (w, (w,), "alias")]))

    def test_match_by_name_display(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, z, w = self._base(tmp)
            code, out = b.core("match", "--name-display", "Иван")
            self.assertEqual((code, [c["anchor"] for c in out["clusters"]]), (0, [z]))

    def test_closed_clusters_are_not_matched(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, z, w = self._base(tmp)
            b.set_journal(legacy_creates() + [decision("dismiss", cid=Y, reason="one_off")])
            code, out = b.core("match", "--person", FOREMAN)
            self.assertNotIn(Y, [c["anchor"] for c in out["clusters"]])


class ApplyPendingDriftTests(unittest.TestCase):
    def test_drift_is_reported_and_classed(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            edit = {"kind": "body", "path": NOTE, "before": "Такой строки нет.", "after": "И такой нет.", "count": 1}
            d = decision("attach", target=FOREMAN, edits=[edit], ts="2026-09-12T01:02:03Z")
            b.set_journal(legacy_creates() + [d])
            before = b.snapshot()
            self.assertEqual(b.core("apply-pending", "--lock", "lint"), (0, {"applied": [], "drift": [d["decision_id"]]}))
            self.assertEqual(b.snapshot(), before)
            self.assertEqual(b.check().get("decision-drift"), [d["decision_id"]])


if __name__ == "__main__":
    unittest.main()
