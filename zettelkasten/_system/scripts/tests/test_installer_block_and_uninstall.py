"""The managed block in `CLAUDE.md`, and what `uninstall.sh` gives back.

The file belongs to the user; the span between our two markers is the engine's.
A layout in which the span cannot be told from the user's or another tool's text
is refused with 2 and nothing is written anywhere in the home.
"""

from __future__ import annotations

import os
import shutil
import stat
import unittest

from ._install_fixture import (BEGIN, END, HOT, RECORD, WIRED, InstallCase, backups, make_clone,
                               state_of, strings, tree, write)

OLD_BLOCK = f"{BEGIN}\n## Old\n- @~/.claude/rules/minder-memory.md\n{END}\n"
FB, FE = "<!-- BEGIN OTHER-TOOL — managed -->", "<!-- END OTHER-TOOL -->"
GB, GE = "<!-- OTHER-TOOL BEGIN — managed -->", "<!-- OTHER-TOOL END -->"
COPY = {"MINDER_MEMORY_INSTALL_MODE": "copy"}


class BlockCase(InstallCase):

    @property
    def block(self) -> str:
        return state_of(WIRED, self.clone)["claude_md"]

    def given(self, text) -> dict:
        write(self.home, "CLAUDE.md", text)
        write(self.home, "skills/own/SKILL.md", "own\n")
        return tree(self.user, everything=True)

    def given_again(self, text) -> dict:
        shutil.rmtree(self.home, ignore_errors=True)
        return self.given(text)


class RefusedLayoutTests(BlockCase):

    # Our markers unpaired or out of order: `test_install_hot_wiring.py`.
    LAYOUTS = {
        "ours inside another tool's": f"{FB}\n{OLD_BLOCK}{FE}\n",
        "ours inside another tool's, name first": f"{GB}\n{OLD_BLOCK}{GE}\n",
        "another tool's inside ours": f"{BEGIN}\nx\n{FB}\ny\n{FE}\n{END}\n",
        "crossing, theirs first": f"{FB}\n{BEGIN}\n{FE}\n{END}\n",
        "crossing, ours first": f"{BEGIN}\n{GB}\n{END}\n{GE}\n",
        "their unpaired begin inside ours": f"{BEGIN}\nx\n{FB}\ny\n{END}\nafter\n",
        "their unpaired end inside ours": f"{BEGIN}\nx\n{GE}\ny\n{END}\nafter\n",
        "ours never closed, with Windows line ends": f"a\r\n{BEGIN}\r\nb\r\n",
    }

    def test_each_is_refused_and_the_whole_home_is_unchanged(self):
        for name, text in self.LAYOUTS.items():
            with self.subTest(name):
                before = self.given_again(text)
                self.assertRefused(self.install(), before, "CLAUDE.md")

    def test_uninstall_refuses_them_too(self):
        self.wired()
        text = self.text()
        for name in ("ours inside another tool's", "another tool's inside ours"):
            with self.subTest(name):
                write(self.home, "CLAUDE.md", self.LAYOUTS[name])
                before = tree(self.user, everything=True)
                self.assertRefused(self.uninstall(), before, "CLAUDE.md")
        write(self.home, "CLAUDE.md", text)
        self.uninstalled()


