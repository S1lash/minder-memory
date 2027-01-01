"""Migration 039: the move is finished, or it asks for the one run that finishes it.

The text that runs a first update walks the manifest the clone had, so it brings no folder that
manifest does not name. While landing the installed release would still change a file here, the
migration exits non-zero and asks, in the form that text obeys, for a command to run after the
commit; the tests run the command exactly as it is printed. The one thing it writes is a skill of
the owner's that the last commit holds and that text took off the disk.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import unittest
from pathlib import Path
from typing import Sequence

from ._install_fixture import git, write
from ._landing_fixture import _commit
from ._move_fixture import (DISCOVERY, HOME, LINT, NEW_PROMPTS, NEW_SKILLS, OLD_SKILLS, PROMPT,
                            RETIRED, SAVE, SHALLOW, TEMPLATE, MoveCase)

OWN = f"{DISCOVERY}/my-skill/SKILL.md"
BROUGHT = f"{DISCOVERY}/minder-mem-later/SKILL.md"      # a name a later commit of the engine ships
NEW_FILES = (f"{NEW_SKILLS}/{SAVE}/SKILL.md", f"{NEW_PROMPTS}/{PROMPT}", HOME)


class Migration039Tests(MoveCase):
    # Literal: the coverage gate reads this out of the syntax tree.
    NAME = "039-finish-the-move.sh"

    def _run(self, *, restores: Sequence[str] = (), **env: str) -> subprocess.CompletedProcess:
        """The migration alone; whatever it answers, it writes nothing but `restores`."""
        before = self.state()
        self.assertTrue(self.exists(f"scripts/migrations/{self.NAME}"),
                        f"there is no scripts/migrations/{self.NAME}")
        res = subprocess.run(["bash", f"scripts/migrations/{self.NAME}"], cwd=str(self.clone),
                             capture_output=True, text=True, encoding="utf-8",
                             env=self.env(**env))
        after = self.state()
        self.assertEqual({p for p in after["files"] if p not in before["files"]}, set(restores))
        for rel in restores:
            del after["files"][rel]
        self.assertEqual(after, before, "it wrote something")
        return res

    def assertComplete(self) -> None:
        res = self._run()
        said = res.stdout + res.stderr
        self.assertEqual(res.returncode, 0, said)
        self.assertNotIn("sync_engine.sh", said, "nothing is left to ask for")

    def assertAsks(self, **env: str) -> str:
        res = self._run(**env)
        said = res.stdout + res.stderr
        self.assertNotEqual(res.returncode, 0, said)
        self.asked(said)
        return said

    def finish(self) -> None:
        self.synced()
        self.commit("engine 1.9.0")

    def carry_out(self, said: str) -> None:
        """The agent does what was asked: the command as printed, after the commit."""
        res = subprocess.run(self.asked(said), cwd=str(self.clone), capture_output=True, text=True,
                             encoding="utf-8", env=self.env())
        self.assertEqual(res.returncode, 0, (res.stdout + res.stderr)[-3000:])

    def fetched(self, *paths: str) -> None:
        """The newest release is known here; `paths` of it are checked out."""
        git(self.clone, "fetch", "-q", "upstream", "main")
        if paths:
            git(self.clone, "checkout", "upstream/main", "--", *paths)

    # -- the first update --------------------------------------------------- #

    def test_after_a_first_update_the_command_it_prints_finishes_the_move(self):
        for kind in (self.kind, TEMPLATE, SHALLOW):
            with self.subTest(clone=kind):
                if kind != self.kind:
                    self.clone = self.make(kind)
                said = self.first_update()
                self.assertEqual(self.ledger(self.NAME), "partial")
                self.assertFalse(any(map(self.exists, NEW_FILES)))
                command = self.asked(said)
                self.commit("engine 1.9.0")
                res = subprocess.run(command, cwd=str(self.clone), capture_output=True, text=True,
                                     encoding="utf-8", env=self.env())
                self.assertEqual(res.returncode, 0, (res.stdout + res.stderr)[-3000:])
                for rel in NEW_FILES:
                    self.assertTrue(self.exists(rel), rel)
                self.assertFalse(self.exists(RETIRED))
                self.assertEqual(self.ledger(self.NAME), "applied")
                self.commit("the rest of it")
                self.assertComplete()

    def test_the_request_is_one_the_old_text_carries_out(self):
        """It collects a request to run a step, runs it after its commit, and saves the rest."""
        said = self.first_update()
        self.assertRegex(said, r"(?i)after the commit")
        self.assertRegex(said, r"(?i)in this session")
        self.assertIn("/minder:mem:save", said)
        self.assertLess(said.index("sync_engine.sh"), said.index("/minder:mem:save"))

    def test_it_asks_to_change_no_routine_before_the_second_run(self):
        """The new address of the prompts exists only after it."""
        said = self.first_update()
        self.assertFalse(self.exists(f"{NEW_PROMPTS}/{PROMPT}"))
        words = " ".join(said[said.index("[migration 039]"):].split())
        self.assertRegex(words, r"(?i)\b(no|not|nothing|never)\b[^.]*\b(routine|schedul)")

    def test_the_command_names_the_remote_and_branch_of_this_update(self):
        git(self.clone, "remote", "rename", "upstream", "engine")
        git(self.up, "branch", "-m", "main", "next")
        git(self.clone, "fetch", "-q", "engine", "next")
        git(self.clone, "checkout", "engine/next", "--", "scripts", ".engine-manifest.yml",
            "integrations/VERSION")
        command = self.asked(self.assertAsks(ENGINE_SYNC_REMOTE="engine",
                                             ENGINE_SYNC_BRANCH="next"))
        self.assertEqual(command[command.index("--remote") + 1], "engine")
        self.assertEqual(command[command.index("--branch") + 1], "next")

    # -- migrations run before the files arrive ------------------------------- #

    def migrations_only(self) -> str:
        """The old update text answered with `[m]`: `scripts/`, the inventory, the migrations."""
        self.fetched("scripts/")
        self.inventory("--dry-run", "--json")
        res = self.migrate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout + res.stderr

    def test_migrations_run_alone_do_not_close_it_and_the_full_update_finishes(self):
        for kind in (self.kind, TEMPLATE, SHALLOW):
            with self.subTest(clone=kind):
                if kind != self.kind:
                    self.clone = self.make(kind)
                self.migrations_only()
                self.assertEqual(self.read("integrations/VERSION"), "1.8.0\n")
                self.assertNotEqual(self.ledger(self.NAME), "applied",
                                    "closed before the release that moves anything was here")
                self.commit("migrations of the next release")
                self.assertIn(self.NAME, [row["name"] for row in
                                          self.inventory("--inventory")["ran"]])
                said = self.first_update()
                self.assertFalse(any(map(self.exists, NEW_FILES)))
                self.commit("engine 1.9.0")
                self.carry_out(said)
                for rel in NEW_FILES:
                    self.assertTrue(self.exists(rel), rel)
                self.assertEqual(self.ledger(self.NAME), "applied")

    def test_before_the_move_it_asks_for_nothing(self):
        """The release that is installed has all its files: there is no run to ask for."""
        self.assertNotIn("sync_engine.sh", self.migrations_only())

    # -- the owner's skills under `.claude/skills` ------------------------------ #

    def test_a_committed_skill_the_old_text_took_off_the_disk_comes_back(self):
        tool = f"{DISCOVERY}/my-skill/мой инструмент.sh"
        write(self.clone, OWN, "mine\n")
        write(self.clone, tool, "echo mine\n")
        self.commit("my skill")
        self.first_update(migrate=False)
        self.assertFalse(self.exists(OWN), "the old text empties this folder")
        res = self._run(restores=(OWN, tool))
        self.assertIn("my-skill", res.stdout + res.stderr)
        self.assertEqual((self.read(OWN), self.read(tool)), ("mine\n", "echo mine\n"))
        self.assertEqual(git(self.clone, "status", "--porcelain", "--",
                             f"{DISCOVERY}/my-skill").stdout, "", "it would enter the commit")

    @unittest.skipIf(os.name == "nt", "needs links and modes")
    def test_it_comes_back_with_its_mode_and_a_link_as_a_link(self):
        tool, link = f"{DISCOVERY}/my-skill/run.sh", f"{DISCOVERY}/my-link"
        write(self.clone, tool, "echo mine\n").chmod(0o755)
        write(self.clone, "zettelkasten/skill/SKILL.md", "mine\n")
        (self.clone / link).symlink_to("../../zettelkasten/skill")
        self.commit("my skills")
        self.first_update()
        self.assertTrue(os.access(self.clone / tool, os.X_OK), "it is not there, or cannot run")
        self.assertEqual(os.readlink(self.clone / link), "../../zettelkasten/skill")

    def test_a_skill_the_engine_shipped_and_dropped_does_not_come_back(self):
        """HEAD holds it too, and the manifest cannot tell: the releases' history does."""
        gone = f"{DISCOVERY}/{LINT}/SKILL.md"
        (self.up / gone).unlink()
        self.publish("one skill less")
        self.first_update(migrate=False)
        self.assertFalse(self.exists(gone))
        res = self._run()
        self.assertNotIn(f"{DISCOVERY}/{LINT}", res.stdout + res.stderr)

    def test_a_skill_the_owner_took_out_of_the_index_does_not_come_back(self):
        """`git rm` not committed yet is still the owner's word."""
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        self.first_update(migrate=False)
        git(self.clone, "rm", "-q", "-r", "--cached", "--ignore-unmatch", f"{DISCOVERY}/my-skill")
        res = self._run()
        self.assertFalse(self.exists(OWN), res.stdout + res.stderr)

    def test_a_skill_that_stands_there_is_not_written_over(self):
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        self.first_update(migrate=False)
        write(self.clone, OWN, "mine, and newer\n")
        self._run()

    def test_it_comes_back_in_the_text_that_stood_on_the_disk(self):
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        write(self.clone, OWN, "mine, and not committed yet\n")
        self.first_update(migrate=False)
        self._run(restores=(OWN,))
        self.assertEqual(self.read(OWN), "mine, and not committed yet\n")

    def test_a_copy_of_an_earlier_update_is_not_taken_for_the_text_committed_since(self):
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        write(self.clone, OWN, "a try\n")
        self.fetched("scripts/")
        self.inventory("--dry-run", "--json")       # that update went no further
        write(self.clone, OWN, "mine, and better\n")
        self.commit("my skill, better")
        self.first_update(migrate=False)
        self._run(restores=(OWN,))
        self.assertEqual(self.read(OWN), "mine, and better\n")

    def test_one_that_was_staged_and_never_committed_is_named_with_its_copy(self):
        write(self.clone, OWN, "mine\n")
        git(self.clone, "add", OWN)
        said = self.first_update()
        self.assertFalse(self.exists(OWN), "a draft would enter the engine's commit")
        self.assertIn("minder/kept", said)
        self.assertIn("my-skill", said)

    # -- the same skills, when the migrations run after the update's commit ------ #

    def files_only(self) -> None:
        """The old update text answered with `[f]`: its commit has dropped what it removed."""
        self.first_update(migrate=False)
        self.commit("engine 1.9.0")
        self.assertFalse(self.exists(OWN))

    def test_a_committed_skill_comes_back_after_the_updates_commit_too(self):
        for text in ("mine\n", "mine, and not committed yet\n"):
            with self.subTest(on_disk=text):
                shutil.rmtree(self.clone)
                self.clone = self.make(self.kind)
                write(self.clone, OWN, "mine\n")
                self.commit("my skill")
                write(self.clone, OWN, text)
                self.files_only()
                write(self.clone, "zettelkasten/note.md", "written since\n")
                self.commit("a note")
                for asked in (("--dry-run", "--json"), ("--inventory",)):
                    self.inventory(*asked)      # asked again, it still knows what stood before
                res = self._run(restores=(OWN,))
                self.assertEqual(self.read(OWN), text)
                self.assertIn("my-skill", res.stdout + res.stderr)

    def test_one_that_comes_back_after_that_commit_is_in_the_next_one(self):
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        self.files_only()
        self.synced()
        res = self.landing("commit", "--message", "engine")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.read(OWN), "mine\n")
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout, "")

    def test_a_removal_in_a_commit_of_the_owners_own_stays_one(self):
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        self.fetched("scripts/")
        self.inventory("--dry-run", "--json")
        git(self.clone, "rm", "-q", OWN)
        self.commit("without it")
        self.synced()
        self.assertFalse(self.exists(OWN))

    def test_nor_does_one_removed_after_it_came_back(self):
        write(self.clone, OWN, "mine\n")
        self.commit("my skill")
        self.files_only()
        self._run(restores=(OWN,))
        self.commit("my skill, back")
        git(self.clone, "rm", "-q", OWN)
        self.commit("without it")
        self._run()

    def brought(self) -> None:
        write(self.up, BROUGHT, "the engine's\n")
        self.publish("a skill born now")

    def test_an_untracked_skill_whose_name_the_release_brings_is_named_with_its_copy(self):
        self.brought()
        write(self.clone, BROUGHT, "mine\n")
        said = self.first_update()
        self.assertEqual(self.read(BROUGHT), "the engine's\n")
        [kept] = self.kept_copies()
        self.assertEqual(kept.read_text(encoding="utf-8"), "mine\n")
        self.assertIn("minder-mem-later", said)
        folder = kept.relative_to(self.git_dir() / "minder/kept").parts[0]
        self.assertIn(f"minder/kept/{folder}", said)

    @unittest.skipIf(os.name == "nt", "needs links")
    def test_a_link_of_the_owners_that_a_folder_replaced_is_named_with_its_copy(self):
        self.brought()
        write(self.tmp, "elsewhere/SKILL.md", "mine\n")
        link = self.clone / Path(BROUGHT).parent
        link.symlink_to(self.tmp / "elsewhere")
        said = self.first_update()
        self.assertEqual(self.read(BROUGHT), "the engine's\n")
        [kept] = self.kept_copies()
        self.assertEqual(os.readlink(kept), str(self.tmp / "elsewhere"))
        self.assertIn("minder-mem-later", said)
        folder = kept.relative_to(self.git_dir() / "minder/kept").parts[0]
        self.assertIn(f"minder/kept/{folder}", said)

    def test_a_copy_equal_to_what_the_release_brought_is_not_named(self):
        self.brought()
        write(self.clone, BROUGHT, "the engine's\n")
        said = self.first_update()
        self.assertNotIn("minder-mem-later", said)
        self.assertNotIn("minder/kept", said)

    def test_a_committed_one_is_named_with_the_command_that_shows_it(self):
        """The command still shows it after the update's commit: it names a commit, not HEAD."""
        self.brought()
        write(self.clone, BROUGHT, "mine\n")
        self.commit("my skill")
        self.first_update(migrate=False)
        res = self._run()
        self.assertEqual(self.read(BROUGHT), "the engine's\n")
        said = res.stdout + res.stderr
        found = re.search(r"git show [^\n`]*?SKILL\.md['\"]?", said)
        self.assertIsNotNone(found, f"no `git show <commit>:<path>` in:\n{said}")
        self.commit("engine 1.9.0")
        self.assertEqual(git(self.clone, *shlex.split(found.group(0))[1:]).stdout, "mine\n")

    def test_a_text_a_release_shipped_at_that_name_is_not_the_owners(self):
        """Every skill of the engine is replaced by an update; only another's text is named."""
        self.brought()
        write(self.clone, BROUGHT, "the engine's\n")
        self.commit("taken from the engine by hand")
        write(self.up, BROUGHT, "the engine's, and better\n")
        self.publish("the skill, improved")
        said = self.first_update()
        self.assertNotIn("git show", said)

    # -- the files that were set aside --------------------------------------- #

    def test_it_names_the_folder_of_what_was_set_aside(self):
        write(self.clone, OWN, "mine\n")
        said = self.first_update()
        [kept] = self.kept_copies()
        folder = kept.relative_to(self.git_dir() / "minder/kept").parts[0]
        self.assertIn(f"minder/kept/{folder}", said)

    def test_it_names_no_folder_when_nothing_was_set_aside(self):
        self.first_update()
        self.assertNotIn("minder/kept", self.assertAsks())

    # -- complete ------------------------------------------------------------ #

    def test_a_clone_the_new_script_updated_is_complete_at_once(self):
        self.synced()
        self.assertEqual(self.ledger(self.NAME), "applied")
        self.assertComplete()

    def test_a_file_the_owner_removed_in_a_commit_is_not_missed(self):
        self.finish()
        (self.clone / "docs/b.md").unlink()
        self.assertAsks()
        self.commit("without this page")
        self.assertComplete()

    def test_one_missing_file_is_enough_to_ask(self):
        self.finish()
        (self.clone / NEW_FILES[0]).unlink()
        self.assertAsks()

    def test_an_older_text_beside_an_edited_one_is_enough_to_ask(self):
        """The old text leaves a folder whole when one file in it was edited, so the files beside
        the edited one keep the text of the release before. They all exist."""
        edited, beside = (f"{OLD_SKILLS}/{name}/SKILL.md" for name in (LINT, SAVE))
        write(self.clone, edited, "my lint\n")
        self.commit("my own lint")
        self.first_update(kept=(f"{OLD_SKILLS}/",), migrate=False)
        self.fetched("integrations/skills", "integrations/scheduler", "dev")
        self.retire()
        self.assertFalse(self.exists(RETIRED))
        self.assertIn("1.8.0", self.read(beside))
        said = self.assertAsks()
        self.commit("engine 1.9.0")
        self.assertAsks()
        self.carry_out(said)
        self.assertIn("1.9.0", self.read(beside))
        self.assertEqual(self.read(edited), "my lint\n")
        self.commit("the rest of it")
        self.assertComplete()

    def test_an_edited_skill_with_current_ones_beside_it_is_no_reason(self):
        edited = f"{OLD_SKILLS}/{LINT}/SKILL.md"
        write(self.clone, edited, "my lint\n")
        self.commit("my own lint")
        self.finish()
        self.assertEqual(self.read(edited), "my lint\n")
        self.assertComplete()

    def test_an_older_text_the_owner_went_back_to_is_no_reason(self):
        self.finish()
        git(self.clone, "checkout", "HEAD~1", "--", "docs/a.md")
        self.commit("the older page suits me")
        self.assertIn("1.8.0", self.read("docs/a.md"))
        self.assertComplete()

    def test_the_owners_edits_and_own_files_are_no_reason_to_ask(self):
        self.finish()
        write(self.clone, "docs/a.md", "mine\n")
        write(self.clone, OWN, "mine\n")
        self.assertComplete()

    def test_the_maintainers_repository_is_complete(self):
        """There an old name is a link and the manifest runs ahead of any release."""
        git(self.clone, "fetch", "-q", "upstream", "main")
        git(self.clone, "checkout", "upstream/main", "--", "scripts", ".engine-manifest.yml")
        write(self.clone, "maintainer/README.md", "the apparatus\n")
        self.commit("the maintainer's layer")
        self.assertComplete()

    def test_a_release_published_since_is_not_what_it_judges_by(self):
        """The question is about the installed release, not about the newest one."""
        self.finish()
        write(self.up, "docs/later.md", "later\n")
        write(self.up, "docs/a.md", "a, 1.10.0\n")
        write(self.up, "integrations/VERSION", "1.10.0\n")
        _commit(self.up, "1.10.0")
        self.fetched()
        self.assertComplete()

    def test_a_retired_document_is_judged_by_the_installed_release_too(self):
        self.finish()
        git(self.clone, "checkout", "HEAD~1", "--", RETIRED)
        self.commit("the document still stands here")
        self.assertAsks()
        write(self.up, HOME, "# Writing\n\n## Rules\n\nnewer\n")
        write(self.up, "integrations/VERSION", "1.10.0\n")
        _commit(self.up, "1.10.0")
        self.fetched()
        self.assertAsks()

    def test_its_failure_never_stops_an_update(self):
        text = self.read(f"scripts/migrations/{self.NAME}") \
            if self.exists(f"scripts/migrations/{self.NAME}") else ""
        self.assertIn("# migration-kind: heal\n", text)


if __name__ == "__main__":
    unittest.main()
