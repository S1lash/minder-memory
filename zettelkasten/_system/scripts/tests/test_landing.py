"""`scripts/lib/landing.py`: what an update would do to each file, and doing it.

`plan` fetches, pins the commit and answers per file without touching anything;
`land` checks out exactly the files it is given from the pinned commit.
"""

from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

from ._install_fixture import git, write
from ._landing_fixture import CLONED, MIRROR, NAMED, SHALLOW, TEMPLATE, LandingCase, manifest

ALPHA = ".claude/skills/minder-mem-alpha/SKILL.md"
GONE = ".claude/skills/minder-mem-gone/SKILL.md"


class PlanTests(LandingCase):

    def test_an_untouched_clone(self):
        for kind in (CLONED, TEMPLATE):
            with self.subTest(kind):
                self.clone = self.tmp / kind if kind == CLONED else self.make(kind)
                plan = self.plan()
                self.assertEqual(plan["docs/a.md"], "update")
                self.assertEqual(plan["docs/new.md"], "new")
                self.assertEqual(plan["scripts/helper.sh"], "update")
                self.assertEqual(plan["AGENTS.md"], "update")
                self.assertEqual(plan.get("docs/b.md", "same"), "same")
                self.assertNotIn("zettelkasten/note.md", plan)
                self.assertFalse({"owner-changed", "collision", "resume", "unknown"}
                                 & set(plan.values()), plan)

    def test_it_reads_the_manifest_of_the_fetched_commit(self):
        self.assertEqual(self.plan()["extra/listed-only-now.md"], "new")

    def test_it_names_the_commit_it_fetched(self):
        self.plan()
        self.assertIn(self.release, self.planned)

    def test_it_touches_nothing(self):
        write(self.clone, "zettelkasten/draft.md", "open\n")
        write(self.clone, "docs/a.md", "edited\n")
        git(self.clone, "add", "docs/a.md")
        before = self.state()
        self.plan()
        self.assertEqual(self.state(), before)

    def test_a_name_with_a_space_in_another_alphabet(self):
        self.assertEqual(self.plan()[NAMED], "update")

    def test_an_edited_file_is_the_owners(self):
        for committed in (True, False):
            with self.subTest(committed=committed):
                write(self.clone, "docs/a.md", f"mine {committed}\n")
                if committed:
                    self.commit()
                plan = self.plan()
                self.assertEqual(plan["docs/a.md"], "owner-changed")
                self.assertEqual(plan["scripts/helper.sh"], "update")

    def test_a_shipped_version_the_owner_went_back_to_is_theirs(self):
        for kind in (CLONED, TEMPLATE):
            with self.subTest(kind):
                self.clone = self.tmp / kind if kind == CLONED else self.make(kind)
                write(self.clone, "docs/a.md", "a, early\n")
                with self.subTest("not committed"):
                    self.assertEqual(self.plan()["docs/a.md"], "owner-changed")
                self.commit("back to the early text")
                plan = self.plan()
                self.assertEqual(plan["docs/a.md"], "owner-changed")
                self.assertEqual(plan["scripts/helper.sh"], "update")

    def test_an_edit_the_owner_took_back_leaves_the_file_untouched(self):
        """Later commits of the owner, and the text of the release the clone is on."""
        for kind in (CLONED, TEMPLATE):
            with self.subTest(kind):
                self.clone = self.tmp / kind if kind == CLONED else self.make(kind)
                write(self.clone, "docs/a.md", "mine\n")
                self.commit("an edit")
                write(self.clone, "docs/a.md", "a, 1.8.0\n")
                self.commit("taken back")
                self.assertEqual(self.plan()["docs/a.md"], "update")

    def test_an_earlier_text_nobody_put_back_is_untouched(self):
        """The clone says 1.8.0 and one file never came along: nobody chose that text."""
        for kind in (CLONED, TEMPLATE):
            with self.subTest(kind):
                self.clone = self.lagging(kind)
                self.assertEqual(self.read("integrations/VERSION"), "1.8.0\n")
                plan = self.plan()
                self.assertEqual(plan["docs/a.md"], "update")
                self.assertEqual(plan["scripts/helper.sh"], "update")

    def lagging(self, kind: str) -> Path:
        """A clone at 1.8.0 whose `docs/a.md` has been the 1.7.0 text all along."""
        clone = self.tmp / f"lagging-{kind}"
        git(self.tmp, "clone", "-q", "-o", "upstream", str(self.up), str(clone))
        early, current = git(clone, "log", "--reverse", "--format=%H").stdout.split()[:2]
        if kind == TEMPLATE:
            git(clone, "checkout", "-q", "--orphan", "mine", current)
        else:
            git(clone, "checkout", "-q", "-b", "mine", early)
            git(clone, "checkout", "-q", current, "--", ".")
        write(clone, "docs/a.md", "a, early\n")
        git(clone, "add", "-A")
        git(clone, "commit", "-qm", "at 1.8.0, but for one file")
        return clone

    def test_a_commit_that_mixes_a_note_and_an_engine_file(self):
        for kind in (CLONED, TEMPLATE):
            with self.subTest(kind):
                self.clone = self.tmp / kind if kind == CLONED else self.make(kind)
                write(self.clone, "docs/b.md", "b, mine\n")
                write(self.clone, "docs/a.md", "a, 1.9.0\n")
                write(self.clone, "zettelkasten/second.md", "note\n")
                self.commit("mixed")
                plan = self.plan()
                self.assertEqual(plan["docs/b.md"], "owner-changed")
                self.assertEqual(plan.get("docs/a.md", "same"), "same")
                self.assertEqual(plan["scripts/helper.sh"], "update")

    def test_a_file_of_the_owners_where_the_release_brings_one(self):
        for committed in (False, True):
            with self.subTest(committed=committed):
                write(self.clone, "docs/new.md", "my own page\n")
                if committed:
                    self.commit()
                self.assertEqual(self.plan()["docs/new.md"], "collision")

    def test_a_file_that_came_with_the_release_and_was_edited_before_the_commit(self):
        """Landed and changed in one commit: the owner's edit of an engine file. A file of
        theirs in that same commit, at a name a later release takes, is still their own."""
        for kind in (CLONED, TEMPLATE):
            with self.subTest(kind):
                self.clone = self.tmp / kind if kind == CLONED else self.make(kind)
                self.synced()
                write(self.clone, "docs/new.md", "new\nmine\n")
                write(self.clone, "docs/later.md", "my own page\n")
                self.commit("the update, with an edit of mine")
                plan = self.plan()
                self.assertEqual(plan["docs/new.md"], "owner-changed")
                self.assertEqual(plan.get("extra/listed-only-now.md", "same"), "same")
        write(self.up, "integrations/VERSION", "2.0.0\n")
        write(self.up, "docs/new.md", "new, 2.0.0\n")
        write(self.up, "extra/listed-only-now.md", "extra, 2.0.0\n")
        write(self.up, "docs/later.md", "later\n")
        self.publish("2.0.0")
        plan = self.plan()
        self.assertEqual(plan["docs/new.md"], "owner-changed")
        self.assertEqual(plan["extra/listed-only-now.md"], "update")
        self.assertEqual(plan["docs/later.md"], "collision")

    def test_an_identical_file_is_no_collision(self):
        write(self.clone, "docs/new.md", "new\n")
        self.assertIn(self.plan().get("docs/new.md", "same"), ("same", "resume"))

    def test_an_owners_file_beside_the_engines_is_not_the_plans_business(self):
        write(self.clone, "scripts/my-tool.sh", "echo mine\n")
        write(self.clone, ".claude/skills/my-skill/SKILL.md", "mine\n")
        plan = self.plan()
        self.assertNotIn("collision", plan.values())
        self.assertNotIn("owner-changed", plan.values())

    def test_the_entry_is_judged_alone(self):
        write(self.clone, MIRROR, self.read(MIRROR) + "- mine\n")
        plan = self.plan()
        self.assertEqual(plan["AGENTS.md"], "update")
        self.assertNotIn(MIRROR, plan)


