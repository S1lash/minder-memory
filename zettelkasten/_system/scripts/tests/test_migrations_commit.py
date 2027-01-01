"""What a migration writes in the owner's space is in the commit that records it as done.

The ledger travels with the clone. Were it committed without the conversions it speaks of, the
owner's other machine would take over a base that says it is converted and is not, and an owner
who throws the open files away would lose them for good. So each migration that writes there runs
in a clone with notes, under this release's program and under an older one, which knows no record,
and after `landing.py commit` the tree holds only what the owner had open.
"""
# minder-memory-rebrand: keep-legacy-tokens — this module's inputs are the OLD spelling on purpose.

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest

from ._install_fixture import REPO, git, write
from ._landing_fixture import LandingCase

sys.path.insert(0, str(REPO / "scripts"))
from lib import landing  # noqa: E402

LEDGER, FLAT = ".engine-migrations.jsonl", ".engine-migrations-applied"
SOUL = "zettelkasten/_system/SOUL.md"
QUEUE = "zettelkasten/_system/state/CLARIFICATIONS.md"
OPEN = "zettelkasten/_sources/inbox/open.md"

WRITES = {
    "032-minder-memory-owner-surfaces.sh": "the_rename",
    "033-own-names-after-the-rename.sh": "a_renamed_name_of_the_owners",
    "035-recover-reverted-tick-content.sh": "a_day_a_tick_deleted",
}
ELSEWHERE = {
    "031-minder-memory-harness-wiring.sh": "the user's home, and the installer's copies below",
    "034-register-resolve-clarifications-source.sh": "asks for a skill, writes nothing",
    "036-hot-context-wiring.sh": "runs the installer: test_sync_engine_landing.InstallerInsideTests",
    "037-converge-clones-and-backups.sh": "runs the installer, as 036",
    "038-people-lifecycle-backfill.sh": "asks for a skill, writes nothing",
    "039-finish-the-move.sh": "test_migration_039: a skill that comes back is in the next commit",
    "040-base-line-in-the-block.sh": "runs the installer, as 036",
}


