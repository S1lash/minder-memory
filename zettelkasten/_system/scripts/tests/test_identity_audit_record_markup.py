"""Identity Contract for people after the lifecycle redesign (SDD §12.4, §12.5,
§17.4): link markup in a record's body is a live surface while its prose is not;
`forget` is a retirement kind whose references are audited, never frozen; the
people registry is read by one reader. Every name is invented.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import tests._fixture  # noqa: F401  (puts scripts/ on sys.path)
import _common as c  # type: ignore
import identity_audit as ia  # type: ignore
import people_lib as pl  # type: ignore

OLD = "sasha-old-example"
NEW = "sasha-new-example"
GONE = "sasha-gone-example"
REC = "_records/meetings/20260911-meeting-example.md"
NOTE = "2_areas/work/example-note.md"
CID = "cand-20260911-1a2b3c4d-sasha-1"


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def registry(removed_rows: str = "", people_rows: str = "") -> str:
    return (
        "# People Registry\n\n## People\n\n"
        "| ID | Name | Role | Org | Profile | Mentions | Last |\n"
        "|---|---|---|---|---|---|---|\n"
        f"| {NEW} | Саша Новый |  |  | [[{NEW}]] | 1 | 2026-09-11 |\n"
        + people_rows +
        "\n## Removed\n\n"
        "| Old ID | Kind | Successor | Date | Reason |\n"
        "|---|---|---|---|---|\n"
        f"| {OLD} | rename | `{NEW}` | 2026-09-01 | typo |\n"
        + removed_rows +
        "\n## Stale People\n\n"
        "| ID | Name | Role | Org | Profile | Mentions | Last | Reason |\n"
        "|---|---|---|---|---|---|---|---|\n"
    )


def base(tmp: str, registry_text: str | None = None) -> Path:
    root = Path(tmp)
    for sub in ("_records/meetings", "2_areas/work", "3_resources/people", "_system/state"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    _write(root, "3_resources/people/PEOPLE.md", registry_text or registry())
    _write(root, f"3_resources/people/{NEW}.md", f"---\nid: {NEW}\n---\n")
    return root


def findings(root: Path, identity: str, path: str | None = None) -> list[dict]:
    result = ia.audit(root, specs=(ia.PEOPLE_SPEC,))
    out = []
    for bucket in result["identities"]:
        if bucket["id"] == identity:
            out += [f for f in bucket["findings"] if path is None or f["path"] == path]
    return out


def bucket(root: Path, identity: str) -> dict:
    result = ia.audit(root, specs=(ia.PEOPLE_SPEC,))
    return next(b for b in result["identities"] if b["id"] == identity)


class RecordMarkupTests(unittest.TestCase):
    def test_identity_audit_scans_record_markup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            _write(root, REC, "---\nid: 20260911-meeting-example\nlayer: record\n---\n\n"
                              f"Обсудили с [[{OLD}|Сашей]]<!--cand:{CID}--> сроки.\n"
                              f"- [ ] **@{OLD}** проверить стяжку\n\n"
                              f"| кто | что |\n|---|---|\n| [[{OLD}\\|Саша]] | стяжка |\n")
            got = sorted((f["surface"], f["current"], f["target"]) for f in findings(root, OLD, REC))
            self.assertEqual(got, [
                ("mention", f"**@{OLD}**", f"**@{NEW}**"),
                ("wikilink", f"[[{OLD}]]", f"[[{NEW}]]"),
                ("wikilink", f"[[{OLD}]]", f"[[{NEW}]]"),
            ])

    def test_record_prose_is_not_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            _write(root, REC, "---\nid: 20260911-meeting-example\nlayer: record\n---\n\n"
                              f"{OLD} сказал, что придёт. Код: `[[{OLD}]]` и `**@{OLD}**`.\n"
                              f"```\n[[{OLD}]]\n```\n")
            self.assertEqual(findings(root, OLD, REC), [])

    def test_record_frontmatter_is_still_scanned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            _write(root, REC, f"---\nid: 20260911-meeting-example\npeople:\n  - {OLD}\n---\n\nтекст\n")
            self.assertEqual([f["surface"] for f in findings(root, OLD, REC)], ["field"])

    def test_mention_in_a_knowledge_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            _write(root, NOTE, f"---\nid: example-note\n---\n\n- [ ] **@{OLD}** позвонить\n")
            self.assertEqual([(f["surface"], f["target"]) for f in findings(root, OLD, NOTE)],
                             [("mention", f"**@{NEW}**")])

    def test_mention_matches_the_identifier_whole(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            _write(root, NOTE, f"---\nid: example-note\n---\n\n**@{OLD}-dev** и **@x-{OLD}**\n")
            self.assertEqual(findings(root, OLD, NOTE), [])


class ForgetKindTests(unittest.TestCase):
    FORGET_ROW = f"| {GONE} | forget |  | 2026-09-14 | owner asked |\n"

    def test_forget_is_an_identity_and_retirement_kind(self):
        self.assertIn("forget", c.IDENTITY_KINDS)
        self.assertIn("forget", c.RETIREMENT_KINDS)
        self.assertEqual(c.SUCCESSOR_ARITY["forget"], (0, 0))

    def test_forget_row_parses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, registry(self.FORGET_ROW))
            entry = c.parse_people_registry(root)[GONE]
            self.assertEqual((entry.category, entry.kind, entry.successors, entry.kind_declared),
                             ("consolidated", "forget", (), True))

    def test_forget_references_are_residue_not_frozen(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, registry(self.FORGET_ROW))
            _write(root, REC, f"---\nid: 20260911-meeting-example\npeople:\n  - {GONE}\n---\n\n"
                              f"С [[{GONE}|Сашей]] договорились.\n")
            b = bucket(root, GONE)
            self.assertIsNone(b["excluded"])
            self.assertIsNone(b["defect"])
            self.assertEqual(b["residue_count"], 2)
            self.assertTrue(all(f["target"] is None for f in b["findings"]))

    def test_forget_with_a_successor_is_a_row_defect(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, registry(f"| {GONE} | forget | `{NEW}` | 2026-09-14 | owner asked |\n"))
            self.assertEqual(bucket(root, GONE)["defect"], ia.CODE_SUCCESSOR_FORBIDDEN)

    def test_forgotten_identity_without_references_is_clean(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, registry(self.FORGET_ROW))
            result = ia.audit(root, specs=(ia.PEOPLE_SPEC,), identity=GONE)
            self.assertEqual((result["identity_scope"], result["residue_count"]), ("audited", 0))


class ProvenanceTests(unittest.TestCase):
    def test_provenance_follows_rename_successor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp)
            ts = "2026-09-01T00:00:00Z"
            create = {"schema": 1, "decision_id": pl.decision_id(None, "create", OLD, ts, 1), "ts": ts,
                      "candidate_id": None, "action": "create", "target": OLD, "basis": "legacy",
                      "by": "backfill", "policy": None, "reason": None, "name_full_key": None,
                      "role_conflict": None, "evidence": None, "edits": [], "reverses": None, "gate": None}
            _write(root, pl.JOURNAL_REL, json.dumps(create, ensure_ascii=False) + "\n")
            found = pl.check(root, backfill_status=lambda r: SimpleNamespace(done=True, registry_converted=True))
            self.assertNotIn("registry-row-without-provenance", found)


class SingleRegistryReaderTests(unittest.TestCase):
    """D23: the people registry is read by one reader in `_common`."""

    TEMPLATE = ("\n## Profile Template\n\n```markdown\n## People\n\n| ID | Name |\n|---|---|\n"
                "| template-row | Шаблон |\n```\n")

    def test_fenced_template_table_is_not_a_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, registry() + self.TEMPLATE)
            self.assertNotIn("template-row", c.parse_people_registry(root))
            self.assertNotIn("template-row", {row.id for row in pl.live_registry_rows(root)})

    def test_escaped_pipe_does_not_shift_cells(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, registry(f"| {GONE} | rename | `{NEW}` | 2026-09-14 | typo \\| stt |\n",
                                      "| anna-li-example | Анна \\| Ли |  |  | [[anna-li-example]] | 1 | 2026-09-11 |\n"))
            entry = c.parse_people_registry(root)[GONE]
            self.assertEqual((entry.kind, entry.successor, entry.status), ("rename", NEW, "typo \\| stt"))
            row = next(r for r in pl.live_registry_rows(root) if r.id == "anna-li-example")
            self.assertEqual((row.cells["Name"], row.cells["Mentions"]), ("Анна \\| Ли", "1"))

    def test_people_lib_reads_through_common(self):
        self.assertIs(pl.table_cells, c.table_cells)
        self.assertIs(pl.fenced_lines, c.fenced_lines)
        with tempfile.TemporaryDirectory() as tmp:
            root = base(tmp, registry() + self.TEMPLATE)
            live = {pid for pid, e in c.parse_people_registry(root).items() if e.category == "person"}
            self.assertEqual(live, {row.id for row in pl.live_registry_rows(root)})


if __name__ == "__main__":
    unittest.main()
