"""Tests for the shared engine primitives under `scripts/lib/`.

These exist because each concern here was previously re-derived at every call
site and got it wrong in the same way at several of them — LF-forcing on the
shell boundary, the `exclude:` subtraction, branch identity. A shared owner is
only an improvement if the owner is pinned.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from lib import manifest as lm  # noqa: E402
from lib import portable as lp  # noqa: E402
import retire_paths as rp  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _fake_home import fake_home_env  # noqa: E402

_REPO_ROOT = Path(__file__).resolve().parents[4]


class PortableTests(unittest.TestCase):
    def test_emit_lines_writes_lf_only(self):
        """The whole point: a `\\r` here fails every path a shell builds from it."""
        buf = io.StringIO()
        real, sys.stdout = sys.stdout, buf
        try:
            lp.emit_lines(["a/b", "c d", "кириллица"])
        finally:
            sys.stdout = real
        self.assertEqual(buf.getvalue(), "a/b\nc d\nкириллица\n")
        self.assertNotIn("\r", buf.getvalue())

    def test_emit_lines_does_not_strip_or_quote(self):
        buf = io.StringIO()
        real, sys.stdout = sys.stdout, buf
        try:
            lp.emit_lines(["  padded  "])
        finally:
            sys.stdout = real
        self.assertEqual(buf.getvalue(), "  padded  \n")

    def test_configure_stream_tolerates_a_stream_without_reconfigure(self):
        lp.configure_stream(io.StringIO())  # must not raise

    def test_write_text_utf8_stores_lf_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.sh"
            lp.write_text_utf8(p, "a\nb\n")
            self.assertEqual(p.read_bytes(), b"a\nb\n")

    def test_read_text_utf8_is_utf8_regardless_of_locale(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "x.md"
            p.write_bytes("тире — em dash\n".encode("utf-8"))
            self.assertEqual(lp.read_text_utf8(p), "тире — em dash\n")

    def test_read_text_utf8_default_covers_a_missing_file(self):
        self.assertEqual(lp.read_text_utf8(Path("/nope/nope.md"), default="!"), "!")


class ManifestTests(unittest.TestCase):
    def test_lite_matches_yaml_on_every_list_section(self):
        """Two readers exist only because the scheduler sandbox has no PyYAML.

        They must never disagree about what ships.
        """
        root = lm.repo_root()
        full = lm.load_manifest(root)
        path = root / ".engine-manifest.yml"
        for section in lm.LIST_SECTIONS:
            with self.subTest(section=section):
                self.assertEqual(
                    lm.read_section_lite(path, section),
                    [str(x) for x in (full.get(section) or [])],
                )

    # A top-level `registry:` mapping (PR1-D9) placed where an editor might put
    # it: first, between two list sections, last. Its nested lists and keys
    # deliberately look like sections and entries.
    _REGISTRY_BLOCK = (
        "registry:\n"
        "  identity: the path of one shipped, excluded or retired file or directory\n"
        "  writers:\n"
        "    - maintainer   # by hand, reviewed\n"
        "  readers:\n"
        "    - scripts/lib/manifest.py\n"
        "    - scripts/release_engine.py\n"
        "  completeness: closed\n"
        "  checked_by: check_registries\n"
        "  engine:\n"
        "    - not/a/section/entry.md\n"
    )
    _SECTIONS = {
        "engine": "engine:\n  - scripts/\n  - .gitattributes    # forces LF\n",
        "template": "template:\n  - README.template.md\n",
        "seed_skill": "seed_skill:\n  - x.template.json\n",
        "exclude": "exclude:\n  # owner space\n  - zettelkasten/_system/roles/*/\n  - platform/\n",
        "retired": "retired:\n  - scripts/old.py\n",
    }

    def test_lite_matches_yaml_with_a_registry_header_anywhere(self):
        """A6: old readers skip the header; both readers agree with it present."""
        import yaml  # noqa: PLC0415
        body = list(self._SECTIONS.values())
        layouts = {
            "first": "version: 1\n\n" + self._REGISTRY_BLOCK + "\n" + "\n".join(body),
            "middle": "version: 1\n\n" + "\n".join(body[:2]) + "\n" + self._REGISTRY_BLOCK
                      + "\n" + "\n".join(body[2:]),
            "last": "version: 1\n\n" + "\n".join(body) + "\n" + self._REGISTRY_BLOCK,
        }
        for name, text in layouts.items():
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / ".engine-manifest.yml"
                path.write_text(text, encoding="utf-8")
                full = yaml.safe_load(text)
                self.assertIsInstance(full["registry"], dict, name)
                for section in lm.LIST_SECTIONS:
                    with self.subTest(layout=name, section=section):
                        self.assertEqual(lm.read_section_lite(path, section),
                                         [str(x) for x in (full.get(section) or [])])

    def test_the_live_manifest_carries_its_registry_header(self):
        """The pin above covers the real file only once the header is in it."""
        full = lm.load_manifest(lm.repo_root())
        self.assertIsInstance(full.get("registry"), dict,
                              "`.engine-manifest.yml` declares itself a registry (PR1-D9)")

    def test_is_authoring_tree_lives_in_the_manifest_module(self):
        """Strip-seed template sources exist upstream and are renamed in a clone."""
        manifest = {"template": ["zettelkasten/_system/SOUL.template.md",
                                 "zettelkasten/_system/state/x.template.json"],
                    "seed_skill": ["zettelkasten/_system/state/x.template.json"]}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "zettelkasten/_system/state").mkdir(parents=True)
            # A released clone: the skill-seed ships verbatim, the strip-seed renamed.
            (root / "zettelkasten/_system/state/x.template.json").write_text("{}\n",
                                                                           encoding="utf-8")
            (root / "zettelkasten/_system/SOUL.md").write_text("x\n", encoding="utf-8")
            self.assertFalse(lm.is_authoring_tree(root, manifest))
            # The authoring tree holds the strip-seed source.
            (root / "zettelkasten/_system/SOUL.template.md").write_text("x\n", encoding="utf-8")
            self.assertTrue(lm.is_authoring_tree(root, manifest))

    def test_is_authoring_tree_with_nothing_to_discriminate_on_assumes_authoring(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(lm.is_authoring_tree(Path(tmp), {"template": []}))
            self.assertTrue(lm.is_authoring_tree(
                Path(tmp), {"template": ["a.template.json"], "seed_skill": ["a.template.json"]}))

    def test_this_repository_is_an_authoring_tree(self):
        root = lm.repo_root()
        self.assertTrue(lm.is_authoring_tree(root, lm.load_manifest(root)))

    def test_check_retirements_asks_the_one_home(self):
        """Moved, not copied: the gate imports the discriminator, defines none."""
        import re  # noqa: PLC0415
        source = (REPO_ROOT / "scripts" / "check_retirements.py").read_text(encoding="utf-8")
        self.assertIn("is_authoring_tree", source)
        self.assertIsNone(re.search(r"^def \w*authoring\w*\(", source, re.MULTILINE),
                          "check_retirements must not keep its own copy of the rule")

    def test_read_section_lite_rejects_a_non_list_section(self):
        with self.assertRaises(ValueError):
            lm.read_section_lite(lm.repo_root() / ".engine-manifest.yml", "version")

    def test_scan_targets_subtracts_exclude(self):
        """The bug this fixes: excluding a file had no observable effect."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "keep.py").write_text("x\n", encoding="utf-8")
            (root / "scripts" / "personal.py").write_text("x\n", encoding="utf-8")
            manifest = {"engine": ["scripts/"], "exclude": ["scripts/personal.py"]}

            names = {p.name for p in lm.scan_targets(root, manifest)}
            self.assertEqual(names, {"keep.py"})

    def test_scan_targets_skips_a_manifested_path_that_does_not_exist_yet(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {"engine": ["integrations/VERSION"]}
            self.assertEqual(lm.scan_targets(root, manifest), [])

    def test_expand_paths_can_return_every_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "d").mkdir()
            (root / "d" / "a.png").write_bytes(b"\x89PNG")
            (root / "d" / "b.md").write_text("x\n", encoding="utf-8")
            self.assertEqual(
                {p.name for p in lm.expand_paths(root, ["d/"], suffixes=None)},
                {"a.png", "b.md"},
            )
            self.assertEqual({p.name for p in lm.expand_paths(root, ["d/"])}, {"b.md"})


