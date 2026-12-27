"""Journals and edits: schemas (§5.5, §5.6), fold (§5.7, §6), edits (§5.6.2).

A synthetic base per test in a `TemporaryDirectory`; every name is invented.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore


def _write(path, text):
    # `Path.write_text(newline=...)` needs Python 3.10; the engine runs on 3.9.
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)

X = "cand-20260911-1a2b3c4d-sasha-1"
Y = "cand-20260911-1a2b3c4d-sasha-2"
Z = "cand-20260912-5e6f7a8b-sasha-1"
P1 = "sasha-foreman-example"
P2 = "sasha-frontend-example"
NOTE = "_records/meetings/20260911-meeting-example-renovation-sync.md"


def occurrence(cid=X, **over):
    obj = {
        "schema": 2, "candidate_id": cid,
        "record_id": "20260911-meeting-example-renovation-sync",
        "record_date": "2026-09-11", "source": "plaud/2026-09-11T10-00-00Z",
        "files": [NOTE], "name_written": "Саше", "name_display": "Саша",
        "surname_display": None, "quote": "Саше надо до пятницы закончить стяжку.",
        "quote_origin": "transcript", "role_hint": "прораб", "org_hint": None,
        "domain": "personal", "related_people": [], "suggested_ids": [P1, P2],
        "proposed_id": P1, "proposal_evidence": "Речь о стяжке.", "exclude_ids": [],
        "flags": {"namesake_suspect": False, "stt_suspect": False,
                  "external_party": False, "not_person_suspect": False},
        "captured_at": "2026-09-11T23:04:38Z", "captured_by": "process", "legacy_sha1": None,
    }
    obj.update(over)
    return obj


def decision(action, cid=X, target=None, ts="2026-09-12T01:02:03Z", **over):
    obj = {
        "schema": 1, "decision_id": pl.decision_id(cid, action, target, ts, 1), "ts": ts,
        "candidate_id": cid, "action": action, "target": target,
        "basis": "owner", "by": "resolve", "policy": None, "reason": None,
        "name_full_key": None, "role_conflict": None, "evidence": None,
        "edits": [], "reverses": None, "gate": None,
    }
    obj.update(over)
    return obj


class OccurrenceSchemaTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(pl.validate_occurrence(occurrence()), [])

    def test_historical_without_record(self):
        occ = occurrence(record_id=None, files=[], captured_by="backfill",
                         quote="", quote_origin="none", legacy_sha1="ab" * 20)
        self.assertEqual(pl.validate_occurrence(occ), [])

    def test_rejects(self):
        cases = {
            "schema": occurrence(schema=1),
            "missing field": {k: v for k, v in occurrence().items() if k != "flags"},
            "bad candidate id": occurrence(candidate_id="cand-x"),
            "bad enum": occurrence(quote_origin="guess"),
            "proposal without evidence": occurrence(proposal_evidence=None),
            "empty quote with origin": occurrence(quote=""),
            "process without files": occurrence(files=[]),
            "flags shape": occurrence(flags={"namesake_suspect": False}),
            "bad date": occurrence(record_date="11.09.2026"),
            "backslash path": occurrence(files=[NOTE.replace("/", "\\")]),
        }
        for label, obj in cases.items():
            self.assertTrue(pl.validate_occurrence(obj), label)


class DecisionSchemaTests(unittest.TestCase):
    def test_decision_id_formula(self):
        ts = "2026-09-12T01:02:03Z"
        h8 = hashlib.sha1(f"{X}\nattach\n{P1}\n{ts}\n7".encode("utf-8")).hexdigest()[:8]
        self.assertEqual(pl.decision_id(X, "attach", P1, ts, 7), f"dec-20260912T010203Z-{h8}")
        h8n = hashlib.sha1(f"\ncreate\n{P1}\n{ts}\n1".encode("utf-8")).hexdigest()[:8]
        self.assertEqual(pl.decision_id(None, "create", P1, ts, 1), f"dec-20260912T010203Z-{h8n}")

    def test_validation_checks_the_id_against_its_line(self):
        d = decision("attach", target=P1, decision_id=pl.decision_id(X, "attach", P1, "2026-09-12T01:02:03Z", 3))
        self.assertEqual(pl.validate_decision(d, line=3), [])
        self.assertTrue(pl.validate_decision(d, line=4))

    def test_valid(self):
        self.assertEqual(pl.validate_decision(decision("attach", target=P1)), [])
        self.assertEqual(pl.validate_decision(decision(
            "create", cid=None, target=P1, basis="legacy", by="backfill", policy=None)), [])
        self.assertEqual(pl.validate_decision(decision(
            "link", target=Y, basis="context", by="lint", policy="auto",
            role_conflict=False, evidence="та же стяжка")), [])

    def test_rejects(self):
        cases = {
            "bad action": decision("merge", target=P1),
            "null candidate on attach": decision("attach", cid=None, target=P1),
            "dismiss with target": decision("dismiss", target=P1, reason="one_off"),
            "dismiss without reason": decision("dismiss"),
            "bad basis": decision("attach", target=P1, basis="cluster"),
            "unknown edit kind": decision("attach", target=P1, edits=[{"kind": "rewrite"}]),
        }
        for label, obj in cases.items():
            self.assertTrue(pl.validate_decision(obj), label)


class JsonlTests(unittest.TestCase):
    def test_journal_dedupes_identical_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "people-resolutions.jsonl"
            line = json.dumps(decision("attach", target=P1), ensure_ascii=False)
            path.write_bytes((line + "\r\n" + line + "\n\n").encode("utf-8"))
            rows = pl.read_jsonl(path)
        self.assertEqual(len(rows), 1)

    def test_missing_file_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(pl.read_jsonl(Path(tmp) / "absent.jsonl"), [])

    def test_append_writes_one_lf_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "people-resolutions.jsonl"
            pl.append_jsonl(path, decision("attach", target=P1))
            pl.append_jsonl(path, decision("detach", target=P1, ts="2026-09-13T00:00:00Z"))
            raw = path.read_bytes()
        self.assertEqual(raw.count(b"\n"), 2)
        self.assertNotIn(b"\r", raw)
        self.assertEqual([json.loads(x)["action"] for x in raw.decode("utf-8").splitlines()],
                         ["attach", "detach"])


    def test_a_file_whose_last_line_was_cut_short_is_repaired(self):
        """A run killed mid-write leaves a line with no newline; appending after
        it must not glue the two together into one unreadable row."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state" / "people-resolutions.jsonl"
            path.parent.mkdir(parents=True)
            path.write_bytes(json.dumps(decision("attach", target=P1), ensure_ascii=False).encode("utf-8"))
            pl.append_jsonl(path, decision("detach", target=P1, ts="2026-09-13T00:00:00Z"))
            raw = path.read_bytes().decode("utf-8")
            self.assertEqual([json.loads(x)["action"] for x in raw.splitlines()], ["attach", "detach"])
            self.assertEqual(len(pl.read_jsonl(path)), 2)


