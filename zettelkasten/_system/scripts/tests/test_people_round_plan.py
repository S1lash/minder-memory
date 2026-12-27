"""`people_core.py round-plan` (SDD §11.1): what one round of questions is made of.

After the history conversion every mention is a cluster of its own, so «one item,
one cluster» asks about one name as many times as the base says it. A round asks
about a name once, with every open mention of it on the table.

Every name is invented; the base is synthetic.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
from tests.test_people_queue_plan import (  # type: ignore
    ALL_POLICY, RECURRING_POLICY, base_with, cluster_occurrence, plan, render, tree_digest)


def round_plan(b, out: Path, size: int = 20) -> dict:
    code, result = b.core("round-plan", "--size", str(size), "--out", str(out))
    assert code == 0, result
    return result


def detail(out: Path, entry: dict) -> dict:
    return json.loads((out / entry["file"]).read_text(encoding="utf-8"))


class RoundPlanTests(unittest.TestCase):
    def setUp(self):
        self._tmp, self._out = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(self._out.cleanup)
        self.tmp, self.out = self._tmp.name, Path(self._out.name)

    def base(self, policy=RECURRING_POLICY):
        self.sasha = [cluster_occurrence("Саша", i, f"2026-05-{i:02d}") for i in range(1, 5)]
        self.sasha.append(cluster_occurrence("Саша", 5, "2026-05-05", surname="Плиткин"))
        self.olya = [cluster_occurrence("Оля", i, f"2026-06-{i:02d}") for i in (1, 2)]
        self.petr = [cluster_occurrence("Пётр", 9, "2026-07-01")]
        return base_with(self.tmp, self.sasha + self.olya + self.petr, policy=policy)

    def test_a_name_comes_once_with_every_open_mention(self):
        b = self.base()
        out = round_plan(b, self.out)
        self.assertEqual([(n["name"], n["mentions"], n["clusters"]) for n in out["names"]],
                         [("Саша", 5, 5), ("Оля", 2, 2)])
        sasha = detail(self.out, out["names"][0])
        listed = [c for cluster in sasha["clusters"] for c in cluster["candidates"]]
        self.assertEqual(sorted(listed), sorted(o["candidate_id"] for o in self.sasha))
        mention = next(m for c in sasha["clusters"] for m in c["mentions"]
                       if m["candidate"] == self.sasha[0]["candidate_id"])
        self.assertEqual((mention["path"], mention["date"], mention["quote"]),
                         (self.sasha[0]["files"][0], "2026-05-01", self.sasha[0]["quote"]))

    def test_the_policy_holds_a_name_back_here_too(self):
        out = round_plan(self.base(), self.out)
        self.assertEqual((out["held_back_names"], out["names_left"]), (1, 0))
        self.assertNotIn("Пётр", [n["name"] for n in out["names"]])

    def test_the_size_cuts_names_and_says_what_is_left(self):
        out = round_plan(self.base(ALL_POLICY), self.out, size=1)
        self.assertEqual([n["name"] for n in out["names"]], ["Саша"])
        self.assertEqual((out["names_left"], out["mentions_left"]), (2, 3))

    def test_the_order_is_the_order_of_the_queue(self):
        """One order, not two: what the owner sees first in the queue file is
        what the round asks first."""
        b = self.base(ALL_POLICY)
        display = {o["candidate_id"]: o["name_display"].split()[0]
                   for o in self.sasha + self.olya + self.petr}
        self.assertEqual([n["name"] for n in round_plan(b, self.out)["names"]],
                         [display[a] for a in plan(b)["render"]])

    def test_the_most_mentioned_name_comes_first_wherever_history_met_it(self):
        rare = [cluster_occurrence("Аня", i, f"2026-01-{i:02d}") for i in (1, 2)]
        often = [cluster_occurrence("Юра", i, f"2026-08-{i:02d}") for i in range(3, 7)]
        b = base_with(self.tmp, rare + often, policy=RECURRING_POLICY)
        self.assertEqual([n["name"] for n in round_plan(b, self.out)["names"]], ["Юра", "Аня"])

    def test_a_name_with_an_open_item_keeps_its_place_and_names_the_item(self):
        b = self.base()
        first = plan(b)["render"]
        render(b, first)
        out = round_plan(b, self.out)
        self.assertEqual([n["name"] for n in out["names"]], ["Саша", "Оля"])
        self.assertEqual([n["item"] for n in out["names"]], first)

    def test_an_answer_shrinks_the_next_round(self):
        """The round is read from the journal, so what an answer settled is gone
        from the next one without a lint run in between."""
        b = self.base()
        answered = [arg for o in self.sasha[:4] for arg in ("--candidate", o["candidate_id"])]
        code, out = b.core("dismiss", "--lock", "resolve", *answered, "--reason", "one_off", "--by", "resolve")
        self.assertEqual(code, 0, out)
        out = round_plan(b, self.out)
        self.assertEqual([(n["name"], n["mentions"]) for n in out["names"]], [("Оля", 2)])
        self.assertEqual(out["held_back_names"], 2)  # one mention of «Саша» is left, and it is history

    def test_a_past_answer_about_the_name_comes_along(self):
        b = self.base(ALL_POLICY)
        code, out = b.core("dismiss", "--lock", "resolve", "--candidate", self.olya[0]["candidate_id"],
                           "--reason", "one_off", "--by", "resolve")
        self.assertEqual(code, 0, out)
        prior = {n["name"]: n["prior"] for n in round_plan(b, self.out)["names"]}
        self.assertEqual((prior["Саша"], "разовое упоминание" in prior["Оля"]), ("none", True))

    def test_the_documents_name_the_keys_the_command_returns(self):
        out = round_plan(self.base(), self.out)
        repo = Path(__file__).resolve().parents[4]
        for rel in ("platform/people-lifecycle/SDD.md",
                    "integrations/claude-code/skills/minder-mem-resolve-clarifications/SKILL.md"):
            path = repo / rel
            if not path.is_file():
                continue  # the design record is not shipped
            shape = re.search(r'\{"names":.*?"held_back_names"[^}]*\}', path.read_text(encoding="utf-8"), re.S)
            self.assertIsNotNone(shape, rel)
            self.assertEqual(set(re.findall(r'"([a-z_]+)"', shape.group(0))), set(out) | set(out["names"][0]), rel)

    def test_it_writes_nothing_into_the_base(self):
        b = self.base()
        before = tree_digest(b.root)
        round_plan(b, self.out)
        self.assertEqual(tree_digest(b.root), before)
        code, out = b.core("round-plan", "--size", "5", "--out", str(b.root / "_system" / "state" / "round"))
        self.assertEqual((code, out["error"]), (6, "E_OUT_IN_BASE"))
        self.assertEqual(tree_digest(b.root), before)

    def test_a_smaller_round_leaves_no_file_of_the_previous_one(self):
        b = self.base()
        round_plan(b, self.out)
        out = round_plan(b, self.out, size=1)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [n["file"] for n in out["names"]])


if __name__ == "__main__":
    unittest.main()