class GitShellLibTests(unittest.TestCase):
    """`scripts/lib/git.sh` — sourced by every scheduler script."""

    LIB = REPO_ROOT / "scripts" / "lib" / "git.sh"

    def _run(self, snippet: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "-c", f'. "{self.LIB}"; {snippet}'],
            capture_output=True, text=True, encoding="utf-8", cwd=str(REPO_ROOT),
        )

    def test_is_branch_name_rejects_every_non_branch_value(self):
        for value in ("", "DETACHED", "HEAD"):
            with self.subTest(value=value):
                self.assertNotEqual(
                    self._run(f'git_is_branch_name "{value}"').returncode, 0
                )

    def test_is_branch_name_accepts_a_real_branch(self):
        for value in ("main", "claude/admiring-shannon-ETCE3"):
            with self.subTest(value=value):
                self.assertEqual(self._run(f'git_is_branch_name "{value}"').returncode, 0)

    def test_current_branch_or_falls_back(self):
        out = self._run('cd /tmp && git_current_branch_or DETACHED')
        self.assertEqual(out.stdout.strip(), "DETACHED")
        self.assertEqual(out.returncode, 0)

    def test_syntax_is_bash_3_2_clean(self):
        """macOS ships bash 3.2 — the library must parse there."""
        self.assertEqual(
            subprocess.run(["/bin/bash", "-n", str(self.LIB)]).returncode, 0
        )


