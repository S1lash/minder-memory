"""Exact recognition of a written name against the registry (SDD §7.2).

Every name is invented. Name data is written per test into a temporary
scripts directory.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore


def _variants():
    with tempfile.TemporaryDirectory() as tmp:
        with open(Path(tmp) / "name_variants.template.yaml", "w", encoding="utf-8", newline="") as fh:
            fh.write(
                "groups:\n"
                "  sasha: [саша, александр]\n"
                "  ivan: [иван, ваня]\n"
                "surname_endings:\n"
                "  ru: [ova, ov, in, a]\n"
            )
        return pl.load_name_variants(Path(tmp))


V = _variants()

PEOPLE = [
    pl.PersonRecord("sasha-frontend-example", "Саша Фронтендов"),
    pl.PersonRecord("sasha-foreman-example", "Александр Прорабов", aliases=("Саша Бригадиров",)),
    pl.PersonRecord("ivan-primerov-dev", "Иван Примеров"),
    pl.PersonRecord("ivan-primerov-qa", "Ваня Примеров"),
    pl.PersonRecord("petr-sinitsyn", "Пётр Синицын", owner=True),
    pl.PersonRecord("prokhor", "Прохор"),
]


def recognize(name, surname=None, dismissed=()):
    return pl.recognize(PEOPLE, name, surname=surname, dismissed_keys=dismissed, variants=V)


class RecognizeTests(unittest.TestCase):
    def test_bare_name_is_never_exact(self):
        out = recognize("Саша")
        self.assertEqual(out["exact"], [])
        self.assertEqual(out["compatible"], ["sasha-foreman-example", "sasha-frontend-example"])
        self.assertFalse(out["dismissed_repeat"])

    def test_name_and_surname_exact(self):
        out = recognize("Саша", surname="Фронтендов")
        self.assertEqual(out["exact"], ["sasha-frontend-example"])

    def test_surname_only_from_argument(self):
        # The surname inside name_display is not read; only --surname counts.
        self.assertEqual(recognize("Саша Фронтендов")["exact"], [])

    def test_inflected_surname_matches_by_stem(self):
        self.assertEqual(recognize("Саша", surname="Фронтендова")["exact"], ["sasha-frontend-example"])

    def test_recognize_namesakes_not_exact(self):
        out = recognize("Иван", surname="Примеров")
        self.assertEqual(out["exact"], ["ivan-primerov-dev", "ivan-primerov-qa"])

    def test_learned_alias(self):
        out = recognize("Саша Бригадиров", surname="Бригадиров")
        self.assertEqual(out["exact"], ["sasha-foreman-example"])

    def test_alias_needs_surname_argument(self):
        self.assertEqual(recognize("Саша Бригадиров")["exact"], [])

    def test_recognize_excludes_owner(self):
        out = recognize("Пётр", surname="Синицын")
        self.assertEqual(out, {"exact": [], "compatible": [], "dismissed_repeat": False, "ask": []})

    def test_dismissed_repeat_by_full_name_key(self):
        key = f"{pl.first_key('Саша', V)}|{pl.surname_stem('Бригадиров', V)}"
        self.assertTrue(recognize("Саша", surname="Бригадиров", dismissed={key})["dismissed_repeat"])
        self.assertFalse(recognize("Саша", dismissed={key})["dismissed_repeat"])

    def test_person_without_surname_is_compatible_only(self):
        out = recognize("Прохор", surname="Прохоров")
        self.assertEqual(out["compatible"], ["prokhor"])
        self.assertEqual(out["exact"], [])


if __name__ == "__main__":
    unittest.main()