class InterruptedUpdateTests(LandingCase):

    def test_an_update_that_stopped_before_its_commit_is_resumed(self):
        write(self.clone, "docs/a.md", "a, 1.9.0\n")
        with self.subTest("only the file"):
            self.assertEqual(self.plan()["docs/a.md"], "resume")
        git(self.clone, "add", "docs/a.md")
        with self.subTest("the index too"):
            self.assertEqual(self.plan()["docs/a.md"], "resume")
        write(self.clone, "docs/a.md", "a, 1.8.0\n")
        with self.subTest("the file set back"):
            self.assertEqual(self.plan()["docs/a.md"], "resume")

    def test_an_edit_in_the_index_under_an_engine_text_is_the_owners(self):
        """The file on disk is the engine's; what would be lost is staged."""
        write(self.clone, "docs/a.md", "mine, staged\n")
        git(self.clone, "add", "docs/a.md")
        for on_disk in ("a, 1.8.0\n", "a, 1.9.0\n"):
            with self.subTest(on_disk=on_disk):
                write(self.clone, "docs/a.md", on_disk)
                self.assertEqual(self.plan()["docs/a.md"], "owner-changed")

    def test_an_edit_on_disk_over_a_landed_index_is_the_owners(self):
        write(self.clone, "docs/a.md", "a, 1.9.0\n")
        git(self.clone, "add", "docs/a.md")
        write(self.clone, "docs/a.md", "a, 1.9.0\nmine\n")
        self.assertEqual(self.plan()["docs/a.md"], "owner-changed")