class RetirementTests(unittest.TestCase):
    """`retired:` is how a REMOVAL reaches the people running the engine.

    A sync copies what upstream has; a path upstream no longer has is never
    walked, so it stays on the clone forever. Every removal the engine ever
    made is still present on every clone that predates it — dead modules
    beside live ones, dead tests pytest still collects, a dead log that reads
    as one that stopped updating.
    """

    def test_the_manifests_retired_paths_are_all_gone_from_this_repo(self):
        """A path listed as retired and still present here means the removal
        was never finished on the authoring side — users would then be told
        to delete something the maintainer still ships.

        A path that survives because it holds files of the OWNER's is a
        different thing entirely, and it is the correct outcome: retirement
        keeps such a directory on purpose. This test ran on a user's clone —
        the update's own closing text asks them to run the suite — and told
        them their notes were an engine defect. The ownership question has one
        home; this asks it there rather than counting files.
        """
        manifest = lm.load_manifest(REPO_ROOT)
        still_here = []
        for path in (manifest.get("retired") or []):
            target = REPO_ROOT / path
            if not target.exists():
                continue
            strays, unanswerable = rp.owner_files_inside(REPO_ROOT, path)
            if strays or unanswerable:
                continue      # kept for the owner's files, by design
            still_here.append(path)
        self.assertEqual(still_here, [], "retired but still shipped")

    def test_a_retired_path_inside_owner_space_is_refused(self):
        """THE guard. `exclude:` is the manifest's own enumeration of owner
        space, and a sweep must never delete from it — an owner-produced
        artifact is retired by a migration that explains itself, if at all."""
        offending = rp.guard(
            ["zettelkasten/_records/meetings/20260101-meeting-x.md"],
            ["zettelkasten/_records/meetings/"],
        )
        self.assertEqual(offending, ["zettelkasten/_records/meetings/20260101-meeting-x.md"])

    def test_the_live_manifest_lists_nothing_inside_owner_space(self):
        """SIBLING — the guard fires on the real manifest, not just a fixture."""
        manifest = lm.load_manifest(REPO_ROOT)
        self.assertEqual(
            rp.guard(manifest.get("retired") or [], manifest.get("exclude") or []),
            [],
        )

    def test_a_star_entry_covers_subdirs_but_not_files_beside_them(self):
        """`_system/roles/*/` is owner instance dirs; `_run-frame.md` sitting
        beside them is engine. Reading the star as a plain prefix looks
        cautious and is not — it swallows the engine files into owner space,
        and the guard then refuses the whole sweep. Over-covering does not
        fail safe here, it fails shut."""
        star = "zettelkasten/_system/roles/*/"
        self.assertTrue(rp._covered_by(star, "zettelkasten/_system/roles/minder-pm/state/x.md"))
        self.assertFalse(rp._covered_by(star, "zettelkasten/_system/roles/_run-frame.md"))

    def test_retirement_removes_only_what_is_listed_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "zettelkasten/_system/scripts").mkdir(parents=True)
            dead = root / "zettelkasten/_system/scripts/dead.py"
            live = root / "zettelkasten/_system/scripts/live.py"
            dead.write_text("gone\n", encoding="utf-8")
            live.write_text("stays\n", encoding="utf-8")

            listed = ["zettelkasten/_system/scripts/dead.py"]
            self.assertEqual(rp.retire(root, listed)[0], listed)
            self.assertFalse(dead.exists())
            self.assertTrue(live.exists(), "an unlisted neighbour must survive")
            self.assertEqual(rp.retire(root, listed)[0], [], "second run is a no-op")

    def test_dry_run_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a").mkdir()
            target = root / "a/gone.py"
            target.write_text("x\n", encoding="utf-8")
            self.assertEqual(rp.retire(root, ["a/gone.py"], dry_run=True)[0], ["a/gone.py"])
            self.assertTrue(target.exists())


