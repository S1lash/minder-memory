"""`people_core.py attach` (SDD §9.2, §9.3, §12.2): E6, E30, idempotency, P5."""

from __future__ import annotations

import tempfile
import unittest

import people_core as core  # type: ignore
import people_lib as pl  # type: ignore
from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE, NOTE_ID, OWNER, X, Y,
    PeopleBase, decision, legacy_creates, note_text, occurrence,
)

P5 = f"- [[{NOTE_ID}|Встреча по ремонту]] — 2026-09-11<!--cand:{X}-->"


def attach(b, *extra, candidates=(X,), person=FOREMAN, basis="owner", by="resolve", lock="resolve"):
    args = ["attach", "--lock", lock, "--person", person, "--basis", basis, "--by", by]
    for cid in candidates:
        args += ["--candidate", cid]
    return b.core(*args, *extra)


class MissingProfileTests(unittest.TestCase):
    """A registry row may have lost its profile (or never had one): the owner's
    answer still has to land."""
    PROFILE = f"3_resources/people/{FOREMAN}.md"

    def test_attach_makes_the_profile_from_the_registry_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            (b.root / self.PROFILE).unlink()
            code, out = attach(b)
            self.assertEqual(code, 0, out)
            text = b.read(self.PROFILE)
            self.assertEqual(pl.fm_scalar(text, "id"), FOREMAN)
            self.assertIn("**Role:** foreman @ renovation-example\n", text)
            self.assertIn(P5, text.split("\n"))
            self.assertNotIn("{", text)
            self.assertEqual(b.journal()[-1]["edits"][-2]["kind"], "profile-create")
            self.assertEqual(b.check(), {})

    def test_detach_keeps_the_profile_the_attach_made(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            (b.root / self.PROFILE).unlink()
            attach(b)
            code, out = b.core("detach", "--lock", "resolve", "--candidate", X, "--by", "resolve")
            self.assertEqual(code, 0, out)
            self.assertNotIn(P5, b.read(self.PROFILE))
            self.assertEqual(b.check(), {})

    def test_an_interrupted_attach_is_finished_with_its_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            (b.root / self.PROFILE).unlink()
            attach(b)
            whole = b.read(self.PROFILE)
            (b.root / self.PROFILE).unlink()
            self.assertIn("decision-not-applied", b.check())
            code, out = b.core("apply-pending", "--lock", "resolve")
            self.assertEqual(code, 0, out)
            self.assertEqual(b.read(self.PROFILE), whole)

    def test_two_candidates_make_one_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp, body=f"Саша<!--cand:{X}--> и ещё Саша<!--cand:{Y}--> пришли.\n")
            b.write(NOTE, pl.fm_add(b.read(NOTE), "people_pending", Y))
            b.set_buffer([occurrence(), occurrence(Y)])
            (b.root / self.PROFILE).unlink()
            code, out = attach(b, candidates=(X, Y))
            self.assertEqual(code, 0, out)
            kinds = [e["kind"] for d in b.journal() for e in d["edits"]]
            self.assertEqual(kinds.count("profile-create"), 1)
            self.assertEqual(b.check(), {})

    def test_dashes_and_phrases_of_the_row_do_not_become_facts_or_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            (b.root / self.PROFILE).unlink()
            reg = "3_resources/people/PEOPLE.md"
            b.write(reg, b.read(reg).replace(
                f"| foreman | renovation-example | [[{FOREMAN}]] |", "| Прораб: стяжка (сторона не названа) | — | - |"))
            code, out = attach(b)
            self.assertEqual(code, 0, out)
            text = b.read(self.PROFILE)
            self.assertIn("**Role:** Прораб: стяжка (сторона не названа)\n", text)
            self.assertEqual(pl.fm_scalar(text, "role"), "Прораб: стяжка (сторона не названа)")
            self.assertEqual(pl.fm_items(text, "tags"), [f"person/{FOREMAN}"])
            self.assertNotIn("org:", text)
            self.assertIn(f"| [[{FOREMAN}]] | 2 |", b.read(reg))

    def test_recount_corrects_only_a_profile_cell_that_denies_an_existing_file(self):
        reg = "3_resources/people/PEOPLE.md"
        for cell, exists, expected in (
                ("", True, f"[[{FOREMAN}]]"),
                (f"[[{FOREMAN}]] (archived)", True, f"[[{FOREMAN}]]"),
                ("[[old-note]]", True, "[[old-note]]"),
                ("—", False, "—"),
                (f"[[{FOREMAN}]] (archived)", False, f"[[{FOREMAN}]] (archived)")):
            with self.subTest(cell=cell, exists=exists), tempfile.TemporaryDirectory() as tmp:
                b = PeopleBase(tmp)
                b.write(reg, b.read(reg).replace(f"| [[{FOREMAN}]] |", f"| {cell} |"))
                if not exists:
                    (b.root / self.PROFILE).unlink()
                core.recount(b.root)
                row = next(line for line in b.read(reg).split("\n") if line.startswith(f"| {FOREMAN} |"))
                self.assertEqual(row.split("|")[5].strip(), expected)

    def test_an_archived_profile_is_named_not_shadowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            old = b.read(self.PROFILE)
            (b.root / self.PROFILE).unlink()
            b.write(f"4_archive/people/{FOREMAN}.md", old)
            before = b.snapshot()
            code, out = attach(b)
            self.assertEqual((code, out["error"]), (6, "E_PROFILE_ARCHIVED"))
            self.assertEqual(out["path"], f"4_archive/people/{FOREMAN}.md")
            self.assertEqual(b.snapshot(), before)


