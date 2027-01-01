"""`people_core.py apply-known` (SDD §12.2, §12.3): E31, E32."""

from __future__ import annotations

import tempfile
import unittest

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, NOTE, NOTE_ID, X,
    PeopleBase, note_text, occurrence,
)

Z = "cand-20260801-9a8b7c6d-sasha-brigadirov-1"
NOTE_Z = "_records/meetings/20260801-meeting-example-earlier.md"


def full_name_base(tmp):
    b = PeopleBase(tmp)
    b.set_buffer([occurrence(name_display="Саша Бригадиров", surname_display="Бригадиров",
                             quote="Саша Бригадиров обещал.")])
    b.write(NOTE, note_text(f"Саша Бригадиров<!--cand:{X}--> обещал.\n"))
    return b


def apply_known(b):
    return b.core("apply-known", "--lock", "lint", "--by", "lint")


class ApplyKnownTests(unittest.TestCase):
    def test_apply_known_alias_attaches(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            profile = b.read(f"3_resources/people/{FOREMAN}.md").replace("aliases: []", "aliases:\n  - Саша Бригадиров")
            b.write(f"3_resources/people/{FOREMAN}.md", profile)
            code, out = apply_known(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(len(out["decisions"]), 1)
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["target"], d["basis"], d["by"], d["policy"]),
                             ("attach", FOREMAN, "alias", "lint", "auto"))
            self.assertIn(f"[[{FOREMAN}|Саша Бригадиров]]<!--cand:{X}-->", b.read(NOTE))
            self.assertEqual(b.check(), {})

    def test_an_alias_of_three_words_attaches(self):
        whole = "Глеб Тестович Лейкин"
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display=whole, surname_display="Лейкин", quote=f"{whole} обещал.")])
            b.write(NOTE, note_text(f"{whole}<!--cand:{X}--> обещал.\n"))
            path = f"3_resources/people/{FOREMAN}.md"
            b.write(path, b.read(path).replace("aliases: []", f"aliases:\n  - {whole}"))
            code, out = apply_known(b)
            self.assertEqual((code, len(out["decisions"])), (0, 1), out)
            self.assertEqual((b.journal()[-1]["target"], b.journal()[-1]["basis"]), (FOREMAN, "alias"))
            self.assertIn(f"[[{FOREMAN}|{whole}]]", b.read(NOTE))

    def test_alias_respects_exclude_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            profile = b.read(f"3_resources/people/{FOREMAN}.md").replace("aliases: []", "aliases:\n  - Саша Бригадиров")
            b.write(f"3_resources/people/{FOREMAN}.md", profile)
            b.set_buffer([dict(b.buffer()[0], exclude_ids=[FOREMAN])])
            before = b.snapshot()
            self.assertEqual(apply_known(b), (0, {"decisions": []}))
            self.assertEqual(b.snapshot(), before)

    def _earlier_dismissal(self, b, reason="not_person"):
        b.write(NOTE_Z, "---\nid: 20260801-meeting-example-earlier\ntitle: Раньше\nlayer: record\n"
                        f"created: 2026-08-01\npeople: []\npeople_pending:\n  - {Z}\n---\n\n"
                        f"Саша Бригадиров<!--cand:{Z}--> звонил.\n")
        b.set_buffer(b.buffer() + [occurrence(Z, files=[NOTE_Z], record_id="20260801-meeting-example-earlier",
                                              record_date="2026-08-01", name_display="Саша Бригадиров",
                                              surname_display="Бригадиров", quote="Саша Бригадиров звонил.",
                                              captured_at="2026-08-01T10:00:00Z")])
        code, out = b.core("dismiss", "--lock", "resolve", "--candidate", Z, "--reason", reason, "--by", "resolve")
        self.assertEqual(code, 0, out)

    def test_apply_known_dismissal_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            self._earlier_dismissal(b)
            code, out = apply_known(b)
            self.assertEqual(code, 0, out)
            d = b.journal()[-1]
            self.assertEqual((d["candidate_id"], d["action"], d["basis"], d["reason"], d["by"], d["policy"]),
                             (X, "dismiss", "repeat", "not_person", "lint", "auto"))
            self.assertNotIn(f"cand:{X}", b.read(NOTE))
            self.assertEqual(b.check(), {})

    def test_a_one_off_dismissal_does_not_speak_for_later_mentions(self):
        """«Not a person» judges the name and stays true tomorrow; «a one-off
        mention» judges one case. Carried forward, it would silence exactly the
        signal that says a person is worth making: the name came back."""
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            self._earlier_dismissal(b, reason="one_off")
            self.assertIsNone(b.journal()[-1]["name_full_key"])
            self.assertEqual(apply_known(b), (0, {"decisions": []}))

    def test_detached_dismissal_is_no_longer_a_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            self._earlier_dismissal(b)
            code, out = b.core("detach", "--lock", "resolve", "--candidate", Z, "--by", "resolve")
            self.assertEqual(code, 0, out)
            self.assertEqual(apply_known(b), (0, {"decisions": []}))

    def test_bare_name_is_never_known(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            profile = b.read(f"3_resources/people/{FOREMAN}.md").replace("aliases: []", "aliases:\n  - Саша")
            b.write(f"3_resources/people/{FOREMAN}.md", profile)
            before = b.snapshot()
            self.assertEqual(apply_known(b), (0, {"decisions": []}))
            self.assertEqual(b.snapshot(), before)

    def test_alias_matching_two_people_is_not_known(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = full_name_base(tmp)
            for pid in (FOREMAN, "sasha-frontend-example"):
                path = f"3_resources/people/{pid}.md"
                b.write(path, b.read(path).replace("aliases: []", "aliases:\n  - Саша Бригадиров"))
            self.assertEqual(apply_known(b), (0, {"decisions": []}))


if __name__ == "__main__":
    unittest.main()
