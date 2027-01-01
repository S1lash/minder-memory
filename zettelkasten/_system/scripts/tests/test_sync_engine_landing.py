"""`scripts/sync_engine.sh` over `landing.py`: what a direct update does to a clone.

The decisions are the ones of `test_landing.py`; here is what the command does with
them: it stops before the first write or it converges, and a second run is a no-op.
"""

from __future__ import annotations

import hashlib
import base64
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from . import _spec_fixture as spec
from ._install_fixture import BEGIN, LATE, REPO, InstallCase, clean_env, git, tree, write
from ._interpreter_stubs import python_only_path
from ._former_names import FORMER_SKILL
from ._landing_fixture import CLONED, NAMED, SHALLOW, SYNC, TEMPLATE, LandingCase, manifest
from ._move_fixture import DISCOVERY, LINT, NEW_LISTED, NEW_SKILLS, OLD_SKILLS, RETIRED, TOOL, MoveCase


class SyncCase(LandingCase):

    def assertLanded(self) -> None:
        self.assertEqual(self.read("integrations/VERSION"), "1.9.0\n")
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n")
        self.assertEqual(self.read("docs/new.md"), "new\n")
        self.assertEqual(self.read("extra/listed-only-now.md"), "extra\n")
        self.assertEqual(self.read(NAMED), "1.9.0\n")
        self.assertEqual(self.read(".claude/skills/minder-mem-alpha/SKILL.md"), "alpha, 1.9.0\n")
        self.assertFalse((self.clone / "docs/old.md").exists())
        self.assertFalse((self.clone / ".claude/skills/minder-mem-gone").exists())
        self.assertEqual(self.read("zettelkasten/note.md"), "my note\n")

    def assertStopped(self, res: subprocess.CompletedProcess, before: dict, name: str) -> None:
        said = res.stdout + res.stderr
        self.assertNotEqual(res.returncode, 0, said[-1500:])
        self.assertIn(name, said)
        self.assertEqual(self.state(), before, "it stopped after writing something")


