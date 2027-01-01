"""An occurrence bootstrap writes from the owner's «People who matter» table.

It has no record and no note: `record_id` is null, `files` is empty and the
quote is the owner's own table row. The automatic rule never creates from it
(R1 counts `process` occurrences only), so its cluster reaches the owner with a
`person-create` proposal. Every name is invented.
"""

from __future__ import annotations

import json
import tempfile
import unittest

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_core as core  # type: ignore
import people_lib as pl  # type: ignore
from tests._people_core_fixture import BUFFER, PeopleBase, occurrence  # type: ignore

ROW = "| Ивантест Новиков | ivantest-novikov | руководитель проекта | example-org | colleague |"
CID = pl.candidate_id("describe-me", "2026-09-17", "Ивантест Новиков", 1)


def bootstrap_occurrence(**over) -> dict:
    fields = dict(captured_by="bootstrap")
    fields.update(over)
    return occurrence(
        CID, files=(), record_id=None, record_date="2026-09-17", source="describe-me",
        name_written="Ивантест Новиков", name_display="Ивантест Новиков",
        surname_display="Новиков", quote=ROW, quote_origin="note",
        role_hint="руководитель проекта", org_hint="example-org", domain="work",
        suggested_ids=[], proposed_id=None, proposal_evidence=None,
        captured_at="2026-09-17T09:00:00Z", **fields)


class BootstrapOccurrenceSchemaTests(unittest.TestCase):
    def test_bootstrap_is_a_captured_by_value(self):
        self.assertIn("bootstrap", pl.CAPTURED_BY)

    def test_bootstrap_occurrence_without_record_or_files_is_valid(self):
        self.assertEqual(pl.validate_occurrence(bootstrap_occurrence()), [])

    def test_a_process_occurrence_still_needs_a_record_and_files(self):
        errors = pl.validate_occurrence(bootstrap_occurrence(captured_by="process"))
        self.assertIn("record_id may be null only for occurrences captured by backfill or bootstrap", errors)
        self.assertIn("files may be empty only for occurrences captured by backfill or bootstrap", errors)


class BootstrapOccurrenceCoreTests(unittest.TestCase):
    def test_append_needs_no_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = b.core("append-occurrence", "--lock", "process",
                               "--json-file", b.json_file("occ", bootstrap_occurrence()))
            self.assertEqual((code, out), (0, {"candidate_id": CID}))
            lines = [json.loads(line) for line in b.read(BUFFER).splitlines() if line.strip()]
            self.assertEqual(lines[-1]["captured_by"], "bootstrap")

    def test_check_reports_no_missing_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.core("append-occurrence", "--lock", "process",
                   "--json-file", b.json_file("occ", bootstrap_occurrence()))
            code, out = b.core("check", "--scope", "all")
            self.assertNotIn("occurrence-without-surface", json.dumps(out, ensure_ascii=False))

    def test_the_rule_never_creates_from_it(self):
        out = pl.create_eligible([bootstrap_occurrence()], [], [], [])
        self.assertFalse(out["eligible"])
        self.assertIn("R1", out["failed_rules"])

    def test_mention_line_names_the_source_not_a_note(self):
        view = core.ClusterView(CID, [CID], [bootstrap_occurrence()])
        self.assertEqual(core.mention_lines(view),
                         ["- describe-me (2026-09-17) — «" + core.first_sentence(ROW) + "»"])


PROFILE = """# Profile

## People who matter (optional, helpful)

> Table explanation.

| Name (any form) | Canonical id (firstname-lastname) | Role | Org | Relationship |
|---|---|---|---|---|
| {how you call them} | {ivan-petrov} | {their role} | {their org — leave empty for personal-context relations} | {colleague / neighbour / mentor / family / partner / ...} |
| Ивантест Новиков | ivantest-novikov | руководитель проекта | example-org | colleague |
| Олятест |  |  |  | neighbour |

## Projects you care about (optional, helpful)

| Name | Id |
|---|---|
| Example | example |
"""


class ProfileOccurrencesTests(unittest.TestCase):
    def occurrences(self, existing=()):
        return pl.profile_occurrences(PROFILE, "2026-09-17", list(existing))

    def test_one_occurrence_per_filled_row(self):
        occs = self.occurrences()
        self.assertEqual([o["name_display"] for o in occs], ["Ивантест Новиков", "Олятест"])
        for occ in occs:
            self.assertEqual(pl.validate_occurrence(dict(occ, captured_at="2026-09-17T00:00:00Z")), [])

    def test_relationship_goes_to_role_hint(self):
        work, personal = self.occurrences()
        self.assertEqual(work["role_hint"], "руководитель проекта, colleague")
        self.assertEqual(personal["role_hint"], "neighbour")

    def test_fields_of_the_row(self):
        work, personal = self.occurrences()
        self.assertEqual(work["quote"], "| Ивантест Новиков | ivantest-novikov | руководитель проекта | example-org | colleague |")
        self.assertEqual((work["org_hint"], work["domain"], work["surname_display"]), ("example-org", "work", "Новиков"))
        self.assertEqual((personal["org_hint"], personal["domain"], personal["surname_display"]), (None, "personal", None))
        self.assertEqual((work["record_id"], work["files"], work["source"], work["captured_by"], work["quote_origin"]),
                         (None, [], "describe-me", "bootstrap", "note"))
        self.assertEqual(work["candidate_id"], pl.candidate_id("describe-me", "2026-09-17", "Ивантест Новиков", 1))

    def test_canonical_id_is_not_carried(self):
        for occ in self.occurrences():
            self.assertEqual((occ["proposed_id"], occ["suggested_ids"]), (None, []))

    def test_a_rerun_on_another_day_adds_nothing(self):
        first = self.occurrences()
        again = pl.profile_occurrences(PROFILE, "2026-09-20", first)
        self.assertEqual(again, [])

    def test_no_table_no_occurrences(self):
        self.assertEqual(pl.profile_occurrences("# Profile\n\nNothing here.\n", "2026-09-17", []), [])


class ProfileOccurrencesCommandTests(unittest.TestCase):
    def test_command_prints_what_append_takes_and_a_rerun_prints_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write("_sources/processed/describe-me/PROFILE.md", PROFILE)
            code, out = b.core("profile-occurrences", "--profile", "_sources/processed/describe-me/PROFILE.md",
                               "--date", "2026-09-17")
            self.assertEqual(code, 0)
            self.assertEqual(len(out["occurrences"]), 2)
            for occ in out["occurrences"]:
                code, _ = b.core("append-occurrence", "--lock", "process",
                                 "--json-file", b.json_file("occ", occ))
                self.assertEqual(code, 0)
            code, out = b.core("profile-occurrences", "--profile", "_sources/processed/describe-me/PROFILE.md",
                               "--date", "2026-09-20")
            self.assertEqual((code, out["occurrences"]), (0, []))


if __name__ == "__main__":
    unittest.main()
