"""`people_core.py forget` (SDD §12.4, §5.7 T15, §5.9 archive): E35, E46.

Every name is invented; each base is a synthetic `TemporaryDirectory`.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FOREMAN_NOTE, FRONTEND, JOURNAL, NOTE, OWNER, REG, X,
    PeopleBase, decision, legacy_creates, note_text,
)
from tests.test_people_render_queue import ARCHIVE, X_TEXTS, queue_base, render  # type: ignore
import identity_audit as ia  # type: ignore
import people_core  # type: ignore
import people_lib as pl  # type: ignore

PROFILE = f"3_resources/people/{FOREMAN}.md"
REASON = "one-off contact"
OLD = "sasha-prorab-example"

FOREMAN_RECORD = (f"---\nid: 20260815-meeting-example-foreman\nlayer: record\ncreated: 2026-08-15\n"
                  f"people:\n  - {FOREMAN}\n---\n\n"
                  f"Встретил [[{FOREMAN}]] у дома.\n"
                  f"- [ ] **@{FOREMAN}** привезти плитку\n\n"
                  f"| кто | что |\n|---|---|\n| [[{FOREMAN}\\|Саша]] | плитка |\n\n"
                  f"Путь: [[3_resources/people/{FOREMAN}|Прораб]].\n"
                  f"Слово {FOREMAN} в прозе остаётся.\n")


def attach(b, cid=X, person=FOREMAN):
    return b.core("attach", "--lock", "resolve", "--candidate", cid, "--person", person,
                  "--basis", "owner", "--by", "resolve")


def forget(b, person=FOREMAN, reason=REASON):
    return b.core("forget", "--lock", "resolve", "--person", person, "--reason", reason)


def residue(root, identity):
    result = ia.audit(root, specs=(ia.PEOPLE_SPEC,), identity=identity)
    return result["residue_count"]


FENCED_RECORD = (f"---\nid: 20260815-meeting-example-foreman\nlayer: record\ncreated: 2026-08-15\n"
                 f"people:\n  - {FOREMAN}\n---\n\n"
                 f"Вчера [[{FOREMAN}|Саша]] обещал прислать смету.\n\n"
                 "```text\n"
                 f"Вчера [[{FOREMAN}|Саша]] обещал прислать смету.\n"
                 "```\n")


class ForgetDerivedTests(unittest.TestCase):
    """What `forget` does not touch, it names.

    TASKS.md, CALENDAR.md and the rendered views are derived: they are rebuilt
    from the layers they summarise, so forget does not edit them — and until the
    next rebuild the person the owner was told is gone still stands in their task
    list. Silence there reads as «it is done»."""

    def test_the_result_names_what_a_rebuild_still_has_to_clear(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(attach(b)[0], 0)
            b.write("_system/TASKS.md", f"# Tasks\n\n- [ ] позвонить [[{FOREMAN}]]\n")
            code, out = forget(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(out["derived_pending"], ["_system/TASKS.md"])
            self.assertIn(FOREMAN, b.read("_system/TASKS.md"))  # untouched on purpose

    def test_a_base_with_nothing_derived_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(attach(b)[0], 0)
            code, out = forget(b)
            self.assertEqual((code, out["derived_pending"]), (0, []))


class ForgetSpanTests(unittest.TestCase):
    """Undoing a link puts back the owner's own word.

    In the assignee form the owner's word is replaced by the person's id when
    the link is made, so undoing it has to read the word out of that very edit
    (§5.3). Substituting the registry name writes into the record a word that
    was never in it."""

    def test_the_assignee_form_comes_back_as_the_owner_wrote_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"- [ ] **@Саша**<!--cand:{X}--> привезти плитку\n", pending=(X,)))
            self.assertEqual(attach(b)[0], 0)
            self.assertIn(f"**@{FOREMAN}**", b.read(NOTE))
            code, out = forget(b)
            self.assertEqual(code, 0, out)
            self.assertIn("- [ ] **@Саша** привезти плитку", b.read(NOTE))


class ForgetFenceTests(unittest.TestCase):
    def test_a_quote_inside_a_fence_keeps_the_owner_words(self):
        """The engine owns the markup it wrote, never the text a fence holds:
        inside a fence the same line is a transcript the owner pasted."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(FOREMAN_NOTE, FENCED_RECORD)
            self.assertEqual(attach(b)[0], 0)
            code, out = forget(b)
            self.assertEqual(code, 0, out)
            body = b.read(FOREMAN_NOTE)
            self.assertIn("\nВчера Саша обещал прислать смету.\n\n```text\n", body)
            self.assertIn(f"```text\nВчера [[{FOREMAN}|Саша]] обещал прислать смету.\n```", body)


