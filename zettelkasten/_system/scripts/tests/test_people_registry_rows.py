"""The rows of a registry section (SDD §5.11, §9.9).

A table in the owner's data can be torn into pieces by blank lines, a `---` and
a separator row without its closing pipe. The one reader in `_common` reads
every row of the section; every write (`row-*`, `recount`, B6) puts the section
back as one continuous table; a row the reader does not return is reported as
`registry-rows-unread`.

Every name is invented; each base is a synthetic `TemporaryDirectory`.
"""

from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, OWNER, REG, PeopleBase, profile,
)
import _common as c  # type: ignore
import people_backfill as bf  # type: ignore
import people_lib as pl  # type: ignore

TILER = "petya-tiler-example"
PAINTER = "kolya-painter-example"
STALE = "vasya-stale-example"
LATE = "grisha-late-example"

PEOPLE_HEADER = "| ID | Name | Role | Org | Profile | Mentions | Last |"
PEOPLE_SEPARATOR = "|---|---|---|---|---|---|---"
STALE_HEADER = "| ID | Name | Role | Org | Profile | Mentions | Last | Reason |"
STALE_SEPARATOR = "|---|---|---|---|---|---|---|---"

ROW_FOREMAN = f"| {FOREMAN} | Саша Прорабов | foreman | renovation-example | [[{FOREMAN}]] | 1 | 2026-08-15 |"
ROW_FRONTEND = f"| {FRONTEND} | Саша Фронтендов | frontend | example-org | [[{FRONTEND}]] | 1 | 2026-09-01 |"
ROW_TILER = f"| {TILER} | Петя Плиточников | tiler |  | [[{TILER}]] | 3 |  |"
ROW_PAINTER = f"| {PAINTER} | Коля Малярный | painter |  | [[{PAINTER}]] | 0 |  |"
ROW_STALE = f"| {STALE} | Вася Давний |  |  | [[{STALE}]] | 0 |  | stale |"
ROW_LATE = f"| {LATE} | Гриша Поздний |  |  | [[{LATE}]] | 0 |  | stale |"

TORN = f"""# People Registry

## Owner

| ID | Name | Role | Profile |
|---|---|---|---|
| {OWNER} | Ivan Owner | owner | [[{OWNER}]] |

## People

Sorted by mentions.

{PEOPLE_HEADER}
{PEOPLE_SEPARATOR}
{ROW_FOREMAN}

{ROW_FRONTEND}

---
{ROW_TILER}
{ROW_PAINTER}

## Removed

| Old ID | Kind | Successor | Date | Reason |
|---|---|---|---|---|

## Stale People

{STALE_HEADER}
{STALE_SEPARATOR}
{ROW_STALE}

{ROW_LATE}
"""

LIVE = {FOREMAN, FRONTEND, TILER, PAINTER, STALE, LATE}


def torn_base(tmp: str) -> PeopleBase:
    b = PeopleBase(tmp)
    b.write(REG, TORN)
    for pid, name in ((TILER, "Петя Плиточников"), (PAINTER, "Коля Малярный"),
                      (STALE, "Вася Давний"), (LATE, "Гриша Поздний")):
        b.write(f"3_resources/people/{pid}.md", profile(pid, name))
    return b


def section(text: str, heading: str) -> str:
    start = text.index(heading + "\n")
    rest = text[start + len(heading) + 1:]
    nxt = rest.find("\n## ")
    return heading + "\n" + (rest if nxt < 0 else rest[:nxt + 1])


