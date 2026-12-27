"""Write-ahead, locks and the occurrence buffer (SDD §9.1, §9.2): E11, E39, E40,
`E_STATE_CHANGED`, `append-occurrence`."""

from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    BUFFER, FOREMAN, JOURNAL, NOTE, X, Y,
    PeopleBase, note_text, occurrence,
)
import people_core  # type: ignore
import people_lib as pl  # type: ignore


class LockTests(unittest.TestCase):
    def test_core_requires_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp, locks=("lint",))
            before = b.snapshot()
            code, out = b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                               "--basis", "owner", "--by", "resolve")
            self.assertEqual((code, out["error"]), (3, "E_LOCK_NOT_HELD"))
            self.assertEqual(b.snapshot(), before)


class AppendOccurrenceTests(unittest.TestCase):
    def test_appends_and_fills_capture_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(X, Y)))
            occ = occurrence(Y)
            for key in ("schema", "captured_at", "captured_by", "legacy_sha1"):
                occ.pop(key)
            code, out = b.core("append-occurrence", "--lock", "process", "--json-file", b.json_file("occ", occ))
            self.assertEqual((code, out), (0, {"candidate_id": Y}))
            written = b.buffer()[-1]
            self.assertEqual((written["schema"], written["captured_by"], written["legacy_sha1"]),
                             (2, "process", None))
            self.assertRegex(written["captured_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def _named(self, b, name, surname):
        b.write(NOTE, note_text(f"{name}<!--cand:{Y}--> открыл встречу.\n", pending=(Y,)))
        occ = occurrence(Y, name_written=name, name_display=name, surname_display=surname,
                         quote=f"{name} открыл встречу.")
        return b.core("append-occurrence", "--lock", "process", "--json-file", b.json_file("occ", occ))

    def test_the_owner_is_never_a_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            before = b.read(BUFFER)
            code, out = self._named(b, "Ivan Owner", "Owner")
            self.assertEqual((code, out.get("error")), (6, "E_OWNER"))
            self.assertEqual(b.read(BUFFER), before)

    def test_anybody_else_still_is(self):
        """A relative, a namesake, a bare first name — and a known person under
        their full name, whom two rows may share: that is a question, not the owner."""
        for name, surname in (("Maria Owner", "Owner"), ("Ivan Petrov", "Petrov"), ("Ivan", None),
                              ("Саша Прорабов", "Прорабов")):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                code, out = self._named(PeopleBase(tmp), name, surname)
                self.assertEqual((code, out), (0, {"candidate_id": Y}))

    def test_identical_line_is_written_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            before = b.read(BUFFER)
            code, out = b.core("append-occurrence", "--lock", "process",
                               "--json-file", b.json_file("occ", occurrence()))
            self.assertEqual((code, out), (0, {"candidate_id": X, "noop": True}))
            self.assertEqual(b.read(BUFFER), before)

    def test_same_occurrence_captured_later_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            before = b.read(BUFFER)
            code, out = b.core("append-occurrence", "--lock", "process",
                               "--json-file", b.json_file("occ", occurrence(captured_at="2026-09-12T08:00:00Z")))
            self.assertEqual((code, out), (0, {"candidate_id": X, "noop": True}))
            self.assertEqual(b.read(BUFFER), before)

    def test_backslash_in_files_is_a_schema_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(X, Y)))
            before = b.read(BUFFER)
            code, out = b.core("append-occurrence", "--lock", "process",
                               "--json-file", b.json_file("occ", occurrence(Y, files=[NOTE.replace("/", "\\")])))
            self.assertEqual((code, out["error"]), (6, "E_SCHEMA"))
            self.assertEqual(b.read(BUFFER), before)

    def test_append_occurrence_collision(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            before = b.read(BUFFER)
            code, out = b.core("append-occurrence", "--lock", "process",
                               "--json-file", b.json_file("occ", occurrence(record_id="20260912-other-record")))
            self.assertEqual((code, out["error"]), (6, "E_CANDIDATE_ID_COLLISION"))
            self.assertEqual(b.read(BUFFER), before)

    def test_process_occurrence_needs_a_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text("Саша обещал.\n", pending=(X,)))
            code, out = b.core("append-occurrence", "--lock", "process",
                               "--json-file", b.json_file("occ", occurrence(Y)))
            self.assertEqual((code, out["error"]), (6, "E_SURFACE_MISSING"))

    def test_schema_is_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{Y}-->.\n", pending=(X, Y)))
            for bad in (occurrence(Y, quote_origin="guess"),
                        occurrence(Y, quote="Про стяжку поговорили.")):   # quote lacks the name
                code, out = b.core("append-occurrence", "--lock", "process",
                                   "--json-file", b.json_file("occ", bad))
                self.assertEqual((code, out["error"]), (6, "E_SCHEMA"), bad["quote"])

    def test_json_only_from_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            proc = b.run("append-occurrence", "--lock", "process")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--json-file", proc.stderr)
            self.assertIn("required", proc.stderr)
            self.assertNotIn("invalid choice", proc.stderr)


