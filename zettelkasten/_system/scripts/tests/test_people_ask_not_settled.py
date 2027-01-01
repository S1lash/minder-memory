"""What no machine may settle: a mention whose name and a registry person's are two
full names of different people («Александра Прорабова», «Александр Прорабов»), and a
short name two registry people share.

Every automatic path is driven here through its own command or public function; each
refusal stands beside the same path accepting an unusual but plain name. The shipped
name table is in force, as it is for the callers. Every name is invented.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE, NOTE_ID, OWNER, REG, X,
    PeopleBase, decision, legacy_creates, note_text, occurrence,
)
from tests.test_people_queue_plan import (  # type: ignore
    ALL_POLICY, CONFIG, QUEUE, base_with, cluster_occurrence, plan, tree_digest)
from tests.test_people_scan_plan import AUTO, judge, scan  # type: ignore
import people_backfill as pb  # type: ignore
import people_core as core  # type: ignore
import people_lib as pl  # type: ignore

Z = "cand-20260801-9a8b7c6d-shurik-1"


def mention(name: str, cid: str = X, **over) -> dict:
    tokens = name.split()
    over.setdefault("proposed_id", None)
    over.setdefault("proposal_evidence", None)
    over.setdefault("suggested_ids", [])
    return occurrence(cid, name_written=name, name_display=name,
                      surname_display=tokens[-1] if len(tokens) > 1 else None,
                      quote=f"{name} обещал закончить стяжку.", **over)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name

    def base(self, name: str, foreman="Саша Прорабов", frontend="Саша Фронтендов", owner="Ivan Owner",
             people=(OWNER,), aliases=(), of=FRONTEND, **over) -> PeopleBase:
        """One open mention of `name`; `aliases` are the ones of `of`."""
        b = PeopleBase(self.tmp)
        b.write(REG, b.read(REG).replace("Саша Прорабов", foreman).replace("Саша Фронтендов", frontend)
                .replace("Ivan Owner", owner))
        if aliases:
            rel = f"3_resources/people/{of}.md"
            b.write(rel, b.read(rel).replace(
                "aliases: []", "aliases:\n" + "\n".join(f"  - {a}" for a in aliases)))
        b.write(NOTE, note_text(f"{name}<!--cand:{X}--> обещал закончить стяжку.\n", people=people))
        b.set_buffer([mention(name, **over)])
        return b


class BackfillTests(Base):
    def decide(self, *args, **kw):
        b = self.base(*args, captured_by="backfill", **kw)
        return pb.b2_decision(b.root, core.load_state(b.root), X)

    def test_a_question_is_not_attached(self):
        self.assertIsNone(self.decide("Александра Прорабова", foreman="Александр Прорабов"))

    def test_a_question_does_not_fall_to_the_people_of_the_record(self):
        """The fallback takes the one person of the record with a near surname —
        here the very person the question is about."""
        self.assertIsNone(self.decide("Александра Прорабова", foreman="Александр Прорабов",
                                      people=(OWNER, FOREMAN)))

    def test_a_short_name_is_attached(self):
        self.assertEqual(self.decide("Сашка Прорабов", foreman="Александр Прорабов"), ("attach", FOREMAN))

    def test_a_near_surname_in_the_record_is_attached(self):
        self.assertEqual(self.decide("Саша Прорапов", foreman="Александр Прорабов", people=(OWNER, FOREMAN)),
                         ("attach", FOREMAN))

    def test_a_shared_short_name_reaches_the_one_person_it_may_be(self):
        self.assertEqual(self.decide("Слава Прорабов", foreman="Станислав Прорабов"), ("attach", FOREMAN))

    def test_a_shared_short_name_of_two_people_is_nobodys(self):
        self.assertIsNone(self.decide("Слава Прорабов", foreman="Станислав Прорабов",
                                      frontend="Вячеслав Прорабов", people=(OWNER, FRONTEND)))

    def test_a_bare_shared_name_is_proposed_only_when_the_record_holds_one(self):
        both = dict(foreman="Станислав Прорабов", frontend="Вячеслав Фронтендов")
        with self.subTest("two"):
            self.assertIsNone(self.decide("Слава", people=(OWNER, FOREMAN, FRONTEND), **both))
        with self.subTest("one"):
            self.assertEqual(self.decide("Слава", people=(OWNER, FOREMAN), **both), ("propose", FOREMAN))

    def test_the_other_full_name_of_the_owner_is_not_the_owner(self):
        self.assertIsNone(self.decide("Евгения Хозяева", owner="Евгений Хозяев"))

    def test_a_short_name_of_the_owner_is(self):
        self.assertEqual(self.decide("Женя Хозяев", owner="Евгений Хозяев"), ("owner", ""))


class OwnerTests(Base):
    PEOPLE = [pl.PersonRecord(OWNER, "Евгений Хозяев", owner=True),
              pl.PersonRecord(FOREMAN, "Саша Прорабов")]

    def test_names_owner(self):
        for first, surname, expected in (("Евгения", "Хозяева", False), ("Женька", "Хозяев", True),
                                         ("Евгений", "Хозяева", True), ("Саша", "Прорабов", False),
                                         ("Евгений", None, False)):
            with self.subTest(first=first, surname=surname):
                self.assertIs(core.names_owner(self.PEOPLE, first, surname), expected)

    def test_a_relative_of_the_owner_is_captured_as_a_mention(self):
        b = self.base("Евгения Хозяева", owner="Евгений Хозяев")
        obj = mention("Евгения Хозяева")
        b.set_buffer([])
        code, out = b.core("append-occurrence", "--lock", "process", "--json-file", b.json_file("occ", obj))
        self.assertEqual((code, out), (0, {"candidate_id": X}))

    def test_the_owner_by_a_short_name_is_refused(self):
        b = self.base("Женька Хозяев", owner="Евгений Хозяев")
        b.set_buffer([])
        code, out = b.core("append-occurrence", "--lock", "process", "--json-file",
                           b.json_file("occ", mention("Женька Хозяев")))
        self.assertEqual((code, out["error"]), (6, "E_OWNER"))


class ApplyKnownTests(Base):
    def apply(self, b) -> list[dict]:
        before = len(b.journal())
        code, out = b.core("apply-known", "--lock", "lint", "--by", "lint")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})
        return b.journal()[before:]

    def test_a_question_is_not_settled_by_somebody_elses_alias(self):
        b = self.base("Александра Прорабова", foreman="Александр Прорабов", frontend="Прохор Фронтендов",
                      aliases=("Александра Прорабова",))
        before = b.snapshot()
        self.assertEqual(self.apply(b), [])
        self.assertEqual(b.snapshot(), before)

    def test_the_owners_answer_about_this_very_spelling_is_repeated(self):
        b = self.base("Александра Прорабова", foreman="Александр Прорабов", aliases=("Александра Прорабова",),
                      of=FOREMAN)
        self.assertEqual([(d["action"], d["target"], d["basis"]) for d in self.apply(b)],
                         [("attach", FOREMAN, "alias")])

    def test_an_alias_of_another_spelling_leaves_the_question(self):
        b = self.base("Александра Прорабова", foreman="Александр Прорабов", aliases=("Саша Прорабова",), of=FOREMAN)
        self.assertEqual(self.apply(b), [])

    def test_the_same_alias_settles_a_name_nobody_else_has(self):
        b = self.base("Александра Прорабова", foreman="Вадим Прорабов", frontend="Прохор Фронтендов",
                      aliases=("Александра Прорабова",))
        [d] = self.apply(b)
        self.assertEqual((d["action"], d["target"], d["basis"], d["policy"]), ("attach", FRONTEND, "alias", "auto"))

    def test_an_alias_is_compared_as_a_name(self):
        """Learned as «Саша Бригадиров», written «Сашка Бригадиров»: one name — of a
        person who may be called so."""
        b = self.base("Сашка Бригадиров", frontend="Александр Фронтендов", aliases=("Саша Бригадиров",))
        self.assertEqual([(d["action"], d["target"]) for d in self.apply(b)], [("attach", FRONTEND)])

    def test_a_near_alias_of_somebody_of_another_name_attaches_nothing(self):
        for written, frontend, alias in (("Сашка Бригадиров", "Прохор Фронтендов", "Саша Бригадиров"),
                                         ("Александра Бригадирова", "Александр Фронтендов", "Саша Бригадирова")):
            with self.subTest(written=written), tempfile.TemporaryDirectory() as self.tmp:
                b = self.base(written, foreman="Вадим Прорабов", frontend=frontend, aliases=(alias,))
                before = b.snapshot()
                self.assertEqual(self.apply(b), [])
                self.assertEqual(b.snapshot(), before)

    def test_an_alias_gives_way_to_the_person_of_that_name(self):
        b = self.base("Саша Прорабов", frontend="Прохор Фронтендов", aliases=("Саша Прорабов",))
        self.assertNotIn(FRONTEND, [d["target"] for d in self.apply(b)])

    def test_a_mention_flagged_as_a_namesake_waits_for_the_owner(self):
        flags = dict.fromkeys(pl.FLAG_NAMES, False)
        b = self.base("Саша Бригадиров", frontend="Прохор Фронтендов", aliases=("Саша Бригадиров",),
                      flags=dict(flags, namesake_suspect=True))
        self.assertEqual(self.apply(b), [])

    def test_another_flag_holds_nothing_up(self):
        flags = dict.fromkeys(pl.FLAG_NAMES, False)
        b = self.base("Саша Бригадиров", frontend="Прохор Фронтендов", aliases=("Саша Бригадиров",),
                      flags=dict(flags, external_party=True))
        self.assertEqual([d["target"] for d in self.apply(b)], [FRONTEND])

    def test_history_with_one_exact_person_stays_open(self):
        """Recognition of history is not run again by itself."""
        b = self.base("Сашка Прорабов", foreman="Александр Прорабов", captured_by="backfill")
        self.assertEqual(self.apply(b), [])

    # A repeated dismissal --------------------------------------------------
    def dismissed_before(self, b, key: str) -> None:
        b.set_buffer(b.buffer() + [mention("Шурик Бригадиров", Z, files=[], record_id=None,
                                           record_date="2026-08-01", captured_at="2026-08-01T10:00:00Z")])
        b.set_journal(legacy_creates() + [decision("dismiss", cid=Z, reason="not_person", name_full_key=key)])

    def test_a_dismissal_under_an_old_key_is_repeated(self):
        """«Шурик» was a name of its own when the owner answered; now it is a form of
        «Александр»."""
        b = self.base("Шурик Бригадиров")
        self.dismissed_before(b, "shurik|brigadir")
        self.assertEqual([(d["action"], d["basis"], d["reason"]) for d in self.apply(b)],
                         [("dismiss", "repeat", "not_person")])

    def test_an_old_key_of_another_name_dismisses_nothing(self):
        b = self.base("Прохор Бригадиров")
        self.dismissed_before(b, "shurik|brigadir")
        self.assertEqual(self.apply(b), [])

    def test_a_question_is_not_settled_by_a_repeated_dismissal(self):
        b = self.base("Александра Прорабова", foreman="Александр Прорабов")
        self.dismissed_before(b, "aleksandr|prorab")
        self.assertEqual(self.apply(b), [])


class RegistryWideQuestionTests(Base):
    """The question is asked of the whole registry: a name that fits the proposed
    person is still the owner's to settle while somebody else's full name asks."""
    ASKED = dict(foreman="Александр Прорабов", frontend="Александра Прорабова")

    def ready(self, name: str, person: str = FRONTEND, **kw) -> PeopleBase:
        """The policy lets M1 attach, and M1 has said `person`."""
        b = self.base(name, **kw)
        b.write(CONFIG, AUTO)
        b.set_journal(legacy_creates() + [decision(
            "propose", target=person, basis="context", by="process", policy="auto", evidence="Речь о стяжке.")])
        self.assertEqual(b.check(), {})
        return b

    def attach(self, b, person: str, basis: str, lock: str = "lint") -> tuple[int, dict]:
        return b.core("attach", "--lock", lock, "--candidate", X, "--person", person, "--basis", basis, "--by", lock)

    def by_apply_known(self, b, person: str) -> str | None:
        code, out = b.core("apply-known", "--lock", "lint", "--by", "lint")
        self.assertEqual(code, 0, out)
        return core.load_state(b.root).candidate_state(X).pid

    def by_judge(self, b, person: str) -> str | None:
        code, out = judge(b, (X, person, "same"))
        self.assertEqual(code, 0, out)
        [result] = out["results"]
        attached = core.load_state(b.root).candidate_state(X).pid
        self.assertEqual(result["outcome"], "attached" if attached else "proposed", result)
        return attached

    def by_context(self, b, person: str) -> str | None:
        code, out = self.attach(b, person, "context")
        if code:
            self.assertEqual((code, out["error"]), (6, "E_NAME_QUESTION"))
        return core.load_state(b.root).candidate_state(X).pid

    def each_path(self, expected: str | None, name: str, person: str = FRONTEND, **kw) -> None:
        for path in (self.by_apply_known, self.by_judge, self.by_context):
            with self.subTest(path=path.__name__), tempfile.TemporaryDirectory() as self.tmp:
                b = self.ready(name, person, **kw)
                note = b.read(NOTE)
                self.assertEqual(path(b, person), expected)
                self.assertEqual(b.read(NOTE) == note, expected is None)
                self.assertEqual(b.check(), {})

    def test_somebody_elses_full_name_keeps_the_mention_open(self):
        self.each_path(None, "Александра Прорабова", **self.ASKED)

    def test_so_does_somebody_elses_alias(self):
        self.each_path(None, "Александра Прорабова", FOREMAN, foreman="Александра Прорабова",
                       frontend="Прохор Фронтендов", aliases=("Александр Прорабов",))

    def test_a_short_name_both_may_have_is_left_to_the_judgment(self):
        """The surname shows no sex: either may be meant."""
        self.each_path(FRONTEND, "Сашка Коваленко", foreman="Александр Коваленко", frontend="Александра Коваленко")

    def test_a_short_name_with_a_surname_of_the_other_sex_is_not(self):
        self.each_path(None, "Сашка Прорабова", **self.ASKED)

    def test_a_first_name_alone_is_left_to_the_judgment(self):
        self.each_path(FRONTEND, "Александра", **self.ASKED)

    def test_a_namesake_of_another_surname_asks_nothing(self):
        self.each_path(FRONTEND, "Александра Прорабова", foreman="Александр Кровельщиков",
                       frontend="Александра Прорабова")

    def test_the_owners_learned_answer_passes(self):
        self.each_path(FOREMAN, "Александра Прорабова", FOREMAN, foreman="Александр Прорабов",
                       aliases=("Александра Прорабова",), of=FOREMAN)

    def test_an_attach_by_alias_is_a_machines_too(self):
        b = self.base("Александра Прорабова", foreman="Александр Прорабов", frontend="Прохор Фронтендов",
                      aliases=("Александра Прорабова",))
        before = b.snapshot()
        self.assertEqual(self.attach(b, FRONTEND, "alias")[0], 6)
        self.assertEqual(b.snapshot(), before)

    def test_an_alias_nobody_questions_attaches(self):
        b = self.base("Александра Прорабова", foreman="Вадим Прорабов", frontend="Прохор Фронтендов",
                      aliases=("Александра Прорабова",))
        code, out = self.attach(b, FRONTEND, "alias")
        self.assertEqual(code, 0, out)

    def test_the_owner_attaches_to_either(self):
        for person in (FOREMAN, FRONTEND):
            with self.subTest(person=person), tempfile.TemporaryDirectory() as self.tmp:
                b = self.base("Александра Прорабова", **self.ASKED)
                code, out = self.attach(b, person, "owner", "resolve")
                self.assertEqual(code, 0, out)
                self.assertEqual(b.check(), {})


class CreateBesideAnAliasTests(Base):
    """The rule creates nobody out of a name that is a question about somebody known
    by a learned alias."""
    NEW = "aleksandra-primerova"

    def ready(self, *aliases: str) -> PeopleBase:
        b = self.base("Александра Примерова", frontend="Прохор Фронтендов", aliases=aliases,
                      role_hint="штукатур", org_hint="Ремстрой")
        b.write(CONFIG, AUTO)
        return b

    def create(self, b, basis: str, lock: str) -> tuple[int, dict]:
        return b.core("create", "--lock", lock, "--id", self.NEW, "--name", "Александра Примерова",
                      "--origin", "personal", "--is-sensitive", "false", "--basis", basis, "--by", lock,
                      "--context-file", b.text_file("context", "Штукатурит."), "--candidate", X)

    def offered(self, b) -> tuple[bool, list]:
        code, out = b.core("create-eligible", "--anchor", X)
        self.assertEqual(code, 0, out)
        self.assertEqual(out["eligible"], not out["failed_rules"])
        return out["eligible"], [entry["anchor"] for entry in scan(b)["create"]]

    def test_an_alias_that_asks_stops_the_rule(self):
        b = self.ready("Александр Примеров")
        with self.subTest("planned"):
            self.assertEqual(self.offered(b), (False, []))
        with self.subTest("executed"):
            before = b.snapshot()
            code, out = self.create(b, "rule", "lint")
            self.assertEqual((code, out.get("error")), (6, "E_NOT_ELIGIBLE"))
            self.assertEqual(b.snapshot(), before)

    def test_an_alias_of_another_name_does_not(self):
        """The other full name with another surname is no question."""
        b = self.ready("Вадим Другов", "Александр Кровельщиков")
        self.assertEqual(self.offered(b), (True, [X]))
        code, out = self.create(b, "rule", "lint")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})

    def test_the_owner_creates_the_person(self):
        b = self.ready("Александр Примеров")
        code, out = self.create(b, "owner", "resolve")
        self.assertEqual(code, 0, out)
        self.assertEqual(b.check(), {})


class UnreadableProfileTests(Base):
    """A profile holds the aliases: one that exists and cannot be read is not a
    person without aliases."""
    RIVAL = f"3_resources/people/{FOREMAN}.md"

    def ready(self, rival: bytes | None) -> PeopleBase:
        """The alias of FRONTEND is the name; what FOREMAN's profile says decides whether it is theirs alone."""
        b = self.base("Александра Прорабова", foreman="Прохор Прорабов", frontend="Вадим Фронтендов",
                      aliases=("Александра Прорабова",))
        path = b.root / self.RIVAL
        path.unlink()
        if rival is not None:
            path.write_bytes(rival)
        return b

    COMMANDS = (("recognize", "--name-display", "Александра", "--surname", "Прорабова", "--json"),
                ("apply-known", "--lock", "lint", "--by", "lint"))

    def test_an_unreadable_profile_stops_recognition(self):
        broken = f"---\nid: {FOREMAN}\naliases:\n  - Александра Прорабова\n---\n".encode("cp1251")
        for command in self.COMMANDS:
            with self.subTest(command=command[0]), tempfile.TemporaryDirectory() as self.tmp:
                b = self.ready(broken)
                before = b.snapshot()
                proc = b.run(*command)
                self.assertNotEqual(proc.returncode, 0, proc.stdout)
                self.assertNotIn('"exact"', proc.stdout)
                self.assertEqual(b.snapshot(), before)

    def test_a_missing_or_bare_one_does_not(self):
        bare = {"missing": None, "empty": b"", "no frontmatter": "Просто текст.\n".encode("utf-8"),
                "no aliases": f"---\nid: {FOREMAN}\n---\n".encode("utf-8")}
        for label, rival in bare.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as self.tmp:
                b = self.ready(rival)
                code, out = b.core(*self.COMMANDS[0])
                self.assertEqual((code, out["exact"]), (0, [FRONTEND]))
                self.assertEqual(b.core(*self.COMMANDS[1])[0], 0)
                self.assertEqual(core.load_state(b.root).candidate_state(X).pid, FRONTEND)


