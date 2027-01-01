"""The decision log lives at `dev/decisions.md` (PRE-FLIGHT PR2-D9, SDD §5.3).

The log moved out of the owner's `5_meta/` into the author canon, translated
to English. What a reader of the log must be able to rely on, and what the
move must leave behind, is pinned here:

- the entries: `### ADR-NNN: <title>` headings with unique numbers, contiguous
  from ADR-001 (a number names exactly one record and is never reused); each
  carries a `**Status:**` line — `live`, `superseded by ADR-NNN` or
  `refines ADR-NNN`, the number resolving to another entry — and a
  `**Revisit when:**` line with its condition;
- the second ADR-027 (the skill namespace) renumbered to ADR-053 with the note
  that says so; ADR-027 stays the content-pipeline entry every in-log
  "updated ADR-027" means; ADR-029's self-applied rename restored, citing the
  commit that carried the damage; the decisions made after the log's last
  entry recorded after ADR-032;
- English only;
- the old path gone from the tree, declared under `retired:`, its explicit
  `engine:` row removed (`dev/` covers the new one), and no shipped file naming
  it except the declared sites: the retirement record (the `retired:` block
  and, read through `lib.retired_docs`, the old path's own row of
  `dev/map.md → Retired engine documents`), the three exclusion
  sites that keep it while a supported release can still hold it
  (`check_update.RESIDUE_EXCLUDE`, `docs/upgrade-1.0.0.md` row 7, migration
  032's `NEVER_TOUCH`) with their tests, the release history, and the log
  itself.

Structural rules the canon gate enforces (`check_canon` `decisions`) are
tested on fixtures in `test_check_canon.py`; this module reads the real file.
"""
# minder-memory-rebrand: keep-legacy-tokens — the log's own former-name history is read here.

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

_THIS = Path(__file__).resolve()
_REPO_ROOT = _THIS.parents[4]
sys.path.insert(0, str(_REPO_ROOT / "scripts"))

from lib import manifest as manifest_lib  # noqa: E402
from lib import retired_docs  # noqa: E402

NEW = "dev/decisions.md"
OLD = "zettelkasten/5_meta/DECISION_LOG.md"
OLD_NAME = "DECISION_LOG"

_HEADING = re.compile(r"^### ADR-(\d{3}): (.+)$", re.M)
_STATUS = re.compile(r"^\*\*Status:\*\* (live|superseded by ADR-(\d{3})|refines ADR-(\d{3}))\s*$")
_REVISIT = re.compile(r"^\*\*Revisit when:\*\* (\S.*)$")
_CYRILLIC = re.compile(r"[Ѐ-ӿ]")

RENUMBER_NOTE = ("Recorded as the second ADR-027 before the log moved to `dev/decisions.md`; "
                 "renumbered so that a number names one record.")
DAMAGE_COMMIT = "c59cd0cb4"

# Shipped files allowed to name the old path, and why.
ALLOWED_SITES = frozenset({
    NEW,                                                  # the log itself
    "docs/CHANGELOG.md",                                  # release history
    "zettelkasten/5_meta/help/CHANGELOG.md",              # the vault's derived copy of it
    "scripts/check_update.py",                            # RESIDUE_EXCLUDE
    "docs/upgrade-1.0.0.md",                              # row 7
    "scripts/migrations/_032_minder_memory_rebrand.py",   # NEVER_TOUCH and its docstring
    # The tests that pin those three sites, and this module.
    "zettelkasten/_system/scripts/tests/test_check_update.py",
    "zettelkasten/_system/scripts/tests/test_rebrand_map.py",
    "zettelkasten/_system/scripts/tests/test_decision_log_move.py",
    # Pins the record's reader (lint) against this repository's own record.
    "zettelkasten/_system/scripts/tests/test_lint_retired_doc_links.py",
})
MANIFEST = ".engine-manifest.yml"


