"""A write of the installer never takes the place of something it has not read.

A person, or another tool, may write a file while the installer runs. The runs here are
stopped at the moment the new text is being written beside the old one, the file is changed
by hand, and the run goes on.
"""

from __future__ import annotations

import subprocess
import time
import unittest
from pathlib import Path
from typing import Callable, Dict, Optional

from ._install_fixture import (BEGIN, INSTALL, UNINSTALL, InstallCase, backups, clean_env, tree,
                               write)

CHANGED = "changed while this ran"
COPY = {"MINDER_MEMORY_INSTALL_MODE": "copy"}


class SafeWriteCase(InstallCase):

    def temporary(self, name: str) -> int:
        """Which mutation of a traced run opened the new text of `name`."""
        for number, line in enumerate(self.mutations("trace"), 1):
            event, path = line.split("\t")[:2]
            if event == "open" and f"/.{name}" in path and ".minder-new" in path:
                return number
        self.fail(f"no new text of {name} was written")

    def interrupted(self, script: str, at: int, change: Callable[[], None],
                    env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
        """Run `script`, stop it before its mutation number `at`, `change` something, let it go on."""
        fault = self.fault("pause", at=at, name="pause")
        log = Path(fault["INSTALL_FAULT_LOG"])
        running = subprocess.Popen(["bash", str(self.clone / script)], cwd=str(self.tmp),
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", env=clean_env(self.user, **fault, **(env or {})))
        try:
            deadline = time.monotonic() + 60
            while not Path(f"{log}.pid").exists() and running.poll() is None \
                    and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(Path(f"{log}.pid").exists(), "the run never reached the write")
            change()
        finally:
            Path(f"{log}.go").touch()
            said = running.communicate(timeout=120)[0]
        for path in (log, Path(f"{log}.pid"), Path(f"{log}.go")):
            path.unlink()
        return subprocess.CompletedProcess(script, running.returncode, said, "")

    def twin(self, prepare: Callable[[InstallCase], None], script: str, name: str,
             env: Optional[Dict[str, str]] = None) -> int:
        """The number `temporary` gives on another machine in the same state."""
        other = SafeWriteCase()
        other.slot = "twin"
        other.setUp()
        try:
            prepare(other)
            res = other.run_script(script, env={**other.fault("trace", name="trace"), **(env or {})})
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            return other.temporary(name)
        finally:
            other.doCleanups()

    def assertStopped(self, res: subprocess.CompletedProcess) -> None:
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn(CHANGED, res.stdout)
        self.assertEqual([p for p in tree(self.user, everything=True) if ".minder-new" in p], [])


class ChangedMeanwhileTests(SafeWriteCase):

    def add_a_line(self) -> None:
        with self.claude_md.open("a", encoding="utf-8") as handle:
            handle.write("written meanwhile\n")

    def test_a_line_added_while_the_block_is_written_is_kept(self):
        def prepare(machine):
            write(machine.home, "CLAUDE.md", "# Mine\n")

        at = self.twin(prepare, INSTALL, "CLAUDE.md")
        prepare(self)
        self.assertStopped(self.interrupted(INSTALL, at, self.add_a_line))
        self.assertEqual(self.text(), "# Mine\nwritten meanwhile\n")
        self.installed()
        self.assertTrue(self.text().startswith("# Mine\nwritten meanwhile\n"), self.text()[:80])
        self.assertEqual(self.text().count(BEGIN), 1)

    def test_a_file_that_appeared_meanwhile_is_kept(self):
        at = self.twin(lambda machine: None, INSTALL, "CLAUDE.md")
        self.assertStopped(self.interrupted(
            INSTALL, at, lambda: write(self.home, "CLAUDE.md", "just made\n")))
        self.assertEqual(self.text(), "just made\n")
        self.installed()
        self.uninstalled()
        self.assertEqual(self.text(), "just made\n")

    def test_a_line_added_while_the_block_is_taken_out_is_kept(self):
        def prepare(machine):
            write(machine.home, "CLAUDE.md", "# Mine\n")
            machine.installed()

        at = self.twin(prepare, UNINSTALL, "CLAUDE.md")
        prepare(self)
        self.assertStopped(self.interrupted(UNINSTALL, at, self.add_a_line))
        self.assertIn("written meanwhile\n", self.text())
        self.uninstalled()
        self.assertIn("written meanwhile\n", self.text())
        self.assertNotIn(BEGIN, self.text())

    def test_an_edit_of_a_copy_that_is_being_refreshed_is_kept(self):
        name = "minder-memory/advisory-baseline.md"

        def prepare(machine):
            machine.installed(env=COPY)
            write(machine.clone, "zettelkasten/_system/docs/advisory-baseline.md", "# newer\n")

        at = self.twin(prepare, INSTALL, "advisory-baseline.md", env=COPY)
        prepare(self)
        self.assertStopped(self.interrupted(
            INSTALL, at, lambda: write(self.home, name, "my edit\n"), env=COPY))
        self.assertEqual((self.home / name).read_text(encoding="utf-8"), "my edit\n")
        self.installed(env=COPY)
        self.assertEqual((self.home / name).read_text(encoding="utf-8"), "# newer\n")
        self.assertIn("my edit\n", [p.read_text(encoding="utf-8") for p in backups(self.home)])

    def test_another_file_written_meanwhile_stops_nothing(self):
        def prepare(machine):
            write(machine.home, "CLAUDE.md", "# Mine\n")

        at = self.twin(prepare, INSTALL, "CLAUDE.md")
        prepare(self)
        res = self.interrupted(INSTALL, at, lambda: write(self.home, "history.jsonl", "{}\n"))
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertWiredTo(self.clone)


class TemporaryNameTests(SafeWriteCase):

    def test_no_two_runs_give_a_temporary_file_the_same_name(self):
        names = []
        for number in range(2):
            write(self.home, "CLAUDE.md", "# Mine\n")
            self.installed(env=self.fault("trace", name="trace"))
            names.append(self.mutations("trace")[self.temporary("CLAUDE.md") - 1])
            (self.tmp / "trace.log").unlink()
        self.assertNotEqual(*names)

    def test_only_our_own_leftovers_are_swept(self):
        self.installed()
        token = "0123456789abcdef"
        mine = [write(self.home, rel, "mine\n") for rel in
                (".x.minder-new", f".notes.md.{token}.minder-new", "skills/.my-skill.minder-old",
                 "skills/.CLAUDE.md.minder-new", "agents/.x.minder-old", ".CLAUDE.md.minder-new.bak")]
        ours = [write(self.home, rel, "half\n") for rel in
                (".CLAUDE.md.minder-new", f".CLAUDE.md.{token}.minder-new",
                 f"skills/.minder-mem-alpha.{token}.minder-old/SKILL.md",
                 f"commands/minder/.mem.{token}.minder-new",
                 f"minder-memory/.wiring.json.{token}.minder-new",
                 f".minder-memory-install.lock.{token}.minder-old/owner")]
        self.installed()
        self.assertEqual([p for p in ours if p.exists()], [])
        self.assertEqual([p for p in mine if not p.exists()], [])
        ours[0].write_text("half\n", encoding="utf-8")
        self.uninstalled()
        self.assertFalse(ours[0].exists())
        self.assertEqual([p for p in mine if not p.exists()], [])

    def test_a_leftover_beside_the_real_file_of_a_link_is_swept(self):
        real = write(self.user, "dotfiles/claude.md", "# Mine\n")
        self.home.mkdir()
        self.claude_md.symlink_to(real)
        ours = write(real.parent, ".claude.md.0123456789abcdef.minder-new", "half\n")
        mine = write(real.parent, ".others.md.minder-new", "mine\n")
        self.installed()
        self.assertFalse(ours.exists())
        self.assertTrue(mine.exists())


class EntryCopyTests(SafeWriteCase):

    def test_an_edit_of_the_entrys_copy_while_it_is_refreshed_is_kept(self):
        def prepare(machine):
            write(machine.tmp, "CLAUDE.md", "above the clone\n")
            machine.installed()
            write(machine.clone, "AGENTS.md", "# Agents\n\nnewer\n")

        at = self.twin(prepare, INSTALL, "CLAUDE.md")
        prepare(self)
        copy = self.clone / ".claude/CLAUDE.md"
        self.assertTrue(copy.is_file())
        self.assertStopped(self.interrupted(
            INSTALL, at, lambda: copy.write_text("my edit\n", encoding="utf-8")))
        self.assertEqual(copy.read_text(encoding="utf-8"), "my edit\n")


if __name__ == "__main__":
    unittest.main()
