"""This machine's own copy of `AGENTS.md`: who gets one, how git is kept from it, and what the
update makes of the two things that can stand at `.claude/CLAUDE.md`.

A *tracked* file there is an entry of an older release or the owner's text; it is named, and
goes by the rules of a retired path. An *untracked and ignored* one belongs to this machine:
no commit, update or retirement touches it.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from ._install_fixture import ENTRY, clean_env, git, tree, write
from ._move_fixture import MIRROR, SHALLOW, TEMPLATE, MoveCase
from .test_installer_ancestors import AncestorCase

EXCLUDE = ".git/info/exclude"
RULE_LINE = f"/{MIRROR}"


class EntryCase(AncestorCase):

    def exclude(self) -> list:
        path = self.clone / EXCLUDE
        return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []

    def assertNoCopy(self, state: str = "not needed") -> None:
        self.assertEqual(self.entry()[1], state)
        self.assertFalse(self.copy.exists())
        self.assertNotIn(RULE_LINE, self.exclude())

    def mute(self) -> Path:
        return write(self.host, "CLAUDE.md", "host\n")

    def options(self, value: str, name: str = "cc-plugin-agents-md@builtin") -> None:
        write(self.home, "settings.json", json.dumps(
            {"pluginConfigs": {name: {"options": {"instructionFiles": value}}}}))

    def program(self, says: str) -> dict:
        """A `claude` first in PATH that answers `--version` with this."""
        path = write(self.tmp, "bin/claude", f"#!/bin/sh\n{says}\n")
        path.chmod(0o755)
        return {"PATH": os.pathsep.join([str(path.parent), clean_env(self.user)["PATH"]])}

    def reason(self, **kw) -> tuple:
        _, payload = self.check(**kw)
        return payload["entry"]["state"], payload["entry"]["reason"]


class WhoNeedsItTests(EntryCase):

    def test_a_file_above_and_the_setting_that_reads_both(self):
        self.mute()
        self.installed()
        self.assertEqual(self.reason(), ("present", "muted"))
        self.assertCopy()
        self.options("claude-md-and-agents-md")
        self.installed()
        self.assertNoCopy()

    def test_the_setting_that_reads_claude_files_only(self):
        for name in ("cc-plugin-agents-md@builtin", "agents-md@builtin"):
            with self.subTest(name):
                self.options("claude-md", name)
                said = self.installed()
                self.assertEqual(self.reason(), ("present", "setting"))
                self.assertCopy()
                self.assertIn("instructionFiles", said.stdout + said.stderr)
                self.options("claude-md-and-agents-md", name)
                self.installed()
                self.assertNoCopy()

    def test_with_managed_instructions_only_no_file_helps_and_it_is_said(self):
        self.mute()
        self.options("managed-only")
        self.installed()
        self.assertNoCopy()
        _, payload = self.check()
        self.assertTrue(any("managed-only" in note
                            for note in payload["runtimes"]["claude-code"]["notes"]), payload)

    def test_settings_that_cannot_be_read_count_as_unset(self):
        for text in ("{ not json", "[]", '{"pluginConfigs": []}',
                     '{"pluginConfigs": {"agents-md@builtin": null}}'):
            with self.subTest(text):
                write(self.home, "settings.json", text)
                self.installed()
                self.assertNoCopy()

    @unittest.skipIf(os.name == "nt", "the stand-in for the program is a shell script")
    def test_a_version_that_does_not_read_the_entry(self):
        for says, state in (("echo '2.1.276 (Claude Code)'", ("present", "version")),
                            ("echo '2.1.277 (Claude Code)'", ("not needed", "")),
                            ("echo '1.9.999 (Claude Code)'", ("present", "version")),
                            ("echo '3.0.0 (Claude Code)'", ("not needed", "")),
                            ("echo no number", ("not needed", "")),
                            ("exit 1", ("not needed", ""))):
            with self.subTest(says):
                env = self.program(says)
                self.installed(env=env)
                self.assertEqual(self.reason(env=env), state)
                self.assertEqual(self.copy.exists(), state[0] == "present")

    def test_a_machine_without_the_command_needs_none(self):
        self.installed()
        self.assertNoCopy()


class IgnoredTests(EntryCase):

    def status(self) -> str:
        return git(self.clone, "status", "--porcelain", "--untracked-files=all").stdout

    def test_no_commit_takes_it(self):
        self.mute()
        before = self.status()
        self.installed()
        self.assertCopy()
        self.assertEqual(self.status(), before)
        git(self.clone, "add", "-A")
        self.assertEqual(git(self.clone, "ls-files", "--", MIRROR).stdout, "")

    def test_the_owners_lines_in_the_ignore_file_stay_as_they_are(self):
        for held in ("", "mine", "mine\n", "mine\r\n"):
            with self.subTest(held):
                write(self.clone, EXCLUDE, held)
                above = self.mute()
                self.installed()
                self.installed()
                self.assertEqual(self.exclude().count(RULE_LINE), 1)
                self.assertTrue((self.clone / EXCLUDE).read_bytes().startswith(held.encode()))
                above.unlink()
                self.installed()
                self.assertNoCopy()
                self.assertEqual((self.clone / EXCLUDE).read_bytes().rstrip(b"\r\n"),
                                 held.encode().rstrip(b"\r\n"))

    def test_an_owner_who_ignores_it_already_needs_no_line(self):
        self.mute()
        write(self.clone, EXCLUDE, f"{MIRROR}\n")
        self.installed()
        self.assertCopy()
        self.assertEqual(self.exclude(), [MIRROR])

    def test_a_negation_of_the_owners_wins(self):
        self.mute()
        for rel in (".gitignore", ".claude/.gitignore", EXCLUDE):
            line = "!CLAUDE.md\n" if rel == ".claude/.gitignore" else f"!/{MIRROR}\n"
            with self.subTest(rel):
                path = self.clone / rel
                held = path.read_bytes() if path.exists() else None
                write(self.clone, rel, (held or b"") + line.encode())
                said = self.installed()
                rc, state, _ = self.entry()
                self.assertEqual((rc, state), (1, "not ignored"))
                self.assertFalse(self.copy.exists())
                self.assertIn("check-ignore", said.stdout + said.stderr)
                self.assertNotIn(RULE_LINE, self.exclude())
                path.unlink() if held is None else path.write_bytes(held)
        self.installed()
        self.assertEqual(self.entry()[:2], (0, "present"))

    def test_an_edited_gitignore_is_no_obstacle_and_is_not_touched(self):
        self.mute()
        path = write(self.clone, ".gitignore", "*.mine\n!keep.mine\n")
        self.installed()
        self.assertCopy()
        self.assertEqual(path.read_text(encoding="utf-8"), "*.mine\n!keep.mine\n")

    def test_uninstall_takes_the_line_and_the_copy(self):
        self.mute()
        self.installed()
        self.uninstalled()
        self.assertFalse(self.copy.exists())
        self.assertNotIn(RULE_LINE, self.exclude())
        self.assertFalse(any("machine's copy" in line for line in self.exclude()))

    def test_a_linked_worktree_shares_the_ignore_file(self):
        """`info/exclude` of a linked worktree is the main clone's; git is asked where it is."""
        self.mute()
        self.installed()
        linked = self.team / "linked"
        git(self.clone, "worktree", "add", "-q", str(linked))
        write(linked, MIRROR, "a copy\n")
        self.assertEqual(git(linked, "status", "--porcelain", "--untracked-files=all").stdout, "")


