"""A person born outside the core is seen, and the backfill cannot bless it.

`registry-row-without-provenance` is the engine's main invariant about people:
a row exists because a decision made it. The check was gated on «the backfill is
not unfinished», and an unexplained row is itself what made the backfill look
unfinished — so the one state the class exists to catch was the state that
silenced it, and the history conversion then wrote the row a `create` of its own.

Every name here is invented.
"""

from __future__ import annotations

import tempfile
import unittest

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_backfill as bf  # type: ignore
import people_lib as pl  # type: ignore
from tests._people_core_fixture import FOREMAN, NOTE, PeopleBase  # type: ignore
from tests.test_people_backfill import BackfillBase, legacy_line  # type: ignore

HAND_ROW = "hand-written-example"


ROW = (f"| {HAND_ROW} | Рука Написанная | friend | example-org "
       f"| [[{HAND_ROW}]] | 1 | 2026-08-15 |")


def hand_write_a_row(b: PeopleBase) -> None:
    """A row that no decision explains — a hand edit, a merge, a restored file."""
    lines = b.read(pl.REGISTRY_REL).split("\n")
    at = next(i for i, line in enumerate(lines) if line.strip() == "## People")
    end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    while end > at and not lines[end - 1].startswith("| "):
        end -= 1
    b.write(pl.REGISTRY_REL, "\n".join(lines[:end] + [ROW] + lines[end:]))


class ProvenanceAfterBackfillTests(unittest.TestCase):
    def test_a_row_written_after_the_conversion_fails_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            bf.run(b.root, "all")
            self.assertTrue(bf.status(b.root).done)
            hand_write_a_row(b)
            result = pl.check(b.root, scope="all")  # no injected status: the real one
            self.assertIn(HAND_ROW, result.get("registry-row-without-provenance", []))
            self.assertTrue(pl.gate_failed(result))

    def test_the_conversion_does_not_bless_a_row_that_came_after_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            bf.run(b.root, "all")
            hand_write_a_row(b)
            bf.run(b.root, "all")  # a later nightly conversion must not legitimise it
            result = pl.check(b.root, scope="all")
            self.assertIn(HAND_ROW, result.get("registry-row-without-provenance", []))

    def reopened_base(self, tmp: str) -> BackfillBase:
        """A converted base where the owner's ordinary life made an old bare
        mention look like someone: its note now names the one «Саша» there is."""
        b = BackfillBase(tmp, body="Саша проверил стяжку.\n")
        b.write(NOTE, pl.fm_remove(b.read(NOTE), "people", FOREMAN))
        b.legacy_buffer([legacy_line(name="Саша", cid="cand-20260911-sasha-77",
                                     quote="Саша проверил стяжку.")])
        bf.run(b.root, "all")
        b.write(NOTE, pl.fm_add(b.read(NOTE), "people", FOREMAN))
        return b

    def test_a_link_that_becomes_possible_later_does_not_silence_the_check(self):
        """The check asks about the registry, so only the registry stage may
        answer for it. Asked of the whole conversion, it went quiet on the first
        person the owner made: an old mention of that name became linkable, a
        stage looked unfinished, and any unexplained row passed the gate."""
        with tempfile.TemporaryDirectory() as tmp:
            b = self.reopened_base(tmp)
            hand_write_a_row(b)
            result = pl.check(b.root, scope="all")
            self.assertIn(HAND_ROW, result.get("registry-row-without-provenance", []))
            self.assertTrue(pl.gate_failed(result))

    def test_a_finished_conversion_does_not_come_back_as_unfinished(self):
        """Linking what became linkable is the nightly scan's daily work. Counted
        as conversion, it told the owner «your history is not converted» again
        after every person they made."""
        with tempfile.TemporaryDirectory() as tmp:
            b = self.reopened_base(tmp)
            self.assertTrue(bf.status(b.root).done)
            self.assertNotIn("people-backfill-pending", pl.check(b.root, scope="all"))

    def test_a_stage_run_on_its_own_does_not_finish_the_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = BackfillBase(tmp, body="Саша проверил стяжку.\n")
            b.legacy_buffer([legacy_line(name="Саша", cid="cand-20260911-sasha-77",
                                         quote="Саша проверил стяжку.")])
            bf.run(b.root, "B1")
            bf.run(b.root, "B6")  # the registry is done; the mention is not settled
            self.assertEqual(bf.status(b.root).stages["B2"]["undone"], 1)
            self.assertFalse(bf.status(b.root).done)

    def test_a_base_with_nothing_to_convert_still_records_that_it_converted(self):
        """A friend starting fresh has no history at all, and that is exactly
        where the first unexplained row appears — the stage has to record that it
        ran even when it had nothing to do."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            lines = b.read(pl.REGISTRY_REL).split("\n")
            at = next(i for i, line in enumerate(lines) if line.strip() == "## People")
            end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
            head = [i for i in range(at, end) if lines[i].startswith("| ")][:2]  # header + separator
            keep = lines[:at] + [lines[i] for i in range(at, end)
                                 if not lines[i].startswith("| ") or i in head] + lines[end:]
            b.write(pl.REGISTRY_REL, "\n".join(keep))
            b.set_journal([])
            bf.run(b.root, "all")
            self.assertIsNotNone(bf.completed_at(b.root))
            hand_write_a_row(b)
            result = pl.check(b.root, scope="all")
            self.assertIn(HAND_ROW, result.get("registry-row-without-provenance", []))

    def test_before_the_conversion_the_legacy_rows_are_not_reported(self):
        """A base that has not converted its history yet carries rows older than
        the lifecycle; reporting each one would fail the gate of a friend who has
        simply not run the conversion."""
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_journal([])  # no decisions at all: the state before the conversion
            result = pl.check(b.root, scope="all")
            self.assertEqual(result.get("registry-row-without-provenance", []), [])
            self.assertIn(pl.BACKFILL_PENDING_ADDRESS, result.get("people-backfill-pending", []))


if __name__ == "__main__":
    unittest.main()