class MigrationsCommitTests(LandingCase):

    def test_every_migration_says_where_it_writes(self):
        shipped = {p.name for p in (REPO / "scripts/migrations").glob("*.sh")}
        self.assertEqual(shipped, set(WRITES) | set(ELSEWHERE),
                         "give a migration that writes in the owner's space a case in WRITES")

    # -- the clones ---------------------------------------------------------- #

    def the_rename(self) -> list:
        write(self.clone, "zettelkasten/minder-ztn.md", "# Minder ZTN\n")
        write(self.clone, SOUL, "I use Minder ZTN.\n")
        for n in range(3):
            write(self.clone, f"zettelkasten/_records/observations/{n}.md", f"/ztn:lint, [[ztn-plan-{n}]]\n")
            write(self.clone, f"zettelkasten/1_projects/ztn-plan-{n}.md", f"---\nid: ztn-plan-{n}\n---\n")
        if os.name != "nt":
            os.symlink("ztn-plan-0.md", self.clone / "zettelkasten/1_projects/ztn-link.md")
        return ["zettelkasten/minder-memory.md", "zettelkasten/_records/observations/0.md",
                "zettelkasten/1_projects/minder-memory-plan-0.md"]

    def a_renamed_name_of_the_owners(self) -> list:
        write(self.clone, SOUL, "It is in ~/minder-ztn-ivanov/zettelkasten.\n")
        write(self.clone, QUEUE, "# Clarifications Needed\n\n## Open Items\n")
        self.commit("before the rename")
        write(self.clone, SOUL, "It is in ~/minder-memory-ivanov/zettelkasten.\n")
        write(self.clone, LEDGER, '{"kind":"heal","name":"032-minder-memory-owner-surfaces.sh",'
                                  '"outcome":"applied","rc":0,"ts":"2026-01-01T00:00:00Z"}\n')
        return [QUEUE]

    def a_day_a_tick_deleted(self) -> list:
        write(self.clone, "zettelkasten/_system/state/log_process.md", "# log\n")
        self.commit("base")
        day = [f"zettelkasten/2_areas/work/20260910-{n}.md" for n in ("insight", "decision", "plan")]
        for rel in day:
            write(self.clone, rel, f"kept: {rel}\n")
        write(self.clone, "zettelkasten/_system/state/log_process.md", "# log\n- ran\n")
        self.commit("scheduler/process: process batch: 1 record(s) [scheduled]")
        for rel in day:
            (self.clone / rel).unlink()
        write(self.clone, "zettelkasten/_system/state/log_process.md", "# log\n")
        write(self.clone, "zettelkasten/_system/roles/pm/state/today.md", "own work\n")
        self.commit("scheduler/roles: process batch: 1 record(s) [scheduled]")
        return day

    # -- the updates --------------------------------------------------------- #

    def ready(self, name: str) -> list:
        """A clone in which this migration, and it alone, is still to run."""
        shutil.rmtree(self.clone)
        self.clone = self.make(self.kind)
        done = [p for p in self.read(FLAT).splitlines() if p != name]
        write(self.clone, FLAT, "\n".join(done) + "\n")
        written = getattr(self, WRITES[name])()
        if self.open_files():
            self.commit("a base with notes")
        write(self.clone, OPEN, "open\n")
        return written

    def migrated_by_an_older_program(self) -> None:
        env = {k: v for k, v in self.env().items() if k != landing.UPDATING}
        res = subprocess.run([sys.executable, "scripts/run_migrations.py"], cwd=str(self.clone),
                             env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def open_files(self) -> list:
        said = git(self.clone, "-c", "core.quotepath=false", "status", "--porcelain", "-uall").stdout
        return [line[3:] for line in said.splitlines()]

    def committing(self) -> str:
        res = self.landing("commit", "--message", "engine")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout + res.stderr

    def test_after_the_commit_only_the_owners_open_files_are_left(self):
        for name in WRITES:
            for older in (False, True):
                with self.subTest(name, older=older):
                    written = self.ready(name)
                    if older:
                        self.migrated_by_an_older_program()
                    before = set(self.open_files())
                    self.synced()
                    self.committing()
                    self.assertEqual(self.open_files(), [OPEN])
                    held = git(self.clone, "show", "--name-only", "--no-renames", "--format=", "HEAD"
                               ).stdout.splitlines()
                    self.assertLessEqual({*written, LEDGER}, set(held))
                    self.assertTrue(not older or len(before) > 1, "the older program wrote nothing")

    def test_an_older_programs_own_commit_leaves_nothing_for_the_next_update(self):
        for name in WRITES:
            with self.subTest(name):
                self.ready(name)
                self.migrated_by_an_older_program()
                git(self.clone, "add", "-A", "--", ".", f":(exclude){OPEN}")
                git(self.clone, "commit", "-qm", "engine, as an older text commits it")
                write(self.clone, SOUL, "an edit of mine, open\n")
                self.synced()
                self.committing()
                self.assertEqual(sorted(self.open_files()), sorted([OPEN, SOUL]))

    def test_a_note_with_an_open_edit_is_converted_and_left_to_the_owner(self):
        self.ready("032-minder-memory-owner-surfaces.sh")
        note = "zettelkasten/_records/observations/0.md"
        write(self.clone, note, "/ztn:lint, and a line of mine\n")
        self.synced()
        self.assertIn(f"left to you: {note}", self.committing())
        self.assertEqual(self.read(note), "/minder:mem:lint, and a line of mine\n")
        self.assertEqual(sorted(self.open_files()), sorted([note, OPEN]))

    def test_after_an_older_program_too(self):
        self.ready("032-minder-memory-owner-surfaces.sh")
        note = "zettelkasten/_records/observations/0.md"
        write(self.clone, note, "/ztn:lint, and a line of mine\n")
        self.migrated_by_an_older_program()
        self.synced()
        self.committing()
        self.assertEqual(sorted(self.open_files()), sorted([note, OPEN]))


class WorkTests(LandingCase):
    """`landing.Work`: a change counts as the update's only when it was made of a committed text."""

    NOTE = "zettelkasten/note.md"

    def setUp(self):
        super().setUp()
        self.git = landing.Git(self.clone)
        self.before = os.environ.get(landing.UPDATING)
        self.addCleanup(self._restore)
        os.environ[landing.UPDATING] = "1"
        landing._in_git(self.git, landing.JOURNAL).touch()

    def _restore(self):
        os.environ.pop(landing.UPDATING, None)
        if self.before is not None:
            os.environ[landing.UPDATING] = self.before

    def named(self) -> set:
        return {path for path, _ in landing._named(landing._in_git(self.git, landing.JOURNAL))}

    def test_a_text_saved_meanwhile_is_not_taken_with_it(self):
        landing.Work(self.clone).writes(self.NOTE, b"my note\nsaved meanwhile\n", b"converted\n")
        self.assertEqual(self.named(), set())
        landing.Work(self.clone).writes("zettelkasten/mine.md", b"never committed\n", b"converted\n")
        self.assertEqual(self.named(), set())

    def test_a_committed_text_is_also_with_windows_line_ends(self):
        for before in (b"my note\n", b"my note\r\n"):
            work = landing.Work(self.clone)
            work.writes(self.NOTE, before, b"converted\n")
            work.writes(self.NOTE, b"converted\n", b"and converted again\n")
            self.assertEqual(self.named(), {self.NOTE})
            landing._in_git(self.git, landing.JOURNAL).write_bytes(b"")

    def test_outside_an_update_nothing_is_kept(self):
        os.environ.pop(landing.UPDATING)
        landing.Work(self.clone).writes(self.NOTE, b"my note\n", b"converted\n")
        landing.wrote(self.clone, [self.NOTE])
        self.assertEqual(self.named(), set())

    def test_a_shell_script_names_what_it_moved_and_edited(self):
        old, new, aside = self.clone / self.NOTE, self.clone / "zettelkasten/new.md", self.tmp / "was"
        old.rename(new)
        res = subprocess.run([sys.executable, "scripts/lib/landing.py", "wrote", "--from", str(old), "--",
                              str(new)], cwd=str(self.clone), capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.named(), {self.NOTE, "zettelkasten/new.md"})
        write(self.clone, "docs/a.md", "edited\n")
        for was, taken in (("an open edit\n", False), ("a, 1.8.0\n", True)):
            aside.write_bytes(was.encode())
            res = subprocess.run([sys.executable, "scripts/lib/landing.py", "wrote", "--was", str(aside),
                                  "docs/a.md"], cwd=str(self.clone), capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual("docs/a.md" in self.named(), taken)


if __name__ == "__main__":
    unittest.main()
