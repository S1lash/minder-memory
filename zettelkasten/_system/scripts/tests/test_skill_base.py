"""Which base a skill works on, and what the skills that run from any folder say about it.

A skill called from another folder writes into the base it is told, never into the
repository it happens to stand in. The scripts' half is run here; the skills' half is
their text, and how a session follows it is the behavioural suite's question.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SKILLS = REPO / "integrations/skills"
SCRIPTS = Path(__file__).resolve().parents[1]
BUFFER = "_system/state/principle-candidates.jsonl"

ANYWHERE = ("search", "recap", "capture-candidate", "check-decision")
WRITERS = ("capture-candidate", "check-decision")
CALLERS = ("process", "lint", "maintain", "agent-lens", "resolve-clarifications", "role-add")

# What the search procedure looks through, and the frontmatter it filters by.
SEARCHED = (
    "3_resources/people/PEOPLE.md", "1_projects/PROJECTS.md",
    "_system/registries/TAGS.md", "_system/registries/CONCEPTS.md",
    "_system/registries/CONCEPT_NAMING.md", "_system/registries/DOMAINS.md",
    "_system/registries/AUDIENCES.md", "_system/views/INDEX.md", "_system/views/HUB_INDEX.md",
    "_records/meetings/", "_records/observations/",
    "1_projects/", "2_areas/", "3_resources/", "4_archive/", "5_meta/mocs/", "_sources/",
    "_system/TASKS.md", "_system/CALENDAR.md",
)
FRONTMATTER = ("people", "projects", "tags", "domains", "types", "concepts", "audience_tags",
               "is_sensitive", "origin")


def skill(name: str) -> str:
    return (SKILLS / f"minder-mem-{name}/SKILL.md").read_text(encoding="utf-8")


def body(name: str) -> str:
    return skill(name).split("\n---\n", 1)[1]


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


class ScriptBaseTests(unittest.TestCase):
    """The scripts the writing skills call, as they call them, from a repository that is no base."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.live, self.copy = self.base("live"), self.base("copy")
        self.elsewhere = self.tmp / "other repo"
        (self.elsewhere / "zettelkasten").mkdir(parents=True)
        home = self.tmp / "home/.claude"
        home.mkdir(parents=True)
        (home / "CLAUDE.md").write_text(f"**Minder Memory base:** `{self.live}/`\n",
                                        encoding="utf-8")

    def base(self, name: str, manifest: bool = True) -> Path:
        root = self.tmp / name
        scripts = root / "zettelkasten/_system/scripts"
        scripts.mkdir(parents=True)
        for script in ("append_candidate.py", "record_decision_run.py", "_common.py"):
            shutil.copy2(SCRIPTS / script, scripts / script)
        if manifest:
            (root / ".engine-manifest.yml").write_text("engine:\n", encoding="utf-8")
        return root / "zettelkasten"

    def script(self, scripts_of: Path, named: Path | None, name: str,
               *args: str) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith("MINDER_MEMORY_")}
        env.update(HOME=str(self.tmp / "home"), PYTHONDONTWRITEBYTECODE="1")
        if named is not None:
            env["MINDER_MEMORY_BASE"] = str(named)
        return subprocess.run(
            [sys.executable, str(scripts_of / "_system/scripts" / name), *args],
            cwd=str(self.elsewhere), env=env, capture_output=True, text=True, encoding="utf-8")

    def capture(self, scripts_of: Path, named: Path | None) -> subprocess.CompletedProcess:
        return self.script(
            scripts_of, named, "append_candidate.py",
            "--situation", "A longer window was chosen over a faster one.",
            "--suggested-type", "principle", "--suggested-domain", "work")

    def decide(self, scripts_of: Path, named: Path | None) -> subprocess.CompletedProcess:
        return self.script(
            scripts_of, named, "record_decision_run.py", "--kind", "run",
            "--run-id", "2026-01-02T03:04:05Z-0a1b2c3d", "--status", "ok",
            "--verdict", "no-match", "--situation", "A longer window or a faster one.")

    def lines(self, base: Path) -> int:
        buffer = base / BUFFER
        return len(buffer.read_text(encoding="utf-8").splitlines()) if buffer.is_file() else 0

    def test_a_folder_without_the_manifest_beside_it_is_refused(self):
        bare = self.base("bare", manifest=False)
        for named in (bare, self.elsewhere / "zettelkasten", self.tmp / "absent"):
            with self.subTest(named=named.parent.name):
                res = self.capture(self.live, named)
                self.assertNotEqual(res.returncode, 0, res.stdout)
                self.assertIn(str(named.resolve()), res.stderr)
                self.assertIn("install.sh apply", res.stderr)
                self.assertFalse((named / "_system/state").exists())
        self.assertEqual(self.lines(self.live), 0)

    def test_a_decision_is_not_recorded_in_a_folder_that_is_no_base(self):
        bare = self.base("bare", manifest=False)
        for named in (bare, self.elsewhere / "zettelkasten"):
            with self.subTest(named=named.parent.name):
                res = self.decide(self.live, named)
                self.assertNotEqual(res.returncode, 0, res.stdout)
                self.assertIn("install.sh apply", res.stderr)
                self.assertFalse((named / "_system/state").exists())
        res = self.decide(self.live, self.copy)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((self.copy / "_system/state/check-decision-runs.jsonl").is_file())

    def test_an_explicit_disposable_base_is_written_and_the_live_one_is_not(self):
        res = self.capture(self.copy, self.copy)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual((self.lines(self.copy), self.lines(self.live)), (1, 0))
        entry = json.loads((self.copy / BUFFER).read_text(encoding="utf-8"))
        self.assertEqual(entry["origin"], "personal")

    def test_with_no_base_named_a_script_works_on_its_own(self):
        res = self.capture(self.copy, None)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual((self.lines(self.copy), self.lines(self.live)), (1, 0))


