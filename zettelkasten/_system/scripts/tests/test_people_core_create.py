"""`people_core.py create` (SDD §9.2, §9.6, §5.11, §12.2, §15.1): E14, `E_ID_TAKEN`."""

from __future__ import annotations

import tempfile
from pathlib import Path
import unittest
from unittest import mock

import yaml

from tests._people_core_fixture import (  # type: ignore
    FOREMAN, FRONTEND, NOTE, NOTE_ID, OWNER, REG, X, Y,
    PeopleBase, note_text, occurrence,
)
import people_core  # type: ignore

NEW = "sasha-stroitelev-example"


def create(b, *extra, candidates=(X,), pid=NEW, name="Саша Строителев", role="builder",
           org="renovation-example", basis="owner", by="resolve", lock="resolve",
           context="Строит дачу за городом."):
    args = ["create", "--lock", lock, "--id", pid, "--name", name, "--origin", "personal",
            "--is-sensitive", "false", "--basis", basis, "--by", by,
            "--context-file", b.text_file("context", context)]
    if role:
        args += ["--role", role]
    if org:
        args += ["--org", org]
    for cid in candidates:
        args += ["--candidate", cid]
    return b.core(*args, *extra)


def people_rows(b) -> list[str]:
    lines = b.read(REG).split("\n")
    start = lines.index("## People")
    out = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("| ") and not line.startswith("| ID"):
            out.append(line)
    return out


PROFILE = f"""---
id: {NEW}
name: Саша Строителев
role: builder
org: renovation-example
aliases: []
origin: personal
audience_tags: []
is_sensitive: false
tags:
  - person/{NEW}
  - org/renovation-example
  - role/builder
---

# Саша Строителев

**Role:** builder @ renovation-example

## Контекст

Строит дачу за городом.

## Мои наблюдения

_(заполняется вручную)_

## Упоминания

- [[{NOTE_ID}|Встреча по ремонту]] — 2026-09-11<!--cand:{X}-->
"""


class CreateOwnerTests(unittest.TestCase):
    def test_row_profile_link_and_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = create(b)
            self.assertEqual(code, 0, out)
            self.assertEqual(out["person"], NEW)
            self.assertEqual(len(out["decisions"]), 1)
            self.assertEqual(people_rows(b), [
                f"| {FOREMAN} | Саша Прорабов | foreman | renovation-example | [[{FOREMAN}]] | 1 | 2026-08-15 |",
                f"| {FRONTEND} | Саша Фронтендов | frontend | example-org | [[{FRONTEND}]] | 1 | 2026-09-01 |",
                f"| {NEW} | Саша Строителев | builder | renovation-example | [[{NEW}]] | 1 | 2026-09-11 |",
            ])
            self.assertEqual(b.read(f"3_resources/people/{NEW}.md"), PROFILE)
            self.assertEqual(b.read(NOTE), note_text(
                f"[[{NEW}|Саша]]<!--cand:{X}--> обещал закончить стяжку.\n",
                pending=(), people=(OWNER, NEW), tags=("meeting", f"person/{NEW}")))
            d = b.journal()[-1]
            self.assertEqual((d["action"], d["target"], d["basis"], d["by"], d["policy"]),
                             ("create", NEW, "owner", "resolve", None))
            self.assertEqual([e["kind"] for e in d["edits"]],
                             ["row-insert", "profile-create", "body", "fm-remove", "fm-add", "fm-add", "line-insert"])
            self.assertEqual(b.check(), {})

    def test_empty_role_and_org_drop_their_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = create(b, role=None, org=None)
            self.assertEqual(code, 0, out)
            profile = b.read(f"3_resources/people/{NEW}.md")
            self.assertNotIn("role:", profile)
            self.assertNotIn("org:", profile)
            self.assertNotIn("  - org/", profile)
            self.assertNotIn("  - role/", profile)
            self.assertIn("**Role:** —\n", profile)
            self.assertIn(f"| {NEW} | Саша Строителев |  |  | [[{NEW}]] |", b.read(REG))

    def test_role_line_variants(self):
        for role, org, line in (("builder", None, "builder"), (None, "renovation-example", "@ renovation-example")):
            with tempfile.TemporaryDirectory() as tmp:
                b = PeopleBase(tmp)
                create(b, role=role, org=org)
                self.assertIn(f"**Role:** {line}\n", b.read(f"3_resources/people/{NEW}.md"))

    def test_profile_strings_are_yaml_serialised(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = create(b, name='Саша "Прораб" Строителев', role="#lead", org="@renovation-example")
            self.assertEqual(code, 0, out)
            meta = yaml.safe_load(b.read(f"3_resources/people/{NEW}.md").split("---\n")[1])
            self.assertEqual((meta["name"], meta["role"], meta["org"]),
                             ('Саша "Прораб" Строителев', "#lead", "@renovation-example"))

    def test_two_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(X, Y)))
            b.set_buffer([occurrence(), occurrence(Y)])
            code, out = create(b, candidates=(X, Y))
            self.assertEqual(code, 0, out)
            self.assertEqual(len(out["decisions"]), 2)
            first, second = b.journal()[-2:]
            self.assertEqual((first["action"], second["action"]), ("create", "create"))
            self.assertEqual([e["kind"] for e in second["edits"]], ["body", "fm-remove", "line-insert"])
            self.assertEqual(b.read(REG).count(f"| {NEW} |"), 1)

    def test_owner_create_learns_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.set_buffer([occurrence(name_display="Саша Строитель", surname_display="Строитель",
                                     quote="Саша Строитель обещал закончить стяжку.")])
            b.write(NOTE, note_text(f"Саша Строитель<!--cand:{X}--> обещал закончить стяжку.\n"))
            # Another surname stem, so under the shipped name data too the written name
            # is not the person's own name.
            code, out = create(b, name="Александр Бригадиров")
            self.assertEqual(code, 0, out)
            self.assertIn("aliases:\n  - Саша Строитель\n", b.read(f"3_resources/people/{NEW}.md"))