class AcceptedLayoutTests(BlockCase):

    def test_a_block_of_ours_is_replaced_in_place(self):
        self.given(f"before\n\n{OLD_BLOCK}\nafter\n")
        self.installed()
        self.assertEqual(self.text(), f"before\n\n{self.block}\nafter\n")

    def test_another_tools_block_beside_ours_is_left_alone(self):
        for name, begin, end in (("BEGIN X", FB, FE), ("X BEGIN", GB, GE)):
            with self.subTest(name):
                theirs = f"{begin}\ntheirs\n{end}\n"
                self.given_again(f"{theirs}{OLD_BLOCK}{theirs}")
                self.installed()
                self.assertEqual(self.text(), f"{theirs}{self.block}{theirs}")

    def test_broken_text_of_another_tool_outside_our_span_is_its_own_business(self):
        for name, stray in (("begin", FB), ("end", GE), ("end before begin", f"{FE}\n{FB}")):
            with self.subTest(name):
                self.given_again(f"{stray}\ntext\n{OLD_BLOCK}more\n")
                self.installed()
                self.assertEqual(self.text(), f"{stray}\ntext\n{self.block}more\n")

    def test_markers_quoted_in_a_fence_are_text(self):
        for name, fence in (("backticks", "```"), ("tildes", "~~~"), ("four backticks", "````")):
            with self.subTest(name):
                example = f"{fence}md\n{BEGIN}\n{fence}\n"
                self.given_again(f"example:\n{example}{OLD_BLOCK}{example}")
                self.installed()
                self.assertEqual(self.text(), f"example:\n{example}{self.block}{example}")

    def test_a_fence_closes_only_with_its_own_kind(self):
        example = f"~~~\n```\n{END}\n~~~\n"
        self.given(f"{example}{OLD_BLOCK}")
        self.installed()
        self.assertEqual(self.text(), f"{example}{self.block}")

    def test_a_marker_inside_a_sentence_is_text(self):
        line = f"The span opens with {BEGIN} and that is all.\n"
        self.given(line)
        self.installed()
        self.assertTrue(self.text().startswith(line))
        self.assertTrue(self.text().endswith(self.block))

    def test_the_block_is_added_after_the_users_text(self):
        for name, text in {"ends with a newline": "# Mine\n", "no final newline": "# Mine",
                           "several blank lines": "# Mine\n\n\n"}.items():
            with self.subTest(name):
                self.given_again(text)
                self.installed()
                self.assertTrue(self.text().startswith(text))
                self.assertTrue(self.text().endswith(self.block))
                self.assertIn(f"\n{BEGIN}\n", self.text(), "the marker does not start a line")

    def test_windows_line_ends_of_the_user_survive(self):
        self.given("one\r\ntwo\r\n" + OLD_BLOCK.replace("\n", "\r\n") + "three\r\n")
        self.installed()
        text = self.text()
        self.assertTrue(text.startswith("one\r\ntwo\r\n"))
        self.assertTrue(text.endswith("three\r\n"))
        self.assertEqual(text.replace("\r\n", "\n"), f"one\ntwo\n{self.block}three\n")
        before = tree(self.home, everything=True)
        self.installed()
        self.assertEqual(tree(self.home, everything=True), before, "the second run is not a no-op")

    def test_text_that_is_not_utf_8_survives(self):
        raw = b"caf\xe9\n"
        self.given(raw)
        self.installed()
        self.assertTrue(self.claude_md.read_bytes().startswith(raw))


class FileItselfTests(BlockCase):

    def test_a_linked_file_is_written_through_and_keeps_its_mode(self):
        real = write(self.tmp, "dotfiles/claude/instructions.md", "# Mine\n")
        real.chmod(0o600)
        self.home.mkdir()
        self.claude_md.symlink_to(real)
        self.installed()
        self.assertTrue(self.claude_md.is_symlink(), "the link was replaced by a file")
        self.assertIn(BEGIN, real.read_text(encoding="utf-8"))
        self.assertEqual(stat.S_IMODE(real.stat().st_mode), 0o600)
        self.assertEqual(sorted(p.name for p in real.parent.iterdir()), ["instructions.md"])

    def test_a_linked_file_gets_its_bytes_back(self):
        real = write(self.tmp, "dotfiles/claude/instructions.md", "# Mine\n")
        self.home.mkdir()
        self.claude_md.symlink_to(real)
        self.installed()
        self.uninstalled()
        self.assertTrue(self.claude_md.is_symlink())
        self.assertEqual(real.read_bytes(), b"# Mine\n")

    def test_an_ordinary_file_keeps_its_mode(self):
        self.given("# Mine\n")
        self.claude_md.chmod(0o640)
        self.installed()
        self.assertEqual(stat.S_IMODE(self.claude_md.stat().st_mode), 0o640)

    def test_a_hand_edited_block_is_kept_in_the_backup(self):
        self.wired()
        edited = self.text().replace("- @~/.claude/minder-memory/constitution-capture.md",
                                     "- my words here")
        self.claude_md.write_text(edited, encoding="utf-8")
        self.installed()
        self.assertEqual(self.text(), self.block)
        self.assertTrue(any("- my words here" in p.read_text(encoding="utf-8")
                            for p in backups(self.home)))