class LiveLinksOrderTests(unittest.TestCase):
    """Links are read in the order they happened, not in the order the file was
    handed over: an unlink that came later cancels the link, whichever way round
    the caller passes them."""

    def test_an_unlink_cancels_a_link_whatever_order_they_arrive_in(self):
        link = decision("link", X, target=Y, basis="context", by="lint", policy="auto",
                        role_conflict=False, ts="2026-09-12T01:00:00Z")
        unlink = decision("unlink", X, target=Y, basis="context", by="lint", policy="auto",
                          ts="2026-09-12T03:00:00Z", reverses=link["decision_id"])
        self.assertEqual(pl.live_links([link, unlink]), [])
        self.assertEqual(pl.live_links([unlink, link]), [])

    def test_a_link_made_after_an_unlink_stands(self):
        first = decision("link", X, target=Y, basis="context", by="lint", policy="auto",
                         role_conflict=False, ts="2026-09-12T01:00:00Z")
        undo = decision("unlink", X, target=Y, basis="context", by="lint", policy="auto",
                        ts="2026-09-12T02:00:00Z", reverses=first["decision_id"])
        again = decision("link", X, target=Y, basis="owner", by="resolve",
                         role_conflict=False, ts="2026-09-12T03:00:00Z")
        self.assertEqual([d["decision_id"] for d in pl.live_links([again, undo, first])],
                         [again["decision_id"]])


class FoldTests(unittest.TestCase):
    def test_open_without_decisions(self):
        f = pl.fold([occurrence()], [])
        self.assertEqual(f.states[X].state, "OPEN")
        self.assertEqual(f.states[X].proposal, P1)

    def test_attach_then_detach(self):
        d1 = decision("attach", target=P1)
        d2 = decision("detach", target=P1, ts="2026-09-13T00:00:00Z", reverses=d1["decision_id"])
        self.assertEqual(pl.fold([occurrence()], [d1]).states[X].state, "ATTACHED")
        self.assertEqual(pl.fold([occurrence()], [d1]).states[X].pid, P1)
        self.assertEqual(pl.fold([occurrence()], [d2, d1]).states[X].state, "OPEN")

    def test_dismiss_and_forget(self):
        d = decision("dismiss", reason="not_person")
        s = pl.fold([occurrence()], [d]).states[X]
        self.assertEqual((s.state, s.reason), ("DISMISSED", "not_person"))
        a = decision("attach", target=P1)
        g = decision("forget", target=P1, ts="2026-09-14T00:00:00Z")
        f = pl.fold([occurrence()], [a, g])
        self.assertEqual(f.states[X].state, "FORGOTTEN")
        self.assertEqual(f.conflicts, [])

    def test_propose_overrides_occurrence_proposal(self):
        p = decision("propose", target=P2, basis="context", by="lint", policy="journal",
                     evidence="фронтенд")
        self.assertEqual(pl.fold([occurrence()], [p]).states[X].proposal, P2)

    def test_check_conflicting_decisions_after_union(self):
        a1 = decision("attach", target=P1, ts="2026-09-12T01:00:00Z")
        a2 = decision("attach", target=P2, ts="2026-09-12T02:00:00Z")
        f = pl.fold([occurrence()], [a2, a1])
        self.assertEqual(f.states[X].pid, P2)
        self.assertEqual(f.conflicts, [X])

    def test_repeated_identical_terminal_is_not_a_conflict(self):
        a1 = decision("attach", target=P1, ts="2026-09-12T01:00:00Z")
        a2 = decision("attach", target=P1, ts="2026-09-12T02:00:00Z")
        self.assertEqual(pl.fold([occurrence()], [a1, a2]).conflicts, [])

    def test_a_candidate_is_dated_by_its_earliest_occurrence(self):
        """A candidate collects occurrences as the base meets it again, and the
        anchor of a cluster is its earliest. Dated by the latest instead, the
        anchor moves under the owner between two runs — and the anchor is what
        the queue item is addressed to."""
        occs = [occurrence(X, captured_at="2026-09-11T10:00:00Z"),
                occurrence(X, captured_at="2026-09-20T10:00:00Z", quote="Саша снова заходил."),
                occurrence(Y, captured_at="2026-09-12T10:00:00Z")]
        link = decision("link", X, target=Y, basis="context", by="lint", policy="auto",
                        role_conflict=False, ts="2026-09-21T01:00:00Z")
        f = pl.fold(occs, [link])
        self.assertEqual(f.first_captured[X], "2026-09-11T10:00:00Z")
        self.assertEqual(f.anchor(Y), X)

    def test_clusters_link_unlink_and_anchor(self):
        occs = [occurrence(X, captured_at="2026-09-11T10:00:00Z"),
                occurrence(Y, captured_at="2026-09-11T10:00:00Z"),
                occurrence(Z, captured_at="2026-09-10T09:00:00Z")]
        l1 = decision("link", X, target=Y, basis="context", by="lint", policy="auto",
                      role_conflict=False, ts="2026-09-12T01:00:00Z")
        l2 = decision("link", Y, target=Z, basis="context", by="lint", policy="auto",
                      role_conflict=False, ts="2026-09-12T01:00:01Z")
        f = pl.fold(occs, [l1, l2])
        self.assertEqual(f.cluster_of(X), frozenset({X, Y, Z}))
        self.assertEqual(f.anchor(X), Z)
        u = decision("unlink", Y, target=Z, basis="context", by="lint", policy="auto",
                     ts="2026-09-12T03:00:00Z", reverses=l2["decision_id"])
        f2 = pl.fold(occs, [l1, l2, u])
        self.assertEqual(f2.cluster_of(X), frozenset({X, Y}))
        self.assertEqual(f2.cluster_of(Z), frozenset({Z}))
        self.assertEqual(f2.anchor(Y), X)

    def test_legacy_create_is_not_a_candidate_transition(self):
        c = decision("create", cid=None, target=P1, basis="legacy", by="backfill")
        f = pl.fold([occurrence()], [c])
        self.assertEqual(f.states[X].state, "OPEN")
        self.assertIn(P1, f.created_ids)


