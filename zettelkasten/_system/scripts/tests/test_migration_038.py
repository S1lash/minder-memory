"""Integration tests for migration `038-people-lifecycle-backfill.sh` (SDD §16.1).

The migration writes nothing. While `people_backfill.py status --require-done`
fails it asks for `/minder:mem:lint --people-backfill` and exits non-zero, so
the next update asks again; once the backfill is done it exits 0.

Safety contract: every repository lives in a `TemporaryDirectory`; the engine
scripts are copied in, the base is synthetic.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

_THIS = Path(__file__).resolve()
_REPO_ROOT = _THIS.parents[4]
_MIGRATIONS = _REPO_ROOT / "scripts" / "migrations"
_SCRIPTS = _REPO_ROOT / "zettelkasten" / "_system" / "scripts"

MIGRATION = "038-people-lifecycle-backfill.sh"
ASK = "run /minder:mem:lint --people-backfill to finish the people backfill"


class Migration038Tests(unittest.TestCase):
    # Literal, not the module constant: the coverage gate reads this out of the
    # syntax tree and only recognises a string constant.
    NAME = "038-people-lifecycle-backfill.sh"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "repo"
        (self.root / "scripts" / "migrations").mkdir(parents=True)
        shutil.copy(_MIGRATIONS / MIGRATION, self.root / "scripts" / "migrations" / MIGRATION)
        shutil.copytree(_MIGRATIONS.parent / "lib", self.root / "scripts" / "lib")
        self.mig = self.root / "scripts" / "migrations" / MIGRATION
        scripts = self.root / "zettelkasten" / "_system" / "scripts"
        scripts.mkdir(parents=True)
        for path in _SCRIPTS.glob("*.py"):
            shutil.copy(path, scripts / path.name)
        (self.root / "zettelkasten" / "3_resources" / "people").mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", str(self.mig)], capture_output=True, text=True,
                              encoding="utf-8", cwd=str(self.root))

    def _snapshot(self) -> dict:
        base = self.root / "zettelkasten"
        return {p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(base.rglob("*"))
                if p.is_file() and "__pycache__" not in p.parts}

    def test_empty_base_applies(self):
        before = self._snapshot()
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn(ASK, res.stdout)
        self.assertEqual(self._snapshot(), before)

    def test_pending_requests_lint_backfill(self):
        state = self.root / "zettelkasten" / "_system" / "state"
        state.mkdir(parents=True)
        row = {"candidate_id": "cand-20260911-petya-01", "date": "2026-09-11",
               "captured_at": "2026-09-11T23:00:00Z", "name_as_transcribed": "Петя",
               "source": "plaud/2026-09-11T10:00:00Z", "note_id": "20260911-meeting-example",
               "quote": "Петя привёз плитку.", "role_hint": None, "related_people": [],
               "suggested_id": None, "high_importance_hint": False, "captured_by": "minder:mem:process"}
        with open(state / "people-candidates.jsonl", "w", encoding="utf-8", newline="") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        before = self._snapshot()
        for _ in range(2):
            res = self._run()
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn(ASK, res.stdout)
        self.assertEqual(self._snapshot(), before)

    def test_declared_kind_is_heal(self):
        head = self.mig.read_text(encoding="utf-8").splitlines()[:5]
        self.assertTrue(any("migration-kind: heal" in line for line in head),
                        f"no `# migration-kind: heal` header in:\n{head}")


if __name__ == "__main__":
    unittest.main()
