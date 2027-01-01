"""What a question about a person must say: who else carries the name in the same record
(`same_record`), and why nothing was settled without the owner (`why`).

A question that says «the only Саша of this meeting» while the record holds another one
is answered wrongly, and the answer is written into the base as a fact. Every name is
invented.
"""

from __future__ import annotations

import tempfile
import unittest

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE_ID, OWNER, REG,
    PeopleBase, note_text, occurrence,
)
from tests.test_people_queue_plan import (  # type: ignore
    ALL_POLICY, ARCHIVE, ARCHIVE_TEXT, CONFIG, QUEUE, QUEUE_TEXT, plan, texts_for, tree_digest)
import people_lib as pl  # type: ignore

REASONS = {"no_surname", "several_people", "different_full_name", "surname_differs",
           "role_conflict", "flagged", "relative", "forgotten_person", "not_enough_known", "policy"}
NO_FLAGS = dict.fromkeys(pl.FLAG_NAMES, False)


def mention(name: str, number: int, **over) -> dict:
    """A mention `process` captured with everything the automatic rule needs."""
    tokens = name.split()
    fields = dict(name_written=name, name_display=name,
                  surname_display=tokens[-1] if len(tokens) > 1 else None,
                  quote=f"{name} обещал закончить стяжку.", role_hint="прораб", org_hint="example-org",
                  suggested_ids=[], proposed_id=None, proposal_evidence=None,
                  captured_at=f"2026-09-11T23:04:{number:02d}Z")
    return occurrence(f"cand-20260911-1a2b3c4d-m-{number}", **{**fields, **over})


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def base(self, *occurrences: dict, people=(OWNER,), policy=ALL_POLICY, registry=()) -> PeopleBase:
        """Every mention of a record stands in that record's note, one line each."""
        b = PeopleBase(self.tmp)
        for path, text in ((QUEUE, QUEUE_TEXT), (ARCHIVE, ARCHIVE_TEXT), (CONFIG, policy)):
            b.write(path, text)
        for old, new in registry:
            b.write(REG, b.read(REG).replace(old, new))
        by_note: dict[str, list[dict]] = {}
        for occ in occurrences:
            for rel in occ["files"]:
                by_note.setdefault(rel, []).append(occ)
        for rel, occs in by_note.items():
            b.write(rel, note_text(
                "".join(f"- {o['name_display']}<!--cand:{o['candidate_id']}--> обещал.\n" for o in occs),
                pending=tuple(o["candidate_id"] for o in occs), people=people)
                .replace(f"id: {NOTE_ID}", f"id: {occs[0]['record_id']}"))
        b.set_buffer(list(occurrences))
        return b

    def run_ok(self, b, *args) -> dict:
        code, out = b.core(*args)
        self.assertEqual(code, 0, out)
        return out

    def entry(self, b, occ: dict) -> dict:
        entries = {e["anchor"]: e for e in plan(b)["clusters"]}
        self.assertIn(occ["candidate_id"], entries)
        return entries[occ["candidate_id"]]


def elsewhere(occ: dict, number: int) -> dict:
    note_id = f"2026091{number}-meeting-example-other"
    return dict(occ, record_id=note_id, record_date=f"2026-09-1{number}", files=[f"_records/meetings/{note_id}.md"])


ASKED = mention("Саша Плиткин", 1)


