"""The migration ledger merges by union, like every other append-only ledger.

`.engine-migrations.jsonl` sits at the clone root and every migration run
appends a line to its end. Two clones of one base that each run an update
(two machines, or a scheduled tick and an interactive session) append to the
same end of the same file, so a plain merge always conflicts, and a conflicted
rebase delivers nothing. `merge=union` in the shipped `.gitattributes` keeps
both sides' lines.

Asked of git itself (`git check-attr`, then a real merge in a temp repository
carrying the shipped `.gitattributes`), never of the file's text, so a pattern
that only looks right fails here. The ledger's name comes from
`lib.migrations.LEDGER_FILENAME`, the one place it is defined.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPO / "scripts"))

from lib.migrations import LEDGER_FILENAME  # noqa: E402

GITATTRIBUTES = _REPO / ".gitattributes"

# A state file that lint rewrites in place (it archives resolved candidates).
# Union on it would resurrect removed lines, so it must stay outside the block —
# the sibling that keeps the ledger line from being a blanket `*.jsonl` rule.
REWRITTEN_IN_PLACE = "zettelkasten/_system/state/principle-candidates.jsonl"


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
         "-c", "gc.auto=0", "-c", "user.email=t@t", "-c", "user.name=t",
         "-c", "init.defaultBranch=main", "-C", str(cwd), *args],
        capture_output=True, encoding="utf-8", env=env,
    )


def _write_lines(path: Path, *lines: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("".join(lines))


def _merge_attribute(repo: Path, path: str) -> str:
    result = _git(repo, "check-attr", "merge", "--", path)
    assert result.returncode == 0, result.stderr
    # `<path>: merge: <value>`
    return result.stdout.strip().rsplit(": ", 1)[-1]


@pytest.fixture()
def shipped_attributes_repo(tmp_path: Path) -> Path:
    """A fresh repository whose only attributes are the shipped `.gitattributes`."""
    repo = tmp_path / "clone"
    repo.mkdir()
    assert _git(repo, "init", "--quiet").returncode == 0
    shutil.copy2(GITATTRIBUTES, repo / ".gitattributes")
    return repo


def test_ledger_filename_is_a_root_path() -> None:
    """The attribute line is written for the clone root; a ledger that moved
    under a directory would silently fall outside it."""
    assert "/" not in LEDGER_FILENAME and "\\" not in LEDGER_FILENAME


def test_migration_ledger_merges_by_union(shipped_attributes_repo: Path) -> None:
    assert _merge_attribute(shipped_attributes_repo, LEDGER_FILENAME) == "union"


def test_ledger_rule_does_not_reach_a_file_rewritten_in_place(
        shipped_attributes_repo: Path) -> None:
    assert _merge_attribute(shipped_attributes_repo, REWRITTEN_IN_PLACE) == "unspecified"


def test_two_appended_ledgers_merge_without_conflict(shipped_attributes_repo: Path) -> None:
    repo = shipped_attributes_repo
    ledger = repo / LEDGER_FILENAME
    base_line = '{"id": "001", "outcome": "applied"}\n'
    _write_lines(ledger, base_line)
    assert _git(repo, "add", "-A").returncode == 0
    assert _git(repo, "commit", "--quiet", "-m", "base").returncode == 0

    assert _git(repo, "checkout", "--quiet", "-b", "other").returncode == 0
    other_line = '{"id": "002", "outcome": "applied", "host": "other"}\n'
    _write_lines(ledger, base_line, other_line)
    assert _git(repo, "commit", "--quiet", "-am", "other").returncode == 0

    assert _git(repo, "checkout", "--quiet", "main").returncode == 0
    this_line = '{"id": "002", "outcome": "applied", "host": "this"}\n'
    _write_lines(ledger, base_line, this_line)
    assert _git(repo, "commit", "--quiet", "-am", "this").returncode == 0

    merged = _git(repo, "merge", "--no-edit", "--quiet", "other")
    assert merged.returncode == 0, merged.stdout + merged.stderr
    lines = ledger.read_text(encoding="utf-8").splitlines(keepends=True)
    assert sorted(lines) == sorted([base_line, this_line, other_line])
