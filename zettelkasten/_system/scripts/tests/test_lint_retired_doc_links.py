"""Lint: a vault link to a retired engine document is ONE known class (SDD §5.4).

When an engine document retires (`.engine-manifest.yml → retired:`), the owner's
notes that link it do not change — they are owner data, and the engine never
rewrites them. Lint's broken-link scan (Scan A.1) would report each such link
as `link-broken-unresolvable`, one CLARIFICATION per link: a flood that says
nothing the owner can act on. Instead the links are reported as one class,
`link-to-retired-engine-doc`, with ONE finding per retired document, naming
every note that links it and the document's new home.

The class has a code home that Scan A.1 of `lint_scans.py` imports,
`zettelkasten/_system/scripts/lint_retired_doc_links.py`, which also runs on its own —

  python3 _system/scripts/lint_retired_doc_links.py --root <base> [--repo <clone>]

The homes are read from the one home of that fact: the table under
`## Retired engine documents` in the clone's `dev/map.md` (columns `retired path`
and `home(s)`; each home a code span, `dev/<file>.md` or `<path> → <heading>`),
copied into `new_homes` as written, in cell order; `new_homes: []` means only
that the table was read and holds no row for the document.

`--root` is the base (`zettelkasten/`); `--repo` the clone whose manifest and
homes table are read (default: the base's parent). Output: JSONL on stdout, one
event per retired document that is linked:
`{"class": "link-to-retired-engine-doc", "doc": <repo-relative retired path>,
"new_homes": [<home>, ...], "sources": [<base-relative note
path>:<line>, ...]}` — one source per line that holds such a link, in path then
line order. It writes nothing.

Exit codes, the result protocol (the header of `scripts/lib/invariants.py`):
`0` — it looked; every event it found is on stdout, and none is a valid answer.
`2` — it could not look, the reason on stderr and no event claiming an empty
home list: the clone has no manifest (always, links or not), or a note links a
retired document while the clone's homes table is absent or unreadable (the
message says the clone lacks the record, not that no home exists). With no
such link the table was never needed, and an unreadable one is exit 0.

A link counts when it does not resolve in the base and its target names a
retired `.md` path: a wikilink by stem (`[[CONVENTIONS]]`, with `|label` or
`#section`, or by path `[[_system/docs/CONVENTIONS]]`) or a markdown link whose
target ends in the retired path. Fixtures are synthetic — never the owner's
notes.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_THIS = Path(__file__).resolve()
_REPO_ROOT = _THIS.parents[4]
HELPER = _REPO_ROOT / "zettelkasten" / "_system" / "scripts" / "lint_retired_doc_links.py"
LINT_SKILL = _REPO_ROOT / "integrations" / "claude-code" / "skills" / "minder-mem-lint" / "SKILL.md"
CLASS = "link-to-retired-engine-doc"

CONVENTIONS = "zettelkasten/_system/docs/CONVENTIONS.md"
ENGINE_MAP = "zettelkasten/_system/docs/ENGINE_MAP.md"
ARCHITECTURE = "zettelkasten/_system/docs/ARCHITECTURE.md"
MANIFEST = (
    "version: 1\n\nengine:\n  - zettelkasten/_system/docs/\n  - dev/\n\ntemplate:\n\n"
    "exclude:\n  - zettelkasten/1_projects/\n\nretired:\n"
    f"  - {CONVENTIONS}\n  - {ENGINE_MAP}\n  - {ARCHITECTURE}\n"
    "  - scripts/scheduler/record_telemetry.py\n"
)
MAP = (
    "# Map\n\n## Part kinds\n\nNot this table.\n\n"
    "## Retired engine documents\n\n"
    "| retired path | home(s) |\n|---|---|\n"
    f"| `{CONVENTIONS}` | `dev/writing.md`; `dev/review.md → Checks` |\n"
    f"| `{ENGINE_MAP}` | `dev/map.md` |\n\n"
    "## Afterwards\n\nAnother section.\n"
)


def _write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return p


class RetiredDocLinkTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "clone"
        self.base = self.repo / "zettelkasten"
        _write(self.repo, ".engine-manifest.yml", MANIFEST)
        _write(self.repo, "dev/map.md", MAP)
        _write(self.base, "_system/docs/SYSTEM_CONFIG.md", "# System config\n")
        _write(self.base, "1_projects/live-note.md", "# A live note\n")

    def _note(self, rel: str, body: str) -> None:
        _write(self.base, rel, "---\nid: x\n---\n" + body)

    def _run(self, *extra: str) -> list[dict]:
        self.assertTrue(HELPER.is_file(), f"{HELPER.relative_to(_REPO_ROOT)} is missing")
        before = {p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}
        res = subprocess.run([sys.executable, str(HELPER), "--root", str(self.base), *extra],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        after = {p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}
        self.assertEqual(before, after, "the helper writes nothing")
        events = [json.loads(line) for line in res.stdout.splitlines() if line.strip()]
        for event in events:
            self.assertEqual(event["class"], CLASS, event)
            self.assertIsInstance(event["new_homes"], list, event)
        return events

    def test_many_links_to_one_retired_doc_are_one_finding(self):
        self._note("1_projects/a.md", "See [[CONVENTIONS]].\nAnd [[CONVENTIONS|the rules]].\n")
        self._note("2_areas/b.md", "Per [[CONVENTIONS#Enforcement]] and [[_system/docs/CONVENTIONS]].\n")
        self._note("_records/observations/c.md",
                   "Read [the conventions](../../_system/docs/CONVENTIONS.md).\n")
        events = self._run()
        self.assertEqual(len(events), 1, events)
        event = events[0]
        self.assertEqual(event["doc"], CONVENTIONS)
        sources = event["sources"]
        self.assertEqual(len(sources), 4, sources)
        self.assertEqual(len(sources), len(set(sources)), sources)
        for rel in ("1_projects/a.md", "2_areas/b.md", "_records/observations/c.md"):
            self.assertTrue(any(s.startswith(rel + ":") for s in sources), (rel, sources))
        self.assertIn("1_projects/a.md:5", sources)

    def test_the_homes_come_from_the_map_table(self):
        self._note("1_projects/a.md", "[[CONVENTIONS]] [[ENGINE_MAP]] [[ARCHITECTURE]]\n")
        homes = {e["doc"]: e["new_homes"] for e in self._run()}
        self.assertEqual(homes, {
            CONVENTIONS: ["dev/writing.md", "dev/review.md → Checks"],
            ENGINE_MAP: ["dev/map.md"],
            ARCHITECTURE: [],              # no row: the composition rule reds that, lint reports it
        })

    def test_one_finding_per_retired_doc(self):
        self._note("1_projects/a.md", "[[CONVENTIONS]] and [[ENGINE_MAP]].\n")
        self._note("1_projects/b.md", "[[ENGINE_MAP]] again.\n")
        events = self._run()
        self.assertEqual(sorted(e["doc"] for e in events), [CONVENTIONS, ENGINE_MAP])

    def test_a_link_that_resolves_in_the_base_is_not_reported(self):
        """The owner's own note may carry a retired doc's stem; a link to it is live."""
        self._note("1_projects/ARCHITECTURE.md", "# My own architecture note\n")
        self._note("1_projects/a.md", "[[ARCHITECTURE]]\n")
        self.assertEqual(self._run(), [])

    def test_a_broken_link_to_anything_else_is_not_this_class(self):
        """SIBLING: an ordinary broken link stays Scan A.1's `link-broken-*`."""
        self._note("1_projects/a.md", "[[no-such-note]] and [x](../nowhere.md)\n")
        self.assertEqual(self._run(), [])

    def test_live_links_are_not_reported(self):
        self._note("1_projects/a.md", "[[live-note]] and [[SYSTEM_CONFIG]]\n")
        self.assertEqual(self._run(), [])

    def test_a_retired_path_that_is_not_a_document_is_not_this_class(self):
        self._note("1_projects/a.md", "[[record_telemetry]]\n")
        self.assertEqual(self._run(), [])

    def test_a_runtimes_files_are_linked_by_their_path_in_the_repository_only(self):
        """Their bare names, and the same path in a home folder, are other files."""
        _write(self.repo, ".engine-manifest.yml", MANIFEST + "  - .claude/CLAUDE.md\n"
               "  - integrations/claude-code/commands/minder/mem/search.md\n")
        _write(self.repo, "dev/map.md", MAP.replace(
            "\n## Afterwards", "| `.claude/CLAUDE.md` | `AGENTS.md` |\n\n## Afterwards").replace(
            "`dev/map.md` |\n\n|", "`dev/map.md` |\n|"))
        self._note("1_projects/a.md", "[[CLAUDE]], [[search]] and [mine](~/.claude/CLAUDE.md).\n")
        self.assertEqual(self._run(), [])
        self._note("1_projects/a.md", "[the entry](.claude/CLAUDE.md)\n")
        self.assertEqual([event["new_homes"] for event in self._run()], [["AGENTS.md"]])

    def test_no_link_no_output(self):
        self.assertEqual(self._run(), [])

    def test_the_repo_option_reads_another_clones_manifest(self):
        """`--repo` reads the OTHER clone's record — its manifest and its homes
        table — and never this base's parent: only the other clone's retired
        document is reported, with the home the other clone's table gives it."""
        other = Path(self._tmp.name) / "elsewhere"
        _write(other, ".engine-manifest.yml",
               "version: 1\n\nengine:\n\ntemplate:\n\nexclude:\n\nretired:\n"
               "  - zettelkasten/5_meta/OLD_DOC.md\n")
        _write(other, "dev/map.md",
               "# Map\n\n## Retired engine documents\n\n| retired path | home(s) |\n|---|---|\n"
               "| `zettelkasten/5_meta/OLD_DOC.md` | `dev/elsewhere.md` |\n")
        self._note("1_projects/a.md", "[[OLD_DOC]] and [[CONVENTIONS]]\n")
        events = self._run("--repo", str(other))
        self.assertEqual([(e["doc"], e["new_homes"]) for e in events],
                         [("zettelkasten/5_meta/OLD_DOC.md", ["dev/elsewhere.md"])])

    def test_the_decision_log_names_its_new_home(self):
        """Against this repository's own manifest: the log moved to `dev/decisions.md`."""
        self._note("1_projects/a.md", "History lives in [[DECISION_LOG]].\n")
        events = self._run("--repo", str(_REPO_ROOT))
        found = [e for e in events if e["doc"] == "zettelkasten/5_meta/DECISION_LOG.md"]
        self.assertEqual(len(found), 1, events)
        self.assertEqual(found[0]["new_homes"], ["dev/decisions.md"])