def _record_lines(root: Path) -> set[tuple[str, int]]:
    """(file, line) of every line the retirement record itself spends on the old
    path: its row of `dev/map.md → Retired engine documents`, read through
    `lib.retired_docs` — the one reader of that table, so the allowance follows
    the record and is never restated (the manifest's `retired:` is the record's
    other half and is checked on its own above)."""
    try:
        text = (root / retired_docs.TABLE_FILE_REL).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return set()
    return {(retired_docs.TABLE_FILE_REL, row.line)
            for row in retired_docs.read_table(text) or [] if row.retired == OLD}


def _offenders(root: Path, allowed_files: frozenset = ALLOWED_SITES) -> list[str]:
    """`file:line` of every shipped line naming the old path outside the declared sites."""
    manifest = manifest_lib.load_manifest(root)
    record = _record_lines(root)
    offenders = []
    for path in manifest_lib.scan_targets(root, manifest):
        rel = path.relative_to(root).as_posix()
        if rel in allowed_files or rel == MANIFEST:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if OLD_NAME in line and (rel, number) not in record:
                offenders.append(f"{rel}:{number}")
    return offenders


def _entries(text: str) -> list[tuple[str, str, str]]:
    """(number, title, body) per `### ADR-NNN:` entry, in file order."""
    heads = list(_HEADING.finditer(text))
    out = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        out.append((m.group(1), m.group(2).strip(), text[m.end():end]))
    return out


class DecisionLogContentTests(unittest.TestCase):
    def setUp(self):
        path = _REPO_ROOT / NEW
        self.assertTrue(path.is_file(), f"{NEW} is missing")
        self.text = path.read_text(encoding="utf-8")
        self.entries = _entries(self.text)
        self.by_number = {n: (t, b) for n, t, b in self.entries}

    def test_the_log_is_english(self):
        hits = [(i, line) for i, line in enumerate(self.text.splitlines(), 1)
                if _CYRILLIC.search(line)]
        self.assertEqual(hits[:5], [], f"{len(hits)} line(s) carry Cyrillic text")

    def test_numbers_are_unique(self):
        numbers = [n for n, _, _ in self.entries]
        dupes = sorted({n for n in numbers if numbers.count(n) > 1})
        self.assertEqual(dupes, [], "a number names more than one record")

    def test_numbers_run_from_one_without_a_gap(self):
        numbers = sorted(int(n) for n, _, _ in self.entries)
        self.assertTrue(numbers, f"{NEW} holds no `### ADR-NNN:` entry")
        self.assertEqual(numbers, list(range(1, numbers[-1] + 1)))

    def test_every_moved_entry_and_the_later_decisions_are_present(self):
        """ADR-001…ADR-032 are the records of the log that moved; the decisions
        taken by the canon's own work follow from ADR-033."""
        numbers = {int(n) for n, _, _ in self.entries}
        self.assertTrue(set(range(1, 33)) <= numbers, sorted(set(range(1, 33)) - numbers))
        self.assertTrue(any(n > 32 for n in numbers), "no decision recorded after ADR-032")

    def test_every_entry_has_exactly_one_valid_status(self):
        for number, title, body in self.entries:
            with self.subTest(adr=number):
                status = [line for line in body.splitlines() if line.startswith("**Status:**")]
                self.assertEqual(len(status), 1, f"ADR-{number} {title}: {status}")
                m = _STATUS.match(status[0])
                self.assertIsNotNone(m, f"ADR-{number}: {status[0]!r}")
                target = m.group(2) or m.group(3)
                if target:
                    self.assertNotEqual(target, number, f"ADR-{number} points at itself")
                    self.assertIn(target, self.by_number, f"ADR-{number} → ADR-{target} resolves")

    def test_every_entry_has_a_revisit_condition(self):
        for number, title, body in self.entries:
            with self.subTest(adr=number):
                revisit = [line for line in body.splitlines()
                           if line.startswith("**Revisit when:**")]
                self.assertEqual(len(revisit), 1, f"ADR-{number} {title}: {revisit}")
                self.assertIsNotNone(_REVISIT.match(revisit[0]), f"ADR-{number}: {revisit[0]!r}")

    def test_adr_027_is_the_content_pipeline_entry(self):
        title, _ = self.by_number["027"]
        self.assertIn("content pipeline", title.lower())

    def test_adr_053_is_the_renumbered_namespace_entry_with_its_note(self):
        title, body = self.by_number["053"]
        self.assertIn("namespace", title.lower())
        self.assertIn(RENUMBER_NOTE, " ".join(body.split()))

    def test_adr_029_is_restored_and_cites_the_damaging_commit(self):
        """The rename rewrote this entry into itself: the passage that names
        the former product as the method's name reads so again."""
        _, body = self.by_number["029"]
        self.assertIn(DAMAGE_COMMIT, body)
        self.assertRegex(body, re.compile(r"\bztn\b", re.I))