class TrackedTests(EntryCase):

    def setUp(self):
        super().setUp()
        write(self.clone, MIRROR, "<!-- generated -->\n" + ENTRY)
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "mirror")

    def test_it_is_a_finding_that_names_what_to_do_and_is_never_written(self):
        for muted in (False, True):
            with self.subTest(muted=muted):
                if muted:
                    self.mute()
                write(self.clone, "AGENTS.md", ENTRY + "- Two.\n")
                before = tree(self.clone)
                res = self.installed()
                rc, payload = self.check()
                self.assertEqual((rc, payload["status"], payload["entry"]["state"]),
                                 (1, "stale", "tracked"))
                self.assertTrue(any(f"git rm {MIRROR}" in action for action in payload["actions"]))
                self.assertIn(f"git rm {MIRROR}", res.stdout + res.stderr)
                self.assertEqual({k: v for k, v in tree(self.clone).items() if ".git/" not in k},
                                 {k: v for k, v in before.items() if ".git/" not in k})

    def test_uninstall_leaves_it(self):
        self.installed()
        self.uninstalled()
        self.assertTrue(self.copy.is_file())

    def test_once_it_is_out_of_the_index_the_machine_gets_its_copy(self):
        """Between the retirement and the commit of an update."""
        self.mute()
        self.installed()
        git(self.clone, "rm", "-q", MIRROR)
        self.installed()
        self.assertEqual(self.entry()[:2], (0, "present"))
        self.assertCopy()
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "the update")
        self.assertEqual(git(self.clone, "ls-tree", "-r", "--name-only", "HEAD", "--", MIRROR).stdout, "")
        self.assertCopy()