class SyncTests(SyncCase):

    def test_an_update_lands_whole_and_names_what_to_commit(self):
        res = self.synced()
        self.assertLanded()
        self.assertNotIn("git add -A", res.stdout)
        self.assertIn("docs/a.md", res.stdout)

    def test_what_the_user_keeps_beside_the_engine_survives(self):
        committed = {".claude/skills/my-skill/SKILL.md": "mine\n",
                     "scripts/my-tool.sh": "echo mine\n"}
        untracked = {".claude/skills/my-draft/SKILL.md": "a draft\n",
                     ".claude/skills/minder-mem-alpha/notes.md": "my notes\n",
                     "scripts/my-draft.sh": "echo draft\n"}
        for rel, text in committed.items():
            write(self.clone, rel, text)
        self.commit("with files of my own")
        for rel, text in untracked.items():
            write(self.clone, rel, text)
        self.synced()
        self.assertLanded()
        own = {**committed, **untracked}
        self.assertEqual({rel: self.read(rel) for rel in own}, own)

    def test_what_the_owner_changed_and_committed_is_kept_and_named(self):
        write(self.clone, "docs/a.md", "a, mine\n")
        self.commit("my edit")
        res = self.synced()
        self.assertEqual(self.read("docs/a.md"), "a, mine\n")
        self.assertEqual(self.read("docs/new.md"), "new\n", "the rest of the update did not land")
        self.assertEqual(self.read("integrations/VERSION"), "1.9.0\n")
        said = res.stdout + res.stderr
        command = [ln for ln in said.splitlines() if "git checkout" in ln and "docs/a.md" in ln]
        self.assertTrue(command, f"no command that takes the release's version: {said[-1500:]}")
        taken = command[0][command[0].index("git checkout"):].strip(" `.")
        subprocess.run(["bash", "-c", taken], cwd=str(self.clone), env=self.env(), check=True,
                       capture_output=True)
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n", taken)

    def test_a_kept_edit_comes_with_the_command_that_shows_the_difference(self):
        write(self.clone, "docs/a.md", "a, mine\n")
        self.commit("my edit")
        said = self.synced().stdout
        found = re.search(r"git diff [^\n]*docs/a\.md", said)
        self.assertIsNotNone(found, f"no `git diff … docs/a.md` in:\n{said}")
        shown = subprocess.run(["bash", "-c", found.group(0)], cwd=str(self.clone),
                               env=self.env(), check=True, capture_output=True, text=True,
                               encoding="utf-8").stdout
        for text in ("a, mine", "a, 1.9.0"):
            self.assertIn(text, shown)

    def test_at_the_releases_own_version_nothing_is_said_of_what_it_brings(self):
        write(self.clone, "docs/a.md", "a, mine\n")
        self.commit("my edit")
        self.synced()
        self.commit("engine 1.9.0")
        said = self.synced().stdout
        self.assertIn("docs/a.md", said)
        self.assertNotRegex(said, r"(?i)\bbrings\b")

    def test_an_edit_staged_under_an_engine_text_stops_it_and_both_survive(self):
        """The other edits it stops at: `test_landing.py`, by their word in the plan."""
        write(self.clone, "docs/a.md", "mine, staged\n")
        git(self.clone, "add", "docs/a.md")
        write(self.clone, "docs/a.md", "a, 1.9.0\n")
        before = self.state()
        self.assertStopped(self.sync(), before, "docs/a.md")

    def test_a_clone_made_from_a_template_is_updated(self):
        self.clone = self.make(TEMPLATE)
        self.synced()
        self.assertLanded()

    def test_a_shallow_clone_is_updated(self):
        self.clone = self.make(SHALLOW)
        self.synced()
        self.assertLanded()

    def test_the_second_run_brings_the_folders_the_first_could_not(self):
        """An update run by an older text moves the version and leaves out what it did not know."""
        self.synced()
        self.commit("engine 1.9.0")
        missing = ("extra/listed-only-now.md", ".claude/skills/minder-mem-new/SKILL.md")
        for rel in missing:
            git(self.clone, "rm", "-q", rel)
            self.assertFalse((self.clone / rel).parent.exists())
        self.commit("as an older updater leaves it")
        self.assertEqual(self.read("integrations/VERSION"), "1.9.0\n")
        res = self.synced()
        self.assertNotIn("already current", (res.stdout + res.stderr).lower())
        for rel in missing:
            self.assertEqual(self.read(rel), (self.up / rel).read_text(encoding="utf-8"))
        self.assertLanded()
        self.commit("completed")
        before = self.state()
        res = self.synced()
        self.assertIn("already current", (res.stdout + res.stderr).lower())
        self.assertEqual(self.state(), before)

    def test_a_collision_stops_it_before_the_first_write(self):
        write(self.clone, "docs/new.md", "my own page\n")
        before = self.state()
        self.assertStopped(self.sync(), before, "docs/new.md")

    def test_an_update_that_stopped_half_way_is_finished(self):
        for rel in ("scripts/helper.sh", "docs/a.md", ".claude/skills/minder-mem-alpha/SKILL.md"):
            write(self.clone, rel, (self.up / rel).read_bytes())
        git(self.clone, "add", "docs/a.md")
        self.synced()
        self.assertLanded()

    def test_a_dry_run_writes_nothing_at_all(self):
        before, refs = self.state(), self.refs()
        res = self.synced("--dry-run")
        self.assertIn("docs/a.md", res.stdout)
        self.assertIn("docs/new.md", res.stdout)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.refs(), refs, "the dry run moved a ref")

    def test_the_remote_and_the_branch_are_the_ones_given(self):
        mirror = self.tmp / "mirror"
        git(self.tmp, "clone", "-q", str(self.up), str(mirror))
        git(mirror, "checkout", "-q", "-b", "release/x")
        write(mirror, "docs/a.md", "a, from the mirror\n")
        git(mirror, "commit", "-qam", "x")
        git(self.clone, "remote", "add", "mirror", str(mirror))
        self.synced("--remote", "mirror", "--branch", "release/x")
        self.assertEqual(self.read("docs/a.md"), "a, from the mirror\n")

    def test_a_machine_without_python3_by_that_name(self):
        path = python_only_path(self.tmp)
        self.synced(env={"PATH": path})
        self.assertLanded()


class SpecSectionsStepTests(LandingCase):
    """The engine's text inside the user's registries follows the pinned commit."""

    def setUp(self):
        super().setUp()
        registry = (spec.LIVE_REL, spec.HISTORY_REL)
        listed = manifest("extra/", spec.HISTORY_REL).replace(
            "template: []", f"template:\n  - {spec.TEMPLATE_REL}")
        history = spec.history_json([spec.template_text(spec.V1), spec.template_text(spec.V2)])
        for root, text in ((self.up, spec.template_text(spec.V1)),
                           (self.clone, spec.live_text(spec.V1))):
            for rel, data in zip(registry, (text, history)):
                write(root, rel, data)
        write(self.up, ".engine-manifest.yml", listed)
        self.publish("the registry")
        git(self.up, "checkout", "-q", "-b", "release/x")
        write(self.up, spec.LIVE_REL, spec.template_text(spec.V2))
        self.publish("its next text")
        git(self.up, "checkout", "-q", "main")
        self.commit("my registry")

    def test_it_reads_the_branch_the_sync_was_given(self):
        git(self.clone, "remote", "add", "mirror", str(self.up))
        git(self.clone, "fetch", "-q", "upstream", "main")
        self.synced("--remote", "mirror", "--branch", "release/x")
        self.assertEqual(self.read(spec.LIVE_REL), spec.expected_rewrite(spec.V2))
        self.assertIn(spec.LIVE_REL, self.landing("changed").stdout.splitlines())

    def test_the_owners_words_in_an_engine_section_are_refused_and_named(self):
        text = self.read(spec.LIVE_REL)
        changed = text.replace("## Format\n", "## Format\n\nMy own remark.\n", 1)
        self.assertNotEqual(changed, text)
        write(self.clone, spec.LIVE_REL, changed)
        self.commit("my remark")
        res = self.sync("--branch", "release/x")
        self.assertIn("My own remark.", self.read(spec.LIVE_REL))
        self.assertIn("## Format", res.stdout + res.stderr)
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n", "the rest of the update did not land")