class ShallowHistoryTests(LandingCase):
    kind = SHALLOW

    def test_what_the_cut_history_cannot_answer_is_unknown(self):
        write(self.clone, "docs/a.md", "a, early\n")   # shipped before the cut, or an edit?
        self.commit()
        self.assertEqual(self.plan()["docs/a.md"], "unknown")

    def test_what_it_can_answer_is_answered(self):
        write(self.clone, "docs/a.md", "a, 1.9.0\n")
        plan = self.plan()
        self.assertIn(plan.get("docs/a.md", "same"), ("same", "resume"))
        self.assertEqual(plan["docs/new.md"], "new")


class LandTests(LandingCase):

    def fetched(self) -> str:
        git(self.clone, "fetch", "-q", "upstream", "main")
        return self.release

    def test_exactly_the_given_files_land_and_are_named(self):
        res = self.land(self.fetched(), "docs/a.md", NAMED, "docs/new.md")
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n")
        self.assertEqual(self.read(NAMED), "1.9.0\n")
        self.assertEqual(self.read("docs/new.md"), "new\n")
        self.assertEqual(self.read("scripts/helper.sh"), "echo 1.8.0\n")
        for rel in ("docs/a.md", NAMED, "docs/new.md"):
            self.assertIn(rel, res.stdout)
        self.assertNotIn("scripts/helper.sh", res.stdout)

    def test_a_file_that_was_already_there_is_not_named_as_changed(self):
        res = self.land(self.fetched(), "docs/a.md", "docs/b.md")
        self.assertIn("docs/a.md", res.stdout)
        self.assertNotIn("docs/b.md", res.stdout)

    def test_the_pinned_commit_lands_although_the_branch_moved_on(self):
        pinned = self.fetched()
        write(self.up, "docs/a.md", "a, 2.0.0\n")
        self.publish()
        git(self.clone, "fetch", "-q", "upstream", "main")
        self.land(pinned, "docs/a.md")
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n")

    def test_a_retired_skill_leaves_and_the_users_stay(self):
        write(self.clone, ".claude/skills/my-skill/SKILL.md", "mine\n")
        write(self.clone, ".claude/skills/minder-mem-alpha/notes.md", "my notes\n")
        write(self.clone, ".claude/skills/README.txt", "mine too\n")
        self.land(self.fetched(), ALPHA, GONE)
        self.assertEqual(self.read(ALPHA), "alpha, 1.9.0\n")
        self.assertFalse((self.clone / ".claude/skills/minder-mem-gone").exists())
        self.assertEqual(self.read(".claude/skills/my-skill/SKILL.md"), "mine\n")
        self.assertEqual(self.read(".claude/skills/minder-mem-alpha/notes.md"), "my notes\n")
        self.assertEqual(self.read(".claude/skills/README.txt"), "mine too\n")

    def test_a_users_file_keeps_the_folder_of_a_retired_skill(self):
        write(self.clone, ".claude/skills/minder-mem-gone/my-notes.md", "keep\n")
        self.land(self.fetched(), ALPHA, GONE)
        self.assertFalse((self.clone / ".claude/skills/minder-mem-gone/SKILL.md").exists())
        self.assertEqual(self.read(".claude/skills/minder-mem-gone/my-notes.md"), "keep\n")

    def test_a_skill_that_is_a_text_file_or_a_link_becomes_a_folder(self):
        """A checkout without link support leaves a text file at the folder's name."""
        folder = self.clone / ".claude/skills/minder-mem-alpha"
        for shape in ("text", "link"):
            with self.subTest(shape):
                shutil.rmtree(folder) if folder.is_dir() and not folder.is_symlink() else folder.unlink()
                if shape == "text":
                    folder.write_text("../../integrations/skills/minder-mem-alpha",
                                      encoding="utf-8")
                else:
                    folder.symlink_to("../../integrations/skills/minder-mem-alpha")
                self.land(self.fetched(), ALPHA)
                self.assertTrue(folder.is_dir() and not folder.is_symlink())
                self.assertEqual(self.read(ALPHA), "alpha, 1.9.0\n")

    def test_an_owners_file_in_scripts_stays(self):
        write(self.clone, "scripts/my-tool.sh", "echo mine\n")
        self.land(self.fetched(), "scripts/helper.sh")
        self.assertEqual(self.read("scripts/helper.sh"), "echo 1.9.0\n")
        self.assertEqual(self.read("scripts/my-tool.sh"), "echo mine\n")

    def test_what_the_owner_has_staged_and_open_stays_so(self):
        write(self.clone, "zettelkasten/note.md", "staged\n")
        git(self.clone, "add", "zettelkasten/note.md")
        write(self.clone, "zettelkasten/note.md", "open\n")
        self.land(self.fetched(), "docs/a.md")
        self.assertEqual(self.read("zettelkasten/note.md"), "open\n")
        self.assertEqual(git(self.clone, "show", ":zettelkasten/note.md").stdout, "staged\n")

    def test_an_empty_list_changes_nothing(self):
        commit = self.fetched()
        for rel in ("docs/old.md", ".claude/skills/minder-mem-gone/SKILL.md"):
            self.assertTrue((self.clone / rel).is_file())
        before = self.read("docs/a.md")
        self.land(commit)
        self.assertEqual(self.read("docs/a.md"), before)

    def test_landing_twice_is_landing_once(self):
        commit = self.fetched()
        self.land(commit, "docs/a.md", ALPHA)
        before = self.state()
        self.land(commit, "docs/a.md", ALPHA)
        self.assertEqual(self.state(), before)