class UninstallTests(BlockCase):

    SHAPES = {
        "a newline at the end": b"# Mine\n",
        "no newline at the end": b"# Mine",
        "blank lines at the end": b"# Mine\n\n\n",
        "windows line ends": b"# Mine\r\n\r\ntext\r\n",
        "empty": b"",
        "a single newline": b"\n",
        "not utf-8": b"caf\xe9",
    }

    def test_the_bytes_of_the_file_come_back(self):
        for name, raw in self.SHAPES.items():
            with self.subTest(name):
                self.given_again(raw)
                self.installed()
                self.uninstalled()
                self.assertTrue(self.claude_md.is_file(), "the user's file was deleted")
                self.assertEqual(self.claude_md.read_bytes(), raw)

    def test_text_the_user_added_later_stays(self):
        self.given("# Mine\n")
        self.installed()
        self.claude_md.write_text(self.text() + "added later\n", encoding="utf-8")
        self.uninstalled()
        text = self.text()
        self.assertTrue(text.startswith("# Mine\n"))
        self.assertTrue(text.endswith("added later\n"))
        self.assertNotIn(BEGIN, text)

    def test_a_file_the_installer_created_goes_with_it(self):
        self.wired()
        self.uninstalled()
        self.assertFalse(self.claude_md.exists())

    def test_a_file_the_installer_created_stays_once_it_holds_something(self):
        self.wired()
        self.claude_md.write_text(self.text() + "\n# Mine now\n", encoding="utf-8")
        self.uninstalled()
        self.assertIn("# Mine now\n", self.text())
        self.assertNotIn(BEGIN, self.text())

    def test_without_a_record_the_file_is_not_deleted_and_lines_are_not_joined(self):
        """What cannot be proven is not undone."""
        for name, text in {"only the block": self.block, "text on both sides":
                           f"above\n{self.block}below\n"}.items():
            with self.subTest(name):
                shutil.rmtree(self.home, ignore_errors=True)
                self.installed()
                (self.home / RECORD).unlink(missing_ok=True)
                self.claude_md.write_text(text, encoding="utf-8")
                self.uninstalled()
                self.assertTrue(self.claude_md.is_file())
                self.assertEqual(self.text(), text.replace(self.block, ""))

    def test_the_wiring_and_the_folders_it_made_are_gone(self):
        self.wired()
        self.uninstalled()
        self.assertEqual(tree(self.home), {}, "the installer left something behind")

    def test_the_users_own_entries_and_empty_folders_stay(self):
        write(self.home, "skills/own/SKILL.md", "own\n")
        (self.home / "agents").mkdir()
        (self.home / "commands/minder").mkdir(parents=True)
        before = tree(self.home)
        self.installed()
        self.uninstalled()
        self.assertEqual(tree(self.home), before)

    def test_a_displaced_file_goes_back_to_its_place(self):
        write(self.home, "minder-memory/advisory-baseline.md", "my file\n")
        write(self.home, "skills/minder-mem-alpha/SKILL.md", "my skill\n")
        before = tree(self.home)
        self.installed()
        self.installed()
        self.uninstalled()
        self.assertEqual(tree(self.home), before)

    def test_an_identical_copy_that_stood_there_before_us_comes_back(self):
        """Equal text is no proof that the installer put it there."""
        for env in ({}, COPY):
            with self.subTest(**env):
                shutil.rmtree(self.home, ignore_errors=True)
                write(self.home, "minder-memory/advisory-baseline.md", "# advisory-baseline.md\n")
                shutil.copytree(self.clone / "integrations/claude-code/skills/minder-mem-alpha",
                                self.home / "skills/minder-mem-alpha")
                shutil.copy(self.clone / ".claude/agents/minder-mem-role.md", self.home)
                (self.home / "agents").mkdir()
                (self.home / "minder-mem-role.md").rename(self.home / "agents/minder-mem-role.md")
                before = tree(self.home)
                self.installed(env=env)
                self.installed(env=env)
                self.assertEqual(self.check()[0], 0)
                self.uninstalled()
                self.assertEqual(tree(self.home), before)

    def test_backups_an_older_installer_left_are_named_and_stay(self):
        self.wired()
        res = self.uninstalled()
        self.assertNotIn(".minder-memory-backup-", res.stdout + res.stderr)
        old = ".minder-memory-backup-20260101-101010"
        write(self.home, f"{old}/agents/minder-mem-role.md", "my agent\n")
        self.installed()
        res = self.uninstalled()
        self.assertIn(old, res.stdout + res.stderr)
        self.assertEqual((self.home / old / "agents/minder-mem-role.md").read_text(
            encoding="utf-8"), "my agent\n")

    def test_a_displaced_file_is_not_put_over_something_newer(self):
        write(self.home, "minder-memory/advisory-baseline.md", "older\n")
        self.installed()
        place = self.home / "minder-memory/advisory-baseline.md"
        place.unlink()
        place.write_text("newer\n", encoding="utf-8")
        res = self.uninstalled()
        self.assertEqual(place.read_text(encoding="utf-8"), "newer\n")
        self.assertIn("older\n", [p.read_text(encoding="utf-8") for p in backups(self.home)])
        self.assertIn("advisory-baseline.md", res.stdout + res.stderr)

    def test_a_backup_the_user_edited_goes_back_as_edited(self):
        write(self.home, "minder-memory/advisory-baseline.md", "older\n")
        self.installed()
        backup = backups(self.home)
        self.assertEqual(len(backup), 1)
        backup[0].write_text("edited in the backup\n", encoding="utf-8")
        self.uninstalled()
        self.assertEqual((self.home / "minder-memory/advisory-baseline.md").read_text(
            encoding="utf-8"), "edited in the backup\n")

    def test_copies_go_and_an_edited_copy_stays(self):
        self.wired(env=COPY)
        self.assertIn("copy", strings(self.record()))
        write(self.home, "skills/minder-mem-beta/SKILL.md", "edited by hand\n")
        res = self.uninstalled()
        self.assertFalse((self.home / "skills/minder-mem-alpha").exists())
        self.assertFalse((self.home / "minder-memory/advisory-baseline.md").exists())
        self.assertEqual((self.home / "skills/minder-mem-beta/SKILL.md").read_text(
            encoding="utf-8"), "edited by hand\n")
        self.assertIn("minder-mem-beta", res.stdout + res.stderr)

    def test_the_wiring_of_another_live_clone_is_not_removed(self):
        other = make_clone(self.tmp / "other")
        self.wired(clone=other)
        before = tree(self.user, everything=True)
        self.assertSkipped(self.uninstall(), before, str(other))

    def test_a_machine_with_nothing_of_ours_is_done(self):
        for name, prepare in {"no home": lambda: None,
                              "a home of the user's": lambda: self.given("# Mine\n")}.items():
            with self.subTest(name):
                prepare()
                before = tree(self.user, everything=True)
                self.uninstalled()
                self.assertEqual(tree(self.user, everything=True), before)

    def test_an_unreadable_record_removes_only_what_the_links_prove(self):
        write(self.home, "minder-memory/advisory-baseline.md", "my file\n")
        self.installed()
        write(self.home, "skills/own/SKILL.md", "own\n")
        (self.home / RECORD).write_text("{", encoding="utf-8")
        self.uninstall()
        self.assertEqual((self.home / "skills/own/SKILL.md").read_text(encoding="utf-8"), "own\n")
        everywhere = [p.read_text(encoding="utf-8") for p in self.home.rglob("*") if p.is_file()]
        self.assertIn("my file\n", everywhere)
        for name in HOT:
            self.assertFalse(os.path.islink(self.home / "minder-memory" / name), name)

    def test_a_killed_uninstall_is_finished_by_the_same_command(self):
        write(self.home, "CLAUDE.md", "# Mine\n")
        write(self.home, "minder-memory/advisory-baseline.md", "my file\n")
        before = tree(self.home)
        self.installed()
        res = self.uninstall(env=self.fault("kill", on="CLAUDE.md"))
        self.assertNotEqual(res.returncode, 0, "the fault did not reach the uninstaller")
        self.assertTrue(self.text().startswith("# Mine\n"))
        self.uninstalled()
        self.assertEqual(tree(self.home), before)

    def test_install_after_uninstall_is_a_fresh_install(self):
        self.wired()
        first = tree(self.home)
        self.uninstalled()
        self.installed()
        self.assertEqual(tree(self.home), first)


if __name__ == "__main__":
    unittest.main()