class UnfinishedUpdateTests(LandingCase):
    """A run that stops after some of its work, and the run that finishes it."""

    MADE, LEDGER = "zettelkasten/made.md", ".engine-migrations.jsonl"

    def setUp(self):
        super().setUp()
        write(self.up, "scripts/migrations/901-makes-a-note.sh",
              "#!/usr/bin/env bash\n# migration-kind: structural\nset -e\n"
              f"printf 'made\\n' > {self.MADE}\n"
              f'bash scripts/lib/interpreter.sh scripts/lib/landing.py wrote -- "{self.MADE}"\n')
        write(self.up, "scripts/migrations/902-waits.sh",
              "#!/usr/bin/env bash\n# migration-kind: structural\nset -e\n"
              '[ -f "$HOME/allowed" ]\n')
        self.publish("two migrations")

    def landing_commit(self) -> None:
        res = self.landing("commit", "--message", "engine 1.9.0")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def held(self) -> list:
        return git(self.clone, "ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines()

    def test_the_commit_of_the_second_run_holds_what_the_first_one_did(self):
        write(self.clone, "zettelkasten/mine.md", "open before the update\n")
        res = self.sync()
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertEqual(self.read(self.MADE), "made\n")
        self.assertFalse((self.clone / "docs/old.md").exists())
        write(self.clone, "zettelkasten/note.md", "edited between the runs\n")
        write(self.user, "allowed", "")
        self.synced()
        self.landing_commit()
        self.assertIn(self.MADE, self.held())
        self.assertNotIn("docs/old.md", self.held())
        ledger = git(self.clone, "show", f"HEAD:{self.LEDGER}").stdout
        self.assertIn("901-makes-a-note.sh", ledger)
        self.assertIn("902-waits.sh", ledger)
        self.assertEqual(sorted(git(self.clone, "status", "--porcelain").stdout.splitlines()),
                         [" M zettelkasten/note.md", "?? zettelkasten/mine.md"])

    def ran(self, name: str) -> int:
        """How often the ledger says a migration ran."""
        return self.read(self.LEDGER).count(f'"{name}"')

    def test_a_finished_update_runs_no_migration_twice(self):
        write(self.user, "allowed", "")
        self.synced()
        self.synced()
        self.assertEqual(self.ran("901-makes-a-note.sh"), 1)

    def test_an_update_that_was_thrown_away_runs_its_migrations_again(self):
        write(self.user, "allowed", "")
        self.synced()
        git(self.clone, "restore", "--staged", "--worktree", ".")
        (self.clone / self.MADE).unlink()
        self.synced()
        self.assertEqual(self.read(self.MADE), "made\n")
        self.assertEqual(self.ran("901-makes-a-note.sh"), 2)
        self.landing_commit()
        self.assertIn(self.MADE, self.held())
        self.assertIn(self.LEDGER, self.held())

    def test_after_its_commit_the_next_update_starts_afresh(self):
        write(self.user, "allowed", "")
        self.synced()
        self.landing_commit()
        write(self.clone, "docs/b.md", "b, mine\n")
        self.commit("my own edit")
        write(self.clone, "zettelkasten/note.md", "open before the next update\n")
        write(self.up, "integrations/VERSION", "2.0.0\n")
        write(self.up, "docs/a.md", "a, 2.0.0\n")
        self.publish("2.0.0")
        self.synced()
        self.landing_commit()
        changed = git(self.clone, "show", "--name-only", "--format=", "HEAD").stdout.split()
        self.assertEqual(sorted(changed), ["docs/a.md", "integrations/VERSION"])
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout.splitlines(),
                         [" M zettelkasten/note.md"])