class StepsCase(LandingCase):
    """The commands of an update one by one, as the update skill runs them."""

    def ok(self, *args: str) -> str:
        res = self.landing(*args)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout + res.stderr

    def picked(self, *args: str) -> Path:
        """Compare with the release and write the list of files that land."""
        planned, listed = self.tmp / "plan", self.tmp / "list"
        res = self.landing("plan")
        self.assertEqual(res.returncode, 0, res.stderr)
        planned.write_text(res.stdout, encoding="utf-8")
        self.ok("pick", "--plan", str(planned), "--to", str(listed), *args)
        return listed

    def landed(self, listed: Path) -> str:
        return self.ok("land", "--commit", self.release, "--paths-file", str(listed))

    def committed(self, rel: str) -> str:
        return git(self.clone, "show", f"HEAD:{rel}").stdout


class BetweenPickAndLandTests(StepsCase):
    """What became unsafe after the list was made is refused before the first write."""

    def assertLandRefuses(self, listed: Path, name: str) -> None:
        before = self.state()
        res = self.landing("land", "--commit", self.release, "--paths-file", str(listed))
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn(name, res.stdout + res.stderr)
        self.assertEqual(self.state(), before, "it wrote something before it refused")

    def test_an_edit_made_meanwhile(self):
        listed = self.picked()
        for staged in (False, True):
            with self.subTest(staged=staged):
                write(self.clone, "docs/a.md", "mine, just now\n")
                if staged:
                    git(self.clone, "add", "docs/a.md")
                    write(self.clone, "docs/a.md", "a, 1.8.0\n")
                self.assertLandRefuses(listed, "docs/a.md")

    def test_a_file_of_the_owners_that_appeared_at_a_new_name(self):
        listed = self.picked()
        write(self.clone, "docs/new.md", "my own page\n")
        self.assertLandRefuses(listed, "docs/new.md")

    def test_a_file_that_leaves_and_was_edited_meanwhile_is_not_removed(self):
        listed = self.picked()
        write(self.clone, GONE, "mine, just now\n")
        self.landing("land", "--commit", self.release, "--paths-file", str(listed))
        self.assertEqual(self.read(GONE), "mine, just now\n")

    def test_an_edit_elsewhere_and_a_version_taken_on_request_do_not_stop_it(self):
        write(self.clone, "docs/a.md", "a, mine\n")
        self.commit("my edit")
        listed = self.picked("--take", "docs/a.md")
        write(self.clone, "zettelkasten/note.md", "open\n")
        self.landed(listed)
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n")
        self.assertEqual(self.read("docs/new.md"), "new\n")
        self.assertEqual(self.read("zettelkasten/note.md"), "open\n")


