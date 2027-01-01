"""The gates that keep the old names answering after the move.

Each gate runs from a small tree of its own that holds this repository's `scripts/`, so the table
it reads is the tree's. In the source an old name is a link to its counterpart; in a release it is
a real file equal to it. The table loses a row only with a decision on record, and nothing may
retire a name it holds.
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

from ._install_fixture import REPO, clean_env, git, write
from ._move_fixture import (NEW_PROMPTS, NEW_SKILLS, OLD_PROMPTS, OLD_SKILLS, PROMPT, SAVE)
from .test_moved_paths import TABLE

sys.path.insert(0, str(REPO / "scripts"))

OLD_SKILL, OLD_PROMPT = f"{OLD_SKILLS}/{SAVE}", f"{OLD_PROMPTS}/{PROMPT}"
TEMPLATE_DOC = "docs/seed.template.md"      # there in the source, renamed in a release
MANIFEST = """\
version: 1
engine:
  - scripts/
  - integrations/skills/
  - integrations/scheduler/
  - integrations/claude-code/skills/
  - integrations/claude-code/scheduler-prompts/
template:
  - docs/seed.template.md
exclude: []
retired:
  - integrations/claude-code/skills/ztn-save  # rebrand:keep
  - integrations/claude-code/scheduler-prompts/nightly-combined.md
