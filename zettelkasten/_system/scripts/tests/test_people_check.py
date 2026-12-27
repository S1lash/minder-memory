"""Consistency classes of `check` (SDD §9.9), with live decisions (§5.7).

A clean synthetic base reports nothing; each test breaks one thing and expects
the class that names it. Every name is invented.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import people_lib as pl  # type: ignore


def _write(path, text):
    # `Path.write_text(newline=...)` needs Python 3.10; the engine runs on 3.9.
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _variants(extra_groups: str = ""):
    with tempfile.TemporaryDirectory() as tmp:
        _write(Path(tmp) / "name_variants.template.yaml",
               "groups:\n  sasha: [саша]\n" + extra_groups
               + "surname_endings:\n  ru: [ov, a]\ninflection_endings:\n  ru: [а, е, у]\n")
        return pl.load_name_variants(Path(tmp))


V = _variants()
DONE = lambda root: SimpleNamespace(done=True, registry_converted=True)       # noqa: E731
PENDING = lambda root: SimpleNamespace(done=False, registry_converted=False)   # noqa: E731

X = "cand-20260911-1a2b3c4d-sasha-1"
Z = "cand-20260911-1a2b3c4d-sasha-9"
H = "cand-20260501-sasha-01"
P = "sasha-frontend-example"
OWNER = "ivan-owner-example"
NOTE = "_records/meetings/20260911-meeting-example.md"
NOTE2 = "_records/meetings/20260501-meeting-example-old.md"
REG = "3_resources/people/PEOPLE.md"

REGISTRY = f"""# People Registry

## Owner

| ID | Name | Role | Profile |
|---|---|---|---|
| {OWNER} | Ivan Owner | owner | [[{OWNER}]] |

## People

| ID | Name | Role | Org | Profile | Mentions | Last |
|---|---|---|---|---|---|---|
| {P} | Саша Фронтендов | frontend | example-org | [[{P}]] | 1 | 2026-09-01 |

## Removed

| Old ID | Kind | Successor | Date | Reason |
|---|---|---|---|---|

## Stale People

| ID | Name | Role | Org | Profile | Mentions | Last | Reason |
|---|---|---|---|---|---|---|---|
"""

NOTE_TEXT = f"""---
id: 20260911-meeting-example
layer: record
created: 2026-09-01
people:
  - {P}
people_pending:
  - {X}
tags:
  - person/{P}
---