class ScriptsOnlyTests(StepsCase):

    def test_landing_scripts_first_changes_nothing_else(self):
        """The user may still say no at the preview that follows."""
        listed = self.picked("--under", "scripts/")
        before = self.state()
        self.landed(listed)
        after = self.state()
        self.assertEqual(self.read("scripts/helper.sh"), "echo 1.9.0\n")
        moved = {rel for rel in set(before["files"]) | set(after["files"])
                 if before["files"].get(rel) != after["files"].get(rel)}
        self.assertEqual({rel for rel in moved if not rel.startswith("scripts/")}, set())
        self.assertEqual(git(self.clone, "ls-files", "--", GONE).stdout.strip(), GONE)
        self.landed(self.picked())
        self.assertFalse((self.clone / GONE).exists(), "the whole landing left the retired skill")


class CommitTests(StepsCase):
    """The commit of an update holds what the update wrote, and nothing the owner did meanwhile."""

    def begun(self) -> None:
        listed = self.picked()
        self.ok("begin")
        self.landed(listed)

    def test_an_owners_edit_made_during_the_update_stays_uncommitted(self):
        write(self.clone, "zettelkasten/before.md", "open before\n")
        self.begun()
        write(self.clone, "zettelkasten/note.md", "my note, edited meanwhile\n")
        write(self.clone, "zettelkasten/fresh.md", "a new note\n")
        named = self.ok("changed")
        self.assertIn("docs/a.md", named)
        self.ok("commit", "--message", "engine 1.9.0")
        self.assertEqual(self.committed("docs/a.md"), "a, 1.9.0\n")
        self.assertEqual(self.committed("docs/new.md"), "new\n")
        self.assertEqual(self.committed("integrations/VERSION"), "1.9.0\n")
        self.assertEqual(self.committed("zettelkasten/note.md"), "my note\n")
        shown = git(self.clone, "status", "--porcelain").stdout.splitlines()
        self.assertEqual(sorted(shown), [" M zettelkasten/note.md", "?? zettelkasten/before.md",
                                         "?? zettelkasten/fresh.md"])

    def test_a_file_both_touched_is_named_and_not_committed(self):
        for when in ("before the list", "after the list"):
            with self.subTest(when):
                self.clone = self.tmp / CLONED if when.startswith("before") else self.make(TEMPLATE)
                self.begun()
                if when.startswith("before"):
                    write(self.clone, "docs/a.md", "a, 1.9.0\nmine\n")
                said = self.ok("changed")
                write(self.clone, "docs/a.md", "a, 1.9.0\nmine\n")
                said += self.ok("commit", "--message", "engine 1.9.0")
                self.assertNotIn("mine", self.committed("docs/a.md"))
                self.assertNotIn("mine", git(self.clone, "show", ":docs/a.md").stdout)
                self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\nmine\n")
                self.assertRegex(said, r"docs/a\.md")
                self.assertEqual(self.committed("docs/new.md"), "new\n")


PYTHON = sys.executable