class SelfHealTests(SyncCase):
    """`--self-heal` takes `scripts/` before anything is compared, and still overwrites no work."""

    HELPER, NEW = "scripts/helper.sh", "scripts/lib/brought.sh"

    def setUp(self):
        super().setUp()
        write(self.up, self.NEW, "echo brought\n")
        self.publish("one more script")

    def test_work_that_no_commit_holds_stops_it(self):
        def untracked():
            write(self.clone, self.NEW, "echo mine\n")

        def edited():
            write(self.clone, self.HELPER, "echo mine\n")

        def staged(on_disk: str):
            write(self.clone, self.HELPER, "echo mine\n")
            git(self.clone, "add", self.HELPER)
            write(self.clone, self.HELPER, on_disk)

        cases = {"untracked": (untracked, self.NEW), "edited": (edited, self.HELPER),
                 "staged under the committed text": (lambda: staged("echo 1.8.0\n"), self.HELPER),
                 "staged under the release's text": (lambda: staged("echo 1.9.0\n"), self.HELPER)}
        for number, (case, (arrange, name)) in enumerate(cases.items()):
            with self.subTest(case):
                if number:
                    shutil.rmtree(self.clone)
                    self.clone = self.make(CLONED)
                arrange()
                self.assertStopped(self.sync("--self-heal"), self.state(), name)

    def test_what_is_in_nobodys_way_does_not_stop_it(self):
        write(self.clone, "scripts/my-draft.sh", "echo draft\n")
        write(self.clone, self.HELPER, "echo 1.9.0\n")     # an earlier self-heal, not committed
        write(self.clone, "zettelkasten/note.md", "open\n")
        self.synced("--self-heal")
        self.assertEqual(self.read(self.NEW), "echo brought\n")
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n")
        self.assertEqual(self.read("scripts/my-draft.sh"), "echo draft\n")
        self.assertEqual(self.read("zettelkasten/note.md"), "open\n")


    def test_a_preview_is_never_a_self_heal(self):
        before, refs = self.state(), self.refs()
        for args in (("--dry-run", "--self-heal"), ("--self-heal", "--dry-run")):
            with self.subTest(args):
                res = self.sync(*args)
                self.assertEqual(res.returncode, 2, res.stdout)
                self.assertIn("Nothing was written", res.stderr)
                self.assertEqual((self.state(), self.refs()), (before, refs))

    def test_the_repair_it_names_keeps_the_remote_and_the_branch(self):
        git(self.clone, "remote", "add", "mirror", str(self.up))
        (self.clone / "scripts/lib/landing.py").unlink()
        res = self.sync("--dry-run", "--remote", "mirror", "--branch", "next")
        self.assertEqual(res.returncode, 2)
        self.assertIn("--self-heal --remote mirror --branch next", res.stderr)


@unittest.skipIf(os.name == "nt", "a link of the owner's needs a system that has them")
class RetiredBehindALinkTests(LandingCase):
    """A folder of the clone may be a link of the owner's to a place outside it."""

    def afresh(self) -> None:
        """A clone as the update has it at this step: the release's manifest and record are here."""
        shutil.rmtree(self.clone)
        self.clone = self.make(CLONED)
        git(self.clone, "fetch", "-q", "upstream", "main")
        git(self.clone, "checkout", "-q", "FETCH_HEAD", "--", ".engine-manifest.yml",
            "integrations/VERSION", "dev/map.md", "docs/new.md")

    def led_away(self, folder: str, name: str) -> Path:
        shared = self.tmp / name
        shutil.move(str(self.clone / folder), str(shared))
        (self.clone / folder).symlink_to(shared)
        return shared

    def retire(self) -> str:
        res = subprocess.run([sys.executable, "scripts/retire_paths.py"], cwd=str(self.clone),
                             capture_output=True, text=True, encoding="utf-8", env=self.env())
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_what_stands_there_is_never_removed(self):
        for text in ("old\n", "mine\n"):         # the engine's own text, and an edit of it
            with self.subTest(text):
                self.afresh()
                shared = self.led_away("docs", f"shared-{text.strip()}")
                write(shared, "old.md", text)
                self.assertIn("kept docs/old.md", self.retire())
                self.assertEqual((shared / "old.md").read_text(encoding="utf-8"), text)

    def test_a_retired_folder_behind_one_stays_too(self):
        self.afresh()
        shared = self.led_away(".claude", "shared")
        self.assertIn("kept .claude/skills/minder-mem-gone", self.retire())
        self.assertTrue((shared / "skills/minder-mem-gone/SKILL.md").is_file())

    def test_a_folder_of_the_clone_is_cleared_as_before(self):
        self.afresh()
        self.retire()
        self.assertFalse((self.clone / "docs/old.md").exists())
        self.assertFalse((self.clone / ".claude/skills/minder-mem-gone").exists())


class RetiredAndEditedTests(LandingCase):
    """A retired file that holds the owner's work never disappears."""

    SCRIPT, SKILL = "scripts/helper.sh", ".claude/skills/minder-mem-gone/SKILL.md"

    def setUp(self):
        super().setUp()
        write(self.up, ".engine-manifest.yml", manifest("extra/", "dev/", retired=(
            "docs/old.md", ".claude/skills/minder-mem-gone", self.SCRIPT)))
        (self.up / self.SCRIPT).unlink()
        self.publish("a script retired")

    def test_an_uncommitted_edit_survives_in_the_file_or_in_the_index(self):
        for rel in (self.SCRIPT, self.SKILL):
            for staged in (False, True):
                with self.subTest(rel, staged=staged):
                    shutil.rmtree(self.clone)
                    self.clone = self.make(CLONED)
                    text = self.read(rel)
                    write(self.clone, rel, "mine\n")
                    if staged:
                        git(self.clone, "add", rel)
                        write(self.clone, rel, text)
                    res = self.sync()
                    self.assertIn(rel, res.stdout + res.stderr)
                    if staged:
                        kept = git(self.clone, "show", f":{rel}", check=False).stdout
                    else:
                        self.assertTrue((self.clone / rel).is_file(), res.stdout + res.stderr)
                        kept = self.read(rel)
                    self.assertEqual(kept, "mine\n")

    def test_a_committed_edit_said_to_stay_is_there(self):
        write(self.clone, self.SCRIPT, "mine\n")
        self.commit("my edit")
        res = self.synced()
        kept = [ln for ln in res.stdout.splitlines() if self.SCRIPT in ln and "It stays" in ln]
        self.assertEqual(bool(kept), (self.clone / self.SCRIPT).is_file(), res.stdout)

    def test_an_untouched_one_goes(self):
        self.synced()
        for rel in (self.SCRIPT, self.SKILL, "docs/old.md"):
            self.assertFalse((self.clone / rel).exists(), rel)