class UpdateTests(MoveCase):
    """The mirror of the older releases, and the copy that stands at its path afterwards."""

    COPY = "a copy for this machine\n"

    def local(self) -> None:
        write(self.clone, EXCLUDE, RULE_LINE + "\n")
        write(self.clone, MIRROR, self.COPY)

    def test_an_untouched_mirror_goes_with_the_first_run_of_the_new_text(self):
        for kind in (self.kind, TEMPLATE, SHALLOW):
            with self.subTest(clone=kind):
                if kind != self.kind:
                    self.clone = self.make(kind)
                self.synced()
                self.assertFalse(self.exists(MIRROR))
                self.assertFalse(self.tracked(MIRROR))

    def test_the_older_text_leaves_it_or_takes_it_and_the_second_update_ends_it(self):
        said = self.first_update()
        self.commit("engine 1.9.0")
        self.synced(*self.asked(said)[2:])
        self.assertFalse(self.exists(MIRROR))
        self.assertFalse(self.tracked(MIRROR))

    def test_an_edited_mirror_is_kept_and_named_with_what_to_do(self):
        mine = self.read(MIRROR) + "- my rule\n"
        for old_text in (True, False):
            with self.subTest(old_text=old_text):
                if not old_text:
                    self.clone = self.make(TEMPLATE)
                write(self.clone, MIRROR, mine)
                self.commit("my rule")
                if old_text:
                    said = self.first_update(kept=[MIRROR])
                    self.commit("engine 1.9.0")
                    self.assertEqual(self.read(MIRROR), mine)
                    self.assertIn(MIRROR, said)
                res = self.synced()
                self.assertEqual(self.read(MIRROR), mine)
                self.assertTrue(self.tracked(MIRROR))
                self.assertIn(f"git rm {MIRROR}", res.stdout + res.stderr)

    def test_the_machines_copy_is_nothing_to_the_update(self):
        self.synced()
        self.commit("engine 1.9.0")
        self.local()
        self.assertNotIn(MIRROR, self.plan())
        self.assertNotIn(MIRROR, self.planned)
        self.assertNotIn(MIRROR, self.retire())
        write(self.up, "docs/a.md", "a, 2.0.0\n")
        self.publish("2.0.0")
        self.synced()
        self.assertEqual(self.read(MIRROR), self.COPY)
        self.assertFalse(self.tracked(MIRROR))

    def test_a_copy_that_replaced_the_mirror_before_the_commit_stays_out_of_it(self):
        """The text of the update gives the machine its copy, then commits what it wrote."""
        self.synced()
        self.local()
        write(self.clone, "zettelkasten/note.md", "open\n")
        res = self.landing("commit", "--message", "engine 1.9.0")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(git(self.clone, "ls-tree", "-r", "--name-only", "HEAD", "--", MIRROR).stdout, "")
        self.assertEqual(self.read(MIRROR), self.COPY)
        self.assertEqual(git(self.clone, "show", "HEAD:docs/a.md").stdout, "a, 1.9.0\n")
        self.assertEqual(git(self.clone, "status", "--porcelain").stdout, " M zettelkasten/note.md\n",
                         "the owner's open note was committed, or something of the update was not")
        self.assertFalse((self.git_dir() / "minder-update-index").exists())

    def test_the_home_it_waits_for_is_the_entry(self):
        """A clone whose owner edited `AGENTS.md`: the release's text is not there yet."""
        write(self.clone, "AGENTS.md", self.read("AGENTS.md") + "- mine\n")
        self.commit("my rule")
        held = self.read(MIRROR)
        res = self.synced()
        self.assertEqual(self.read(MIRROR), held)
        self.assertIn(MIRROR, res.stdout + res.stderr)
        self.assertEqual(self.read("AGENTS.md").splitlines()[-1], "- mine")


if __name__ == "__main__":
    unittest.main()