class DuringAStepTests(StepsCase):
    """A step runs a program for a while, and the owner goes on working meanwhile."""

    NOTE, INBOX = "zettelkasten/note.md", "zettelkasten/_sources/inbox/draft.md"

    def setUp(self):
        super().setUp()
        listed = self.picked()
        self.ok("begin")
        self.landed(listed)

    def step(self, script: str, killed: bool = False) -> None:
        """Run python as a step; `killed` ends the program and the step that watches it."""
        script = "import os, pathlib as p, subprocess, sys\n" + script
        if killed:
            script += "\nos.kill(os.getppid(), 9)"
        res = self.landing("step", "--", PYTHON, "-c", script)
        self.assertEqual(res.returncode, -9 if killed else 0, res.stdout + res.stderr)

    def committing(self) -> tuple:
        """What the update says and commits: (its words, the paths in its commit)."""
        said = self.ok("commit", "--message", "engine 1.9.0")
        return said, git(self.clone, "-c", "core.quotepath=false", "show", "--name-only", "--no-renames",
                         "--format=", "HEAD").stdout.splitlines()

    def write_of(self, rel: str, text: str) -> str:
        return (f"f = p.Path({rel!r}); f.parent.mkdir(parents=True, exist_ok=True); "
                f"f.write_text({text!r}, encoding='utf-8')")

    def test_a_note_saved_meanwhile_is_not_in_its_commit(self):
        for killed in (False, True):
            with self.subTest(killed=killed):
                if killed:
                    shutil.rmtree(self.clone)
                    self.clone = self.make(CLONED)
                    listed = self.picked()
                    self.ok("begin")
                    self.landed(listed)
                self.step(self.write_of(self.NOTE, "a private line\n") + "\n"
                          + self.write_of(self.INBOX, "a private draft\n"), killed)
                said, held = self.committing()
                self.assertIn("docs/a.md", held)
                for rel in (self.NOTE, self.INBOX):
                    self.assertNotIn(rel, held)
                    self.assertIn(rel, said)
                self.assertEqual(sorted(git(self.clone, "status", "--porcelain", "-uall").stdout.splitlines()),
                                 [f" M {self.NOTE}", f"?? {self.INBOX}"])

    def test_an_engine_file_the_owner_edits_meanwhile_is_theirs(self):
        for rel in ("docs/a.md", "docs/b.md"):      # one the update has landed, one it left alone
            self.step(self.write_of(rel, "mine\n"))
        said, held = self.committing()
        for rel in ("docs/a.md", "docs/b.md"):
            self.assertNotIn(rel, held)
            self.assertIn(rel, said)
            self.assertEqual(self.read(rel), "mine\n")
            self.assertNotIn("mine", git(self.clone, "show", f":{rel}").stdout)

    def test_an_edit_made_after_a_crash_stops_the_retry(self):
        self.step("pass", killed=True)
        write(self.clone, "docs/a.md", "mine, after the crash\n")
        write(self.clone, "docs/b.md", "mine, after the crash\n")
        res = self.sync()
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        for rel in ("docs/a.md", "docs/b.md"):
            self.assertIn(f"open: {rel}", res.stderr)
            self.assertEqual(self.read(rel), "mine, after the crash\n")

    def test_a_retry_after_a_crash_goes_on_when_nothing_was_edited(self):
        self.step("pass", killed=True)
        self.synced()
        self.assertIn("docs/a.md", self.committing()[1])

    def test_what_a_program_names_as_its_own_is_in_the_commit(self):
        for killed in (False, True):
            with self.subTest(killed=killed):
                made = f"zettelkasten/made-{killed}.md"
                self.step(self.write_of(made, "made\n") + "\nsubprocess.run([sys.executable, "
                          f"'scripts/lib/landing.py', 'wrote', '--', {made!r}], check=True)\n"
                          + self.write_of(self.NOTE, "a private line\n"), killed)
                named = self.landing("changed")
                self.assertIn(made, named.stdout.splitlines())
                self.assertNotIn(self.NOTE, named.stdout.splitlines())

    def test_what_is_written_after_the_program_named_it_is_not(self):
        self.step(self.write_of("zettelkasten/made.md", "made\n") + "\nsubprocess.run([sys.executable, "
                  "'scripts/lib/landing.py', 'wrote', '--', 'zettelkasten/made.md'], check=True)\n"
                  + self.write_of("zettelkasten/made.md", "made\nmine\n"))
        self.assertNotIn("zettelkasten/made.md", self.committing()[1])


class RenameStepTests(StepsCase):
    """Migration 032 rewrites the owner's own notes, and that is the update's work."""

    MAP = "scripts/migrations/_032_minder_memory_rebrand.py"

    def test_the_notes_it_rewrites_and_renames_are_in_the_commit(self):
        old = "zt" + "n"
        write(self.clone, "zettelkasten/words.md", f"run /{old}:process\n")
        write(self.clone, f"zettelkasten/{old}-plan.md", f"the plan, /{old}:lint\n")
        self.commit("notes from before the rename")
        listed = self.picked()
        self.ok("begin")
        self.landed(listed)
        self.ok("step", "--", PYTHON, "-c",
                "import pathlib, subprocess, sys\n"
                f"subprocess.run([sys.executable, {self.MAP!r}, '--root', '.'], check=True)\n"
                "pathlib.Path('zettelkasten/note.md').write_text('mine\\n', encoding='utf-8')")
        self.assertNotIn(old, self.read("zettelkasten/words.md"))
        self.assertFalse((self.clone / f"zettelkasten/{old}-plan.md").exists())
        self.ok("commit", "--message", "engine 1.9.0")
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout, " M zettelkasten/note.md\n")


