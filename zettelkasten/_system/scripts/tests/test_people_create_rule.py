"""The auto-create rule R1–R8 (SDD §15.1), each rule alone and all together.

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
                "  ivan: [иван, ваня]\n"
                "  olga: [ольга, оля]\n"
                "surname_endings:\n"
                "  ru: [ova, ov, in, a]\n"
                "inflection_endings:\n"
                "  ru: [а, у, е, ом, ым, ой, ей]\n"
            )
        return pl.load_name_variants(Path(tmp))


V = _variants()
CID = "cand-20260911-1a2b3c4d-ivantest-novikov-1"
CID2 = "cand-20260912-5e6f7a8b-ivantest-novikov-1"

REGISTRY = [
    pl.PersonRecord("ivan-primerov", "Иван Примеров"),
    pl.PersonRecord("anna-li", "Анна Ли"),
    pl.PersonRecord("petr-sinitsyn", "Пётр Синицын", owner=True),
]


def occ(cid=CID, **over):
    obj = {
        "schema": 2, "candidate_id": cid, "record_id": "20260911-meeting-example",
        "record_date": "2026-09-11", "source": "plaud/2026-09-11T10-00-00Z",
        "files": ["_records/meetings/20260911-meeting-example.md"],
        "name_written": "Ивантест Новиков", "name_display": "Ивантест",
        "surname_display": "Новиков",
        "quote": "С Ивантестом Новиковым из example-org договорились о сроках.",
        "quote_origin": "transcript", "role_hint": "руководитель проекта",
        "org_hint": "example-org", "domain": "work", "related_people": [],
        "suggested_ids": [], "proposed_id": None, "proposal_evidence": None,
        "exclude_ids": [],
        "flags": {"namesake_suspect": False, "stt_suspect": False,
                  "external_party": False, "not_person_suspect": False},
        "captured_at": "2026-09-11T23:04:38Z", "captured_by": "process", "legacy_sha1": None,
    }
    obj.update(over)
    return obj


def link(role_conflict):
    ts = "2026-09-12T01:00:00Z"
    return {"schema": 1, "decision_id": pl.decision_id(CID, "link", CID2, ts, 1), "ts": ts,
            "candidate_id": CID, "action": "link", "target": CID2, "basis": "context",
            "by": "lint", "policy": "auto", "reason": None, "name_full_key": None,
            "role_conflict": role_conflict, "evidence": "e", "edits": [], "reverses": None,
            "gate": None}


def rule(occurrences, links=(), registry=REGISTRY, removed=()):
    return pl.create_eligible(list(occurrences), list(links), registry, list(removed), variants=V)


def flags(**on):
    base = {"namesake_suspect": False, "stt_suspect": False,
            "external_party": False, "not_person_suspect": False}
    base.update(on)
    return base


class CreateRuleTests(unittest.TestCase):
    def test_create_eligible_allows_unique_surname(self):
        out = rule([occ()])
        self.assertTrue(out["eligible"])
        self.assertEqual(out["failed_rules"], [])
        self.assertEqual(out["occurrence"]["candidate_id"], CID)

    def test_r3_knows_an_alias_of_three_words(self):
        """An alias answers for the whole written name, and is read whole."""
        whole = "Ивантест Тестович Новиков"
        said = occ(name_written=whole, name_display=whole, quote=f"{whole} из example-org ответил.")
        known = pl.PersonRecord("ivan-primerov", "Иван Примеров", (whole,))
        self.assertEqual(rule([said], registry=[known])["failed_rules"], ["R3"])
        other = pl.PersonRecord("ivan-primerov", "Иван Примеров", ("Ивантест Другович Новиков",))
        self.assertTrue(rule([said], registry=[other])["eligible"])

    def test_two_token_display_carries_the_surname(self):
        out = rule([occ(name_display="Ивантест Новиков", surname_display=None)])
        self.assertTrue(out["eligible"], out["failed_rules"])

    # R1 ------------------------------------------------------------------
    def test_create_eligible_requires_transcript_quote(self):
        out = rule([occ(quote_origin="summary")])
        self.assertFalse(out["eligible"])
        self.assertIn("R1", out["failed_rules"])

    def test_r1_note_quote_is_accepted(self):
        self.assertTrue(rule([occ(quote_origin="note")])["eligible"])

    def test_r1_quote_must_hold_name_and_surname(self):
        out = rule([occ(quote="С Ивантестом договорились о сроках.")])
        self.assertIn("R1", out["failed_rules"])

    def test_r1_historical_occurrences_do_not_count(self):
        out = rule([occ(captured_by="backfill")])
        self.assertIn("R1", out["failed_rules"])

    def test_r1_without_surname(self):
        out = rule([occ(surname_display=None, quote="С Ивантестом договорились.")])
        self.assertIn("R1", out["failed_rules"])

    # R2 ------------------------------------------------------------------
    def test_r2_needs_role_and_org_on_the_same_occurrence(self):
        out = rule([occ(org_hint=None),
                    occ(candidate_id=CID2, role_hint=None, quote_origin="summary")])
        self.assertEqual(out["failed_rules"], ["R2"])

    # R3 ------------------------------------------------------------------
    def test_create_eligible_blocks_same_surname(self):
        out = rule([occ(name_display="Олег", surname_display="Примерова",
                        quote="С Олегом Примеровой из example-org договорились.")])
        self.assertIn("R3", out["failed_rules"])

    def test_r3_short_stem(self):
        out = rule([occ(name_display="Ольга", surname_display="Ли",
                        quote="С Ольгой Ли из example-org договорились.")])
        self.assertIn("R3", out["failed_rules"])

    def test_r3_counts_the_owner_row(self):
        out = rule([occ(name_display="Мария", surname_display="Синицына",
                        quote="С Марией Синицыной из example-org договорились.")])
        self.assertIn("R3", out["failed_rules"])

    # R4 ------------------------------------------------------------------
    def test_create_eligible_blocks_near_surname(self):
        out = rule([occ(name_display="Иван", surname_display="Прямеров",
                        quote="С Иваном Прямеровым из example-org договорились.")])
        self.assertIn("R4", out["failed_rules"])
        self.assertNotIn("R3", out["failed_rules"])

    def test_r4_far_surname_same_first_key_is_allowed(self):
        out = rule([occ(name_display="Ваня", surname_display="Тестовский",
                        quote="С Ваней Тестовский из example-org договорились.")])
        self.assertNotIn("R4", out["failed_rules"])

    # R5 ------------------------------------------------------------------
    def test_r5_proposed_id_retired(self):
        out = rule([occ()], removed=["ivantest-novikov"])
        self.assertIn("R5", out["failed_rules"])

    def test_r5_retired_id_with_same_first_key_and_surname_stem(self):
        self.assertIn("R5", rule([occ()], removed=["ivantest-novikova"])["failed_rules"])
        self.assertNotIn("R5", rule([occ()], removed=["oleg-novikova"])["failed_rules"])

    def test_r5_reads_the_surname_from_any_segment_of_a_retired_id(self):
        """A forgotten person whose id carries a patronymic — `maria-ivanovna-
        sidorova` — was compared on its SECOND segment, so the name never
        matched and the nightly rule made that person again."""
        made = [occ(name_display="Мариятест", surname_display="Сидорова",
                    quote="Мариятест Сидорова прислала смету.")]
        self.assertIn("R5", rule(made, removed=["mariyatest-ivanovna-sidorova"])["failed_rules"])
        self.assertNotIn("R5", rule(made, removed=["mariyatest-ivanovna-petrova"])["failed_rules"])

    def test_r5_retired_namesake_with_role_suffix(self):
        self.assertIn("R5", rule([occ()], removed=["ivantest-novikov-dev"])["failed_rules"])
        self.assertIn("R5", rule([occ()], removed=["ivantest-novikov-qa-lead"])["failed_rules"])
        self.assertNotIn("R5", rule([occ()], removed=["ivantest-novikovich"])["failed_rules"])

    def test_r3_to_r5_check_every_surname_of_the_cluster(self):
        second = occ(candidate_id=CID2, name_display="Ивантест", surname_display="Примеров",
                     quote="Ивантест Примеров звонил.", role_hint=None, org_hint=None)
        out = rule([occ(), second])
        self.assertIn("R3", out["failed_rules"])

    def test_person_record_has_no_unused_fields(self):
        import dataclasses
        self.assertEqual([f.name for f in dataclasses.fields(pl.PersonRecord)], ["id", "name", "aliases", "owner"])

    # R6 ------------------------------------------------------------------
    def test_create_eligible_blocks_role_conflict_link(self):
        out = rule([occ(), occ(candidate_id=CID2)], links=[link(True)])
        self.assertEqual(out["failed_rules"], ["R6"])
        self.assertTrue(rule([occ(), occ(candidate_id=CID2)], links=[link(False)])["eligible"])

    # R7 ------------------------------------------------------------------
    def test_r7_each_flag_blocks(self):
        for name in ("namesake_suspect", "stt_suspect", "not_person_suspect"):
            out = rule([occ(), occ(candidate_id=CID2, flags=flags(**{name: True}))])
            self.assertEqual(out["failed_rules"], ["R7"], name)

    def test_r7_external_party_does_not_block(self):
        self.assertTrue(rule([occ(flags=flags(external_party=True))])["eligible"])

    # R8 ------------------------------------------------------------------
    def test_create_eligible_requires_slug(self):
        out = rule([occ(name_display="王", surname_display="小明",
                        quote="С 王 小明 из example-org договорились.")])
        self.assertIn("R8", out["failed_rules"])
        self.assertNotIn("R1", out["failed_rules"])

    # together ------------------------------------------------------------
    def test_failures_are_reported_together_in_rule_order(self):
        out = rule([occ(name_display="Иван", surname_display="Примеров", org_hint=None,
                        quote="С Иваном Примеровым договорились.",
                        flags=flags(stt_suspect=True))],
                   removed=["ivan-primerov"])
        self.assertEqual(out["failed_rules"], ["R2", "R3", "R4", "R5", "R7"])
        self.assertFalse(out["eligible"])


if __name__ == "__main__":
    unittest.main()