class UnreadableNamesTests(SyncCase):
    """Nothing the owner keeps in the clone can stop an update."""

    @unittest.skipIf(os.name == "nt", "names and modes Windows does not have")
    def test_a_file_git_cannot_hash_is_left_alone(self):
        cases = {"a carriage return in the name": "zettelkasten/Icon\r",
                 "a line feed in the name": "zettelkasten/two\nlines.md",
                 "a name that starts with a quote, at the root": '"q" note.md',
                 "no permission to read it": "zettelkasten/private.md"}
        for case, rel in cases.items():
            with self.subTest(case):
                shutil.rmtree(self.clone)
                self.clone = self.make(CLONED)
                path = write(self.clone, rel, "the owner's\n")
                if "permission" in case:
                    if os.geteuid() == 0:
                        self.skipTest("root reads anything")
                    path.chmod(0)
                self.synced()
                self.assertLanded()
                done = self.landing("commit", "--message", "engine 1.9.0")
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                path.chmod(0o644)
                self.assertEqual(path.read_text(encoding="utf-8"), "the owner's\n")
                shown = subprocess.run(["git", "status", "--porcelain", "-z"], cwd=str(self.clone),
                                       env=self.env(), capture_output=True, check=True).stdout
                self.assertEqual(shown.decode("utf-8"), f"?? {rel}\0")
                self.assertIn("already current", self.synced().stdout)


FIXTURES = Path(__file__).resolve().parent / "fixtures"


class OldUpdaterTests(SyncCase):
    """An update that starts with the `sync_engine.sh` of 1.7.0, whose text is the fixture."""

    GONE, MINE = "scripts/gone.sh", "scripts/mine.sh"

    def setUp(self):
        super().setUp()
        shipped = (FIXTURES / "scripts_1_7_0.txt").read_text(encoding="utf-8").split()
        for rel in shipped:
            if not (self.clone / rel).exists():
                write(self.clone, rel, "# shipped by 1.7.0\n")
        packed = (FIXTURES / "sync_engine_1_7_0.b64").read_text(encoding="utf-8").split("\n", 1)[1]
        write(self.clone, SYNC, gzip.decompress(base64.b64decode(packed)))
        self.commit("as 1.7.0 left it")

    def test_it_finishes_in_one_run(self):
        self.synced()
        self.assertEqual(self.read("integrations/VERSION"), "1.9.0\n")
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n")
        self.assertEqual(self.read(SYNC), (self.up / SYNC).read_text(encoding="utf-8"))

    def test_after_its_self_heal_the_owners_script_is_back_and_the_engines_is_gone(self):
        write(self.up, self.GONE, "echo gone\n")
        self.publish("one more script")
        (self.up / self.GONE).unlink()
        self.publish("and it is gone")
        write(self.clone, self.GONE, "echo gone\n")
        write(self.clone, self.MINE, "echo mine\n")
        self.commit("a script of mine beside the engine's")
        res = self.synced("--self-heal")
        self.assertEqual(self.read(self.MINE), "echo mine\n")
        self.assertIn(self.MINE, res.stdout + res.stderr)
        self.assertFalse((self.clone / self.GONE).exists())
        done = self.landing("commit", "--message", "engine 1.9.0")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        held = git(self.clone, "ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines()
        self.assertIn(self.MINE, held)
        self.assertNotIn(self.GONE, held)
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout, "")