# ---------------------------------------------------------------------------
# Edits
# ---------------------------------------------------------------------------

REGISTRY = """# People Registry

## Owner

| ID | Name | Role | Profile |
|---|---|---|---|
| ivan-petrov | Ivan Petrov | owner | [[ivan-petrov]] |

## People

| ID | Name | Role | Org | Profile | Mentions | Last |
|---|---|---|---|---|---|---|
| sasha-frontend-example | Саша Фронтендова | frontend | example-org | [[sasha-frontend-example]] | 3 | 2026-09-01 |

## Removed

| Old ID | Kind | Successor | Date | Reason |
|---|---|---|---|---|

## Profile Template

```markdown
## People
| ID | Name |
```

## Stale People

| ID | Name | Role | Org | Profile | Mentions | Last | Reason |
|---|---|---|---|---|---|---|---|
"""

NOTE_TEXT = """---
id: 20260911-meeting-example-renovation-sync
layer: record
kind: meeting
people:
  - sasha-frontend-example
people_pending:
  - cand-20260911-1a2b3c4d-sasha-1
tags:
  - person/sasha-frontend-example
---

Саше<!--cand:cand-20260911-1a2b3c4d-sasha-1--> надо.
"""

PROFILE_TEXT = """---
id: sasha-foreman-example
---

# Саша

## Упоминания

- [[old-note|Старая]] — 2026-08-01

## Прочее
"""


def _base(tmp: str) -> Path:
    root = Path(tmp)
    (root / "3_resources" / "people").mkdir(parents=True)
    _write((root / "3_resources" / "people" / "PEOPLE.md"), REGISTRY)
    _write((root / "3_resources" / "people" / f"{P1}.md"), PROFILE_TEXT)
    note = root / NOTE
    note.parent.mkdir(parents=True)
    _write(note, NOTE_TEXT)
    return root


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8")


class FrontmatterEditorTests(unittest.TestCase):
    def test_block_add_keeps_style_and_other_fields(self):
        out = pl.fm_add(NOTE_TEXT, "people", P1)
        self.assertIn("people:\n  - sasha-frontend-example\n  - sasha-foreman-example\npeople_pending:", out)
        self.assertEqual(out.replace("  - sasha-foreman-example\n", "", 1), NOTE_TEXT)

    def test_unindented_block_style(self):
        text = "---\npeople:\n- a\ntags:\n- t\n---\nbody\n"
        self.assertEqual(pl.fm_add(text, "people", "b"), "---\npeople:\n- a\n- b\ntags:\n- t\n---\nbody\n")

    def test_flow_list_keeps_flow(self):
        text = "---\npeople: [a, b]\n---\nbody\n"
        self.assertEqual(pl.fm_add(text, "people", "c"), "---\npeople: [a, b, c]\n---\nbody\n")
        self.assertEqual(pl.fm_remove(text, "people", "a"), "---\npeople: [b]\n---\nbody\n")

    def test_empty_flow_becomes_block_in_file_style(self):
        text = "---\npeople: []\ntags:\n- t\n---\nbody\n"
        self.assertEqual(pl.fm_add(text, "people", "a"), "---\npeople:\n- a\ntags:\n- t\n---\nbody\n")
        text2 = "---\npeople: []\ntags:\n  - t\n---\nbody\n"
        self.assertEqual(pl.fm_add(text2, "people", "a"), "---\npeople:\n  - a\ntags:\n  - t\n---\nbody\n")

    def test_removing_last_item_leaves_empty_flow(self):
        text = "---\npeople:\n  - a\ntags:\n  - t\n---\nbody\n"
        self.assertEqual(pl.fm_remove(text, "people", "a"), "---\npeople: []\ntags:\n  - t\n---\nbody\n")

    def test_key_without_value(self):
        text = "---\npeople:\nprojects: []\n---\nbody\n"
        self.assertEqual(pl.fm_add(text, "people", "a"), "---\npeople:\n  - a\nprojects: []\n---\nbody\n")

    def test_people_pending_placed_after_people_then_after_kind(self):
        with_people = "---\nkind: meeting\npeople:\n  - a\ntags:\n  - t\n---\nb\n"
        self.assertEqual(pl.fm_add(with_people, "people_pending", X),
                         f"---\nkind: meeting\npeople:\n  - a\npeople_pending:\n  - {X}\ntags:\n  - t\n---\nb\n")
        with_kind = "---\nkind: meeting\ntags:\n  - t\n---\nb\n"
        self.assertEqual(pl.fm_add(with_kind, "people_pending", X),
                         f"---\nkind: meeting\npeople_pending:\n  - {X}\ntags:\n  - t\n---\nb\n")

    def test_people_pending_removed_entirely_when_empty(self):
        out = pl.fm_remove(NOTE_TEXT, "people_pending", X)
        self.assertNotIn("people_pending", out)
        self.assertIn("people:\n  - sasha-frontend-example\ntags:", out)

    def test_items_and_quoted_values(self):
        text = "---\npeople:\n  - \"a\"\n  - 'b'\n  - c\n---\nx\n"
        self.assertEqual(pl.fm_items(text, "people"), ["a", "b", "c"])
        self.assertEqual(pl.fm_remove(text, "people", "b"), "---\npeople:\n  - \"a\"\n  - c\n---\nx\n")

    def test_crlf_normalised(self):
        text = "---\r\npeople: []\r\n---\r\nbody\r\n"
        self.assertEqual(pl.fm_add(text, "people", "a"), "---\npeople:\n  - a\n---\nbody\n")


