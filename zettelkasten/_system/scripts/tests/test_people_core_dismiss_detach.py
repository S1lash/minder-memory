"""`people_core.py dismiss` and `detach` (SDD §9.2, §6 T11–T14, §12.3):
E10, E36, E44, E45, the dismissal key."""

from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE, NOTE_ID, OWNER, REG, X, Y,
    PeopleBase, decision, legacy_creates, note_text, occurrence,
)
import people_core  # type: ignore
import people_lib as pl  # type: ignore


def attach(b, person=FOREMAN):
    return b.core("attach", "--lock", "resolve", "--candidate", X, "--person", person,
                  "--basis", "owner", "--by", "resolve")


def dismiss(b, reason="one_off"):
    return b.core("dismiss", "--lock", "resolve", "--candidate", X, "--reason", reason, "--by", "resolve")


def detach(b):
    return b.core("detach", "--lock", "resolve", "--candidate", X, "--by", "resolve")


class DismissTests(unittest.TestCase):
    def test_dismiss_removes_markers_as_whole_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = dismiss(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(b.read(NOTE), note_text("Саша обещал закончить стяжку.\n", pending=()))
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["target"], d["reason"], d["basis"], d["name_full_key"]),
                             ("dismiss", None, "one_off", "owner", None))
            self.assertEqual(d["edits"][0], {"kind": "body", "path": NOTE,
                                             "before": f"Саша<!--cand:{X}--> обещал закончить стяжку.",
                                             "after": "Саша обещал закончить стяжку.", "count": 1})
            self.assertEqual(b.check(), {})

    def test_dismissal_key_with_surname(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Саша Бригадиров", surname_display="Бригадиров",
                                     quote="Саша Бригадиров обещал.")])
            b.write(NOTE, note_text(f"Саша Бригадиров<!--cand:{X}--> обещал.\n"))
            dismiss(b, reason="not_person")
            self.assertEqual(b.journal()[-1]["name_full_key"],
                             f"{pl.first_key('Саша')}|{pl.surname_stem('Бригадиров')}")

    def test_a_one_off_with_a_surname_writes_no_key(self):
        """The rule is «only not_person becomes a key», and a cluster with no
        surname has none whatever the reason — so the reason has to be varied on
        a cluster that could have had one."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Саша Бригадиров", surname_display="Бригадиров",
                                     quote="Саша Бригадиров обещал.")])
            b.write(NOTE, note_text(f"Саша Бригадиров<!--cand:{X}--> обещал.\n"))
            dismiss(b, reason="one_off")
            self.assertIsNone(b.journal()[-1]["name_full_key"])

    def test_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            dismiss(b)
            before = b.snapshot()
            self.assertEqual(dismiss(b), (0, {"noop": True}))
            self.assertEqual(b.snapshot(), before)

    def test_refuses_candidate_that_is_not_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            attach(b)
            code, out = dismiss(b)
            self.assertEqual((code, out["error"]), (6, "E_NOT_OPEN"))


class DetachTests(unittest.TestCase):
    def test_detach_attach_restores_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            note, profile = b.read(NOTE), b.read(f"3_resources/people/{FOREMAN}.md")
            attach(b)
            code, out = detach(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(b.read(NOTE), note)
            self.assertEqual(b.read(f"3_resources/people/{FOREMAN}.md"), profile)
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["target"], d["reverses"]),
                             ("detach", FOREMAN, b.journal()[-2]["decision_id"]))
            self.assertEqual([e["kind"] for e in d["edits"]],
                             ["line-delete", "fm-remove", "fm-remove", "fm-add", "body"])
            self.assertEqual(b.check(), {})

    def test_detach_dismiss_restores_marker_and_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            note = b.read(NOTE)
            dismiss(b)
            code, out = detach(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(b.read(NOTE), note)
            self.assertIsNone(b.journal()[-1]["target"])
            self.assertEqual(b.check(), {})

    def test_detach_edit_drift_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            attach(b)
            b.write(NOTE, b.read(NOTE).replace(f"[[{FOREMAN}|Саша]]<!--cand:{X}-->",
                                               f"[[{FOREMAN}|Сашу]]<!--cand:{X}-->"))
            before = b.snapshot()
            code, out = detach(b)
            self.assertEqual((code, out["error"]), (6, "E_EDIT_DRIFT"))
            self.assertEqual(b.snapshot(), before)

    def test_detach_create_leaves_person_and_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            new = "sasha-stroitelev-example"
            code, out = b.core("create", "--lock", "resolve", "--candidate", X, "--id", new,
                               "--name", "Саша Строителев", "--origin", "personal", "--is-sensitive", "false",
                               "--basis", "owner", "--by", "resolve",
                               "--context-file", b.text_file("ctx", "Строитель."))
            self.assertEqual(code, 0, out)
            code, out = detach(b)
            self.assertEqual(code, 0, out)
            self.assertIn(f"| {new} |", b.read(REG))
            self.assertTrue((b.root / f"3_resources/people/{new}.md").is_file())
            self.assertEqual(b.check(), {"person-without-mentions": [new]})

    def test_nothing_to_detach(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = detach(b)
            self.assertEqual((code, out["error"]), (6, "E_NOTHING_TO_DETACH"))

    def test_detach_after_forget_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            attach(b)
            b.set_journal(b.journal() + [decision("forget", target=FOREMAN, ts="2099-01-01T00:00:00Z")])
            before = b.snapshot()
            code, out = detach(b)
            self.assertEqual((code, out["error"]), (6, "E_FORGOTTEN"))
            self.assertEqual(b.snapshot(), before)

    def test_detach_after_rename_translates_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            open_note = b.read(NOTE)
            attach(b)
            new = "sasha-renamed-example"
            # Class I rename done by hand: row, retirement row, profile, live markup.
            reg = b.read(REG).replace(f"| {FOREMAN} | Саша Прорабов | foreman | renovation-example | [[{FOREMAN}]] |",
                                      f"| {new} | Саша Прорабов | foreman | renovation-example | [[{new}]] |")
            reg = reg.replace("| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n",
                              "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
                              f"| {FOREMAN} | rename | {new} | 2026-09-13 | renamed |\n")
            b.write(REG, reg)
            old_profile = b.root / f"3_resources/people/{FOREMAN}.md"
            b.write(f"3_resources/people/{new}.md", old_profile.read_text(encoding="utf-8").replace(FOREMAN, new))
            old_profile.unlink()
            b.write(NOTE, b.read(NOTE).replace(FOREMAN, new))
            b.set_journal(b.journal() + [decision("create", cid=None, target=new, basis="legacy",
                                                  by="backfill", ts="2026-09-13T00:00:00Z")])
            code, out = detach(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(b.read(NOTE), open_note)
            self.assertNotIn(f"cand:{X}", b.read(f"3_resources/people/{new}.md"))

    def test_detach_after_split_refuses_with_successors(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            attach(b)
            a, c = "sasha-one-example", "sasha-two-example"
            reg = b.read(REG).replace(f"| {FOREMAN} | Саша Прорабов | foreman | renovation-example | [[{FOREMAN}]] | 2 | 2026-09-11 |\n",
                                      f"| {a} | Саша Один |  |  | [[{a}]] | 0 |  |\n| {c} | Саша Два |  |  | [[{c}]] | 0 |  |\n")
            reg = reg.replace("| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n",
                              "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
                              f"| {FOREMAN} | split | {a}, {c} | 2026-09-13 | two people |\n")
            b.write(REG, reg)
            code, out = detach(b)
            self.assertEqual((code, out["error"]), (6, "E_EDIT_DRIFT"))
            self.assertEqual(sorted(out["successors"]), [a, c])


def run(b, action, cid=X):
    if action == "attach":
        return b.core("attach", "--lock", "resolve", "--candidate", cid, "--person", FOREMAN,
                      "--basis", "owner", "--by", "resolve")
    if action == "dismiss":
        return b.core("dismiss", "--lock", "resolve", "--candidate", cid, "--reason", "one_off", "--by", "resolve")
    return b.core("detach", "--lock", "resolve", "--candidate", cid, "--by", "resolve")


def stale_mentions(b):
    b.write(REG, b.read(REG).replace(f"[[{FOREMAN}]] | 1 | 2026-08-15 |", f"[[{FOREMAN}]] | 7 | 2026-08-15 |"))


class RepeatedDecisionTests(unittest.TestCase):
    """B1/B2: decisions of one candidate in the same second settle, and stay settled."""

    def _settled(self, b):
        self.assertEqual(b.check(), {})
        self.assertEqual(b.core("apply-pending", "--lock", "lint"), (0, {"applied": [], "drift": []}))
        stamps = [d["ts"] for d in b.journal() if d["candidate_id"] == X]
        self.assertEqual(stamps, sorted(set(stamps)))
        ids = [d["decision_id"] for d in b.journal()]
        self.assertEqual(len(ids), len(set(ids)))

    def test_attach_detach_attach(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            for action in ("attach", "detach", "attach"):
                code, out = run(b, action)
                self.assertEqual(code, 0, out)
            self.assertIn(f"[[{FOREMAN}|Саша]]<!--cand:{X}-->", b.read(NOTE))
            self._settled(b)

    def test_dismiss_detach_dismiss(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            for action in ("dismiss", "detach", "dismiss"):
                code, out = run(b, action)
                self.assertEqual(code, 0, out)
            self.assertEqual(b.read(NOTE), note_text("Саша обещал закончить стяжку.\n", pending=()))
            self._settled(b)


class SharedLineTests(unittest.TestCase):
    """A line lives on after a decision about it: a neighbour on the same line is
    answered, a task is ticked. The core owns its markers, not the owner's prose,
    so neither may turn a finished decision into «does not match the file», nor
    take the way back away."""

    LINE = f"- [ ] Не разрешены: Саша<!--cand:{X}--> (плитка), «Саша<!--cand:{Y}-->» (свет)."

    def base(self, tmp):
        b = PeopleBase(tmp)
        b.set_buffer([occurrence(X), occurrence(Y)])
        b.write(NOTE, note_text(self.LINE + "\n", pending=(X, Y)))
        self.assertEqual(b.check(), {})
        self.assertEqual(dismiss(b)[0], 0)
        return b

    def neighbour(self, b, *args):
        code, out = b.core(*args[:1], "--lock", "resolve", "--candidate", Y, *args[1:], "--by", "resolve")
        self.assertEqual(code, 0, out)

    def restored(self, b, line):
        code, out = detach(b)
        self.assertEqual(code, 0, out)
        self.assertIn(line + "\n", b.read(NOTE))
        self.assertEqual(b.check(), {})

    def test_a_neighbour_dismissed_later(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            self.neighbour(b, "dismiss", "--reason", "one_off")
            self.assertEqual(b.check(), {})
            self.restored(b, self.LINE.replace(f"<!--cand:{Y}-->", ""))

    def test_a_neighbour_attached_later(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            self.neighbour(b, "attach", "--person", FOREMAN, "--basis", "owner")
            self.assertEqual(b.check(), {})
            self.restored(b, self.LINE.replace(f"Саша<!--cand:{Y}-->", f"[[{FOREMAN}|Саша]]<!--cand:{Y}-->"))

    def test_the_way_back_is_not_lost_to_a_neighbour_either(self):
        """A `detach` is a decision too: answering the neighbour after it must
        not make the detach look unfinished."""
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            self.assertEqual(detach(b)[0], 0)
            self.neighbour(b, "dismiss", "--reason", "one_off")
            self.assertEqual(b.check(), {})

    def _merge(self, b, old, new):
        """`old` merged into `new` by the resolve skill's procedure."""
        lines = [l for l in b.read(f"3_resources/people/{old}.md").split("\n") if "<!--cand:" in l]
        self.assertTrue(lines)
        registry = b.read(REG).split("\n")
        registry = [l for l in registry if not l.startswith(f"| {old} |")]
        at = next(i for i, l in enumerate(registry) if l.startswith("| Old ID")) + 2
        registry.insert(at, f"| {old} | merge | [[{new}]] | 2026-09-20 | one person |")
        b.write(REG, "\n".join(registry))
        for path in sorted((b.root / "_records").rglob("*.md")):
            rel = path.relative_to(b.root).as_posix()
            b.write(rel, b.read(rel).replace(old, new))
        text = b.read(f"3_resources/people/{new}.md")
        for line in lines:
            text = pl.apply_text_edit(text, {"kind": "line-insert", "path": "", "section": "## Упоминания",
                                             "line": line})
        b.write(f"3_resources/people/{new}.md", text)
        (b.root / f"3_resources/people/{old}.md").unlink()
        self.assertEqual(b.core("recount", "--lock", "resolve")[0], 0)

    def test_undoing_an_answer_after_a_merge_keeps_the_neighbours_link(self):
        """Two answers about one note named two people who turned out to be one.
        Undoing either leaves the other holding the person in the note."""
        for merged, kept in ((FOREMAN, FRONTEND), (FRONTEND, FOREMAN)):
            with self.subTest(merged=merged), tempfile.TemporaryDirectory() as tmp:
                b = PeopleBase(tmp)
                b.set_buffer([occurrence(X), occurrence(Y)])
                b.write(NOTE, note_text(self.LINE + "\n", pending=(X, Y)))
                self.assertEqual(attach(b, FOREMAN)[0], 0)
                self.neighbour(b, "attach", "--person", FRONTEND, "--basis", "owner")
                self._merge(b, merged, kept)
                self.assertEqual(b.check(), {})
                code, out = detach(b)
                self.assertEqual(code, 0, out)
                self.assertIn(f"[[{kept}|Саша]]<!--cand:{Y}-->", b.read(NOTE))
                self.assertIn(kept, pl.fm_items(b.read(NOTE), "people"))
                self.assertIn(f"person/{kept}", pl.fm_items(b.read(NOTE), "tags"))
                self.assertEqual(b.check(), {})

    def _undo(self, b, cid):
        code, out = b.core("detach", "--lock", "resolve", "--candidate", cid, "--by", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})

    def _holds(self, b, person, held):
        note = b.read(NOTE)
        self.assertEqual((person in pl.fm_items(note, "people"), f"person/{person}" in pl.fm_items(note, "tags")),
                         (held, held))

    def _unmarked_neighbour(self, tmp, first, second, marked=True):
        """X is written in the note's text; Y, brought by the conversion of the
        history, only waits in its `people_pending`. Without `marked` both do."""
        b = PeopleBase(tmp)
        b.set_buffer([occurrence(X, captured_by="backfill"), occurrence(Y, captured_by="backfill")])
        mark = f"<!--cand:{X}-->" if marked else ""
        b.write(NOTE, note_text(f"Саша{mark} обещал закончить стяжку.\n", pending=(X, Y)))
        self.assertEqual(attach(b, first)[0], 0)
        self.neighbour(b, "attach", "--person", second, "--basis", "owner")
        self.assertEqual(b.check(), {})
        return b

    def test_a_neighbour_without_a_marker_holds_the_person(self):
        """Whichever answer goes first, the person leaves the note with the last."""
        for marked, first, last in ((True, X, Y), (True, Y, X), (False, X, Y), (False, Y, X)):
            with self.subTest(marked=marked, first=first), tempfile.TemporaryDirectory() as tmp:
                b = self._unmarked_neighbour(tmp, FOREMAN, FOREMAN, marked)
                self._undo(b, first)
                self._holds(b, FOREMAN, True)
                self._undo(b, last)
                self._holds(b, FOREMAN, False)

    def test_a_neighbour_without_a_marker_holds_the_person_after_a_merge(self):
        for merged, kept in ((FOREMAN, FRONTEND), (FRONTEND, FOREMAN)):
            for first, last in ((X, Y), (Y, X)):
                with self.subTest(merged=merged, first=first), tempfile.TemporaryDirectory() as tmp:
                    b = self._unmarked_neighbour(tmp, FOREMAN, FRONTEND)
                    self._merge(b, merged, kept)
                    self.assertEqual(b.check(), {})
                    self._undo(b, first)
                    self._holds(b, kept, True)
                    self._undo(b, last)
                    self._holds(b, kept, False)

    def test_a_neighbour_in_another_note_does_not_hold_the_person_here(self):
        other = "_records/meetings/20260912-meeting-example-other.md"
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(X), occurrence(Y, files=(other,), record_id="20260912-meeting-example-other",
                                                  captured_by="backfill")])
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> обещал закончить стяжку.\n"))
            b.write(other, note_text("Про стяжку.\n", pending=(Y,)).replace(NOTE_ID, "20260912-meeting-example-other"))
            self.assertEqual(attach(b)[0], 0)
            self.neighbour(b, "attach", "--person", FOREMAN, "--basis", "owner")
            self._undo(b, X)
            self._holds(b, FOREMAN, False)
            self.assertIn(FOREMAN, pl.fm_items(b.read(other), "people"))

    def test_a_task_ticked_later(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            b.write(NOTE, b.read(NOTE).replace("- [ ]", "- [x]"))
            self.assertEqual(b.check(), {})
            self.restored(b, self.LINE.replace("- [ ]", "- [x]"))

    def test_a_line_the_owner_rewrote_is_theirs(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            b.write(NOTE, b.read(NOTE).replace("(плитка)", "(плитка и затирка)"))
            self.assertEqual(b.check(), {})
            before = b.snapshot()
            code, out = detach(b)
            self.assertEqual((code, out["error"]), (6, "E_EDIT_DRIFT"))
            self.assertEqual(b.snapshot(), before)

    def test_a_marker_that_came_back_is_still_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            b.write(NOTE, b.read(NOTE).replace("Саша (плитка)", f"Саша<!--cand:{X}--> (плитка, свет)"))
            self.assertIn("decision-drift", b.check())


class DetachRestoreTests(unittest.TestCase):
    def test_two_candidates_detached_one_by_one_leave_no_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и потом Саша<!--cand:{Y}--> ушёл.\n", pending=(X, Y)))
            b.set_buffer([occurrence(X), occurrence(Y, captured_at="2026-09-11T23:05:00Z")])
            original = b.read(NOTE)
            for action, cid in (("attach", X), ("attach", Y), ("detach", X), ("detach", Y)):
                code, out = run(b, action, cid)
                self.assertEqual(code, 0, (action, cid, out))
            self.assertEqual(b.read(NOTE), original)
            self.assertEqual(b.check(), {})

    def test_every_frontmatter_form_comes_back_byte_for_byte(self):
        forms = {
            "key-without-value": "people:\nprojects:\n  - p1\n",
            "missing-key": "",
            "empty-flow": "people: []\n",
            "unindented-block": "people:\n- other-example\n",
            "indented-block": "people:\n  - other-example\n",
            "quoted-flow": "people: ['other-example', \"y-example\"]\n",
        }
        for label, form in forms.items():
            with tempfile.TemporaryDirectory() as tmp:
                b = PeopleBase(tmp)
                text = pl.fm_add(f"---\nid: {NOTE_ID}\ntitle: T\ncreated: 2026-09-11\n{form}tags: []\n---\n\n"
                                 f"Саша<!--cand:{X}--> пришёл.\n", "people_pending", X)
                b.write(NOTE, text)
                self.assertEqual(run(b, "attach")[0], 0, label)
                self.assertEqual(run(b, "detach")[0], 0, label)
                self.assertEqual(b.read(NOTE), text, label)

    def test_attach_records_the_field_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            run(b, "attach")
            lines = {(e["kind"], e["field"]): e["field_lines_before"]
                     for e in b.journal()[-1]["edits"] if e["kind"] in ("fm-add", "fm-remove")}
            self.assertEqual(lines, {
                ("fm-remove", "people_pending"): ["people_pending:", f"  - {X}"],
                ("fm-add", "people"): ["people:", f"  - {OWNER}"],
                ("fm-add", "tags"): ["tags:", "  - meeting"],
            })


class RecountConditionTests(unittest.TestCase):
    def test_dismiss_leaves_the_registry_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            stale_mentions(b)
            registry = b.read(REG)
            self.assertEqual(run(b, "dismiss")[0], 0)
            self.assertEqual(b.read(REG), registry)


class InterruptionTests(unittest.TestCase):
    """§9.1: a decision written but not fully applied is finished by apply-pending."""

    def _interrupt_and_finish(self, b, decisions):
        with mock.patch.object(people_core.pl, "apply_edit", side_effect=[None, RuntimeError("killed")]):
            with self.assertRaises(RuntimeError):
                people_core.commit(b.root, decisions, people_core.journal_snapshot(b.root))
        self.assertIn("decision-not-applied", b.check())
        code, out = b.core("apply-pending", "--lock", "lint")
        self.assertEqual((code, out), (0, {"applied": [d["decision_id"] for d in decisions], "drift": []}))
        self.assertEqual(b.check(), {})
        self.assertEqual(b.core("apply-pending", "--lock", "lint"), (0, {"applied": [], "drift": []}))

    def test_interrupted_detach(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            b, reference = PeopleBase(tmp), PeopleBase(tmp2)
            for base in (b, reference):
                run(base, "attach")
            run(reference, "detach")
            self._interrupt_and_finish(b, people_core.plan_detach(b.root, X, "resolve"))
            self.assertEqual(b.read(NOTE), reference.read(NOTE))
            profile = f"3_resources/people/{FOREMAN}.md"
            self.assertEqual(b.read(profile), reference.read(profile))

    def test_interrupted_dismiss(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            b, reference = PeopleBase(tmp), PeopleBase(tmp2)
            run(reference, "dismiss")
            self._interrupt_and_finish(b, people_core.plan_dismiss(b.root, [X], "one_off", "resolve"))
            self.assertEqual(b.read(NOTE), reference.read(NOTE))


if __name__ == "__main__":
    unittest.main()