Саше<!--cand:{X}--> надо. Потом [[{P}|Саша Фронтендов]] ответил.
"""


def occurrence(cid=X, files=(NOTE,), **over):
    obj = {
        "schema": 2, "candidate_id": cid, "record_id": "20260911-meeting-example",
        "record_date": "2026-09-01", "source": "plaud/2026-09-01T10-00-00Z",
        "files": list(files), "name_written": "Саше", "name_display": "Саша",
        "surname_display": None, "quote": "Саше надо.", "quote_origin": "transcript",
        "role_hint": None, "org_hint": None, "domain": "work", "related_people": [],
        "suggested_ids": [P], "proposed_id": None, "proposal_evidence": None,
        "exclude_ids": [],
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


class Base:
    def __init__(self, tmp: str):
        self.root = Path(tmp)
        _write(self.root / REG, REGISTRY)
        _write(self.root / f"3_resources/people/{P}.md", f"---\nid: {P}\n---\n\n# Саша\n\n## Упоминания\n")
        _write(self.root / f"3_resources/people/{OWNER}.md", f"---\nid: {OWNER}\n---\n")
        _write(self.root / NOTE, NOTE_TEXT)
        self.occurrences = [occurrence()]
        self.decisions = [decision("create", cid=None, target=P, basis="legacy", by="backfill")]
        self.flush()

    def flush(self):
        state = self.root / "_system" / "state"
        _write(state / "people-candidates.jsonl",
               "".join(json.dumps(o, ensure_ascii=False) + "\n" for o in self.occurrences))
        _write(state / "people-resolutions.jsonl",
               "".join(json.dumps(d, ensure_ascii=False) + "\n" for d in self.decisions))

    def read(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def replace(self, rel, old, new):
        text = self.read(rel)
        assert old in text, old
        _write(self.root / rel, text.replace(old, new))

    def check(self, **kw):
        kw.setdefault("backfill_status", DONE)
        kw.setdefault("variants", V)
        return pl.check(self.root, **kw)


class CleanBaseTests(unittest.TestCase):
    def test_clean_base_reports_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(Base(tmp).check(), {})

    def test_owner_row_is_not_a_person_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            (b.root / f"3_resources/people/{OWNER}.md").unlink()
            self.assertEqual(b.check(), {})


class SurfaceClassTests(unittest.TestCase):
    def test_check_marker_without_occurrence(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, "ответил.", f"ответил. Саша<!--cand:{Z}-->")
            out = b.check()
            self.assertIn("marker-without-occurrence", out)
            self.assertTrue(any(Z in a for a in out["marker-without-occurrence"]))

    def test_pending_without_occurrence(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"  - {X}\n", f"  - {X}\n  - {Z}\n")
            self.assertIn("pending-without-occurrence", b.check())

    def test_check_occurrence_without_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"people_pending:\n  - {X}\n", "")
            b.replace(NOTE, f"Саше<!--cand:{X}-->", "Саше")
            self.assertIn("occurrence-without-surface", b.check())

    def test_historical_occurrence_needs_no_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.occurrences.append(occurrence(H, files=[], record_id=None, captured_by="backfill",
                                            quote="", quote_origin="none"))
            b.flush()
            self.assertEqual(b.check(), {})

    def test_dismissed_candidate_needs_no_surface(self):
        # D48: a dismissal removes the marker and the pending link by design.
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"people_pending:\n  - {X}\n", "")
            b.replace(NOTE, f"Саше<!--cand:{X}-->", "Саше")
            b.decisions.append(decision("dismiss", reason="one_off"))
            b.flush()
            self.assertEqual(b.check(), {})

    def test_open_candidate_still_needs_a_surface(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"people_pending:\n  - {X}\n", "")
            b.replace(NOTE, f"Саше<!--cand:{X}-->", "Саше")
            b.decisions.append(decision("dismiss", reason="one_off"))
            b.decisions.append(decision("detach", ts="2026-09-13T00:00:00Z",
                                        reverses=decision("dismiss", reason="one_off")["decision_id"]))
            b.flush()
            self.assertEqual(b.check(), {"occurrence-without-surface": [X]})

    def test_marker_misplaced_inside_a_wrapped_wikilink(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"Саше<!--cand:{X}-->", f"[[old-note|Саше<!--cand:{X}-->\nФронтендову]]")
            self.assertIn("marker-misplaced", b.check())

    def test_marker_misplaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"Саше<!--cand:{X}-->", f"`Саше<!--cand:{X}-->`")
            self.assertIn("marker-misplaced", b.check())

    def test_state_form_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.decisions.append(decision("attach", target=P))   # applied (no edits), text still open
            b.flush()
            out = b.check()
            self.assertIn("state-form-mismatch", out)
            self.assertNotIn("decision-not-applied", out)


class DecisionClassTests(unittest.TestCase):
    def _attach_edits(self):
        return [
            {"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
             "after": f"[[{P}|Саше]]<!--cand:{X}-->", "count": 1},
            {"kind": "fm-remove", "path": NOTE, "field": "people_pending", "item": X},
        ]

    def test_decision_not_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.decisions.append(decision("attach", target=P, edits=self._attach_edits()))
            b.flush()
            out = b.check()
            self.assertIn("decision-not-applied", out)
            self.assertNotIn("state-form-mismatch", out)

    def test_decision_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"Саше<!--cand:{X}-->", f"Сашу<!--cand:{X}-->")
            b.decisions.append(decision("attach", target=P, edits=self._attach_edits()))
            b.flush()
            self.assertIn("decision-drift", b.check())

    def test_applied_attach_is_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            edits = self._attach_edits()
            for e in edits:
                pl.apply_edit(b.root, e)
            b.decisions.append(decision("attach", target=P, edits=edits))
            b.flush()
            self.assertEqual(b.check(), {})

    def _merged(self, tmp, *, move: bool, clear: bool):
        """An attached mention of `P`, then `P` merged into another person by the
        resolve skill's procedure; `move` puts the marked mention line into the
        successor's profile, `clear` takes it out of the archived one."""
        successor, old = "sasha-backend-example", f"3_resources/people/{P}.md"
        line = f"- [[20260911-meeting-example|Пример]] — 2026-09-01<!--cand:{X}-->"
        b = Base(tmp)
        edits = self._attach_edits() + [
            {"kind": "line-insert", "path": old, "section": "## Упоминания", "line": line}]
        for e in edits:
            pl.apply_edit(b.root, e)
        b.decisions += [decision("create", cid=None, target=successor, basis="legacy", by="backfill"),
                        decision("attach", target=P, edits=edits)]
        b.flush()
        self.assertEqual({k: v for k, v in b.check().items() if k != "registry-row-without-provenance"}, {})
        b.replace(REG, f"| {P} | Саша Фронтендов | frontend | example-org | [[{P}]] |",
                  f"| {successor} | Саша Бэкендов | backend | example-org | [[{successor}]] |")
        b.replace(REG, "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n",
                  "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
                  f"| {P} | merge | [[{successor}]] | 2026-09-12 | one person |\n")
        b.replace(NOTE, P, successor)
        text = b.read(old)
        _write(b.root / f"3_resources/people/{successor}.md",
               f"---\nid: {successor}\n---\n\n# Саша\n\n## Упоминания\n" + (line + "\n" if move else ""))
        _write(b.root / f"4_archive/people/{P}.md", text.replace(line, "") if clear else text)
        (b.root / old).unlink()
        return b.check()

    def test_a_merge_that_moves_the_marked_line_is_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._merged(tmp, move=True, clear=True), {})

    def test_a_merge_that_leaves_the_marked_line_behind_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(list(self._merged(tmp, move=True, clear=False)), ["state-form-mismatch"])
        with tempfile.TemporaryDirectory() as tmp:
            self.assertNotEqual(self._merged(tmp, move=False, clear=True), {})

    def test_reversed_decision_is_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            edits = self._attach_edits()
            for e in edits:
                pl.apply_edit(b.root, e)
            attach = decision("attach", target=P, edits=edits)
            inverse = pl.inverse_edits(b.root, edits)
            for e in inverse:
                pl.apply_edit(b.root, e)
            detach = decision("detach", target=P, ts="2026-09-13T00:00:00Z",
                              edits=inverse, reverses=attach["decision_id"])
            b.decisions += [attach, detach]
            b.flush()
            self.assertEqual(b.check(), {})

    def test_interrupted_detach_is_not_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            edits = self._attach_edits()
            for e in edits:
                pl.apply_edit(b.root, e)
            attach = decision("attach", target=P, edits=edits)
            inverse = pl.inverse_edits(b.root, edits)
            pl.apply_edit(b.root, inverse[0])   # killed after the first edit
            detach = decision("detach", target=P, ts="2026-09-13T00:00:00Z",
                              edits=inverse, reverses=attach["decision_id"])
            b.decisions += [attach, detach]
            b.flush()
            out = b.check()
            self.assertEqual(list(out), ["decision-not-applied"])
            self.assertTrue(any(detach["decision_id"] in a for a in out["decision-not-applied"]))

    def test_check_conflicting_decisions_after_union(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.decisions += [decision("attach", target=P, ts="2026-09-12T01:00:00Z"),
                            decision("dismiss", ts="2026-09-12T02:00:00Z", reason="one_off")]
            b.flush()
            self.assertIn("conflicting-decisions", b.check())

    def test_superseded_terminal_is_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            stale = decision("attach", target=P, ts="2026-09-12T01:00:00Z", edits=self._attach_edits())
            b.decisions += [stale, decision("dismiss", ts="2026-09-12T02:00:00Z", reason="one_off")]
            b.flush()
            self.assertNotIn("decision-not-applied", b.check())

    def test_candidate_forget_without_edits_is_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.decisions.append(decision("forget", target=P, ts="2026-09-14T00:00:00Z",
                                        edits=[{"kind": "fm-add", "path": NOTE, "field": "people",
                                                "item": "never-applied-example"}]))
            b.flush()
            self.assertNotIn("decision-not-applied", b.check())


class RegistryClassTests(unittest.TestCase):
    def _add_row(self, b, rid="nikita-rowadded-example", section="## People"):
        b.replace(REG, f"| {P} | Саша Фронтендов | frontend | example-org | [[{P}]] | 1 | 2026-09-01 |\n",
                  f"| {P} | Саша Фронтендов | frontend | example-org | [[{P}]] | 1 | 2026-09-01 |\n"
                  f"| {rid} | Никита Добавленный |  |  | [[{rid}]] | 0 |  |\n")
        _write(b.root / f"3_resources/people/{rid}.md", f"---\nid: {rid}\n---\n")
        _write(b.root / f"_records/meetings/20260910-{rid}.md",
               f"---\nid: 20260910-{rid}\nlayer: record\ncreated: 2026-09-10\npeople:\n  - {rid}\n---\nx\n")
        b.replace(REG, f"| {rid} | Никита Добавленный |  |  | [[{rid}]] | 0 |  |",
                  f"| {rid} | Никита Добавленный |  |  | [[{rid}]] | 1 | 2026-09-10 |")
        return rid

    def test_row_without_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            rid = self._add_row(b)
            self.assertEqual(b.check(), {"registry-row-without-provenance": [rid]})

    def test_gate_fails_on_row_added_in_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            rid = self._add_row(b)
            out = b.check(scope="files", files=[NOTE], registry_before=[P])
            self.assertEqual(out.get("registry-row-without-provenance"), [rid])
            self.assertTrue(pl.gate_failed(out))

    def test_gate_ignores_rows_present_before_the_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            rid = self._add_row(b)
            out = b.check(scope="files", files=[NOTE], registry_before=[P, rid])
            self.assertEqual(out, {})
            self.assertFalse(pl.gate_failed(out))

    def test_gate_passes_while_backfill_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            self._add_row(b)
            out = b.check(backfill_status=PENDING)
            self.assertIn("people-backfill-pending", out)
            self.assertNotIn("registry-row-without-provenance", out)
            gate = b.check(scope="files", files=[NOTE], registry_before=[P], backfill_status=PENDING)
            self.assertFalse(pl.gate_failed(gate))

    def test_provenance_follows_rename_successor(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            rid = self._add_row(b)
            removed_header = "| Old ID | Kind | Successor | Date | Reason |\n|---|---|---|---|---|\n"
            b.replace(REG, removed_header,
                      removed_header + f"| old-name-example | rename | {rid} | 2026-09-12 | renamed |\n")
            b.decisions.append(decision("create", cid=None, target="old-name-example",
                                        basis="legacy", by="backfill"))
            b.flush()
            self.assertEqual(b.check(), {})

    def test_check_profile_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            src = b.root / f"3_resources/people/{P}.md"
            _write(b.root / f"4_archive/people/{P}.md", src.read_text(encoding="utf-8"))
            src.unlink()
            self.assertEqual(b.check(), {"profile-missing": [P]})

    def test_profile_without_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            _write(b.root / "3_resources/people/orphan-profile-example.md", "---\nid: orphan-profile-example\n---\n")
            self.assertEqual(b.check(), {"profile-without-row": ["orphan-profile-example"]})

    def test_person_without_mentions_and_stale_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(NOTE, f"people:\n  - {P}\n", "people: []\n")
            out = b.check()
            self.assertEqual(out.get("person-without-mentions"), [P])
            self.assertEqual(out.get("mentions-stale"), [P])

    def test_mentions_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(REG, "| 1 | 2026-09-01 |", "| 5 | 2026-08-01 |")
            self.assertEqual(b.check(), {"mentions-stale": [P]})

    def test_tier_column_present_only_after_backfill(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(REG, "| ID | Name | Role | Org | Profile | Mentions | Last |\n|---|---|---|---|---|---|---|\n",
                      "| ID | Name | Role | Org | Profile | Tier | Mentions | Last |\n|---|---|---|---|---|---|---|---|\n")
            b.replace(REG, f"[[{P}]] | 1 | 2026-09-01 |", f"[[{P}]] | 2 | 1 | 2026-09-01 |")
            self.assertEqual(b.check(), {"tier-column-present": ["## People"]})
            self.assertNotIn("tier-column-present", b.check(backfill_status=PENDING))


class LegacyAndDataClassTests(unittest.TestCase):
    def _historical(self, b, with_pending: bool):
        pending = f"people_pending:\n  - {H}\n" if with_pending else ""
        _write(b.root / NOTE2,
               f"---\nid: 20260501-meeting-example-old\nlayer: record\ncreated: 2026-05-01\n"
               f"people:\n  - {P}\n{pending}---\n\n"
               f"Говорили с [[{P}|Саша]]. Потом Саша сказал, что поздно.\n")
        b.replace(REG, "| 1 | 2026-09-01 |", "| 2 | 2026-09-01 |")
        b.occurrences.append(occurrence(H, files=[NOTE2], record_id="20260501-meeting-example-old",
                                        captured_by="backfill", legacy_sha1="ab" * 20))
        b.flush()

    def test_legacy_ambiguous_span(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            self._historical(b, with_pending=False)
            self.assertEqual(b.check(), {"legacy-ambiguous-span": [f"{NOTE2}:{H}"]})

    def test_legacy_span_cleared_by_pending(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            self._historical(b, with_pending=True)
            self.assertEqual(b.check(), {})

    def test_variants_entry_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            bad = _variants(extra_groups="  Bad_Key: [форма]\n")
            out = b.check(variants=bad)
            self.assertEqual(list(out), ["variants-entry-invalid"])

    def test_policy_value_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            _write(b.root / "_system/state/insights-config.yaml", "people:\n  create: sometimes\n")
            self.assertEqual(list(b.check()), ["policy-value-invalid"])


class GateScopeTests(unittest.TestCase):
    def test_files_scope_only_reports_gate_classes_for_those_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(REG, "| 1 | 2026-09-01 |", "| 5 | 2026-08-01 |")          # not a gate class
            b.replace(NOTE, "ответил.", f"ответил. Саша<!--cand:{Z}-->")          # gate class
            out = b.check(scope="files", files=[NOTE], registry_before=[P])
            self.assertEqual(list(out), ["marker-without-occurrence"])
            self.assertTrue(pl.gate_failed(out))
            self.assertEqual(b.check(scope="files", files=[NOTE2], registry_before=[P]), {})



class ReviewFixCheckTests(unittest.TestCase):
    def test_escaped_pipe_in_a_registry_cell(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            b.replace(REG, f"| {P} | Саша Фронтендов |", f"| {P} | Саша \\| Фронтендов |")
            self.assertEqual(pl.table_cells(f"| {P} | Саша \\| Фронтендов | x |"), [P, "Саша \\| Фронтендов", "x"])
            self.assertEqual(b.check(), {})

    def test_attach_detach_attach_is_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            b = Base(tmp)
            edits = [{"kind": "body", "path": NOTE, "before": f"Саше<!--cand:{X}-->",
                      "after": f"[[{P}|Саше]]<!--cand:{X}-->", "count": 1},
                     {"kind": "fm-remove", "path": NOTE, "field": "people_pending", "item": X}]
            for e in edits:
                pl.apply_edit(b.root, e)
            a1 = decision("attach", target=P, edits=edits, ts="2026-09-12T01:00:00Z")
            inverse = pl.inverse_edits(b.root, edits)
            for e in inverse:
                pl.apply_edit(b.root, e)
            d = decision("detach", target=P, edits=inverse, reverses=a1["decision_id"], ts="2026-09-12T01:00:01Z")
            for e in edits:
                pl.apply_edit(b.root, e)
            a2 = decision("attach", target=P, edits=edits, ts="2026-09-12T01:00:02Z")
            b.decisions += [a1, d, a2]
            b.flush()
            self.assertEqual(b.check(), {})

if __name__ == "__main__":
    unittest.main()
