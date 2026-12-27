"""An answer the owner took back stays taken back (SDD §6 «Отмена держится»):
no run gives it to that mention again; the owner may answer anything.

Every name is invented; each base is a synthetic `TemporaryDirectory`.
"""

from __future__ import annotations

import tempfile
import unittest

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE, REG, X,
    PeopleBase, occurrence,
)
from tests import test_people_apply_known as known  # type: ignore
from tests.test_people_apply_known import apply_known, full_name_base  # type: ignore
from tests.test_people_backfill import BackfillBase, DERIVED, legacy_line  # type: ignore
import people_backfill as pb  # type: ignore
import people_core  # type: ignore
import people_lib as pl  # type: ignore

SURNAMED = "Саша Бригадиров"


def undo(b, cid=X):
    code, out = b.core("detach", "--lock", "resolve", "--candidate", cid, "--by", "resolve")
    assert code == 0, out


def by_lint(b, person=FOREMAN, cid=X):
    return b.core("attach", "--lock", "lint", "--candidate", cid, "--person", person,
                  "--basis", "context", "--evidence", "Речь о стяжке.", "--by", "lint")


def by_owner(b, person=FOREMAN, cid=X):
    return b.core("attach", "--lock", "resolve", "--candidate", cid, "--person", person,
                  "--basis", "owner", "--by", "resolve")


def propose(b, person=FOREMAN):
    return b.core("propose", "--lock", "lint", "--candidate", X, "--person", person,
                  "--basis", "context", "--by", "lint", "--evidence", "Речь о стяжке.")


def learn(b, person, alias=SURNAMED):
    rel = f"3_resources/people/{person}.md"
    b.write(rel, b.read(rel).replace("aliases: []", f"aliases:\n  - {alias}"))


def retire(b, old, kind, successor):
    """`old` leaves the registry the way Class I retires a person."""
    lines = [line for line in b.read(REG).split("\n") if not line.startswith(f"| {old} |")]
    at = next(i for i, line in enumerate(lines) if line.startswith("| Old ID")) + 2
    lines.insert(at, f"| {old} | {kind} | {successor} | 2026-09-20 | the owner's word |")
    b.write(REG, "\n".join(lines))


class Case(unittest.TestCase):
    def state(self, b, cid=X):
        return people_core.load_state(b.root).candidate_state(cid)

    def assertOpen(self, b, cid=X):
        self.assertEqual(self.state(b, cid).state, "OPEN")

    def refused(self, result):
        code, out = result
        self.assertNotEqual(code, 0, out)
        self.assertIn("E_UNDONE", str(out))


class UndoneByARunTests(Case):
    def test_a_learned_alias_does_not_attach_it_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            learn(b, FOREMAN)
            self.assertEqual(len(apply_known(b)[1]["decisions"]), 1)
            undo(b)
            before = b.snapshot()
            self.assertEqual(apply_known(b), (0, {"decisions": []}))
            self.assertEqual(b.snapshot(), before)
            self.assertOpen(b)

    def test_the_context_does_not_attach_it_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(self.state(b).proposal, FOREMAN)
            self.assertEqual(by_lint(b)[0], 0)
            undo(b)
            self.assertIsNone(self.state(b).proposal)
            before = b.snapshot()
            self.refused(by_lint(b))
            self.refused(propose(b))
            self.assertEqual(b.snapshot(), before)
            # Another person is another answer: nobody has taken it back.
            self.assertEqual(propose(b, FRONTEND)[0], 0)
            self.assertEqual(by_lint(b, FRONTEND)[0], 0)

    def test_an_undo_leaves_a_proposal_of_somebody_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(by_owner(b, FRONTEND)[0], 0)
            undo(b)
            self.assertEqual(self.state(b).proposal, FOREMAN)

    def test_a_repeated_dismissal_does_not_close_it_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            known.ApplyKnownTests._earlier_dismissal(self, b)
            self.assertEqual(len(apply_known(b)[1]["decisions"]), 1)
            self.assertEqual(self.state(b).state, "DISMISSED")
            undo(b)
            self.assertEqual(apply_known(b), (0, {"decisions": []}))
            self.assertOpen(b)

    def test_an_automatic_create_is_not_made_or_linked_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Глеб Штукатуров", surname_display="Штукатуров", org_hint="Ремстрой",
                                     quote="Глеб Штукатуров обещал.", proposed_id=None, proposal_evidence=None)])
            b.write(NOTE, b.read(NOTE).replace(f"Саша<!--cand:{X}-->", f"Глеб Штукатуров<!--cand:{X}-->"))
            context = b.text_file("context", "Штукатур.")

            def create(pid):
                return b.core("create", "--lock", "lint", "--candidate", X, "--id", pid, "--name", "Глеб Штукатуров",
                              "--role", "прораб", "--org", "Ремстрой", "--origin", "personal", "--is-sensitive",
                              "false", "--context-file", context, "--basis", "rule", "--by", "lint")

            code, out = create("gleb-shtukaturov")
            self.assertEqual(code, 0, out)
            undo(b)
            before = b.snapshot()
            self.refused(create("gleb-shtukaturov-2"))
            self.refused(by_lint(b, "gleb-shtukaturov"))
            self.assertEqual(b.snapshot(), before)
            self.assertOpen(b)
            self.assertEqual(by_owner(b, "gleb-shtukaturov")[0], 0)