class DecisionLogMoveTests(unittest.TestCase):
    def setUp(self):
        self.manifest_path = _REPO_ROOT / MANIFEST

    def test_the_old_path_is_gone(self):
        self.assertFalse((_REPO_ROOT / OLD).exists(), f"{OLD} still exists")

    def test_the_old_path_is_retired(self):
        retired = manifest_lib.read_section_lite(self.manifest_path, "retired")
        self.assertIn(OLD, retired)

    def test_the_explicit_engine_row_is_gone(self):
        engine = manifest_lib.read_section_lite(self.manifest_path, "engine")
        self.assertNotIn(OLD, engine)
        self.assertIn("dev/", engine, "dev/ — and with it the log — ships as engine")

    def test_the_manifest_names_the_old_path_only_inside_retired(self):
        lines = self.manifest_path.read_text(encoding="utf-8").splitlines()
        section = None
        outside = []
        for number, line in enumerate(lines, 1):
            top = re.match(r"^([a-z_]+):", line)
            if top:
                section = top.group(1)
            if OLD_NAME in line and section != "retired":
                outside.append((number, section, line.strip()))
        self.assertEqual(outside, [])

    def test_no_shipped_file_names_the_old_path_outside_the_declared_sites(self):
        """[PR2-review addendum A] The retired-docs table row is allowed because the
        record says so (`_record_lines`), not because a hand list names its file."""
        self.assertEqual(_offenders(_REPO_ROOT), [])


class DeclaredSitesFixtureTests(unittest.TestCase):
    """[PR2-review addendum A] The site check on a synthetic tree: the record's own
    row passes; any other line naming the old path — in the record's file or in a
    new file — is an offender."""

    MANIFEST_TEXT = ("version: 1\n\nengine:\n  - dev/\n  - docs/\n\ntemplate:\n\n"
                     f"exclude:\n\nretired:\n  - {OLD}\n")
    MAP = ("# Map\n\n## Retired engine documents\n\n| retired path | home(s) |\n|---|---|\n"
           f"| {OLD} | `{NEW}` |\n")

    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._write(MANIFEST, self.MANIFEST_TEXT)
        self._write(retired_docs.TABLE_FILE_REL, self.MAP)
        self._write(NEW, "# Decisions\n")

    def _write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def test_the_records_own_row_is_not_an_offender(self):
        """SIBLING: the table row the record spends on the old path."""
        self.assertEqual(_offenders(self.root, frozenset()), [])

    def test_a_new_file_naming_the_old_path_is_an_offender(self):
        self._write("docs/guide.md", f"# Guide\n\nHistory is in `{OLD}`.\n")
        self.assertEqual(_offenders(self.root, frozenset()), ["docs/guide.md:3"])

    def test_a_second_mention_in_the_records_file_is_an_offender(self):
        """The record's file is not a blanket allowance: only its row is."""
        self._write(retired_docs.TABLE_FILE_REL,
                    self.MAP + f"\nThe log used to live at `{OLD}`.\n")
        self.assertEqual(_offenders(self.root, frozenset()), [f"{retired_docs.TABLE_FILE_REL}:9"])


if __name__ == "__main__":
    unittest.main()