"""


class GateCase(unittest.TestCase):

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name).resolve() / "tree"
        shutil.copytree(REPO / "scripts", self.root / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        write(self.root, ".engine-manifest.yml", MANIFEST)
        write(self.root, "integrations/VERSION", "1.9.0\n")
        write(self.root, "dev/decisions.md", "# Decisions\n\n### ADR-001: Something else\n")
        write(self.root, TEMPLATE_DOC, "seed\n")
        for new in TABLE.values():
            write(self.root, f"{new}/SKILL.md" if "skills" in new else new, f"# {new}\n")
        git(self.root, "init", "-q")

    def commit(self, message: str = "tree") -> str:
        git(self.root, "add", "-A")
        git(self.root, "commit", "--allow-empty", "-qm", message)
        return git(self.root, "rev-parse", "HEAD").stdout.strip()

    def gate(self, script: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.root / "scripts" / script), "--root",
                               str(self.root), *args], cwd=str(self.root), capture_output=True,
                              text=True, encoding="utf-8", env=clean_env(self.root.parent))

    def assertGreen(self, res: subprocess.CompletedProcess) -> None:
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def assertRed(self, res: subprocess.CompletedProcess, *names: str) -> None:
        said = res.stdout + res.stderr
        self.assertEqual(res.returncode, 1, said)
        for name in names:
            self.assertIn(name, said)


@unittest.skipIf(os.name == "nt", "the source tree holds links")
class OldNamesTests(GateCase):
    """`check_composition.py --only moved-forwarders`."""

    def source(self) -> None:
        for old, new in TABLE.items():
            self.link(old, f"../../{new[len('integrations/'):]}")

    def link(self, rel: str, target: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

    def release(self) -> None:
        (self.root / TEMPLATE_DOC).unlink()
        write(self.root, "docs/seed.md", "seed\n")
        for old, new in TABLE.items():
            here = self.root / new
            if here.is_dir():
                shutil.copytree(here, self.root / old)
            else:
                write(self.root, old, here.read_bytes())

    def row(self) -> subprocess.CompletedProcess:
        self.commit()
        return self.gate("check_composition.py", "--only", "moved-forwarders")

    def test_in_the_source_every_old_name_is_a_link(self):
        self.source()
        self.assertGreen(self.row())

    def test_in_the_source_anything_else_there_is_red(self):
        self.source()
        cases = (
            ("a file with the same text", OLD_PROMPT, f"# {NEW_PROMPTS}/{PROMPT}\n"),
            ("missing", OLD_PROMPT, None),
            ("the target as text", OLD_SKILL, f"../../skills/{SAVE}"),
        )
        for name, rel, text in cases:
            with self.subTest(name):
                target = os.readlink(self.root / rel)
                (self.root / rel).unlink()
                if text is not None:
                    write(self.root, rel, text)
                try:
                    self.assertRed(self.row(), rel)
                finally:
                    (self.root / rel).unlink(missing_ok=True)
                    self.link(rel, target)
        self.assertGreen(self.row())

    def test_in_the_source_a_link_to_another_place_or_to_nothing_is_red(self):
        self.source()
        for target in ("../../skills/minder-mem-lint", "../../skills/gone"):
            with self.subTest(target):
                (self.root / OLD_SKILL).unlink()
                self.link(OLD_SKILL, target)
                self.assertRed(self.row(), OLD_SKILL)

    def test_an_old_name_the_table_does_not_hold_is_red(self):
        """A skill born later has one place; an old name for it would be a promise nobody made."""
        self.source()
        write(self.root, f"{NEW_SKILLS}/minder-mem-later/SKILL.md", "# later\n")
        self.assertGreen(self.row())
        self.link(f"{OLD_SKILLS}/minder-mem-later", "../../skills/minder-mem-later")
        self.assertRed(self.row(), f"{OLD_SKILLS}/minder-mem-later")

    def test_in_a_release_every_old_name_is_an_equal_file(self):
        self.release()
        self.assertGreen(self.row())

    def test_in_a_release_a_difference_a_link_or_a_gap_is_red(self):
        self.release()
        cases = (("another text", f"{OLD_SKILL}/SKILL.md", OLD_SKILL,
                  lambda path: path.write_text("another\n", encoding="utf-8")),
                 ("missing", OLD_PROMPT, OLD_PROMPT, lambda path: path.unlink()),
                 ("one file more", f"{OLD_SKILL}/extra.md", OLD_SKILL,
                  lambda path: path.write_text("extra\n", encoding="utf-8")),
                 ("a link", OLD_PROMPT, OLD_PROMPT, lambda path: (
                     path.unlink(), path.symlink_to(f"../../scheduler/{PROMPT}"))))
        for name, rel, named, damage in cases:
            with self.subTest(name):
                path = self.root / rel
                before = path.read_bytes() if path.is_file() else None
                damage(path)
                try:
                    self.assertRed(self.row(), named)
                finally:
                    path.unlink(missing_ok=True)
                    if before is not None:
                        path.write_bytes(before)
        self.assertGreen(self.row())

    def test_a_source_checked_out_without_links_is_told_why(self):
        self.source()
        self.commit()
        for old in TABLE:
            target = os.readlink(self.root / old)
            (self.root / old).unlink()
            write(self.root, old, target)
        git(self.root, "config", "core.symlinks", "false")
        res = self.gate("check_composition.py", "--only", "moved-forwarders")
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn("core.symlinks", res.stdout + res.stderr)


class RetirementTests(GateCase):
    """`check_retirements.py` on the table: closed, and never retired."""

    TABLE_FILE = "scripts/lib/ownership.py"

    def retire(self, entry: str) -> subprocess.CompletedProcess:
        """The old names are absent here, so only the table can object to the entry."""
        write(self.root, ".engine-manifest.yml", MANIFEST + f"  - {entry}\n")
        self.commit(f"retires {entry}")
        return self.gate("check_retirements.py")

    def test_the_former_names_beside_the_moved_ones_stay_legal(self):
        self.commit()
        self.assertGreen(self.gate("check_retirements.py"))

    def test_a_retired_row_that_covers_a_moved_name_is_red(self):
        for entry, named in ((OLD_SKILL, OLD_SKILL), (OLD_PROMPT, OLD_PROMPT),
                             (f"{OLD_SKILLS}/", OLD_SKILLS),
                             (f"{OLD_SKILL}/SKILL.md", OLD_SKILL)):
            with self.subTest(entry):
                self.assertRed(self.retire(entry), named)

    def test_a_retired_row_beside_the_moved_names_is_accepted(self):
        for entry in (f"{OLD_SKILLS}/minder-mem-later", f"{OLD_SKILL}-of-mine",
                      "integrations/claude-code/old.md"):
            with self.subTest(entry):
                self.assertGreen(self.retire(entry))

    def lose_a_row(self) -> None:
        """One row of the table is one line of the file, so a lost row is a lost line."""
        text = (self.root / self.TABLE_FILE).read_text(encoding="utf-8")
        head, mark, rest = text.partition("\nMOVED")
        self.assertTrue(mark, f"{self.TABLE_FILE} holds no table MOVED")
        lines = rest.splitlines(keepends=True)
        gone = [n for n, line in enumerate(lines) if f'"{OLD_SKILL}"' in line]
        self.assertEqual(len(gone), 1, f"no line of its own for {OLD_SKILL}")
        del lines[gone[0]]
        write(self.root, self.TABLE_FILE, head + mark + "".join(lines))

    def test_a_row_that_disappears_needs_a_decision(self):
        self.commit("the move")
        self.lose_a_row()
        self.commit("one name less")
        self.assertRed(self.gate("check_retirements.py"), OLD_SKILL)
        write(self.root, "dev/decisions.md",
              "# Decisions\n\n### ADR-002: The old name goes\n\n"
              f"**Decision:** `{OLD_SKILL}` stops answering.\n")
        self.commit("the decision")
        self.assertGreen(self.gate("check_retirements.py"))


class GrowthTests(GateCase):
    """A pure move shows no growth; a line added on the way still does."""

    SENTENCE = "Every note that the owner writes by hand stays exactly where the owner put it.\n"
    BODY = ("---\nname: minder:mem:save\n---\n\nIt was previously another file, since v1.2.3.\n"
            "Read dev/writing.md first.\n\n" + SENTENCE)

    def setUp(self):
        super().setUp()
        self.invariants = importlib.import_module("lib.invariants")
        self.addCleanup(self.invariants.release_snapshots)
        for new in (NEW_SKILLS, NEW_PROMPTS):
            shutil.rmtree(self.root / new)
        write(self.root, f"{OLD_SKILL}/SKILL.md", self.BODY)
        write(self.root, OLD_PROMPT, "# lint\n\nRead dev/ticks.md first.\n")
        write(self.root, "dev/writing.md", "# Writing\n\n" + self.SENTENCE)
        write(self.root, "AGENTS.md", f"# Agents\n\nSave with {SAVE}.\n")
        self.base = self.commit("before the move")

    def move(self) -> None:
        for old, new in ((OLD_SKILL, f"{NEW_SKILLS}/{SAVE}"),
                         (OLD_PROMPT, f"{NEW_PROMPTS}/{PROMPT}")):
            (self.root / new).parent.mkdir(parents=True)
            shutil.move(str(self.root / old), str(self.root / new))
            if os.name != "nt":
                (self.root / old).symlink_to(f"../../{new[len('integrations/'):]}")
        self.commit("the move")

    def printed(self, name: str) -> str:
        row = next(p for p in self.invariants.PRINTS if p.id == name)
        return row.provider(self.root, self.base)

    def test_a_pure_move_adds_nothing(self):
        self.move()
        for name, wanted in (("convention-hits", "2 (+0 vs base)"),
                             ("shared-sentences", "1 (+0 vs base)"),
                             ("dev-pointers", ": none"), ("new-names", ": none")):
            with self.subTest(name):
                self.assertIn(wanted, self.printed(name))

    def test_what_is_added_on_the_way_is_seen(self):
        self.move()
        path = self.root / NEW_SKILLS / SAVE / "SKILL.md"
        path.write_text(self.BODY + "\nIt used to be longer, see dev/users.md.\n",
                        encoding="utf-8")
        write(self.root, f"{NEW_SKILLS}/minder-mem-later/SKILL.md", "# later\n")
        write(self.root, "AGENTS.md", f"# Agents\n\nSave with {SAVE}, or minder-mem-later.\n")
        self.assertIn("3 (+1 vs base)", self.printed("convention-hits"))
        self.assertIn("dev/users.md", self.printed("dev-pointers"))
        self.assertNotIn("dev/writing.md", self.printed("dev-pointers"))
        self.assertIn("minder-mem-later in AGENTS.md", self.printed("new-names"))


if __name__ == "__main__":
    unittest.main()