class ReaderTests(unittest.TestCase):
    def test_one_table_per_section_with_every_row(self):
        lines = TORN.split("\n")
        people = [t for t in c.registry_tables(lines) if t.heading == "## People"]
        self.assertEqual(len(people), 1)
        table = people[0]
        self.assertEqual(table.headers[0], "ID")
        self.assertEqual([c.table_cells(lines[i])[0] for i in table.row_indexes],
                         [FOREMAN, FRONTEND, TILER, PAINTER])

    def test_a_subheading_does_not_end_the_section(self):
        lines = TORN.replace("---\n" + ROW_TILER, "### Бригада\n\n" + ROW_TILER).split("\n")
        people = [t for t in c.registry_tables(lines) if t.heading == "## People"]
        self.assertEqual([c.table_cells(lines[i])[0] for i in people[0].row_indexes],
                         [FOREMAN, FRONTEND, TILER, PAINTER])

    def test_people_lib_and_the_identity_parser_read_the_same_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            parsed = {pid for pid, e in c.parse_people_registry(b.root).items() if e.category == "person"}
            self.assertEqual({row.id for row in pl.live_registry_rows(b.root)}, LIVE)
            self.assertEqual(parsed - {OWNER}, LIVE)


class WriterTests(unittest.TestCase):
    def test_recount_writes_each_section_as_one_continuous_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            code, out = b.core("recount", "--lock", "lint")
            self.assertEqual(code, 0, out)
            text = b.read(REG)
            self.assertEqual(section(text, "## People"),
                             "## People\n\nSorted by mentions.\n\n"
                             + "\n".join([PEOPLE_HEADER, PEOPLE_SEPARATOR, ROW_FOREMAN, ROW_FRONTEND,
                                          ROW_PAINTER, ROW_TILER.replace("| 3 |", "| 0 |")])
                             + "\n\n")
            self.assertEqual(section(text, "## Stale People"),
                             "## Stale People\n\n"
                             + "\n".join([STALE_HEADER, STALE_SEPARATOR, ROW_STALE, ROW_LATE]) + "\n")

    def test_row_insert_writes_one_continuous_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            new = "misha-new-example"
            pl.apply_edit(b.root, {"kind": "row-insert", "section": "## People", "id": new,
                                   "cells": {"ID": new, "Name": "Миша Новый", "Mentions": "0"}})
            self.assertEqual(section(b.read(REG), "## People"),
                             "## People\n\nSorted by mentions.\n\n"
                             + "\n".join([PEOPLE_HEADER, PEOPLE_SEPARATOR, ROW_FOREMAN, ROW_FRONTEND,
                                          ROW_TILER, ROW_PAINTER,
                                          f"| {new} | Миша Новый |  |  |  | 0 |  |"])
                             + "\n\n")

    def test_row_delete_writes_one_continuous_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            pl.apply_edit(b.root, {"kind": "row-delete", "section": "## People", "id": TILER, "cells": {}})
            self.assertEqual(section(b.read(REG), "## People"),
                             "## People\n\nSorted by mentions.\n\n"
                             + "\n".join([PEOPLE_HEADER, PEOPLE_SEPARATOR, ROW_FOREMAN, ROW_FRONTEND,
                                          ROW_PAINTER])
                             + "\n\n")

    def test_b6_creates_a_legacy_create_for_every_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            b.set_journal([])
            self.assertEqual(bf.run_b6(b.root), {"stage": "B6", "created": len(LIVE),
                                                   "profiles_created": [], "profiles_restored": []})
            created = {d["target"] for d in b.journal() if d["action"] == "create"}
            self.assertEqual(created, LIVE)
            self.assertNotIn("\n\n" + ROW_FRONTEND, b.read(REG))


class UnreadRowTests(unittest.TestCase):
    def test_a_row_the_reader_misses_is_reported_and_fails_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            real = pl.live_registry_rows

            def dropping(root):
                return [row for row in real(root) if row.id != PAINTER]

            with mock.patch.object(pl, "live_registry_rows", side_effect=dropping):
                result = b.check()
            self.assertEqual(result.get("registry-rows-unread"), [PAINTER])
            self.assertTrue(pl.gate_failed(result))

    def test_a_torn_table_read_whole_reports_no_unread_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            self.assertNotIn("registry-rows-unread", b.check())

    def test_a_row_inside_a_fence_is_not_a_registry_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = torn_base(tmp)
            b.write(REG, TORN.replace("Sorted by mentions.\n",
                                      f"Sorted by mentions.\n\n```\n| example-fenced-id | x |\n```\n"))
            self.assertNotIn("registry-rows-unread", b.check())


if __name__ == "__main__":
    unittest.main()
