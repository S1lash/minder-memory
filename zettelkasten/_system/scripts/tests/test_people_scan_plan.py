"""Lint Scan C.2 on a base with thousands of open mentions (SDD §8.1).

Spelling settles links in one pass and never against an `unlink`; one read
returns the clusters a model has something to say about; one call writes the
verdicts, and a verdict stands until the data behind it changes.

Every name is invented; each base is a synthetic `TemporaryDirectory`.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, PeopleBase, decision, legacy_creates, occurrence,
)
from tests.test_people_queue_plan import base_with, cluster_occurrence  # type: ignore
import people_core as core  # type: ignore
import people_lib as pl  # type: ignore

AUTO = "people:\n  create: auto\n  attach_context: auto\n  historical: all\n  queue_open_max: 50\n"
JOURNAL_POLICY = "people:\n  create: auto\n  attach_context: journal\n  historical: all\n  queue_open_max: 50\n"
SKILL = Path(__file__).resolve().parents[4] / "integrations/claude-code/skills/minder-mem-lint/SKILL.md"
PROFILE = f"3_resources/people/{FOREMAN}.md"


def legacy_proposal(cid: str, person: str = FOREMAN, ts: str = "2026-09-02T00:00:00Z") -> dict:
    return decision("propose", cid=cid, target=person, ts=ts, basis="legacy", by="backfill",
                    policy="auto", evidence="единственный человек с этим именем в people: записи")


def proposed(tmp, count: int = 1, policy: str = AUTO, extra=()) -> tuple[PeopleBase, list[str]]:
    """`count` historical «Саша», each proposed to the foreman by the conversion."""
    occs = [cluster_occurrence("Саша", i, f"2026-05-{i:02d}") for i in range(1, count + 1)]
    b = base_with(tmp, occs + list(extra), policy=policy)
    cids = [o["candidate_id"] for o in occs]
    b.set_journal(legacy_creates() + [legacy_proposal(c) for c in cids])
    return b, cids


def scan(b) -> dict:
    code, out = b.core("scan-plan", "--json")
    assert code == 0, out
    return out


def judge(b, *verdicts):
    path = b.json_file("verdicts", [
        {"anchor": a, "person": p, "verdict": v, "evidence": "Речь о стяжке."} for a, p, v in verdicts])
    return b.core("judge", "--lock", "lint", "--by", "lint", "--json-file", path)


def link(b, a, c, by="lint", lock="lint", action="link"):
    return b.core(action, "--lock", lock, "--candidate", a, "--target", c, "--by", by,
                  "--role-conflict", "false")


def mechanical(b) -> int:
    code, out = b.core("link-mechanical", "--lock", "lint", "--by", "lint")
    assert code == 0, out
    return out["linked"]


def groups(b) -> list[list[str]]:
    return sorted(sorted(v.members) for v in core.open_clusters(core.load_state(b.root)).values())


def person_ready(ordinal: int, surname: str, **over) -> dict:
    """An occurrence the automatic-creation rule accepts."""
    occ = cluster_occurrence("Глеб", ordinal, f"2026-05-{ordinal:02d}", surname=surname, captured_by="process")
    return dict(occ, role_hint="штукатур", org_hint="Ремстрой", **over)


class MechanicalLinkStandsTests(unittest.TestCase):
    def three(self, tmp):
        occs = [cluster_occurrence("Пров", i, f"2026-05-0{i}", surname="Селезнёв") for i in (1, 2, 3)]
        return base_with(tmp, occs, policy=AUTO), [o["candidate_id"] for o in occs]

    def test_an_unlinked_pair_is_not_linked_again(self):
        for by, lock in (("resolve", "resolve"), ("lint", "lint")):
            with self.subTest(by=by), tempfile.TemporaryDirectory() as tmp:
                b, (x, y, z) = self.three(tmp)
                b.set_buffer(b.buffer()[:2])
                self.assertEqual(mechanical(b), 1)
                self.assertEqual(link(b, x, y, by, lock, "unlink")[0], 0)
                before = b.snapshot()
                self.assertEqual(mechanical(b), 0)
                self.assertEqual(b.snapshot(), before)

    def test_a_cluster_split_into_three_stays_three(self):
        """Links run through the anchor, so two of the three pairs were never
        linked by name — the split still told all three apart."""
        with tempfile.TemporaryDirectory() as tmp:
            b, cids = self.three(tmp)
            self.assertEqual(mechanical(b), 2)
            for d in [d for d in b.journal() if d["action"] == "link"]:
                self.assertEqual(link(b, d["candidate_id"], d["target"], "resolve", "resolve", "unlink")[0], 0)
            self.assertEqual(mechanical(b), 0)
            self.assertEqual(groups(b), sorted([c] for c in cids))

    def test_a_new_mention_does_not_bridge_what_was_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x, y, z) = self.three(tmp)
            whole = b.buffer()
            b.set_buffer(whole[:2])
            mechanical(b)
            link(b, x, y, "resolve", "resolve", "unlink")
            b.set_buffer(whole)
            mechanical(b)
            self.assertFalse(any({x, y} <= set(g) for g in groups(b)), groups(b))

    def test_the_owner_may_link_it_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x, y, z) = self.three(tmp)
            b.set_buffer(b.buffer()[:2])
            mechanical(b)
            link(b, x, y, "resolve", "resolve", "unlink")
            code, out = link(b, x, y)
            self.assertEqual((code, out["error"]), (6, "E_UNDONE"))
            self.assertEqual(link(b, x, y, "resolve", "resolve")[0], 0)
            self.assertEqual(groups(b), [sorted((x, y))])
            self.assertEqual(pl.parted_pairs(b.journal()), {})

    def test_short_surnames_a_letter_or_two_apart_are_different_people(self):
        pairs = [("Попов", "Петров", 0), ("Котов", "Попов", 0), ("Гуменко", "Лысенко", 0),
                 ("Кузнецов", "Кузнетцов", 1), ("Галкин", "Галкина", 1)]
        for one, other, linked in pairs:
            with self.subTest(one=one, other=other), tempfile.TemporaryDirectory() as tmp:
                b = base_with(tmp, [cluster_occurrence("Пров", 1, "2026-05-01", surname=one),
                                    cluster_occurrence("Пров", 2, "2026-05-02", surname=other)], policy=AUTO)
                self.assertEqual(mechanical(b), linked)

    def test_a_speaker_label_is_not_a_surname(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = base_with(tmp, [cluster_occurrence("Speaker", i, f"2026-05-0{i}", surname="1") for i in (1, 2)],
                          policy=AUTO)
            self.assertEqual(mechanical(b), 0)

    def test_every_surname_of_the_cluster_is_compared_not_the_first(self):
        """Each spelling is near the next one; the ends are two people."""
        near = ("Барановский", "Бурановский", "Бурлаковский")
        stems = [pl.surname_stem(s) for s in near]
        self.assertEqual([pl.same_surname(stems[i], stems[j]) for i, j in ((0, 1), (1, 2), (0, 2))],
                         [True, True, False])
        with tempfile.TemporaryDirectory() as tmp:
            occs = [cluster_occurrence("Пров", i, f"2026-05-0{i}", surname=s) for i, s in ((2, near[0]), (1, near[1]), (3, near[2]))]
            b = base_with(tmp, occs, policy=AUTO)  # the middle spelling comes first
            self.assertEqual(mechanical(b), 1)
            first, _, third = (o["candidate_id"] for o in occs)
            self.assertFalse(any({first, third} <= set(g) for g in groups(b)), groups(b))

    def test_two_people_of_one_record_are_not_linked(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = cluster_occurrence("Пров", 1, "2026-05-01", surname="Селезнёв")
            twin = dict(a, candidate_id=pl.candidate_id(a["record_id"], a["record_date"], a["name_display"], 2))
            b = base_with(tmp, [a, twin], policy=AUTO)
            self.assertEqual(mechanical(b), 0)

    def test_an_excluded_person_is_not_linked_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = dict(cluster_occurrence("Пров", 1, "2026-05-01", surname="Селезнёв"),
                     proposed_id=FOREMAN, proposal_evidence="Речь о стяжке.")
            c = dict(cluster_occurrence("Пров", 2, "2026-05-02", surname="Селезнёв"), exclude_ids=[FOREMAN])
            b = base_with(tmp, [a, c], policy=AUTO)
            self.assertEqual(mechanical(b), 0)


class ScanPlanTests(unittest.TestCase):
    def test_the_batch_agrees_with_the_single_command_on_every_cluster(self):
        with tempfile.TemporaryDirectory() as tmp:
            occs = [person_ready(1, "Штукатуров"), person_ready(2, "Прорабов"),
                    dict(person_ready(3, "Маляров"), org_hint=None),
                    dict(person_ready(4, "Плиточников"), flags=dict(occurrence()["flags"], stt_suspect=True)),
                    dict(person_ready(5, "Каменщиков"), captured_by="backfill"),
                    person_ready(6, "Слесарев"), person_ready(7, "Слесарев"),
                    cluster_occurrence("Саша", 8, "2026-05-08")]
            b = base_with(tmp, occs, policy=AUTO)
            self.assertEqual(link(b, occs[5]["candidate_id"], occs[6]["candidate_id"])[0], 0)
            single = set()
            for anchor in core.open_clusters(core.load_state(b.root)):
                code, out = b.core("create-eligible", "--anchor", anchor)
                self.assertEqual(code, 0)
                if out["eligible"]:
                    single.add(anchor)
            batch = {e["anchor"]: e for e in scan(b)["create"]}
            self.assertEqual(set(batch), single)
            self.assertEqual(len(single), 2)
            pair = next(e for e in batch.values() if len(e["candidates"]) == 2)
            self.assertEqual({m["quote"] for m in pair["mentions"]}, {"Глеб Слесарев говорил об этом."})

    def test_a_settled_mention_of_the_cluster_still_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            doubtful = dict(person_ready(1, "Слесарев"), flags=dict(occurrence()["flags"], stt_suspect=True))
            clear = person_ready(2, "Слесарев")
            b = base_with(tmp, [doubtful, clear], policy=AUTO)
            self.assertEqual(link(b, doubtful["candidate_id"], clear["candidate_id"])[0], 0)
            self.assertEqual(b.core("dismiss", "--lock", "resolve", "--candidate", doubtful["candidate_id"],
                                    "--reason", "one_off", "--by", "resolve")[0], 0)
            self.assertFalse(b.core("create-eligible", "--anchor", clear["candidate_id"])[1]["eligible"])
            self.assertEqual(scan(b)["create"], [])

    def test_an_undone_create_is_not_offered_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            occ = person_ready(1, "Штукатуров")
            b = base_with(tmp, [occ], policy=AUTO)
            entry, = scan(b)["create"]
            code, out = b.core("create", "--lock", "lint", "--candidate", entry["anchor"], "--id", "gleb-shtukaturov",
                               "--name", "Глеб Штукатуров", "--origin", "personal", "--is-sensitive", "false",
                               "--context-file", b.text_file("context", "Глеб."), "--basis", "rule", "--by", "lint")
            self.assertEqual(code, 0, out)
            self.assertEqual(b.core("detach", "--lock", "resolve", "--candidate", entry["anchor"], "--by", "resolve")[0], 0)
            self.assertEqual(scan(b)["create"], [])

    def test_a_conversion_proposal_comes_with_what_the_judgment_needs(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp)
            b.write(PROFILE, b.read(PROFILE).replace("Контекст.\n", "Прораб на стройке.\n"))
            out = scan(b)
            entry, = out["judge"]
            self.assertEqual((entry["anchor"], entry["person"], entry["candidates"]), (x, FOREMAN, [x]))
            self.assertEqual(entry["mentions"][0]["quote"], "Саша говорил об этом.")
            self.assertEqual(entry["compatible"], [FRONTEND])
            self.assertEqual(out["people"][FOREMAN]["context"], "Прораб на стройке.")
            self.assertEqual(out["people"][FRONTEND]["name"], "Саша Фронтендов")

    def test_the_plans_can_be_read_page_by_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, _ = proposed(tmp, 3)
            for name in ("scan-plan", "queue-plan"):
                self.assertGreater(b.run(name, "--json").stdout.count("\n"), 20)

    def test_what_needs_no_model_does_not_lengthen_the_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, _ = proposed(tmp, 2)
            size = len(json.dumps(scan(b), ensure_ascii=False))
            journal = b.journal()
            silent = ([cluster_occurrence("Саша", 100 + i, "2026-06-01") for i in range(150)]
                      + [cluster_occurrence("Пров", 300 + i, "2026-06-01", surname=f"Селезнёв{i}") for i in range(150)])
            b.set_buffer(b.buffer() + silent)
            b.set_journal(journal)
            out = scan(b)
            self.assertEqual(out["open_clusters"], 302)
            self.assertLess(len(json.dumps(out, ensure_ascii=False)) - size, 20)

    def test_a_night_judges_a_portion_and_names_the_rest(self):
        with tempfile.TemporaryDirectory() as tmp:
            total = pl.JUDGE_MAX + 5
            occs = [cluster_occurrence("Саша", i, "2026-05-01") for i in range(total)]
            b = base_with(tmp, occs, policy=AUTO)
            b.set_journal(legacy_creates() + [legacy_proposal(o["candidate_id"]) for o in occs])
            first = scan(b)
            self.assertEqual((len(first["judge"]), first["judge_left"]), (pl.JUDGE_MAX, 5))
            code, out = judge(b, *[(e["anchor"], e["person"], "unknown") for e in first["judge"]])
            self.assertEqual(code, 0, out)
            second = scan(b)
            self.assertEqual((len(second["judge"]), second["judge_left"], second["judged"]), (5, 0, pl.JUDGE_MAX))
            self.assertFalse({e["anchor"] for e in first["judge"]} & {e["anchor"] for e in second["judge"]})

    def test_a_person_the_rule_made_is_checked_against_the_open_mentions(self):
        with tempfile.TemporaryDirectory() as tmp:
            bare = cluster_occurrence("Глеб", 2, "2026-05-02")
            other = cluster_occurrence("Глеб", 3, "2026-05-03", surname="Краснодеревщиков")
            b = base_with(tmp, [person_ready(1, "Штукатуров"), bare, other], policy=AUTO)
            entry, = scan(b)["create"]
            self.assertEqual(scan(b)["judge"], [])
            code, out = b.core("create", "--lock", "lint", "--candidate", entry["anchor"], "--id", "gleb-shtukaturov",
                               "--name", "Глеб Штукатуров", "--origin", "personal", "--is-sensitive", "false",
                               "--context-file", b.text_file("context", "Глеб."), "--basis", "rule", "--by", "lint")
            self.assertEqual(code, 0, out)
            asked = [(e["anchor"], e["person"]) for e in scan(b)["judge"]]
            self.assertEqual(asked, [(bare["candidate_id"], "gleb-shtukaturov")])
            # Attached and taken back by the owner: the question is closed for good.
            self.assertEqual(judge(b, (*asked[0], "same"))[1]["results"][0]["outcome"], "attached")
            self.assertEqual(b.core("detach", "--lock", "resolve", "--candidate", bare["candidate_id"],
                                    "--by", "resolve")[0], 0)
            self.assertEqual(scan(b)["judge"], [])


class JudgeTests(unittest.TestCase):
    def state(self, b, cid):
        return core.load_state(b.root).candidate_state(cid)

    def test_same_attaches_under_auto(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp)
            before = b.check()
            code, out = judge(b, (x, FOREMAN, "same"))
            self.assertEqual((code, out["results"][0]["outcome"]), (0, "attached"))
            self.assertEqual((self.state(b, x).state, self.state(b, x).pid), ("ATTACHED", FOREMAN))
            self.assertEqual(b.journal()[-1]["evidence"], "Речь о стяжке.")
            self.assertEqual(b.check(), before)

    def test_same_under_journal_is_kept_for_the_owner_and_not_judged_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp, policy=JOURNAL_POLICY)
            code, out = judge(b, (x, FOREMAN, "same"))
            self.assertEqual((code, out["results"][0]["outcome"]), (0, "proposed"))
            self.assertEqual((self.state(b, x).state, self.state(b, x).proposal), ("OPEN", FOREMAN))
            self.assertEqual(scan(b)["judge"], [])
            # The owner allows it later: the verdict already stands, no model is asked.
            b.write("_system/state/insights-config.yaml", AUTO)
            self.assertEqual(len(b.core("apply-known", "--lock", "lint", "--by", "lint")[1]["decisions"]), 1)
            self.assertEqual(self.state(b, x).state, "ATTACHED")

    def test_unknown_stays_proposed_and_waits_for_new_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp)
            self.assertEqual(judge(b, (x, FOREMAN, "unknown"))[0], 0)
            self.assertEqual(self.state(b, x).proposal, FOREMAN)
            self.assertEqual((scan(b)["judge"], scan(b)["judged"]), ([], 1))
            # Counters and mention lines move every night and say nothing new.
            b.write(PROFILE, b.read(PROFILE) + "- [[another-note|Ещё одна]] — 2026-09-02\n")
            self.assertEqual(scan(b)["judge"], [])
            text = b.read(PROFILE)
            b.write(PROFILE, text.replace("Контекст.\n", "Прораб, отвечает за стяжку.\n"))
            self.assertEqual(len(scan(b)["judge"]), 1)
            b.write(PROFILE, text)
            self.assertEqual(scan(b)["judge"], [])
            mention = b.buffer()[0]
            for new in ({"quote": "Саша опять про стяжку."}, {"related_people": [FRONTEND]}, {"role_hint": "прораб"}):
                with self.subTest(new=new):
                    b.set_buffer([dict(mention, **new)])
                    self.assertEqual(len(scan(b)["judge"]), 1)

    def test_different_drops_the_proposal(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp)
            code, out = judge(b, (x, FOREMAN, "different"))
            self.assertEqual((code, out["results"][0]["outcome"]), (0, "rejected"))
            self.assertIsNone(self.state(b, x).proposal)
            self.assertEqual(scan(b)["judge"], [])

    def test_different_from_one_and_same_as_another_in_one_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp)
            code, out = judge(b, (x, FOREMAN, "different"), (x, FRONTEND, "same"))
            self.assertEqual([r["outcome"] for r in out["results"]], ["rejected", "attached"])
            self.assertEqual(self.state(b, x).pid, FRONTEND)

    def test_an_answer_taken_back_is_neither_asked_nor_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x, y) = proposed(tmp, 2)
            judge(b, (x, FOREMAN, "same"))
            self.assertEqual(b.core("detach", "--lock", "resolve", "--candidate", x, "--by", "resolve")[0], 0)
            self.assertEqual([e["anchor"] for e in scan(b)["judge"]], [y])
            before = len(b.journal())
            code, out = judge(b, (x, FOREMAN, "same"), (y, FOREMAN, "same"))
            self.assertEqual([r.get("error") for r in out["results"]], ["E_UNDONE", None])
            self.assertEqual((code, len(b.journal()) - before), (0, 1))

    def test_one_refusal_does_not_stop_the_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x, y) = proposed(tmp, 2)
            code, out = judge(b, (x, "nobody-example", "same"), (y, FOREMAN, "same"))
            self.assertEqual([r["outcome"] for r in out["results"]], ["refused", "attached"])

    def test_a_malformed_file_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp)
            before = b.snapshot()
            for bad in ([{"anchor": x, "person": FOREMAN, "verdict": "maybe", "evidence": "e"}],
                        [{"anchor": x, "person": FOREMAN, "verdict": "same", "evidence": " "}], {"a": 1}):
                code, out = b.core("judge", "--lock", "lint", "--by", "lint", "--json-file", b.json_file("bad", bad))
                self.assertEqual((code, out["error"]), (6, "E_SCHEMA"))
            self.assertEqual(b.snapshot(), before)


class ContextProposalTests(unittest.TestCase):
    """A proposal `/minder:mem:process` made has been judged already."""

    def test_auto_attaches_it_without_a_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write("_system/state/insights-config.yaml", AUTO)
            self.assertEqual(scan(b)["judge"], [])
            self.assertEqual(len(b.core("apply-known", "--lock", "lint", "--by", "lint")[1]["decisions"]), 1)
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["target"], d["basis"], d["evidence"]),
                             ("attach", FOREMAN, "context", "Речь о стяжке."))

    def test_journal_leaves_it_to_the_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(b.core("apply-known", "--lock", "lint", "--by", "lint")[1]["decisions"], [])
            self.assertEqual(scan(b)["judge"], [])

    def test_a_proposal_nobody_judged_is_not_attached(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, _ = proposed(tmp)
            self.assertEqual(b.core("apply-known", "--lock", "lint", "--by", "lint")[1]["decisions"], [])

    def test_an_excluded_person_is_not_attached(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write("_system/state/insights-config.yaml", AUTO)
            b.set_buffer([occurrence(exclude_ids=[FOREMAN])])
            self.assertEqual(b.core("apply-known", "--lock", "lint", "--by", "lint"), (0, {"decisions": []}))


class QueuePlanFragmentTests(unittest.TestCase):
    """The texts are written from the plan: no other file has to be read."""

    def plan(self, b):
        code, out = b.core("queue-plan", "--json")
        self.assertEqual(code, 0, out)
        return out

    def test_the_portion_carries_its_fragments_and_the_namesakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp, extra=[cluster_occurrence("Пров", 9, "2026-05-09", surname="Селезнёв")])
            out = self.plan(b)
            entries = {e["anchor"]: e for e in out["clusters"]}
            self.assertEqual(sorted(entries), sorted(out["render"]))
            self.assertEqual(entries[x]["mentions"][0]["quote"], "Саша говорил об этом.")
            self.assertEqual((entries[x]["proposal"], entries[x]["compatible"]), (FOREMAN, [FOREMAN, FRONTEND]))
            self.assertIn(FRONTEND, out["people"])

    def test_near_names_the_mentions_worth_comparing(self):
        with tempfile.TemporaryDirectory() as tmp:
            occs = [dict(cluster_occurrence("Пров", i, f"2026-05-{i:02d}"), related_people=rel)
                    for i, rel in [(1, []), (2, [])] + [(i, [FRONTEND]) for i in range(3, 9)]]
            b = base_with(tmp, occs, policy=AUTO)
            entry, = self.plan(b)["clusters"]
            self.assertEqual(entry["anchor"], occs[-1]["candidate_id"])  # the freshest mention asks
            near = {n["anchor"] for n in entry["near"]}
            self.assertEqual(len(near), core.NEAR_MAX)
            self.assertTrue(near <= {o["candidate_id"] for o in occs[2:-1]}, near)

    def test_an_item_whose_cluster_grew_is_named_for_a_rewrite(self):
        from tests.test_people_queue_plan import render  # type: ignore
        with tempfile.TemporaryDirectory() as tmp:
            b, (x,) = proposed(tmp)
            self.assertEqual(self.plan(b)["rewrite"], [])
            self.assertEqual(render(b, [x])[0], 0)
            again = self.plan(b)
            self.assertEqual((again["render"], again["rewrite"], again["clusters"]), ([], [], []))
            b.set_buffer(b.buffer() + [dict(b.buffer()[0], quote="Саша опять про стяжку.",
                                            captured_at="2026-09-20T00:00:00Z")])
            grown = self.plan(b)
            self.assertEqual((grown["rewrite"], [e["anchor"] for e in grown["clusters"]]), ([x], [x]))


class LintSkillTests(unittest.TestCase):
    def section(self) -> str:
        text = SKILL.read_text(encoding="utf-8")
        return text[text.index("**C.2 Candidate resolution.**"):text.index("### Scan D")]

    def test_the_scan_calls_every_batch_command_and_in_order(self):
        text = self.section()
        at = [text.index(f"people_core.py {name}") for name in
              ("link-mechanical --lock lint --by lint", "apply-known --lock lint --by lint", "scan-plan --json",
               "judge --lock lint --by lint", "queue-plan --json", "render-queue --lock lint")]
        self.assertEqual(at, sorted(at))

    def test_the_scan_reads_no_whole_state_and_walks_no_clusters(self):
        text = self.section()
        for call in ("people_core.py state", "people_core.py create-eligible", "people_core.py match",
                     "people_core.py attach"):
            self.assertNotIn(call, text)

    def test_every_command_it_names_exists(self):
        parser = core.build_parser()
        known = next(a for a in parser._actions if hasattr(a, "choices") and a.choices).choices
        for name in re.findall(r"people_core\.py ([a-z][a-z-]+)", self.section()):
            self.assertIn(name, known)

    def test_the_scan_names_every_key_of_the_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, _ = proposed(tmp)
            for key in scan(b):
                self.assertIn(f"`{key}`", self.section())


if __name__ == "__main__":
    unittest.main()