class AttachTests(unittest.TestCase):
    def test_attach_writes_forms_frontmatter_profile_and_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = attach(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(len(out["decisions"]), 1)
            self.assertEqual(b.read(NOTE), note_text(
                f"[[{FOREMAN}|Саша]]<!--cand:{X}--> обещал закончить стяжку.\n",
                pending=(), people=(OWNER, FOREMAN), tags=("meeting", f"person/{FOREMAN}")))
            profile = b.read(f"3_resources/people/{FOREMAN}.md")
            self.assertTrue(profile.endswith(f"- [[old-note|Старая]] — 2026-08-01\n{P5}\n"), profile)
            self.assertIn(f"| {FOREMAN} | Саша Прорабов | foreman | renovation-example | [[{FOREMAN}]] | 2 | 2026-09-11 |",
                          b.read("3_resources/people/PEOPLE.md"))
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["target"], d["basis"], d["by"], d["policy"]),
                             ("attach", FOREMAN, "owner", "resolve", None))
            self.assertEqual([e["kind"] for e in d["edits"]],
                             ["body", "fm-remove", "fm-add", "fm-add", "line-insert"])
            self.assertEqual(b.check(), {})

    def test_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            attach(b)
            before = b.snapshot()
            code, out = attach(b)
            self.assertEqual((code, out), (0, {"noop": True}))
            self.assertEqual(b.snapshot(), before)

    def test_attach_frontmatter_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = "Про стяжку поговорили.\n"
            b = PeopleBase(tmp, body=body)
            code, out = attach(b)
            self.assertEqual(code, 0, out)
            self.assertTrue(b.read(NOTE).endswith("\n---\n\n" + body))
            self.assertEqual([e["kind"] for e in b.journal()[-1]["edits"]],
                             ["fm-remove", "fm-add", "fm-add", "line-insert"])

    def test_attach_refuses_excluded_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(exclude_ids=[FOREMAN])])
            before = b.snapshot()
            code, out = attach(b)
            self.assertEqual((code, out["error"]), (6, "E_EXCLUDED"))
            self.assertEqual(b.snapshot(), before)

    def test_refuses_person_who_is_not_live(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            before = b.snapshot()
            for person in ("nobody-example", OWNER):
                code, out = attach(b, person=person)
                self.assertEqual((code, out["error"]), (6, "E_PERSON_NOT_LIVE"), person)
            self.assertEqual(b.snapshot(), before)

    def test_refuses_candidate_that_is_not_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_journal(legacy_creates() + [decision("dismiss", reason="one_off")])
            code, out = attach(b)
            self.assertEqual((code, out["error"]), (6, "E_NOT_OPEN"))

    def test_refuses_candidate_attached_to_someone_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            attach(b, person=FRONTEND)
            code, out = attach(b, person=FOREMAN)
            self.assertEqual((code, out["error"]), (6, "E_NOT_OPEN"))

    def test_unknown_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = attach(b, candidates=("cand-20260911-1a2b3c4d-nobody-1",))
            self.assertEqual((code, out["error"]), (6, "E_UNKNOWN_CANDIDATE"))

    def test_surface_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text("Саша обещал.\n", pending=()))
            before = b.snapshot()
            code, out = attach(b)
            self.assertEqual((code, out["error"]), (6, "E_SURFACE_MISSING"))
            self.assertEqual(b.snapshot(), before)

    def test_two_candidates_in_one_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp, body=f"Саша<!--cand:{X}--> и снова Саша<!--cand:{Y}-->.\n")
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и снова Саша<!--cand:{Y}-->.\n", pending=(X, Y)))
            b.set_buffer([occurrence(), occurrence(Y)])
            code, out = attach(b, candidates=(X, Y))
            self.assertEqual(code, 0, out)
            self.assertEqual(len(out["decisions"]), 2)
            text = b.read(NOTE)
            self.assertIn(f"[[{FOREMAN}|Саша]]<!--cand:{X}--> и снова [[{FOREMAN}|Саша]]<!--cand:{Y}-->.", text)
            self.assertNotIn("people_pending", text)
            self.assertEqual(text.count(f"  - {FOREMAN}\n"), 1)
            self.assertEqual(b.read(f"3_resources/people/{FOREMAN}.md").count(f"[[{NOTE_ID}|"), 2)
            self.assertEqual(b.check(), {})

    def test_context_basis_is_automatic_with_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = attach(b, basis="context", by="process", lock="process")
            self.assertEqual(code, 0, out)
            d = b.journal()[-1]
            self.assertEqual((d["basis"], d["by"], d["policy"], d["evidence"]),
                             ("context", "process", "auto", "Речь о стяжке."))

    def test_owner_attach_learns_alias_from_full_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Саша Бригадиров", surname_display="Бригадиров")])
            b.write(NOTE, note_text(f"Саша Бригадиров<!--cand:{X}--> обещал.\n"))
            code, out = attach(b)
            self.assertEqual(code, 0, out)
            profile = b.read(f"3_resources/people/{FOREMAN}.md")
            self.assertIn("aliases:\n  - Саша Бригадиров\n", profile)

    def test_bare_name_never_becomes_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            attach(b)
            self.assertIn("aliases: []\n", b.read(f"3_resources/people/{FOREMAN}.md"))

    def test_one_note_leaves_one_mention_line(self):
        """`/minder:mem:process` writes the mention line itself for a person it
        recognised exactly, without a marker; the core writes the same line with
        one when a candidate is attached. A note that holds both an exact
        mention and a candidate of the same person would otherwise appear twice
        in the profile, and the profile is what the owner reads."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            profile_rel = f"3_resources/people/{FOREMAN}.md"
            written = pl.p5_line(NOTE_ID, "Встреча по ремонту", "2026-09-11")
            b.write(profile_rel, b.read(profile_rel).replace(
                "## Упоминания\n", f"## Упоминания\n{written}\n", 1))
            code, out = attach(b)
            self.assertEqual(code, 0, out)
            profile = b.read(profile_rel)
            mentions = [line for line in profile.split("\n") if line.startswith(f"- [[{NOTE_ID}|")]
            self.assertEqual(mentions, [P5])  # one line, and it carries the marker
            self.assertEqual(b.check(), {})
            # Undoing the link puts back the line process had written.
            self.assertEqual(b.core("detach", "--lock", "resolve", "--candidate", X,
                                    "--by", "resolve")[0], 0)
            self.assertIn(written, b.read(profile_rel))

    def test_a_line_that_says_something_of_its_own_keeps_its_words(self):
        """The card is what the owner reads about a person: a line somebody explained is
        marked, never replaced by the note's title, and a second one stays as it is."""
        plain = pl.p5_line(NOTE_ID, "Встреча по ремонту", "2026-09-11")
        for own in (f"{plain} — обещал прислать смету",
                    f"- [[{NOTE_ID}|Смета на кухню, спор о сроках]] — 2026-09-11",
                    f"- [[{NOTE_ID}]] — вёл переговоры с бригадой"):
            for second in (None, plain, f"{plain} — просил аванс"):
                with self.subTest(own=own, second=second), tempfile.TemporaryDirectory() as tmp:
                    b = PeopleBase(tmp)
                    rel = f"3_resources/people/{FOREMAN}.md"
                    written = "\n".join(line for line in (own, second) if line)
                    b.write(rel, b.read(rel).replace("## Упоминания\n", f"## Упоминания\n{written}\n", 1))
                    before = b.read(rel)
                    self.assertEqual(attach(b)[0], 0)
                    mentions = [line for line in b.read(rel).split("\n") if line.startswith(f"- [[{NOTE_ID}")]
                    kept = [second] if second and second != plain else []
                    self.assertEqual(mentions, [own + pl.marker(X), *kept])
                    self.assertEqual(b.check(), {})
                    self.assertEqual(b.core("detach", "--lock", "resolve", "--candidate", X,
                                            "--by", "resolve")[0], 0)
                    self.assertEqual(b.read(rel), before)

    def test_the_persons_own_name_never_becomes_their_alias(self):
        """An alias is another way of saying a name. The person's own name is
        not one, and recorded as an alias it would make the registry claim a
        synonym that says nothing."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Саша Прорабов", surname_display="Прорабов")])
            b.write(NOTE, note_text(f"Саша Прорабов<!--cand:{X}--> обещал.\n"))
            code, out = attach(b)
            self.assertEqual(code, 0, out)
            self.assertIn("aliases: []\n", b.read(f"3_resources/people/{FOREMAN}.md"))

    def test_context_attach_does_not_learn_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Саша Бригадиров", surname_display="Бригадиров")])
            b.write(NOTE, note_text(f"Саша Бригадиров<!--cand:{X}--> обещал.\n"))
            attach(b, basis="context", by="lint", lock="lint")
            self.assertIn("aliases: []\n", b.read(f"3_resources/people/{FOREMAN}.md"))


if __name__ == "__main__":
    unittest.main()