class EditApplyTests(unittest.TestCase):
    """Edits run forwards only; there is no rollback mode (§5.6.2)."""

    def test_body_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            edit = {"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
                    "after": f"[[{P1}|Саше]]<!--cand:{X}-->", "count": 1}
            self.assertFalse(pl.edit_applied(root, edit))
            self.assertTrue(pl.edit_applicable(root, edit))
            pl.apply_edit(root, edit)
            self.assertTrue(pl.edit_applied(root, edit))
            self.assertFalse(pl.edit_applicable(root, edit))

    def test_no_reverse_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            edit = {"kind": "fm-add", "path": NOTE, "field": "people", "item": P1}
            with self.assertRaises(TypeError):
                pl.apply_edit(root, edit, reverse=True)

    def test_line_insert_and_line_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            rel = f"3_resources/people/{P1}.md"
            line = pl.p5_line("note-id", "Заголовок", "2026-09-11", X)
            ins = {"kind": "line-insert", "path": rel, "section": "## Упоминания", "line": line}
            pl.apply_edit(root, ins)
            self.assertIn(f"- [[old-note|Старая]] — 2026-08-01\n{line}\n\n## Прочее", _read(root, rel))
            self.assertTrue(pl.edit_applied(root, ins))
            with self.assertRaises(pl.EditDrift):
                pl.apply_edit(root, ins)
            other = dict(ins, line=pl.p5_line("n2", "Второй", "2026-09-12", Y))
            pl.apply_edit(root, other)
            delete = {"kind": "line-delete", "path": rel, "section": "## Упоминания", "line": line}
            self.assertTrue(pl.edit_applicable(root, delete))
            pl.apply_edit(root, delete)
            self.assertTrue(pl.edit_applied(root, delete))
            self.assertNotIn(line, _read(root, rel))
            self.assertIn(other["line"], _read(root, rel))
            with self.assertRaises(pl.EditDrift):
                pl.apply_edit(root, delete)

    def test_row_insert_delete_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            reg = "3_resources/people/PEOPLE.md"
            cells = {"ID": P1, "Name": "Саша Прорабов", "Role": "foreman", "Org": "",
                     "Profile": f"[[{P1}]]"}
            ins = {"kind": "row-insert", "section": "## People", "id": P1, "cells": cells}
            pl.apply_edit(root, ins)
            self.assertIn(f"| {P1} | Саша Прорабов | foreman |  | [[{P1}]] |  |  |", _read(root, reg))
            self.assertTrue(pl.edit_applied(root, ins))
            with self.assertRaises(pl.EditDrift):
                pl.apply_edit(root, ins)
            # the fenced `## People` inside Profile Template is never a target
            self.assertIn("```markdown\n## People\n| ID | Name |\n```", _read(root, reg))
            move = {"kind": "row-move", "id": P1, "from_section": "## People",
                    "from_cells": dict(cells, Mentions="", Last=""),
                    "to_section": "## Removed",
                    "to_cells": {"Old ID": P1, "Kind": "forget", "Successor": "",
                                 "Date": "2026-09-14", "Reason": "one-off contact"}}
            pl.apply_edit(root, move)
            text = _read(root, reg)
            self.assertIn(f"| {P1} | forget |  | 2026-09-14 | one-off contact |", text)
            self.assertNotIn(f"| {P1} | Саша Прорабов", text)
            back = {"kind": "row-move", "id": P1, "from_section": "## Removed",
                    "from_cells": move["to_cells"], "to_section": "## People",
                    "to_cells": move["from_cells"]}
            pl.apply_edit(root, back)
            pl.apply_edit(root, {"kind": "row-delete", "section": "## People", "id": P1, "cells": cells})
            self.assertEqual(_read(root, reg), REGISTRY)

    def test_row_delete_missing_is_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            edit = {"kind": "row-delete", "section": "## People", "id": P1, "cells": {"ID": P1}}
            with self.assertRaises(pl.EditDrift):
                pl.apply_edit(root, edit)

    def test_profile_create(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            rel = "3_resources/people/new-person-example.md"
            content = "---\nid: new-person-example\n---\n\n# Новый\n"
            edit = {"kind": "profile-create", "path": rel,
                    "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "content": content}
            pl.apply_edit(root, edit)
            self.assertEqual(_read(root, rel), content)
            self.assertTrue(pl.edit_applied(root, edit))
            with self.assertRaises(pl.EditDrift):
                pl.apply_edit(root, edit)

    def test_profile_create_stays_applied_after_later_lines(self):
        # D52: the same decision appends a mention line to the new profile, and
        # later attaches append more; the file existing is what "created" means.
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            rel = "3_resources/people/new-person-example.md"
            content = "---\nid: new-person-example\n---\n\n## Упоминания\n\n"
            edit = {"kind": "profile-create", "path": rel,
                    "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "content": content}
            pl.apply_edit(root, edit)
            pl.apply_edit(root, {"kind": "line-insert", "path": rel, "section": "## Упоминания",
                                 "line": pl.p5_line("n", "Заметка", "2026-09-11", X)})
            self.assertTrue(pl.edit_applied(root, edit))
            self.assertEqual(pl.decision_status(root, {"edits": [edit]}), "applied")

    def test_a_profile_the_owner_changed_is_not_deleted(self):
        """The digest is written so a deferred delete can tell the file apart
        from the one the decision was made against: an owner edit that arrived
        between the two must stop the delete, not be swallowed by it."""
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            rel = f"3_resources/people/{P1}.md"
            edit = {"kind": "profile-delete", "path": rel,
                    "sha256": hashlib.sha256(PROFILE_TEXT.encode("utf-8")).hexdigest(), "git_ref": "HEAD"}
            (root / rel).write_text(PROFILE_TEXT + "\nВладелец дописал строку.\n", encoding="utf-8")
            self.assertFalse(pl.edit_applicable(root, edit))
            self.assertEqual(pl.decision_status(root, {"edits": [edit]}), "drift")
            with self.assertRaises(pl.EditDrift):
                pl.apply_edit(root, edit)
            self.assertTrue((root / rel).is_file())

    def test_a_later_edit_is_judged_on_what_the_earlier_one_leaves(self):
        """`apply-pending` finishes an interrupted decision edit by edit, so the
        second edit's pre-condition is met only once the first has landed.
        Judged against the untouched base it reads as drift, and a decision
        called drift is one nobody finishes."""
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            first = {"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
                     "after": f"[[{P1}|Саше]]<!--cand:{X}-->", "count": 1}
            second = {"kind": "body", "path": NOTE, "before": f"[[{P1}|Саше]]<!--cand:{X}-->",
                      "after": f"[[{P1}|Саше]]<!--cand:{X}--> (уточнено)", "count": 1}
            self.assertFalse(pl.edit_applicable(root, second))  # not on the base as it stands
            self.assertEqual(pl.decision_status(root, {"edits": [first, second]}), "not_applied")

    def test_removing_what_a_field_does_not_hold_is_not_applicable(self):
        """An `fm-remove` is applicable only while the item is still in the
        field: the same question decides whether a decision is pending or has
        already landed, and «always yes» makes every stale removal look due."""
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            absent = {"kind": "fm-remove", "path": NOTE, "field": "people", "item": "nobody-example"}
            present = {"kind": "fm-remove", "path": NOTE, "field": "people_pending", "item": X}
            self.assertFalse(pl.edit_applicable(root, absent))
            self.assertTrue(pl.edit_applicable(root, present))

    def test_profile_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            rel = f"3_resources/people/{P1}.md"
            edit = {"kind": "profile-delete", "path": rel,
                    "sha256": hashlib.sha256(PROFILE_TEXT.encode("utf-8")).hexdigest(), "git_ref": "HEAD"}
            pl.apply_edit(root, edit)
            self.assertFalse((root / rel).exists())
            self.assertTrue(pl.edit_applied(root, edit))
            with self.assertRaises(pl.EditDrift):
                pl.apply_edit(root, edit)


def _attach_edits(pid=P1, cid=X, span="Саше"):
    return [
        {"kind": "body", "path": NOTE, "before": f"{span}<!--cand:{cid}-->",
         "after": f"[[{pid}|{span}]]<!--cand:{cid}-->", "count": 1},
        {"kind": "fm-remove", "path": NOTE, "field": "people_pending", "item": cid},
        {"kind": "fm-add", "path": NOTE, "field": "people", "item": pid},
        {"kind": "line-insert", "path": f"3_resources/people/{pid}.md", "section": "## Упоминания",
         "line": pl.p5_line("20260911-meeting-example-renovation-sync", "Встреча", "2026-09-11", cid)},
    ]


def _apply_all(root, edits):
    for e in edits:
        pl.apply_edit(root, e)


class InverseEditsTests(unittest.TestCase):
    """`detach` computes forward edits that return files to the state before the
    decision it reverses (§5.6.2 «`detach` хранит свои правки»)."""

    def test_inverse_restores_note_and_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            before_note, before_profile = _read(root, NOTE), _read(root, f"3_resources/people/{P1}.md")
            edits = _attach_edits()
            _apply_all(root, edits)
            inverse = pl.inverse_edits(root, edits)
            self.assertEqual([e["kind"] for e in inverse], ["line-delete", "fm-remove", "fm-add", "body"])
            self.assertEqual(inverse[3]["before"], f"[[{P1}|Саше]]<!--cand:{X}-->")
            self.assertTrue(all(pl.edit_applicable(root, e) for e in inverse))
            _apply_all(root, inverse)
            self.assertEqual(_read(root, NOTE), before_note)
            self.assertEqual(_read(root, f"3_resources/people/{P1}.md"), before_profile)
            self.assertEqual(pl.decision_status(root, {"edits": inverse}), "applied")

    def test_inverse_fm_remove_skipped_while_other_reference_remains(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            _write(root / NOTE, NOTE_TEXT.replace("надо.", f"надо. [[{P1}|Саша]]<!--cand:{Y}-->"))
            edits = [{"kind": "fm-add", "path": NOTE, "field": "people", "item": P1}]
            _apply_all(root, edits)
            self.assertEqual(pl.inverse_edits(root, edits, attached={Y: set()}), [])
            self.assertEqual(pl.inverse_edits(root, edits, attached={}),
                             [{"kind": "fm-remove", "path": NOTE, "field": "people", "item": P1,
                               "field_lines_before": ["people:", "  - sasha-frontend-example", f"  - {P1}"]}])

    def test_inverse_fm_remove_skipped_for_unmarked_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            _write(root / NOTE, NOTE_TEXT.replace("надо.", f"надо. **@{P1}** сделает."))
            edits = [{"kind": "fm-add", "path": NOTE, "field": "tags", "item": f"person/{P1}"}]
            _apply_all(root, edits)
            self.assertEqual(pl.inverse_edits(root, edits), [])

    def test_detach_keeps_other_candidate_in_same_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            _write(root / NOTE, NOTE_TEXT.replace("надо.", f"надо. Саша<!--cand:{Y}--> тоже."))
            x_edits = [
                {"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
                 "after": f"[[{P1}|Саше]]<!--cand:{X}-->", "count": 1},
                {"kind": "fm-add", "path": NOTE, "field": "people", "item": P1},
            ]
            y_edits = [{"kind": "body", "path": NOTE, "before": f"Саша<!--cand:{Y}-->",
                        "after": f"[[{P1}|Саша]]<!--cand:{Y}-->", "count": 1}]
            _apply_all(root, x_edits + y_edits)
            _apply_all(root, pl.inverse_edits(root, x_edits, attached={Y: set()}))
            out = _read(root, NOTE)
            self.assertIn(f"Саше<!--cand:{X}-->", out)
            self.assertIn(f"[[{P1}|Саша]]<!--cand:{Y}-->", out)
            self.assertIn(P1, pl.fm_items(out, "people"))

    def test_inverse_skips_row_insert_and_profile_create(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            content = "---\nid: new-person-example\n---\n"
            edits = [
                {"kind": "row-insert", "section": "## People", "id": "new-person-example",
                 "cells": {"ID": "new-person-example"}},
                {"kind": "profile-create", "path": "3_resources/people/new-person-example.md",
                 "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "content": content},
            ]
            _apply_all(root, edits)
            self.assertEqual(pl.inverse_edits(root, edits), [])

    def test_inverse_of_row_move_and_row_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            move = {"kind": "row-move", "id": P2, "from_section": "## People", "from_cells": {"ID": P2},
                    "to_section": "## Stale People", "to_cells": {"ID": P2, "Reason": "r"}}
            delete = {"kind": "row-delete", "section": "## People", "id": P2, "cells": {"ID": P2}}
            self.assertEqual(pl.inverse_edits(root, [move]), [{
                "kind": "row-move", "id": P2, "from_section": "## Stale People",
                "from_cells": {"ID": P2, "Reason": "r"}, "to_section": "## People",
                "to_cells": {"ID": P2}}])
            self.assertEqual(pl.inverse_edits(root, [delete]),
                             [{"kind": "row-insert", "section": "## People", "id": P2, "cells": {"ID": P2}}])

    def test_inverse_of_profile_delete_is_irreversible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            edit = {"kind": "profile-delete", "path": f"3_resources/people/{P1}.md",
                    "sha256": "0" * 64, "git_ref": "HEAD"}
            with self.assertRaises(pl.PeopleError) as ctx:
                pl.inverse_edits(root, [edit])
            self.assertEqual(ctx.exception.code, "E_IRREVERSIBLE")

    def test_detach_after_rename_translates_pid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            old, new = P1, "sasha-renamed-example"
            (root / f"3_resources/people/{old}.md").rename(root / f"3_resources/people/{new}.md")
            edits = _attach_edits(pid=old)
            renamed = [
                {"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
                 "after": f"[[{new}|Саше]]<!--cand:{X}-->", "count": 1},
                edits[1],
                dict(edits[2], item=new),
                dict(edits[3], path=f"3_resources/people/{new}.md"),
            ]
            _apply_all(root, renamed)
            inverse = pl.inverse_edits(root, edits, resolve_pid=lambda p: new if p == old else p)
            self.assertEqual(inverse[0]["path"], f"3_resources/people/{new}.md")
            self.assertEqual(inverse[1], {"kind": "fm-remove", "path": NOTE, "field": "people", "item": new,
                                          "field_lines_before": ["people:", "  - sasha-frontend-example",
                                                                 f"  - {new}"]})
            self.assertEqual(inverse[3]["before"], f"[[{new}|Саше]]<!--cand:{X}-->")
            self.assertTrue(all(pl.edit_applicable(root, e) for e in inverse))

    def test_split_successor_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)

            def split(pid):
                raise pl.EditDrift(f"{pid} was split", successors=["a-example", "b-example"])

            with self.assertRaises(pl.EditDrift) as ctx:
                pl.inverse_edits(root, _attach_edits(), resolve_pid=split)
            self.assertEqual(ctx.exception.details["successors"], ["a-example", "b-example"])


class DecisionStatusTests(unittest.TestCase):
    def _edits(self):
        return [
            {"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
             "after": f"[[{P1}|Саше]]<!--cand:{X}-->", "count": 1},
            {"kind": "fm-remove", "path": NOTE, "field": "people_pending", "item": X},
            {"kind": "fm-add", "path": NOTE, "field": "people", "item": P1},
        ]

    def test_not_applied_partial_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            d = decision("attach", target=P1, edits=self._edits())
            self.assertEqual(pl.decision_status(root, d), "not_applied")
            pl.apply_edit(root, d["edits"][0])
            self.assertEqual(pl.decision_status(root, d), "not_applied")
            for e in d["edits"][1:]:
                pl.apply_edit(root, e)
            self.assertEqual(pl.decision_status(root, d), "applied")

    def test_empty_edits_is_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            self.assertEqual(pl.decision_status(root, decision("propose", target=P1, basis="context",
                                                               by="lint", policy="journal",
                                                               evidence="e")), "applied")

    def test_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            _write((root / NOTE), NOTE_TEXT.replace("Саше<!--", "Сашей<!--"))
            d = decision("attach", target=P1, edits=self._edits())
            self.assertEqual(pl.decision_status(root, d), "drift")



class JournalOrderTests(unittest.TestCase):
    """§5.7: ts only grows on one clone; equal ts keep file order."""

    def test_next_ts(self):
        rows = [{"ts": "2026-09-12T01:02:03Z"}]
        self.assertEqual(pl.next_ts(rows, now="2026-09-12T01:02:03Z"), "2026-09-12T01:02:04Z")
        self.assertEqual(pl.next_ts(rows, now="2026-09-12T01:02:00Z"), "2026-09-12T01:02:04Z")
        self.assertEqual(pl.next_ts(rows, now="2026-09-13T00:00:00Z"), "2026-09-13T00:00:00Z")
        self.assertEqual(pl.next_ts([], now="2026-09-13T00:00:00Z"), "2026-09-13T00:00:00Z")

    def test_equal_ts_follow_file_order(self):
        ts = "2026-09-12T01:02:03Z"
        a = decision("attach", target=P1, ts=ts)
        d = decision("detach", target=P1, ts=ts, reverses=a["decision_id"])
        self.assertEqual(pl.fold([occurrence()], [a, d]).states[X].state, "OPEN")
        self.assertEqual(pl.fold([occurrence()], [d, a]).states[X].state, "ATTACHED")


class LiveLinksTests(unittest.TestCase):
    def test_unlinked_links_are_not_live(self):
        l1 = decision("link", X, target=Y, basis="context", by="lint", role_conflict=False, ts="2026-09-12T01:00:00Z")
        l2 = decision("link", Z, target=X, basis="context", by="lint", role_conflict=True, ts="2026-09-12T01:00:01Z")
        u = decision("unlink", X, target=Y, basis="context", by="lint", ts="2026-09-12T02:00:00Z",
                     reverses=l1["decision_id"])
        self.assertEqual([d["decision_id"] for d in pl.live_links([l1, l2, u])], [l2["decision_id"]])

    def test_unlink_by_pair_without_reverses(self):
        l1 = decision("link", X, target=Y, basis="context", by="lint", role_conflict=False, ts="2026-09-12T01:00:00Z")
        u = decision("unlink", Y, target=X, basis="context", by="lint", ts="2026-09-12T02:00:00Z")
        self.assertEqual(pl.live_links([l1, u]), [])

    def test_link_belongs_to_a_cluster_by_either_end(self):
        l2 = decision("link", Z, target=X, basis="context", by="lint", role_conflict=True, ts="2026-09-12T01:00:01Z")
        self.assertEqual(pl.live_links([l2], members={X}), [l2])
        self.assertEqual(pl.live_links([l2], members={Y}), [])


class LiveDecisionsTests(unittest.TestCase):
    def test_detach_followed_by_a_terminal_is_not_live(self):
        a1 = decision("attach", target=P1, ts="2026-09-12T01:00:00Z")
        d = decision("detach", target=P1, ts="2026-09-12T01:00:01Z", reverses=a1["decision_id"])
        a2 = decision("attach", target=P1, ts="2026-09-12T01:00:02Z")
        self.assertEqual([x["decision_id"] for x in pl.live_decisions([a1, d, a2])], [a2["decision_id"]])

    def test_create_edits_move_to_the_earliest_live_create(self):
        row = {"kind": "row-insert", "section": "## People", "id": P2, "cells": {"ID": P2}}
        profile = {"kind": "profile-create", "path": f"3_resources/people/{P2}.md",
                   "sha256": "0" * 64, "content": "x"}
        c1 = decision("create", target=P2, ts="2026-09-12T01:00:00Z", edits=[row, profile])
        c2 = decision("create", cid=Y, target=P2, ts="2026-09-12T01:00:01Z")
        d = decision("detach", target=P2, ts="2026-09-12T01:00:02Z", reverses=c1["decision_id"])
        creates = [x for x in pl.live_decisions([c1, c2, d]) if x["action"] == "create"]
        self.assertEqual([x["candidate_id"] for x in creates], [Y])
        self.assertEqual([e["kind"] for e in creates[0]["edits"]], ["row-insert", "profile-create"])

    def test_last_detach_stays_live(self):
        a1 = decision("attach", target=P1, ts="2026-09-12T01:00:00Z")
        d = decision("detach", target=P1, ts="2026-09-12T01:00:01Z", reverses=a1["decision_id"])
        self.assertEqual([x["decision_id"] for x in pl.live_decisions([a1, d])], [d["decision_id"]])


class RowAndProfileConditionTests(unittest.TestCase):
    def test_row_insert_applied_when_row_moved_to_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            reg = "3_resources/people/PEOPLE.md"
            cells = {"ID": P1, "Name": "Саша Прорабов", "Role": "", "Org": "", "Profile": f"[[{P1}]]"}
            ins = {"kind": "row-insert", "section": "## People", "id": P1, "cells": cells}
            pl.apply_edit(root, ins)
            text = _read(root, reg)
            row = next(line for line in text.split("\n") if line.startswith(f"| {P1} |"))
            text = text.replace(row + "\n", "", 1)
            text = text.replace("|---|---|---|---|---|---|---|---|\n",
                                "|---|---|---|---|---|---|---|---|\n" + row + " moved |\n", 1)
            _write(root / reg, text)
            self.assertTrue(pl.edit_applied(root, ins))
            delete = {"kind": "row-delete", "section": "## People", "id": P1, "cells": cells}
            self.assertFalse(pl.edit_applied(root, delete))

    def test_row_insert_of_a_retired_id_is_superseded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            reg = "3_resources/people/PEOPLE.md"
            _write(root / reg, _read(root, reg).replace(
                "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n",
                "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
                f"| {P1} | rename | sasha-renamed-example | 2026-09-13 | renamed |\n"))
            ins = {"kind": "row-insert", "section": "## People", "id": P1, "cells": {"ID": P1}}
            self.assertTrue(pl.edit_applied(root, ins))

    def test_profile_create_checks_the_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            rel = "3_resources/people/new-person-example.md"
            content = "---\nid: new-person-example\n---\n"
            edit = {"kind": "profile-create", "path": rel,
                    "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(), "content": content}
            _write(root / rel, "---\nid: somebody-else-example\n---\n")
            self.assertFalse(pl.edit_applied(root, edit))
            self.assertEqual(pl.decision_status(root, {"edits": [edit]}), "drift")
            _write(root / rel, content + "\nдописано\n")
            self.assertTrue(pl.edit_applied(root, edit))


class TranslatedStatusTests(unittest.TestCase):
    def test_status_follows_the_successor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            new = "sasha-renamed-example"
            edits = [
                {"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
                 "after": f"[[{P1}|Саше]]<!--cand:{X}-->", "count": 1},
                {"kind": "fm-add", "path": NOTE, "field": "people", "item": P1},
            ]
            for e in edits:
                pl.apply_edit(root, e)
            _write(root / NOTE, _read(root, NOTE).replace(P1, new))
            d = decision("attach", target=P1, edits=edits)
            self.assertEqual(pl.decision_status(root, d), "drift")
            self.assertEqual(pl.decision_status(root, d, resolve_pid=lambda p: new if p == P1 else p), "applied")


FORMS = {
    "key-without-value": "people:\nprojects:\n  - p1\n",
    "missing-key": "",
    "empty-flow": "people: []\n",
    "unindented-block": "people:\n- other-example\n",
    "indented-block": "people:\n  - other-example\n",
    "quoted-flow": "people: ['other-example', \"y-example\"]\n",
}


class FieldLinesRestoreTests(unittest.TestCase):
    """§5.6.2 «fm-* хранят исходную форму поля»: detach restores the field byte for byte."""

    def _note(self, people_form: str) -> str:
        base = (f"---\nid: n\ntitle: T\ncreated: 2026-09-11\n{people_form}tags: []\n---\n\n"
                f"Саша<!--cand:{X}--> пришёл.\n")
        # §5.4: the pending field is the engine's to place, so the fixture places it the same way.
        return pl.fm_add(base, "people_pending", X)

    def test_every_form_round_trips(self):
        for label, form in FORMS.items():
            with tempfile.TemporaryDirectory() as tmp:
                root = _base(tmp)
                original = self._note(form)
                _write(root / NOTE, original)
                edits = []
                for field_name, kind, item in (("people_pending", "fm-remove", X), ("people", "fm-add", P1),
                                               ("tags", "fm-add", f"person/{P1}")):
                    text = _read(root, NOTE)
                    edit = {"kind": kind, "path": NOTE, "field": field_name, "item": item,
                            "field_lines_before": pl.fm_field_lines(text, field_name)}
                    pl.apply_edit(root, edit)
                    edits.append(edit)
                # `introduced` is read only when `person` is given; without it the
                # argument is dead and this case would prove nothing about it.
                for e in pl.inverse_edits(root, edits, person=P1,
                                          introduced={(NOTE, "people", P1), (NOTE, "tags", f"person/{P1}")}):
                    pl.apply_edit(root, e)
                self.assertEqual(_read(root, NOTE), original, label)

    def test_elementwise_when_the_field_changed_since(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            _write(root / NOTE, self._note(FORMS["indented-block"]))
            text = _read(root, NOTE)
            edit = {"kind": "fm-add", "path": NOTE, "field": "people", "item": P1,
                    "field_lines_before": pl.fm_field_lines(text, "people")}
            pl.apply_edit(root, edit)
            _write(root / NOTE, pl.fm_add(_read(root, NOTE), "people", "later-example"))
            for e in pl.inverse_edits(root, [edit], person=P1, introduced={(NOTE, "people", P1)}):
                pl.apply_edit(root, e)
            self.assertEqual(pl.fm_items(_read(root, NOTE), "people"), ["other-example", "later-example"])

    def test_person_introduced_by_the_journal_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = _base(tmp)
            _write(root / NOTE, NOTE_TEXT.replace("people:\n  - sasha-frontend-example\n",
                                                  f"people:\n  - sasha-frontend-example\n  - {P1}\n"))
            body = [{"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
                     "after": f"[[{P1}|Саше]]<!--cand:{X}-->", "count": 1}]
            for e in body:
                pl.apply_edit(root, e)
            kept = pl.inverse_edits(root, body)
            self.assertNotIn("fm-remove", [e["kind"] for e in kept])
            removed = pl.inverse_edits(root, body, person=P1, introduced={(NOTE, "people", P1)})
            self.assertIn({"kind": "fm-remove", "path": NOTE, "field": "people", "item": P1},
                          [{k: e[k] for k in ("kind", "path", "field", "item")} for e in removed if e["kind"] == "fm-remove"])

if __name__ == "__main__":
    unittest.main()