class MechanicalLinkTests(Base):
    def clusters(self, *names: str) -> list[list[str]]:
        occs = [cluster_occurrence(n.split()[0], i, f"2026-05-{i:02d}", surname=n.split()[1])
                for i, n in enumerate(names, 1)]
        written = {o["candidate_id"]: o["name_display"] for o in occs}
        b = base_with(self.tmp, occs, policy=ALL_POLICY)
        code, out = b.core("link-mechanical", "--lock", "lint", "--by", "lint")
        self.assertEqual(code, 0, out)
        return sorted(sorted(written[c] for c in cluster) for cluster in b.core("state", "--json")[1]["clusters"])

    def test_two_different_full_names_are_not_linked(self):
        self.assertEqual(self.clusters("Александр Кровельщиков", "Александра Кровельщикова"),
                         [["Александр Кровельщиков"], ["Александра Кровельщикова"]])

    def test_a_short_name_is_no_bridge_between_them(self):
        """Every pair of the cluster is compared, whichever order they come in."""
        trio = ("Саша Кровельщиков", "Александр Кровельщиков", "Александра Кровельщикова")
        for order in ((0, 1, 2), (1, 0, 2), (2, 0, 1)):
            with self.subTest(order=order), tempfile.TemporaryDirectory() as self.tmp:
                for cluster in self.clusters(*(trio[i] for i in order)):
                    self.assertFalse({trio[1], trio[2]} <= set(cluster), cluster)

    def test_a_short_and_a_full_name_are_linked(self):
        self.assertEqual(self.clusters("Сашка Кровельщикова", "Александра Кровельщикова"),
                         [["Александра Кровельщикова", "Сашка Кровельщикова"]])

    def test_two_spellings_of_one_full_name_are_linked(self):
        self.assertEqual(self.clusters("Alexander Кровельщиков", "Александр Кровельщиков"),
                         [["Alexander Кровельщиков", "Александр Кровельщиков"]])