class SecondUpdateTests(StepsCase):
    """What the update before this one landed is the engine's, also once the owner edits it."""

    def test_a_committed_edit_of_a_file_the_last_update_brought(self):
        """Edited before the update's commit, so left out of it, and committed on its own."""
        for kind in (CLONED, TEMPLATE):
            with self.subTest(kind):
                self.clone = self.tmp / kind if kind == CLONED else self.make(kind)
                self.synced()
                write(self.clone, "docs/new.md", "new\nmine\n")
                self.ok("commit", "--message", "engine")
                write(self.clone, "docs/later.md", "my own page\n")
                self.commit("my edit")
                self.assertEqual(self.plan()["docs/new.md"], "owner-changed")
        write(self.up, "integrations/VERSION", "2.0.0\n")
        write(self.up, "docs/new.md", "new, 2.0.0\n")
        write(self.up, "docs/later.md", "later\n")
        self.publish("2.0.0")
        plan = self.plan()
        self.assertEqual(plan["docs/new.md"], "owner-changed")
        self.assertEqual(plan["docs/later.md"], "collision")


class SkillUnitTests(StepsCase):
    """A skill's source and its copy in the discovery folder are kept or replaced together."""

    SOURCE = "integrations/skills/minder-mem-alpha/SKILL.md"
    OTHER = ("integrations/skills/minder-mem-new/SKILL.md",
             ".claude/skills/minder-mem-new/SKILL.md")

    def setUp(self):
        super().setUp()
        write(self.up, ".engine-manifest.yml", manifest("extra/", "integrations/skills/"))
        self.release_skills("2.0.0")
        self.synced()
        self.ok("commit", "--message", "engine 2.0.0")

    def release_skills(self, version: str) -> None:
        write(self.up, "integrations/VERSION", f"{version}\n")
        for rel in (self.SOURCE, ALPHA, *self.OTHER):
            write(self.up, rel, f"skill, {version}\n")
        self.publish(version)

    def test_an_edit_of_either_keeps_both(self):
        self.release_skills("2.1.0")
        for edited, twin in ((self.SOURCE, ALPHA), (ALPHA, self.SOURCE)):
            with self.subTest(edited):
                write(self.clone, edited, "mine\n")
                self.commit("my edit")
                plan = self.plan()
                self.assertEqual({plan[edited], plan[twin]}, {"owner-changed"})
                self.assertEqual({plan[rel] for rel in self.OTHER}, {"update"})
                listed = self.picked().read_text(encoding="utf-8").split()
                self.assertFalse({edited, twin} & set(listed))
                git(self.clone, "revert", "--no-edit", "HEAD")

    def test_taking_one_takes_both(self):
        self.release_skills("2.1.0")
        write(self.clone, self.SOURCE, "mine\n")
        self.commit("my edit")
        self.landed(self.picked("--take", self.SOURCE))
        for rel in (self.SOURCE, ALPHA):
            self.assertEqual(self.read(rel), "skill, 2.1.0\n")