class SameRecordTests(Base):
    def others(self, entry: dict) -> set[tuple]:
        """`(first name, surname, id)` of every namesake the entry names."""
        return {(o["name"].split()[0], o.get("surname"), o.get("id")) for o in entry.get("same_record") or []}

    def test_open_attached_dismissed_and_recognised(self):
        bare, attached = mention("Саня", 2), mention("Саша", 3)
        dismissed = mention("Александр Кровельщиков", 4)
        b = self.base(ASKED, bare, attached, dismissed, people=(OWNER, FRONTEND))
        self.run_ok(b, "attach", "--lock", "resolve", "--candidate", attached["candidate_id"], "--person", FOREMAN,
                    "--basis", "owner", "--by", "resolve")
        self.run_ok(b, "dismiss", "--lock", "resolve", "--candidate", dismissed["candidate_id"],
                    "--reason", "one_off", "--by", "resolve")
        others = self.others(self.entry(b, ASKED))
        for expected in (("Саня", None, None),                      # open, no surname
                         ("Саша", "Прорабов", FOREMAN),              # attached
                         ("Александр", "Кровельщиков", None),        # dismissed
                         ("Саша", "Фронтендов", FRONTEND)):          # recognised: in `people:`, no mention
            with self.subTest(expected=expected):
                self.assertIn(expected, others)

    def test_neither_the_mention_itself_nor_another_name_nor_another_record(self):
        b = self.base(ASKED, mention("Оля Плиткина", 2), elsewhere(mention("Саша Кровельщиков", 3), 0),
                      mention("Саня", 4))
        self.assertEqual(self.others(self.entry(b, ASKED)), {("Саня", None, None)})

    def test_a_record_with_one_of_the_name(self):
        self.assertFalse(self.entry(self.base(ASKED), ASKED).get("same_record"))

    def test_mentions_without_a_record_share_none(self):
        """Two rows of the owner's own table: no record, no files."""
        loose = dict(record_id=None, files=[], quote_origin="note", captured_by="bootstrap", source="profile")
        first, second = mention("Саша Плиткин", 1, **loose), mention("Саша Кровельщиков", 2, **loose)
        b = self.base(first, second)
        [entry] = plan(b)["clusters"]
        self.assertFalse(entry.get("same_record"))
        self.assertTrue(entry["why"])

    def test_a_question_written_again_has_both(self):
        b = self.base(ASKED, mention("Саня", 2))
        self.render(b, ASKED, "Есть ещё один Саня.")
        again = elsewhere(mention("Саша Плиткин", 3), 3)
        b.write(again["files"][0], note_text(f"Саша Плиткин<!--cand:{again['candidate_id']}--> обещал.\n",
                                             pending=(again["candidate_id"],)))
        b.set_buffer(b.buffer() + [again])
        self.run_ok(b, "link", "--lock", "lint", "--candidate", ASKED["candidate_id"], "--target",
                    again["candidate_id"], "--by", "lint", "--role-conflict", "false")
        out = plan(b)
        self.assertEqual(out["rewrite"], [ASKED["candidate_id"]])
        entry = self.entry(b, ASKED)
        self.assertEqual(self.others(entry), {("Саня", None, None)})
        self.assertTrue(entry["why"])

    # render-queue ----------------------------------------------------------
    def send(self, b, occ: dict, **texts) -> tuple[int, dict]:
        items = texts_for([occ["candidate_id"]])
        items[occ["candidate_id"]].update(texts)
        return b.core("render-queue", "--lock", "lint", "--texts-file", b.json_file(
            "texts", {"date": "2026-09-20", "run_id": "lint-20260920-001", "items": items}))

    def render(self, b, occ: dict, context: str) -> None:
        code, out = self.send(b, occ, context=context)
        self.assertEqual((code, out.get("rendered")), (0, [occ["candidate_id"]]), out)

    def test_a_text_that_leaves_a_namesake_out_is_refused(self):
        for name, others, people in (("a mention", [mention("Саня Кровельщиков", 2)], (OWNER,)),
                                     ("a person", [], (OWNER, FRONTEND))):
            with self.subTest(name), tempfile.TemporaryDirectory() as self.tmp:
                b = self.base(ASKED, *others, people=people)
                before = tree_digest(b.root)
                code, out = self.send(b, ASKED, context="Единственный Саша этой встречи.")
                self.assertEqual((code, out.get("error")), (6, "E_TEXT_NAMESAKE"))
                self.assertEqual(tree_digest(b.root), before)

    def test_every_namesake_is_asked_for(self):
        b = self.base(ASKED, mention("Саша Кровельщиков", 2), people=(OWNER, FRONTEND))
        self.assertEqual(self.send(b, ASKED, context="Не Саша Кровельщиков.")[1].get("error"), "E_TEXT_NAMESAKE")
        self.render(b, ASKED, "Не Саша Кровельщиков и не Саша Фронтендов.")

    def test_a_text_that_names_them_is_written(self):
        for texts in ({"context": "Говорили и с Сашей Кровельщиковым: это другой человек."},
                      {"competitors": ["Саша Кровельщиков — плотник, о стяжке не говорил"]}):
            with self.subTest(texts=texts), tempfile.TemporaryDirectory() as self.tmp:
                b = self.base(ASKED, mention("Саша Кровельщиков", 2))
                code, out = self.send(b, ASKED, **texts)
                self.assertEqual((code, out.get("rendered")), (0, [ASKED["candidate_id"]]), out)

    def test_a_surname_without_letters_is_not_asked_for(self):
        for name in ("Саша 2", "Саша ???"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as self.tmp:
                self.render(self.base(ASKED, mention(name, 2)), ASKED, "Обещал закончить стяжку.")

    def test_beside_it_a_real_surname_still_is(self):
        b = self.base(ASKED, mention("Саша 2", 2), mention("Саша Кровельщиков", 3))
        code, out = self.send(b, ASKED, context="Обещал закончить стяжку.")
        self.assertEqual((code, out.get("error"), out.get("namesakes")), (6, "E_TEXT_NAMESAKE", ["Саша Кровельщиков"]))

    def test_a_namesake_without_a_surname_holds_no_text_up(self):
        b = self.base(ASKED, mention("Саня", 2))
        self.render(b, ASKED, "Кластер из записи.")


class WhyTests(Base):
    def why(self, *occurrences, **kw) -> list[str]:
        b = self.base(*occurrences, **kw)
        why = self.entry(b, occurrences[0])["why"]
        self.assertLessEqual(set(why), REASONS)
        self.assertEqual(len(why), len(set(why)))
        return why

    def test_no_surname(self):
        why = self.why(mention("Саша", 1))
        self.assertIn("no_surname", why)
        self.assertFalse({"different_full_name", "surname_differs", "flagged", "role_conflict", "policy"} & set(why))

    def test_several_people(self):
        why = self.why(mention("Саша Примеров", 1), registry=(("Саша Прорабов", "Саша Примеров"),
                                                              ("Саша Фронтендов", "Александр Примеров")))
        self.assertIn("several_people", why)
        self.assertFalse({"no_surname", "different_full_name", "surname_differs"} & set(why))

    def test_different_full_name(self):
        why = self.why(mention("Александра Прорабова", 1), registry=(("Саша Прорабов", "Александр Прорабов"),))
        self.assertIn("different_full_name", why)
        self.assertFalse({"no_surname", "several_people", "surname_differs"} & set(why))

    def test_surname_differs(self):
        self.assertEqual(self.why(mention("Саша Кравцуг", 1), registry=(("Саша Прорабов", "Саша Кравцун"),)),
                         ["surname_differs"])

    def test_role_conflict(self):
        first, second = mention("Вадим Кровельщиков", 1), elsewhere(mention("Вадим Кровельщиков", 2), 2)
        b = self.base(first, second)
        self.run_ok(b, "link", "--lock", "resolve", "--candidate", first["candidate_id"], "--target",
                    second["candidate_id"], "--by", "resolve", "--role-conflict", "true")
        self.assertEqual(self.entry(b, first)["why"], ["role_conflict"])

    def test_flagged(self):
        for flag in ("namesake_suspect", "stt_suspect", "not_person_suspect"):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as self.tmp:
                self.assertEqual(self.why(mention("Вадим Кровельщиков", 1, flags=dict(NO_FLAGS, **{flag: True}))),
                                 ["flagged"])

    def test_relative(self):
        self.assertEqual(self.why(mention("Вадим Прорабов", 1)), ["relative"])

    def test_forgotten_person(self):
        row = "|---|---|---|---|---|\n"
        for old, expected in (("vadim-kravtsun-foreman", ["forgotten_person"]), ("oleg-kravtsun-foreman", ["policy"])):
            with self.subTest(old=old), tempfile.TemporaryDirectory() as self.tmp:
                why = self.why(mention("Вадим Кравцун", 1), policy=ALL_POLICY.replace("create: auto", "create: journal"),
                               registry=((row, f"{row}| {old} | forget | — | 2026-08-01 | по просьбе |\n"),))
                self.assertEqual([r for r in why if r != "policy"] or why, expected)

    def test_not_enough_known(self):
        outside = dict(NO_FLAGS, external_party=True)  # a flag that holds nothing up, so no reason
        for over in ({"org_hint": None}, {"role_hint": None}, {"quote_origin": "summary"},
                     {"org_hint": None, "flags": outside}):
            with self.subTest(over=over), tempfile.TemporaryDirectory() as self.tmp:
                self.assertEqual(self.why(mention("Вадим Кровельщиков", 1, **over)), ["not_enough_known"])

    def test_policy(self):
        """Everything is known; the owner keeps the decision."""
        self.assertEqual(self.why(mention("Вадим Кровельщиков", 1),
                                  policy=ALL_POLICY.replace("create: auto", "create: journal")), ["policy"])

    def test_two_reasons_are_both_said(self):
        why = self.why(mention("Саша Кравцуг", 1, org_hint=None), registry=(("Саша Прорабов", "Саша Кравцун"),))
        self.assertEqual(set(why), {"surname_differs", "not_enough_known"})


if __name__ == "__main__":
    unittest.main()