class CreateRuleTests(unittest.TestCase):
    def rule(self, names, registry=(), removed=()):
        occs = [mention(n, f"cand-2026091{i}-1a2b3c4d-x-1", org_hint="example-org") for i, n in enumerate(names)]
        return pl.create_eligible(occs, [], [pl.PersonRecord(f"p{i}", n) for i, n in enumerate(registry)],
                                  list(removed))["failed_rules"]

    def test_r7_a_cluster_of_two_different_full_names(self):
        self.assertEqual(self.rule(["Александр Кровельщиков", "Александра Кровельщикова"]), ["R7"])
        self.assertEqual(self.rule(["Саша Кровельщиков", "Александра Кровельщикова", "Александр Кровельщиков"]), ["R7"])

    def test_r7_accepts_a_short_name_beside_a_full_one(self):
        self.assertEqual(self.rule(["Саша Кровельщикова", "Александра Кровельщикова"]), [])

    def test_r4_reads_every_key_of_a_shared_name(self):
        self.assertEqual(self.rule(["Слава Кравцун"], registry=["Станислав Кравцуг"]), ["R4"])
        self.assertEqual(self.rule(["Станислав Кравцун"], registry=["Слава Кравцуг"]), ["R4"])

    def test_r4_lets_another_first_name_pass(self):
        self.assertEqual(self.rule(["Станислав Кравцун"], registry=["Вячеслав Кравцуг"]), [])

    def test_r5_a_forgotten_person_returns_under_a_shared_name(self):
        for old in ("stanislav-kravtsun-foreman", "stanislav-petrovich-kravtsun"):
            with self.subTest(old=old):
                self.assertEqual(self.rule(["Слава Кравцун"], removed=[old]), ["R5"])

    def test_r5_lets_another_forgotten_name_pass(self):
        self.assertEqual(self.rule(["Слава Кравцун"], removed=["vadim-kravtsun-foreman"]), [])