if __name__ == "__main__":
    unittest.main()


class RetirementOwnerFileTests(unittest.TestCase):
    """A retired engine directory must never take the owner's files with it.

    The guard used to be «is this file untracked», and the update itself
    defeats it: the closing block tells the owner `git add -A && git commit`,
    so a file of theirs is untracked on the first sync and tracked on the
    second — and on the second the directory was deleted with their file inside.
    A guard that a documented step disarms is not a guard.

    What settles it is the ENGINE's own history: a path the engine ever shipped
    is in the sync remote's log, and a path it never shipped is not, whoever has
    committed it since.
    """
    # minder-memory-rebrand: keep-legacy-tokens

    ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

    def _git(self, root, *args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, encoding="utf-8", env=self.ENV)

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        # The engine, as upstream: it ships a subsystem directory.
        self.up = tmp / "upstream"
        (self.up / "scripts" / "old_subsystem").mkdir(parents=True)
        (self.up / "scripts" / "old_subsystem" / "engine_mod.py").write_text(
            "# engine\n", encoding="utf-8")
        (self.up / "scripts" / "old_subsystem" / "engine_two.py").write_text(
            "# engine\n", encoding="utf-8")
        self._git(self.up, "init", "-q", "-b", "main")
        self._git(self.up, "add", "-A")
        self._git(self.up, "commit", "-qm", "the engine ships the subsystem")

        self.root = tmp / "clone"
        subprocess.run(["git", "clone", "-q", str(self.up), str(self.root)],
                       capture_output=True, env=self.ENV)
        self._git(self.root, "remote", "rename", "origin", "upstream")
        self._git(self.root, "fetch", "-q", "upstream", "main")

    def tearDown(self):
        self._tmp.cleanup()

    def _retire(self):
        return rp.retire(self.root, ["scripts/old_subsystem"])

    def test_an_owner_file_inside_keeps_the_directory(self):
        (self.root / "scripts/old_subsystem/my-notes.md").write_text("mine\n", encoding="utf-8")
        removed, kept = self._retire()
        self.assertEqual(removed, [])
        self.assertEqual(len(kept), 1)
        self.assertIn("scripts/old_subsystem/my-notes.md", kept[0][1])
        self.assertNotIn("scripts/old_subsystem/engine_mod.py", kept[0][1],
                         "an engine file is not reported as the owner's")
        self.assertTrue((self.root / "scripts/old_subsystem/my-notes.md").is_file())

    def test_it_still_keeps_after_the_owner_commits_as_instructed(self):
        """The defect: the update's own advice disarmed the guard."""
        (self.root / "scripts/old_subsystem/my-notes.md").write_text("mine\n", encoding="utf-8")
        self._retire()
        self._git(self.root, "add", "-A")
        self._git(self.root, "commit", "-qm", "engine update")

        removed, kept = self._retire()
        self.assertEqual(removed, [], "committing does not make the owner's file the engine's")
        self.assertIn("scripts/old_subsystem/my-notes.md", kept[0][1])
        self.assertTrue((self.root / "scripts/old_subsystem/my-notes.md").is_file())
        self.assertTrue((self.root / "scripts/old_subsystem").is_dir())

    def test_a_directory_of_only_engine_files_is_removed(self):
        removed, kept = self._retire()
        self.assertEqual(removed, ["scripts/old_subsystem"], kept)
        self.assertFalse((self.root / "scripts/old_subsystem").exists())

    def test_an_empty_directory_is_removed(self):
        for stale in (self.root / "scripts/old_subsystem").iterdir():
            stale.unlink()
        self._git(self.root, "add", "-A")
        self._git(self.root, "commit", "-qm", "emptied")
        removed, kept = self._retire()
        self.assertEqual(removed, ["scripts/old_subsystem"], kept)
        self.assertFalse((self.root / "scripts/old_subsystem").exists())

    def test_no_engine_history_keeps_and_says_why(self):
        """Silence is the dangerous answer; «I could not tell» is the safe one."""
        self._git(self.root, "remote", "remove", "upstream")
        removed, kept = self._retire()
        self.assertEqual(removed, [])
        self.assertIsNotNone(kept[0][2])
        self.assertIn("engine history", kept[0][2])


