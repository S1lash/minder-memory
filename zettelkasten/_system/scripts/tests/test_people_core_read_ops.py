"""Core operations outside tests 7–15 (SDD §7.1, §7.2, §9.2, §9.9; D53):
`index`, `recognize`, `candidate-id`, `state`, `link`/`unlink`, `propose`,
`create-eligible`, `check` as commands. Every name is invented."""

from __future__ import annotations

import json
import tempfile
import unittest

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE, NOTE_ID, OWNER, X, Y,
    PeopleBase, note_text, occurrence,
)
import people_lib as pl  # type: ignore

BOTH_NOTE = "_records/meetings/20260905-meeting-example-both.md"


def two_candidates(b):
    b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(X, Y)))
    b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z", proposed_id=None,
                                           proposal_evidence=None)])


def run_json(b, *args):
    proc = b.run(*args)
    out = proc.stdout.strip()
    return proc.returncode, (json.loads(out) if out else {}), proc.stderr


class IndexTests(unittest.TestCase):
    def test_index_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(BOTH_NOTE, "---\nid: 20260905-meeting-example-both\nlayer: record\norigin: work\n"
                               f"created: 2026-09-05\npeople:\n  - {FOREMAN}\n  - {FRONTEND}\n"
                               "projects:\n  - renovation-project-example\n---\n\nx\n")
            path = f"3_resources/people/{FOREMAN}.md"
            b.write(path, b.read(path).replace("aliases: []", "aliases:\n  - Саша Бригадиров"))
            out_path = str(b.root / "_test_inputs" / "index.json")
            code, res = b.core("index", "--json", "--out", out_path)
            self.assertEqual((code, res), (0, {"out": out_path, "people": 2}))
            index = json.loads((b.root / "_test_inputs" / "index.json").read_text(encoding="utf-8"))
            people = {p["id"]: p for p in index["people"]}
            self.assertEqual(set(people), {FOREMAN, FRONTEND})
            self.assertEqual(people[FOREMAN], {
                "id": FOREMAN, "name": "Саша Прорабов",
                "first_key": pl.first_key("Саша"), "surname_stem": pl.surname_stem("Прорабов"),
                "aliases": [{"name": "Саша Бригадиров",
                             "key": f"{pl.first_key('Саша')}|{pl.surname_stem('Бригадиров')}"}],
                "role": "foreman", "org": "renovation-example",
                "domain_counts": {"work": 1, "personal": 0},
                "circle": {FRONTEND: 1},
                "projects": {"renovation-project-example": 1},
                "profile_path": path,
            })
            self.assertEqual(index["dismissed_keys"], [])

    def test_dismissed_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Саша Бригадиров", surname_display="Бригадиров",
                                     quote="Саша Бригадиров обещал.")])
            b.write(NOTE, note_text(f"Саша Бригадиров<!--cand:{X}--> обещал.\n"))
            b.core("dismiss", "--lock", "resolve", "--candidate", X, "--reason", "not_person", "--by", "resolve")
            out_path = str(b.root / "_test_inputs" / "index.json")
            b.core("index", "--json", "--out", out_path)
            index = json.loads((b.root / "_test_inputs" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["dismissed_keys"],
                             [f"{pl.first_key('Саша')}|{pl.surname_stem('Бригадиров')}"])

    def test_out_is_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            proc = b.run("index", "--json")
            self.assertEqual(proc.returncode, 2)
            self.assertIn("--out", proc.stderr)


class RecognizeCandidateIdTests(unittest.TestCase):
    def test_recognize_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(b.core("recognize", "--name-display", "Саша", "--surname", "Прорабов", "--json"),
                             (0, {"exact": [FOREMAN], "compatible": [FOREMAN, FRONTEND],
                                  "dismissed_repeat": False, "ask": []}))
            self.assertEqual(b.core("recognize", "--name-display", "Саша", "--json")[1]["exact"], [])
            self.assertEqual(b.core("recognize", "--name-display", "Ivan", "--surname", "Owner", "--json"),
                             (0, {"exact": [], "compatible": [], "dismissed_repeat": False, "ask": []}))

    def test_candidate_id_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(b.core("candidate-id", "--record-id", NOTE_ID, "--created", "2026-09-11",
                                    "--name-display", "Саша", "--ordinal", "2"),
                             (0, {"candidate_id": pl.candidate_id(NOTE_ID, "2026-09-11", "Саша", 2)}))
            code, out = b.core("candidate-id", "--record-id", NOTE_ID, "--created", "11.09.2026",
                               "--name-display", "Саша", "--ordinal", "1")
            self.assertEqual((code, out["error"]), (6, "E_SCHEMA"))


class StateTests(unittest.TestCase):
    def test_state_shape_and_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = b.core("state", "--json")
            self.assertEqual(code, 0)
            self.assertEqual(out["candidates"][X], {"state": "OPEN", "pid": None, "reason": None,
                                                    "anchor": X, "cluster": [X], "proposal": FOREMAN})
            self.assertEqual(out["clusters"], [[X]])
            self.assertEqual(out["stats"], {"proposals": 1, "owner_decided": 0, "matched": 0})
            b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                   "--basis", "owner", "--by", "resolve")
            out = b.core("state", "--json")[1]
            self.assertEqual((out["candidates"][X]["state"], out["candidates"][X]["pid"]), ("ATTACHED", FOREMAN))
            self.assertEqual(out["stats"], {"proposals": 1, "owner_decided": 1, "matched": 1})

    def test_state_for_one_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            two_candidates(b)
            out = b.core("state", "--candidate", Y, "--json")[1]
            self.assertEqual(list(out["candidates"]), [Y])