class RoundPlanTests(Base):
    def test_every_open_item_of_a_name_is_kept(self):
        occs = [cluster_occurrence("Саша", 1, "2026-05-01", surname="Плиткин"),
                cluster_occurrence("Саша", 2, "2026-05-02", surname="Кровельщиков"),
                cluster_occurrence("Оля", 3, "2026-05-03", surname="Плиткина")]
        subjects = [o["candidate_id"] for o in occs]
        b = base_with(self.tmp, occs, policy=ALL_POLICY)
        b.write(QUEUE, "# Clarifications\n\n## Open Items\n\n## lint 2026-09-15 run-1 (3 items — 3 person-cluster)\n\n"
                + "".join(f"### 2026-09-15 — person-cluster: «x»\n\n**Type:** person-cluster\n**Subject:** {s}\n"
                          "**Applied:** no\n\n---\n\n" for s in subjects))
        with tempfile.TemporaryDirectory() as out:
            code, result = b.core("round-plan", "--size", "5", "--out", out)
            self.assertEqual(code, 0, result)
            entries = {n["name"]: n for n in result["names"]}
            # One item stays the string it was; several are all listed beside the first.
            self.assertIn(entries["Саша"]["item"], subjects[:2])
            self.assertEqual(sorted(entries["Саша"]["items"]), sorted(subjects[:2]))
            self.assertEqual(entries["Саша"]["items"][0], entries["Саша"]["item"])
            self.assertEqual(entries["Оля"]["item"], subjects[2])
            self.assertNotIn("items", entries["Оля"])
            written = (Path(out) / entries["Саша"]["file"]).read_text(encoding="utf-8")
            self.assertEqual(json.loads(written)["items"], entries["Саша"]["items"])


class QueuePlanTests(Base):
    def test_a_shared_name_is_offered_everybody_it_may_be(self):
        b = base_with(self.tmp, [cluster_occurrence("Слава", 1, "2026-05-01")], policy=ALL_POLICY)
        b.write(REG, b.read(REG).replace("Саша Прорабов", "Станислав Прорабов")
                .replace("Саша Фронтендов", "Вадим Фронтендов"))
        before = tree_digest(b.root)
        [entry] = plan(b)["clusters"]
        self.assertEqual(entry["compatible"], [FOREMAN])
        self.assertEqual(tree_digest(b.root), before)


if __name__ == "__main__":
    unittest.main()