class AgentsSkillsTests(StepsCase):
    """`.agents/skills` is new to the clone: what the owner keeps at that name stops the update
    before a byte is written, there or behind their link."""

    OURS = ".agents/skills/minder-mem-alpha/SKILL.md"

    def setUp(self):
        super().setUp()
        write(self.up, ".engine-manifest.yml", manifest("extra/", ".agents/skills/"))
        write(self.up, "integrations/VERSION", "2.0.0\n")
        write(self.up, self.OURS, "alpha, 2.0.0\n")
        self.publish("2.0.0")
        self.outside = self.tmp / "outside"
        write(self.outside, "minder-mem-alpha/SKILL.md", "the owner's\n")
        write(self.outside, "skills/minder-mem-alpha/SKILL.md", "the owner's\n")

    def behind(self) -> dict:
        return {p.relative_to(self.tmp).as_posix(): p.read_bytes()
                for p in self.outside.rglob("*") if p.is_file()}

    def link(self, rel: str, target: Path) -> None:
        path = self.clone / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target, target_is_directory=True)

    def assertStops(self) -> None:
        behind = self.behind()
        plan = self.plan()
        self.assertEqual(plan[self.OURS], "collision")
        before = self.state()
        res = self.sync()
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn(self.OURS, res.stdout + res.stderr)
        listed = write(self.tmp, "paths.txt", self.OURS + "\n")
        res = self.landing("land", "--commit", self.release, "--paths-file", str(listed))
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.behind(), behind)

    def test_what_the_owner_keeps_at_the_name_stops_it(self):
        clean = self.tmp / "clean"
        shutil.copytree(self.clone, clean, symlinks=True)
        for name, plant in (
                ("a link", lambda: self.link(".agents/skills", self.outside)),
                ("a link to a folder without it", lambda: self.link(".agents/skills", self.user)),
                ("a link above", lambda: self.link(".agents", self.outside)),
                ("a dead link", lambda: self.link(".agents/skills", self.tmp / "gone")),
                ("a file", lambda: write(self.clone, ".agents/skills", "mine\n")),
                ("a file above", lambda: write(self.clone, ".agents", "mine\n")),
                ("their own skill of that name", lambda: write(self.clone, self.OURS, "mine\n"))):
            for committed in (False, True):
                with self.subTest(name, committed=committed):
                    shutil.rmtree(self.clone)
                    shutil.copytree(clean, self.clone, symlinks=True)
                    plant()
                    if committed:
                        self.commit()
                    self.assertStops()

    def test_the_owners_skill_beside_ours_stays(self):
        own = ".agents/skills/my-own/SKILL.md"
        write(self.clone, own, "mine\n")
        self.commit()
        self.synced()
        self.assertEqual(self.read(self.OURS), "alpha, 2.0.0\n")
        self.assertEqual(self.read(own), "mine\n")

    def edited(self, *places: str) -> None:
        """The first run brought the folder; the owner edits the skill, and a release follows."""
        self.synced()
        self.ok("commit", "--message", "engine 2.0.0")
        for rel in places:
            write(self.clone, rel, "mine\n")
        if places:
            self.commit("my edit")
        for rel in (ALPHA, self.OURS):
            write(self.up, rel, "alpha, 2.1.0\n")
        self.publish("2.1.0")

    def test_every_runtime_loads_one_text_of_an_edited_skill(self):
        self.edited()
        for rel in (self.OURS, ALPHA):
            with self.subTest(edited=rel):
                write(self.clone, ALPHA, "alpha, 1.9.0\n")
                write(self.clone, self.OURS, "alpha, 2.0.0\n")
                write(self.clone, rel, "mine\n")
                self.commit()
                held = {path: self.read(path) for path in (ALPHA, self.OURS)}
                plan = self.plan()
                self.assertEqual({plan[ALPHA], plan[self.OURS]}, {"owner-changed"})
                self.synced()
                self.assertEqual({path: self.read(path) for path in held}, held)

    def test_a_folder_that_is_new_gets_no_other_text_of_an_edited_skill(self):
        beside = ".agents/skills/minder-mem-new/SKILL.md"
        write(self.up, beside, "new skill\n")
        self.publish("2.0.1")
        write(self.clone, ALPHA, "mine\n")
        self.commit("my edit")
        self.synced()
        self.assertEqual(self.read(ALPHA), "mine\n")
        self.assertFalse((self.clone / self.OURS).exists())
        self.assertEqual(self.read(beside), "new skill\n")

    def test_taking_the_releases_text_takes_it_everywhere(self):
        self.edited(ALPHA)
        self.landed(self.picked("--take", ALPHA))
        self.assertEqual({self.read(ALPHA), self.read(self.OURS)}, {"alpha, 2.1.0\n"})

    def leaves(self) -> None:
        for rel in (ALPHA, self.OURS):
            (self.up / rel).unlink()
        self.publish("2.2.0")

    def test_a_skill_that_leaves_a_release_leaves_the_folder(self):
        own = ".agents/skills/my-own/SKILL.md"
        self.edited()
        write(self.clone, own, "mine\n")
        self.commit()
        self.leaves()
        self.synced()
        self.assertFalse((self.clone / self.OURS).parent.exists())
        self.assertFalse((self.clone / ALPHA).parent.exists())
        self.assertEqual(self.read(own), "mine\n")
        self.ok("commit", "--message", "engine 2.2.0")
        self.assertEqual(git(self.clone, "ls-files", ".agents").stdout.split(), [own])

    def test_an_edited_skill_that_leaves_a_release_stays(self):
        self.edited(self.OURS)
        self.leaves()
        said = self.synced()
        self.assertEqual(self.read(self.OURS), "mine\n")
        self.assertTrue((self.clone / ALPHA).exists())
        self.assertIn(self.OURS, said.stdout + said.stderr)

    def test_a_damaged_folder_is_restored(self):
        self.synced()
        self.ok("commit", "--message", "engine 2.0.0")
        (self.clone / self.OURS).unlink()
        self.synced()
        self.assertEqual(self.read(self.OURS), "alpha, 2.0.0\n")


if __name__ == "__main__":
    unittest.main()
