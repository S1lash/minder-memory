"""The post-update self-check — `scripts/check_update.py`.

The check exists because what an update gets wrong is an ABSENCE, and an
absence is invisible: every file still reads correctly, and the migration that
produced it is recorded `applied` and never runs again. So the check itself has
to be tested the way it will be used — on a whole fixture clone and a whole
fixture harness home, one defect at a time — because a check that silently
stops noticing is worse than no check, for exactly the same reason.

Safety contract: `CLAUDE_HOME` always points at a temp directory, every
repository lives inside a `TemporaryDirectory`, and there is no network.
"""
# minder-memory-rebrand: keep-legacy-tokens — the defects this suite injects are the OLD spelling on purpose.

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from ._install_fixture import clean_env

_THIS = Path(__file__).resolve()
_REPO_ROOT = _THIS.parents[4]
CHECK = _REPO_ROOT / "scripts" / "check_update.py"

HOT_FILES = ("minder-memory.md", "constitution-capture.md", "communication-baseline.md",
             "advisory-baseline.md", "constitution-core.md")

SKILL_NAMES = (
    "bootstrap", "process", "maintain", "lint", "agent-lens", "agent-lens-add",
    "capture-candidate", "content", "check-decision", "regen-constitution",
    "resolve-clarifications", "save", "sync-data", "source-add", "update",
    "roles", "role-add", "role-edit", "role-list", "role-ask", "person-add",
)
SKILLS_SOURCE = "integrations/skills"

_GIT_IDENTITY = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", env={**os.environ, **_GIT_IDENTITY})


def parent_ref(sha: str) -> str:
    """`<sha>^` — spelled out so the caret cannot be eaten by a shell."""
    return sha + "^"


def _write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    return p