def two_candidates(b):
    b.write(NOTE, note_text(f"Саша<!--cand:{X}--> и Саша<!--cand:{Y}-->.\n", pending=(X, Y)))
    b.set_buffer([occurrence(), occurrence(Y, captured_at="2026-09-11T23:05:00Z")])


def plan(b, candidates=(X,)):
    return people_core.plan_create(b.root, list(candidates), NEW, "Саша Строителев", "builder",
                                   "renovation-example", "personal", False, "Строит дачу за городом.",
                                   "owner", "resolve")


def interrupt(b, decisions, side_effect):
    with mock.patch.object(people_core.pl, "apply_edit", side_effect=side_effect):
        try:
            people_core.commit(b.root, decisions, people_core.journal_snapshot(b.root))
        except RuntimeError:
            return
    raise AssertionError("commit was not interrupted")


class CreateRepeatTests(unittest.TestCase):
    def test_create_again_is_noop(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(create(b)[0], 0)
            before = b.snapshot()
            self.assertEqual(create(b), (0, {"noop": True}))
            self.assertEqual(b.snapshot(), before)

    def test_id_of_an_interrupted_create_is_taken(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            two_candidates(b)
            interrupt(b, plan(b), RuntimeError("killed"))
            before = b.snapshot()
            code, out = create(b, candidates=(Y,))
            self.assertEqual((code, out["error"]), (6, "E_ID_TAKEN"))
            self.assertEqual(b.snapshot(), before)

    def test_interrupted_create_is_finished(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as tmp2:
            b, reference = PeopleBase(tmp), PeopleBase(tmp2)
            self.assertEqual(create(reference)[0], 0)
            decisions = plan(b)
            interrupt(b, decisions, [None, RuntimeError("killed")])
            self.assertIn("decision-not-applied", b.check())
            code, out = b.core("apply-pending", "--lock", "lint")
            self.assertEqual((code, out), (0, {"applied": [decisions[0]["decision_id"]], "drift": []}))
            for rel in (REG, NOTE, f"3_resources/people/{NEW}.md"):
                self.assertEqual(b.read(rel), reference.read(rel), rel)
            self.assertEqual(b.check(), {})

    def test_row_moved_to_stale_is_not_inserted_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(create(b)[0], 0)
            lines = b.read(REG).split("\n")
            row = next(line for line in lines if line.startswith(f"| {NEW} |"))
            lines.remove(row)
            at = next(i for i in range(lines.index("## Stale People"), len(lines)) if lines[i].startswith("|---"))
            lines.insert(at + 1, row + " moved by owner |")
            b.write(REG, "\n".join(lines))
            self.assertEqual(b.core("apply-pending", "--lock", "lint"), (0, {"applied": [], "drift": []}))
            self.assertEqual(sum(1 for line in b.read(REG).split("\n") if line.startswith(f"| {NEW} |")), 1)
            found = b.check()
            self.assertNotIn("decision-not-applied", found)
            self.assertNotIn("decision-drift", found)

    def test_profile_with_another_id_is_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self.assertEqual(create(b)[0], 0)
            path = f"3_resources/people/{NEW}.md"
            b.write(path, b.read(path).replace(f"id: {NEW}\n", "id: somebody-else-example\n", 1))
            self.assertIn(b.journal()[-1]["decision_id"], b.check().get("decision-drift", []))


class CreateRefusalTests(unittest.TestCase):
    def test_id_taken(self):
        # Each case must reach the refusal through ONE condition: a fixture that
        # satisfies three of them proves none of them.
        for pid, setup in (("row-only-example", "row"), (OWNER, "owner"),
                           ("retired-id-example", "removed"), ("orphan-profile-example", "profile")):
            with tempfile.TemporaryDirectory() as tmp:
                b = PeopleBase(tmp)
                if setup == "row":
                    lines = b.read(REG).split("\n")
                    at = next(i for i, line in enumerate(lines) if line.strip() == "## People")
                    end = next(i for i in range(at + 1, len(lines)) if lines[i].startswith("## "))
                    while end > at and not lines[end - 1].startswith("| "):
                        end -= 1
                    row = (f"| {pid} | Ряд Рядовой | neighbour | example-org "
                           f"| [[{pid}]] | 1 | 2026-08-15 |")
                    b.write(REG, "\n".join(lines[:end] + [row] + lines[end:]))
                if setup == "owner":
                    profile = Path(b.root) / f"3_resources/people/{pid}.md"
                    if profile.exists():
                        profile.unlink()
                if setup in ("row", "owner"):  # the other three conditions must be absent
                    self.assertFalse((Path(b.root) / f"3_resources/people/{pid}.md").exists())
                    self.assertFalse(any(d.get("action") == "create" and d.get("target") == pid
                                         for d in b.journal()))
                if setup == "removed":
                    b.write(REG, b.read(REG).replace(
                        "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n",
                        "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
                        f"| {pid} | void |  | 2026-09-01 | never existed |\n"))
                if setup == "profile":
                    b.write(f"3_resources/people/{pid}.md", f"---\nid: {pid}\n---\n")
                before = b.snapshot()
                code, out = create(b, pid=pid)
                self.assertEqual((code, out["error"]), (6, "E_ID_TAKEN"), pid)
                self.assertEqual(b.snapshot(), before)

    def test_id_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            code, out = create(b, pid="Sasha Stroitelev")
            self.assertEqual((code, out["error"]), (6, "E_ID_INVALID"))

    def test_create_owner_accepts_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            before = b.snapshot()
            code, out = create(b, pid="sasha-prorabova-example", name="Саша Прорабова")
            self.assertEqual((code, out["error"]), (6, "E_CONFLICT"))
            self.assertEqual(out["conflicts"], [FOREMAN])
            self.assertEqual(b.snapshot(), before)
            code, out = create(b, "--accept-conflicts", pid="sasha-prorabova-example", name="Саша Прорабова")
            self.assertEqual(code, 0, out)

    def test_candidate_must_be_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            b.core("attach", "--lock", "resolve", "--candidate", X, "--person", FOREMAN,
                   "--basis", "owner", "--by", "resolve")
            code, out = create(b)
            self.assertEqual((code, out["error"]), (6, "E_NOT_OPEN"))


class CreateRuleBasisTests(unittest.TestCase):
    def _eligible(self, b):
        b.set_buffer([occurrence(name_display="Саша Строителев", surname_display="Строителев",
                                 quote="Саша Строителев из renovation-example обещал закончить стяжку.",
                                 role_hint="строитель", org_hint="renovation-example")])
        b.write(NOTE, note_text(f"Саша Строителев<!--cand:{X}--> обещал закончить стяжку.\n"))

    def test_rule_creates_when_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self._eligible(b)
            code, out = create(b, basis="rule", by="lint", lock="lint")
            self.assertEqual(code, 0, out)
            d = b.journal()[-1]
            self.assertEqual((d["basis"], d["by"], d["policy"]), ("rule", "lint", "auto"))
            self.assertTrue(d["evidence"])
            self.assertIn("aliases: []\n", b.read(f"3_resources/people/{NEW}.md"))

    def test_rule_honours_a_role_conflict_link_from_either_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            full = dict(name_display="Саша Строителев", surname_display="Строителев",
                        quote="Саша Строителев из renovation-example обещал закончить стяжку.",
                        role_hint="строитель", org_hint="renovation-example")
            b.write(NOTE, note_text(f"Саша Строителев<!--cand:{X}--> и Саша Строителев<!--cand:{Y}-->.\n",
                                    pending=(X, Y)))
            b.set_buffer([occurrence(X, **full), occurrence(Y, captured_at="2026-09-11T23:05:00Z", **full)])
            code, out = b.core("link", "--lock", "lint", "--candidate", Y, "--target", X, "--by", "lint",
                               "--role-conflict", "true", "--evidence", "другая роль")
            self.assertEqual(code, 0, out)
            code, verdict = b.core("create-eligible", "--anchor", X)
            self.assertEqual((code, verdict["eligible"], verdict["failed_rules"]), (0, False, ["R6"]))
            before = b.snapshot()
            code, out = create(b, basis="rule", by="lint", lock="lint")
            self.assertEqual((code, out["error"], out["failed_rules"]), (6, "E_NOT_ELIGIBLE", ["R6"]))
            self.assertEqual(b.snapshot(), before)

    def test_rule_refuses_when_not_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = PeopleBase(tmp)
            self._eligible(b)
            b.set_buffer([dict(b.buffer()[0], org_hint=None)])
            before = b.snapshot()
            code, out = create(b, basis="rule", by="lint", lock="lint")
            self.assertEqual((code, out["error"]), (6, "E_NOT_ELIGIBLE"))
            self.assertEqual(out["failed_rules"], ["R2"])
            self.assertEqual(b.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