class OwnerAnswersAgainTests(Case):
    def test_the_owner_may_give_the_same_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(by_lint(b)[0], 0)
            undo(b)
            code, out = by_owner(b)
            self.assertEqual(code, 0, out)
            self.assertEqual((self.state(b).state, self.state(b).pid), ("ATTACHED", FOREMAN))
            self.assertEqual(b.check(), {})


class AfterIdentityChangeTests(Case):
    def test_a_merge_does_not_bring_it_back_to_the_successor(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            self.assertEqual(by_lint(b)[0], 0)
            undo(b)
            retire(b, FOREMAN, "merge", f"[[{FRONTEND}]]")
            learn(b, FRONTEND)
            self.assertEqual(apply_known(b), (0, {"decisions": []}))
            self.refused(by_lint(b, FRONTEND))
            self.assertEqual(by_owner(b, FRONTEND)[0], 0)

    def test_a_split_does_not_bring_it_back_to_a_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            self.assertEqual(by_lint(b)[0], 0)
            undo(b)
            retire(b, FOREMAN, "split", f"[[{FRONTEND}]], [[sasha-other-example]]")
            text = b.read(REG)
            row = next(line for line in text.splitlines(True) if line.startswith(f"| {FRONTEND} "))
            b.write(REG, text.replace(row, row + row.replace(FRONTEND, "sasha-other-example"), 1))
            learn(b, FRONTEND)
            self.assertEqual(apply_known(b), (0, {"decisions": []}))
            self.refused(by_lint(b, FRONTEND))


class HistoryTests(Case):
    PETYA = "cand-20260911-petya-01"

    def base(self, tmp):
        """A mention B1 attaches by an earlier answer of the owner."""
        b = BackfillBase(tmp)
        b.weekly("2026-W31-people-candidates-dismissed.jsonl",
                 [legacy_line(name="Петя Плиткин", quote="Петя привёз плитку.",
                              dismissal_reason=f"merged-into:{FOREMAN} (owner-confirmed)")])
        return b

    def run_all(self, b):
        proc = b.backfill("run", "--stage", "all", "--lock", "lint")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def undone(self, tmp, finished):
        b = self.base(tmp)
        self.run_all(b) if finished else b.stage("B1")
        self.assertEqual(self.state(b, self.PETYA).pid, FOREMAN)
        undo(b, self.PETYA)
        return b

    def test_the_conversion_stays_done_and_gives_nothing_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.undone(tmp, finished=True)
            self.assertTrue(b.status()["done"], b.status())
            self.assertNotIn("people-backfill-pending", pl.check(b.root))
            self.run_all(b)
            self.assertOpen(b, self.PETYA)
            self.assertTrue(b.status()["done"])

    def test_the_owner_can_answer_it_again(self):
        for answer in ("attach", "dismiss"):
            with self.subTest(answer), tempfile.TemporaryDirectory() as tmp:
                b = self.undone(tmp, finished=True)
                for rel in (NOTE, DERIVED):
                    self.assertIn(self.PETYA, pl._safe_items(b.read(rel), "people_pending"))
                code, out = (by_owner(b, FRONTEND, self.PETYA) if answer == "attach" else
                             b.core("dismiss", "--lock", "resolve", "--candidate", self.PETYA,
                                    "--reason", "one_off", "--by", "resolve"))
                self.assertEqual(code, 0, out)
                self.assertNotIn(self.PETYA, b.read(NOTE) + b.read(DERIVED))
                self.assertTrue(b.status()["done"])

    def test_an_unfinished_conversion_does_not_give_it_back_either(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.undone(tmp, finished=False)
            self.assertEqual(b.status()["stages"]["B1"]["undone"], 0)
            self.run_all(b)
            self.assertOpen(b, self.PETYA)
            self.assertTrue(b.status()["done"], b.status())

    def test_an_unfinished_second_stage_leaves_it_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line(name="Саша Прорабов", quote="Саша проверил.")])
            b.stage("B1")
            b.stage("B2")
            self.assertEqual(self.state(b, self.PETYA).pid, FOREMAN)
            undo(b, self.PETYA)
            self.assertEqual(b.status()["stages"]["B2"]["undone"], 0)
            self.run_all(b)
            self.assertOpen(b, self.PETYA)

    def test_a_finished_conversion_links_nothing_new(self):
        """What the owner taught the registry since is the nightly scan's to use."""
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp)
            b.legacy_buffer([legacy_line(name="Петя Плиткин")])
            self.run_all(b)
            self.assertOpen(b, self.PETYA)
            learn(b, FRONTEND, "Петя Плиткин")
            before = len(b.journal())
            self.run_all(b)
            self.assertEqual(len(b.journal()), before)
            self.assertIsNotNone(pb.history_settled_at(b.root))

    def test_a_file_without_frontmatter_does_not_stop_the_undo(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = self.base(tmp)
            b.write(DERIVED, b.read(DERIVED).replace(
                "---\n\nПлан", f"people:\n  - {FOREMAN}\ntags:\n  - person/{FOREMAN}\n---\n\nПлан"))
            b.stage("B1")
            b.write(DERIVED, "План. Петя привозит плитку.\n")
            undo(b, self.PETYA)
            self.assertEqual(b.read(DERIVED), "План. Петя привозит плитку.\n")


if __name__ == "__main__":
    unittest.main()