class UnreadableHomesTableTests(unittest.TestCase):
    """[PR2-review digest #3] An unreadable homes table is not "no home recorded".

    `new_homes: []` means one thing: the table was read and holds no row for the
    document (lint tells the owner "the engine recorded no home"). A clone whose
    `dev/map.md` is absent, or whose `## Retired engine documents` table cannot
    be read, has not answered that question at all — so the helper says it
    could not run, by the result protocol every check speaks (`0` green, `1`
    red, `2` could not run with the reason on stderr: the header of
    `scripts/lib/invariants.py`; `dev/scripts.md → Fail loudly`), and no event
    it prints claims an empty home list. The sibling — a readable table with no
    row for a linked document keeping `new_homes: []` at exit 0 — is
    `RetiredDocLinkTests.test_the_homes_come_from_the_map_table`.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "clone"
        self.base = self.repo / "zettelkasten"
        _write(self.repo, ".engine-manifest.yml", MANIFEST)
        _write(self.base, "1_projects/a.md", "---\nid: x\n---\nSee [[CONVENTIONS]].\n")

    def _assert_could_not_run(self) -> None:
        res = subprocess.run([sys.executable, str(HELPER), "--root", str(self.base)],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 2,
                         f"an unreadable homes table must read as could-not-run, got exit "
                         f"{res.returncode}:\n{res.stdout}{res.stderr}")
        self.assertIn("dev/map.md", res.stderr, res.stderr)
        for line in res.stdout.splitlines():
            if line.strip():
                self.assertNotEqual(json.loads(line).get("new_homes"), [],
                                    f"an event claims no home was recorded: {line}")

    def test_absent_map_is_could_not_run(self):
        self._assert_could_not_run()

    def test_map_without_the_retired_documents_section_is_could_not_run(self):
        _write(self.repo, "dev/map.md", "# Map\n\n## Part kinds\n\nNo retired table here.\n")
        self._assert_could_not_run()

    def test_retired_documents_table_without_its_columns_is_could_not_run(self):
        _write(self.repo, "dev/map.md",
               "# Map\n\n## Retired engine documents\n\n| path | where |\n|---|---|\n"
               f"| `{CONVENTIONS}` | `dev/writing.md` |\n")
        self._assert_could_not_run()

    def test_undecodable_map_is_could_not_run(self):
        path = self.repo / "dev" / "map.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"# Map\n\n## Retired engine documents\n\n\xff\xfe\xfa not utf-8\n")
        self._assert_could_not_run()

    def test_absent_map_says_the_clone_lacks_the_record(self):
        """[PR2-review addendum J] The message says the record is missing from the
        clone, not that the engine recorded no home for the document."""
        res = subprocess.run([sys.executable, str(HELPER), "--root", str(self.base)],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertIn("dev/map.md", res.stderr, res.stderr)
        self.assertNotIn("no home", res.stderr.lower(), res.stderr)
        self.assertNotIn("recorded no", res.stderr.lower(), res.stderr)

    def test_unreadable_map_with_no_retired_doc_link_is_green(self):
        """[PR2-review ruling 3] SIBLING: no note links a retired document, so the
        homes table was never needed — nothing found, exit 0."""
        _write(self.base, "1_projects/a.md", "---\nid: x\n---\nNo retired link here.\n")
        res = subprocess.run([sys.executable, str(HELPER), "--root", str(self.base)],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.strip(), "", res.stdout)


class MissingManifestTests(unittest.TestCase):
    """[PR2-review addendum J, ruling 3] Without the clone's manifest the helper
    cannot know which documents retired: could not run (exit 2, the reason on
    stderr naming the manifest) — whether or not any note holds such a link."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "clone"
        self.base = self.repo / "zettelkasten"
        _write(self.repo, "dev/map.md", MAP)

    def _run(self) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(HELPER), "--root", str(self.base)],
                              capture_output=True, text=True, encoding="utf-8")

    def test_no_manifest_with_a_link_is_could_not_run(self):
        _write(self.base, "1_projects/a.md", "---\nid: x\n---\nSee [[CONVENTIONS]].\n")
        res = self._run()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(".engine-manifest.yml", res.stderr, res.stderr)

    def test_no_manifest_without_a_link_is_could_not_run(self):
        _write(self.base, "1_projects/a.md", "---\nid: x\n---\nNothing retired here.\n")
        res = self._run()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(".engine-manifest.yml", res.stderr, res.stderr)

    def test_with_the_manifest_and_no_link_is_green(self):
        """SIBLING: the manifest is present and no note links a retired document."""
        _write(self.repo, ".engine-manifest.yml", MANIFEST)
        _write(self.base, "1_projects/a.md", "---\nid: x\n---\nNothing retired here.\n")
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class LintSkillWiringTests(unittest.TestCase):
    """Scan A.1 knows the class; the lint program asks the helper (`test_lint_scans.py`)."""

    def setUp(self):
        self.text = LINT_SKILL.read_text(encoding="utf-8")

    def _a1(self) -> str:
        start = self.text.index("**A.1 Broken wikilinks.**")
        return self.text[start:self.text.index("**A.2", start)]

    def test_scan_a1_names_the_class(self):
        self.assertIn(CLASS, self._a1())

    def test_the_class_is_a_listed_clarification_type(self):
        types = Path(__file__).resolve().parents[2] / "docs/clarifications.md"
        listed = [line for line in types.read_text(encoding="utf-8").splitlines()
                  if line.startswith("|") and f"`{CLASS}`" in line.split("|")[1]]
        self.assertEqual(len(listed), 1, listed)


if __name__ == "__main__":
    unittest.main()