class LinkProposeTests(unittest.TestCase):
    def test_link_and_unlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            two_candidates(b)
            code, out = b.core("link", "--lock", "lint", "--candidate", X, "--target", Y, "--by", "lint",
                               "--role-conflict", "false", "--evidence", "та же стяжка")
            self.assertEqual(code, 0, out)
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["target"], d["basis"], d["by"], d["policy"], d["role_conflict"],
                              d["evidence"], d["edits"]),
                             ("link", Y, "context", "lint", "auto", False, "та же стяжка", []))
            self.assertEqual(b.core("state", "--json")[1]["clusters"], [[X, Y]])
            code, out = b.core("unlink", "--lock", "lint", "--candidate", X, "--target", Y, "--by", "lint",
                               "--role-conflict", "false")
            self.assertEqual(code, 0, out)
            self.assertEqual(b.journal()[-1]["reverses"], d["decision_id"])
            self.assertEqual(b.core("state", "--json")[1]["clusters"], [[X], [Y]])

    def test_unlink_without_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            two_candidates(b)
            code, out = b.core("unlink", "--lock", "lint", "--candidate", X, "--target", Y, "--by", "lint",
                               "--role-conflict", "false")
            self.assertEqual((code, out["error"]), (6, "E_NO_LINK"))

    def test_link_needs_both_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            two_candidates(b)
            b.core("dismiss", "--lock", "resolve", "--candidate", Y, "--reason", "one_off", "--by", "resolve")
            code, out = b.core("link", "--lock", "lint", "--candidate", X, "--target", Y, "--by", "lint",
                               "--role-conflict", "false")
            self.assertEqual((code, out["error"]), (6, "E_NOT_OPEN"))

    def test_owner_split_links_are_owner_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            two_candidates(b)
            b.core("link", "--lock", "resolve", "--candidate", X, "--target", Y, "--by", "resolve",
                   "--role-conflict", "false")
            d = b.journal()[-1]
            self.assertEqual((d["basis"], d["policy"]), ("owner", None))

    def test_propose(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = b.core("propose", "--lock", "lint", "--candidate", X, "--person", FRONTEND,
                               "--basis", "context", "--by", "lint", "--evidence", "фронтенд")
            self.assertEqual(code, 0, out)
            self.assertEqual(b.core("state", "--json")[1]["candidates"][X]["proposal"], FRONTEND)
            code, out = b.core("propose", "--lock", "lint", "--candidate", X, "--person", OWNER,
                               "--basis", "context", "--by", "lint", "--evidence", "e")
            self.assertEqual((code, out["error"]), (6, "E_PERSON_NOT_LIVE"))

    def test_propose_again_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            args = ("propose", "--lock", "lint", "--candidate", X, "--person", FRONTEND,
                    "--basis", "context", "--by", "lint", "--evidence", "фронтенд")
            self.assertEqual(b.core(*args)[0], 0)
            before = b.snapshot()
            self.assertEqual(b.core(*args), (0, {"noop": True}))
            self.assertEqual(b.snapshot(), before)

    def test_journal_only_operations_leave_the_registry_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            two_candidates(b)
            b.write("3_resources/people/PEOPLE.md", b.read("3_resources/people/PEOPLE.md").replace(
                f"[[{FOREMAN}]] | 1 | 2026-08-15 |", f"[[{FOREMAN}]] | 7 | 2026-08-15 |"))
            registry = b.read("3_resources/people/PEOPLE.md")
            self.assertEqual(b.core("propose", "--lock", "lint", "--candidate", X, "--person", FRONTEND,
                                    "--basis", "context", "--by", "lint", "--evidence", "e")[0], 0)
            self.assertEqual(b.core("link", "--lock", "lint", "--candidate", X, "--target", Y, "--by", "lint",
                                    "--role-conflict", "false", "--evidence", "e")[0], 0)
            self.assertEqual(b.read("3_resources/people/PEOPLE.md"), registry)

    def test_propose_refuses_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(exclude_ids=[FRONTEND])])
            code, out = b.core("propose", "--lock", "lint", "--candidate", X, "--person", FRONTEND,
                               "--basis", "context", "--by", "lint", "--evidence", "e")
            self.assertEqual((code, out["error"]), (6, "E_EXCLUDED"))


