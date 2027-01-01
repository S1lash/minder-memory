"""The publish step of the release: it refuses the wrong repository, and by default writes nothing.

Publishing is the one step of the engine that reaches every user at once. Everything here runs
against bare repositories in a temporary folder; the machine's own remotes are never named.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ._install_fixture import REPO, InstallCase, clean_env, git, write
from ._landing_fixture import manifest

GUIDE = "maintainer/MAINTAINER.md"
VERSION = "1.9.0"
BRANCH = f"release/{VERSION}"
MARKER = ".git/info/minder-release-clone"
CHANGES = "# What's new\n\n## 1.9.0 — A clear title\n\nWhat changed.\n\n## 1.8.0 — Before\n\nOld.\n"
# The gates have tests of their own and need the whole engine; here they are replaced from outside.
GATELESS = ("import sys; sys.path.insert(0, 'scripts'); import release_engine as r; "
            "r._gates_pass = lambda *a: True; sys.exit(r.main())")


@unittest.skipIf(os.name == "nt", "publishing is refused there, and says so")
class PublishCase(unittest.TestCase):

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()
        self.src, self.place = self.tmp / "src", self.tmp / "place"
        self.source_url, self.skeleton_url = self.tmp / "source.git", self.tmp / "skeleton.git"
        for bare in (self.source_url, self.skeleton_url):
            git(self.tmp, "init", "-q", "--bare", "--initial-branch=main", str(bare))

        shutil.copytree(REPO / "scripts", self.src / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        self.retire()
        write(self.src, "integrations/VERSION", "1.9.0\n")
        write(self.src, "AGENTS.md", "# Agents\n")
        write(self.src, "docs/a.md", "a, new\n")
        write(self.src, "docs/new.md", "new\n")
        write(self.src, "docs/CHANGELOG.md", CHANGES)
        write(self.src, "zettelkasten/note.md", "mine\n")
        write(self.src, GUIDE, self.guide(self.source_url, self.skeleton_url))
        self.start(self.src, self.source_url)

        write(self.place, "integrations/VERSION", "1.8.0\n")
        write(self.place, "docs/a.md", "a, old\n")
        write(self.place, "docs/gone.md", "gone\n")
        self.start(self.place, self.skeleton_url)
        self.base = self.head(self.place)

    def retire(self, *paths: str) -> None:
        write(self.src, ".engine-manifest.yml",
              manifest(retired=paths or ("docs/gone.md",)).replace(
                  "exclude: []", "exclude:\n  - maintainer/"))

    @staticmethod
    def guide(source, skeleton) -> str:
        return ("# Guide\n\n## Identity — source and skeleton\n\n| Role | Repository | Seen |\n|---|---|---|\n"
                f"| Source (this repository) | `{source}` — the `origin` remote | private |\n"
                f"| Skeleton (what users clone) | `{skeleton}` | public |\n\n"
                "## Machine facts\n\n| What | Path |\n|---|---|\n| Skeleton clone | `~/elsewhere` |\n")

    def start(self, root: Path, url: Path) -> None:
        git(root, "init", "-q", "--initial-branch=main")
        git(root, "remote", "add", "origin", str(url))
        self.save(root)

    def save(self, root: Path, push: bool = True) -> None:
        git(root, "add", "-A")
        git(root, "commit", "-qm", "state")
        if push:
            git(root, "push", "-q", "origin", "HEAD:main")
            git(root, "fetch", "-q", "origin")

    @staticmethod
    def head(root: Path, ref: str = "HEAD") -> str:
        return git(root, "rev-parse", "--verify", "--quiet", ref, check=False).stdout.strip()

    def publish(self, *args: str) -> subprocess.CompletedProcess:
        shutil.rmtree(self.tmp / "out", ignore_errors=True)
        return subprocess.run(
            [sys.executable, "-c", GATELESS, "--target", str(self.tmp / "out"),
             "--publish", str(self.place), *args], cwd=str(self.src), capture_output=True,
            text=True, encoding="utf-8", env=clean_env(self.tmp))

    def state(self) -> tuple:
        """Everything a publish could change, on both sides."""
        files = {p.relative_to(self.place).as_posix(): p.read_bytes()
                 for p in sorted(self.place.rglob("*")) if p.is_file() and "objects" not in p.parts}
        return files, git(self.skeleton_url, "for-each-ref").stdout

    def assertRefused(self, *said: str, args: tuple = ("--push",)) -> None:
        before = self.state()
        res = self.publish(*args)
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        for text in said:
            self.assertIn(text, res.stderr)
        self.assertEqual(self.state(), before, "a refused publish changed something")

    def assertRefusedBeforeBuilding(self, *said: str) -> None:
        self.assertRefused(*said)
        self.assertFalse((self.tmp / "out").exists(), "it built a release first")


class WhatItDoes(PublishCase):

    def test_without_push_it_says_what_it_would_do_and_writes_nothing(self):
        before = self.state()
        res = self.publish()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for text in ("docs/new.md", "docs/a.md", "docs/gone.md", BRANCH, "--push"):
            self.assertIn(text, res.stdout)
        self.assertEqual(self.state(), before)

    def test_push_publishes_exactly_the_assembly_on_a_release_branch(self):
        res = self.publish("--push")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        tip = self.head(self.skeleton_url, f"refs/heads/{BRANCH}")
        self.assertEqual(self.head(self.skeleton_url, f"{tip}^"), self.base)
        listed = set(git(self.skeleton_url, "ls-tree", "-r", "--name-only", tip).stdout.split("\n")) - {""}
        built = {p.relative_to(self.tmp / "out").as_posix() for p in (self.tmp / "out").rglob("*")
                 if p.is_file() and "__pycache__" not in p.parts}
        self.assertEqual(listed, built)
        self.assertNotIn("docs/gone.md", listed)
        self.assertEqual([p for p in listed if p.startswith("maintainer/") or p.endswith("note.md")], [])
        self.assertEqual(git(self.skeleton_url, "show", f"{tip}:docs/a.md").stdout, "a, new\n")
        message = git(self.skeleton_url, "log", "-1", "--format=%B", tip).stdout
        self.assertTrue(message.startswith("1.9.0 — A clear title\n"), message)
        self.assertIn(f"Built-From: {self.head(self.src)}", message)
        self.assertIn("gh pr create", res.stdout)

    def test_main_of_the_skeleton_and_the_open_files_of_the_clone_stay(self):
        write(self.place, "docs/a.md", "being edited\n")
        write(self.place, "untracked.txt", "mine\n")
        res = self.publish("--push")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.head(self.skeleton_url, "refs/heads/main"), self.base)
        self.assertEqual(self.head(self.place), self.base)
        self.assertEqual((self.place / "docs/a.md").read_text(encoding="utf-8"), "being edited\n")
        self.assertEqual(git(self.place, "status", "--porcelain").stdout,
                         " M docs/a.md\n?? untracked.txt\n")

    def test_an_ignored_path_and_an_executable_bit_arrive(self):
        write(self.src, ".gitignore", "")
        write(self.src, "docs/run.sh", "echo\n").chmod(0o755)
        self.save(self.src)
        write(self.place, ".git/info/exclude", "docs/new.md\n")
        res = self.publish("--push")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        listed = git(self.skeleton_url, "ls-tree", "-r", BRANCH).stdout
        self.assertIn("docs/new.md", listed)
        self.assertRegex(listed, r"100755 blob \w+\tdocs/run\.sh")

    def test_push_marks_the_clone_and_the_marker_is_not_shipped(self):
        self.assertFalse((self.place / MARKER).exists())
        self.publish("--push")
        self.assertTrue((self.place / MARKER).is_file())
        self.assertNotIn("minder-release-clone\n", git(self.skeleton_url, "ls-tree", "-r", "--name-only",
                                                      BRANCH).stdout)

    def test_a_push_the_remote_refuses_can_be_repeated(self):
        hook = write(self.skeleton_url, "hooks/pre-receive", "#!/bin/sh\necho not today >&2\nexit 1\n")
        hook.chmod(0o755)
        res = self.publish("--push")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("not today", res.stderr)
        self.assertEqual(self.head(self.place, f"refs/heads/{BRANCH}"), "")
        hook.unlink()
        res = self.publish("--push")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class WhatItRefuses(PublishCase):

    def test_another_source(self):
        other = self.tmp / "fork.git"
        shutil.copytree(self.source_url, other)
        git(self.src, "remote", "set-url", "origin", str(other))
        self.assertRefusedBeforeBuilding("origin", GUIDE)

    def test_another_skeleton(self):
        other = self.tmp / "other.git"
        shutil.copytree(self.skeleton_url, other)
        git(self.place, "remote", "set-url", "origin", str(other))
        self.assertRefusedBeforeBuilding("origin", GUIDE)

    def test_a_push_address_that_is_not_the_skeleton(self):
        """`git push` goes to the push address, which `remote -v` shows on its second line."""
        git(self.place, "remote", "set-url", "--push", "origin", str(self.source_url))
        self.assertRefusedBeforeBuilding("origin")

    def test_an_address_never_shows_its_password(self):
        git(self.place, "remote", "set-url", "origin", "https://me:s3cret@example.invalid/x/y.git")
        res = self.publish("--push")
        self.assertEqual(res.returncode, 2)
        self.assertNotIn("s3cret", res.stdout + res.stderr)

    def test_a_clone_that_is_no_maintainers(self):
        (self.src / GUIDE).unlink()
        self.assertRefusedBeforeBuilding(GUIDE)

    def test_a_guide_that_names_no_skeleton(self):
        write(self.src, GUIDE, "# Guide\n\n## Identity\n\nnothing\n")
        self.assertRefusedBeforeBuilding(GUIDE)

    def test_a_remote_that_takes_no_push(self):
        """Reading works, writing does not: the answer an account without the right gets."""
        git(self.place, "config", "remote.origin.receivepack", "false")
        self.assertRefusedBeforeBuilding("push")

    def test_a_remote_that_does_not_answer(self):
        self.skeleton_url.rename(self.tmp / "away.git")
        res = self.publish("--push")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertFalse((self.tmp / "out").exists())

    def test_a_version_that_is_published(self):
        write(self.place, "integrations/VERSION", "1.9.0\n")
        self.save(self.place)
        self.assertRefusedBeforeBuilding("1.9.0")

    def test_a_release_branch_that_exists(self):
        git(self.place, "push", "-q", "origin", f"HEAD:refs/heads/{BRANCH}")
        self.assertRefusedBeforeBuilding(BRANCH)

    def test_a_clone_behind_its_remote(self):
        other = self.tmp / "device"
        git(self.tmp, "clone", "-q", str(self.skeleton_url), str(other))
        write(other, "docs/a.md", "newer\n")
        git(other, "commit", "-qam", "newer")
        git(other, "push", "-q", "origin", "HEAD:main")
        self.assertRefusedBeforeBuilding("fetch")

    def test_an_engine_change_nobody_pushed(self):
        write(self.src, "docs/a.md", "only here\n")
        self.assertRefusedBeforeBuilding("docs/a.md")
        self.save(self.src, push=False)
        self.assertRefusedBeforeBuilding("main")

    def test_an_engine_file_git_does_not_hold(self):
        write(self.src, "docs/draft.md", "draft\n")
        self.assertRefusedBeforeBuilding("docs/draft.md")

    def test_a_source_behind_an_engine_change(self):
        old = self.head(self.src)
        write(self.src, "docs/a.md", "newer\n")
        self.save(self.src)
        git(self.src, "switch", "-q", "--detach", old)
        self.assertRefusedBeforeBuilding("docs/a.md")

    def test_a_path_that_would_leave_the_skeleton_undeclared(self):
        self.retire("docs/other.md")
        self.save(self.src)
        self.assertRefused("docs/gone.md", "--remove")
        res = self.publish("--push", "--remove", "docs/gone.md")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_notes_still_under_unreleased(self):
        write(self.src, "docs/CHANGELOG.md", CHANGES.replace(
            "## 1.9.0", "## Unreleased\n\n- a line\n\n## 1.9.0"))
        self.save(self.src)
        self.assertRefused("Unreleased")

    def test_a_version_without_notes(self):
        write(self.src, "docs/CHANGELOG.md", "# What's new\n\n## 1.8.0 — Before\n")
        self.save(self.src)
        self.assertRefused("docs/CHANGELOG.md")

    def test_a_push_without_the_gates_or_without_a_place(self):
        for args in (("--push", "--skip-gates"), ("--push", "--dry-run")):
            with self.subTest(args):
                self.assertRefused("--push", args=args)


class WhatItAccepts(PublishCase):

    def test_owner_data_that_is_open_or_newer(self):
        """The source is a live base: its notes change while a release is made."""
        old = self.head(self.src)
        write(self.src, "zettelkasten/note.md", "newer\n")
        self.save(self.src)
        git(self.src, "switch", "-q", "--detach", old)
        write(self.src, "zettelkasten/open.md", "open\n")
        res = self.publish("--push")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_an_empty_unreleased_section(self):
        write(self.src, "docs/CHANGELOG.md", CHANGES.replace("## 1.9.0", "## Unreleased\n\n## 1.9.0"))
        self.save(self.src)
        res = self.publish()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class SameRepository(unittest.TestCase):

    def same(self, a: str, b: str) -> bool:
        sys.path.insert(0, str(REPO / "scripts"))
        from lib import publish
        return publish.same_repository(a, b)

    def test_one_repository_under_its_usual_addresses(self):
        for url in ("https://github.com/Acme/Tool", "https://user:pw@github.com/acme/tool.git",
                    "git@github.com:Acme/Tool.git", "ssh://git@github.com:22/acme/tool.git/"):
            self.assertTrue(self.same("https://github.com/Acme/Tool.git", url), url)

    def test_others(self):
        for url in ("https://github.com/acme/tool-private.git", "https://example.invalid/acme/tool.git",
                    "https://github.com.example.invalid/acme/tool.git", "/srv/acme/tool.git", ""):
            self.assertFalse(self.same("https://github.com/Acme/Tool.git", url), url)


class ReleaseCloneIsNotWired(InstallCase):
    """The maintainer's release clone changes under a release; no session may read its rules there."""

    def test_the_installer_leaves_a_marked_clone_alone(self):
        write(self.clone, MARKER, "")
        self.assertSkipped(self.install(), {}, "--force-clone")

    def test_it_is_wired_on_request(self):
        write(self.clone, MARKER, "")
        self.installed("--force-clone")


if __name__ == "__main__":
    unittest.main()
