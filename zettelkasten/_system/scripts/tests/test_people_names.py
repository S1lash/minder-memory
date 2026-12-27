"""Name normalisation for the people lifecycle: slugs, keys, patterns, sources.

Every name here is invented. The variant data is written into a temporary
scripts directory per test, never read from the authoring tree, so a change to
the shipped `name_variants.template.yaml` cannot move these results.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
import unicodedata
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore
from _common import identity_slug  # type: ignore


def _write(path, text):
    # `Path.write_text(newline=...)` needs Python 3.10; the engine runs on 3.9.
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


TEMPLATE_YAML = """\
groups:
  sasha: [саша, александр, александра, саня, sasha, alexander]
  ivan: [иван, ваня, ivan]
surname_endings:
  ru: [skaya, skiy, ova, eva, ina, ov, ev, in, a]
inflection_endings:
  ru: [а, я, у, ю, ы, и, е, ой, ей, ою, ею, ом, ем, ём, ым, им, ого, его, ому, ему, ую, ая, ий, ый, ых, их]
"""

LOCAL_YAML = """\
groups:
  sasha: [шурик]
  prokhor: [прохор, проша]
surname_endings:
  ru: [ykh]
"""


def _variants(template: str = TEMPLATE_YAML, local: str | None = None,
              mirror_only: bool = False):
    tmp = tempfile.TemporaryDirectory()
    d = Path(tmp.name)
    name = "name_variants.yaml" if mirror_only else "name_variants.template.yaml"
    _write((d / name), template)
    if local is not None:
        _write((d / "name_variants.local.yaml"), local)
    variants = pl.load_name_variants(d)
    tmp.cleanup()
    return variants


EMPTY = pl.NameVariants.empty()


class IdentitySlugTests(unittest.TestCase):
    def test_cyrillic_transliterated(self):
        self.assertEqual(identity_slug("Пётр Синицын", max_len=None, fallback=False),
                         "petr-sinitsyn")
        self.assertEqual(identity_slug("Ёлка Йодова", max_len=None, fallback=False),
                         "elka-yodova")

    def test_latin_diacritics_lose_marks_not_word(self):
        self.assertEqual(identity_slug("José Müller", max_len=None, fallback=False),
                         "jose-muller")

    def test_separators_collapse_and_trim(self):
        self.assertEqual(identity_slug("  --Анна--Мария__Щукина!! ", max_len=None, fallback=False),
                         "anna-mariya-schukina")

    def test_max_len_cuts_back_to_last_hyphen(self):
        self.assertEqual(identity_slug("Aleksandr Konstantinopolskiy", max_len=12, fallback=True),
                         "aleksandr")

    def test_max_len_without_hyphen_keeps_prefix(self):
        self.assertEqual(identity_slug("Konstantinopolskiy", max_len=5, fallback=True), "konst")

    def test_identity_slug_fallback(self):
        raw = "王小明"
        expected = "u" + hashlib.sha1(
            unicodedata.normalize("NFC", raw).encode("utf-8")).hexdigest()[:6]
        self.assertEqual(identity_slug(raw, max_len=40, fallback=True), expected)
        self.assertIsNone(identity_slug(raw, max_len=None, fallback=False))
        self.assertIsNone(identity_slug("---", max_len=None, fallback=False))


class NormTests(unittest.TestCase):
    def test_norm_keeps_spaces_and_hyphens(self):
        self.assertEqual(pl.norm("Лёша Щеглов"), "lesha scheglov")
        self.assertEqual(pl.norm("Анна-Мария"), "anna-mariya")

    def test_norm_strips_diacritics(self):
        self.assertEqual(pl.norm("Müller"), "muller")


class NameVariantsLoadTests(unittest.TestCase):
    def test_template_then_local_are_merged(self):
        v = _variants(local=LOCAL_YAML)
        self.assertIn("shurik", v.groups["sasha"])
        self.assertIn("aleksandr", v.groups["sasha"])
        self.assertIn("prokhor", v.groups)
        self.assertIn("ykh", v.surname_endings)
        self.assertEqual(v.invalid, [])

    def test_mirror_used_when_template_absent(self):
        v = _variants(mirror_only=True)
        self.assertIn("ivan", v.groups)

    def test_no_files_gives_empty_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            v = pl.load_name_variants(Path(tmp))
        self.assertEqual(v.groups, {})
        self.assertEqual(v.surname_endings, [])
        self.assertEqual(v.inflection_endings, [])

    def test_surname_endings_ordered_longest_first(self):
        v = _variants(local=LOCAL_YAML)
        lengths = [len(e) for e in v.surname_endings]
        self.assertEqual(lengths, sorted(lengths, reverse=True))

    def test_invalid_entries_skipped_and_reported(self):
        bad = TEMPLATE_YAML.replace(
            "groups:\n", "groups:\n  \"\": [пустой]\n  Bad_Key: [форма]\n  notlist: форма\n", 1)
        v = _variants(template=bad)
        self.assertNotIn("", v.groups)
        self.assertNotIn("Bad_Key", v.groups)
        self.assertNotIn("notlist", v.groups)
        self.assertIn("sasha", v.groups)
        self.assertEqual(len(v.invalid), 3)

    def test_form_in_two_groups_is_reported_first_group_wins(self):
        v = _variants(template=TEMPLATE_YAML.replace(
            "groups:\n", "groups:\n  shura: [шура]\n", 1).replace(
            "  sasha: [саша,", "  sasha: [шура, саша,", 1))
        self.assertEqual(pl.first_key("Шура", v), "shura")
        self.assertEqual(len(v.invalid), 1)
        self.assertIn("shura", v.invalid[0])

    def test_accepts_unusual_but_valid_key(self):
        v = _variants(template=TEMPLATE_YAML.replace(
            "groups:\n", "groups:\n  anna-mariya: [анна-мария]\n", 1))
        self.assertIn("anna-mariya", v.groups)
        self.assertEqual(v.invalid, [])


class FirstKeyAndStemTests(unittest.TestCase):
    def setUp(self):
        self.v = _variants()

    def test_first_key_resolves_group(self):
        self.assertEqual(pl.first_key("Саша", self.v), "sasha")
        self.assertEqual(pl.first_key("Александр", self.v), "sasha")
        self.assertEqual(pl.first_key("alexander", self.v), "sasha")

    def test_first_key_falls_back_to_norm(self):
        self.assertEqual(pl.first_key("Прохор", self.v), "prokhor")
        self.assertEqual(pl.first_key("Саша", EMPTY), "sasha")

    def test_surname_stem_cuts_longest_ending(self):
        self.assertEqual(pl.surname_stem("Примерова", self.v), "primer")
        self.assertEqual(pl.surname_stem("Ивантестов", self.v), "ivantest")
        self.assertEqual(pl.surname_stem("Тестовская", self.v), "testov")

    def test_surname_stem_short_names(self):
        self.assertEqual(pl.surname_stem("Ли", self.v), "li")
        self.assertEqual(pl.surname_stem("Ким", self.v), "kim")
        # `ina` would leave one character; the next shorter ending that leaves
        # at least three is taken (`a` -> `kin`), as measured in the auto-create rule.
        self.assertEqual(pl.surname_stem("Кина", self.v), "kin")
        # No ending leaves three characters -> the whole form stays.
        self.assertEqual(pl.surname_stem("Ива", self.v), "iva")

    def test_surname_stem_without_variants_is_norm(self):
        self.assertEqual(pl.surname_stem("Примерова", EMPTY), "primerova")

    def test_person_keys(self):
        self.assertEqual(pl.person_keys("Ивантест Примеров", self.v), ("ivantest", "primer"))
        self.assertEqual(pl.person_keys("Ваня", self.v), ("ivan", None))


class NamePatternTests(unittest.TestCase):
    def setUp(self):
        self.v = _variants()

    def test_token_forms(self):
        forms = pl.token_forms("Саша", self.v)
        for f in ("Саша", "Саше", "Сашу", "Сашей"):
            self.assertIn(f, forms)
        self.assertIn("Щеглову", pl.token_forms("Щеглов", self.v))

    def test_pattern_matches_inflected_forms(self):
        pat = pl.name_pattern("Саша", self.v)
        self.assertTrue(pat.search("Саше надо до пятницы"))
        self.assertTrue(pat.search("сказал сашей"))

    def test_pattern_respects_word_boundaries(self):
        pat = pl.name_pattern("Саша", self.v)
        self.assertIsNone(pat.search("Сашенька пришла"))
        self.assertIsNone(pat.search("ПроСаша"))

    def test_pattern_two_tokens_yo_and_whitespace(self):
        pat = pl.name_pattern("Лёша Щеглов", self.v)
        self.assertTrue(pat.search("написал Леше\nЩеглову вчера"))
        self.assertTrue(pat.search("ЛЁША ЩЕГЛОВ"))
        self.assertIsNone(pat.search("Лёша Иванов"))

    def test_pattern_escapes_regex_metacharacters(self):
        pat = pl.name_pattern("Ан.на", EMPTY)
        self.assertIsNone(pat.search("Анxна"))
        self.assertTrue(pat.search("Ан.на"))

    def test_name_pattern_without_variants(self):
        pat = pl.name_pattern("Саша", EMPTY)
        self.assertTrue(pat.search("Саша пришла"))
        self.assertIsNone(pat.search("Саше надо"))


class LevenshteinTests(unittest.TestCase):
    def test_distances(self):
        self.assertEqual(pl.levenshtein("", ""), 0)
        self.assertEqual(pl.levenshtein("primer", "primer"), 0)
        self.assertEqual(pl.levenshtein("primer", "prymer"), 1)
        self.assertEqual(pl.levenshtein("kitten", "sitting"), 3)
        self.assertEqual(pl.levenshtein("", "abc"), 3)

    def test_constant(self):
        self.assertEqual(pl.SURNAME_DISTANCE_MAX, 3)


class NormalizeSourceTests(unittest.TestCase):
    def test_processed_path_with_file(self):
        self.assertEqual(
            pl.normalize_source("_sources/processed/plaud/2026-05-25T13:34:27Z/transcript_with_summary.md"),
            "plaud/2026-05-25T13-34-27Z")

    def test_inbox_folder_without_file(self):
        self.assertEqual(pl.normalize_source("_sources/inbox/plaud/2026-05-25T13-34-27Z"),
                         "plaud/2026-05-25T13-34-27Z")

    def test_same_source_from_record_and_note_agree(self):
        a = pl.normalize_source("_sources/processed/plaud/2026-05-25T13:34:27Z/transcript.md")
        b = pl.normalize_source("_sources/inbox/plaud/2026-05-25T13:34:27Z/transcript_with_summary.md")
        self.assertEqual(a, b)

    def test_none_passes_through(self):
        self.assertIsNone(pl.normalize_source(None))



class SddInflectionListTests(unittest.TestCase):
    def test_instrumental_and_dative_surnames(self):
        v = _variants()
        self.assertTrue(pl.name_pattern("Лёша Петров", v).search("с Лёшей Петровым"))
        self.assertTrue(pl.name_pattern("Иван Новиков", v).search("Ивану Новикову"))

if __name__ == "__main__":
    unittest.main()
