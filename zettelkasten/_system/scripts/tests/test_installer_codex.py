"""Codex: the core as text in its `AGENTS.md`, every skill, and nothing done behind the owner's back.

The home belongs to the user and its text goes to another provider in every session. So these
tests ask three things of every state: what a Codex session is given, what of the user's changed,
and whether `check` says so.
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Dict, List, Optional

from ._install_fixture import (BEGIN, END, INSTALL, LATE, LOCK, RECORD, REPO, SKILLS, InstallCase, backups,
                               clean_env, compact, git, make_clone, on_machines, tree, write)
from .test_installer_base_line import PRINCIPLE

NAMES = (*SKILLS, *LATE)        # every skill of the engine in the fixture
MINE = "my-own"                 # a skill of the user's, in the same folder of the clone
COPY = {"MINDER_MEMORY_INSTALL_MODE": "copy"}
CONSTITUTION = "zettelkasten/0_constitution/axiom/identity"
SHARED, SENSITIVE, ELSEWHERE, PERSONAL, EMPTY = (f"axiom-identity-00{n}" for n in range(1, 6))
ENGINE = "zettelkasten/_system/scripts"


def principle(clone: Path, name: str, scope: str = "shared", consumers: str = "claude-code",
              statement: str = "") -> Path:
    text = PRINCIPLE.format(id=name, scope=scope, consumers=consumers)
    if statement:
        text = text.replace(f"The statement of {name}.", statement)
    return write(clone, f"{CONSTITUTION}/{name[-3:]}.md", text)


_TEMPLATE: List[Path] = []


def codex_clone(dst: Path) -> Path:
    """A clone with principles and `.agents/skills/` as a release holds it: real files."""
    if not _TEMPLATE:
        holder = Path(tempfile.mkdtemp(prefix="codex-template-"))
        atexit.register(shutil.rmtree, str(holder), ignore_errors=True)
        clone = make_clone(holder / "clone")
        for path in sorted((REPO / ENGINE).glob("*.py")):
            write(clone, f"{ENGINE}/{path.name}", path.read_bytes())
        principle(clone, SHARED)
        principle(clone, SENSITIVE, "sensitive")
        principle(clone, ELSEWHERE, "sensitive", "life-advice")
        principle(clone, PERSONAL, "personal")
        principle(clone, EMPTY, "sensitive", "")
        for name in NAMES:
            for folder in (".claude/skills", ".agents/skills"):
                write(clone, f"{folder}/{name}/SKILL.md", f"---\nname: {name}\n---\n\nbody\n")
        write(clone, f".agents/skills/{MINE}/SKILL.md", f"---\nname: {MINE}\n---\n")
        git(clone, "add", "-A")
        git(clone, "commit", "-qm", "skills for Codex")
        compact(clone)
        _TEMPLATE.append(clone)
    shutil.copytree(_TEMPLATE[0], dst, symlinks=True)
    return dst


class CodexCase(InstallCase):

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.clone)
        codex_clone(self.clone)
        self.codex = self.user / ".codex"
        for home in (self.home, self.codex):    # as each program leaves its own on its first run
            home.mkdir()

    @property
    def agents(self) -> Path:
        return self.codex / "AGENTS.md"

    def said(self, res: subprocess.CompletedProcess) -> str:
        return res.stdout + res.stderr

    def one(self, **kw) -> dict:
        return self.check(**kw)[1]["runtimes"]["codex"]

    def codex_rows(self, **kw) -> Dict[str, str]:
        return {row["entry"]: row["status"] for row in self.one(**kw)["rows"]}

    def block_of(self, path: Optional[Path] = None) -> str:
        text = (path or self.agents).read_bytes().decode("utf-8").replace("\r\n", "\n")
        self.assertEqual((text.count(BEGIN), text.count(END)), (1, 1), text[:300])
        return text[text.index(BEGIN) + len(BEGIN) + 1:text.index(END)]

    def assertCodexWired(self, clone: Optional[Path] = None, home: Optional[Path] = None) -> None:
        clone, home = clone or self.clone, home or self.codex
        core = self.install("print", "--core", "--runtime", "codex", clone=clone)
        self.assertEqual(core.returncode, 0, core.stderr)
        self.assertEqual(self.block_of(home / "AGENTS.md"), core.stdout)
        for name in NAMES:
            self.assertEqual(os.path.realpath(home / "skills" / name),
                             os.path.realpath(clone / ".agents/skills" / name))
        self.assertEqual(sorted(p.name for p in (home / "skills").iterdir()), sorted(NAMES))

    def codex_tree(self) -> dict:
        return tree(self.codex, everything=True)

    def connected(self, *args: str, **kw) -> subprocess.CompletedProcess:
        """Installed, and the owner has said yes to Codex."""
        return self.installed("--with", "codex", *args, **kw)

    def assertUnanswered(self, before: dict, *args: str, **kw) -> str:
        """The run succeeds, writes nothing for Codex and asks; so does `check`."""
        res = self.installed(*args, **kw)
        self.assertEqual(self.codex_tree(), before, "something was written without an answer")
        code, payload = self.check(**kw)
        self.assertEqual((code, payload["status"], payload["runtimes"]["codex"]["status"],
                          payload["actions"]), (0, "ok", "unanswered", []), payload)
        for said in (self.said(res), self.install("check", **kw).stdout):
            for words in ("OpenAI", "ask the person and wait", f"{INSTALL} --with codex",
                          f"{INSTALL} --without codex"):
                self.assertIn(words, said)
        return self.said(res)

    def assertCodexRefused(self, before: dict, *names: str, **kw) -> None:
        res = self.install("--with", "codex", **kw)
        self.assertEqual(res.returncode, 2, self.said(res))
        for name in names:
            self.assertIn(name, self.said(res))
        self.assertEqual(self.codex_tree(), before, "a refusal wrote something")
        self.assertWiredTo(self.clone)
        self.assertUnanswered(before, **kw)


class TextTests(CodexCase):

    def test_a_session_gets_the_core_and_every_skill(self):
        res = self.connected()
        self.assertWiredTo(self.clone)
        self.assertCodexWired()
        self.assertTrue(self.block_of().startswith(
            f"**Minder Memory base:** `{self.clone}/zettelkasten/`\n"))
        for said in (str(self.codex), "to its provider, OpenAI, in every session", "--without codex"):
            self.assertIn(said, res.stdout)
        self.assertLess(res.stdout.index("OpenAI"), res.stdout.index("AGENTS.md: done"),
                        "the warning comes after the text was written")
        code, payload = self.check()
        codex = payload["runtimes"]["codex"]
        self.assertEqual((code, payload["status"], codex["status"], codex["mode"], codex["notes"]),
                         (0, "ok", "ok", "link", []), payload)
        self.assertEqual(codex["base"], f"{self.clone}/zettelkasten")
        self.assertEqual((codex["home"], codex["owner"]), (str(self.codex), str(self.clone)))
        before = tree(self.user, everything=True)
        self.assertNotIn("to its provider", self.installed().stdout)
        self.assertEqual(tree(self.user, everything=True), before, "a second run wrote something")

    def test_sensitive_principles_are_in_it(self):
        write(self.codex, "AGENTS.md", "# Mine\n")
        self.connected()
        principle(self.clone, SHARED, statement="A changed statement.")
        self.installed()
        given = [self.block_of(), self.install("print", "--core").stdout]
        for text in given:
            for name in (SHARED, SENSITIVE, PERSONAL, EMPTY):
                self.assertIn(name, text)
        for text in given + [p.read_text(encoding="utf-8") for p in backups(self.codex)]:
            self.assertNotIn(ELSEWHERE, text)
        self.assertIn("A changed statement.", self.block_of())

    def test_comments_do_not_reach_it_and_the_text_between_two_does(self):
        write(self.clone, "zettelkasten/_system/docs/advisory-baseline.md",
              "<!-- for whoever\nedits this -->\nkept <!-- a --> one\n<!-- b --> kept two\n<!-- c -->\nend\n")
        self.connected()
        block = self.block_of()
        for text in ("one", "kept two", "end"):
            self.assertIn(text, block)
        self.assertNotIn("for whoever", block)
        self.assertNotIn("<!-- c -->", block)

    def test_a_changed_principle_is_stale_without_a_regeneration(self):
        self.connected()
        principle(self.clone, SHARED)
        self.assertEqual(self.check()[0], 0, "the same principles are not a change")
        principle(self.clone, SHARED, statement="Another one.")
        code, payload = self.check()
        self.assertEqual((code, payload["runtimes"]["codex"]["status"],
                          payload["runtimes"]["claude-code"]["status"]), (1, "stale", "ok"), payload)
        self.assertEqual(self.codex_rows()["AGENTS.md"], "stale")
        self.assertIn(f"bash {INSTALL}", payload["actions"])
        self.installed("--if-present")
        self.assertCodexWired()
        self.assertEqual(self.check()[0], 0)

    def test_a_withdrawn_principle_is_said_to_be_there_still(self):
        said = "Codex still gets the core as it was"
        self.connected()
        self.assertNotIn(said, self.said(self.install("check")))
        principle(self.clone, SHARED, consumers="life-advice")
        res = self.install("check", "--if-present")
        self.assertEqual(res.returncode, 1)
        self.assertIn(said, res.stdout)
        self.assertIn(f"bash {INSTALL} --if-present", res.stdout)
        write(self.clone, f"{CONSTITUTION}/002.md", "---\nid: x\n---\n")
        res = self.install("check")
        self.assertEqual(res.returncode, 2)
        self.assertIn(said, res.stdout, "a refusal hides that the old text is there")
        principle(self.clone, SENSITIVE, "sensitive")
        self.installed("--if-present")
        self.assertNotIn(SHARED, self.block_of())
        self.assertNotIn(said, self.said(self.install("check")))

    def test_an_unreadable_constitution_stops_codex_alone(self):
        write(self.clone, f"{CONSTITUTION}/001.md", "---\nid: x\n---\n")
        self.assertCodexRefused(self.codex_tree(), "constitution")

    def test_a_core_line_that_reads_as_a_marker_is_refused(self):
        for line in (f"{END}\u00a0", "<!-- OTHER BEGIN --> and -->"):
            with self.subTest(line):
                write(self.clone, "zettelkasten/_system/docs/advisory-baseline.md", f"a\n{line}\nb\n")
                self.assertCodexRefused(self.codex_tree(), "marker")
        write(self.clone, "zettelkasten/_system/docs/advisory-baseline.md", f"a `{END}` b\n")
        self.connected()
        self.assertEqual(self.check()[0], 0)

    def test_both_programs_get_the_same_skills_of_this_repository(self):
        sys.path.insert(0, str(REPO / "scripts"))
        from install.claude_code import ClaudeCode  # noqa: PLC0415
        from install.codex import Codex  # noqa: PLC0415
        env = dict(clean_env(self.user), CLAUDE_HOME=str(self.home), CODEX_HOME=str(self.codex))
        names = {machine: sorted(entry.rel for entry in machine(REPO, env, print).wiring()
                                 if entry.rel.startswith("skills/"))
                 for machine in (ClaudeCode, Codex)}
        there = sorted(f"skills/{path.parent.name}"
                       for path in (REPO / "integrations/skills").glob("*/SKILL.md"))
        self.assertTrue(there)
        self.assertEqual((names[ClaudeCode], names[Codex]), (there, there))

    def test_copies_where_links_are_refused(self):
        self.connected(env=self.fault("no-links"))
        self.assertFalse((self.codex / "skills" / NAMES[0]).is_symlink())
        self.assertTrue((self.codex / "skills" / NAMES[0] / "SKILL.md").is_file())
        self.assertEqual((self.check()[0], self.one()["mode"]), (0, "copy"))
        write(self.clone, f".agents/skills/{NAMES[0]}/SKILL.md", "new\n")
        self.assertEqual(self.codex_rows()[f"skills/{NAMES[0]}"], "stale")
        self.installed("--if-present")
        self.assertEqual(self.check()[0], 0)
        self.uninstalled()
        self.assertEqual(self.codex_tree(), {})


class WaitingTests(CodexCase):

    def uncommit(self) -> None:
        git(self.clone, "reset", "-q", "HEAD~1")

    def test_nothing_is_written_until_the_commit_holds_the_skills(self):
        self.uncommit()
        write(self.codex, "AGENTS.md", "# Mine\n")
        before = self.codex_tree()
        kept = None
        for run in (self.connected, self.installed):
            res = run()
            self.assertIn("waiting", self.said(res))
            self.assertIn(f"after the commit run bash {INSTALL}", self.said(res))
            left = self.codex_tree()
            self.assertEqual(left.pop("minder-memory"), ("dir", ""))
            kept = kept or left.pop(RECORD)
            left.pop(RECORD, None)
            self.assertEqual(left, before, "more than the yes was written")
        code, payload = self.check()
        self.assertEqual((code, payload["status"], payload["runtimes"]["codex"]["status"]),
                         (0, "ok", "waiting"), payload)
        self.assertEqual(self.codex_rows(), {"AGENTS.md": "waiting",
                                             **{f"skills/{name}": "waiting" for name in NAMES}})
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "the update")
        self.assertEqual(self.check()[0], 1)
        self.installed("--if-present")
        self.assertCodexWired()

    def test_a_folder_of_the_users_own_at_that_place_is_not_ours(self):
        self.uncommit()
        write(self.clone, ".agents/skills/mine/SKILL.md", "mine\n")
        git(self.clone, "add", ".agents/skills/mine")
        git(self.clone, "commit", "-qm", "my own")
        self.connected()
        self.assertEqual(tree(self.codex), {"minder-memory": ("dir", "")})
        self.assertEqual(self.one()["status"], "waiting")

    def test_a_link_in_the_source_counts_and_another_link_does_not(self):
        for target, status in (("../.claude/skills", "ok"), ("../elsewhere", "waiting")):
            with self.subTest(target):
                shutil.rmtree(self.codex)
                self.codex.mkdir()
                place = self.clone / ".agents/skills"
                place.unlink() if place.is_symlink() else shutil.rmtree(place)
                place.symlink_to(target, target_is_directory=True)
                git(self.clone, "add", "-A")
                git(self.clone, "commit", "-qm", target)
                self.connected()
                self.assertEqual(self.one()["status"], status)
                if status == "ok":
                    self.assertCodexWired()
                else:
                    self.assertEqual(tree(self.codex), {"minder-memory": ("dir", "")})


class RefusedTests(CodexCase):

    def test_a_file_that_is_a_link(self):
        real = write(self.tmp, "dotfiles/AGENTS.md", "# Mine\n")
        self.agents.symlink_to(real)
        self.assertCodexRefused(self.codex_tree(), str(self.agents), "--without codex")
        self.assertEqual(real.read_text(encoding="utf-8"), "# Mine\n")

    def test_a_file_that_git_tracks(self):
        write(self.codex, "AGENTS.md", "# Mine\n")
        git(self.codex, "init", "-q")
        git(self.codex, "add", "AGENTS.md")
        self.assertCodexRefused(self.codex_tree(), "git", str(self.agents))
        git(self.codex, "rm", "-q", "--cached", "AGENTS.md")
        self.connected()
        self.assertCodexWired()

    def test_a_home_that_is_a_link_into_a_repository_that_tracks_it(self):
        dotfiles = self.tmp / "dotfiles"
        write(dotfiles, "codex/AGENTS.md", "# Mine\n")
        git(dotfiles, "init", "-q")
        git(dotfiles, "add", "-A")
        self.codex.rmdir()
        self.codex.symlink_to(dotfiles / "codex", target_is_directory=True)
        self.assertCodexRefused(tree(dotfiles / "codex"), "git")
        self.assertEqual(sorted(p.name for p in (dotfiles / "codex").iterdir()), ["AGENTS.md"])

    def test_a_repository_git_cannot_answer_for(self):
        write(self.codex, "AGENTS.md", "# Mine\n")
        write(self.codex, ".git", "gitdir: /nowhere/at/all\n")
        self.assertCodexRefused(self.codex_tree(), "git")

    def test_the_file_claude_code_reads(self):
        """Under a second name, or by a link from there."""
        for number, bind in enumerate((lambda: os.link(self.home / "CLAUDE.md", self.agents),
                                       lambda: (self.home / "CLAUDE.md").symlink_to(self.agents))):
            with self.subTest(number):
                mine = write(self.home if number == 0 else self.codex,
                             "CLAUDE.md" if number == 0 else "AGENTS.md", "# Mine\n")
                bind()
                res = self.install("--with", "codex")
                self.assertEqual(res.returncode, 2, self.said(res))
                self.assertNotIn("minder-memory", os.listdir(self.codex))
                self.assertNotIn("The statement of", self.agents.read_text(encoding="utf-8"))
                self.uninstalled()
                mine.unlink()
                for path in (self.agents, self.home / "CLAUDE.md"):
                    if os.path.lexists(path):
                        path.unlink()

    def test_one_folder_for_both(self):
        self.codex.rmdir()
        res = self.install("--with", "codex", env={"CODEX_HOME": str(self.home)})
        self.assertEqual(res.returncode, 2, self.said(res))
        self.assertFalse((self.home / "AGENTS.md").exists())
        self.assertWiredTo(self.clone)

    def test_a_home_or_a_skills_folder_inside_the_clone(self):
        inside = self.clone / "zettelkasten/codex"
        inside.mkdir()
        res = self.install("--with", "codex", env={"CODEX_HOME": str(inside)})
        self.assertEqual(res.returncode, 2, self.said(res))
        self.assertEqual(tree(inside, everything=True), {})
        (self.codex / "skills").symlink_to(self.clone / ".agents/skills", target_is_directory=True)
        before = tree(self.clone / ".agents")
        self.assertCodexRefused(self.codex_tree(), "skills")
        self.assertEqual(tree(self.clone / ".agents"), before)

    def test_markers_without_a_pair(self):
        """A block of ours, damaged: somebody connected this home, and the next run says so."""
        write(self.codex, "AGENTS.md", f"{BEGIN}\n{BEGIN}\n{END}\n")
        before = self.codex_tree()
        res = self.install()
        self.assertEqual(res.returncode, 2, self.said(res))
        for words in ("AGENTS.md", "marker"):
            self.assertIn(words, self.said(res))
        self.assertEqual(self.codex_tree(), before)
        self.assertEqual((self.check()[0], self.one()["status"]), (2, "refused"))

    def test_an_open_fence_above_that_would_swallow_the_block(self):
        write(self.clone, "zettelkasten/_system/docs/advisory-baseline.md", "```\nx\n```\n")
        write(self.codex, "AGENTS.md", "# Mine\n\n```\nnever closed\n")
        self.assertCodexRefused(self.codex_tree(), "fence")
        write(self.codex, "AGENTS.md", "# Mine\n\n```\nclosed\n```\n")
        self.connected()
        self.assertCodexWired()

    def test_a_plain_file_in_a_home_elsewhere(self):
        elsewhere = self.tmp / "elsewhere"
        write(elsewhere, "AGENTS.md", "# Mine\n")
        self.connected(env={"CODEX_HOME": str(elsewhere)})
        self.assertCodexWired(home=elsewhere)
        self.assertEqual(self.codex_tree(), {})


class UsersFileTests(CodexCase):

    FILES = {"plain": "# Mine\n", "no final newline": "# Mine", "CRLF": "# Mine\r\n\r\ntext\r\n",
             "CRLF, no final newline": "# Mine\r\ntext", "empty": "",
             "another tool's block": "<!-- OTHER BEGIN -->\nx\n<!-- OTHER END -->\n"}

    def test_it_is_copied_first_and_comes_back_byte_for_byte(self):
        for name, text in self.FILES.items():
            with self.subTest(name):
                for path in self.codex.iterdir():
                    shutil.rmtree(path) if path.is_dir() else path.unlink()
                write(self.codex, "AGENTS.md", text)
                self.connected()
                kept = backups(self.codex)
                self.assertEqual([p.read_bytes() for p in kept], [text.encode()])
                self.assertTrue(self.agents.read_bytes().startswith(text.encode()))
                self.assertEqual(self.check()[0], 0)
                principle(self.clone, SHARED, statement=f"One for {name}.")
                self.installed()
                self.uninstalled()
                self.assertEqual(self.agents.read_bytes(), text.encode())
                self.assertEqual(kept[0].read_bytes(), text.encode())

    def test_that_copy_outlives_later_ones(self):
        write(self.codex, "AGENTS.md", "# Mine\n")
        self.connected()
        first = backups(self.codex)
        for number in range(3):
            text = self.agents.read_text(encoding="utf-8")
            self.agents.write_text(text.replace(END, f"a line by hand {number}\n{END}"), encoding="utf-8")
            self.installed()
        self.assertTrue(first[0].is_file())
        self.assertEqual(len(backups(self.codex)), 2, "the edited blocks pile up, or none was kept")
        self.assertCodexWired()

    def test_a_refresh_of_our_own_text_leaves_no_copy_of_it(self):
        self.connected()
        principle(self.clone, SHARED, statement="Another one.")
        self.installed()
        self.assertEqual(backups(self.codex), [])
        self.uninstalled()
        self.assertEqual(self.codex_tree(), {})

    def test_an_entry_of_the_users_at_our_name_comes_back(self):
        mine = write(self.codex, f"skills/{NAMES[2]}/SKILL.md", "mine\n")
        other = write(self.codex, "skills/other/SKILL.md", "other\n")
        self.connected()
        self.assertTrue((self.codex / "skills" / NAMES[2]).is_symlink())
        self.uninstalled()
        self.assertEqual((mine.read_text(encoding="utf-8"), other.read_text(encoding="utf-8")),
                         ("mine\n", "other\n"))

    def test_a_skills_folder_shared_with_claude_code_is_left_to_it(self):
        (self.home / "skills").mkdir()
        (self.codex / "skills").symlink_to(self.home / "skills", target_is_directory=True)
        self.connected()
        listing = tree(self.user, everything=True)
        self.assertEqual(self.check()[0], 0)
        self.installed()
        self.assertEqual(tree(self.user, everything=True), listing)
        self.assertTrue((self.codex / "skills/minder-mem-recap/SKILL.md").is_file())

    def test_whatever_moment_a_run_stops_at(self):
        write(self.codex, "AGENTS.md", "# Mine\n")
        self.connected(env=self.fault("trace", name="count"))
        count = len(self.mutations("count"))

        def killed(plain: InstallCase, n: int) -> None:
            shutil.rmtree(plain.clone)
            codex_clone(plain.clone)
            home = plain.user / ".codex"
            plain.home.mkdir()
            write(home, "AGENTS.md", "# Mine\n")
            plain.install(env=plain.fault("kill", at=n))
            text = (home / "AGENTS.md").read_text(encoding="utf-8")
            plain.assertTrue(text.startswith("# Mine\n"))
            plain.assertEqual(text.count(BEGIN), text.count(END))
            plain.installed()
            plain.assertEqual(plain.check()[0], 0)
            plain.uninstalled()
            plain.assertEqual((home / "AGENTS.md").read_text(encoding="utf-8"), "# Mine\n")
            plain.assertEqual([p.name for p in home.iterdir()
                               if not p.name.startswith(".minder-memory-backup-")], ["AGENTS.md"])

        on_machines(count, killed, every=3)


class HomesTests(CodexCase):

    def test_two_codex_homes_do_not_touch_each_other(self):
        second = self.tmp / "second"
        second.mkdir()
        env = {"CODEX_HOME": str(second)}
        self.connected()
        before = self.codex_tree()
        self.installed(env=env)
        self.assertEqual(tree(second), {}, "one home's yes is not another's")
        self.connected(env=env)
        self.assertCodexWired(home=second)
        self.assertEqual(self.codex_tree(), before)
        self.installed("--without", "codex", env=env)
        self.assertEqual(self.codex_tree(), before)
        self.uninstalled(env=env)
        self.assertEqual(self.codex_tree(), before)
        self.assertEqual(tree(second), {"minder-memory": ("dir", "")}, "more than the choice stayed")

    def test_codex_alone_gets_no_claude_home(self):
        self.home.rmdir()
        for args in ((), ("--if-present",)):
            with self.subTest(args):
                res = self.connected(*args)
                self.assertCodexWired()
                self.assertFalse(self.home.exists(), self.said(res))
                code, payload = self.check()
                self.assertEqual((code, payload["runtimes"]["claude-code"]["status"]), (0, "absent"))
        self.uninstalled()
        self.assertFalse(self.home.exists())
        self.installed(env={"CLAUDE_HOME": str(self.home)})
        self.assertWiredTo(self.clone)

    def test_claude_code_alone_gets_no_codex_home(self):
        self.codex.rmdir()
        self.connected()
        self.assertFalse(self.codex.exists())
        code, payload = self.check()
        self.assertEqual((code, payload["runtimes"]["codex"]["status"]), (0, "absent"))
        self.uninstalled()
        self.assertFalse(self.codex.exists())

    def test_a_clone_that_is_never_wired_writes_in_neither(self):
        worktree = self.tmp / "worktree"
        git(self.clone, "worktree", "add", "-q", str(worktree), "-b", "trial")
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install(clone=worktree), before, "worktree")
        write(self.clone, ".git/info/minder-release-clone", "")
        self.assertSkipped(self.install(), before, "published")
        (self.clone / ".git/info/minder-release-clone").unlink()
        self.connected("--force-clone", clone=worktree)
        self.assertIn(f"`{worktree}/zettelkasten/`", self.block_of())
        self.assertEqual(self.check(clone=worktree)[1]["runtimes"]["codex"]["base"],
                         f"{worktree}/zettelkasten")

    def test_the_machine_of_another_clone(self):
        other = codex_clone(self.tmp / "other")
        self.codex.rmdir()
        self.connected(clone=other)
        self.codex.mkdir()
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install(), before, str(other))
        self.installed(clone=other)
        self.assertCodexWired(clone=other)
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install(), before, str(other))
        self.assertSkipped(self.install("--without", "codex"), before, str(other))
        self.installed("--take-over")
        self.assertCodexWired()
        self.assertWiredTo(self.clone)

    def test_an_update_brings_it_to_a_wired_machine_and_to_no_other(self):
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install("--if-present"), before, "not wired")
        self.codex.rmdir()
        self.connected()
        self.codex.mkdir()
        self.assertEqual(self.check()[0], 1)
        self.installed("--if-present")
        self.assertCodexWired()
        self.uninstalled()
        self.assertEqual(self.install("--if-present").returncode, 3, "an uninstall was undone")
        self.assertEqual(self.codex_tree(), {})

    def test_a_lock_on_either_home_stops_the_run_before_a_write(self):
        lock = self.codex / LOCK
        lock.mkdir()
        write(lock, "owner", f"{os.getpid()} someone\n")
        before = self.codex_tree()
        res = self.install("--with", "codex")
        self.assertEqual(res.returncode, 1, self.said(res))
        self.assertIn(str(lock), self.said(res))
        self.assertEqual(self.codex_tree(), before)
        self.assertEqual(tree(self.home, everything=True), {}, "a lock or an entry stayed behind")
        shutil.rmtree(lock)
        self.connected()
        self.assertFalse(lock.exists() or (self.home / LOCK).exists())


class AnswerTests(CodexCase):
    """Nothing reaches Codex before the owner has said yes, whoever starts the installer."""

    def setUp(self):
        super().setUp()
        write(self.codex, "AGENTS.md", "# Mine\n")
        write(self.codex, "skills/mine/SKILL.md", "mine\n")
        self.before = self.codex_tree()

    def assertConnected(self) -> None:
        shutil.rmtree(self.codex / "skills/mine")
        self.assertCodexWired()
        self.assertEqual((self.check()[0], self.one()["status"]), (0, "ok"))

    def test_the_question_comes_back_until_there_is_an_answer(self):
        for args in ((), ("--if-present",), ("--take-over",), ("--if-present",)):
            with self.subTest(args):
                self.assertUnanswered(self.before, *args)
                self.assertWiredTo(self.clone)

    def test_an_update_not_committed_yet_asks_and_does_not_wait(self):
        git(self.clone, "reset", "-q", "HEAD~1")
        self.assertNotIn("waiting", self.assertUnanswered(self.before))

    def test_a_yes_is_remembered(self):
        """While it waits for a commit, over later runs, and when our block was deleted by hand."""
        git(self.clone, "reset", "-q", "HEAD~1")
        self.connected()
        self.assertEqual(self.agents.read_text(encoding="utf-8"), "# Mine\n")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "the update")
        self.installed("--if-present")
        write(self.codex, "AGENTS.md", "# Mine\n")
        self.assertEqual(self.one()["status"], "stale")
        self.installed("--if-present")
        self.assertConnected()

    def test_a_yes_to_an_update_is_a_yes_unless_there_was_a_no(self):
        self.installed()
        res = self.installed("--if-present", "--yes")
        self.assertIn("OpenAI", res.stdout)
        self.assertLess(res.stdout.index("OpenAI"), res.stdout.index("AGENTS.md: done"))
        self.installed("--if-present")
        self.installed("--without", "codex")
        left = self.codex_tree()
        for args in (("--if-present", "--yes"), ("--yes",)):
            self.assertIn("left out, as you asked", self.said(self.installed(*args)))
            self.assertEqual((self.one()["status"], self.codex_tree()), ("declined", left))
        self.connected()
        self.assertConnected()

    def test_a_no_said_before_codex_came_outlives_a_yes_to_an_update(self):
        away = self.tmp / "away"
        self.codex.rename(away)
        self.installed("--without", "codex")
        away.rename(self.codex)
        self.installed("--if-present", "--yes")
        self.assertEqual((self.one()["status"], self.codex_tree()), ("declined", self.before))

    def test_a_yes_to_an_update_before_codex_came_says_nothing_of_it(self):
        away = self.tmp / "away"
        self.codex.rename(away)
        self.installed("--yes")
        away.rename(self.codex)
        self.assertUnanswered(self.before, "--if-present")

    def test_a_yes_said_before_codex_came_connects_it_once(self):
        away = self.tmp / "away"
        self.codex.rename(away)
        self.assertIn("your yes is kept", self.connected().stdout)
        self.assertFalse(self.codex.exists())
        away.rename(self.codex)
        self.installed("--if-present")
        self.assertConnected()
        self.assertNotIn("let_in", self.record())

    def test_our_block_is_what_connected_means(self):
        """A link of ours, or a record that names no yes, is not it; the block alone is."""
        self.connected()
        kept = {key: value for key, value in self.record(self.codex).items() if key != "agreed"}
        write(self.codex, RECORD, json.dumps(kept))
        principle(self.clone, SHARED, statement="Another one.")
        self.installed("--if-present")
        self.assertIn("Another one.", self.block_of())
        self.assertNotIn("agreed", self.record(self.codex), "a yes nobody said was written down")
        write(self.codex, "AGENTS.md", "# Mine\n")
        self.assertUnanswered(self.codex_tree(), "--if-present")

    def test_codex_alone_is_asked_too(self):
        self.home.rmdir()
        for args in ((), ("--if-present",)):
            self.assertUnanswered(self.before, *args)
            self.assertFalse(self.home.exists())
        self.installed("--if-present", "--yes")
        self.assertConnected()

    def test_a_machine_nobody_wired_is_not_asked(self):
        before = tree(self.user, everything=True)
        self.assertNotIn("OpenAI", self.said(self.install("--if-present")))
        self.assertSkipped(self.install("--if-present", "--yes"), before, "not wired")

    def test_whatever_moment_a_run_with_a_yes_stops_at(self):
        self.connected(env=self.fault("trace", name="count"))

        def killed(plain: InstallCase, n: int) -> None:
            shutil.rmtree(plain.clone)
            codex_clone(plain.clone)
            home = plain.user / ".codex"
            plain.home.mkdir()
            write(home, "AGENTS.md", "# Mine\n")
            plain.install("--with", "codex", env=plain.fault("kill", at=n))
            plain.assertTrue((home / "AGENTS.md").read_text(encoding="utf-8").startswith("# Mine\n"))
            plain.installed("--with", "codex")
            plain.assertEqual(plain.check()[1]["runtimes"]["codex"]["status"], "ok")

        on_machines(len(self.mutations("count")), killed, every=4)

    def test_a_no_stands_whatever_moment_its_run_stops_at(self):
        """What a stopped run left is taken out by the next one, and no run reads it as a yes."""
        self.connected()
        self.installed("--without", "codex", env=self.fault("trace", name="count"))
        count = len(self.mutations("count"))
        self.assertGreater(count, 6)

        def stopped(plain: InstallCase, n: int) -> None:
            shutil.rmtree(plain.clone)
            codex_clone(plain.clone)
            home = plain.user / ".codex"
            plain.home.mkdir()
            write(home, "AGENTS.md", "# Mine\n")
            plain.installed("--with", "codex")

            def stands() -> list:
                return [json.loads((home / RECORD).read_text(encoding="utf-8")), (home / "AGENTS.md").read_bytes(),
                        sorted(path.name for path in (home / "skills").glob("*"))]

            before = stands()
            how = "kill" if n % 2 else "fail"
            plain.install("--without", "codex", env=plain.fault(how, at=n))
            if stands() == before:
                return              # it stopped before it had written anything
            plain.assertEqual(plain.check()[1]["runtimes"]["codex"]["status"],
                              "declined" if before[0].get("state") == "declined"
                              or stands()[0]["state"] == "declined" else "stale")
            plain.installed(*(("--if-present", "--yes") if n % 4 < 2 else ()))
            plain.assertEqual((home / "AGENTS.md").read_text(encoding="utf-8"), "# Mine\n")
            plain.assertFalse((home / "skills").exists())
            plain.assertEqual(plain.check()[1]["runtimes"]["codex"]["status"], "declined")

        on_machines(count, stopped)

    def test_a_failed_no_names_its_own_command(self):
        self.connected()
        res = self.install("--without", "codex", env=self.fault("fail", at=6))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn(f"(bash {INSTALL} --without codex)", res.stderr)

    def test_an_uninstall_that_stopped_has_forgotten_the_yes(self):
        self.connected()
        self.uninstalled(env=self.fault("trace", name="count"))
        link = next(n for n, line in enumerate(self.mutations("count"), 1)
                    if f"{self.codex}/skills/minder-mem-alpha" in line)
        self.connected()
        self.uninstall(env=self.fault("kill", at=link))
        self.assertNotIn("agreed", self.record(self.codex))
        self.assertIn("is not connected", self.installed().stdout)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), "# Mine\n")

    def test_a_stopped_no_of_another_clone_is_no_finding_here(self):
        """Only the clone whose part it is can take the rest out; here the check stays green."""
        other = codex_clone(self.tmp / "other")
        self.connected(clone=other)
        text = (self.codex / RECORD).read_text(encoding="utf-8")
        write(self.codex, RECORD, json.dumps(dict(json.loads(text), leaving=True)))
        self.assertEqual(self.check(clone=other)[1]["runtimes"]["codex"]["status"], "stale")
        self.installed("--take-over")
        self.assertEqual((self.check()[0], self.one()["status"]), (0, "declined"))

    def test_a_no_takes_back_a_yes_said_before_codex_came(self):
        away = self.tmp / "away"
        self.codex.rename(away)
        self.connected()
        away.rename(self.codex)
        whole = self.text()
        write(self.home, "CLAUDE.md", whole + f"{BEGIN}\n")
        self.assertEqual(self.install("--without", "codex").returncode, 2, "Claude Code's home is refused")
        self.assertNotIn("let_in", self.record())
        write(self.home, "CLAUDE.md", whole)
        shutil.rmtree(self.codex / "minder-memory")
        self.assertUnanswered(self.before, "--if-present")


class NoteAndChoiceTests(CodexCase):

    NOTE = "Codex reads AGENTS.override.md instead"

    def test_an_override_file_is_a_note_and_no_finding(self):
        self.connected()
        write(self.codex, "AGENTS.override.md", "mine\n")
        code, payload = self.check()
        codex = payload["runtimes"]["codex"]
        self.assertEqual((code, codex["status"], payload["actions"]), (0, "ok", []), payload)
        self.assertIn(self.NOTE, " ".join(codex["notes"]))
        self.assertIn(self.NOTE, self.install("check").stdout)
        principle(self.clone, SHARED, statement="Another one.")
        code, payload = self.check()
        self.assertEqual((code, payload["runtimes"]["codex"]["status"]), (1, "stale"))
        self.assertIn(f"bash {INSTALL}", payload["actions"])
        self.installed()
        self.assertCodexWired()
        write(self.codex, "AGENTS.override.md", " \n")
        self.assertEqual(self.one()["notes"], [], "Codex passes over an empty file")

    def test_left_out_stays_left_out(self):
        write(self.codex, "AGENTS.md", "# Mine\n")
        self.connected()
        self.installed("--without", "codex")
        self.assertWiredTo(self.clone)
        self.assertEqual(self.agents.read_text(encoding="utf-8"), "# Mine\n")
        self.assertFalse((self.codex / "skills").exists())
        left = self.codex_tree()
        for args in ((), ("--if-present",), ("--take-over",), ("--without", "codex")):
            with self.subTest(args):
                self.installed(*args)
                self.assertEqual(self.codex_tree(), left)
        code, payload = self.check()
        self.assertEqual((code, payload["status"], payload["runtimes"]["codex"]["status"],
                          payload["actions"]), (0, "ok", "declined", []), payload)
        self.installed("--with", "codex")
        self.assertCodexWired()
        self.installed()
        self.assertCodexWired()

    def test_left_out_before_it_was_ever_in(self):
        """Also while it waits for a commit, and where its file could not be written."""
        git(self.clone, "reset", "-q", "HEAD~1")
        real = write(self.tmp, "dotfiles/AGENTS.md", "# Mine\n")
        self.agents.symlink_to(real)
        self.installed("--without", "codex")
        self.assertEqual(self.one()["status"], "declined")
        git(self.clone, "add", "-A")
        git(self.clone, "commit", "-qm", "the update")
        self.installed()
        self.assertEqual(self.one()["status"], "declined")
        self.assertEqual(real.read_text(encoding="utf-8"), "# Mine\n")
        self.uninstalled()
        self.assertEqual(sorted(p.name for p in self.codex.iterdir()), ["AGENTS.md", "minder-memory"])

    def test_the_choice_outlives_an_uninstall_until_it_is_taken_back(self):
        self.installed("--without", "codex")
        res = self.uninstalled()
        self.assertIn("--with codex", res.stdout)
        self.assertEqual([p for p in tree(self.home) if p != "minder-memory"], [])
        left = self.codex_tree()
        self.uninstalled()
        self.assertEqual(self.codex_tree(), left)
        self.installed()
        self.assertWiredTo(self.clone)
        self.assertEqual((self.one()["status"], self.codex_tree()), ("declined", left))
        self.installed("--with", "codex")
        self.assertCodexWired()
        self.uninstalled()
        self.assertEqual(self.codex_tree(), {})
        self.assertUnanswered({})

    def test_left_out_before_codex_is_on_the_machine(self):
        self.codex.rmdir()
        elsewhere = {"CODEX_HOME": str(self.tmp / "elsewhere")}
        self.installed("--without", "codex")
        self.assertFalse(self.codex.exists())
        self.installed()
        self.assertEqual((self.check()[0], self.one()["status"]), (0, "absent"))
        self.assertIn("left out already", self.installed("--without", "codex").stdout)
        write(self.codex, "AGENTS.md", "# Mine\n")
        before = self.codex_tree()
        for again in ((), ("--if-present",)):
            self.installed(*again)
            self.assertEqual((self.one()["status"], self.codex_tree()), ("declined", before))
        Path(elsewhere["CODEX_HOME"]).mkdir()
        self.assertEqual(self.one(env=elsewhere)["status"], "unanswered",
                         "one home's choice is not another's")
        self.uninstalled()
        self.assertSkipped(self.install("--if-present"), tree(self.user, everything=True))
        self.uninstalled()
        self.installed()
        self.assertEqual((self.one()["status"], self.codex_tree()), ("declined", before))
        self.installed("--with", "codex")
        self.assertCodexWired()
        self.uninstalled()
        self.assertEqual(tree(self.home, everything=True), {}, "a choice taken back is still kept")
        self.assertUnanswered(self.codex_tree())

    def test_taken_back_before_codex_is_on_the_machine(self):
        self.codex.rmdir()
        self.installed("--without", "codex")
        self.connected("--with", "codex")
        self.codex.mkdir()
        self.installed("--if-present")
        self.assertCodexWired()

    def test_a_choice_that_cannot_be_kept_is_no_success(self):
        self.codex.rmdir()
        write(self.home, "CLAUDE.md", f"{BEGIN}\n")
        before = tree(self.user, everything=True)
        self.assertRefused(self.install("--without", "codex"), before)
        write(self.home, "CLAUDE.md", "")
        other = codex_clone(self.tmp / "other")
        self.connected(clone=other)
        before = tree(self.user, everything=True)
        self.assertSkipped(self.install("--without", "codex"), before, str(other))

    def test_leaving_out_a_file_shared_with_claude_code_keeps_its_block(self):
        """Whichever of the two is the link, and a second name of one file."""
        def codex_links():
            write(self.home, "CLAUDE.md", "# Mine\n")
            self.agents.symlink_to(self.home / "CLAUDE.md")

        def claude_links():
            (self.home / "CLAUDE.md").symlink_to(write(self.codex, "AGENTS.md", "# Mine\n"))

        def one_file():
            os.link(write(self.home, "CLAUDE.md", "# Mine\n"), self.agents)

        for bind in (codex_links, claude_links, one_file):
            with self.subTest(bind.__name__):
                bind()
                self.assertEqual(self.install("--with", "codex").returncode, 2)
                if bind is one_file:        # the write above gave each name a file of its own
                    self.agents.unlink()
                    os.link(self.home / "CLAUDE.md", self.agents)
                before = self.text()
                self.assertIn(BEGIN, before)
                self.installed("--without", "codex")
                self.assertEqual(self.text(), before)
                self.assertEqual((self.check()[0], self.one()["status"]), (0, "declined"))
                if bind is not one_file:    # that write, too, would part the two names
                    self.uninstalled()
                    self.assertEqual(self.text(), "# Mine\n")
                for home in (self.home, self.codex):
                    shutil.rmtree(home)
                    home.mkdir()

    def test_our_text_in_a_file_moved_away_since_goes(self):
        self.connected()
        real = self.tmp / "dotfiles.md"
        shutil.move(str(self.agents), str(real))
        self.agents.symlink_to(real)
        self.assertEqual(self.install().returncode, 2)
        self.installed("--without", "codex")
        self.assertNotIn(BEGIN, real.read_text(encoding="utf-8"))
        self.assertEqual(self.one()["status"], "declined")

    def test_the_flags_go_with_apply_and_name_codex(self):
        for args in (["check", "--without", "codex"], ["uninstall", "--with", "codex"],
                     ["--without", "claude-code"], ["--without", "codex", "--with", "codex"],
                     ["check", "--yes"], ["print", "--yes"]):
            with self.subTest(args):
                self.assertEqual(self.install(*args).returncode, 64)
        self.assertEqual(tree(self.user), {".claude": ("dir", ""), ".codex": ("dir", "")})


class CheckUpdateTests(CodexCase):

    def test_no_answer_is_no_fault(self):
        self.installed()
        probe = self.probes()["codex-wiring"]
        self.assertEqual(probe["status"], "skip")
        self.assertIn("not connected", probe["evidence"])

    def probes(self) -> dict:
        res = subprocess.run([sys.executable, str(self.clone / "scripts/check_update.py"), "--json",
                              "--repo-root", str(self.clone)], capture_output=True, text=True,
                             encoding="utf-8", cwd=str(self.clone), env=clean_env(self.user))
        return {p["probe"]: p for p in json.loads(res.stdout)["probes"]}

    def test_each_state_of_the_codex_home(self):
        self.connected()
        self.assertEqual(self.probes()["codex-wiring"]["status"], "ok")
        principle(self.clone, SHARED, statement="Another one.")
        probes = self.probes()
        self.assertEqual((probes["codex-wiring"]["status"], probes["managed-block"]["status"]),
                         ("fail", "ok"))
        self.installed("--without", "codex")
        self.assertEqual(self.probes()["codex-wiring"]["status"], "skip")
        self.installed("--with", "codex")
        self.uninstalled()
        shutil.rmtree(self.codex)
        self.installed()
        self.assertEqual(self.probes()["codex-wiring"]["status"], "skip")
        self.codex.mkdir()
        git(self.clone, "reset", "-q", "HEAD~1")
        self.connected()
        self.assertEqual(self.probes()["codex-wiring"]["status"], "warn")

    def test_codex_refused_does_not_fail_the_other_probes(self):
        self.connected()
        shutil.move(str(self.agents), str(self.tmp / "AGENTS.md"))
        self.agents.symlink_to(self.tmp / "AGENTS.md")
        probes = self.probes()
        self.assertEqual((probes["codex-wiring"]["status"], probes["managed-block"]["status"],
                          probes["skill-count"]["status"]), ("fail", "ok", "ok"))

    def test_codex_alone(self):
        self.home.rmdir()
        self.connected()
        probes = self.probes()
        self.assertEqual((probes["codex-wiring"]["status"], probes["managed-block"]["status"],
                          probes["harness-paths"]["status"], probes["skill-count"]["status"]),
                         ("ok", "skip", "skip", "skip"))


if __name__ == "__main__":
    unittest.main()