class RetirementMessageTests(unittest.TestCase):
    """What retirement SAYS when it keeps a path, read from the script's own run.

    Three answers a kept path can get, and an owner acts differently on each:
    «the engine never shipped this, so it is yours» (move it, or leave it),
    «it is a directory holding files of yours» (move them, re-run), and «I
    cannot tell, because the history I consulted is shallow» (deepen it,
    re-run). Reading the third as the first is how an engine path stays on a
    clone forever under the owner's name. Each kept message names the ref it
    consulted, so the answer can be checked by hand.
    """
    # minder-memory-rebrand: keep-legacy-tokens

    FILE = "zettelkasten/5_meta/OLD_DOC.md"
    DIR = "scripts/old_subsystem/"
    MANIFEST = ("version: 1\nengine:\n  - scripts/\nretired:\n"
                f"  - {FILE}\n  - {DIR}\n")
    # A retired document leaves only beside its recorded home; here that home stands.
    HOME = "dev/new-doc.md"
    MAP = ("# Map\n\n## Retired engine documents\n\n| retired path | home(s) |\n|---|---|\n"
           f"| {FILE} | `{HOME}` |\n")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(os.path.realpath(self._tmp.name))
        home = self.tmp / "home"
        home.mkdir()
        self.env = fake_home_env(home, {k: v for k, v in os.environ.items()
                                        if k not in ("ENGINE_SYNC_REMOTE", "ENGINE_SYNC_BRANCH",
                                                     "GIT_DIR", "GIT_WORK_TREE")})
        self.env.update({"GIT_CONFIG_NOSYSTEM": "1",
                         "GIT_TERMINAL_PROMPT": "0", "PYTHONIOENCODING": "utf-8",
                         "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                         "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})

    def tearDown(self):
        self._tmp.cleanup()

    def _git(self, root, *args, env=None):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", env=env or self.env)

    def _write(self, root, files):
        for rel, text in files.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")

    def _upstream(self, *commits):
        """The engine as upstream: each commit maps a path to its text, or to
        None to delete it. The first commit also carries the manifest, an
        above-floor VERSION and the new home of the retired document."""
        up = self.tmp / "upstream"
        up.mkdir()
        self._git(up, "init", "-q", "-b", "main")
        first = {".engine-manifest.yml": self.MANIFEST, "integrations/VERSION": "1.6.2\n",
                 "dev/map.md": self.MAP, self.HOME: "the engine's, in its new place\n"}
        for index, files in enumerate(commits):
            files = {**first, **files} if index == 0 else files
            for rel, text in files.items():
                if text is None:
                    (up / rel).unlink()
                else:
                    self._write(up, {rel: text})
            self._git(up, "add", "-A")
            self._git(up, "commit", "-qm", f"engine release {index}")
        return up

    def _clone(self, up, *, shallow=False, depth=None, remote="upstream"):
        """`shallow` is a depth-1 clone; `depth` a shallow clone of that many commits."""
        clone = self.tmp / "clone"
        depth = depth or (1 if shallow else None)
        shallow = depth is not None
        cmd = ["git", "clone", "-q"] + (["--depth", str(depth)] if depth else []) + \
            [up.as_uri(), str(clone)]
        proc = subprocess.run(cmd, capture_output=True, text=True, env=self.env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self._git(clone, "remote", "rename", "origin", remote)
        self._git(clone, "fetch", "-q", remote, "main")
        self.assertEqual(self._git(clone, "rev-parse", "--is-shallow-repository").stdout.strip(),
                         "true" if shallow else "false")
        return clone

    def _run(self, clone, env=None):
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "retire_paths.py"), "--root", str(clone)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env or self.env)
        return proc.returncode, proc.stdout + proc.stderr

    def _kept_block(self, out, path):
        """The `retire: kept <path>` line and the indented lines under it."""
        lines = out.splitlines()
        for index, line in enumerate(lines):
            if line.startswith("retire: kept ") and path.rstrip("/") in line:
                block = [line]
                for follow in lines[index + 1:]:
                    if not follow.startswith(" "):
                        break
                    block.append(follow)
                return "\n".join(block)
        self.fail(f"no `retire: kept` line for {path} in:\n{out}")

    # ---- a single file the engine never shipped ------------------------ #

    def test_a_kept_file_gets_a_file_shaped_message_naming_the_ref(self):
        up = self._upstream({"scripts/a.py": "# engine\n"})
        clone = self._clone(up)
        self._write(clone, {self.FILE: "my own notes\n"})
        self._git(clone, "add", "-A")
        self._git(clone, "commit", "-qm", "mine")
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        block = self._kept_block(out, self.FILE)
        for directory_word in ("holds", "file(s)", "recursive"):
            self.assertNotIn(directory_word, block,
                             f"a single file is not a directory sweep — the message says "
                             f"{directory_word!r}:\n{block}")
        self.assertNotIn(f"\n    {self.FILE}", block,
                         "a kept file is not listed as a stray inside itself")
        self.assertIn("upstream/main", block, f"the message names no ref it consulted:\n{block}")
        self.assertTrue((clone / self.FILE).is_file())

    def test_a_file_the_engine_did_ship_is_removed(self):
        """The sibling: the same file, present in the engine's own history."""
        up = self._upstream({self.FILE: "the engine's\n"}, {self.FILE: None})
        clone = self._clone(up)
        self._write(clone, {self.FILE: "the engine's\n"})
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        self.assertFalse((clone / self.FILE).exists(), out)
        self.assertNotIn("retire: kept", out)

    # ---- a directory holding the owner's files ------------------------- #

    def test_a_kept_directory_message_names_the_ref(self):
        up = self._upstream({f"{self.DIR}engine_mod.py": "# engine\n"})
        clone = self._clone(up)
        self._write(clone, {f"{self.DIR}my-notes.md": "mine\n"})
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        block = self._kept_block(out, self.DIR)
        self.assertIn(f"{self.DIR}my-notes.md", block)
        self.assertIn("upstream/main", block, f"the message names no ref it consulted:\n{block}")
        self.assertTrue((clone / self.DIR / "my-notes.md").is_file())

    # ---- a shallow history cannot say «never» -------------------------- #

    def _assert_cannot_tell(self, block, remote):
        self.assertIn("cannot tell", block, block)
        self.assertIn("shallow", block, block)
        self.assertIn(f"git fetch --unshallow {remote}", block, block)
        self.assertNotIn("never shipped", block,
                         f"a shallow history was read as «the engine never shipped it»:\n{block}")
        self.assertNotIn("holds", block, block)

    def test_a_shallow_history_keeps_a_file_as_cannot_tell(self):
        up = self._upstream({self.FILE: "the engine's\n"}, {self.FILE: None})
        clone = self._clone(up, shallow=True)
        self._write(clone, {self.FILE: "the engine's\n"})
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        self._assert_cannot_tell(self._kept_block(out, self.FILE), "upstream")
        self.assertTrue((clone / self.FILE).is_file(), "nothing is deleted on «cannot tell»")

    def test_after_unshallowing_as_advised_the_file_is_removed(self):
        up = self._upstream({self.FILE: "the engine's\n"}, {self.FILE: None})
        clone = self._clone(up, shallow=True)
        self._write(clone, {self.FILE: "the engine's\n"})
        self._run(clone)
        deepen = self._git(clone, "fetch", "-q", "--unshallow", "upstream")
        self.assertEqual(deepen.returncode, 0, deepen.stderr)
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        self.assertFalse((clone / self.FILE).exists(), out)

    def test_a_shallow_history_keeps_a_directory_as_cannot_tell_naming_its_remote(self):
        up = self._upstream({f"{self.DIR}engine_mod.py": "# engine\n",
                             f"{self.DIR}engine_two.py": "# engine\n"},
                            {f"{self.DIR}engine_mod.py": None, f"{self.DIR}engine_two.py": None})
        clone = self._clone(up, shallow=True, remote="engine")
        self._write(clone, {f"{self.DIR}engine_mod.py": "# engine\n",
                            f"{self.DIR}engine_two.py": "# engine\n"})
        env = {**self.env, "ENGINE_SYNC_REMOTE": "engine", "ENGINE_SYNC_BRANCH": "main"}
        code, out = self._run(clone, env=env)
        self.assertEqual(code, 0, out)
        block = self._kept_block(out, self.DIR)
        self._assert_cannot_tell(block, "engine")
        self.assertNotIn(f"{self.DIR}engine_mod.py", block,
                         "an engine file is not listed as the owner's on a shallow history")
        self.assertTrue((clone / self.DIR / "engine_mod.py").is_file())

        deepen = self._git(clone, "fetch", "-q", "--unshallow", "engine")
        self.assertEqual(deepen.returncode, 0, deepen.stderr)
        code, out = self._run(clone, env=env)
        self.assertEqual(code, 0, out)
        self.assertFalse((clone / self.DIR).exists(), out)


    # ---- a shallow history that DOES show the path is positive evidence - #
    # Shallowness only weakens «never»: a commit inside the window that touches
    # the path proves the engine shipped it, however much history is cut off.

    def test_a_file_shipped_inside_the_shallow_window_is_removed(self):
        up = self._upstream({"scripts/a.py": "# engine\n"}, {self.FILE: "the engine's\n"},
                            {self.FILE: None})
        clone = self._clone(up, depth=2)
        self._write(clone, {self.FILE: "the engine's\n"})
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        self.assertFalse((clone / self.FILE).exists(), out)
        self.assertNotIn("retire: kept", out)
        self.assertNotIn("cannot tell", out)
        self.assertEqual(self._git(clone, "rev-parse", "--is-shallow-repository").stdout.strip(),
                         "true", "the clone is still shallow; only the evidence decided")

    def test_a_directory_shipped_inside_the_shallow_window_is_removed(self):
        up = self._upstream({"scripts/a.py": "# engine\n"},
                            {f"{self.DIR}engine_mod.py": "# engine\n",
                             f"{self.DIR}engine_two.py": "# engine\n"},
                            {f"{self.DIR}engine_mod.py": None, f"{self.DIR}engine_two.py": None})
        clone = self._clone(up, depth=2)
        self._write(clone, {f"{self.DIR}engine_mod.py": "# engine\n",
                            f"{self.DIR}engine_two.py": "# engine\n"})
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        self.assertFalse((clone / self.DIR).exists(), out)
        self.assertNotIn("retire: kept", out)
        self.assertNotIn("cannot tell", out)

    def test_a_shallow_directory_with_an_owner_file_beside_shipped_ones_still_keeps_it(self):
        """The window proves the engine files are the engine's; the owner's file
        still has no answer — it is never deleted."""
        up = self._upstream({"scripts/a.py": "# engine\n"},
                            {f"{self.DIR}engine_mod.py": "# engine\n"},
                            {f"{self.DIR}engine_mod.py": None})
        clone = self._clone(up, depth=2)
        self._write(clone, {f"{self.DIR}engine_mod.py": "# engine\n",
                            f"{self.DIR}my-notes.md": "mine\n"})
        code, out = self._run(clone)
        self.assertEqual(code, 0, out)
        self.assertTrue((clone / self.DIR / "my-notes.md").is_file(), out)
        self.assertIn("retire: kept", out)