class InstallerInsideTests(InstallCase):
    """The installer an update starts writes into the clone too, and that is the update's."""

    PAGES = ("zettelkasten/minder-memory.md", "zettelkasten/5_meta/help/guide.md")
    SKILL = "integrations/claude-code/skills/minder-mem-gamma/SKILL.md"

    def setUp(self):
        super().setUp()
        write(self.clone, ".engine-migrations-applied", "".join(
            f"{p.name}\n" for p in sorted((self.clone / "scripts/migrations").glob("*.sh"))))
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "ledger")
        self.up = self.tmp / "up"
        git(self.tmp, "clone", "-q", str(self.clone), str(self.up))
        git(self.clone, "remote", "add", "upstream", str(self.up))
        write(self.up, "integrations/VERSION", "1.10.0\n")
        write(self.up, self.SKILL, "gamma\n")
        git(self.up, "add", "-A")
        git(self.up, "commit", "-qm", "1.10.0")

    def update(self) -> None:
        git(self.clone, "rm", "-q", *self.PAGES)
        git(self.clone, "commit", "-qm", "without these pages")
        write(self.clone, "zettelkasten/open.md", "my note\n")
        # The second run of the installer links what only a commit makes safe to link: a new skill.
        for args in (["bash", SYNC], [sys.executable, "scripts/lib/landing.py", "commit",
                                      "--message", "engine 1.10.0"],
                     ["bash", "integrations/claude-code/install.sh", "--if-present"]):
            res = subprocess.run(args, cwd=str(self.clone), env=clean_env(self.user),
                                 capture_output=True, text=True, encoding="utf-8")
            skipped = args[-1] == "--if-present" and res.returncode == 3   # a home nobody wired
            self.assertTrue(res.returncode == 0 or skipped, (res.stdout + res.stderr)[-3000:])
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout,
                         "?? zettelkasten/open.md\n", "a run after the commit has nothing left to write here")

    def test_its_pages_are_in_the_commit_and_an_open_note_is_not(self):
        self.installed()
        self.update()
        self.assertTrue((self.home / "skills/minder-mem-gamma/SKILL.md").is_file())
        held = git(self.clone, "ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines()
        self.assertEqual([p for p in self.PAGES if p not in held], [])

    def test_a_home_the_user_unwired_stays_unwired(self):
        self.installed()
        self.uninstalled()
        before = tree(self.user, everything=True)
        self.update()
        self.assertEqual(tree(self.user, everything=True), before)

    def said_by_the_sync(self) -> str:
        res = subprocess.run(["bash", SYNC], cwd=str(self.clone), env=clean_env(self.user),
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, (res.stdout + res.stderr)[-3000:])
        return res.stdout

    def test_pages_only_this_machine_holds_are_refreshed_and_not_left_to_the_owner(self):
        page = self.PAGES[1]
        for text, named in (("# Guide\n", False), (None, True)):
            with self.subTest(named=named):
                git(self.clone, "rm", "-q", "--cached", "--ignore-unmatch", page)
                git(self.clone, "commit", "-q", "--allow-empty", "-m", "the pages were never committed")
                write(self.clone, page, text or "# Guide\n")
                write(self.up, "integrations/obsidian/guide.md", f"# Guide {named}\n")
                write(self.up, "integrations/VERSION", f"1.11.{int(named)}\n")
                git(self.up, "commit", "-qam", "a newer page")
                self.said_by_the_sync()
                self.assertEqual((self.clone / page).read_text(encoding="utf-8"), f"# Guide {named}\n")
                if text is None:
                    write(self.clone, page, "# Guide\nmy line\n")
                res = subprocess.run([sys.executable, "scripts/lib/landing.py", "commit", "--message", "x"],
                                     cwd=str(self.clone), env=clean_env(self.user), check=True,
                                     capture_output=True, text=True, encoding="utf-8")
                self.assertIs(f"left to you: {page}" in res.stderr, named, res.stderr)
                self.assertEqual(git(self.clone, "ls-files", "--", page).stdout, "")

    def test_what_only_the_owner_can_put_right_is_no_refresh_of_the_home(self):
        self.installed()
        write(self.clone, ".claude/CLAUDE.md", "my entry\n")
        git(self.clone, "add", "-f", ".claude/CLAUDE.md")
        git(self.clone, "commit", "-qm", "mine")
        self.said_by_the_sync()
        for command in ([sys.executable, "scripts/lib/landing.py", "commit", "--message", "1.10.0"],
                        ["bash", *self.AFTER.split()]):
            subprocess.run(command, cwd=str(self.clone), env=clean_env(self.user), capture_output=True)
        res = subprocess.run(["bash", SYNC], cwd=str(self.clone), env=clean_env(self.user),
                             capture_output=True, text=True, encoding="utf-8")
        self.assertIn("already current", res.stdout)
        self.assertNotIn("was refreshed", res.stdout)
        self.assertIn("git rm .claude/CLAUDE.md", res.stderr)
        self.assertIn("Left for you", res.stderr)
        (self.home / "skills/minder-mem-gamma").unlink()
        self.assertIn("was refreshed", self.said_by_the_sync())

    AFTER = "integrations/claude-code/install.sh --if-present"

    def test_it_names_the_run_after_the_commit_while_a_skill_waits(self):
        self.installed()
        said = self.said_by_the_sync()
        self.assertFalse(os.path.lexists(self.home / "skills/minder-mem-gamma"))
        self.assertIn(self.AFTER, said)
        self.assertLess(said.index("landing.py commit"), said.index(self.AFTER))

    def test_it_names_it_while_links_wait_to_move_to_the_newer_name(self):
        """They work meanwhile, so nothing else says that a run is left."""
        git(self.up, "rm", "-q", self.SKILL)
        git(self.up, "mv", OLD_SKILLS, NEW_SKILLS)
        git(self.up, "commit", "-qm", "the move")
        self.installed()
        self.assertIn(self.AFTER, self.said_by_the_sync())
        for command in ([sys.executable, "scripts/lib/landing.py", "commit", "--message", "1.10.0"],
                        ["bash", *self.AFTER.split()]):
            subprocess.run(command, cwd=str(self.clone), env=clean_env(self.user), check=True,
                           capture_output=True)
        links = [link for link in (self.home / "skills").iterdir() if link.name not in LATE]
        self.assertTrue(links)
        for link in links:
            self.assertIn(NEW_SKILLS, Path(os.path.realpath(link)).as_posix())
        self.assertNotIn(self.AFTER, self.said_by_the_sync())

    def with_codex(self) -> Path:
        agents = write(self.user, ".codex/AGENTS.md", "# Mine\n")
        write(self.clone, ".agents/skills/minder-mem-search/SKILL.md", "search\n")
        for path in sorted((REPO / "zettelkasten/_system/scripts").glob("*.py")):
            write(self.clone, f"zettelkasten/_system/scripts/{path.name}", path.read_bytes())
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "skills for Codex")
        return agents

    def test_it_asks_about_codex_at_the_end_until_there_is_an_answer(self):
        self.installed()
        agents, asked = self.with_codex(), "Codex is not connected"
        for _ in range(2):
            last = self.said_by_the_sync().rpartition("[sync] ")[2]
            for words in (asked, "OpenAI", "asks the person and waits", "--with codex", "--without codex"):
                self.assertIn(words, last)
            self.assertEqual([p.name for p in agents.parent.iterdir()], ["AGENTS.md"])
            self.assertEqual(agents.read_text(encoding="utf-8"), "# Mine\n")
        self.installed("--without", "codex")
        self.assertNotIn(asked, self.said_by_the_sync())
        self.assertEqual(agents.read_text(encoding="utf-8"), "# Mine\n")
        self.installed("--with", "codex")
        self.assertNotIn(asked, self.said_by_the_sync())
        self.assertIn(BEGIN, agents.read_text(encoding="utf-8"))

    def test_a_codex_home_that_is_refused_does_not_hold_claude_code_back(self):
        self.installed()
        agents = self.with_codex()
        self.installed("--with", "codex")
        kept = self.tmp / "AGENTS.md"
        agents.rename(kept)
        agents.symlink_to(kept)
        before = kept.read_text(encoding="utf-8")
        (self.home / "minder-memory/advisory-baseline.md").unlink()
        res = subprocess.run(["bash", SYNC], cwd=str(self.clone), env=clean_env(self.user),
                             capture_output=True, text=True, encoding="utf-8")
        self.assertTrue((self.home / "minder-memory/advisory-baseline.md").is_file(), res.stdout)
        self.assertIn("--without codex", res.stderr)
        self.assertIn("the wiring in your home", res.stdout + res.stderr)
        self.assertEqual(kept.read_text(encoding="utf-8"), before)

    def test_it_names_none_to_a_home_nobody_wired(self):
        self.assertNotIn(self.AFTER, self.said_by_the_sync())

    def test_it_names_no_such_run_when_nothing_waits(self):
        git(self.up, "rm", "-q", self.SKILL)
        git(self.up, "commit", "-qm", "no new skill")
        self.installed()
        said = self.said_by_the_sync()
        self.assertIn("landing.py commit", said)
        self.assertNotIn(self.AFTER, said)


