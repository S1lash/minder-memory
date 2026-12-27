"""Candidate id grammar: `cand-DATE-HASH8-SLUG-ORDINAL` and the legacy form."""

from __future__ import annotations

import hashlib
import unittest

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore

RECORD = "20260911-meeting-example-renovation-sync"
H8 = hashlib.sha1(RECORD.encode("utf-8")).hexdigest()[:8]


class CandidateIdTests(unittest.TestCase):
    def test_shape(self):
        cid = pl.candidate_id(RECORD, "2026-09-11", "Саша", 1)
        self.assertEqual(cid, f"cand-20260911-{H8}-sasha-1")
        self.assertRegex(cid, pl.NEW_RE)

    def test_two_token_display_and_high_ordinal(self):
        cid = pl.candidate_id(RECORD, "2026-09-11", "Лёша Щеглов", 12)
        self.assertEqual(cid, f"cand-20260911-{H8}-lesha-scheglov-12")

    def test_deterministic(self):
        a = pl.candidate_id(RECORD, "2026-09-11", "Саша", 2)
        b = pl.candidate_id(RECORD, "2026-09-11", "Саша", 2)
        self.assertEqual(a, b)

    def test_record_changes_hash(self):
        a = pl.candidate_id(RECORD, "2026-09-11", "Саша", 1)
        b = pl.candidate_id(RECORD + "-2", "2026-09-11", "Саша", 1)
        self.assertNotEqual(a, b)

    def test_ordinal_distinguishes_people_with_same_slug(self):
        self.assertNotEqual(pl.candidate_id(RECORD, "2026-09-11", "Саша", 1),
                            pl.candidate_id(RECORD, "2026-09-11", "Саша", 2))

    def test_slug_truncated_to_40(self):
        cid = pl.candidate_id(RECORD, "2026-09-11",
                              "Константинопольский Длиннофамильный Примерович", 1)
        slug = cid[len(f"cand-20260911-{H8}-"):-len("-1")]
        self.assertLessEqual(len(slug), 40)
        self.assertFalse(slug.endswith("-"))
        self.assertRegex(cid, pl.NEW_RE)

    def test_non_transliterable_name_uses_fallback_slug(self):
        cid = pl.candidate_id(RECORD, "2026-09-11", "王小明", 1)
        self.assertRegex(cid, rf"^cand-20260911-{H8}-u[0-9a-f]{{6}}-1$")

    def test_rejects_bad_ordinal(self):
        for bad in (0, -1):
            with self.assertRaises(ValueError):
                pl.candidate_id(RECORD, "2026-09-11", "Саша", bad)

    def test_rejects_bad_created(self):
        for bad in ("20260911", "2026-9-11", "", "2026-09-11T10:00:00Z"):
            with self.assertRaises(ValueError):
                pl.candidate_id(RECORD, bad, "Саша", 1)

    def test_rejects_empty_record_id(self):
        with self.assertRaises(ValueError):
            pl.candidate_id("", "2026-09-11", "Саша", 1)


class IsCandidateIdTests(unittest.TestCase):
    def test_new_form(self):
        self.assertTrue(pl.is_candidate_id(f"cand-20260911-{H8}-sasha-1"))

    def test_legacy_form(self):
        self.assertTrue(pl.is_candidate_id("cand-20260501-ivan-petrov-03"))
        self.assertRegex("cand-20260501-ivan-petrov-03", pl.LEGACY_RE)

    def test_new_grammar_rejects_leading_zero_ordinal(self):
        # The legacy grammar accepts this string (hash and slug read as a slug,
        # `01` as two digits); which format a line uses is its `schema`, so the
        # new grammar alone decides the ordinal rule.
        self.assertIsNone(pl.NEW_RE.fullmatch(f"cand-20260911-{H8}-sasha-01"))

    def test_rejects(self):
        for bad in (
            f"cand-20260911-{H8}-sasha-0",
            f"cand-20260911-{H8.upper()}-sasha-1",
            "cand-2026091-ivan-03",
            "cand-20260501-ivan-petrov-3",    # legacy needs two digits
            "person-20260911-sasha-1",
            "",
        ):
            self.assertFalse(pl.is_candidate_id(bad), bad)


if __name__ == "__main__":
    unittest.main()