class ForgetTests(unittest.TestCase):
    def test_forget_unlinks_record_body_markup(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(FOREMAN_NOTE, FOREMAN_RECORD)
            self.assertEqual(attach(b)[0], 0)
            code, out = forget(b)
            self.assertEqual(code, 0, out)

            self.assertEqual(b.read(NOTE), note_text("Саша обещал закончить стяжку.\n", pending=(),
                                                     tags=("meeting",)))
            body = b.read(FOREMAN_NOTE).split("---\n", 2)[2]
            self.assertEqual(body, "\nВстретил Саша Прорабов у дома.\n"
                                   "- [ ] **@Саша Прорабов** привезти плитку\n\n"
                                   "| кто | что |\n|---|---|\n| Саша | плитка |\n\n"
                                   "Путь: Прораб.\n"
                                   f"Слово {FOREMAN} в прозе остаётся.\n")
            self.assertNotIn(FOREMAN, pl.fm_items(b.read(FOREMAN_NOTE), "people"))
            self.assertFalse((b.root / PROFILE).exists())

            registry = b.read(REG)
            self.assertNotIn(f"| {FOREMAN} | Саша Прорабов |", registry)
            self.assertRegex(registry, rf"\n\| {FOREMAN} \| forget \|  \| \d{{4}}-\d{{2}}-\d{{2}} \| {REASON} \|\n")

            forgets = [d for d in b.journal() if d["action"] == "forget"]
            self.assertEqual([(d["candidate_id"], d["target"]) for d in forgets], [(None, FOREMAN), (X, FOREMAN)])
            self.assertEqual(forgets[0]["gate"]["exit_code"], 0)
            self.assertEqual(forgets[1]["edits"], [])
            gate_log = [json.loads(line) for line in b.read("_system/state/identity-gate.jsonl").splitlines()]
            self.assertEqual([(r["identity"], r["exit_code"]) for r in gate_log], [(FOREMAN, 0)])

            self.assertEqual(b.check(), {})
            self.assertEqual(residue(b.root, FOREMAN), 0)
            self.assertEqual(b.core("state", "--candidate", X, "--json")[1]["candidates"][X]["state"], "FORGOTTEN")

    def test_the_rehearsal_gate_records_nothing(self):
        """Before writing anything, forget replays its edits on a copy and asks
        the gate whether the person is really gone. That rehearsal must leave no
        line in the audit trail — and an empty trail proves nothing here, since
        the copy is thrown away. What is checked is the call itself."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(attach(b)[0], 0)
            real = people_core.run_identity_gate
            seen = []

            def spy(root, pid, record):
                seen.append((str(root), record))
                return real(root, pid, record)

            with mock.patch.object(people_core, "run_identity_gate", spy):
                people_core.plan_forget(b.root, FOREMAN, REASON)  # in process: the rehearsal only
            self.assertEqual(len(seen), 1)
            root, record = seen[0]
            self.assertFalse(record)
            self.assertNotEqual(root, str(b.root))  # it ran on the copy, not on the base

    def test_a_registry_without_the_removed_section_gets_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(REG, re.sub(r"\n## Removed\n.*?(?=\n## |\Z)", "\n", b.read(REG), flags=re.S))
            self.assertNotIn("## Removed", b.read(REG))
            code, out = forget(b, FRONTEND)
            self.assertEqual(code, 0, out)
            self.assertIn(FRONTEND, pl.removed_ids(b.root))
            self.assertEqual(b.read(REG).count("## Removed"), 1)

    def test_forget_gate_failure_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(attach(b)[0], 0)
            # A section link is not a form forget unlinks, so the gate on the copy finds it.
            b.write("2_areas/work/example-note.md", f"---\nid: example-note\n---\n\nСм. [[{FOREMAN}#Контекст]].\n")
            before = b.snapshot()
            code, out = forget(b)
            self.assertEqual((code, out["error"]), (6, "E_RESIDUE"))
            self.assertEqual(b.snapshot(), before)

    def test_forget_refuses_the_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            before = b.snapshot()
            code, out = forget(b, person=OWNER)
            self.assertEqual((code, out["error"]), (6, "E_OWNER"))
            self.assertEqual(b.snapshot(), before)

    def test_forget_needs_a_live_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = forget(b, person="nobody-example")
            self.assertEqual((code, out["error"]), (6, "E_PERSON_NOT_LIVE"))

    def test_forget_requires_the_resolve_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            proc = b.run("forget", "--lock", "lint", "--person", FOREMAN, "--reason", REASON)
            self.assertEqual(proc.returncode, 2)

    def test_interrupted_forget_is_finished_by_apply_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(attach(b)[0], 0)
            decisions = people_core.plan_forget(b.root, FOREMAN, REASON)
            with mock.patch.object(people_core.pl, "apply_edit", side_effect=[None, RuntimeError("killed")]):
                with self.assertRaises(RuntimeError):
                    people_core.commit(b.root, decisions, people_core.journal_snapshot(b.root))
            self.assertIn("decision-not-applied", b.check())
            code, out = b.core("apply-pending", "--lock", "lint")
            self.assertEqual((code, out), (0, {"applied": [decisions[0]["decision_id"]], "drift": []}))
            self.assertEqual(b.check(), {})
            self.assertEqual(residue(b.root, FOREMAN), 0)


class ForgetFoldTests(unittest.TestCase):
    """§5.7 T15: forget after attach of the same person — through a rename — is no conflict."""

    def test_forget_after_rename_is_not_a_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(attach(b)[0], 0)
            # The owner renamed the person after the attach: the attach names the old id.
            rows = b.journal()
            attach_row = rows[-1]
            attach_row["target"] = OLD
            b.set_journal(rows[:-1] + [attach_row])
            b.write(REG, b.read(REG).replace(
                "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n",
                "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
                f"| {OLD} | rename | `{FOREMAN}` | 2026-09-01 | typo |\n"))
            self.assertEqual(forget(b)[0], 0)
            self.assertNotIn("conflicting-decisions", b.check())
            state = b.core("state", "--candidate", X, "--json")[1]["candidates"][X]["state"]
            self.assertEqual(state, "FORGOTTEN")


class ForgetArchiveTests(unittest.TestCase):
    """§5.9: a forgotten subject is resolved by the summary forget."""

    def test_forgotten_subject_is_archived_by_the_summary_forget(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = queue_base(tmp)
            self.assertEqual(render(b, {X: X_TEXTS})[0], 0)
            self.assertEqual(attach(b)[0], 0)
            code, out = forget(b)
            self.assertEqual(code, 0, out)
            summary = next(d for d in b.journal() if d["action"] == "forget" and d["candidate_id"] is None)
            code, out = render(b, {}, date="2026-09-16", run_id="lint-20260916-001")
            self.assertEqual((code, out), (0, {"rendered": [], "archived": [X]}))
            self.assertIn(f"**Resolution-action:** resolved-by {summary['decision_id']}\n", b.read(ARCHIVE))


if __name__ == "__main__":
    unittest.main()
