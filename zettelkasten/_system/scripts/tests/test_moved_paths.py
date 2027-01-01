"""The table of moved names, the one question asked of it, and those who ask.

A clone holds the old names, the new ones, or both. `resolve` says where to read: the new place
when it stands in this clone, else the old one.
"""

from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ._install_fixture import REPO, InstallCase, clean_env, git, write

sys.path.insert(0, str(REPO / "scripts"))

OLD_SKILLS, NEW_SKILLS = "integrations/claude-code/skills", "integrations/skills"
OLD_PROMPTS, NEW_PROMPTS = "integrations/claude-code/scheduler-prompts", "integrations/scheduler"
SAVE, PROMPT = "minder-mem-save", "lint-nightly.md"

# Written out on purpose: the table is closed, and a name added or lost shows here.
SKILL_NAMES = """
    agent-lens agent-lens-add bootstrap capture-candidate check-decision content lint maintain
    person-add process regen-constitution resolve-clarifications role-add role-ask role-edit
    role-list roles save source-add sync-data update
""".split()
PROMPT_FILES = ("README.md", "agent-lens-nightly.md", "content-tick.md", "lint-nightly.md",
                "process-scheduled.md", "roles-nightly.md")
TABLE = {**{f"{OLD_SKILLS}/minder-mem-{n}": f"{NEW_SKILLS}/minder-mem-{n}" for n in SKILL_NAMES},
         **{f"{OLD_PROMPTS}/{n}": f"{NEW_PROMPTS}/{n}" for n in PROMPT_FILES}}


def ownership():
    return importlib.import_module("lib.ownership")


class TableTests(unittest.TestCase):

    def test_the_table_is_the_closed_list_of_old_names(self):
        self.assertEqual(len(TABLE), 27)
        self.assertEqual(dict(ownership().MOVED), TABLE)

    def test_no_new_place_is_itself_an_old_name(self):
        moved = ownership().MOVED
        self.assertEqual(set(moved) & set(moved.values()), set())


class ResolveTests(unittest.TestCase):

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)

    def resolve(self, rel: str) -> str:
        return ownership().resolve(self.root, rel)

    def test_the_new_place_when_it_stands_in_the_clone(self):
        for old, new in (((f"{OLD_SKILLS}/{SAVE}"), f"{NEW_SKILLS}/{SAVE}"),
                         (f"{OLD_PROMPTS}/{PROMPT}", f"{NEW_PROMPTS}/{PROMPT}")):
            with self.subTest(old):
                write(self.root, f"{old}/SKILL.md" if "skills" in old else old, "old\n")
                self.assertEqual(self.resolve(old), old, "only the old one stands here")
                write(self.root, f"{new}/SKILL.md" if "skills" in new else new, "new\n")
                self.assertEqual(self.resolve(old), new)

    def test_a_path_below_a_moved_name_keeps_its_tail(self):
        write(self.root, f"{NEW_SKILLS}/{SAVE}/SKILL.md", "new\n")
        self.assertEqual(self.resolve(f"{OLD_SKILLS}/{SAVE}/SKILL.md"),
                         f"{NEW_SKILLS}/{SAVE}/SKILL.md")

    def test_the_new_spelling_leads_to_the_old_place_where_only_that_stands(self):
        """Texts of the release name the new place, and a clone may not have it yet."""
        write(self.root, f"{OLD_SKILLS}/{SAVE}/SKILL.md", "old\n")
        self.assertEqual(self.resolve(f"{NEW_SKILLS}/{SAVE}/SKILL.md"),
                         f"{OLD_SKILLS}/{SAVE}/SKILL.md")

    def test_each_name_answers_for_itself(self):
        write(self.root, f"{NEW_SKILLS}/{SAVE}/SKILL.md", "new\n")
        lint = f"{OLD_SKILLS}/minder-mem-lint"
        write(self.root, f"{lint}/SKILL.md", "old\n")
        self.assertEqual(self.resolve(lint), lint)

    def test_any_other_path_comes_back_as_it_was(self):
        for rel in ("docs/a.md", "integrations/claude-code/install.sh",
                    f"{OLD_SKILLS}/minder-mem-later", f"{OLD_SKILLS}/{SAVE}-of-mine",
                    f"{NEW_SKILLS}/minder-mem-later/references"):
            with self.subTest(rel):
                write(self.root, rel.replace(OLD_SKILLS, NEW_SKILLS) + "/x.md", "x\n")
                self.assertEqual(self.resolve(rel), rel)


class EnsureSkillsTests(InstallCase):
    """The repair before a tick copies a skill from where its source stands."""

    def repaired(self) -> str:
        res = subprocess.run(["bash", "scripts/scheduler/ensure-skills.sh", "--repair"],
                             cwd=str(self.clone), capture_output=True, text=True,
                             encoding="utf-8", env=clean_env(self.user))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        entry = self.clone / ".claude/skills" / SAVE / "SKILL.md"
        self.assertTrue(entry.is_file(), "the skill does not load")
        return entry.read_text(encoding="utf-8")

    def test_from_the_old_place_before_the_move(self):
        write(self.clone, f"{OLD_SKILLS}/{SAVE}/SKILL.md", "old\n")
        self.assertEqual(self.repaired(), "old\n")

    def test_from_the_new_place_after_it(self):
        write(self.clone, f"{OLD_SKILLS}/{SAVE}/SKILL.md", "my edit\n")
        write(self.clone, f"{NEW_SKILLS}/{SAVE}/SKILL.md", "new\n")
        self.assertEqual(self.repaired(), "new\n")

    def test_a_skill_that_never_had_an_old_name(self):
        shutil.rmtree(self.clone / OLD_SKILLS)
        write(self.clone, f"{NEW_SKILLS}/{SAVE}/SKILL.md", "new\n")
        self.assertEqual(self.repaired(), "new\n")


