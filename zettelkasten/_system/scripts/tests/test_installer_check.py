"""`install.sh check`, and the harness probes of `check_update.py` computed from it.

`check` compares content and targets, not names, and writes nothing: `ok` exits 0,
`stale` 1, `refused` 2, `skipped` 3.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from ._install_fixture import (BEGIN, END, HOT, RULE, SKILLS, InstallCase, clean_env, make_clone, tree,
                               write)

COPY = {"MINDER_MEMORY_INSTALL_MODE": "copy"}


class CheckCase(InstallCase):

    def status(self, entry: str, payload: dict) -> str:
        found = [v for k, v in self.rows(payload).items() if k.replace(os.sep, "/").endswith(entry)]
        self.assertEqual(len(found), 1, f"{entry} in {self.rows(payload)}")
        return found[0]

    def assertFinding(self, entry: str, status: str, **kw) -> dict:
        rc, payload = self.check(**kw)
        self.assertEqual((rc, payload["status"]), (1, "stale"), payload)
        self.assertEqual(self.status(entry, payload), status)
        self.assertTrue(payload["actions"], "a finding with nothing to do about it")
        return payload


class CheckTests(CheckCase):

    def test_a_wired_machine_is_ok(self):
        self.wired()
        rc, payload = self.check()
        self.assertEqual(rc, 0, payload)
        self.assertEqual(payload["schema"], 1)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["actions"], [])
        claude = payload["runtimes"]["claude-code"]
        self.assertEqual((claude["status"], claude["mode"]), ("ok", "link"))
        self.assertEqual(os.path.realpath(claude["home"]), str(self.home))
        self.assertEqual(os.path.realpath(claude["owner"]), str(self.clone))
        for entry in [f"minder-memory/{n}" for n in HOT] + [f"skills/{n}" for n in SKILLS]:
            self.assertEqual(self.status(entry, payload), "ok")

    def test_it_writes_nothing_in_the_home_or_the_clone(self):
        self.wired()
        (self.home / "skills/minder-mem-beta").unlink()
        before = (tree(self.user, everything=True), tree(self.clone))
        self.assertEqual(self.install("check").returncode, 1)
        self.assertEqual((tree(self.user, everything=True), tree(self.clone)), before)

    def test_it_does_not_create_a_home(self):
        self.assertEqual(self.install("check").returncode, 1)
        self.assertEqual(tree(self.user, everything=True), {})
        self.assertEqual(self.install("check", "--if-present").returncode, 3)

    def test_a_missing_entry(self):
        self.wired()
        (self.home / "minder-memory/constitution-core.md").unlink()
        self.assertFinding("minder-memory/constitution-core.md", "missing")
        self.installed()
        self.assertEqual(self.check()[0], 0)

    def test_a_link_into_another_clone_is_foreign_although_its_name_is_right(self):
        other = make_clone(self.tmp / "other")
        self.wired()
        link = self.home / "skills/minder-mem-alpha"
        link.unlink()
        link.symlink_to(other / "integrations/claude-code/skills/minder-mem-alpha")
        self.assertFinding("skills/minder-mem-alpha", "foreign")

    def test_the_users_own_file_at_our_name_is_foreign(self):
        self.wired()
        place = self.home / "minder-memory/advisory-baseline.md"
        place.unlink()
        place.write_text("mine\n", encoding="utf-8")
        self.assertFinding("minder-memory/advisory-baseline.md", "foreign")

    def test_the_right_target_by_another_spelling_is_ok(self):
        self.wired()
        alias = self.tmp / "alias"
        alias.symlink_to(self.clone, target_is_directory=True)
        link = self.home / "skills/minder-mem-alpha"
        link.unlink()
        link.symlink_to(alias / "integrations/claude-code/skills/minder-mem-alpha")
        rc, payload = self.check()
        self.assertEqual((rc, self.status("skills/minder-mem-alpha", payload)), (0, "ok"))

    def test_a_pull_that_changes_the_rule_reaches_the_home_without_a_run(self):
        self.wired()
        write(self.clone, RULE, "# Rule, changed\n")
        self.assertEqual(self.check()[0], 0)
        self.assertTrue((self.home / "minder-memory/minder-memory.md").read_text(
            encoding="utf-8").startswith("# Rule, changed\n"))

    def test_a_copy_whose_source_changed_is_stale_until_the_next_apply(self):
        self.wired(env=COPY)
        rc, payload = self.check()
        self.assertEqual((rc, payload["runtimes"]["claude-code"]["mode"]), (0, "copy"))
        write(self.clone, "integrations/claude-code/skills/minder-mem-beta/SKILL.md", "new\n")
        self.assertFinding("skills/minder-mem-beta", "stale")
        self.installed(env=COPY)
        self.assertEqual(self.check()[0], 0)

    def test_an_edited_or_absent_block_is_a_finding(self):
        self.wired()
        text = self.text()
        for name, changed in {"a line gone": text.replace(
                "- @~/.claude/minder-memory/constitution-core.md\n", ""), "no block": "# Mine\n"}.items():
            with self.subTest(name):
                self.claude_md.write_text(changed, encoding="utf-8")
                rc, payload = self.check()
                self.assertEqual((rc, payload["status"]), (1, "stale"))

    def test_the_users_text_around_the_block_is_no_finding(self):
        write(self.home, "CLAUDE.md", "# Mine\n")
        self.installed()
        self.claude_md.write_text("more\n" + self.text() + "and more\n", encoding="utf-8")
        self.assertEqual(self.check()[0], 0)

    def test_an_unfinished_install_is_a_finding(self):
        res = self.install(env=self.fault("kill", on="CLAUDE.md"))
        self.assertNotEqual(res.returncode, 0)
        rc, payload = self.check()
        self.assertEqual((rc, payload["status"]), (1, "stale"))
        self.installed()
        self.assertEqual(self.check()[0], 0)

    def test_what_apply_would_refuse_is_refused(self):
        self.wired()
        self.claude_md.write_text(f"{BEGIN}\n{BEGIN}\n{END}\n", encoding="utf-8")
        rc, payload = self.check()
        self.assertEqual((rc, payload["status"]), (2, "refused"))
        self.assertTrue(any("CLAUDE.md" in a for a in payload["actions"]), payload["actions"])

    def test_a_machine_of_another_live_clone_is_skipped_and_named(self):
        other = make_clone(self.tmp / "other")
        self.wired(clone=other)
        rc, payload = self.check()
        self.assertEqual((rc, payload["status"]), (3, "skipped"))
        self.assertEqual(os.path.realpath(payload["runtimes"]["claude-code"]["owner"]), str(other))
        self.assertEqual(self.check(clone=other)[0], 0)

    def test_the_words_and_the_json_agree(self):
        self.wired()
        self.assertEqual(self.install("check").returncode, 0)
        (self.home / "skills/minder-mem-beta").unlink()
        res = self.install("check")
        self.assertEqual(res.returncode, 1)
        self.assertIn("minder-mem-beta", res.stdout + res.stderr)


class CheckUpdateTests(CheckCase):
    """`check_update.py` keeps its probe names and asks the installer's check."""

    def probes(self, **env: str) -> dict:
        res = subprocess.run(
            [sys.executable, str(self.clone / "scripts/check_update.py"), "--json",
             "--repo-root", str(self.clone)],
            capture_output=True, text=True, encoding="utf-8", cwd=str(self.clone),
            env=clean_env(self.user, **env))
        try:
            return {p["probe"]: p for p in json.loads(res.stdout)["probes"]}
        except ValueError:
            self.fail(f"check_update printed no JSON: {res.stderr[-400:]}")

    def test_a_wired_machine_passes_under_the_known_names(self):
        self.wired()
        probes = self.probes()
        for name in ("managed-block", "harness-paths", "skill-count"):
            self.assertEqual(probes[name]["status"], "ok", probes[name])
        for name in ("rules-dir-clean", "legacy-harness-entries", "foreign-dangling-links"):
            self.assertIn(name, probes)

    def test_a_skill_that_comes_from_elsewhere_fails_the_probe(self):
        self.wired()
        link = self.home / "skills/minder-mem-alpha"
        link.unlink()
        link.symlink_to(write(self.tmp, "elsewhere/SKILL.md", "x\n").parent)
        self.assertEqual(self.probes()["skill-count"]["status"], "fail")

    def test_a_global_file_that_comes_from_elsewhere_fails_the_probe(self):
        self.wired()
        link = self.home / "minder-memory/constitution-core.md"
        link.unlink()
        link.symlink_to(write(self.tmp, "elsewhere/core.md", "x\n"))
        self.assertEqual(self.probes()["harness-paths"]["status"], "fail")

    def test_the_home_of_claude_config_dir_is_the_one_probed(self):
        config = str(self.tmp / "config")
        self.installed(env={"CLAUDE_CONFIG_DIR": config})
        self.assertTrue((Path(config) / "CLAUDE.md").is_file())
        self.assertFalse(self.home.exists())
        probes = self.probes(CLAUDE_CONFIG_DIR=config)
        for name in ("managed-block", "harness-paths", "skill-count"):
            self.assertEqual(probes[name]["status"], "ok", probes[name])

    def test_a_copied_wiring_passes(self):
        self.wired(env=COPY)
        self.assertFalse((self.home / "skills/minder-mem-alpha").is_symlink())
        probes = self.probes()
        for name in ("managed-block", "harness-paths", "skill-count"):
            self.assertEqual(probes[name]["status"], "ok", probes[name])


if __name__ == "__main__":
    unittest.main()