class SkillTextTests(unittest.TestCase):

    def test_each_script_is_called_in_the_base_and_with_it(self):
        for name in WRITERS:
            text = skill(name)
            calls = [ln.strip() for ln in text.splitlines()
                     if re.search(r"\bpython3\b.*_system/scripts/", ln)]
            self.assertTrue(calls, name)
            for call in calls:
                with self.subTest(skill=name, call=call):
                    self.assertRegex(call, r'MINDER_MEMORY_BASE="<base>" python3 '
                                           r'"<base>/_system/scripts/\w+\.py"')
            self.assertNotIn("$MINDER_MEMORY_BASE", text)

    def test_check_decision_regenerates_the_views_of_that_base(self):
        text = skill("check-decision")
        self.assertIn('"<base>/_system/scripts/regen_all.py"', text)
        self.assertNotIn("/minder:mem:regen-constitution", text)

    def test_check_decision_opens_with_the_model_it_needs_on_every_runtime(self):
        before = flat(body("check-decision").split("> **Base.**")[0])
        for said in ("strong model", "Claude Code", "another runtime", "say so beside the verdict"):
            self.assertIn(said, before)
        self.assertNotIn("write nothing", before)

    def test_a_skill_that_calls_one_of_them_names_its_own_repositorys_base(self):
        for name in CALLERS:
            with self.subTest(skill=name):
                self.assertRegex(flat(skill(name)), r"this repository's `zettelkasten/`")

    def test_the_other_scripts_call_names_it_too(self):
        call = re.search(r"^.*append_candidate\.py.*$", skill("maintain"), re.M).group(0)
        self.assertRegex(call, r'MINDER_MEMORY_BASE="[^"$]+/zettelkasten" python3 ')

    def test_the_search_procedure_is_whole(self):
        text = skill("search")
        self.assertEqual([p for p in SEARCHED if f"`{p}`" not in text], [])
        self.assertEqual([f for f in FRONTMATTER if f"`{f}:`" not in text], [])

    def test_search_and_recap_run_in_any_runtime(self):
        for name in ("search", "recap"):
            with self.subTest(skill=name):
                text = skill(name)
                self.assertNotIn("$ARGUMENTS", text)
                self.assertNotIn("{{", text)
                self.assertIn("What was asked", text)
        self.assertNotIn("Claude Code CLI session", skill("recap"))
        self.assertRegex(skill("recap"), r"(?m)^\*\*Source\*\*: .*runtime")


if __name__ == "__main__":
    unittest.main()