class CheckUpdateTests(unittest.TestCase):
    """A clone that came through an update and the home its own installer wired.

    Built and wired once for the class, then put back from a copy at the same path:
    the links in the home are absolute.
    """

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        ground = Path(cls._tmp.name).resolve()
        cls._kept, cls._place = ground / "kept", ground / "place"
        built = cls()
        built._stand()
        built._build_clone()
        built._build_home()
        shutil.move(str(cls._place), str(cls._kept))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _stand(self):
        self.tmp = self._place
        self.clone = self.tmp / "clone"
        self.user = self.tmp / "user"
        self.home = self.user / ".claude"

    def setUp(self):
        self._stand()
        shutil.copytree(self._kept, self._place, symlinks=True)

    def tearDown(self):
        shutil.rmtree(self._place)

    # -- fixtures ---------------------------------------------------------- #

    OWN_NAME_LINE = "My base lives in ~/projects/minder-ztn-ivanov/zettelkasten.\n"
    PROSE = ("\u0421\u0434\u0435\u043b\u0430\u043b \u043a\u043e\u043f\u0438\u044e "
             "\u0432 {tail}\u0438\u0432\u0430\u043d\u043e\u0432 "
             "\u0440\u044f\u0434\u043e\u043c \u0441 \u043f\u0440\u043e\u0435\u043a\u0442\u043e\u043c.\n")
    SOUL_BEFORE = (OWN_NAME_LINE
                   + "\nSome prose in between.\n\n"
                   + "Backups go to ~/backups/minder-ztn-"
                     "\u0438\u0432\u0430\u043d\u043e\u0432/daily.\n")
    NOTE_REL_BEFORE = "zettelkasten/1_projects/ztn-as-second-brain.md"
    NOTE_REL_AFTER = "zettelkasten/1_projects/minder-memory-as-second-brain.md"
    # An ORDINARY renamed note: a product rename rewrites the title, the slug in
    # the frontmatter, every command line and every path. What survives is the
    # owner's own prose — which is why git's similarity detection does not pair
    # the two sides, and why the predecessor has to be resolved exactly.
    NOTE_BODY = (
        "---\nid: ztn-as-second-brain\ntags:\n  - topic/ztn\n---\n"
        "# ZTN as a second brain\n\n"
        "Run /ztn:process every evening.\n"
        "Then /ztn:maintain, and /ztn:lint before bed.\n"
        "The base is ~/projects/minder-ztn-ivanov/zettelkasten.\n"
        "Backups live in ~/backups/minder-ztn-ivanov.\n"
    )
    NOTE_BODY_AFTER = (
        "---\nid: minder-memory-as-second-brain\ntags:\n  - topic/minder-memory\n---\n"
        "# Minder Memory as a second brain\n\n"
        "Run /minder:mem:process every evening.\n"
        "Then /minder:mem:maintain, and /minder:mem:lint before bed.\n"
        "The base is ~/projects/minder-memory-ivanov/zettelkasten.\n"
        "Backups live in ~/backups/minder-memory-ivanov.\n"
    )
    # The engine's OWN backup directory, renamed with the product. An engine
    # file cannot hold an owner's folder name, and reading it as one is what
    # made the damage probe fail on every clone.
    INSTALLER = (_REPO_ROOT / "integrations/claude-code/install.sh").read_text(encoding="utf-8")
    INSTALLER_BEFORE = INSTALLER + '\n# BACKUP="$CLAUDE_HOME/.minder-ztn-backup-$(date +%Y%m%d)"\n'
    INSTALLER_AFTER = INSTALLER + '\n# BACKUP="$CLAUDE_HOME/.minder-memory-backup-$(date +%Y%m%d)"\n'
    SECRETS_REL = "zettelkasten/_system/state/secrets.enc.json"

    def _rebuild_clone(self, before_rename: dict[str, str]) -> None:
        """The same clone, with `before_rename` files present when the rename ran."""
        shutil.rmtree(self.clone)
        self._build_clone(before_rename)

    def _build_clone(self, before_rename: dict[str, str] | None = None) -> None:
        """Two commits, because the damage probe needs a BEFORE to read.

        The first is the clone as it stood before the rename migration ran; the
        second is the update that recorded 032 in the ledger. The owner's own
        folder name survives both — untouched, which is the correct outcome and
        this fixture's baseline — while the engine's own name moved with the
        product, which must not read as damage.
        """
        _write(self.clone, "integrations/VERSION", "1.0.4\n")
        # Every engine clone carries the manifest; this one declares no
        # spec-bearing registry, so the `registry-spec` probe has nothing to lag.
        _write(self.clone, ".engine-manifest.yml",
               "version: 1\n\nengine:\n\ntemplate:\n\nexclude:\n\nretired:\n")
        _write(self.clone, "zettelkasten/minder-memory.md",
               "# Minder Memory\n\nMy own dashboard line.\n")
        _write(self.clone, "zettelkasten/_sources/inbox/.gitkeep", "")
        _write(self.clone, "zettelkasten/_records/observations/note.md",
               "An ordinary note about Minder Memory.\n")
        _write(self.clone, "zettelkasten/_system/SOUL.md", self.SOUL_BEFORE)
        _write(self.clone, "zettelkasten/_system/roles/digest/role.md",
               "---\nid: digest\n---\n\n"
               "Read from ~/projects/minder-ztn-"
               "\u0438\u0432\u0430\u043d\u043e\u0432/inbox each morning.\n")
        # A sentence with the name in bare prose — no path, no key, no quotes —
        # which is how people actually write about a folder of theirs.
        _write(self.clone, "zettelkasten/_records/observations/prose.md",
               self.PROSE.format(tail="minder-ztn-"))
        # Every shape 1.0.0 could damage, in the state that precedes it.
        _write(self.clone, "zettelkasten/_records/observations/own-shapes.md",
               "---\nid: own-shapes\n---\n"
               "Backup in ~/minder-ztn_\u0438\u0432\u0430\u043d\u043e\u0432.\n"
               "Scripts in ~/scripts/ztn-process-"
               "\u0438\u0432\u0430\u043d\u043e\u0432/run.sh.\n")
        _write(self.clone, self.NOTE_REL_BEFORE, self.NOTE_BODY)
        for rel, text in (before_rename or {}).items():
            _write(self.clone, rel, text)
        # A note whose own file name is the OWNER's: today's map leaves it
        # alone, so a predecessor cannot be found by inverting the map, and
        # only similarity can pair the two sides.
        _write(self.clone,
               "zettelkasten/1_projects/minder-ztn-"
               "\u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0430.md",
               "# Setup\n\n" + "A paragraph of ordinary prose.\n" * 20
               + "Checked out at ~/projects/minder-ztn-"
               "\u0438\u0432\u0430\u043d\u043e\u0432.\n"
               + "Mirrored to deploy@box:/srv/minder-ztn-"
               "\u0438\u0432\u0430\u043d\u043e\u0432.\n")
        # A key is the OWNER's name for a service. It carries the former token
        # on purpose and the store is never rewritten.
        _write(self.clone, self.SECRETS_REL,
               '{"ZTN_TELEGRAM_TOKEN":"' + "x" * 64 + '"}\n')
        _write(self.clone, "integrations/claude-code/install.sh", self.INSTALLER_BEFORE)
        # The skills this clone ships: the set the skill probe expects to find
        # linked in the harness home (PR1-D4 `skill-set-source`).
        for name in SKILL_NAMES:
            _write(self.clone, f"{SKILLS_SOURCE}/minder-mem-{name}/SKILL.md",
                   f"---\nname: minder-mem-{name}\n---\n")
        # What the installer needs to wire this clone for real. The engine's own scripts are
        # here to be run, not to be scanned as text of the owner's.
        for name in HOT_FILES[1:4]:
            _write(self.clone, f"zettelkasten/_system/docs/{name}", "x\n")
        _write(self.clone, "zettelkasten/_system/views/constitution-core.md", "x\n")
        _write(self.clone, "integrations/claude-code/rules/minder-memory.md", "x\n")
        _write(self.clone, ".claude/agents/minder-mem-role.md", "x\n")
        shutil.copytree(_REPO_ROOT / "scripts", self.clone / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__", "scheduler", "migrations"))
        _git(self.clone, "init", "-q", "-b", "main")
        _write(self.clone, ".git/info/exclude", "/scripts/\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "the clone before the rename migration ran")

        # What the rename migration did: the engine's own name moved, the
        # owner's did not, and one note's FILE NAME moved with the product.
        _write(self.clone, "integrations/claude-code/install.sh", self.INSTALLER_AFTER)
        _git(self.clone, "mv", self.NOTE_REL_BEFORE, self.NOTE_REL_AFTER)
        _write(self.clone, self.NOTE_REL_AFTER,
               self.NOTE_BODY_AFTER.replace("minder-memory-ivanov", "minder-ztn-ivanov"))
        ledger = "".join(
            json.dumps({"name": name, "kind": kind, "rc": 0, "outcome": "applied",
                        "ts": "2026-01-01T00:00:00Z", "note": ""}, sort_keys=True) + "\n"
            for name, kind in (("031-minder-memory-harness-wiring.sh", "structural"),
                               ("032-minder-memory-owner-surfaces.sh", "heal"))
        )
        _write(self.clone, ".engine-migrations.jsonl", ledger)
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "a clone that came through the update")

    def _build_home(self) -> None:
        _write(self.home, "CLAUDE.md", "# My harness\n")
        res = subprocess.run(["bash", str(self.clone / "integrations/claude-code/install.sh")],  # portability-ok: invoked through bash, never by the executable bit
                             capture_output=True, text=True, encoding="utf-8", env=self._env())
        if res.returncode != 0:
            raise AssertionError(res.stdout + res.stderr)

    def _env(self) -> dict[str, str]:
        return clean_env(self.user)

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["python3", str(CHECK), "--repo-root", str(self.clone), *args],
            capture_output=True, text=True, encoding="utf-8", env=self._env(),
        )

    def _failed(self, res: subprocess.CompletedProcess) -> set[str]:
        payload = json.loads(res.stdout)
        return {p["probe"] for p in payload["probes"] if p["status"] == "fail"}

    # -- the healthy case --------------------------------------------------- #

    def test_a_clone_that_came_through_the_update_passes(self):
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        statuses = {p["probe"]: p["status"] for p in payload["probes"]}
        self.assertEqual([p for p, s in statuses.items() if s == "fail"], [])
        # The probes that CAN be answered from this fixture must actually be
        # answered — a suite where everything skips proves nothing.
        for probe in ("managed-block", "harness-paths", "skill-count",
                      "legacy-harness-entries", "rules-dir-clean", "dashboard", "migration-ledger",
                      "conflict-markers", "clone-residue", "sources-untouched"):
            self.assertEqual(statuses[probe], "ok", f"{probe}: {statuses[probe]}")

    def test_a_recording_that_has_just_arrived_is_no_change_of_the_update(self):
        _write(self.clone, "zettelkasten/_sources/inbox/plaud/today/transcript.md", "words\n")
        res = self._run("--json")
        self.assertNotIn("sources-untouched", self._failed(res))

    def test_a_committed_source_that_changed_still_fails(self):
        rel = "zettelkasten/_sources/inbox/plaud/today/transcript.md"
        _write(self.clone, rel, "words\n")
        _git(self.clone, "add", rel)
        _git(self.clone, "commit", "-qm", "a recording")
        _write(self.clone, rel, "other words\n")
        self.assertIn("sources-untouched", self._failed(self._run("--json")))
        (self.clone / rel).unlink()
        self.assertIn("sources-untouched", self._failed(self._run("--json")))

    # -- review-fix round I (opus 14): the reserved role id ------------------ #

    def test_a_role_under_the_reserved_id_warns_with_the_rename_remedy(self):
        """`unattributed` is the tick telemetry's sentinel. An existing role of
        that name keeps running (no regression), and the check says so with the
        remedy — a warning, never a failure."""
        _write(self.clone, "zettelkasten/_system/roles/unattributed/role.md",
               "---\nid: unattributed\nname: Unattributed\ncadence: daily\n---\n\nBody.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "an owner role under the reserved id")
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), set())
        probes = json.loads(res.stdout)["probes"]
        warned = [p for p in probes if p["status"] == "warn" and "unattributed" in p["evidence"]]
        self.assertEqual(len(warned), 1, probes)
        self.assertIn("rename", warned[0]["evidence"].lower(), warned[0])

    def test_no_reserved_id_warning_without_such_a_role(self):
        """SIBLING: the fixture's ordinary role draws no reserved-id warning."""
        res = self._run("--json")
        probes = json.loads(res.stdout)["probes"]
        self.assertFalse([p for p in probes if "unattributed" in p["evidence"]], probes)

    def _upstream(self, version: str) -> Path:
        bare = self.tmp / "upstream.git"
        work = self.tmp / "upstream-work"
        if not bare.exists():
            _git(self.tmp, "init", "-q", "--bare", "-b", "main", str(bare))
            _git(self.tmp, "clone", "-q", str(bare), str(work))
        _write(work, "integrations/VERSION", version + "\n")
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", f"engine {version}")
        _git(work, "push", "-q", "origin", "HEAD:main")
        return bare

    def _version_probe(self) -> dict:
        res = self._run("--json")
        return next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "version")

    def test_a_stale_upstream_ref_is_refreshed_before_comparing(self):
        """The ref is whatever the last fetch left; the check asks the remote itself."""
        bare = self._upstream("1.0.3")
        _git(self.clone, "remote", "add", "upstream", str(bare))
        _git(self.clone, "fetch", "-q", "upstream")
        self._upstream("1.0.4")
        probe = self._version_probe()
        self.assertEqual(probe["status"], "ok", probe["evidence"])

    def test_a_custom_fetch_mapping_cannot_leave_the_comparison_stale(self):
        """The comparison reads what this fetch brought, not a ref the mapping never updates."""
        bare = self._upstream("1.0.3")
        _git(self.clone, "remote", "add", "upstream", str(bare))
        _git(self.clone, "fetch", "-q", "upstream")
        _git(self.clone, "config", "remote.upstream.fetch", "+refs/heads/nothing:refs/remotes/upstream/nothing")
        self._upstream("1.0.5")
        probe = self._version_probe()
        self.assertEqual(probe["status"], "fail", probe["evidence"])
        self.assertIn("1.0.5", probe["evidence"])

    def test_a_concurrent_fetch_cannot_change_what_is_compared(self):
        """Anything else fetching between the probe's fetch and its read rewrites FETCH_HEAD."""
        import sys  # noqa: PLC0415
        sys.path.insert(0, str(CHECK.parent))
        import check_update  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415
        decoy = self.tmp / "decoy.git"
        _git(self.tmp, "init", "-q", "--bare", "-b", "main", str(decoy))
        _git(self.clone, "push", "-q", str(decoy), "HEAD:main")       # carries the clone's 1.0.4
        _git(self.clone, "remote", "add", "upstream", str(self._upstream("1.0.5")))
        real = check_update._git

        def racing(repo, *args):
            if args and args[0] == "show":
                real(repo, "fetch", "-q", str(decoy), "main")      # someone else fetches now
            return real(repo, *args)
        with mock.patch.object(check_update, "_git", side_effect=racing):
            probe = check_update.probe_version(self.clone, "upstream", "main")
        self.assertEqual(probe["status"], check_update.FAIL, probe)
        self.assertIn("1.0.5", probe["evidence"])
        leftovers = real(self.clone, "for-each-ref", "refs/minder-check/").stdout.strip()
        self.assertEqual(leftovers, "", "the probe's own ref is removed")

    def test_a_clone_behind_upstream_fails(self):
        _git(self.clone, "remote", "add", "upstream", str(self._upstream("1.1.0")))
        probe = self._version_probe()
        self.assertEqual(probe["status"], "fail", probe["evidence"])
        self.assertIn("behind", probe["evidence"])

    def test_a_clone_ahead_of_upstream_is_not_a_failed_update(self):
        """The authoring clone carries the next version before it is released."""
        _git(self.clone, "remote", "add", "upstream", str(self._upstream("1.0.2")))
        probe = self._version_probe()
        self.assertEqual(probe["status"], "ok", probe["evidence"])
        self.assertIn("ahead", probe["evidence"])

    def test_an_unreachable_upstream_is_a_skip_even_when_the_old_ref_matches(self):
        """A ref nobody refreshed proves nothing about what upstream ships now."""
        bare = self._upstream("1.0.4")
        _git(self.clone, "remote", "add", "upstream", str(bare))
        _git(self.clone, "fetch", "-q", "upstream")
        shutil.rmtree(bare)
        probe = self._version_probe()
        self.assertEqual(probe["status"], "skip", probe["evidence"])
        self.assertIn("could not reach", probe["evidence"])

    def test_a_fetch_that_times_out_is_a_skip_not_a_crash(self):
        import sys  # noqa: PLC0415
        sys.path.insert(0, str(CHECK.parent))
        import check_update  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415
        real = subprocess.run

        def slow(cmd, *a, **k):
            if "fetch" in cmd:
                raise subprocess.TimeoutExpired(cmd, 60)
            return real(cmd, *a, **k)
        with mock.patch.object(check_update.subprocess, "run", side_effect=slow):
            probe = check_update.probe_version(self.clone, "upstream", "main")
        self.assertEqual(probe["status"], check_update.SKIP, probe)

    def test_a_shallow_history_cannot_excuse_a_line(self):
        """Lines that cannot be dated are counted, and the check says why."""
        self._rebuild_clone({"zettelkasten/_records/observations/note.md": "I run /ztn:process.\n"})
        shallow = self.tmp / "shallow"
        _git(self.tmp, "clone", "-q", "--depth", "1", "file://" + str(self.clone), str(shallow))
        res = subprocess.run(["python3", str(CHECK), "--repo-root", str(shallow), "--json"],
                             capture_output=True, text=True, encoding="utf-8",
                             env=self._env())
        residue = next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "clone-residue")
        self.assertEqual(residue["status"], "fail", residue["evidence"])
        self.assertIn("note.md", residue["evidence"])
        self.assertIn("shallow", residue["evidence"])

    def test_a_probe_that_cannot_be_asked_says_so_rather_than_passing(self):
        """No remote is fetched in the fixture, so the version probe skips."""
        res = self._run("--json")
        payload = json.loads(res.stdout)
        version = next(p for p in payload["probes"] if p["probe"] == "version")
        self.assertEqual(version["status"], "skip")
        self.assertIn("cannot compare", version["evidence"])

    # -- one defect at a time ---------------------------------------------- #

    def test_a_plain_leftover_under_the_harness_home_fails(self):
        _write(self.home, "skills/ztn-process/SKILL.md", "a stub of the old wiring\n")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"legacy-harness-entries"})
        self.assertIn("ztn-process", res.stdout)

    def test_a_link_of_ours_left_in_rules_fails(self):
        """`rules/` is auto-loaded: a link left there loads beside the block, in every session."""
        doctrine = _write(self.clone, "zettelkasten/_system/docs/ENGINE_DOCTRINE.md", "x\n")
        (self.home / "rules").mkdir(parents=True, exist_ok=True)
        os.symlink(doctrine, self.home / "rules" / "minder-memory-engine-doctrine.md")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"rules-dir-clean"})
        self.assertIn("minder-memory-engine-doctrine.md", res.stdout)

    def test_what_is_not_ours_in_rules_passes(self):
        _write(self.home, "rules/mine.md", "mine\n")
        _write(self.home, "rules/constitution-core.md", "my own, under a name the engine once used\n")
        elsewhere = self.home.parent / "elsewhere.md"
        elsewhere.write_text("x\n", encoding="utf-8")
        os.symlink(elsewhere, self.home / "rules" / "other.md")
        playbook = _write(self.clone, "zettelkasten/_system/long-form-playbook.md", "x\n")
        os.symlink(playbook, self.home / "rules" / "my-playbook.md")
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        probe = next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "rules-dir-clean")
        self.assertIn("my-playbook.md", probe["evidence"])

    def test_an_engine_link_into_another_clone_fails_until_this_installer_removes_it(self):
        """Any clone's installer removes the engine's retired links, wherever they point."""
        other = self.home.parent / "other-clone"
        doctrine = _write(other, "zettelkasten/_system/docs/ENGINE_DOCTRINE.md", "x\n")
        _write(other, ".engine-manifest.yml", "engine: []\n")
        _write(other, "integrations/claude-code/install.sh", "#!/bin/bash\n")
        (self.home / "rules").mkdir(parents=True, exist_ok=True)
        os.symlink(doctrine, self.home / "rules" / "minder-memory-engine-doctrine.md")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"rules-dir-clean"})
        self.assertIn("other-clone", res.stdout)
        self.assertIn("install.sh", res.stdout)

    def test_a_dangling_engine_link_of_a_moved_clone_fails_until_removed(self):
        """It loads nothing, but the installer removes it — so the check asks for that run."""
        (self.home / "rules").mkdir(parents=True, exist_ok=True)
        gone = self.home.parent / "moved-away/zettelkasten/_system/docs/ENGINE_DOCTRINE.md"
        os.symlink(gone, self.home / "rules" / "minder-memory-engine-doctrine.md")
        res = self._run("--json")
        self.assertEqual(self._failed(res), {"rules-dir-clean"})
        self.assertIn("minder-memory-engine-doctrine.md", res.stdout)

    def test_a_block_that_imports_nothing_fails(self):
        """Every file present and nothing loading it is the quietest way to lose all five."""
        md = self.home / "CLAUDE.md"
        md.write_text("".join(ln for ln in md.read_text(encoding="utf-8").splitlines(True)
                              if "@~/.claude/minder-memory/" not in ln), encoding="utf-8")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"managed-block"})

    def test_an_owners_file_under_a_retired_name_is_named_not_failed(self):
        _write(self.home, "rules/constitution-capture.md", "my edited copy\n")
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        probe = next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "rules-dir-clean")
        self.assertIn("constitution-capture.md", probe["evidence"])
        self.assertIn("minder-memory/constitution-capture.md", probe["evidence"])

    def test_a_relative_link_into_this_clone_is_ours(self):
        doctrine = _write(self.clone, "zettelkasten/_system/docs/ENGINE_DOCTRINE.md", "x\n")
        rules = self.home / "rules"
        rules.mkdir(parents=True, exist_ok=True)
        os.symlink(os.path.relpath(doctrine, rules), rules / "minder-memory-engine-doctrine.md")
        res = self._run("--json")
        self.assertEqual(self._failed(res), {"rules-dir-clean"})
        self.assertIn("this clone", res.stdout)

    def test_a_hand_added_import_of_a_retired_link_outside_the_block_fails(self):
        """Older setup docs told users to add these lines by hand; after 036 they import nothing."""
        md = self.home / "CLAUDE.md"
        md.write_text(md.read_text(encoding="utf-8")
                      + "\n## Constitution Capture — Global Hook\n- @~/.claude/rules/constitution-capture.md\n",
                      encoding="utf-8")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"rules-dir-clean"})
        self.assertIn("delete", res.stdout)
        self.assertIn("constitution-capture.md", res.stdout)

    def test_an_import_of_the_owners_own_rule_is_not_ours(self):
        md = self.home / "CLAUDE.md"
        md.write_text(md.read_text(encoding="utf-8") + "\n- @~/.claude/rules/my-own.md\n", encoding="utf-8")
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_a_block_still_importing_from_rules_fails(self):
        md = self.home / "CLAUDE.md"
        md.write_text(md.read_text(encoding="utf-8").replace(
            "- @~/.claude/minder-memory/minder-memory.md\n",
            "- @~/.claude/minder-memory/minder-memory.md\n- @~/.claude/rules/minder-memory.md\n"),
            encoding="utf-8")
        _write(self.home, "rules/minder-memory.md", "x\n")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"rules-dir-clean", "managed-block"},
                         "the block is not the one the installer writes either")

    def test_the_doctrine_is_not_required_in_the_harness_home(self):
        payload = json.loads(self._run("--json").stdout)
        paths = next(p for p in payload["probes"] if p["probe"] == "harness-paths")
        self.assertEqual(paths["status"], "ok")
        self.assertFalse((self.home / "rules").exists())

    def test_a_former_managed_block_marker_fails(self):
        _write(self.home, "CLAUDE.md",
               "# My harness\n"
               "<!-- MINDER-ZTN BEGIN — managed by install.sh, do not edit by hand -->\n"
               "@~/.claude/rules/minder-memory.md\n"
               "<!-- MINDER-ZTN END -->\n")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"managed-block"})

    def test_a_conflict_marker_in_a_tracked_note_fails(self):
        _write(self.clone, "zettelkasten/_records/observations/note.md",
               "<<<<<<< HEAD\nmine\n=======\ntheirs\n>>>>>>> upstream/main\n")
        _git(self.clone, "commit", "-qam", "a merge nobody finished")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"conflict-markers"})

    def test_a_missing_skill_link_fails_on_the_count(self):
        (self.home / "skills" / "minder-mem-lint").unlink()
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"skill-count"})

    # -- the skill set is derived from what the clone ships (PR1-D4) -------- #

    def _skill_probe(self, res: subprocess.CompletedProcess) -> dict:
        return next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "skill-count")

    def test_a_skill_the_clone_ships_beyond_the_old_twenty_is_expected(self):
        """A twenty-first shipped skill, linked: no constant may call that a defect."""
        _write(self.clone, f"{SKILLS_SOURCE}/minder-mem-planted/SKILL.md", "x\n")
        os.symlink(self.clone / SKILLS_SOURCE / "minder-mem-planted",
                   self.home / "skills/minder-mem-planted")
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self._skill_probe(res)["status"], "ok")

    def test_a_skill_the_clone_no_longer_ships_is_not_expected(self):
        shutil.rmtree(self.clone / SKILLS_SOURCE / "minder-mem-lint")
        (self.home / "skills" / "minder-mem-lint").unlink()
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self._skill_probe(res)["status"], "ok")

    def test_the_same_count_with_a_different_set_fails_and_names_both(self):
        """Sets, not counts: one missing and one foreign link still add up to twenty."""
        (self.home / "skills" / "minder-mem-lint").unlink()
        _write(self.home, "skills/minder-mem-other/SKILL.md", "x\n")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"skill-count"})
        evidence = self._skill_probe(res)["evidence"]
        self.assertIn("minder-mem-lint", evidence)
        self.assertIn("minder-mem-other", evidence)

    def test_a_linked_skill_the_clone_does_not_ship_fails_and_is_named(self):
        _write(self.home, "skills/minder-mem-stale/SKILL.md", "x\n")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"skill-count"})
        self.assertIn("minder-mem-stale", self._skill_probe(res)["evidence"])

    def test_a_missing_link_is_named(self):
        (self.home / "skills" / "minder-mem-lint").unlink()
        res = self._run("--json")
        self.assertEqual(self._failed(res), {"skill-count"})
        self.assertIn("minder-mem-lint", self._skill_probe(res)["evidence"])

    def test_a_clone_with_no_skill_source_fails_with_the_remedy(self):
        """G4 resolution 7: not a crash, not a skip — a fail that says to run the update."""
        shutil.rmtree(self.clone / SKILLS_SOURCE)
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        probe = self._skill_probe(res)
        self.assertEqual(probe["status"], "fail")
        self.assertIn(SKILLS_SOURCE, probe["evidence"])
        self.assertIn("update", probe["evidence"].lower())

    def test_a_skill_of_the_owners_own_is_not_counted(self):
        """SIBLING: only `minder-mem-*` entries are the engine's to compare."""
        _write(self.home, "skills/my-own-skill/SKILL.md", "mine\n")
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self._skill_probe(res)["status"], "ok")

    def test_a_file_the_rename_missed_fails_the_residue_probe(self):
        """Present when the rename ran and still carrying the former name: the rename missed it."""
        self._rebuild_clone({"zettelkasten/_records/observations/note.md":
                             "I still run /ztn:process every night.\n"})
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(self._failed(res), {"clone-residue"})
        self.assertIn("note.md", res.stdout)

    # -- PR2-D9: both decision logs are history, at either path ------------- #

    def _residue(self) -> dict:
        res = self._run("--json")
        return next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "clone-residue")

    def test_residue_decision_logs_at_both_paths_are_not_residue(self):
        """The log carries the former name by design (ADR-029 records the
        rename). A clone may hold the new path, the old one (an "[m] migrations
        only" run or a kept-local copy), or both — none of them is residue."""
        body = "### ADR-027: Skill namespace `ztn:*`\n\nAll Minder ZTN skills: /ztn:process.\n"
        self._rebuild_clone({"dev/decisions.md": body,
                             "zettelkasten/5_meta/DECISION_LOG.md": body})
        residue = self._residue()
        self.assertEqual(residue["status"], "ok", residue["evidence"])

    def test_residue_in_another_canon_file_is_still_reported(self):
        """SIBLING: the exclusion is the log's path, not `dev/` as a whole."""
        self._rebuild_clone({"dev/decisions.md": "ADR ZTN\n",
                             "dev/scripts.md": "Run /ztn:process before a release.\n"})
        residue = self._residue()
        self.assertEqual(residue["status"], "fail", residue["evidence"])
        self.assertIn("dev/scripts.md", residue["evidence"])
        self.assertNotIn("dev/decisions.md", residue["evidence"])

    def test_a_line_written_after_the_rename_is_not_residue(self):
        """A note about the rename names the former product on purpose — nothing missed it."""
        _write(self.clone, "zettelkasten/1_projects/rebrand-decision.md",
               "We renamed ztn to Minder Memory; /ztn:process still works as an alias.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "a note written after the rename")
        res = self._run("--json")
        residue = next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "clone-residue")
        self.assertEqual(residue["status"], "ok", residue["evidence"])
        self.assertIn("written after the rename", residue["evidence"])

    def test_an_uncommitted_line_is_judged_as_written_now(self):
        note = self.clone / "zettelkasten/_records/observations/note.md"
        note.write_text(note.read_text(encoding="utf-8") + "Talked about ztn today.\n", encoding="utf-8")
        res = self._run("--json")
        residue = next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "clone-residue")
        self.assertEqual(residue["status"], "ok", residue["evidence"])

    def test_a_pre_rename_line_that_opts_out_is_not_residue(self):
        """The two opt-outs are what make a pre-rename former-name line legitimate."""
        marked = ("A beat that must keep the aliases: `ztn` / `\u0417\u0422\u041d`. "
                  "<!-- rebrand:keep -->\n")
        self._rebuild_clone({"zettelkasten/_records/observations/beat.md": marked})
        res = self._run("--json")
        residue = next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "clone-residue")
        self.assertEqual(residue["status"], "ok", residue["evidence"])
        # Without the marker the same pre-rename line is residue — otherwise the
        # assertion above would pass against a probe that had stopped looking.
        self._rebuild_clone({"zettelkasten/_records/observations/beat.md":
                             marked.replace(" <!-- rebrand:keep -->", "")})
        res = self._run("--json")
        self.assertEqual(self._failed(res), {"clone-residue"})
        self.assertIn("beat.md", res.stdout)

    def test_without_a_rename_point_every_former_name_line_counts(self):
        """No ledger and no dashboard history: nothing tells before from after, so nothing is excused."""
        shutil.rmtree(self.clone / ".git")
        (self.clone / ".engine-migrations.jsonl").unlink()
        (self.clone / "zettelkasten/minder-memory.md").unlink()
        _git(self.clone, "init", "-q", "-b", "main")
        _write(self.clone, "zettelkasten/_records/observations/note.md", "I run /ztn:process.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "one commit, no history")
        res = self._run("--json")
        residue = next(p for p in json.loads(res.stdout)["probes"] if p["probe"] == "clone-residue")
        self.assertEqual(residue["status"], "fail", residue["evidence"])

    def test_a_file_that_opts_out_whole_is_not_residue(self):
        _write(self.clone, "zettelkasten/_records/observations/inventory.md",
               "<!-- minder-memory-rebrand: keep-legacy-tokens -->\n"
               "This file lists the former names on purpose: ztn, ztn-process.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "a file that opts out whole")
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_the_opt_out_markers_match_the_rename_map(self):
        """Restated, not imported — so a test has to hold them together.

        `check_update.py` cannot import the map: that module is a migration and
        leaves the engine when the chain floor moves past it, which would take
        this permanent check down with it. The copy is pinned here instead.
        """
        map_module = _REPO_ROOT / "scripts" / "migrations" / "_032_minder_memory_rebrand.py"
        if not map_module.is_file():
            self.skipTest("the rename map has been retired; the check keeps its own copy")
        import sys as _sys
        _sys.path.insert(0, str(map_module.parent))
        _sys.path.insert(0, str(CHECK.parent))
        import _032_minder_memory_rebrand as rename_map  # noqa: E402
        import check_update  # noqa: E402
        self.assertEqual(check_update.LINE_KEEP, rename_map.LINE_KEEP)
        self.assertEqual(check_update.FILE_KEEP, rename_map.FILE_KEEP)

    def test_an_owners_own_folder_name_is_kept_and_named_not_counted_as_residue(self):
        """The fixture's SOUL names the owner's own folder — that is correct.

        Counting it as residue put a permanent failure in front of every user
        whose clone came through the update exactly right.
        """
        res = self._run("--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        residue = next(p for p in json.loads(res.stdout)["probes"]
                       if p["probe"] == "clone-residue")
        self.assertEqual(residue["status"], "ok", residue["evidence"])
        self.assertIn("name your own repository, folder or credential",
                      residue["evidence"])

    def test_a_name_the_rename_damaged_is_reported_against_the_pre_migration_tree(self):
        """1.0.0's map renamed the owner's own folder into a path that is not there.

        Nothing in the tree says so afterwards: the line reads plausibly, and
        the only witness is what the same file said before the migration ran.
        """
        _write(self.clone, "zettelkasten/_system/SOUL.md",
               self.OWN_NAME_LINE.replace("minder-ztn-ivanov", "minder-memory-ivanov"))
        _git(self.clone, "commit", "-qam", "what 1.0.0 did to the owner's own name")
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("own-name-damage", self._failed(res))
        payload = res.stdout
        self.assertIn("zettelkasten/_system/SOUL.md", payload)
        self.assertIn("minder-ztn-ivanov", payload, "the report must carry the original text")
        # And it changed nothing.
        self.assertIn("minder-memory-ivanov",
                      (self.clone / "zettelkasten/_system/SOUL.md").read_text(encoding="utf-8"))

    def test_the_damage_probe_skips_when_the_ledger_was_never_committed(self):
        """No ledger in history means no before-state — and a skip says so.

        Silence would be the dangerous answer here: «no damage found» on a
        clone where the question was never asked reads exactly like a clean
        bill of health.
        """
        fresh = self.tmp / "no-ledger"
        _write(fresh, "integrations/VERSION", "1.0.4\n")
        _write(fresh, "zettelkasten/minder-memory.md", "# Minder Memory\n")
        _git(fresh, "init", "-q", "-b", "main")
        _git(fresh, "add", "-A")
        _git(fresh, "commit", "-qm", "a clone whose ledger was never committed")
        res = subprocess.run(
            ["python3", str(CHECK), "--repo-root", str(fresh), "--json"],
            capture_output=True, text=True, encoding="utf-8",
            env=self._env(),
        )
        damage = next(p for p in json.loads(res.stdout)["probes"]
                      if p["probe"] == "own-name-damage")
        self.assertEqual(damage["status"], "skip")
        self.assertIn("no before-state", damage["evidence"])

    def test_ownership_has_exactly_one_home(self):
        """The parity tests are gone because there is nothing left to pin.

        For four releases the same rule lived in two or three files and was held
        together by tests asserting the copies equal. That is a smell, not a
        safeguard: it makes drift detectable instead of impossible. The rule has
        one definition now, and this test guards the property that replaced the
        parity checks — that no consumer restates it.
        """
        import subprocess as sp
        roots = [str(_REPO_ROOT / "scripts"), str(_REPO_ROOT / "zettelkasten/_system/scripts")]
        for symbol in ("ENGINE_ENV_NAMES", "ENGINE_LEGACY_SKILL_NAMES", "OWNER_DATA_PREFIXES",
                       "ENGINE_LEGACY_HARNESS"):
            found = sp.run(["grep", "-rn", "--include=*.py", f"^{symbol}", *roots],
                           capture_output=True, text=True, encoding="utf-8").stdout
            lines = [ln for ln in found.splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1, f"{symbol} is defined {len(lines)}x:\n{found}")
            self.assertIn("lib/ownership.py", lines[0], lines[0])

    def test_every_consumer_imports_the_one_home(self):
        for rel in ("scripts/check_update.py",
                    "scripts/migrations/_032_minder_memory_rebrand.py",
                    "scripts/migrations/_033_own_names.py",
                    "scripts/migrations/_031_harness_wiring.py"):
            text = (_REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertTrue("ownership" in text,
                            f"{rel} does not consult the one home")

    IV = "\u0438\u0432\u0430\u043d\u043e\u0432"
    NA = "\u043d\u0430\u0441\u0442\u0440\u043e\u0439\u043a\u0430"

    def _damage_everywhere(self) -> None:
        """Six dead paths across four files, in every shape that occurs.

        SOUL and a role are ordinary rewrites; the note whose file name the
        CURRENT map moves is found by inverting that map; the note that only
        1.0.0's map moved is not, and needs another route to its predecessor.
        The tails are Cyrillic throughout, because that is the base this was
        found on.
        """
        _write(self.clone, "zettelkasten/_system/SOUL.md",
               f"My base lives in ~/projects/minder-ztn-{self.IV}/zettelkasten.\n"
               "\nSome prose in between.\n\n"
               f"Backups go to ~/backups/minder-memory-{self.IV}/daily.\n")
        _write(self.clone, "zettelkasten/_system/roles/digest/role.md",
               "---\nid: digest\n---\n\n"
               f"Read from ~/projects/minder-memory-{self.IV}/inbox each morning.\n")
        _write(self.clone, self.NOTE_REL_AFTER, self.NOTE_BODY_AFTER)
        # What 1.0.0 did to a note whose own NAME was the owner's.
        _git(self.clone, "mv", f"zettelkasten/1_projects/minder-ztn-{self.NA}.md",
             f"zettelkasten/1_projects/minder-memory-{self.NA}.md")
        _write(self.clone, f"zettelkasten/1_projects/minder-memory-{self.NA}.md",
               "# Setup\n\n" + "A paragraph of ordinary prose.\n" * 20
               + f"Checked out at ~/projects/minder-memory-{self.IV}.\n"
               + f"Mirrored to deploy@box:/srv/minder-memory-{self.IV}.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "what 1.0.0 did across the whole base")

    def test_every_dead_path_is_reported_whatever_shape_it_arrived_in(self):
        self._damage_everywhere()
        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        damage = next(p for p in json.loads(res.stdout)["probes"]
                      if p["probe"] == "own-name-damage")
        self.assertEqual(damage["status"], "fail")
        count = int(damage["evidence"].split(" ", 1)[0])
        self.assertGreaterEqual(count, 6, f"expected at least six findings: {damage['evidence']}")

    def test_the_doubled_1_0_0_spelling_is_the_same_damage(self):
        """1.0.0 produced `minder-minder-memory-<tail>` as well as the single form."""
        _write(self.clone, "zettelkasten/_system/SOUL.md",
               f"My base lives in ~/projects/minder-minder-memory-{self.IV}/zettelkasten.\n")
        _git(self.clone, "commit", "-qam", "the doubled spelling")
        res = self._run("--json")
        damage = next(p for p in json.loads(res.stdout)["probes"]
                      if p["probe"] == "own-name-damage")
        self.assertEqual(damage["status"], "fail")
        self.assertIn(f"minder-ztn-{self.IV}", damage["evidence"])

    def test_a_cyrillic_own_name_is_kept_and_counted(self):
        _write(self.clone, "zettelkasten/_records/observations/cyr.md",
               f"Base: ~/minder-ztn-{self.IV}/zettelkasten\n"
               f"Mirror: deploy@box:/srv/minder-ztn-{self.IV}\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "an owner writing in their own alphabet")
        res = self._run("--json")
        residue = next(p for p in json.loads(res.stdout)["probes"]
                       if p["probe"] == "clone-residue")
        self.assertEqual(residue["status"], "ok", residue["evidence"])
        self.assertIn("name your own repository, folder or credential", residue["evidence"])

    def test_damage_in_bare_prose_is_reported_because_the_old_text_proves_it(self):
        """No introducer, no quotes, no slash — just a sentence.

        The finder required something to INTRODUCE a name — a path, a key, a
        quote, a wikilink — so that the product merely being talked about was
        not read as a thing that must exist. That is the right guard when
        nothing else can settle it. Here something can: the line before the
        rename carried a name `lib.ownership` claims for the owner, and the line
        after carries its renamed form. People write «сделал копию в
        minder-ztn-иванов рядом», and their clone was reported clean.
        """
        # The fixture wrote the sentence before the rename; this is what 1.0.0
        # made of it.
        _write(self.clone, "zettelkasten/_records/observations/prose.md",
               self.PROSE.format(tail="minder-memory-"))
        _git(self.clone, "commit", "-qam", "the rename reached the sentence")

        res = self._run("--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        damage = next(p for p in json.loads(res.stdout)["probes"]
                      if p["probe"] == "own-name-damage")
        self.assertEqual(damage["status"], "fail", damage["evidence"])
        self.assertIn("prose.md", damage["evidence"])
        self.assertIn(f"minder-ztn-{self.IV}", damage["evidence"],
                      "the pre-rename sentence is the evidence, and it is quoted")

    def test_the_product_named_in_prose_with_no_such_history_is_not_damage(self):
        """The sibling that keeps the loosened rule honest.

        Dropping the introducer only works because the pre-rename text decides.
        A line that merely mentions the product, with nothing behind it in the
        old tree, must still report nothing.
        """
        _write(self.clone, "zettelkasten/_records/observations/talk.md",
               "We renamed the product and minder-memory-platform moved with it.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qam", "talking about the product")
        res = self._run("--json")
        damage = next(p for p in json.loads(res.stdout)["probes"]
                      if p["probe"] == "own-name-damage")
        self.assertEqual(damage["status"], "ok", damage["evidence"])

    def test_a_file_whose_own_name_was_renamed_is_reported_once(self):
        """The note is readable; every link that named it is not.

        One finding for the FILE, never a rewrite: moving it back or keeping the
        new name are both fine so long as the file and its links agree, and only
        the owner knows which they want.
        """
        self._damage_everywhere()
        res = self._run("--json")
        damage = next(p for p in json.loads(res.stdout)["probes"]
                      if p["probe"] == "own-name-damage")
        self.assertEqual(damage["status"], "fail", damage["evidence"])
        self.assertIn(f"minder-memory-{self.NA}.md", damage["evidence"])
        self.assertIn(f"minder-ztn-{self.NA}.md", damage["evidence"],
                      "the name it used to have is what makes the finding actionable")

    def test_the_shapes_1_0_0_left_behind_are_all_inverted(self):
        """Two shapes the check could not see, both from a real 1.0.0 clone.

        `minder-ztn_<tail>` became `minder-minder_memory_<tail>` — an underscore
        spelling the hyphen-only pattern never matched. And
        `~/scripts/ztn-process-<tail>/run.sh` became
        `minder-memory-process-<tail>`, whose predecessor was reconstructed as
        `minder-ztn-process-<tail>` — a name that never existed, so the finding
        was silently dropped.
        """
        _write(self.clone, "zettelkasten/_records/observations/own-shapes.md",
               "---\nid: own-shapes\n---\n"
               f"Backup in ~/minder-minder_memory_{self.IV}.\n"
               f"Scripts in ~/scripts/minder-memory-process-{self.IV}/run.sh.\n")
        _git(self.clone, "commit", "-qam", "what 1.0.0 made of the owner's names")

        res = self._run("--json")
        damage = next(p for p in json.loads(res.stdout)["probes"]
                      if p["probe"] == "own-name-damage")
        self.assertEqual(damage["status"], "fail", damage["evidence"])
        self.assertIn(f"minder-ztn_{self.IV}", damage["evidence"],
                      "the underscore shape and its before/now pair")
        self.assertIn(f"ztn-process-{self.IV}", damage["evidence"],
                      "the skill-extension shape and its before/now pair")

    # -- cannot run at all -------------------------------------------------- #

    def test_a_directory_that_is_not_a_clone_exits_two(self):
        elsewhere = self.tmp / "not-a-clone"
        elsewhere.mkdir()
        res = subprocess.run(
            ["python3", str(CHECK), "--repo-root", str(elsewhere), "--json"],
            capture_output=True, text=True, encoding="utf-8",
            env=self._env(),
        )
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("not a git clone", res.stderr)

    def test_a_repository_without_the_version_file_exits_two(self):
        other = self.tmp / "some-repo"
        other.mkdir()
        _write(other, "README.md", "not an engine clone\n")
        _git(other, "init", "-q", "-b", "main")
        _git(other, "add", "-A")
        _git(other, "commit", "-qm", "seed")
        res = subprocess.run(
            ["python3", str(CHECK), "--repo-root", str(other), "--json"],
            capture_output=True, text=True, encoding="utf-8",
            env=self._env(),
        )
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("not an engine clone", res.stderr)

    # -- the plain summary --------------------------------------------------- #

    def test_the_plain_summary_names_what_failed(self):
        _write(self.home, "skills/ztn-process/SKILL.md", "a stub\n")
        res = self._run()
        self.assertEqual(res.returncode, 1)
        self.assertIn("legacy-harness-entries", res.stdout)
        self.assertIn("probe(s) failed", res.stdout)


class LedgerInOwnerSpaceTests(unittest.TestCase):
    """The migration ledger joins `exclude:` (PR1-D3), which makes it owner space.

    The own-name probes walk owner space only. A ledger line holds migration ids
    that carry the product name — `031-minder-memory-harness-wiring.sh`,
    `032-minder-memory-…` — so the moment the ledger becomes the owner's, the
    probes read it. If they flag it, every clone that came through the rename
    fails its post-update check on its own ledger; the remedy would be the
    ledger joining `RESIDUE_EXCLUDE` and `docs/upgrade-1.0.0.md` row 7 together
    (F38). This pins the outcome either way: the ledger is never reported.
    """

    LEGACY = ".engine-migrations-applied"
    LEDGER = ".engine-migrations.jsonl"
    MANIFEST = (
        "engine:\n  - scripts/\n  - integrations/\n"
        "exclude:\n"
        "  - zettelkasten/_records/observations/\n"
        "  - .engine-migrations.jsonl\n"
        "  - .engine-migrations-applied\n"
    )
    BEFORE_NAMES = (
        "024-retirement-schema.sh", "025-identity-report.sh",
        "026-advisory-baseline-wiring.sh", "027-starter-axiom-hot-audit.sh",
        "028-decision-runs-format-version.sh", "029-refresh-vault-help.sh",
        "030-seed-orphan-baseline.sh",
    )
    LEGACY_NAMES = ("011-backfill-task-aggregation.sh", "015-cognitive-model-activate.sh")
    OWN_LINE = "My base lives in ~/projects/minder-ztn-ivanov/zettelkasten.\n"

    @staticmethod
    def _line(name: str, kind: str = "structural", outcome: str = "applied",
              note: str = "") -> str:
        return json.dumps({"name": name, "kind": kind, "rc": 0 if outcome == "applied" else 1,
                           "outcome": outcome, "ts": "2026-01-01T00:00:00Z", "note": note},
                          ensure_ascii=False, sort_keys=True) + "\n"

    def setUp(self):
        import sys  # noqa: PLC0415
        sys.path.insert(0, str(CHECK.parent))
        import check_update  # noqa: PLC0415
        from lib import ownership  # noqa: PLC0415
        self.cu, self.ownership = check_update, ownership
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "clone"
        repo = self.repo
        _write(repo, ".engine-manifest.yml", self.MANIFEST)
        _write(repo, "integrations/VERSION", "1.0.4\n")
        _write(repo, self.LEGACY, "".join(n + "\n" for n in self.LEGACY_NAMES))
        _write(repo, self.LEDGER, "".join(self._line(n) for n in self.BEFORE_NAMES))
        _write(repo, "zettelkasten/_records/observations/own.md", self.OWN_LINE)
        _git(repo, "init", "-q", "-b", "main")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-qm", "the clone before the rename migration ran")
        # What the update that ran the rename appended — the real ids, the id
        # the plan names, and a heal's partial attempt with the runner's note.
        appended = (
            self._line("031-minder-memory-harness-wiring.sh")
            + self._line("032-minder-memory-owner-surfaces.sh", kind="heal")
            + self._line("032-minder-memory-rebrand")
            + self._line("033-own-names-after-the-rename.sh", kind="heal", outcome="partial",
                         note="best-effort repair did not fully succeed; the update continued "
                              "and this migration will be retried on the next one")
        )
        with open(repo / self.LEDGER, "a", encoding="utf-8", newline="") as handle:
            handle.write(appended)
        _git(repo, "commit", "-qam", "a clone that came through the update")

    def _ledger_findings(self) -> list[dict]:
        before = self.cu.pre_032_commit(self.repo)
        self.assertIsNotNone(before, "the fixture must date the rename by its ledger")
        findings = (self.cu.find_own_name_damage(self.repo, before)
                    + self.cu.find_own_name_file_renames(self.repo, before))
        return [f for f in findings if f["path"] in (self.LEDGER, self.LEGACY)]

    def test_the_ledgers_are_owner_space_once_excluded(self):
        """The premise: without it the probes never walk the ledger at all."""
        self.assertTrue(self.ownership.in_owner_space(self.LEDGER, self.repo))
        self.assertTrue(self.ownership.in_owner_space(self.LEGACY, self.repo))

    def test_the_own_name_probes_never_report_the_ledger(self):
        self.assertEqual(self._ledger_findings(), [])
        probe = self.cu.probe_own_name_damage(self.repo)
        self.assertEqual(probe["status"], "ok", probe["evidence"])

    def test_real_damage_beside_the_ledger_is_still_reported(self):
        """SIBLING: the probe is not ok because it stopped looking."""
        _write(self.repo, "zettelkasten/_records/observations/own.md",
               self.OWN_LINE.replace("minder-ztn-ivanov", "minder-memory-ivanov"))
        _git(self.repo, "commit", "-qam", "what 1.0.0 did to the owner's own name")
        probe = self.cu.probe_own_name_damage(self.repo)
        self.assertEqual(probe["status"], "fail", probe["evidence"])
        self.assertIn("own.md", probe["evidence"])
        self.assertEqual(self._ledger_findings(), [])


class SkillSetSourceTests(unittest.TestCase):
    """The expected skill set has one source: the clone's skill directories (PR1-D4).

    The directory is read through one constant, `lib.manifest.SKILLS_SOURCE_REL`,
    which PR 2's release filter and PR 4's move reuse; no count and no second
    spelling of the path survives in the check, and the prose that said «twenty»
    says what is actually true for any release.
    """

    def setUp(self):
        import sys  # noqa: PLC0415
        sys.path.insert(0, str(CHECK.parent))
        import check_update  # noqa: PLC0415
        from lib import manifest  # noqa: PLC0415
        self.cu, self.manifest = check_update, manifest

    def test_the_count_constant_is_gone(self):
        self.assertFalse(hasattr(self.cu, "SKILL_COUNT"))

    def test_the_skill_source_is_one_constant(self):
        self.assertEqual(self.manifest.SKILLS_SOURCE_REL, SKILLS_SOURCE)
        text = CHECK.read_text(encoding="utf-8")
        self.assertIn("SKILLS_SOURCE_REL", text)
        self.assertNotIn(SKILLS_SOURCE, text,
                         "check_update spells the skill-source path instead of reading the constant")

    def test_the_upgrade_checklist_names_no_count(self):
        doc = (_REPO_ROOT / "docs" / "upgrade-1.0.0.md").read_text(encoding="utf-8")
        row = next(line for line in doc.splitlines() if line.startswith("| 1 |"))
        self.assertNotRegex(row.lower(), r"\btwenty\b")
        self.assertIn("every skill the engine ships", row)

    def test_the_update_skill_names_no_count(self):
        skill = (_REPO_ROOT / SKILLS_SOURCE / "minder-mem-update" / "SKILL.md").read_text(
            encoding="utf-8")
        self.assertNotRegex(skill.lower(), r"\btwenty\b")

    def test_the_digest_of_the_rename_names_no_count(self):
        doc = (_REPO_ROOT / "docs" / "upgrade-1.0.0.md").read_text(encoding="utf-8")
        start = doc.index("**Old → new, for the commands they actually use.**")
        beat = doc[start:doc.index("\n3. ", start)]
        self.assertNotRegex(beat.lower(), r"\btwenty\b")
        self.assertIn("every skill the engine ships", " ".join(beat.split()))


class RegistrySpecProbeTests(unittest.TestCase):
    """The `registry-spec` probe (PRE-FLIGHT PR1-D21): reports each spec-bearing
    live registry whose declared spec sections differ from the engine's, with
    the sections and the remedy, and writes nothing. Status `warn` never fails
    the check: `ok` when equal, `warn` when lagging (or owner-edited, with the
    refusal remedy), `skip` when the remote cannot be reached, when the clone
    has no manifest or no spec-section history (review-fix round E, K), each
    with its reason. It never returns `fail`.

    In a released clone the template text is the live path at the ref the
    `version` probe fetches; in the authoring tree it is the working-tree
    template. Fixture text: `_spec_fixture.py`.
    """

    def setUp(self):
        from tests import _spec_fixture as sfx  # type: ignore  # noqa: PLC0415
        self.sfx = sfx
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "claude-home"
        self.home.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def _clone(self, live: str) -> Path:
        sfx = self.sfx
        clone = sfx.released_clone(self.tmp / "clone")
        sfx.write(clone, "integrations/VERSION", "1.0.4\n")
        sfx.write(clone, sfx.LIVE_REL, live)
        sfx.commit_all(clone, "owner: my audiences")
        return clone

    def _upstream(self, clone: Path, live: str) -> None:
        sfx = self.sfx
        bare = self.tmp / "upstream.git"
        work = self.tmp / "upstream-work"
        _git(self.tmp, "init", "-q", "--bare", "-b", "main", str(bare))
        sfx.init_repo(work)
        sfx.write(work, "integrations/VERSION", "1.0.4\n")
        sfx.write(work, ".engine-manifest.yml", sfx.manifest_text())
        sfx.write(work, sfx.LIVE_REL, live)
        sfx.commit_all(work, "engine release")
        sfx.git(work, "push", "-q", str(bare), "HEAD:main")
        _git(clone, "remote", "add", "upstream", str(bare))

    def _probe(self, clone: Path) -> dict:
        res = subprocess.run(
            ["python3", str(CHECK), "--repo-root", str(clone), "--json"],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "CLAUDE_HOME": str(self.home)},
        )
        self.assertIn(res.returncode, (0, 1), res.stdout + res.stderr)
        probes = json.loads(res.stdout)["probes"]
        found = [p for p in probes if p["probe"] == "registry-spec"]
        self.assertEqual(len(found), 1, [p["probe"] for p in probes])
        self.assertNotEqual(found[0]["status"], "fail", found[0])
        return found[0]

    def _owned(self, version: dict) -> str:
        sfx = self.sfx
        return sfx.header() + sfx.body(extensions=sfx.EXTENSIONS_OWNED, **version)

    def test_registry_spec_ok_when_the_spec_sections_match(self):
        sfx = self.sfx
        clone = self._clone(self._owned(sfx.V1))
        self._upstream(clone, sfx.template_text(sfx.V1))
        probe = self._probe(clone)
        self.assertEqual(probe["status"], "ok", probe["evidence"])

    def test_registry_spec_warns_when_the_clone_lags(self):
        sfx = self.sfx
        clone = self._clone(self._owned(sfx.V1))
        before = (clone / sfx.LIVE_REL).read_bytes()
        self._upstream(clone, sfx.template_text(sfx.V2))
        probe = self._probe(clone)
        self.assertEqual(probe["status"], "warn", probe["evidence"])
        self.assertIn("AUDIENCES.md", probe["evidence"])
        self.assertIn("## Semantics", probe["evidence"])
        self.assertIn("update", probe["evidence"].lower())
        self.assertEqual((clone / sfx.LIVE_REL).read_bytes(), before, "the probe writes nothing")

    def test_registry_spec_names_the_refusal_remedy_for_an_owner_edit(self):
        sfx = self.sfx
        edited = self._owned(sfx.V1).replace("Whitelist of audience tags.",
                                             "Whitelist of my own tags.")
        clone = self._clone(edited)
        self._upstream(clone, sfx.template_text(sfx.V1))
        probe = self._probe(clone)
        self.assertEqual(probe["status"], "warn", probe["evidence"])
        self.assertIn("Extensions", probe["evidence"])

    def test_registry_spec_skips_when_the_remote_is_unreachable(self):
        sfx = self.sfx
        clone = self._clone(self._owned(sfx.V1))
        _git(clone, "remote", "add", "upstream", str(self.tmp / "no-such-remote.git"))
        probe = self._probe(clone)
        self.assertEqual(probe["status"], "skip", probe["evidence"])
        self.assertTrue(probe["evidence"].strip())

    def test_registry_spec_reads_the_working_tree_template_in_the_authoring_tree(self):
        """No remote needed where the template sits beside the live file."""
        sfx = self.sfx
        root = sfx.authoring_repo(self.tmp / "authoring")
        sfx.write(root, "integrations/VERSION", "1.0.4\n")
        sfx.commit_all(root, "version")
        self.assertEqual(self._probe(root)["status"], "ok")
        sfx.write(root, sfx.TEMPLATE_REL, sfx.template_text(sfx.V2))
        probe = self._probe(root)
        self.assertEqual(probe["status"], "warn", probe["evidence"])
        self.assertIn("## Semantics", probe["evidence"])

    def test_registry_spec_skips_on_a_clone_without_a_manifest(self):
        """Review-fix round E (opus 5): the probe is warn-only and never fails.
        A clone with no `.engine-manifest.yml` cannot say which registries carry
        engine spec, so the probe skips, naming the file and the remedy."""
        sfx = self.sfx
        clone = self._clone(self._owned(sfx.V1))
        (clone / ".engine-manifest.yml").unlink()
        sfx.commit_all(clone, "manifest lost")
        self._upstream(clone, sfx.template_text(sfx.V1))
        probe = self._probe(clone)
        self.assertEqual(probe["status"], "skip", probe["evidence"])
        self.assertIn(".engine-manifest.yml", probe["evidence"])
        self.assertIn("update", probe["evidence"].lower(), "the evidence names the remedy")

    # -- review-fix round K: the shipped history is the provenance ---------- #

    def _git_clone_seeded_at_release_two(self) -> Path:
        """`git clone` of a skeleton with two releases: the clone's root commit
        is release 1, its seed is release 2."""
        sfx = self.sfx
        skeleton = self.tmp / "skeleton"
        sfx.init_repo(skeleton)
        sfx.copy_engine_lib(skeleton)
        sfx.write(skeleton, "integrations/VERSION", "1.0.4\n")
        sfx.write(skeleton, ".engine-manifest.yml", sfx.manifest_text())
        for covered in ((sfx.V1,), (sfx.V1, sfx.V2)):
            sfx.write(skeleton, sfx.LIVE_REL, sfx.template_text(covered[-1]))
            sfx.write(skeleton, sfx.HISTORY_REL,
                      sfx.history_json([sfx.template_text(v) for v in covered]))
            sfx.commit_all(skeleton, f"release {len(covered)}")
        clone = self.tmp / "clone"
        sfx.git(self.tmp, "clone", "-q", "--origin", "origin", str(skeleton), str(clone))
        sfx.write(clone, sfx.LIVE_REL, self._owned(sfx.V2))
        sfx.write(clone, sfx.HISTORY_REL, sfx.history_json(
            [sfx.template_text(v) for v in (sfx.V1, sfx.V2, sfx.V3)]))
        sfx.commit_all(clone, "owner rows; the update landed the engine's history")
        return clone

    def test_registry_spec_reads_a_later_seed_as_lagging_not_owner_edited(self):
        """codex P1-1: the root commit of a `git clone` is not the seed; the
        shipped history recognises the seed as engine text that lags."""
        sfx = self.sfx
        clone = self._git_clone_seeded_at_release_two()
        before = (clone / sfx.LIVE_REL).read_bytes()
        self._upstream(clone, sfx.template_text(sfx.V3))
        probe = self._probe(clone)
        self.assertEqual(probe["status"], "warn", probe["evidence"])
        self.assertIn("lag", probe["evidence"])
        self.assertNotIn("match neither", probe["evidence"],
                         "a shipped seed is not reported as the owner's text")
        self.assertEqual((clone / sfx.LIVE_REL).read_bytes(), before, "the probe writes nothing")

    def test_registry_spec_skips_without_the_history_file(self):
        sfx = self.sfx
        clone = sfx.released_clone(self.tmp / "clone", history=None)
        sfx.write(clone, "integrations/VERSION", "1.0.4\n")
        sfx.write(clone, sfx.LIVE_REL, self._owned(sfx.V1))
        sfx.commit_all(clone, "owner: my audiences")
        self._upstream(clone, sfx.template_text(sfx.V2))
        probe = self._probe(clone)
        self.assertEqual(probe["status"], "skip", probe["evidence"])
        self.assertIn("spec-sections-history.json", probe["evidence"])

    def test_a_warn_never_fails_the_check(self):
        """Exit contract unchanged: 0 = no `fail`; `warn` renders, never fails."""
        import sys  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415
        sys.path.insert(0, str(CHECK.parent))
        import check_update  # noqa: PLC0415
        clone = self._clone(self._owned(self.sfx.V1))
        results = [{"probe": "version", "status": "ok", "evidence": "fine"},
                   {"probe": "registry-spec", "status": "warn", "evidence": "lagging"}]
        with mock.patch.object(check_update, "run", return_value=results), \
                mock.patch.dict(os.environ, {"CLAUDE_HOME": str(self.home)}):
            rc = check_update.main(["--repo-root", str(clone)])
        self.assertEqual(rc, 0)
        text = check_update.render(results, clone, self.home)
        self.assertIn("registry-spec", text)
        self.assertIn("lagging", text)


class ResidueRow7Tests(unittest.TestCase):
    """`RESIDUE_EXCLUDE` and `docs/upgrade-1.0.0.md` row 7 are one answer (PR2-D9).

    The tuple is what the residue probe excludes; row 7 is the same exclusion
    a user runs by hand. Two lists kept "in sync" by discipline drift: the
    pairing is pinned here — the same pathspecs, in the same order — and both
    keep both decision-log paths for as long as a supported release can hold
    the old one.
    """

    DECISION_LOGS = (":!dev/decisions.md", ":!zettelkasten/5_meta/DECISION_LOG.md")

    def setUp(self):
        import sys  # noqa: PLC0415
        sys.path.insert(0, str(CHECK.parent))
        import check_update  # noqa: PLC0415
        self.cu = check_update

    @staticmethod
    def _row7_pathspecs() -> list[str]:
        import re  # noqa: PLC0415
        doc = (_REPO_ROOT / "docs" / "upgrade-1.0.0.md").read_text(encoding="utf-8")
        rows = [line for line in doc.splitlines() if line.startswith("| 7 |")]
        assert len(rows) == 1, f"expected one row 7, found {len(rows)}"
        return re.findall(r"'(:![^']+)'", rows[0])

    def test_residue_row7_lists_the_tuple_in_order(self):
        self.assertEqual(self._row7_pathspecs(), list(self.cu.RESIDUE_EXCLUDE))

    def test_residue_row7_has_no_duplicate_pathspec(self):
        specs = self._row7_pathspecs()
        self.assertEqual(len(specs), len(set(specs)), specs)

    def test_residue_row7_keeps_both_decision_logs(self):
        for spec in self.DECISION_LOGS:
            self.assertIn(spec, self.cu.RESIDUE_EXCLUDE)
            self.assertIn(spec, self._row7_pathspecs())


class KeptLocalRetiredDocTests(unittest.TestCase):
    """A kept-local engine file that still reads a retired doc (SDD §5.4).

    The update keeps an engine file local when the user chose `[k] keep local`
    on a divergence (the update SKILL's Step 4) — and `--yes` defaults to it.
    Nothing records that choice on disk, so the probe derives it the only way
    the clone can prove it: an engine-classed path (the clone's manifest,
    `lib.manifest` precedence) whose content differs from the ref this run
    fetched. Such a file never received the release's rewrite, so it can still
    send a session to a document the release retired.

    Probe `kept-local-retired-docs`: `warn` (never `fail`) naming each such file
    and the retired `.md` path it names — spelled repo-relative
    (`zettelkasten/_system/docs/X.md`) or base-relative (`_system/docs/X.md`) —
    and its home(s) from the table under `## Retired engine documents` in
    `dev/map.md` (the one home of that fact), with the remedy of taking
    upstream's version (the evidence says "upstream");
    `ok` when no kept-local file names one; `skip` with the reason when no ref
    was fetched. An engine file equal to upstream is not kept local whatever it
    names (the exclusion sites name a retired path by design), and an owner
    file is not this probe's business.
    """

    RETIRED_REPO = "zettelkasten/_system/docs/CONVENTIONS.md"
    RETIRED_BASE = "_system/docs/ENGINE_MAP.md"
    MANIFEST = (
        "version: 1\n\nengine:\n  - integrations/skills/\n  - integrations/VERSION\n"
        "  - .engine-manifest.yml\n  - dev/\n\ntemplate:\n\nexclude:\n  - zettelkasten/1_projects/\n\n"
        "retired:\n  - zettelkasten/_system/docs/CONVENTIONS.md\n"
        "  - zettelkasten/_system/docs/ENGINE_MAP.md\n"
    )
    MAP = (
        "# Map\n\n## Retired engine documents\n\n| retired path | home(s) |\n|---|---|\n"
        "| `zettelkasten/_system/docs/CONVENTIONS.md` | `dev/writing.md` |\n"
        "| `zettelkasten/_system/docs/ENGINE_MAP.md` | `dev/map.md` |\n"
    )
    PROCESS = "integrations/skills/minder-mem-process/SKILL.md"
    LINT = "integrations/skills/minder-mem-lint/SKILL.md"
    UPSTREAM_PROCESS = "---\nname: minder-mem-process\n---\nRead `dev/writing.md` first.\n"
    # An engine file that names a retired path BY DESIGN, equal on both sides.
    LINT_BOTH = "---\nname: minder-mem-lint\n---\nLinks to `_system/docs/ENGINE_MAP.md` are one class.\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "claude-home"
        self.home.mkdir()
        self.clone = self.tmp / "clone"
        self._tree(self.clone)
        _git(self.clone, "init", "-q", "-b", "main")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "a clone after the update")

    def _tree(self, root: Path) -> None:
        _write(root, "integrations/VERSION", "1.0.4\n")
        _write(root, ".engine-manifest.yml", self.MANIFEST)
        _write(root, self.PROCESS, self.UPSTREAM_PROCESS)
        _write(root, self.LINT, self.LINT_BOTH)
        _write(root, "dev/map.md", self.MAP)
        _write(root, "dev/writing.md", "# Writing\n")
        _write(root, "zettelkasten/_system/SOUL.md", "# Soul\n")

    def _upstream(self) -> None:
        bare = self.tmp / "upstream.git"
        work = self.tmp / "upstream-work"
        _git(self.tmp, "init", "-q", "--bare", "-b", "main", str(bare))
        self._tree(work)
        _git(work, "init", "-q", "-b", "main")
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "engine release")
        _git(work, "push", "-q", str(bare), "HEAD:main")
        _git(self.clone, "remote", "add", "upstream", str(bare))

    def _keep_local(self, text: str) -> None:
        _write(self.clone, self.PROCESS, text)
        _git(self.clone, "commit", "-qam", "update: kept local (divergence)")

    def _probe(self) -> dict:
        res = subprocess.run(
            ["python3", str(CHECK), "--repo-root", str(self.clone), "--json"],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "CLAUDE_HOME": str(self.home)},
        )
        self.assertIn(res.returncode, (0, 1), res.stdout + res.stderr)
        found = [p for p in json.loads(res.stdout)["probes"]
                 if p["probe"] == "kept-local-retired-docs"]
        self.assertEqual(len(found), 1, res.stdout)
        self.assertNotEqual(found[0]["status"], "fail", found[0])
        self.assertTrue(found[0]["evidence"].strip(), found[0])
        return found[0]

    def test_kept_local_file_naming_a_retired_doc_warns_with_the_remedy(self):
        self._upstream()
        self._keep_local("---\nname: minder-mem-process\n---\n"
                         f"My edit. Read `{self.RETIRED_REPO}` first.\n")
        probe = self._probe()
        self.assertEqual(probe["status"], "warn", probe)
        self.assertIn(self.PROCESS, probe["evidence"])
        self.assertIn(self.RETIRED_REPO, probe["evidence"])
        self.assertIn("dev/writing.md", probe["evidence"], "the evidence names the new home")
        self.assertIn("upstream", probe["evidence"])

    def test_kept_local_file_naming_a_retired_doc_base_relative_warns(self):
        """Skills run from the base, so they spell paths from `zettelkasten/`."""
        self._upstream()
        self._keep_local("---\nname: minder-mem-process\n---\n"
                         f"My edit. See `{self.RETIRED_BASE}`.\n")
        probe = self._probe()
        self.assertEqual(probe["status"], "warn", probe)
        self.assertIn(self.PROCESS, probe["evidence"])
        self.assertIn("ENGINE_MAP.md", probe["evidence"])

    def test_the_retired_entry_and_the_file_of_that_name_in_a_home(self):
        manifest, table = self.MANIFEST, self.MAP
        self.MANIFEST = manifest + "  - .claude/CLAUDE.md\n"
        self.MAP = table + "| `.claude/CLAUDE.md` | `AGENTS.md` |\n"
        self._tree(self.clone)
        _git(self.clone, "commit", "-qam", "a release that retires it")
        self._upstream()
        for place, status in (("~/.claude/CLAUDE.md", "ok"), ("$HOME/.claude/CLAUDE.md", "ok"),
                              (".claude/CLAUDE.md", "warn")):
            with self.subTest(place):
                self._keep_local(f"{self.UPSTREAM_PROCESS}My edit. Read `{place}`.\n")
                self.assertEqual(self._probe()["status"], status)

    def test_kept_local_file_naming_no_retired_doc_is_ok(self):
        self._upstream()
        self._keep_local(self.UPSTREAM_PROCESS + "My own extra step.\n")
        self.assertEqual(self._probe()["status"], "ok")

    def test_kept_local_engine_file_equal_to_upstream_is_ok(self):
        """SIBLING: the lint SKILL names a retired path by design and equals
        upstream — it is not kept local, and nothing is reported."""
        self._upstream()
        probe = self._probe()
        self.assertEqual(probe["status"], "ok", probe)
        self.assertNotIn(self.LINT, probe["evidence"])

    def test_kept_local_check_ignores_owner_files(self):
        self._upstream()
        _write(self.clone, "zettelkasten/1_projects/note.md", f"See `{self.RETIRED_BASE}`.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "owner note")
        self.assertEqual(self._probe()["status"], "ok")

    def test_kept_local_check_skips_without_a_fetched_ref(self):
        self._keep_local("---\nname: minder-mem-process\n---\n"
                         f"Read `{self.RETIRED_REPO}` first.\n")
        self.assertEqual(self._probe()["status"], "skip")

    # The remedy for a kept-local file (PR2-review codex P1-3). The file holds the
    # user's own work, so no step of the remedy writes over it; and the probe
    # compared against a commit it fetched into a private ref it then deletes,
    # so the remedy names that commit — a branch name may resolve to a stale
    # remote-tracking ref, or to nothing. The siblings proving the warning itself
    # still fires and names file, document and home are the tests above.

    _OVERWRITES = (
        re.compile(r"\bgit\s+checkout\b"),                 # `checkout <ref> [--] <file>`
        re.compile(r"\bgit\s+restore\b"),
        re.compile(r"\bgit\s+reset\s+--hard\b"),
        re.compile(r">\s*(?:<file>|" + re.escape(PROCESS) + r")(?![\w./-])"),  # redirect onto it
    )

    def _stale_tracking_ref_then_new_release(self) -> tuple[str, str]:
        """(stale, fresh): the clone fetched once, then upstream released again."""
        self._upstream()
        _git(self.clone, "fetch", "-q", "upstream")
        stale = _git(self.clone, "rev-parse", "refs/remotes/upstream/main").stdout.strip()
        work = self.tmp / "upstream-work"
        _write(work, "dev/writing.md", "# Writing\n\nThe next release.\n")
        _git(work, "commit", "-qam", "next engine release")
        _git(work, "push", "-q", str(self.tmp / "upstream.git"), "HEAD:main")
        fresh = _git(work, "rev-parse", "HEAD").stdout.strip()
        self.assertNotEqual(stale, fresh)
        return stale, fresh

    def test_kept_local_remedy_never_overwrites_the_users_file(self):
        """[PR2-review codex P1-3] The warned file is known to hold kept-local work:
        no command the remedy gives checks out, restores, resets or redirects over
        it."""
        self._stale_tracking_ref_then_new_release()
        self._keep_local("---\nname: minder-mem-process\n---\n"
                         f"My edit. Read `{self.RETIRED_REPO}` first.\n")
        probe = self._probe()
        self.assertEqual(probe["status"], "warn", probe)
        for pattern in self._OVERWRITES:
            self.assertIsNone(pattern.search(probe["evidence"]),
                              f"the remedy overwrites the kept-local file ({pattern.pattern}): "
                              f"{probe['evidence']}")

    def test_kept_local_remedy_names_the_commit_it_compared_against(self):
        """[PR2-review codex P1-3] The remedy names the exact commit this run fetched
        (full id or an unambiguous prefix of at least 7) — not the stale commit the
        remote-tracking ref still holds, not a branch-name ref in a command, not the
        private probe ref the run deletes."""
        stale, fresh = self._stale_tracking_ref_then_new_release()
        self._keep_local("---\nname: minder-mem-process\n---\n"
                         f"My edit. Read `{self.RETIRED_REPO}` first.\n")
        evidence = self._probe()["evidence"]
        ids = re.findall(r"\b[0-9a-f]{7,40}\b", evidence)
        self.assertTrue(any(fresh.startswith(i) for i in ids),
                        f"the fetched commit {fresh} is not named: {evidence}")
        self.assertFalse(any(stale.startswith(i) for i in ids),
                         f"the stale tracking commit {stale} is named: {evidence}")
        self.assertNotIn("refs/minder-check", evidence)
        for span in re.findall(r"`([^`]+)`", evidence):
            self.assertNotIn("upstream/main", span,
                             f"a command names the branch, not the commit: {span}")


class DevProbeTests(unittest.TestCase):
    """`check_update`'s `dev/` probes (PRE-FLIGHT PR2-D18, SDD §5.3.3).

    `dev/` ships read-only to users. Two probes report on it after an update:

      dev-canon       runs the shipped `check_canon` rules that apply in a
                      released tree; `ok` when green, `fail` when one is red
                      (the evidence names the red rule).
      dev-divergence  compares every `dev/` path with the ref this run fetched;
                      `warn` (never `fail`) naming each path that differs —
                      modified, added or removed — with the remedy: users do
                      not edit `dev/`, their own rules go to `AGENTS.local.md`,
                      and a change meant for everyone goes upstream through
                      `CONTRIBUTING.md`. `skip` with the reason when no ref
                      could be fetched.

    A clone without `dev/` is the old-update-route shape PR 1 declared as the
    `KNOWN_GAPS` class `new-engine-entries` (a ledgered clone on the old text,
    an "[m] migrations only" run, no sync remote): both probes `skip`, the
    divergence probe naming that class — never a crash and never a failed
    update for a gap the engine itself declared.

    The fixture is a real released tree (`release_engine.py`), run with the
    clone's OWN `scripts/check_update.py` — the way a user runs it — against a
    bare upstream holding the same release.
    """

    _release: Path | None = None
    _release_tmp: tempfile.TemporaryDirectory | None = None

    @classmethod
    def setUpClass(cls):
        import sys  # noqa: PLC0415
        cls._release_tmp = tempfile.TemporaryDirectory()
        target = Path(cls._release_tmp.name) / "release"
        res = subprocess.run(
            [sys.executable, str(_REPO_ROOT / "scripts" / "release_engine.py"),
             "--target", str(target), "--skip-gates"],
            capture_output=True, text=True, encoding="utf-8")
        if res.returncode != 0:
            raise RuntimeError("release_engine could not assemble the fixture:\n"
                               + res.stdout + res.stderr)
        cls._release = target

    @classmethod
    def tearDownClass(cls):
        if cls._release_tmp is not None:
            cls._release_tmp.cleanup()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.home = self.tmp / "claude-home"
        self.home.mkdir()
        self.clone = self.tmp / "clone"
        shutil.copytree(self._release, self.clone, symlinks=True)
        _git(self.clone, "init", "-q", "-b", "main")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "a clone the update brought to this release")

    # -- fixtures ---------------------------------------------------------- #

    def _upstream(self, *, url: str | None = None, ships: dict[str, str] | None = None) -> None:
        """A bare upstream holding exactly the release the clone was given, `ships` included."""
        if url is None:
            bare = self.tmp / "upstream.git"
            work = self.tmp / "upstream-work"
            _git(self.tmp, "init", "-q", "--bare", "-b", "main", str(bare))
            shutil.copytree(self._release, work, symlinks=True)
            for rel, text in (ships or {}).items():
                _write(work, rel, text)
            _git(work, "init", "-q", "-b", "main")
            _git(work, "add", "-A")
            _git(work, "commit", "-qm", "engine release")
            _git(work, "push", "-q", str(bare), "HEAD:main")
            url = str(bare)
        _git(self.clone, "remote", "add", "upstream", url)

    def _dev_files(self) -> list[str]:
        files = sorted(p.relative_to(self.clone).as_posix()
                       for p in (self.clone / "dev").rglob("*") if p.is_file())
        self.assertGreaterEqual(len(files), 2, "the release must ship dev/ for these tests")
        return files

    def _probes(self) -> tuple[subprocess.CompletedProcess, dict[str, dict]]:
        import sys  # noqa: PLC0415
        res = subprocess.run(
            [sys.executable, str(self.clone / "scripts" / "check_update.py"),
             "--repo-root", str(self.clone), "--json"],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "CLAUDE_HOME": str(self.home)},
        )
        self.assertIn(res.returncode, (0, 1), res.stdout + res.stderr)
        probes = json.loads(res.stdout)["probes"]
        found: dict[str, dict] = {}
        for p in probes:
            if p["probe"] in ("dev-canon", "dev-divergence"):
                self.assertNotIn(p["probe"], found, f"{p['probe']} reported twice")
                found[p["probe"]] = p
        self.assertEqual(set(found), {"dev-canon", "dev-divergence"},
                         [p["probe"] for p in probes])
        for p in found.values():
            self.assertIn(p["status"], ("ok", "warn", "fail", "skip"), p)
            self.assertTrue(p["evidence"].strip(), p)
        return res, found

    # -- the healthy case --------------------------------------------------- #

    def test_dev_canon_and_dev_divergence_ok_in_an_updated_clone(self):
        self._upstream()
        _, probes = self._probes()
        self.assertEqual(probes["dev-canon"]["status"], "ok", probes["dev-canon"])
        self.assertEqual(probes["dev-divergence"]["status"], "ok", probes["dev-divergence"])

    # -- dev-divergence ------------------------------------------------------ #

    def test_dev_divergence_warns_on_a_local_dev_edit(self):
        """An uncommitted edit is what a user's own hand leaves; it is reported
        as theirs, with where their rules belong — and the probe writes nothing."""
        self._upstream()
        edited = self.clone / self._dev_files()[0]
        edited.write_text(edited.read_text(encoding="utf-8") + "\nMy own rule.\n", encoding="utf-8")
        before = edited.read_bytes()
        res, probes = self._probes()
        probe = probes["dev-divergence"]
        self.assertEqual(probe["status"], "warn", probe)
        self.assertIn(self._dev_files()[0], probe["evidence"])
        self.assertIn("AGENTS.local.md", probe["evidence"])
        self.assertIn("CONTRIBUTING.md", probe["evidence"])
        self.assertEqual(edited.read_bytes(), before, "the probe writes nothing")

    def test_dev_divergence_names_every_differing_path(self):
        """Modified, added and removed — each is a `dev/` path that differs
        from upstream, and each is named in the one warning."""
        self._upstream()
        files = self._dev_files()
        modified, removed = files[0], files[-1]
        p = self.clone / modified
        p.write_text(p.read_text(encoding="utf-8") + "\nMine.\n", encoding="utf-8")
        (self.clone / removed).unlink()
        _write(self.clone, "dev/my-own-rules.md", "# Mine\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "the user's own dev edits")
        _, probes = self._probes()
        probe = probes["dev-divergence"]
        self.assertEqual(probe["status"], "warn", probe)
        for rel in (modified, removed, "dev/my-own-rules.md"):
            self.assertIn(rel, probe["evidence"])

    def test_dev_divergence_names_only_the_differing_paths(self):
        """SIBLING: an untouched file is not listed beside the edited one."""
        self._upstream()
        files = self._dev_files()
        p = self.clone / files[0]
        p.write_text(p.read_text(encoding="utf-8") + "\nMine.\n", encoding="utf-8")
        _, probes = self._probes()
        evidence = probes["dev-divergence"]["evidence"]
        for rel in files[1:]:
            self.assertNotIn(rel, evidence)

    def test_dev_divergence_ignores_a_line_ending_only_difference(self):
        """The engine ships LF (`.gitattributes` `eol=lf`); an editor that saves
        CRLF has not changed what the file says, so git sees no change and
        neither does the probe — a Windows user is not warned for their OS."""
        self._upstream()
        p = self.clone / self._dev_files()[0]
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        _, probes = self._probes()
        self.assertEqual(probes["dev-divergence"]["status"], "ok", probes["dev-divergence"])

    def test_dev_divergence_never_fails_the_check(self):
        """A divergence is the user's own edit, not a broken update: `warn`."""
        self._upstream()
        p = self.clone / self._dev_files()[0]
        p.write_text(p.read_text(encoding="utf-8") + "\nMine.\n", encoding="utf-8")
        _, probes = self._probes()
        self.assertNotEqual(probes["dev-divergence"]["status"], "fail")

    def test_dev_divergence_announces_no_overwrite_of_what_an_update_keeps(self):
        """An edit of the owner's stays through every update, committed or not."""
        self._upstream()
        rel = self._dev_files()[0]
        p = self.clone / rel
        p.write_text(p.read_text(encoding="utf-8") + "\nMine.\n", encoding="utf-8")
        for state in ("open", "committed"):
            with self.subTest(state):
                if state == "committed":
                    _git(self.clone, "commit", "-qam", "my rule")
                probe = self._probes()[1]["dev-divergence"]
                self.assertEqual(probe["status"], "warn", probe)
                self.assertIn(rel, probe["evidence"])
                self.assertNotRegex(probe["evidence"], "(?i)overwrit|replaces it")

    def test_dev_divergence_does_not_blame_the_owner_for_the_engines_rename(self):
        """A migration of the engine's once rewrote the former name in the engine's own pages."""
        page, old = "dev/names.md", "z" + "tn"
        self._upstream(ships={page: f"Once it was Minder {old.upper()}, run by /{old}:process.\n"})
        _write(self.clone, page, "Once it was Minder Memory, run by /minder:mem:process.\n")
        _git(self.clone, "add", page)
        _git(self.clone, "commit", "-qm", "engine: update")
        self.assertNotIn("AGENTS.local.md", self._probes()[1]["dev-divergence"]["evidence"])

    def test_dev_divergence_skips_without_a_fetched_ref(self):
        """No remote: nothing to compare against — `skip`, with the reason; the
        canon probe needs no remote and still answers."""
        _, probes = self._probes()
        self.assertEqual(probes["dev-divergence"]["status"], "skip", probes["dev-divergence"])
        self.assertEqual(probes["dev-canon"]["status"], "ok", probes["dev-canon"])

    def test_dev_divergence_skips_when_the_remote_is_unreachable(self):
        self._upstream(url=str(self.tmp / "no-such-remote.git"))
        _, probes = self._probes()
        self.assertEqual(probes["dev-divergence"]["status"], "skip", probes["dev-divergence"])

    # -- dev-canon ----------------------------------------------------------- #

    def _broken_log(self) -> str:
        """A decision log with a duplicated number, which is red in every tree (`decisions`)."""
        import re  # noqa: PLC0415
        log = self.clone / "dev" / "decisions.md"
        self.assertTrue(log.is_file(), "the release must ship dev/decisions.md")
        text = log.read_text(encoding="utf-8")
        first = re.search(r"^### ADR-\d{3}:.*?(?=^### ADR-|\Z)", text, re.M | re.S)
        self.assertIsNotNone(first, "dev/decisions.md holds no `### ADR-NNN:` entry")
        return text.rstrip("\n") + "\n\n" + first.group(0)

    def test_dev_canon_fails_on_a_red_rule_of_the_releases_own_text(self):
        broken = {"dev/decisions.md": self._broken_log()}
        self._upstream(ships=broken)
        for rel, text in broken.items():
            _write(self.clone, rel, text)
        _git(self.clone, "commit", "-qam", "the release, which arrived broken")
        res, probes = self._probes()
        probe = probes["dev-canon"]
        self.assertEqual(probe["status"], "fail", probe)
        self.assertIn("decisions", probe["evidence"])
        self.assertEqual(res.returncode, 1, res.stdout)

    def _canon_warns(self, *names: str) -> None:
        probe = self._probes()[1]["dev-canon"]
        self.assertEqual(probe["status"], "warn", probe)
        for name in names:
            self.assertIn(name, probe["evidence"])

    def test_dev_canon_warns_on_an_edit_of_the_owners_and_names_the_file(self):
        self._upstream()
        _write(self.clone, "dev/decisions.md", self._broken_log())
        self._canon_warns("dev/decisions.md")
        _git(self.clone, "commit", "-qam", "my decision")
        self._canon_warns("dev/decisions.md")

    def test_dev_canon_warns_on_a_file_of_the_owners_at_an_engine_path(self):
        self._upstream()
        _write(self.clone, "dev/model.md", "# A model of mine\n")
        _git(self.clone, "commit", "-qam", "my model")
        self._canon_warns("dev/model.md")

    RETIRED = ("zettelkasten/_system/docs/CONVENTIONS.md", "zettelkasten/_system/docs/ENGINE_MAP.md")

    def _still_standing(self) -> None:
        """Retired documents that wait for their home; one holds a word the canon has banned."""
        for rel in self.RETIRED:
            _write(self.clone, rel, "# Rules\n\nA " + "fri" + "end runs the update.\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "the documents stay until their homes are here")

    def test_dev_canon_warns_while_retired_documents_wait_for_the_second_run(self):
        self._upstream()
        self._drop_dev()
        self._still_standing()
        self._canon_warns(*self.RETIRED, "dev/")

    def test_dev_canon_warns_beside_a_map_of_the_owners(self):
        """The record of what retired cannot be read there, so the documents stay."""
        self._upstream()
        _write(self.clone, "dev/map.md", "# A map of mine\n")
        self._still_standing()
        self._canon_warns(*self.RETIRED, "dev/map.md")
        _git(self.clone, "rm", "-rq", "dev")
        _write(self.clone, "dev/map.md", "# A map of mine\n")
        _git(self.clone, "add", "-A")
        _git(self.clone, "commit", "-qm", "between the runs only my map is there")
        self._canon_warns(*self.RETIRED, "dev/map.md")

    # -- the old-update-route shape: no dev/ --------------------------------- #

    def _drop_dev(self) -> None:
        _git(self.clone, "rm", "-rq", "dev")
        _git(self.clone, "commit", "-qm", "a ledgered clone on the old update text: dev/ never landed")

    def test_dev_divergence_skips_naming_the_gap_class_without_dev(self):
        self._upstream()
        self._drop_dev()
        _, probes = self._probes()
        probe = probes["dev-divergence"]
        self.assertEqual(probe["status"], "skip", probe)
        self.assertIn("new-engine-entries", probe["evidence"])

    def test_dev_canon_skips_without_dev(self):
        """No `dev/` to check is not a red canon: the gap is declared, not a failure."""
        self._upstream()
        self._drop_dev()
        _, probes = self._probes()
        self.assertEqual(probes["dev-canon"]["status"], "skip", probes["dev-canon"])

    def test_dev_probes_skip_without_dev_and_without_a_remote(self):
        self._drop_dev()
        _, probes = self._probes()
        self.assertEqual(probes["dev-canon"]["status"], "skip", probes["dev-canon"])
        self.assertEqual(probes["dev-divergence"]["status"], "skip", probes["dev-divergence"])

    def test_dev_probes_skip_on_a_clone_whose_manifest_predates_dev(self):
        """A clone from before `dev/` was an engine entry: no crash, no failure."""
        self._upstream()
        self._drop_dev()
        manifest = self.clone / ".engine-manifest.yml"
        manifest.write_text("".join(line for line in manifest.read_text(encoding="utf-8")
                                    .splitlines(keepends=True) if line.strip() != "- dev/"),
                            encoding="utf-8")
        _git(self.clone, "commit", "-qam", "an older manifest")
        _, probes = self._probes()
        for name in ("dev-canon", "dev-divergence"):
            self.assertEqual(probes[name]["status"], "skip", probes[name])


if __name__ == "__main__":
    unittest.main()