class WriteAheadTests(unittest.TestCase):
    def _plan(self, b):
        return people_core.plan_attach(b.root, [X], FOREMAN, basis="owner", by="resolve")

    def test_apply_pending_redoes_interrupted_operation(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            b = PeopleBase(tmp)
            reference = PeopleBase(tmp2)
            reference.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                           "--basis", "owner", "--by", "resolve")

            decisions = self._plan(b)
            with mock.patch.object(people_core.pl, "apply_edit",
                                   side_effect=[None, RuntimeError("killed")]):
                with self.assertRaises(RuntimeError):
                    people_core.commit(b.root, decisions, people_core.journal_snapshot(b.root))
            self.assertEqual(b.journal()[-1]["decision_id"], decisions[0]["decision_id"])
            self.assertIn("decision-not-applied", b.check())

            code, out = b.core("apply-pending", "--lock", "lint")
            self.assertEqual((code, out), (0, {"applied": [decisions[0]["decision_id"]], "drift": []}))
            self.assertEqual(b.check(), {})
            self.assertEqual(b.read(NOTE), reference.read(NOTE))
            self.assertEqual(b.read(f"3_resources/people/{FOREMAN}.md"),
                             reference.read(f"3_resources/people/{FOREMAN}.md"))

    def test_a_half_applied_operation_is_finished_not_repeated(self):
        """The interruption tests above mock the edit away, so the «successful»
        first call writes nothing and only a full replay from zero is proven.
        Here the first edit really lands, and what apply-pending must do is
        finish the rest without touching it — the case write-ahead exists for."""
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            b = PeopleBase(tmp)
            reference = PeopleBase(tmp2)
            reference.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                           "--basis", "owner", "--by", "resolve")

            decisions = self._plan(b)
            real = people_core.pl.apply_edit
            calls = {"n": 0}

            def apply_then_die(root, edit):
                calls["n"] += 1
                if calls["n"] > 1:
                    raise RuntimeError("killed")
                return real(root, edit)

            with mock.patch.object(people_core.pl, "apply_edit", apply_then_die):
                with self.assertRaises(RuntimeError):
                    people_core.commit(b.root, decisions, people_core.journal_snapshot(b.root))
            first = decisions[0]["edits"][0]
            self.assertTrue(pl.edit_applied(b.root, first))  # it really landed

            code, out = b.core("apply-pending", "--lock", "lint")
            self.assertEqual((code, out), (0, {"applied": [decisions[0]["decision_id"]], "drift": []}))
            self.assertEqual(b.check(), {})
            self.assertEqual(b.read(NOTE), reference.read(NOTE))
            self.assertEqual(b.read(f"3_resources/people/{FOREMAN}.md"),
                             reference.read(f"3_resources/people/{FOREMAN}.md"))

    def test_apply_pending_with_nothing_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(b.core("apply-pending", "--lock", "lint"), (0, {"applied": [], "drift": []}))

    def test_state_changed_between_read_and_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            decisions = self._plan(b)
            snapshot = people_core.journal_snapshot(b.root)
            pl.append_jsonl(b.root / JOURNAL, {"schema": 1, "note": "another run wrote meanwhile"})
            before = b.snapshot()
            with self.assertRaises(people_core.CoreError) as ctx:
                people_core.commit(b.root, decisions, snapshot)
            self.assertEqual((ctx.exception.code, ctx.exception.exit_code), ("E_STATE_CHANGED", 4))
            self.assertEqual(b.snapshot(), before)

    def test_decision_id_already_in_the_journal(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            ts = "2030-01-01T00:00:00Z"
            decisions = people_core.plan_attach(b.root, [X], FOREMAN, basis="owner", by="resolve", ts=ts)
            line = pl.journal_lines(b.root / JOURNAL) + 1
            rows = b.journal()
            rows[0]["decision_id"] = pl.decision_id(X, "attach", FOREMAN, ts, line)
            b.set_journal(rows)
            before = b.snapshot()
            with self.assertRaises(people_core.CoreError) as ctx:
                people_core.commit(b.root, decisions, people_core.journal_snapshot(b.root))
            self.assertEqual(ctx.exception.code, "E_DECISION_ID_TAKEN")
            self.assertEqual(b.snapshot(), before)

    def test_plan_checks_every_edit_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            (b.root / f"3_resources/people/{FOREMAN}.md").unlink()   # the P5 line has nowhere to go
            (b.root / "5_meta/templates/person-template.md").unlink()  # nor can one be made
            before = b.snapshot()
            code, out = b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                               "--basis", "owner", "--by", "resolve")
            self.assertEqual(code, 6)
            # One error, named: allowing either lets one be silently replaced by
            # the other, and they mean different things to whoever reads them.
            self.assertEqual(out["error"], "E_TEMPLATE_MISSING")
            self.assertIn("does not exist", out["message"])
            self.assertEqual(b.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