class PrintedPathTests(unittest.TestCase):
    """What a run prints for its agent to open must be there in this clone."""

    def setUp(self):
        from . import run_steps_fixtures as rsf  # noqa: PLC0415 — builds on first import
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve() / "work"
        self.rsf = rsf

    def printed(self, spelled: str, *places: str) -> str:
        rsf = self.rsf
        shutil.rmtree(self.root, ignore_errors=True)
        pointer = f"../{spelled}/minder-mem-lint/SKILL.md → Scan A"
        rsf.build_tree(self.root, "zettelkasten", rsf.small_registry(
            rsf.step("A.1"), dict(rsf.step("A.2"), do=pointer)))
        for place in places:
            write(self.root, f"{place}/minder-mem-lint/SKILL.md", "## Scan A\n")
        inst = rsf.Instance(self.root)
        inst.begin_scans(A_1="done")
        said = inst.steps("verify", "lint").stdout
        return next(line for line in said.splitlines() if line.startswith("  do: "))[len("  do: "):]

    def test_a_step_is_pointed_at_where_the_skill_stands(self):
        old, new = (f"../{p}/minder-mem-lint/SKILL.md → Scan A" for p in (OLD_SKILLS, NEW_SKILLS))
        for spelled in (OLD_SKILLS, NEW_SKILLS):
            with self.subTest(spelled=spelled, clone="before"):
                self.assertEqual(self.printed(spelled, OLD_SKILLS), old)
            with self.subTest(spelled=spelled, clone="after"):
                self.assertEqual(self.printed(spelled, OLD_SKILLS, NEW_SKILLS), new)

    def held(self, *places: str) -> str:
        """The message that holds a run whose work is not delivered."""
        shutil.rmtree(self.root, ignore_errors=True)
        self.rsf.build_tree(self.root, "zettelkasten", None)
        for place in places:
            write(self.root, f"{place}/{PROMPT}", "# lint\n")
        code = ("import sys; sys.path.insert(0, '.claude/hooks'); import tick_guard; "
                "print(tick_guard.reason_for({'tag': 'scheduler/lint', 'state': 'open'}))")
        res = subprocess.run([sys.executable, "-c", code], cwd=str(self.root), text=True,
                             capture_output=True, encoding="utf-8",
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_a_held_run_is_sent_to_the_prompt_that_stands_there(self):
        self.assertIn(f"{OLD_PROMPTS}/{PROMPT}", self.held(OLD_PROMPTS))
        said = self.held(OLD_PROMPTS, NEW_PROMPTS)
        self.assertIn(f"{NEW_PROMPTS}/{PROMPT}", said)
        self.assertNotIn(OLD_PROMPTS, said)


class OwnerSpaceTests(unittest.TestCase):
    """The owner's own entry lines beside the engine's `AGENTS.md` are no drift of the engine."""

    def labels(self, *paths: str) -> dict:
        res = subprocess.run([sys.executable, str(REPO / "scripts/scheduler/_classify_paths.py")],
                             input="".join(f"{p}\n" for p in paths), capture_output=True,
                             text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stderr)
        return {path: label for label, path in
                (line.split("\t", 1) for line in res.stdout.splitlines())}

    def test_the_local_entry_is_the_owners_and_its_neighbours_are_not(self):
        self.assertEqual(self.labels("AGENTS.local.md", "AGENTS.md", "docs/AGENTS.local.md",
                                     "AGENTS.local.md.orig"),
                         {"AGENTS.local.md": "OUTSIDE_OWNER", "AGENTS.md": "ENGINE",
                          "docs/AGENTS.local.md": "ENGINE", "AGENTS.local.md.orig": "ENGINE"})


class SourceTreeTests(unittest.TestCase):
    """In the repository the engine is written in, an old name is one link to the new place."""

    def setUp(self):
        if not (REPO / "maintainer").is_dir():
            self.skipTest("a released tree holds real files at the old names")

    def test_every_old_name_is_a_link_to_a_real_source(self):
        listed = git(REPO, "ls-files", "-s", "--", OLD_SKILLS, OLD_PROMPTS).stdout.splitlines()
        self.assertEqual({line.split("\t")[1]: line.split(" ")[0] for line in listed},
                         {old: "120000" for old in TABLE})
        for old, new in TABLE.items():
            self.assertTrue(os.path.samefile(REPO / old, REPO / new), old)
            self.assertFalse((REPO / new).is_symlink(), new)

    def test_the_discovery_folder_links_to_the_new_place(self):
        for name in SKILL_NAMES:
            entry = REPO / ".claude/skills" / f"minder-mem-{name}"
            self.assertEqual(os.readlink(entry), f"../../{NEW_SKILLS}/minder-mem-{name}")


if __name__ == "__main__":
    unittest.main()
