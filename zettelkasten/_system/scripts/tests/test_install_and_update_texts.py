"""The tables, texts and declarations that move with the installer and the update."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

from ._install_fixture import HOT, REPO, InstallCase, clean_env, git, write

SKILLS = REPO / "integrations/claude-code/skills"
PEOPLE_TEMPLATE = "zettelkasten/3_resources/people/PEOPLE.template.md"
PEOPLE = "zettelkasten/3_resources/people/PEOPLE.md"
HISTORY = "zettelkasten/_system/registries/spec-sections-history.json"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def fenced(markdown: str) -> str:
    return "\n".join(re.findall(r"^```(?:bash|sh)?\n(.*?)^```", markdown, re.M | re.S))


class TablesTests(unittest.TestCase):

    def table(self, name: str) -> str:
        """The table as it prints: its rows are the implementer's shape."""
        res = subprocess.run(
            [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
             "from install import tables; print(repr(getattr(tables, sys.argv[2])))",
             str(REPO / "scripts"), name], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_every_global_file_has_a_row(self):
        table = self.table("GLOBAL_FILES")
        rules = [p.name for p in (REPO / "integrations/claude-code/rules").glob("*.md")]
        self.assertTrue(rules)
        self.assertEqual([n for n in {*rules, *HOT} if n not in table], [])

    def test_the_runtimes_are_the_ones_the_page_shows(self):
        table, page = self.table("RUNTIMES"), text(REPO / "docs/runtimes.md")
        for runtime, status in (("claude-code", "installed"), ("codex", "installed")):
            self.assertIn(runtime, table)
            self.assertIn(status, table)
            self.assertRegex(page, rf"(?mi)^\|.*\b{runtime}\b.*\b{status}\b")

    def test_the_pending_rows_of_verify_are_active(self):
        res = subprocess.run([sys.executable, str(REPO / "scripts/verify.py"), "--list"],
                             capture_output=True, text=True, encoding="utf-8")
        for row in ("global-table", "runtimes-table", "stale-stamps", "portability-bare-python"):
            self.assertRegex(res.stdout, rf"(?m)^\s*{row}\s+active\b")


class UpdateSkillTests(unittest.TestCase):

    def test_its_commands_come_in_the_one_order(self):
        commands = fenced(text(SKILLS / "minder-mem-update/SKILL.md"))
        commands = re.sub(r".*run_migrations\.py --inventory.*", "", commands)
        places = [(name, commands.find(name)) for name in (
            "landing.py plan", "landing.py land", "seed.sh --refresh-help", "run_migrations.py",
            "spec_sections.py", "install.sh --if-present", "install.sh check", "check_update.py")]
        self.assertEqual([n for n, at in places if at < 0], [], "not run by the skill")
        self.assertEqual([n for n, _ in places], [n for n, _ in sorted(places, key=lambda p: p[1])])

    def test_it_empties_no_folder_and_does_not_leave_at_an_equal_version(self):
        skill = text(SKILLS / "minder-mem-update/SKILL.md")
        self.assertNotIn("rm -rf .claude/skills", skill)
        self.assertNotRegex(skill, r"already current.*exit 0")
        self.assertIn("already current", skill)

    def step(self, number: str) -> str:
        skill = text(SKILLS / "minder-mem-update/SKILL.md")
        return skill.split(f"\n### Step {number} ", 1)[1].split("\n### ", 1)[0]

    def test_each_answer_of_the_first_menu_says_what_it_skips(self):
        prose = re.sub(r"(?ms)^```.*?^```$", "", self.step("3"))
        for answer in ("[m]", "[f]", "[n]"):
            said = [part for part in re.split(r"\n\n|\n(?=[-|])", prose) if answer in part]
            self.assertTrue(any(re.search(r"[Ss]kip|[Ss]tep|leaves", part) for part in said),
                            f"{answer} does not say what it skips")

    def test_a_plan_that_fails_has_a_row(self):
        rows = [ln for ln in self.step("1").splitlines() if ln.startswith("|")]
        self.assertTrue(any("`plan`" in ln and re.search(r"exit|fail", ln) for ln in rows), rows)

    def test_sync_data_checks_the_wiring(self):
        self.assertIn("install.sh check", fenced(text(SKILLS / "minder-mem-sync-data/SKILL.md")))

    def test_the_check_is_already_allowed(self):
        allowed = json.loads(text(REPO / ".claude/settings.json"))["permissions"]["allow"]
        self.assertTrue(any("integrations/claude-code/install.sh" in a and "*" in a
                            for a in allowed), "running the check would ask for permission")


class SmallTextsTests(unittest.TestCase):

    def test_bootstrap_names_where_soul_comes_from(self):
        skill = text(SKILLS / "minder-mem-bootstrap/SKILL.md")
        about = yaml.safe_load(skill.split("---")[1])["description"]
        self.assertIn("describe-me", about)
        self.assertIn("SOUL.md", about)
        self.assertNotIn("~/.claude/CLAUDE.md", about)

    def test_a_direct_update_repairs_the_script_first(self):
        page = text(REPO / "docs/upstream-sync.md")
        direct = page[page.index("## Routine sync (script"):].split("\n## ")[0]
        self.assertRegex(direct, r"(?is)--self-heal[^.]*\bfirst\b|\bfirst\b[^.]*--self-heal")

    def test_the_upgrade_page_names_the_folder_the_block_imports(self):
        row = [ln for ln in text(REPO / "docs/upgrade-1.0.0.md").splitlines()
               if ln.startswith("| 4 |")]
        self.assertEqual(len(row), 1)
        self.assertIn("@~/.claude/minder-memory/minder-memory.md", row[0])
        self.assertNotIn("~/.claude/rules/", row[0])


class PeopleRegistryTests(InstallCase):
    """The engine's prose in `PEOPLE.md` is kept current; the rows are the owner's."""

    CHANGES = (("Kept in its own section, separate from the general table,",
                "It has a section of its own, apart from the general table,"),
               ("Ordered by `Mentions` descending, then by ID",
                "Sorted by `Mentions` descending, then by ID"))
    ROWS = (("| _(seeded by `/minder:mem:bootstrap`)_ | | | |",
             "| jane-doe | Jane Doe | owner | — |"),
            ("| _(empty)_ | | | | | | |\n",
             "| john-doe | John Doe | engineer | Example | — | 3 | 2026-01-02 |\n"))

    @unittest.skipUnless((REPO / PEOPLE_TEMPLATE).is_file(), "the template is not in a user's clone")
    def setUp(self):
        super().setUp()
        self.template = text(REPO / PEOPLE_TEMPLATE)
        live = self.template.replace("REPLACE_WITH_DATE", "2026-01-02")
        for empty, row in self.ROWS:
            self.assertIn(empty, live)
            live = live.replace(empty, row, 1)
        self.live = live
        listed = text(self.clone / ".engine-manifest.yml").replace(
            "template: []", f"template:\n  - {PEOPLE_TEMPLATE}")
        write(self.clone, ".engine-manifest.yml", listed)
        write(self.clone, HISTORY, (REPO / HISTORY).read_bytes())
        write(self.clone, PEOPLE, live)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "people")
        upstream = self.tmp / "upstream"
        shutil.copytree(self.clone, upstream, symlinks=True)
        newer = self.template
        for old, new in self.CHANGES:
            self.assertIn(old, newer)
            newer = newer.replace(old, new)
        write(upstream, PEOPLE, newer)
        git(upstream, "commit", "-qam", "newer prose")
        git(self.clone, "fetch", "-q", str(upstream), "main:refs/remotes/upstream/main")

    def apply(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.clone / "scripts/lib/spec_sections.py"), "--apply",
             "--template-ref", "upstream/main"], cwd=str(self.clone), capture_output=True,
            text=True, encoding="utf-8", env=clean_env(self.user))

    def test_the_prose_above_the_tables_follows_the_engine(self):
        res = self.apply()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        now = text(self.clone / PEOPLE)
        for old, new in self.CHANGES:
            self.assertIn(new, now)
            self.assertNotIn(old, now)
        for _, row in self.ROWS:
            self.assertIn(row, now)
        self.assertIn("**Last Updated:** 2026-01-02", now)

    def test_a_line_the_owner_edited_is_refused_and_named(self):
        edited = self.live.replace("Ordered by `Mentions` descending", "My people, by `Mentions`")
        write(self.clone, PEOPLE, edited)
        res = self.apply()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("PEOPLE.md", res.stdout + res.stderr)
        self.assertIn("## People", res.stdout + res.stderr)
        self.assertIn("My people, by `Mentions`", text(self.clone / PEOPLE))


if __name__ == "__main__":
    unittest.main()
