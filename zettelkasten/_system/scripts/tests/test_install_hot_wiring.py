"""How `install.sh` wires the files every Claude Code session loads.

One mechanism: the installer links the global files into
`$CLAUDE_HOME/minder-memory/` — a directory Claude Code does not auto-load — and
the managed block in `$CLAUDE_HOME/CLAUDE.md` imports each of them. The block is
therefore the complete list of what the engine puts into a session outside this
repository. The engine doctrine is not in it: `AGENTS.md` points sessions in
this repository at it.

The six links an earlier installer placed in `$CLAUDE_HOME/rules/` (a directory
Claude Code DOES auto-load) are removed — by exact name, and only when the link
points into this repository. Anything else in `rules/` is somebody's.

Safety contract: every repository and every user's home lives in a
`TemporaryDirectory`; `HOME` always points there and nothing names another home.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from ._install_fixture import clean_env, fault_env, make_clone

_THIS = Path(__file__).resolve()
_REPO_ROOT = _THIS.parents[4]

HOT = ("minder-memory.md", "constitution-capture.md", "communication-baseline.md",
       "advisory-baseline.md", "constitution-core.md")
DOCTRINE_LINK = "minder-memory-engine-doctrine.md"
RETIRED = HOT + (DOCTRINE_LINK,)
SOURCES = {
    "constitution-capture.md": "zettelkasten/_system/docs/constitution-capture.md",
    "communication-baseline.md": "zettelkasten/_system/docs/communication-baseline.md",
    "advisory-baseline.md": "zettelkasten/_system/docs/advisory-baseline.md",
    "constitution-core.md": "zettelkasten/_system/views/constitution-core.md",
    DOCTRINE_LINK: "zettelkasten/_system/docs/ENGINE_DOCTRINE.md",
}
BEGIN = "<!-- MINDER-MEMORY BEGIN — managed by install.sh, do not edit by hand -->"
END = "<!-- MINDER-MEMORY END -->"
_IMPORT = re.compile(r"@(\S+)")


def _write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return p


def _wired(home: Path) -> list[str]:
    """What the installer linked beside `rules/`; its own record is not one of them."""
    return sorted(p.name for p in (home / "minder-memory").iterdir() if p.name != ".wiring.json")


def _block(md: str) -> str:
    return md[md.index(BEGIN):md.index(END)]


def _snapshot(home: Path) -> dict[str, str]:
    """Every entry under the home except the installer's dated backups."""
    out: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(home):
        dirnames[:] = [d for d in dirnames if not d.startswith(".minder-memory-backup-")]
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            rel = str(p.relative_to(home))
            if p.is_symlink():
                out[rel] = "-> " + os.readlink(p)
            elif p.is_file():
                out[rel] = p.read_text(encoding="utf-8")
            else:
                out[rel] = "<dir>"
    return out


class InstallHotWiringTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.repo = tmp / "repo"
        self.user = tmp / "user"
        self.home = self.user / ".claude"
        self.elsewhere = tmp / "elsewhere"
        self._fake_repo()
        self.home.mkdir(parents=True)
        self.elsewhere.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    # -- fixtures ---------------------------------------------------------- #

    def _fake_repo(self) -> None:
        repo = make_clone(self.repo)
        for name, rel in SOURCES.items():
            _write(repo, rel, f"{name}\n")

    def _legacy_home(self, *, target_root: Path | None = None) -> None:
        """The wiring a 1.4.0 installer leaves: six links in `rules/`, five imports."""
        root = target_root or self.repo
        rules = self.home / "rules"
        rules.mkdir(parents=True, exist_ok=True)
        os.symlink(root / "integrations/claude-code/built/rules/minder-memory.md",
                   rules / "minder-memory.md")
        for name, rel in SOURCES.items():
            os.symlink(root / rel, rules / name)
        _write(self.home, "CLAUDE.md",
               "# mine\n\n" + BEGIN + "\n"
               + "".join(f"- @~/.claude/rules/{n}\n" for n in HOT)
               + END + "\n\n- below\n")

    def _env(self, *, failing_block: bool = False) -> dict[str, str]:
        tmp = Path(self._tmp.name).resolve()
        return clean_env(self.user, **(fault_env(tmp, [tmp], "fail", on="CLAUDE.md")
                                       if failing_block else {}))

    def _run(self, *args: str, repo: Path | None = None,
             failing_block: bool = False) -> subprocess.CompletedProcess:
        installer = (repo or self.repo) / "integrations/claude-code/install.sh"
        return subprocess.run(["bash", str(installer), *args], cwd=str(repo or self.repo),  # portability-ok: invoked through bash, never by the executable bit
                              capture_output=True, text=True, encoding="utf-8",
                              env=self._env(failing_block=failing_block))

    def _ok(self, *args: str, repo: Path | None = None) -> subprocess.CompletedProcess:
        res = self._run(*args, repo=repo)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    # -- the new wiring ---------------------------------------------------- #

    def test_global_files_are_linked_beside_rules_not_into_it(self):
        self._ok()
        hot = self.home / "minder-memory"
        self.assertEqual(_wired(self.home), sorted(HOT))
        for name in HOT:
            self.assertTrue((hot / name).is_symlink(), name)
            self.assertTrue((hot / name).resolve().is_relative_to(self.repo.resolve()), name)
        rules = self.home / "rules"
        self.assertEqual([p.name for p in rules.iterdir()] if rules.is_dir() else [], [],
                         "nothing of the engine's may sit in the auto-loaded rules/")

    def test_the_block_imports_exactly_the_linked_files(self):
        self._ok()
        block = _block((self.home / "CLAUDE.md").read_text(encoding="utf-8"))
        imports = _IMPORT.findall(block)
        self.assertEqual(sorted(imports), sorted(f"~/.claude/minder-memory/{n}" for n in HOT))
        for imp in imports:
            self.assertTrue((self.home / imp.removeprefix("~/.claude/")).exists(), imp)

    def test_the_doctrine_is_not_wired_globally(self):
        self._ok()
        for p in self.home.rglob("*"):
            if p.is_symlink():
                self.assertNotEqual(p.resolve().name, "ENGINE_DOCTRINE.md", str(p))
        self.assertNotIn("ENGINE_DOCTRINE", (self.home / "CLAUDE.md").read_text(encoding="utf-8"))
        self.assertNotIn(DOCTRINE_LINK, (self.home / "CLAUDE.md").read_text(encoding="utf-8"))

    def test_every_source_rule_is_wired(self):
        """A rule added beside `minder-memory.md` without a table row would never be loaded."""
        sys.path.insert(0, str(_REPO_ROOT / "scripts"))
        from lib import ownership  # noqa: PLC0415
        wired = [name for name, _ in ownership.engine_global_files(_REPO_ROOT)]
        for src in sorted((_REPO_ROOT / "integrations/claude-code/rules").glob("*.md")):
            self.assertIn(src.name, wired, f"{src.name} has no row in the installer's table")

    # -- converging a 1.4.0 home ------------------------------------------- #

    def test_the_six_old_links_are_removed(self):
        self._legacy_home()
        self._ok()
        for name in RETIRED:
            self.assertFalse(os.path.lexists(self.home / "rules" / name), name)
        md = (self.home / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertNotIn("~/.claude/rules/", md)
        self.assertEqual(md.count(BEGIN), 1)
        self.assertLess(md.index("# mine"), md.index(BEGIN))
        self.assertLess(md.index(END), md.index("- below"))

    def test_an_old_link_recorded_through_the_physical_path_is_removed(self):
        """`/var` vs `/private/var`, a symlinked home: the same repository by another spelling."""
        physical = Path(os.path.realpath(self.repo))
        if physical == self.repo:
            alias = Path(self._tmp.name) / "alias"
            os.symlink(self.repo, alias)
            self._legacy_home(target_root=self.repo)
            self._ok(repo=alias)
        else:
            self._legacy_home(target_root=physical)
            self._ok()
        for name in RETIRED:
            self.assertFalse(os.path.lexists(self.home / "rules" / name), name)

    def test_what_is_not_ours_in_rules_is_left_alone(self):
        rules = self.home / "rules"
        _write(self.home, "rules/constitution-core.md", "my own file under a retired name\n")
        _write(self.elsewhere, "doctrine.md", "another product\n")
        os.symlink(self.elsewhere / "doctrine.md", rules / DOCTRINE_LINK)
        _write(self.home, "rules/mine.md", "mine\n")
        os.symlink(self.repo / "zettelkasten/_system/docs/advisory-baseline.md", rules / "my-link.md")
        self._ok()
        self.assertEqual((rules / "constitution-core.md").read_text(encoding="utf-8"),
                         "my own file under a retired name\n")
        self.assertTrue((rules / DOCTRINE_LINK).is_symlink())
        self.assertEqual(os.readlink(rules / DOCTRINE_LINK), str(self.elsewhere / "doctrine.md"))
        self.assertTrue((rules / "mine.md").is_file())
        self.assertTrue((rules / "my-link.md").is_symlink(),
                        "a link the owner made under their own name is theirs, whatever it points at")

    def test_a_second_run_changes_nothing(self):
        self._legacy_home()
        self._ok()
        self.assertFalse(os.path.lexists(self.home / "rules" / DOCTRINE_LINK),
                         "precondition: the first run converged")
        before = _snapshot(self.home)
        self._ok()
        self.assertEqual(_snapshot(self.home), before)

    def test_without_the_ownership_helper_nothing_is_touched_and_the_run_fails(self):
        """Never silently: an exit 0 would retire migration 036 for good."""
        (self.repo / "scripts/lib/ownership.py").unlink()
        self._legacy_home()
        before = _snapshot(self.home)
        res = self._run()
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("ownership", res.stdout + res.stderr)
        self.assertEqual(_snapshot(self.home), before)

    def test_a_block_that_cannot_be_rewritten_keeps_the_old_links_and_fails(self):
        """The old block imports the old links: retiring them under an unchanged block kills every import."""
        self._legacy_home()
        before = (self.home / "CLAUDE.md").read_text(encoding="utf-8")
        res = self._run(failing_block=True)
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.home / "CLAUDE.md").read_text(encoding="utf-8"), before)
        for name in RETIRED:
            self.assertTrue((self.home / "rules" / name).is_symlink(), name)
        self.assertFalse(any(p.name.startswith("CLAUDE.md.") for p in self.home.iterdir()),
                         "temporary files are cleaned up on failure")

    def test_a_crlf_claude_md_is_rewritten_not_left_importing_retired_links(self):
        """A Windows editor saves CRLF; a marker that no longer matches must not mean a silent no-op."""
        self._legacy_home()
        md = self.home / "CLAUDE.md"
        md.write_bytes(md.read_bytes().replace(b"\n", b"\r\n"))
        self._ok()
        text = md.read_text(encoding="utf-8")
        self.assertNotIn("~/.claude/rules/", text)
        self.assertEqual(text.count("@~/.claude/minder-memory/"), len(HOT))
        self.assertEqual(text.count("MINDER-MEMORY BEGIN"), 1)
        self.assertIn("# mine", text)
        self.assertIn("- below", text)

    def test_a_block_without_its_closing_marker_is_refused_and_nothing_is_lost(self):
        """The splice skips to the END marker; without one it dropped everything after BEGIN."""
        self._legacy_home()
        md = self.home / "CLAUDE.md"
        md.write_text(md.read_text(encoding="utf-8").replace(END, "<!-- end of minder block -->"),
                      encoding="utf-8")
        before = md.read_text(encoding="utf-8")
        res = self._run()
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(md.read_text(encoding="utf-8"), before)
        for name in RETIRED:
            self.assertTrue((self.home / "rules" / name).is_symlink(), name)

    def test_an_old_link_recorded_through_an_alias_is_removed_from_the_real_path(self):
        alias = Path(self._tmp.name) / "alias"
        os.symlink(self.repo, alias)
        self._legacy_home(target_root=alias)
        self._ok()
        for name in RETIRED:
            self.assertFalse(os.path.lexists(self.home / "rules" / name), name)

    def test_a_relative_old_link_is_removed(self):
        rules = self.home / "rules"
        rules.mkdir(parents=True)
        target = self.repo / SOURCES[DOCTRINE_LINK]
        os.symlink(os.path.relpath(target, rules), rules / DOCTRINE_LINK)
        self._ok()
        self.assertFalse(os.path.lexists(rules / DOCTRINE_LINK))

    def test_the_global_files_table_is_read_from_any_clone_and_fails_closed(self):
        sys.path.insert(0, str(_REPO_ROOT / "scripts"))
        from lib import ownership  # noqa: PLC0415
        rel = "scripts/install/tables.py"
        root = Path(self._tmp.name) / "variants"
        shutil.copy(_REPO_ROOT / rel, _write(root, rel, ""))
        self.assertEqual([name for name, _ in ownership.engine_global_files(root)], list(HOT))
        for name, text in {"no table": "", "not Python": "GLOBAL_FILES = (\n"}.items():
            with self.subTest(name):
                _write(root, rel, text)
                with self.assertRaises(ownership.GlobalFilesUnreadable):
                    ownership.engine_global_files(root)
        with self.assertRaises(ownership.GlobalFilesUnreadable):
            ownership.engine_global_files(Path(self._tmp.name) / "no-such-clone")

    def _probes(self) -> dict[str, dict]:
        """What the post-update check of the clone itself answers."""
        res = subprocess.run([sys.executable, str(self.repo / "scripts/check_update.py"), "--json",
                              "--repo-root", str(self.repo)], cwd=str(self.repo),
                             capture_output=True, text=True, encoding="utf-8", env=self._env())
        self.assertTrue(res.stdout.startswith("{"), res.stderr[-600:])
        return {p["probe"]: p for p in json.loads(res.stdout)["probes"]}

    def test_the_check_fails_when_it_cannot_read_the_global_files(self):
        self._ok()
        _write(self.repo, "scripts/install/tables.py", "GLOBAL_FILES = (\n")
        probes = self._probes()
        for name in ("harness-paths", "managed-block"):
            self.assertEqual(probes[name]["status"], "fail", probes[name])

    def test_the_post_update_check_reads_the_global_files_from_the_installer(self):
        """One list: the installer's table. The check derives its required paths from it."""
        self._ok()
        self.assertEqual(self._probes()["harness-paths"]["status"], "ok")
        for name in HOT:
            (self.home / "minder-memory" / name).unlink()
        probe = self._probes()["harness-paths"]
        self.assertEqual(probe["status"], "fail")
        for name in HOT:
            self.assertIn(name, probe["evidence"])

    def test_a_claude_md_kept_in_dotfiles_stays_a_link(self):
        """Replacing the link with a file cut the owner's CLAUDE.md off from their dotfiles repo."""
        self._legacy_home()
        dotfiles = Path(self._tmp.name) / "dotfiles" / "CLAUDE.md"
        dotfiles.parent.mkdir()
        (self.home / "CLAUDE.md").rename(dotfiles)
        os.symlink(dotfiles, self.home / "CLAUDE.md")
        for _ in range(2):
            self._ok()
            self.assertTrue((self.home / "CLAUDE.md").is_symlink())
            text = dotfiles.read_text(encoding="utf-8")
            self.assertEqual(text.count("@~/.claude/minder-memory/"), len(HOT))
            self.assertIn("# mine", text)
        self._uninstall_ok = self._uninstall()
        self.assertEqual(self._uninstall_ok.returncode, 0, self._uninstall_ok.stderr)
        self.assertTrue((self.home / "CLAUDE.md").is_symlink())
        self.assertNotIn("MINDER-MEMORY BEGIN", dotfiles.read_text(encoding="utf-8"))

    def test_malformed_marker_layouts_are_refused_and_nothing_is_lost(self):
        """Only well-formed BEGIN…END pairs are spliced; anything else would drop the owner's text."""
        layouts = {
            "end-before-begin": "# mine\n{END}\nmiddle of mine\n{BEGIN}\n- old\ntail of mine\n",
            "begin-twice-in-a-row": "# mine\n{BEGIN}\n- old\n{BEGIN}\n- older\n{END}\ntail of mine\n",
            "end-twice-in-a-row": "# mine\n{BEGIN}\n- old\n{END}\nmiddle\n{END}\ntail of mine\n",
        }
        md = self.home / "CLAUDE.md"
        for name, layout in layouts.items():
            with self.subTest(layout=name):
                text = layout.format(BEGIN=BEGIN, END=END)
                md.write_text(text, encoding="utf-8")
                for tool in (self._run, self._uninstall):
                    res = tool()
                    self.assertNotEqual(res.returncode, 0, f"{tool.__name__}: {res.stdout}{res.stderr}")
                    self.assertEqual(md.read_text(encoding="utf-8"), text, tool.__name__)

    def test_a_stray_end_marker_with_no_block_is_refused(self):
        md = self.home / "CLAUDE.md"
        for eol in ("\n", "\r\n"):
            text = f"# mine{eol}{END}{eol}tail{eol}"
            md.write_bytes(text.encode("utf-8"))
            for tool in (self._run, self._uninstall):
                res = tool()
                self.assertNotEqual(res.returncode, 0, f"{tool.__name__}: {res.stdout}{res.stderr}")
                self.assertEqual(md.read_bytes(), text.encode("utf-8"), tool.__name__)

    def test_two_well_formed_blocks_still_collapse_to_one(self):
        md = self.home / "CLAUDE.md"
        md.write_text(f"# mine\n{BEGIN}\n- a\n{END}\nmiddle\n{BEGIN}\n- b\n{END}\ntail\n", encoding="utf-8")
        self._ok()
        text = md.read_text(encoding="utf-8")
        self.assertEqual(text.count(BEGIN), 1)
        self.assertIn("middle", text)
        self.assertIn("tail", text)

    def test_concurrent_installs_leave_a_whole_installation(self):
        """Two runs at once (a manual install while an update runs 036) must not destroy each other's work."""
        self._legacy_home()
        installer = self.repo / "integrations/claude-code/install.sh"
        procs = [subprocess.Popen(["bash", str(installer)], cwd=str(self.repo),  # portability-ok: invoked through bash, never by the executable bit
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  env=self._env()) for _ in range(4)]
        outs = [(p.wait(timeout=120), p.stdout.read().decode("utf-8", "replace")) for p in procs]
        for p in procs:
            p.stdout.close()
        self.assertTrue(any(rc == 0 for rc, _ in outs), outs)
        for rc, out in outs:
            if rc != 0:
                self.assertIn("another install", out)
        for name in HOT:
            self.assertTrue((self.home / "minder-memory" / name).exists(), name)
        self.assertEqual([p.name for p in (self.repo / "integrations/claude-code").iterdir()
                          if p.name.startswith("built")], [])
        self._ok()

    def test_a_lock_left_by_a_dead_run_is_taken_over(self):
        lock = self.home / ".minder-memory-install.lock"
        lock.mkdir()
        (lock / "owner").write_text("999999 dead-run-token\n", encoding="utf-8")
        self._ok()
        self.assertFalse(lock.exists())

    def test_contender_preserves_a_takeover_before_its_owner_is_published(self):
        lock = self.home / ".minder-memory-install.lock"
        lock.mkdir()
        prior_owner = "999999 dead-run-token\n"
        (lock / "owner").write_text(prior_owner, encoding="utf-8")
        takeover = lock.with_name(lock.name + ".takeover")
        takeover.mkdir()

        result = self._run()

        output = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0, output)
        self.assertIn("another install", output)
        self.assertTrue(takeover.is_dir())
        self.assertEqual((lock / "owner").read_text(encoding="utf-8"), prior_owner)
        self.assertFalse((self.home / "minder-memory").exists())

    def test_a_mkdir_that_reports_success_to_everyone_does_not_give_the_lock_away(self):
        """The uutils `mkdir` answers so under a race; here it always does."""
        shim = Path(self._tmp.name) / "shim"
        real = shutil.which("mkdir")
        _write(shim, "mkdir", f'#!/bin/sh\nexec "{real}" -p "$@"\n').chmod(0o755)
        env = {**self._env(), "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}"}
        lock = self.home / ".minder-memory-install.lock"
        lock.mkdir()
        for owner in (f"{os.getpid()} live-run-token\n", ""):
            with self.subTest(owner=owner):
                (lock / "owner").write_text(owner, encoding="utf-8")
                result = subprocess.run(["bash", str(self.repo / "integrations/claude-code/install.sh")],  # portability-ok: invoked through bash, never by the executable bit
                                        cwd=str(self.repo), capture_output=True, text=True,
                                        encoding="utf-8", env=env)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("another install", result.stdout + result.stderr)
                self.assertEqual((lock / "owner").read_text(encoding="utf-8"), owner)
                self.assertFalse((self.home / "minder-memory").exists())

    def test_many_runs_racing_for_a_dead_runs_lock_leave_a_whole_installation(self):
        """Every contender sees the same dead holder; only one may take the lock over."""
        lock = self.home / ".minder-memory-install.lock"
        self._legacy_home()
        lock.mkdir()
        (lock / "owner").write_text("999999 dead-run-token\n", encoding="utf-8")
        installer = self.repo / "integrations/claude-code/install.sh"
        procs = [subprocess.Popen(["bash", str(installer)], cwd=str(self.repo),  # portability-ok: invoked through bash, never by the executable bit
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                  env=self._env()) for _ in range(6)]
        outs = [(p.wait(timeout=180), p.stdout.read().decode("utf-8", "replace")) for p in procs]
        for p in procs:
            p.stdout.close()
        self.assertTrue(any(rc == 0 for rc, _ in outs), outs)
        for rc, out in outs:
            if rc != 0:
                self.assertIn("another install", out)
        self.assertFalse(lock.exists(), "the last owner releases the lock")
        self.assertEqual([p.name for p in self.home.iterdir() if ".lock" in p.name], [])
        for name in HOT:
            self.assertTrue((self.home / "minder-memory" / name).is_file(), name)
        self._ok()

    def test_a_live_holders_lock_is_never_removed_by_a_refused_run(self):
        lock = self.home / ".minder-memory-install.lock"
        lock.mkdir()
        (lock / "owner").write_text(f"{os.getpid()} live-token\n", encoding="utf-8")
        for tool in (self._run, self._uninstall):
            res = tool()
            self.assertNotEqual(res.returncode, 0, tool.__name__)
            self.assertIn("another install", res.stdout + res.stderr)
            self.assertEqual((lock / "owner").read_text(encoding="utf-8"), f"{os.getpid()} live-token\n")

    def test_uninstall_holds_the_lock_while_it_works(self):
        _write(self.home, "CLAUDE.md", "# mine\n")
        self._ok()
        tmp = Path(self._tmp.name).resolve()
        fault = fault_env(tmp, [tmp], "pause", on="CLAUDE.md")
        log = Path(fault["INSTALL_FAULT_LOG"])
        running = subprocess.Popen(["bash", str(self.repo / "integrations/claude-code/uninstall.sh")],  # portability-ok: invoked through bash, never by the executable bit
                                   cwd=str(self.repo), stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, env={**self._env(), **fault})
        try:
            deadline = time.monotonic() + 30
            while not Path(f"{log}.pid").exists() and running.poll() is None \
                    and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue(Path(f"{log}.pid").exists(), "uninstall never reached CLAUDE.md")
            res = self._run()
            self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("another install", res.stdout + res.stderr)
        finally:
            Path(f"{log}.go").touch()
            running.wait(timeout=60)
        self.assertEqual(running.returncode, 0)
        self.assertFalse((self.home / ".minder-memory-install.lock").exists())

    def test_an_orphan_stage_under_a_reused_pid_is_never_published(self):
        """A live pid proves nothing about who left a stage, and nothing in it reaches a home."""
        orphan = self.repo / f"integrations/claude-code/built.new.{os.getpid()}-1-1"
        _write(orphan, "commands/minder/mem/removed-long-ago.md", "stale\n")
        _write(orphan, "rules/minder-memory.md", "stale rule\n")
        self._ok()
        self.assertFalse((self.repo / "integrations/claude-code/built").exists())
        self.assertNotIn("stale", (self.home / "minder-memory/minder-memory.md").read_text(
            encoding="utf-8"))
        shutil.rmtree(orphan)

    def test_uninstall_with_no_harness_home_does_nothing(self):
        shutil.rmtree(self.home)
        res = self._uninstall()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(self.home.exists(), "uninstall must not create the home it is removing from")

    def test_staging_of_a_live_run_is_not_cleaned_up(self):
        live = self.repo / f"integrations/claude-code/built.new.{os.getpid()}-1-1"
        dead = self.repo / "integrations/claude-code/built.new.999999-1-1"
        live.mkdir(parents=True); dead.mkdir(parents=True)
        self._ok()
        self.assertTrue(live.is_dir(), "another live process's staging is not ours to delete")
        self.assertFalse(dead.exists())
        live.rmdir()

    def _left_to(self, other: Path) -> None:
        """A plain run leaves a machine another live clone wired, and names that clone."""
        before = _snapshot(self.home)
        res = self._run()
        self.assertEqual(res.returncode, 3, res.stdout + res.stderr)
        self.assertIn(other.name, res.stdout + res.stderr)
        self.assertEqual(_snapshot(self.home), before)

    def test_engine_links_into_another_clone_are_removed_too(self):
        """Two clones on one machine: the one told to take it over leaves nothing of the other's."""
        other = Path(self._tmp.name) / "other-clone"
        for rel in SOURCES.values():
            _write(other, rel, "other\n")
        _write(other, "integrations/claude-code/built/rules/minder-memory.md", "other\n")
        _write(other, ".engine-manifest.yml", "engine: []\n")
        _write(other, "integrations/claude-code/install.sh", "#!/bin/bash\n")
        self._legacy_home(target_root=other)
        skill = "integrations/claude-code/skills/minder-mem-alpha"
        (self.home / "skills").mkdir()
        os.symlink(_write(other, f"{skill}/SKILL.md", "other\n").parent, self.home / "skills/minder-mem-alpha")
        gone = Path(self._tmp.name) / "deleted-clone"
        os.symlink(gone / SOURCES[DOCTRINE_LINK], self.home / "rules" / "dangling-placeholder")
        (self.home / "rules" / "dangling-placeholder").rename(self.home / "rules" / "zz")
        self._left_to(other)
        self._ok("--take-over")
        for name in RETIRED:
            self.assertFalse(os.path.lexists(self.home / "rules" / name), name)
        self.assertTrue((self.home / "rules" / "zz").is_symlink(), "a name of the owner's own is theirs")

    def test_a_live_link_into_something_that_is_not_a_minder_clone_is_kept(self):
        """The same path inside an unrelated tree proves nothing; only a real clone's file is the engine's."""
        unrelated = Path(self._tmp.name) / "unrelated-product"
        target = _write(unrelated, SOURCES[DOCTRINE_LINK], "theirs\n")
        (self.home / "rules").mkdir(parents=True)
        os.symlink(target, self.home / "rules" / DOCTRINE_LINK)
        self._ok()
        self.assertTrue((self.home / "rules" / DOCTRINE_LINK).is_symlink())

    def test_global_files_moving_to_this_clone_is_announced(self):
        other = Path(self._tmp.name) / "other-clone"
        _write(other, ".engine-manifest.yml", "engine: []\n")
        _write(other, "integrations/claude-code/install.sh", "#!/bin/bash\n")
        hot = self.home / "minder-memory"
        hot.mkdir(parents=True)
        for name in HOT:
            rel = SOURCES.get(name, "integrations/claude-code/built/rules/minder-memory.md")
            os.symlink(_write(other, rel, "other\n"), hot / name)
        self._left_to(other)
        res = self._ok("--take-over")
        self.assertIn(other.name, res.stdout + res.stderr)
        for name in HOT:
            self.assertTrue((hot / name).resolve().is_relative_to(self.repo.resolve()), name)

    def test_a_run_that_changes_nothing_writes_no_backup(self):
        self._legacy_home()
        self._ok()
        backups = lambda: sorted(p.name for p in self.home.iterdir() if p.name.startswith(".minder-memory-backup-"))  # noqa: E731
        first = backups()
        self.assertEqual(len(first), 1, first)
        self._ok()
        self.assertEqual(backups(), first, "an unchanged block is not copied again")

    def test_at_most_one_backup_of_claude_md_is_kept(self):
        for stamp in ("20200101-000000", "20200102-000000", "20200103-000000"):
            _write(self.home, f".minder-memory-backup-{stamp}/CLAUDE.md.before-refresh", "old\n")
        _write(self.home, ".minder-memory-backup-20200104-000000/rules/mine.md", "a file the installer moved\n")
        self._legacy_home()
        self._ok()
        names = sorted(p.name for p in self.home.iterdir() if p.name.startswith(".minder-memory-backup-"))
        claude_only = [n for n in names if (self.home / n / "CLAUDE.md.before-refresh").exists()
                       and len(list((self.home / n).rglob("*"))) == 1]
        self.assertEqual(len(claude_only), 1, names)
        self.assertIn(".minder-memory-backup-20200104-000000", names, "a moved file is never pruned")

    def test_nothing_is_rendered_into_the_clone(self):
        before = sorted(p.name for p in (self.repo / "integrations/claude-code").iterdir())
        self._ok()
        self.assertEqual(sorted(p.name for p in (self.repo / "integrations/claude-code").iterdir()),
                         before)

    # -- uninstall --------------------------------------------------------- #

    def _uninstall(self, *, failing_block: bool = False) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(self.repo / "integrations/claude-code/uninstall.sh")],  # portability-ok: invoked through bash, never by the executable bit
                              capture_output=True, text=True, encoding="utf-8",
                              env=self._env(failing_block=failing_block))

    def test_uninstall_that_cannot_strip_the_block_keeps_what_it_imports(self):
        """Removing the files first and then failing on the block left every session importing nothing."""
        _write(self.home, "CLAUDE.md", "# mine\n")
        self._ok()
        before = (self.home / "CLAUDE.md").read_text(encoding="utf-8")
        res = self._uninstall(failing_block=True)
        self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual((self.home / "CLAUDE.md").read_text(encoding="utf-8"), before)
        self.assertEqual(len(_wired(self.home)), len(HOT))

    def test_uninstall_removes_the_directory_it_made(self):
        self._ok()
        self.assertTrue((self.home / "minder-memory").is_dir(), "precondition: install made it")
        res = self._uninstall()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(os.path.lexists(self.home / "minder-memory"))
        self.assertFalse((self.home / "CLAUDE.md").exists(), "the installer made it for its block alone")

    def test_uninstall_keeps_a_file_someone_else_put_there(self):
        self._ok()
        self.assertEqual(len(_wired(self.home)), len(HOT),
                         "precondition: install made it")
        _write(self.home, "minder-memory/mine.md", "mine\n")
        res = self._uninstall()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual([p.name for p in (self.home / "minder-memory").iterdir()], ["mine.md"])


if __name__ == "__main__":
    unittest.main()