class AfterTheMoveTests(MoveCase):
    """What an update leaves of the older names."""

    def test_an_edit_at_an_older_name_is_named_with_both_and_as_no_longer_the_one_that_runs(self):
        old, new = (f"{folder}/{LINT}" for folder in (OLD_SKILLS, NEW_SKILLS))
        write(self.clone, f"{old}/SKILL.md", "my lint\n")
        write(self.clone, "docs/a.md", "a, mine\n")
        self.commit("my edits")
        self.synced()
        self.commit("engine 1.9.0")
        said = self.synced().stdout        # nothing lands now: what it says is of the two edits
        for named in (f"{old}/SKILL.md", new, "docs/a.md"):
            self.assertIn(named, said)
        self.assertEqual(len(re.findall(r"no longer[^.\n]*\bruns?\b", said)), 1, said)

    def ship_and_retire(self) -> None:
        """A skill under a former name: shipped, in the clone, and gone from the release."""
        self.left = [f"{folder}/{FORMER_SKILL}" for folder in (OLD_SKILLS, DISCOVERY)]
        for root in (self.up, self.clone):
            for folder in self.left:
                write(root, f"{folder}/SKILL.md", "the former save\n")
        self.publish("under the former name")
        self.commit("the engine as it was")
        for folder in self.left:
            shutil.rmtree(self.up / folder)
        write(self.up, ".engine-manifest.yml",
              manifest(*NEW_LISTED, retired=(RETIRED, TOOL, *self.left)))
        self.publish("renamed")

    def assertNothingLeft(self) -> None:
        held = git(self.clone, "ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines()
        open_ = git(self.clone, "status", "--porcelain", "-uall").stdout.splitlines()
        self.assertEqual([p for p in [*held, *open_] if FORMER_SKILL in p], [])
        fresh = self.tmp / "scheduler"
        git(self.tmp, "clone", "-q", str(self.clone), str(fresh))
        res = subprocess.run(["bash", "scripts/scheduler/ensure-skills.sh"], cwd=str(fresh),
                             capture_output=True, text=True, encoding="utf-8", env=self.env())
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        shutil.rmtree(fresh)

    def landed(self) -> None:
        self.synced()
        res = self.landing("commit", "--message", "engine 1.9.0")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_the_former_names_leave_in_the_updates_own_commit(self):
        def by_the_script():
            self.landed()

        def by_the_script_after_the_older_text_stopped():
            self.first_update()
            self.landed()

        def by_the_script_after_only_the_folder_was_emptied():
            shutil.rmtree(self.clone / DISCOVERY)
            self.landed()

        for route in (by_the_script, by_the_script_after_the_older_text_stopped,
                      by_the_script_after_only_the_folder_was_emptied):
            with self.subTest(route.__name__):
                shutil.rmtree(self.clone)
                shutil.rmtree(self.up)
                self.setUp()
                self.ship_and_retire()
                route()
                self.assertNothingLeft()


PEOPLE = "zettelkasten/3_resources/people/PEOPLE.md"
PEOPLE_HEADER = """---
registry:
  identity: the person id
  prose_sections:
    - "_preamble"
    - "## People"
    - "## Removed"
---
"""
PEOPLE_TABLE = "| ID | Name |\n|---|---|\n"


def _prose(words: str) -> dict:
    """The engine's text of each section, up to its table."""
    return {"_preamble": f"# People Registry\n\n**Last Updated:** DATE\n\nThe {words} preamble.\n\n",
            "## People": f"## People\n\nThe {words} order of the rows.\n\n",
            "## Removed": f"## Removed\n\nThe {words} rule of retirement.\n\n"}


def _people(prose: dict, *, date: str, people: str = "", removed: str = "", own: str = "") -> str:
    return (PEOPLE_HEADER + "\n" + prose["_preamble"].replace("DATE", date)
            + prose["## People"] + PEOPLE_TABLE + people + "\n" + own
            + prose["## Removed"] + PEOPLE_TABLE + removed)


class PeopleProseTests(LandingCase):
    """The engine's text above the tables of `PEOPLE.md` is kept current, section by section."""

    MINE = {"date": "2026-07-01", "people": "| ivan-petrov | Ivan Petrov |\n",
            "removed": "| john-doe | John Doe |\n", "own": "## My circles\n\nMy own words.\n\n"}

    def setUp(self):
        super().setUp()
        digests: dict = {}
        for words in ("early", "current"):
            for name, text in _prose(words).items():
                undated = text.replace("**Last Updated:** DATE", "**Last Updated:**")
                digests.setdefault(name, []).append(
                    hashlib.sha256(undated.encode("utf-8")).hexdigest())
        template = PEOPLE.replace(".md", ".template.md")
        write(self.up, spec.HISTORY_REL, json.dumps({template: digests}, indent=2) + "\n")
        write(self.up, PEOPLE, _people(_prose("current"), date="2026-09-01"))
        write(self.up, ".engine-manifest.yml", manifest("extra/", spec.HISTORY_REL).replace(
            "template: []", f"template:\n  - {template}"))
        self.publish("the people registry")

    def test_the_text_above_every_table_follows_and_the_rows_stay(self):
        write(self.clone, PEOPLE, _people(_prose("early"), **self.MINE))
        self.commit("my people")
        self.synced()
        self.assertEqual(self.read(PEOPLE), _people(_prose("current"), **self.MINE))

    def test_an_edited_section_is_refused_and_named_and_the_clean_ones_follow(self):
        edited = _prose("early")["## People"] + "My own remark.\n\n"
        write(self.clone, PEOPLE, _people({**_prose("early"), "## People": edited}, **self.MINE))
        self.commit("my people, with a remark")
        res = self.sync()
        self.assertEqual(self.read(PEOPLE),
                         _people({**_prose("current"), "## People": edited}, **self.MINE))
        refused = [ln for ln in (res.stdout + res.stderr).splitlines()
                   if PEOPLE in ln and "## People" in ln]
        self.assertTrue(refused, (res.stdout + res.stderr)[-1500:])
        self.assertEqual(self.read("docs/a.md"), "a, 1.9.0\n", "the rest of the update did not land")


class HelpTextTests(LandingCase):

    def test_the_help_is_the_whole_header(self):
        res = self.sync("--help")
        self.assertEqual(res.returncode, 0)
        header = []
        for line in self.read(SYNC).splitlines()[1:]:
            if not line.startswith("#"):
                break
            header.append(line.lstrip("#").strip())
        said = [line.lstrip("#").strip() for line in res.stdout.splitlines()]
        self.assertIn("sync itself", " ".join(said))
        self.assertEqual([h for h in header if h and h not in said], [])
        self.assertNotIn("set -euo pipefail", res.stdout)


if __name__ == "__main__":
    unittest.main()
