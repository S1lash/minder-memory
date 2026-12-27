"""`people_core.py queue-plan` (SDD §8.1 C.2 п. 6, 6a, §15.4): which clusters
reach the queue, in which order, and how many at a time.

The queue is filled in portions so the first night after the backfill does not
hand the owner hundreds of questions — and so the scan does not have to write
hundreds of texts before it may render anything at all.

Every name is invented; the base is synthetic.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_backfill as bf  # type: ignore
import people_core as core  # type: ignore
import people_lib as pl  # type: ignore
from tests._people_core_fixture import PeopleBase, occurrence  # type: ignore

QUEUE = "_system/state/CLARIFICATIONS.md"
ARCHIVE = "_system/state/CLARIFICATIONS_ARCHIVE.md"
CONFIG = "_system/state/insights-config.yaml"
NOTE = "_records/meetings/20260911-meeting-example-renovation-sync.md"

QUEUE_TEXT = "# Clarifications\n\n## Open Items\n\n"
ARCHIVE_TEXT = "# Clarifications Archive\n\n## Resolved Items\n\n"


def cluster_occurrence(name: str, ordinal: int, date: str, *, surname=None,
                       captured_by="backfill", quote=None, **over) -> dict:
    """One historical occurrence with a note of its own, marked as B3 marks it."""
    display = f"{name} {surname}" if surname else name
    record_id = f"2026-note-{pl.identity_slug(name, max_len=20, fallback=True)}-{ordinal}"
    cid = pl.candidate_id(record_id, date, display, 1)
    text = quote if quote is not None else f"{display} говорил об этом."
    return occurrence(cid, files=(f"_records/meetings/{record_id}.md",), record_id=record_id,
                      record_date=date, name_written=display, name_display=display,
                      surname_display=surname, quote=text,
                      quote_origin="transcript" if text else "none",
                      role_hint=None, org_hint=None, suggested_ids=[], proposed_id=None,
                      proposal_evidence=None, captured_by=captured_by, **over)


def base_with(tmp, occurrences, *, policy: str) -> PeopleBase:
    b = PeopleBase(tmp)
    b.write(QUEUE, QUEUE_TEXT)
    b.write(ARCHIVE, ARCHIVE_TEXT)
    b.write(CONFIG, policy)
    for occ in occurrences:
        cid, rel = occ["candidate_id"], occ["files"][0]
        b.write(rel, f"---\nid: {occ['record_id']}\nlayer: record\nkind: meeting\n"
                     f"created: {occ['record_date']}\npeople_pending:\n  - {cid}\n---\n\n"
                     f"{occ['name_display']}<!--cand:{cid}--> говорил об этом.\n")
    b.set_buffer(occurrences)
    return b


def plan(b) -> dict:
    code, out = b.core("queue-plan", "--json")
    assert code == 0, out
    return out


def texts_for(anchors) -> dict:
    return {a: {"suggested_action": "person-create", "proposal": "создать человека",
                "evidence": ["упомянут в записи"], "competitors": [],
                "context": "кластер из истории"} for a in anchors}


def render(b, anchors, date="2026-09-20", run_id="lint-20260920-001"):
    texts = b.json_file("texts", {"date": date, "run_id": run_id, "items": texts_for(anchors)})
    return b.core("render-queue", "--lock", "lint", "--texts-file", texts)


def tree_digest(root: Path) -> list[tuple[str, int, bytes]]:
    out = []
    for p in sorted(root.rglob("*")):
        if p.is_file() and "_test_inputs" not in p.parts:
            data = p.read_bytes()
            out.append((p.relative_to(root).as_posix(), len(data), data))
    return out


ALL_POLICY = "people:\n  create: auto\n  historical: all\n  queue_open_max: 3\n"
# Room enough that a portion is limited by the name family and nothing else: with
# the small threshold above, «nothing new is planned» can simply mean «the queue
# is full», which is a different rule.
ROOMY_ALL_POLICY = "people:\n  create: auto\n  historical: all\n  queue_open_max: 50\n"
RECURRING_POLICY = "people:\n  create: auto\n  historical: recurring\n  queue_open_max: 50\n"


class PortionTests(unittest.TestCase):
    def occurrences(self, count: int) -> list[dict]:
        return [cluster_occurrence(f"Имя{i}", i, "2026-09-01", surname=f"Фамилин{i}")
                for i in range(count)]

    def test_the_plan_stops_at_the_threshold(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = base_with(tmp, self.occurrences(6), policy=ALL_POLICY)
            out = plan(b)
            self.assertEqual(len(out["render"]), 3)
            self.assertEqual((out["open_items"], out["waiting_families"]), (0, 3))

    def test_rendering_the_portion_fills_the_queue_and_the_next_plan_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = base_with(tmp, self.occurrences(6), policy=ALL_POLICY)
            first = plan(b)["render"]
            code, out = render(b, first)
            self.assertEqual((code, sorted(out["rendered"])), (0, sorted(first)))
            after = plan(b)
            self.assertEqual((after["render"], after["open_items"], after["waiting_families"]), ([], 3, 3))

    def test_a_repeat_run_on_a_full_queue_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = base_with(tmp, self.occurrences(6), policy=ALL_POLICY)
            render(b, plan(b)["render"])
            before = tree_digest(b.root)
            code, out = render(b, [])
            self.assertEqual((code, out["rendered"]), (0, []))
            self.assertEqual(tree_digest(b.root), before)

    def test_a_decided_item_frees_its_place_in_the_same_run(self):
        """The scan plans before it renders, so an item the owner answered must
        stop counting the moment the decision exists — otherwise every answer
        reaches the queue one night late."""
        with tempfile.TemporaryDirectory() as tmp:
            b = base_with(tmp, self.occurrences(6), policy=ALL_POLICY)
            first = plan(b)["render"]
            render(b, first)
            b.core("dismiss", "--lock", "resolve", "--candidate", first[0],
                   "--reason", "one_off", "--by", "resolve")
            after = plan(b)  # the next run plans first: the answered item is gone
            self.assertEqual(len(after["render"]), 1)
            self.assertEqual(after["open_items"], 2)
            code, out = render(b, after["render"])
            self.assertEqual((code, len(out["rendered"]), len(out["archived"])), (0, 1, 1))


class OrderTests(unittest.TestCase):
    def test_more_mentions_first_then_recency_then_surname(self):
        with tempfile.TemporaryDirectory() as tmp:
            two = [cluster_occurrence("Двух", 1, "2026-05-01", surname="Разов"),
                   cluster_occurrence("Двух", 2, "2026-05-02", surname="Разов")]
            fresh = cluster_occurrence("Свеж", 3, "2026-09-01", surname="Новиков")
            old = cluster_occurrence("Стар", 4, "2026-01-01", surname="Давнев")
            bare = cluster_occurrence("Голый", 5, "2026-09-02")
            b = base_with(tmp, two + [fresh, old, bare], policy=ALL_POLICY)
            # the two occurrences of «Двух Разов» are one person: link them
            b.core("link", "--lock", "lint", "--candidate", two[0]["candidate_id"],
                   "--target", two[1]["candidate_id"], "--by", "lint", "--role-conflict", "false")
            order = plan(b)["render"]
            self.assertEqual(order[0], two[0]["candidate_id"])   # two mentions
            self.assertEqual(order[1], fresh["candidate_id"])    # one mention, freshest
            self.assertEqual(order[2], old["candidate_id"])      # one mention, older, has a surname

    def test_junk_markers_go_last_but_are_never_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            normal = cluster_occurrence("Обычн", 1, "2026-01-01", surname="Именев")
            bare = cluster_occurrence("Мама", 2, "2026-09-01")
            no_quote = cluster_occurrence("Безцитат", 3, "2026-09-02", surname="Пустов", quote="")
            # A description written where a name belongs — and thin by THIS mark
            # only: it carries a surname and a quote, so the other two marks say
            # nothing about it.
            wordy = cluster_occurrence("Друг коллега или звонок", 4, "2026-09-03", surname="Иванов")
            b = base_with(tmp, [bare, no_quote, wordy, normal],
                          policy="people:\n  historical: all\n  queue_open_max: 50\n")
            order = plan(b)["render"]
            self.assertEqual(order[0], normal["candidate_id"])
            self.assertEqual(sorted(order[1:]), sorted([bare["candidate_id"],
                                                        no_quote["candidate_id"],
                                                        wordy["candidate_id"]]))

    def test_a_description_where_a_name_belongs_is_thin_on_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = cluster_occurrence("Костя", 1, "2026-09-01", surname="Ветров")
            wordy = cluster_occurrence("Друг коллега или звонок", 2, "2026-09-02", surname="Иванов")
            b = base_with(tmp, [wordy, plain],
                          policy="people:\n  historical: all\n  queue_open_max: 50\n")
            self.assertEqual(plan(b)["render"], [plain["candidate_id"], wordy["candidate_id"]])


class RecurringTests(unittest.TestCase):
    def test_a_one_off_historical_cluster_waits_for_a_second_mention(self):
        with tempfile.TemporaryDirectory() as tmp:
            once = cluster_occurrence("Разов", 1, "2026-05-01", surname="Однажды")
            twice = [cluster_occurrence("Частый", 2, "2026-05-01", surname="Гостев"),
                     cluster_occurrence("Частый", 3, "2026-05-02", surname="Гостев")]
            b = base_with(tmp, [once] + twice, policy=RECURRING_POLICY)
            b.core("link", "--lock", "lint", "--candidate", twice[0]["candidate_id"],
                   "--target", twice[1]["candidate_id"], "--by", "lint", "--role-conflict", "false")
            out = plan(b)
            self.assertEqual(out["render"], [twice[0]["candidate_id"]])
            self.assertEqual(out["held_back_families"], 1)

    def test_a_second_mention_brings_the_held_cluster_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            once = cluster_occurrence("Разов", 1, "2026-05-01", surname="Однажды")
            b = base_with(tmp, [once], policy=RECURRING_POLICY)
            self.assertEqual(plan(b)["render"], [])
            again = cluster_occurrence("Разов", 9, "2026-09-01", surname="Однажды")
            b.set_buffer([once, again])
            b.core("link", "--lock", "lint", "--candidate", once["candidate_id"],
                   "--target", again["candidate_id"], "--by", "lint", "--role-conflict", "false")
            self.assertEqual(plan(b)["render"], [once["candidate_id"]])


class ContractTests(unittest.TestCase):
    def test_queue_plan_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = base_with(tmp, [cluster_occurrence("Тих", 1, "2026-09-01", surname="Читаев")],
                          policy=ALL_POLICY)
            before = tree_digest(b.root)
            plan(b)
            self.assertEqual(tree_digest(b.root), before)

    def test_render_queue_refuses_an_anchor_outside_the_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            occs = [cluster_occurrence(f"Имя{i}", i, "2026-09-01", surname=f"Фамилин{i}")
                    for i in range(4)]
            b = base_with(tmp, occs, policy=ALL_POLICY)
            planned = plan(b)["render"]
            outside = [o["candidate_id"] for o in occs if o["candidate_id"] not in planned]
            before = tree_digest(b.root)
            code, out = render(b, planned + outside[:1])
            self.assertEqual((code, out["error"]), (6, "E_NOT_PLANNED"))
            self.assertEqual(tree_digest(b.root), before)


class StalePlanTests(unittest.TestCase):
    """A plan is made against a state; committing it against another one is how
    a decision lands on facts nobody read. The guard only guards when the
    snapshot is taken BEFORE the planning it protects."""

    def test_a_journal_that_moves_mid_plan_stops_the_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = cluster_occurrence("Пров", 1, "2026-05-01", surname="Селезнёв")
            b_ = cluster_occurrence("Пров", 2, "2026-05-02", surname="Селезнёва")
            base = base_with(tmp, [a, b_], policy=ALL_POLICY)
            real = core.plan_link

            def plan_then_move(root, *args, **kw):
                decisions = real(root, *args, **kw)
                pl.append_jsonl(Path(root) / pl.JOURNAL_REL,
                                {"schema": 1, "decision_id": "dec-20260901T000000Z-deadbeef",
                                 "ts": "2026-09-01T00:00:00Z", "candidate_id": None,
                                 "action": "create", "target": "someone-else-example",
                                 "basis": "owner", "by": "resolve", "policy": None, "reason": None,
                                 "name_full_key": None, "role_conflict": None, "evidence": None,
                                 "edits": [], "reverses": None, "gate": None})
                return decisions

            with mock.patch.object(core, "plan_link", plan_then_move):
                with self.assertRaises(core.CoreError) as caught:
                    core.link_mechanical(base.root, "lint")
            self.assertEqual(caught.exception.code, "E_STATE_CHANGED")


class PatronymicTests(unittest.TestCase):
    """`surname_display` is the surname, and in a full Russian name the second
    token is the patronymic. Two people who share a first name and a patronymic
    are not one person, and the mechanical link writes a decision that says they
    are — the merge this function refuses to make on bare names."""

    def test_the_surname_of_a_three_token_name_is_the_last_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = base_with(tmp, [], policy=ALL_POLICY)
            corpus = bf.load_corpus(base.root)
            made = bf.historical_occurrence(
                corpus, set(), name="Иван Сергеевич Петров", from_slug=False,
                note_id=None, source="example", date="2026-05-01",
                quote="Иван Сергеевич Петров обещал.", quote_origin="transcript",
                key_fallback="example")
            self.assertEqual(made["surname_display"], "Петров")

    def test_one_patronymic_does_not_link_two_people(self):
        with tempfile.TemporaryDirectory() as tmp:
            # A base written before the field meant one thing: the patronymic
            # sits in `surname_display`, and the written name carries the truth.
            a = dict(cluster_occurrence("Иван", 1, "2026-05-01", surname="Сергеевич"),
                     name_display="Иван Сергеевич Петров", name_written="Иван Сергеевич Петров")
            b_ = dict(cluster_occurrence("Иван", 2, "2026-05-02", surname="Сергеевич"),
                      name_display="Иван Сергеевич Козлов", name_written="Иван Сергеевич Козлов")
            base = base_with(tmp, [a, b_], policy=ALL_POLICY)
            code, out = base.core("link-mechanical", "--lock", "lint", "--by", "lint")
            self.assertEqual((code, out["linked"]), (0, 0))


class MechanicalLinkTests(unittest.TestCase):
    """The core links what the spelling settles, and nothing else.

    One first name covers dozens of different people, so a mechanical merge of
    bare names would hand one person's mention to a stranger."""

    def test_two_surnames_one_stem_are_linked(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = cluster_occurrence("Пров", 1, "2026-05-01", surname="Селезнёв")
            b_ = cluster_occurrence("Пров", 2, "2026-05-02", surname="Селезнёва")
            b = base_with(tmp, [a, b_], policy=ALL_POLICY)
            out = b.core("link-mechanical", "--lock", "lint", "--by", "lint")
            self.assertEqual(out[0], 0)
            self.assertEqual(out[1]["linked"], 1)
            state = b.core("state", "--json")[1]
            sizes = sorted(len(c) for c in state["clusters"])
            self.assertEqual(sizes, [2])

    def test_bare_names_are_never_linked(self):
        with tempfile.TemporaryDirectory() as tmp:
            occs = [cluster_occurrence("Саша", i, f"2026-05-0{i}") for i in (1, 2, 3)]
            b = base_with(tmp, occs, policy=ALL_POLICY)
            before = tree_digest(b.root)
            out = b.core("link-mechanical", "--lock", "lint", "--by", "lint")
            self.assertEqual(out[1]["linked"], 0)
            self.assertEqual(tree_digest(b.root), before)

    def test_running_it_again_adds_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = cluster_occurrence("Пров", 1, "2026-05-01", surname="Селезнёв")
            b_ = cluster_occurrence("Пров", 2, "2026-05-02", surname="Селезнёва")
            b = base_with(tmp, [a, b_], policy=ALL_POLICY)
            b.core("link-mechanical", "--lock", "lint", "--by", "lint")
            before = tree_digest(b.root)
            out = b.core("link-mechanical", "--lock", "lint", "--by", "lint")
            self.assertEqual(out[1]["linked"], 0)
            self.assertEqual(tree_digest(b.root), before)


class NameFamilyTests(unittest.TestCase):
    """The threshold and the order count families of a name, not raw clusters —
    before linking every historical mention is a cluster of one, and counting
    those makes both of them random."""

    def family_base(self, tmp, policy=ALL_POLICY):
        many = [cluster_occurrence("Саша", i, f"2026-05-{i:02d}") for i in range(1, 6)]
        two = [cluster_occurrence("Оля", i, f"2026-06-{i:02d}") for i in (1, 2)]
        once = [cluster_occurrence("Пётр", 9, "2026-07-01")]
        return base_with(tmp, many + two + once, policy=policy), many, two, once

    def test_the_order_follows_family_size(self):
        """Five mentions of one name come before two, and two before one —
        whichever mention of the family the plan picks."""
        with tempfile.TemporaryDirectory() as tmp:
            b, many, two, once = self.family_base(tmp)
            order = plan(b)["render"]
            self.assertIn(order[0], [o["candidate_id"] for o in many])
            self.assertIn(order[1], [o["candidate_id"] for o in two])
            self.assertEqual(order[2], once[0]["candidate_id"])

    def test_one_open_item_per_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, many, two, once = self.family_base(tmp, policy=ROOMY_ALL_POLICY)
            first = plan(b)["render"]
            self.assertEqual(len(first), 3)  # Саша, Оля, Пётр — по одному на имя
            render(b, first)
            after = plan(b)
            self.assertEqual(after["render"], [])  # все три имени уже спрошены
            # Not because the queue is full and not because the name ran out of
            # mentions: «Саша» still holds four clusters nobody has asked about.
            state = b.core("state", "--json")[1]
            answered = set(first)
            left = [c for c in state["candidates"]
                    if state["candidates"][c]["state"] == "OPEN" and c not in answered]
            self.assertGreaterEqual(len(left), 4)          # «Саша» still holds clusters
            self.assertLess(after["open_items"], 50)       # and the queue has room for them
            self.assertEqual(after["waiting_families"], 0)  # they wait as one name, not as four

    def test_the_named_cluster_gets_the_question(self):
        """A family holds one question at a time, so it must be the one the owner
        can answer: the mention that carries a surname, and on a tie the one the
        base repeats more often."""
        with tempfile.TemporaryDirectory() as tmp:
            bare = cluster_occurrence("Костя", 1, "2026-09-02")
            named = cluster_occurrence("Костя", 2, "2026-09-01", surname="Ветров")
            b = base_with(tmp, [bare, named], policy=ALL_POLICY)
            out = plan(b)
            self.assertEqual(out["render"], [named["candidate_id"]])

    def test_recurring_counts_the_family(self):
        with tempfile.TemporaryDirectory() as tmp:
            b, many, two, once = self.family_base(tmp, policy=RECURRING_POLICY)
            out = plan(b)
            self.assertEqual(len(out["render"]), 2)           # Саша и Оля
            self.assertEqual(out["held_back_families"], 1)    # Пётр — один раз
            self.assertEqual(out["waiting_families"], 0)


if __name__ == "__main__":
    unittest.main()