class CreateEligibleAndCheckCliTests(unittest.TestCase):
    def test_create_eligible_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = b.core("create-eligible", "--anchor", X)
            self.assertEqual(code, 0)
            self.assertFalse(out["eligible"])
            self.assertIn("R1", out["failed_rules"])
            b.set_buffer([occurrence(name_display="Саша Строителев", surname_display="Строителев",
                                     quote="Саша Строителев из renovation-example обещал.",
                                     role_hint="строитель", org_hint="renovation-example")])
            code, out = b.core("create-eligible", "--anchor", X)
            self.assertEqual((code, out["eligible"], out["failed_rules"]), (0, True, []))
            self.assertEqual(out["occurrence"]["candidate_id"], X)

    def test_check_command_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out, _ = run_json(b, "check", "--scope", "all", "--json", "--fail")
            self.assertEqual((code, out), (0, {"classes": {}, "gate_failed": False}))

    def test_check_gate_fails_on_batch_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, b.read(NOTE).replace("обещал", "обещал Саша<!--cand:cand-20260911-1a2b3c4d-nobody-1-->"))
            before = b.text_file("registry-before", f"{FOREMAN}\n{FRONTEND}\n")
            code, out, _ = run_json(b, "check", "--scope", "files", "--files", NOTE,
                                    "--registry-before", before, "--json", "--fail")
            self.assertEqual(code, 1)
            self.assertTrue(out["gate_failed"])
            self.assertIn("marker-without-occurrence", out["classes"])

    def test_fail_under_scope_all_counts_any_class(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write("3_resources/people/PEOPLE.md", b.read("3_resources/people/PEOPLE.md")
                    .replace("| 1 | 2026-08-15 |", "| 9 | 2026-08-15 |"))
            code, out, _ = run_json(b, "check", "--scope", "all", "--json", "--fail")
            self.assertEqual((code, out["classes"], out["gate_failed"]), (1, {"mentions-stale": [FOREMAN]}, False))
            code, _, _ = run_json(b, "check", "--scope", "all", "--json")
            self.assertEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
