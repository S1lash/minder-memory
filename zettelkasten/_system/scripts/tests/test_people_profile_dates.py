"""A profile carries `layer`, `created` and `modified`, as every note of the base does:
the day of the decision that made it. Read with the shipped person template, the one
`create` fills. Every name is invented.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, X, PeopleBase, decision, legacy_creates)
from tests.test_people_unresolved_bracket import interrupted  # type: ignore

SHIPPED = Path(__file__).resolve().parents[3] / "5_meta/templates/person-template.md"
NEW = "sasha-stroitelev-example"


class ProfileDateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.b = PeopleBase(tmp.name)
        self.b.write("5_meta/templates/person-template.md", SHIPPED.read_text(encoding="utf-8"))

    def create(self, *extra) -> None:
        code, out = self.b.core(
            "create", "--lock", "resolve", "--id", NEW, "--name", "Саша Строителев", "--origin", "personal",
            "--is-sensitive", "false", "--basis", "owner", "--by", "resolve", "--candidate", X,
            "--context-file", self.b.text_file("context", "Строит дачу."), *extra)
        self.assertEqual(code, 0, out)

    def check_dates(self, pid: str) -> None:
        text = self.b.read(f"3_resources/people/{pid}.md")
        meta = yaml.safe_load(text.split("---\n")[1])
        day = self.b.journal()[-1]["ts"][:10]
        self.assertEqual((meta["layer"], str(meta["created"]), str(meta["modified"])), ("person", day, day))
        for field in ("layer", "created", "modified"):
            self.assertEqual(text.count(f"\n{field}: "), 1)
        self.assertNotIn("{", text)
        self.assertEqual(self.b.check(), {})

    def test_create_writes_them(self):
        self.create("--role", "builder", "--org", "renovation-example")
        self.check_dates(NEW)

    def test_a_person_with_no_role_and_no_organisation_has_them_too(self):
        self.create()
        self.check_dates(NEW)

    def test_the_profile_an_attach_makes_from_a_registry_row_has_them(self):
        (self.b.root / f"3_resources/people/{FOREMAN}.md").unlink()
        code, out = self.b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                                "--basis", "owner", "--by", "resolve")
        self.assertEqual(code, 0, out)
        self.check_dates(FOREMAN)

    def test_the_day_is_the_decisions_where_the_journal_runs_ahead_of_the_clock(self):
        """Another device's clock was ahead: the next decision takes the second after
        its line, here on the following day."""
        self.b.set_journal(legacy_creates() + [decision(
            "create", cid=None, target=FRONTEND, basis="legacy", by="backfill", ts="2031-03-31T23:59:59Z")])
        self.create()
        self.assertEqual(self.b.journal()[-1]["ts"][:10], "2031-04-01")
        self.check_dates(NEW)

    def test_the_decision_carries_the_profile_it_wrote(self):
        """`apply-pending` finishes an interrupted create from the journal alone."""
        before = self.b.snapshot()
        self.create()
        rel = f"3_resources/people/{NEW}.md"
        whole = self.b.read(rel)
        interrupted(self.b, before)
        code, out = self.b.core("apply-pending", "--lock", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.b.read(rel), whole)


if __name__ == "__main__":
    unittest.main()