class TwoStepPathTests(unittest.TestCase):
    """The floor's instructions, and the trailers around them."""
    # minder-memory-rebrand: keep-legacy-tokens

    def test_the_doc_quotes_the_block_the_refusal_prints(self):
        """Two copies of a journey's commands drift, and the user follows one.

        The published doc had a third step without `--self-heal`, so a clone that
        followed it ran the 0.69.0 script it had just committed and finished with
        that release's closing text — no self-check, no commit line, four hundred
        paths left uncommitted with nothing saying so.
        """
        import sys as _sys
        _sys.path.insert(0, str(_REPO_ROOT / "scripts"))
        from lib import version_floor  # noqa: PLC0415

        doc = (_REPO_ROOT / "docs/upstream-sync.md").read_text(encoding="utf-8")
        printed = list(version_floor.TWO_STEP_COMMANDS)
        start = doc.index("## The version floor")
        fenced = doc[doc.index("```bash", start) + len("```bash"):]
        fenced = fenced[:fenced.index("```")].strip().splitlines()
        self.assertEqual([line.rstrip() for line in fenced], printed,
                         "the doc block and the printed block must be the same block")
        self.assertIn("--self-heal", printed[-1],
                      "the last step runs the machinery of the release it syncs FROM")
        self.assertIn(printed[0], version_floor.two_step_message("0.65.0"))

    def test_the_two_refusals_have_different_exit_codes(self):
        """The codes themselves. What the SYNC does with them is executed in
        `test_sync_engine.py` — asserting that a branch exists in the file text
        is the «a step nothing detects» class, and it passed happily while the
        branch was unreachable dead code."""
        self.assertNotEqual(rp.EXIT_GUARD_REFUSED, rp.EXIT_FLOOR_REFUSED)
        self.assertEqual(rp.EXIT_GUARD_REFUSED, 2)
        self.assertEqual(rp.EXIT_FLOOR_REFUSED, 3)

    def test_every_shipped_mention_of_the_floor_branch_is_the_real_one(self):
        """A branch name hand-written in five places is five chances to be wrong.

        Only the doc block was pinned; the skill, the migrations README and the
        changelog each carried their own copy, and a user following any of
        them would `git fetch` a branch that does not exist.
        """
        import re as _re
        import sys as _sys
        _sys.path.insert(0, str(_REPO_ROOT / "scripts"))
        from lib.version_floor import FLOOR_BRANCH  # noqa: PLC0415
        from lib.manifest import read_section_lite  # noqa: PLC0415

        pattern = _re.compile(r"release/\d+\.\d+\.\d+")
        seen = 0
        for entry in read_section_lite(_REPO_ROOT / ".engine-manifest.yml", "engine"):
            target = _REPO_ROOT / entry.rstrip("/")
            files = ([f for f in target.rglob("*") if f.is_file()] if target.is_dir()
                     else ([target] if target.is_file() else []))
            for f in files:
                if "__pycache__" in f.parts or f.suffix not in (".md", ".py", ".sh", ""):
                    continue
                try:
                    text = f.read_bytes().decode("utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
                for hit in pattern.finditer(text):
                    seen += 1
                    self.assertEqual(hit.group(0), FLOOR_BRANCH,
                                     f"{f.relative_to(_REPO_ROOT)} names a floor branch "
                                     f"that is not {FLOOR_BRANCH}")
        self.assertGreater(seen, 1, "the sweep found nothing — it has stopped working")


class SeededLogTests(unittest.TestCase):
    """Every append-only log the engine writes must exist on a fresh clone.

    `/minder:mem:agent-lens` Step 6 appends to `log_agent_lens.md`, and nothing
    seeded it: three of the four logs had a `template:` row and the fourth did
    not. On a fresh clone the first lens run met a file that was not there.

    The list is not restated here. `write-territory.md → Files` already enumerates
    the logs and their writers — that is the table an author updates when they
    add one — so this reads it and asks the manifest whether each is seeded.
    The next missing template fails here, not on a user's first run.
    """

    def test_every_log_the_table_of_files_names_is_seeded(self):
        import re as _re
        files = (_REPO_ROOT / "zettelkasten/_system/docs/write-territory.md").read_text(
            encoding="utf-8")
        logs = sorted(set(_re.findall(r"`_system/(state/log_[a-z_]+\.md)`", files)))
        self.assertGreaterEqual(len(logs), 4, "the table of files has moved — this detector is blind")

        manifest = lm.load_manifest(_REPO_ROOT)
        seeded = {str(entry) for entry in (manifest.get("template") or [])}
        missing = [
            log for log in logs
            if f"zettelkasten/_system/{log}".replace(".md", ".template.md") not in seeded
        ]
        self.assertEqual(missing, [], "append-only logs with no template to seed them")
