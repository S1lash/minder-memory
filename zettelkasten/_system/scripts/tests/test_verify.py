"""`scripts/verify.py` and the invariant registry `scripts/lib/invariants.py` (PRE-FLIGHT PR1-D1, PR1-D2).

One command runs every invariant of the engine; one registry declares them. The
registry is data: `INVARIANTS` (one row per invariant — `id`, `title`, `status`
`active`/`pending`, `pr`, `scope` `authoring`/`released`/`both`, `run` (an
adapter returning `Result(status, reason, details)`), `red_test`,
`release_phase` `none`/`pre-copy`/`assembled`, `fast`) and `PRINTS` (one row per
growth print — `id`, `subject`, `status`, `pr`, `provider`). `verify`,
`release_engine` and CI read it; nothing restates it.

Coverage:
- the exit rule: `0` when every applicable row is green; `1` on any red; else `2`
  on any could-not-run; red beats could-not-run and both are printed with their
  reasons; an adapter that raises could not run — "could not look" is never `0`
- `pending (PR n)` rows are listed with their PR and never run
- scope: on an authoring and on a released fixture tree each row runs or prints
  `not applicable here (authoring only)` / `(released only)`; a red row out of
  scope never reaches the exit code
- `--fast` skips the rows marked `fast: false`, prints `FAST — not closure
  evidence: skipped <ids>`, exits by the same rule; `--only` runs the named rows;
  `--list` runs nothing and shows every row with its PR, scope and red test;
  `--json` is one JSON document carrying the exit code and each row's status
- prints compare against `git merge-base HEAD origin/main` (never the tip), say
  `n/a — no origin/main` without that ref, `n/a — <subject> arrives in PR n` when
  pending, and never change the exit code
- `--local`: `n/a — not a maintainer clone` without `maintainer/`; with it, the
  private memory entries changed since the merge base, and the parked-lessons
  count `pending (PR 2)`
- the real registry: every row well formed; every active row has a `run` and a
  `red_test` node id that exists; every SDD §5.9 / §5.3.3 invariant has a row
  with its PR; the three checks that run elsewhere are declared as `elsewhere`;
  `--pr-draft` is listed `pending (PR 2)`
- `release_engine` reads its gates from the registry and names none itself:
  the pre-copy phase runs the active rows with `release_phase: pre-copy` over
  the source tree; the assembled phase runs every active `both`-scope row plus
  the `release_phase: assembled` rows over the assembled tree — `skeleton-leaks`,
  kind `elsewhere` (release only): `verify` never runs it, because in a user's
  clone owner overrides such as `*.local.yaml` are legitimate; the assembled
  tree has no git, and every row that phase runs reports ok or red there, never
  could-not-run; `--skip-gates` skips BOTH phases (the
  seed-contract gate builds through release with it, so anything less recurses);
  the old flag name, built below as `OLD_FLAG`, is gone everywhere
- the AC1 closure test: every row the SDD activates in PR 1 is active and green
  on the real tree — red until every PR 1 group has landed
- PR 2 (G1/G2): the rows PR 2 activates are active with PR 2, their gate
  script, scope and real-copy red test; `--list` shows them `active (PR 2)`;
  later rows stay pending; the PR 2 closure test runs them on the real tree

Interface the tests rely on (decisions recorded with the G2 findings):
- `verify.main(argv) -> int` (or `SystemExit`); `--root PATH` names the tree
  (sibling convention of `check_retirements.py`).
- `verify` and `release_engine` read `lib.invariants.INVARIANTS` / `PRINTS` at
  call time; a test replaces them (`_registry_rows.install`).
- An adapter is called `run(root)` with the tree's root; a print provider is
  called `provider(root, base)` with the merge-base commit id.
- Existing gates' row ids: `portability`, `personal-data`, `seed-contract`,
  `retirements`, `migration-coverage`, `pytest`.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS))

import _registry_rows as RR  # noqa: E402
from _registry_rows import COULD_NOT_RUN, GREEN, RED  # noqa: E402

REPO_ROOT = RR.REPO_ROOT
SCRIPTS = RR.SCRIPTS
PIPELINE_SCRIPTS = REPO_ROOT / "zettelkasten" / "_system" / "scripts"

MANIFEST = (
    "engine:\n"
    "  - shipped/\n"
    "template:\n"
    "  - seed/NOTE.template.md\n"
    "exclude:\n"
    "  - private/\n"
)


def _verify_module():
    import verify  # noqa: WPS433 — the module under test; ImportError until it exists

    return verify


def _tree(base: Path, kind: str) -> Path:
    """An authoring tree holds its strip-seed template source; a released tree the stripped file."""
    root = base / kind
    (root / "shipped").mkdir(parents=True)
    (root / "seed").mkdir()
    (root / ".engine-manifest.yml").write_text(MANIFEST, encoding="utf-8")
    (root / "shipped" / "tool.py").write_text("print('ok')\n", encoding="utf-8")
    name = "NOTE.template.md" if kind == "authoring" else "NOTE.md"
    (root / "seed" / name).write_text("# Note\n", encoding="utf-8")
    return root


@pytest.fixture
def authoring(tmp_path: Path) -> Path:
    return _tree(tmp_path, "authoring")


@pytest.fixture
def released(tmp_path: Path) -> Path:
    return _tree(tmp_path, "released")


def _run_verify(capsys, root: Path, *args: str) -> tuple[int, str, str]:
    verify = _verify_module()
    try:
        code = verify.main(["--root", str(root), *args])
    except SystemExit as exc:
        code = exc.code
    captured = capsys.readouterr()
    return (0 if code is None else code), captured.out, captured.err


def _lines_naming(output: str, row_id: str) -> list[str]:
    pattern = re.compile(rf"(?<![\w-]){re.escape(row_id)}(?![\w-])")
    return [ln for ln in output.splitlines() if pattern.search(ln)]


def _assert_row(output: str, row_id: str, token: str) -> None:
    lines = _lines_naming(output, row_id)
    assert lines, f"no line names `{row_id}`:\n{output}"
    assert any(token in ln for ln in lines), f"`{row_id}` not reported `{token}`:\n{output}"


def _boom(row_id: str):
    return AssertionError(f"{row_id} must not run")


# --------------------------------------------------------------------------- #
# The exit rule
# --------------------------------------------------------------------------- #

def test_all_green_exits_0_and_reports_ok(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN), RR.invariant("bravo", GREEN)])
    code, out, err = _run_verify(capsys, authoring)
    assert code == 0, out + err
    _assert_row(out + err, "alpha", "ok")
    _assert_row(out + err, "bravo", "ok")


def test_one_red_exits_1_and_prints_its_reason(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN),
                             RR.invariant("bravo", (RED, "bravo found the planted defect"))])
    code, out, err = _run_verify(capsys, authoring)
    assert code == 1, out + err
    _assert_row(out + err, "bravo", "RED")
    assert "bravo found the planted defect" in out + err


def test_could_not_run_exits_2_and_prints_its_reason(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN),
                             RR.invariant("charlie", (COULD_NOT_RUN, "history is shallow"))])
    code, out, err = _run_verify(capsys, authoring)
    assert code == 2, out + err
    _assert_row(out + err, "charlie", "could not run: history is shallow")


def test_red_beats_could_not_run_and_both_are_printed(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("bravo", (RED, "planted red")),
                             RR.invariant("charlie", (COULD_NOT_RUN, "no dependency"))])
    code, out, err = _run_verify(capsys, authoring)
    assert code == 1, out + err
    _assert_row(out + err, "bravo", "RED")
    _assert_row(out + err, "charlie", "could not run: no dependency")


def test_an_adapter_that_raises_could_not_run(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN),
                             RR.invariant("delta", RuntimeError("adapter blew up"))])
    code, out, err = _run_verify(capsys, authoring)
    assert code == 2, out + err
    _assert_row(out + err, "delta", "could not run")
    assert "adapter blew up" in out + err


def test_every_row_runs_even_after_a_red_one(capsys, monkeypatch, authoring) -> None:
    calls: list = []
    RR.install(monkeypatch, [RR.invariant("bravo", RED, calls=calls),
                             RR.invariant("alpha", GREEN, calls=calls)])
    code, _, _ = _run_verify(capsys, authoring)
    assert code == 1
    assert [c[0] for c in calls] == ["bravo", "alpha"]


def test_the_adapter_gets_the_tree_root(capsys, monkeypatch, authoring) -> None:
    calls: list = []
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN, calls=calls)])
    _run_verify(capsys, authoring)
    assert calls and Path(str(calls[0][1])).resolve() == authoring.resolve()


# --------------------------------------------------------------------------- #
# Pending rows
# --------------------------------------------------------------------------- #

def test_pending_rows_are_listed_with_their_pr_and_never_run(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [
        RR.invariant("alpha", GREEN),
        RR.invariant("echo", _boom("echo"), status="pending", pr=3),
        RR.invariant("foxtrot", None, status="pending", pr=6),
    ])
    code, out, err = _run_verify(capsys, authoring)
    assert code == 0, out + err
    _assert_row(out + err, "echo", "pending (PR 3)")
    _assert_row(out + err, "foxtrot", "pending (PR 6)")


# --------------------------------------------------------------------------- #
# Scope
# --------------------------------------------------------------------------- #

def _scoped_rows(calls: list, outcome_for_authoring=GREEN):
    return [
        RR.invariant("auth-only", outcome_for_authoring, scope="authoring", calls=calls),
        RR.invariant("rel-only", GREEN, scope="released", calls=calls),
        RR.invariant("everywhere", GREEN, scope="both", calls=calls),
    ]


def test_authoring_tree_runs_authoring_and_both_rows(capsys, monkeypatch, authoring) -> None:
    calls: list = []
    RR.install(monkeypatch, _scoped_rows(calls))
    code, out, err = _run_verify(capsys, authoring)
    assert code == 0, out + err
    assert sorted(c[0] for c in calls) == ["auth-only", "everywhere"]
    _assert_row(out + err, "rel-only", "not applicable here (released only)")


def test_released_tree_runs_released_and_both_rows(capsys, monkeypatch, released) -> None:
    calls: list = []
    RR.install(monkeypatch, _scoped_rows(calls))
    code, out, err = _run_verify(capsys, released)
    assert code == 0, out + err
    assert sorted(c[0] for c in calls) == ["everywhere", "rel-only"]
    _assert_row(out + err, "auth-only", "not applicable here (authoring only)")


def test_a_red_row_out_of_scope_never_reaches_the_exit_code(capsys, monkeypatch, released) -> None:
    calls: list = []
    RR.install(monkeypatch, _scoped_rows(calls, outcome_for_authoring=RED))
    code, out, err = _run_verify(capsys, released)
    assert code == 0, out + err
    assert "auth-only" not in [c[0] for c in calls]


def test_the_same_red_row_in_scope_fails(capsys, monkeypatch, authoring) -> None:
    calls: list = []
    RR.install(monkeypatch, _scoped_rows(calls, outcome_for_authoring=RED))
    code, out, err = _run_verify(capsys, authoring)
    assert code == 1, out + err
    _assert_row(out + err, "auth-only", "RED")


# --------------------------------------------------------------------------- #
# --fast, --only, --list, --json
# --------------------------------------------------------------------------- #

FAST_BANNER = "FAST — not closure evidence: skipped"


def test_fast_skips_slow_rows_and_says_which(capsys, monkeypatch, authoring) -> None:
    calls: list = []
    RR.install(monkeypatch, [
        RR.invariant("quick", GREEN, fast=True, calls=calls),
        RR.invariant("slow-one", RED, fast=False, calls=calls),
        RR.invariant("slow-two", GREEN, fast=False, calls=calls),
    ])
    code, out, err = _run_verify(capsys, authoring, "--fast")
    assert code == 0, out + err
    assert [c[0] for c in calls] == ["quick"]
    banner = [ln for ln in (out + err).splitlines() if FAST_BANNER in ln]
    assert banner, out + err
    assert "slow-one" in banner[0] and "slow-two" in banner[0]
    assert "quick" not in banner[0].split("skipped", 1)[1]


def test_fast_exits_by_the_same_rule(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("quick", RED, fast=True),
                             RR.invariant("slow-one", GREEN, fast=False)])
    code, out, err = _run_verify(capsys, authoring, "--fast")
    assert code == 1, out + err


def test_the_full_run_has_no_fast_banner(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("quick", GREEN),
                             RR.invariant("slow-one", GREEN, fast=False)])
    code, out, err = _run_verify(capsys, authoring)
    assert code == 0
    assert FAST_BANNER not in out + err


def test_only_runs_the_named_rows(capsys, monkeypatch, authoring) -> None:
    calls: list = []
    RR.install(monkeypatch, [
        RR.invariant("alpha", GREEN, calls=calls),
        RR.invariant("bravo", RED, calls=calls),
        RR.invariant("charlie", GREEN, calls=calls),
    ])
    code, out, err = _run_verify(capsys, authoring, "--only", "alpha,charlie")
    assert code == 0, out + err
    assert sorted(c[0] for c in calls) == ["alpha", "charlie"]


def test_only_a_red_row_fails(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN), RR.invariant("bravo", RED)])
    code, out, err = _run_verify(capsys, authoring, "--only", "bravo")
    assert code == 1, out + err


def test_only_an_unknown_id_refuses_and_names_it(capsys, monkeypatch, authoring) -> None:
    calls: list = []
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN, calls=calls)])
    code, out, err = _run_verify(capsys, authoring, "--only", "no-such-row")
    assert code == 2, out + err
    assert "no-such-row" in out + err
    assert calls == []


def test_list_runs_nothing_and_shows_every_row(capsys, monkeypatch, authoring) -> None:
    RR.install(monkeypatch, [
        RR.invariant("alpha", _boom("alpha"), scope="authoring",
                     red_test="tests/test_verify_red.py::test_red_alpha"),
        RR.invariant("echo", _boom("echo"), status="pending", pr=4),
    ])
    code, out, err = _run_verify(capsys, authoring, "--list")
    assert code == 0, out + err
    alpha = "\n".join(_lines_naming(out, "alpha"))
    assert "authoring" in alpha
    assert "tests/test_verify_red.py::test_red_alpha" in out
    _assert_row(out, "echo", "pending (PR 4)")


def test_json_is_one_document_with_the_exit_code_and_each_status(capsys, monkeypatch,
                                                                authoring) -> None:
    RR.install(monkeypatch, [
        RR.invariant("alpha", GREEN),
        RR.invariant("bravo", (RED, "planted")),
        RR.invariant("charlie", (COULD_NOT_RUN, "cannot look")),
        RR.invariant("auth-only", GREEN, scope="released"),
        RR.invariant("echo", None, status="pending", pr=5),
    ])
    code, out, _ = _run_verify(capsys, authoring, "--json")
    assert code == 1
    doc = json.loads(out)
    assert doc["exit"] == 1
    by_id = {entry["id"]: entry for entry in doc["invariants"]}
    assert by_id["alpha"]["status"] == "green"
    assert by_id["bravo"]["status"] == "red"
    assert by_id["bravo"]["reason"] == "planted"
    assert by_id["charlie"]["status"] == "could_not_run"
    assert by_id["charlie"]["reason"] == "cannot look"
    assert by_id["auth-only"]["status"] == "not_applicable"
    assert by_id["echo"]["status"] == "pending"
    assert by_id["echo"]["pr"] == 5
    assert isinstance(doc["prints"], list)


# --------------------------------------------------------------------------- #
# Prints
# --------------------------------------------------------------------------- #

def _git(root: Path, *args: str, env: dict | None = None) -> str:
    full_env = {k: v for k, v in os.environ.items()
                if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    full_env.update(env or {})
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
         "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root), *args],
        capture_output=True, encoding="utf-8", check=True, env=full_env,
    ).stdout.strip()


BASE_DATE = "2026-01-01T00:00:00+0000"


def _repo_with_moved_tip(tmp_path: Path) -> tuple[Path, str, str]:
    """HEAD branched from c0; `origin/main` has since moved to c2. Returns (root, c0, c2)."""
    root = _tree(tmp_path, "authoring")
    _git(root, "init", "--quiet")
    dated = {"GIT_AUTHOR_DATE": BASE_DATE, "GIT_COMMITTER_DATE": BASE_DATE}
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "c0", env=dated)
    c0 = _git(root, "rev-parse", "HEAD")
    (root / "shipped" / "later.py").write_text("x = 2\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "c2 on main")
    c2 = _git(root, "rev-parse", "HEAD")
    _git(root, "update-ref", "refs/remotes/origin/main", c2)
    _git(root, "checkout", "--quiet", "-b", "feature", c0)
    (root / "shipped" / "mine.py").write_text("x = 1\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "c1 on the feature")
    return root, c0, c2


def test_prints_compare_against_the_merge_base_not_the_tip(capsys, monkeypatch, tmp_path) -> None:
    root, c0, c2 = _repo_with_moved_tip(tmp_path)
    seen: list = []

    def provider(tree_root, base):
        seen.append(str(base))
        return "size grew by 7 B"

    RR.install(monkeypatch, [RR.invariant("alpha", GREEN)],
               [RR.print_row("p-size", provider)])
    code, out, err = _run_verify(capsys, root)
    assert code == 0, out + err
    assert seen, "the print provider was never called"
    assert c0.startswith(seen[0]) and len(seen[0]) >= 7, (seen, c0)
    assert not c2.startswith(seen[0])
    _assert_row(out + err, "p-size", "size grew by 7 B")


def test_prints_say_na_without_origin_main_and_invariants_still_run(capsys, monkeypatch,
                                                                    tmp_path) -> None:
    root = _tree(tmp_path, "authoring")
    _git(root, "init", "--quiet")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "only commit")
    calls: list = []
    provided: list = []
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN, calls=calls)],
               [RR.print_row("p-size", lambda *a: provided.append(a) or "value")])
    code, out, err = _run_verify(capsys, root)
    assert code == 0, out + err
    assert [c[0] for c in calls] == ["alpha"]
    assert provided == []
    _assert_row(out + err, "p-size", "n/a — no origin/main")


def test_a_pending_print_names_the_pr_its_subject_arrives_in(capsys, monkeypatch,
                                                             tmp_path) -> None:
    root, _, _ = _repo_with_moved_tip(tmp_path)
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN)],
               [RR.print_row("p-lessons", None, status="pending", pr=2,
                             subject="maintainer/lessons.md")])
    code, out, err = _run_verify(capsys, root)
    assert code == 0, out + err
    _assert_row(out + err, "p-lessons", "n/a — maintainer/lessons.md arrives in PR 2")


def test_a_print_that_raises_never_changes_the_exit_code(capsys, monkeypatch, tmp_path) -> None:
    root, _, _ = _repo_with_moved_tip(tmp_path)

    def provider(tree_root, base):
        raise RuntimeError("provider failed")

    RR.install(monkeypatch, [RR.invariant("alpha", GREEN)], [RR.print_row("p-size", provider)])
    code, out, err = _run_verify(capsys, root)
    assert code == 0, out + err
    assert _lines_naming(out + err, "p-size")


def test_prints_never_turn_a_red_run_green(capsys, monkeypatch, tmp_path) -> None:
    root, _, _ = _repo_with_moved_tip(tmp_path)
    RR.install(monkeypatch, [RR.invariant("bravo", RED)],
               [RR.print_row("p-size", lambda tree_root, base: "unchanged")])
    code, out, err = _run_verify(capsys, root)
    assert code == 1, out + err


# --------------------------------------------------------------------------- #
# --local
# --------------------------------------------------------------------------- #

def test_local_without_maintainer_is_not_applicable(capsys, monkeypatch, tmp_path) -> None:
    root, _, _ = _repo_with_moved_tip(tmp_path)
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN)], prints=None)
    code, out, err = _run_verify(capsys, root, "--local")
    assert code == 0, out + err
    assert "n/a — not a maintainer clone" in out + err


PARKED_LESSONS = """\
# Parked lessons

## Format

```markdown
### <one line: what to do or not do>

- **Case:** what happened.
```

## Entries

### Fetch before a full run

- **Case:** a stale base hid a conflict.

### Name the mirror's generator

- **Case:** a hand edit drifted.
"""


def _claude_slugs(path: Path) -> set[str]:
    """Claude keys a project directory by its path with separators replaced by `-`.

    Both spellings of `_` are planted so the test pins the lookup, not the
    character class of a temp-directory name.
    """
    text = str(path)
    return {re.sub(r"[^A-Za-z0-9]", "-", text), re.sub(r"[^A-Za-z0-9_]", "-", text)}


def test_local_lists_memory_changed_since_the_merge_base(capsys, monkeypatch, tmp_path) -> None:
    root, _, _ = _repo_with_moved_tip(tmp_path)
    (root / "maintainer").mkdir()
    (root / "maintainer" / "MAINTAINER.md").write_text("# Maintainer\n", encoding="utf-8")
    config = tmp_path / "claude-config"
    for slug in _claude_slugs(root.resolve()):
        memory = config / "projects" / slug / "memory"
        memory.mkdir(parents=True)
        old = memory / "older_than_the_base.md"
        old.write_text("old\n", encoding="utf-8")
        before_base = time.mktime((2025, 6, 1, 0, 0, 0, 0, 0, -1))
        os.utime(old, (before_base, before_base))
        (memory / "written_after_the_base.md").write_text("new\n", encoding="utf-8")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    # Two parked entries; the format's example inside a fence is not one (R16, R17).
    (root / "maintainer" / "lessons.md").write_text(PARKED_LESSONS, encoding="utf-8")
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN)], prints=None)
    code, out, err = _run_verify(capsys, root, "--local")
    assert code == 0, out + err
    assert "not a maintainer clone" not in out + err
    assert "written_after_the_base" in out + err
    assert "older_than_the_base" not in out + err
    lessons = _lines_naming(out + err, "parked-lessons")
    assert lessons, out + err
    assert not any("pending" in ln or "n/a" in ln for ln in lessons), lessons
    assert any(re.search(r"(?<![\w.])2(?![\w.])", ln) for ln in lessons), lessons


# --------------------------------------------------------------------------- #
# The real registry
# --------------------------------------------------------------------------- #

def _real_rows():
    return list(RR.invariants().INVARIANTS)


def _is_elsewhere(row) -> bool:
    return getattr(row, "kind", None) == "elsewhere"


def _row_text(row) -> str:
    values = dataclasses_values(row)
    return " ".join(str(v) for v in values if isinstance(v, str))


def dataclasses_values(row) -> list:
    import dataclasses

    if dataclasses.is_dataclass(row):
        return [getattr(row, f.name) for f in dataclasses.fields(row)]
    if hasattr(row, "_asdict"):
        return list(row._asdict().values())
    return list(vars(row).values())


def _by_id() -> dict:
    return {row.id: row for row in _real_rows()}


def test_registry_ids_are_unique() -> None:
    ids = [row.id for row in _real_rows()]
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)


def test_registry_rows_are_well_formed() -> None:
    for row in _real_rows():
        if _is_elsewhere(row):
            continue
        assert row.status in ("active", "pending"), row
        assert isinstance(row.pr, int) and 1 <= row.pr <= 7, row
        assert row.scope in ("authoring", "released", "both"), row
        assert row.release_phase in ("none", "pre-copy", "assembled"), row
        assert isinstance(row.fast, bool), row
        assert isinstance(row.title, str) and row.title.strip(), row
        if row.status == "active":
            assert callable(row.run), f"active row {row.id} has no adapter"
        else:
            assert row.run is None, f"pending row {row.id} carries an adapter"


def _resolve_node_id(node_id: str) -> bool:
    path_part, _, rest = node_id.partition("::")
    names = [re.sub(r"\[.*\]$", "", n) for n in rest.split("::") if n]
    if not names:
        return False
    for base in (REPO_ROOT, PIPELINE_SCRIPTS):
        candidate = base / path_part
        if not candidate.is_file():
            continue
        tree = ast.parse(candidate.read_text(encoding="utf-8"))
        scope = tree.body
        for i, name in enumerate(names):
            match = next((n for n in scope if isinstance(
                n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name), None)
            if match is None:
                break
            if i == len(names) - 1:
                return isinstance(match, (ast.FunctionDef, ast.AsyncFunctionDef))
            scope = match.body
    return False


def test_every_active_row_names_a_red_test_that_exists() -> None:
    missing = []
    for row in _real_rows():
        if _is_elsewhere(row) or row.status != "active":
            continue
        if not row.red_test or not _resolve_node_id(row.red_test):
            missing.append(f"{row.id}: {row.red_test!r}")
    assert not missing, "active rows without an existing red test:\n" + "\n".join(missing)


def test_the_node_id_resolver_rejects_a_missing_test() -> None:
    assert _resolve_node_id("tests/test_verify.py::test_registry_ids_are_unique")
    assert not _resolve_node_id("tests/test_verify.py::test_that_does_not_exist")
    assert not _resolve_node_id("tests/no_such_module.py::test_x")


# The rows G2 activates, with the fields the spec fixes for them (PR1-D1, PR1-D2).
G2_ACTIVE = {
    "portability": {"scope": "both", "release_phase": "pre-copy", "fast": True},
    "personal-data": {"scope": "both", "release_phase": "pre-copy", "fast": True},
    "retirements": {"scope": "authoring", "release_phase": "pre-copy", "fast": True},
    "migration-coverage": {"scope": "authoring", "release_phase": "pre-copy", "fast": True},
    "seed-contract": {"scope": "authoring", "release_phase": "pre-copy", "fast": True},
    # Kept in the edit loop: see «--fast keeps the maintainer suite's tests» below.
    "maintainer-tests": {"scope": "authoring", "release_phase": "none", "fast": True},
    "pytest": {"scope": "authoring", "release_phase": "none", "fast": False},
    "constitution-placeholders": {"scope": "authoring", "release_phase": "none", "fast": True},
    "regen-smoke": {"scope": "authoring", "release_phase": "none", "fast": False},
}


def test_skeleton_leaks_runs_only_in_release() -> None:
    row = _by_id().get("skeleton-leaks")
    assert row is not None, "no registry row `skeleton-leaks`"
    assert _is_elsewhere(row), "skeleton-leaks must be kind `elsewhere` (release only)"
    assert row.release_phase == "assembled"
    assert callable(row.run), "release's assembled phase needs its adapter"
    assert "release" in _row_text(row)


@pytest.mark.parametrize("kind", ["authoring", "released"])
def test_verify_never_runs_skeleton_leaks(kind, capsys, monkeypatch, tmp_path) -> None:
    calls: list = []
    real = _by_id()["skeleton-leaks"]
    recorded = RR._derive(real, {"run": lambda root, *a, **k: calls.append(root) or RR.result(RED, "x")})
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN), recorded])
    code, out, err = _run_verify(capsys, _tree(tmp_path, kind))
    assert code == 0, out + err
    assert calls == []


def test_every_active_row_proves_itself_in_a_real_copy() -> None:
    """AC2: each active row's red test is its real-copy test in test_verify_red.py.

    `pytest` is the one exception: a real-copy red test would run the whole suite
    twice and recurse into test_verify_red; its red test is the adapter test.
    """
    elsewhere_tests = []
    for row in _real_rows():
        if _is_elsewhere(row) or row.status != "active" or row.id == "pytest":
            continue
        if not str(row.red_test).startswith("tests/test_verify_red.py::"):
            elsewhere_tests.append(f"{row.id}: {row.red_test}")
    assert not elsewhere_tests, "\n".join(elsewhere_tests)


@pytest.mark.parametrize("row_id", sorted(G2_ACTIVE))
def test_g2_rows_are_active_with_their_declared_fields(row_id: str) -> None:
    row = _by_id().get(row_id)
    assert row is not None, f"no registry row `{row_id}`"
    assert row.status == "active" and row.pr == 1
    for field, value in G2_ACTIVE[row_id].items():
        assert getattr(row, field) == value, (row_id, field, getattr(row, field))


# Every invariant of SDD §5.9 and §5.3.3, with the PR that activates it. The ids
# the spec names are used as named; the rest are the G2 proposal (findings).
PR1_ROWS = [
    "portability", "personal-data", "seed-contract", "retirements", "migration-coverage",
    "pytest", "maintainer-tests", "constitution-placeholders", "regen-smoke",
    "skills-discovery", "skill-set-source", "legacy-skill-catalog", "ticks-skills", "lenses",
    "sources", "gates-verify-ci", "manifest-completeness", "registry-headers", "concept-types",
    "telemetry-ids", "template-live", "glossary", "contract-anchors", "codex-chain",
    "tracked-secrets", "spec-history",
]


@pytest.mark.parametrize("row_id", PR1_ROWS)
def test_every_pr1_invariant_has_a_row(row_id: str) -> None:
    row = _by_id().get(row_id)
    assert row is not None, f"SDD invariant `{row_id}` has no registry row"
    assert row.pr == 1, (row_id, row.pr)


def test_no_invariant_is_left_pending() -> None:
    assert _by_id()["skills-agents"].status == "active"
    assert [row.id for row in _by_id().values() if row.status == "pending"] == []


@pytest.mark.parametrize("row_id", ["portability-bare-python", "runtimes-table", "global-table",
                                    "stale-stamps"])
def test_every_invariant_of_the_installer_is_active(row_id: str) -> None:
    row = _by_id().get(row_id)
    assert row is not None, f"SDD invariant `{row_id}` has no registry row"
    assert row.status == "active", (row_id, row.status)


@pytest.mark.parametrize("row_id", ["write-territory", "registry-completeness", "telemetry-ids-guard",
                                    "sources-routing", "skill-loads"])
def test_the_rows_of_the_contract_tables_are_active(row_id: str) -> None:
    row = _by_id().get(row_id)
    assert row is not None, f"SDD invariant `{row_id}` has no registry row"
    assert row.status == "active", (row_id, row.status)


@pytest.mark.parametrize("row_id", ["moved-forwarders", "published-interfaces"])
def test_the_rows_of_the_moved_names_are_active(row_id: str) -> None:
    row = _by_id().get(row_id)
    assert row is not None, f"SDD invariant `{row_id}` has no registry row"
    assert (row.status, row.script) == ("active", "scripts/check_composition.py"), row


# The rows PR 2 activates (PRE-FLIGHT §3.6 gates, PR2-D11, PR2-D12, PR2-D1), with the
# gate script each row runs and its scope. The canon rows run `check_canon.py` with
# the rule of the same subject (canon-dev-paths ↔ dev-references, canon-not-here ↔
# owns-not-here, canon-kind-coverage ↔ kind-coverage, canon-review-checks ↔
# review-bijection, canon-hot-facts ↔ hot-facts, canon-decisions ↔ decisions,
# canon-write-zones ↔ write-zones); the two composition rows run
# `check_composition.py` (SDD §5.9).
PR2_ROWS = {
    "canon-dev-paths": ("scripts/check_canon.py", "both"),
    "canon-not-here": ("scripts/check_canon.py", "both"),
    "canon-kind-coverage": ("scripts/check_canon.py", "both"),
    "canon-review-checks": ("scripts/check_canon.py", "both"),
    "canon-hot-facts": ("scripts/check_canon.py", "both"),
    "canon-decisions": ("scripts/check_canon.py", "both"),
    "canon-write-zones": ("scripts/check_canon.py", "both"),
    "skills-maintainer-class": ("scripts/check_composition.py", "authoring"),
    "docs-reachable": ("scripts/check_composition.py", "both"),
    "retired-doc-homes": ("scripts/check_composition.py", "both"),
}


@pytest.mark.parametrize("row_id", sorted(PR2_ROWS))
def test_every_pr2_row_is_active_with_its_gate_scope_and_red_test(row_id: str) -> None:
    """[G1 / G2] The PR 1 rows that flip from pending to active in PR 2."""
    row = _by_id().get(row_id)
    assert row is not None, f"no registry row `{row_id}`"
    script, scope = PR2_ROWS[row_id]
    assert row.status == "active" and row.pr == 2, (row_id, row.status, row.pr)
    assert callable(row.run), f"{row_id} has no adapter"
    assert row.scope == scope, (row_id, row.scope)
    assert row.script == script, (row_id, row.script)
    assert row.release_phase == "none", (row_id, row.release_phase)
    assert row.fast is True, row_id
    assert row.red_test == "tests/test_verify_red.py::test_red_" + row_id.replace("-", "_"), \
        (row_id, row.red_test)


def test_real_list_shows_every_pr2_row_active() -> None:
    """`verify --list`: each PR 2 row reads `active (PR 2)`, none `pending (PR 2)`."""
    result = _verify_cli("--list")
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    for row_id in PR2_ROWS:
        lines = _lines_naming(output, row_id)
        assert lines, f"`--list` omits {row_id}"
        assert any("active (PR 2)" in ln for ln in lines), (row_id, lines)
        assert not any("pending (PR 2)" in ln for ln in lines), (row_id, lines)


def test_closure_every_pr2_row_is_green_on_the_real_tree() -> None:
    """[end state · PR 2 closure, AC1] every PR 2 row active and green on the real tree.

    Red until every PR 2 group has landed: the canon rows need `dev/` (G4) and the
    new `AGENTS.md` (G6),
    `skills-maintainer-class` the review skill (G7).
    """
    from lib.manifest import is_authoring_tree, load_manifest

    if not is_authoring_tree(REPO_ROOT, load_manifest(REPO_ROOT)):
        pytest.skip("released clone: the PR 2 closure is about the authoring tree")
    rows = _by_id()
    inactive = [i for i in PR2_ROWS if i not in rows or rows[i].status != "active"]
    assert not inactive, f"PR 2 rows not active yet: {inactive}"
    result = _verify_cli("--only", ",".join(sorted(PR2_ROWS)), timeout=1800)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("where", ["check_update.py", "identity_audit.py", "fleet"])
def test_checks_that_run_elsewhere_are_declared(where: str) -> None:
    elsewhere = [row for row in _real_rows() if _is_elsewhere(row)]
    assert any(where in _row_text(row) for row in elsewhere), \
        f"no `elsewhere` row declares where {where} runs"


def test_print_rows_are_well_formed() -> None:
    prints = list(RR.invariants().PRINTS)
    assert prints, "the registry declares no growth print"
    ids = [p.id for p in prints]
    assert len(ids) == len(set(ids))
    for p in prints:
        assert p.status in ("active", "pending"), p
        assert isinstance(p.pr, int) and 1 <= p.pr <= 7, p
        assert isinstance(p.subject, str) and p.subject.strip(), p
        if p.status == "active":
            assert callable(p.provider), p


def _verify_cli(*args: str, timeout: int = 300) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "MINDER_MEMORY_BASE"}
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "verify.py"), *args],
        cwd=str(REPO_ROOT), capture_output=True, encoding="utf-8", errors="replace",
        timeout=timeout, env=env,
    )


def test_real_list_shows_every_row_and_pr_draft_active() -> None:
    """R17: from PR 2 `--pr-draft` is a live option, listed without `pending`."""
    result = _verify_cli("--list")
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    for row in _real_rows():
        assert _lines_naming(output, row.id), f"`--list` omits {row.id}"
    draft = [ln for ln in output.splitlines() if "pr-draft" in ln]
    assert draft, output
    assert not any("pending" in ln for ln in draft), draft


def test_real_constitution_placeholders_is_green() -> None:
    result = _verify_cli("--only", "constitution-placeholders")
    assert result.returncode == 0, result.stdout + result.stderr


# --------------------------------------------------------------------------- #
# release_engine reads its gates from the registry
# --------------------------------------------------------------------------- #

OLD_FLAG = "--skip-" + "lint"


def _release(monkeypatch, capsys, *args: str) -> tuple[int, str]:
    import release_engine

    monkeypatch.setattr(sys, "argv", ["release_engine.py", *args])
    try:
        code = release_engine.main()
    except SystemExit as exc:
        code = exc.code
    captured = capsys.readouterr()
    return (0 if code is None else code), captured.out + captured.err


def _files_under(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


def test_release_aborts_before_copying_on_a_red_pre_copy_row(monkeypatch, capsys,
                                                              tmp_path) -> None:
    calls: list = []
    RR.install(monkeypatch, [
        RR.invariant("pre-red", (RED, "pre-copy planted"), scope="authoring",
                     release_phase="pre-copy", calls=calls),
        RR.invariant("after", GREEN, scope="released", release_phase="assembled", calls=calls),
        RR.invariant("shipped-everywhere", GREEN, scope="both", calls=calls),
    ])
    target = tmp_path / "skeleton"
    code, output = _release(monkeypatch, capsys, "--target", str(target))
    assert code != 0, output
    assert _files_under(target) == []
    assert [c[0] for c in calls] == ["pre-red"]
    assert Path(str(calls[0][1])).resolve() == REPO_ROOT.resolve()
    assert "pre-copy planted" in output


def test_release_aborts_when_a_pre_copy_row_could_not_run(monkeypatch, capsys,
                                                           tmp_path) -> None:
    RR.install(monkeypatch, [
        RR.invariant("pre-blind", (COULD_NOT_RUN, "missing dependency"), scope="authoring",
                     release_phase="pre-copy"),
    ])
    target = tmp_path / "skeleton"
    code, output = _release(monkeypatch, capsys, "--target", str(target))
    assert code != 0, output
    assert _files_under(target) == []


def test_release_runs_assembled_rows_on_the_assembled_tree(monkeypatch, capsys,
                                                           tmp_path) -> None:
    calls: list = []
    RR.install(monkeypatch, [
        RR.invariant("pre-green", GREEN, scope="authoring", release_phase="pre-copy", calls=calls),
        RR.invariant("after-red", (RED, "assembled planted"), scope="released",
                     release_phase="assembled", calls=calls),
    ])
    target = tmp_path / "skeleton"
    code, output = _release(monkeypatch, capsys, "--target", str(target))
    assert code != 0, output
    assert [c[0] for c in calls] == ["pre-green", "after-red"]
    assert Path(str(calls[1][1])).resolve() == target.resolve()
    assert "assembled planted" in output


def test_release_runs_only_active_release_rows(monkeypatch, capsys, tmp_path) -> None:
    calls: list = []
    RR.install(monkeypatch, [
        RR.invariant("pre-green", GREEN, scope="authoring", release_phase="pre-copy",
                     calls=calls),
        RR.invariant("pre-pending", _boom("pre-pending"), status="pending", pr=7,
                     scope="authoring", release_phase="pre-copy", calls=calls),
        RR.invariant("authoring-only", RED, scope="authoring", release_phase="none",
                     calls=calls),
        RR.invariant("after-green", GREEN, scope="released", release_phase="assembled",
                     calls=calls),
    ])
    target = tmp_path / "skeleton"
    code, output = _release(monkeypatch, capsys, "--target", str(target))
    assert code == 0, output
    assert [c[0] for c in calls] == ["pre-green", "after-green"]
    assert _files_under(target)


def test_assembled_phase_runs_every_both_scope_row_over_the_assembled_tree(monkeypatch, capsys,
                                                                         tmp_path) -> None:
    calls: list = []
    RR.install(monkeypatch, [
        RR.invariant("pre-green", GREEN, scope="authoring", release_phase="pre-copy",
                     calls=calls),
        RR.invariant("everywhere-none", GREEN, scope="both", release_phase="none", calls=calls),
        RR.invariant("pending-both", _boom("pending-both"), status="pending", pr=2,
                     scope="both", calls=calls),
        RR.invariant("leaks", GREEN, scope="released", release_phase="assembled", calls=calls),
    ])
    target = tmp_path / "skeleton"
    code, output = _release(monkeypatch, capsys, "--target", str(target))
    assert code == 0, output
    on_target = {c[0] for c in calls if Path(str(c[1])).resolve() == target.resolve()}
    assert on_target == {"everywhere-none", "leaks"}
    assert "pending-both" not in [c[0] for c in calls]


def test_a_red_both_scope_row_on_the_assembled_tree_aborts_the_release(monkeypatch, capsys,
                                                                      tmp_path) -> None:
    RR.install(monkeypatch, [
        RR.invariant("everywhere-red", lambda root: RR.result(RED, "assembled tree planted"),
                     scope="both", release_phase="none"),
    ])
    code, output = _release(monkeypatch, capsys, "--target", str(tmp_path / "skeleton"))
    assert code != 0, output
    assert "assembled tree planted" in output


def test_skip_gates_runs_neither_phase(monkeypatch, capsys, tmp_path) -> None:
    calls: list = []
    RR.install(monkeypatch, [
        RR.invariant("pre-red", RED, scope="authoring", release_phase="pre-copy", calls=calls),
        RR.invariant("everywhere-red", RED, scope="both", calls=calls),
        RR.invariant("leaks-red", RED, scope="released", release_phase="assembled", calls=calls),
    ])
    target = tmp_path / "skeleton"
    code, output = _release(monkeypatch, capsys, "--target", str(target), "--skip-gates")
    assert code == 0, output
    assert calls == []
    assert _files_under(target)


def test_the_old_skip_flag_is_gone(monkeypatch, capsys, tmp_path) -> None:
    code, _ = _release(monkeypatch, capsys, "--target", str(tmp_path / "skeleton"),
                       "--dry-run", OLD_FLAG)
    assert code == 2  # argparse refuses an unknown option


def test_real_release_gate_lists_come_from_the_registry() -> None:
    active = [r for r in _real_rows() if not _is_elsewhere(r) and r.status == "active"]
    pre_copy = {r.id for r in active if r.release_phase == "pre-copy"}
    assembled = {r.id for r in _real_rows()
                 if r.release_phase == "assembled" and callable(getattr(r, "run", None))}
    assert pre_copy == {"personal-data", "portability", "retirements", "migration-coverage",
                        "seed-contract"}
    # PR2-D16: the release-only gate that keeps maintainer-only skills out of a release.
    assert assembled == {"skeleton-leaks", "maintainer-only-not-shipped"}


GATE_SCRIPTS = ("check_no_personal_data.py", "check_portability.py", "check_retirements.py",
                "check_migration_coverage.py")


def test_release_engine_names_no_gate_itself() -> None:
    source = (SCRIPTS / "release_engine.py").read_text(encoding="utf-8")
    named = [g for g in GATE_SCRIPTS if g in source]
    assert named == [], f"release_engine.py still names gates it should read from the registry: {named}"


def test_no_caller_uses_the_old_flag() -> None:
    hits = []
    for root in (SCRIPTS, PIPELINE_SCRIPTS, REPO_ROOT / "maintainer", REPO_ROOT / "docs",
                 REPO_ROOT / "integrations", REPO_ROOT / ".github"):
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in (".py", ".sh", ".md", ".yml", ".yaml"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if OLD_FLAG in text:
                hits.append(path.relative_to(REPO_ROOT).as_posix())
    assert hits == [], hits


def test_seed_contract_builds_with_skip_gates() -> None:
    source = (SCRIPTS / "check_seed_contract.py").read_text(encoding="utf-8")
    assert "--skip-gates" in source


# --------------------------------------------------------------------------- #
# AC1 CLOSURE TEST — red until every PR 1 group has landed
# --------------------------------------------------------------------------- #

def test_closure_ac1_every_pr1_row_is_active_and_green_on_the_real_tree() -> None:
    """PRE-FLIGHT AC1: every row the SDD activates in PR 1 is active, and `verify` is
    green over all of them on the real tree.

    This is the PR's closure test, not a G2 test: it stays red while any PR 1
    group is still to land, and turns green only when the last one does. The
    `pytest` row is left out of the run because this test is itself inside that
    row (running it here would recurse); the full `verify` run of the closure
    evidence covers it.
    """
    from lib.manifest import is_authoring_tree, load_manifest

    if not is_authoring_tree(REPO_ROOT, load_manifest(REPO_ROOT)):
        pytest.skip("released clone: AC1 is about the authoring tree")
    rows = {r.id: r for r in _real_rows() if not _is_elsewhere(r)}
    pr1 = sorted(set(PR1_ROWS) | set(G2_ACTIVE) | {i for i, r in rows.items() if r.pr == 1})
    inactive = [i for i in pr1 if i not in rows or rows[i].status != "active"]
    assert not inactive, f"PR 1 rows not active yet: {inactive}"
    result = _verify_cli("--only", ",".join(i for i in pr1 if i != "pytest"), timeout=1800)
    assert result.returncode == 0, result.stdout + result.stderr


def test_release_assembled_phase_never_could_not_run_on_a_real_build(monkeypatch, capsys,
                                                                    tmp_path) -> None:
    """The assembled phase runs over a git-less tree: every row it runs reports ok or red.

    A real release build of this repository (the pre-copy phase is not this
    test's subject and is switched off). Each assembled-phase adapter's TRUE
    result is recorded and green is handed back to the release, so every row runs.
    """
    import release_engine

    seen: list = []

    def recording(row):
        inner = row.run

        def run(root, *args, **kwargs):
            outcome = inner(root)
            seen.append((row.id, RR.status_of(outcome), getattr(outcome, "reason", None)))
            return RR.result(GREEN)
        return RR._derive(row, {"run": run})

    rows = []
    for row in _real_rows():
        if callable(getattr(row, "run", None)):
            if row.release_phase == "pre-copy":
                row = RR._derive(row, {"release_phase": "none"})
            row = recording(row)
        rows.append(row)
    RR.install(monkeypatch, rows, prints=None)
    expected = {r.id for r in rows if callable(getattr(r, "run", None)) and (
        r.release_phase == "assembled"
        or (not _is_elsewhere(r) and r.status == "active" and r.scope == "both"))}
    target = tmp_path / "skeleton"
    code, output = _release(monkeypatch, capsys, "--target", str(target))
    assert code == 0, output
    assert not (target / ".git").exists()
    assert {s[0] for s in seen} == expected, (sorted(expected), seen)
    blind = [s for s in seen if s[1] == COULD_NOT_RUN]
    assert not blind, f"rows that could not run on the assembled tree: {blind}"



# --------------------------------------------------------------------------- #
# review-fix round D (opus 4): the shared-sentence print sees the user docs
# --------------------------------------------------------------------------- #
#
# The shipped user docs that hold declared one-home facts — `docs/*.md`,
# `README.template.md`, `CONTRIBUTING.md` — are compared with each other and
# with the canon homes: a sentence of eight words or more shared by a user doc
# and any other user doc or canon home counts, and the print names the files of
# every shared sentence that is new against the merge base.

def _provider(row_id: str):
    rows = [p for p in RR.invariants().PRINTS if p.id == row_id]
    assert rows, f"no print `{row_id}`"
    return rows[0].provider


def _who_pushes() -> str:
    text = (REPO_ROOT / "docs" / "privacy.md").read_text(encoding="utf-8")
    start = text.index("### Who pushes")
    rest = text[start + len("### Who pushes"):]
    nxt = re.search(r"\n#{1,6} ", rest)
    return text[start:start + len("### Who pushes") + (nxt.start() if nxt else len(rest))]


def _docs_tree(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "docs-tree"
    files = {
        "docs/privacy.md": (REPO_ROOT / "docs" / "privacy.md").read_text(encoding="utf-8"),
        "docs/scheduling.md": "# Scheduling\n\nTicks run on the schedule you set up yourself.\n",
        "README.template.md": "# Minder Memory\n\nWho pushes what is written in the privacy guide.\n",
        "CONTRIBUTING.md": "# Contributing\n\nOpen a pull request against main.\n",
        "dev/README.md": "# Dev\n\nThe canon lives here.\n",
        "AGENTS.md": "# Agents\n",
        "zettelkasten/_system/docs/SYSTEM_CONFIG.md":
            "# System config\n\nEvery tick takes the lock before it touches a single file of the base.\n",
    }
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for args in (("init", "-q", "-b", "main"), ("add", "-A"),
                 ("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")):
        subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
    base = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    return root, base


def _shared_print(root: Path, base: str) -> str:
    try:
        return _provider("shared-sentences")(root, base)
    finally:
        RR.invariants().release_snapshots()


def test_shared_print_names_a_push_rule_copied_into_the_readme(tmp_path) -> None:
    root, base = _docs_tree(tmp_path)
    readme = root / "README.template.md"
    readme.write_text(readme.read_text(encoding="utf-8") + "\n" + _who_pushes(), encoding="utf-8")
    out = _shared_print(root, base)
    assert "README.template.md" in out, out
    assert "docs/privacy.md" in out, out


def test_shared_print_is_quiet_on_a_pointer_to_the_home(tmp_path) -> None:
    """SIBLING: the README pointing at `docs/privacy.md` in its own words."""
    root, base = _docs_tree(tmp_path)
    out = _shared_print(root, base)
    assert "README.template.md" not in out, out


def test_shared_print_names_a_sentence_two_user_docs_share(tmp_path) -> None:
    root, base = _docs_tree(tmp_path)
    shared = "A tick commits the owner data it produced and never an engine file.\n"
    for rel in ("docs/scheduling.md", "CONTRIBUTING.md"):
        path = root / rel
        path.write_text(path.read_text(encoding="utf-8") + "\n" + shared, encoding="utf-8")
    out = _shared_print(root, base)
    assert "docs/scheduling.md" in out and "CONTRIBUTING.md" in out, out


def test_shared_print_names_a_canon_sentence_restated_in_a_user_doc(tmp_path) -> None:
    root, base = _docs_tree(tmp_path)
    path = root / "docs" / "scheduling.md"
    path.write_text(path.read_text(encoding="utf-8")
                    + "\nEvery tick takes the lock before it touches a single file of the base.\n",
                    encoding="utf-8")
    out = _shared_print(root, base)
    assert "docs/scheduling.md" in out and "SYSTEM_CONFIG.md" in out, out


# PR 2 review fix round. A `Not here → <question>: <home>` line is a pointer: every
# `dev/` file opens with them (`dev/writing.md → Owns and Not here`), so two files
# pointing at the same home share the line by design. Counted as shared
# sentences, they bury the rule text the print exists to surface.

_NOT_HERE = ("Not here → how a change is judged: `dev/review.md`.\n"
             "Not here → what moves with a change, per part kind: `dev/closure.md`.\n")


def _dev_file(root: Path, rel: str, owns: str, body: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {owns}\n\nOwns: {owns}.\n\n{_NOT_HERE}\n{body}\n", encoding="utf-8")


def test_shared_print_skips_not_here_pointer_lines(tmp_path) -> None:
    """[PR2-review digest #10] Two `dev/` files carrying the same `Not here →`
    pointers share no rule text: the print does not list them."""
    root, base = _docs_tree(tmp_path)
    _dev_file(root, "dev/alpha.md", "the alpha question", "Alpha has prose of its own.")
    _dev_file(root, "dev/beta.md", "the beta question", "Beta has prose of its own.")
    out = _shared_print(root, base)
    assert "dev/alpha.md" not in out and "dev/beta.md" not in out, out


def test_shared_print_still_counts_a_rule_sentence_beside_pointer_lines(tmp_path) -> None:
    """[PR2-review digest #10] SIBLING: the same two files restating one rule
    sentence are listed, pointer lines or not."""
    root, base = _docs_tree(tmp_path)
    rule = "A heuristic may nominate a candidate but only proof authorises a write."
    _dev_file(root, "dev/alpha.md", "the alpha question", rule)
    _dev_file(root, "dev/beta.md", "the beta question", rule)
    out = _shared_print(root, base)
    assert "dev/alpha.md" in out and "dev/beta.md" in out, out


# The empty tree: a merge base against which every shared sentence is new, so the
# print lists every group of files sharing one on the real tree.
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


def _shared_groups_on_the_real_tree() -> list[list[str]]:
    out = _shared_print(REPO_ROOT, _EMPTY_TREE)
    marker = "new, in: "
    if marker not in out:
        return []
    return [group.split(", ") for group in out.split(marker, 1)[1].split("; ")]


def test_real_tree_states_each_dev_rule_in_one_home() -> None:
    """[PR2-review digest #1, #2] One rule, one home; the shared-sentences print
    is the mechanism that sees a restatement. On the real tree no `dev/` file
    shares a sentence with another `dev/` file or with a user doc. The duplicates the review found: "Detect by signature, write only on
    proof" (`dev/principles.md` ≡ `dev/scripts.md`) and the stamp vocabulary
    (`dev/writing.md` ≡ `docs/runtimes.md`); `Not here →` pointer lines are not
    shared rule text (digest #10)."""
    users = {"README.template.md", "CONTRIBUTING.md"}
    offending = []
    for group in _shared_groups_on_the_real_tree():
        dev = [f for f in group if f.startswith("dev/")]
        user = [f for f in group if f.startswith("docs/") or f in users]
        if len(dev) >= 2 or (dev and user):
            offending.append(", ".join(group))
    assert not offending, "a dev/ rule stated in more than one home: " + "; ".join(offending)


# --------------------------------------------------------------------------- #
# review-fix round F (opus 6): nothing under maintainer/ ships
# --------------------------------------------------------------------------- #

def _real_release(monkeypatch, capsys, tmp_path, extra_engine: tuple = ()) -> tuple[int, str]:
    """A real release build of this repository with its real rows (the pre-copy
    phase switched off — not this test's subject); `extra_engine` entries are
    appended to the manifest's `engine:` the release reads."""
    import release_engine

    real_load = release_engine.load_manifest

    def load(root):
        manifest = dict(real_load(root))
        manifest["engine"] = list(manifest.get("engine") or []) + list(extra_engine)
        return manifest

    monkeypatch.setattr(release_engine, "load_manifest", load)
    rows = [RR._derive(r, {"release_phase": "none"}) if getattr(r, "release_phase", None) == "pre-copy"
            else r for r in _real_rows()]
    RR.install(monkeypatch, rows, prints=None)
    return _release(monkeypatch, capsys, "--target", str(tmp_path / "skeleton"))


MAINTAINER_PLANT = "maintainer/suite/README.md"


def test_release_refuses_an_assembled_tree_holding_a_maintainer_path(monkeypatch, capsys,
                                                                    tmp_path) -> None:
    """A more specific `engine:` entry legally beats `exclude: maintainer/`, so
    this gate is the only thing between a maintainer file and every user."""
    assert (REPO_ROOT / MAINTAINER_PLANT).is_file(), MAINTAINER_PLANT
    code, output = _real_release(monkeypatch, capsys, tmp_path, (MAINTAINER_PLANT,))
    assert code != 0, output
    assert MAINTAINER_PLANT in output, output


def test_release_without_a_maintainer_path_passes(monkeypatch, capsys, tmp_path) -> None:
    """SIBLING: the real manifest, the real rows — the assembled tree is clean."""
    code, output = _real_release(monkeypatch, capsys, tmp_path)
    assert code == 0, output
    assert not (tmp_path / "skeleton" / "maintainer").exists()


# --------------------------------------------------------------------------- #
# review-fix round H (opus 13): the Codex-chain arithmetic has one home
# --------------------------------------------------------------------------- #

def _chain_repo(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "chain"
    root.mkdir()

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t",
                               *args], check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    (root / "README.md").write_text("seed\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    for rel, size in (("AGENTS.md", 10000), ("a/AGENTS.md", 50000), ("a/AGENTS.override.md", 100),
                      ("a/b/AGENTS.md", 3000), ("c/AGENTS.md", 1000)):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
    git("add", "-A")
    git("commit", "-qm", "agents")
    return root, base


def test_codex_chain_print_and_rule_report_the_same_maximum(tmp_path) -> None:
    root, base = _chain_repo(tmp_path)
    rule = subprocess.run([sys.executable, str(SCRIPTS / "check_canon.py"), "--root", str(root),
                           "--rule", "codex-chain"], capture_output=True, text=True, timeout=120)
    rule_total = re.search(r"max (\d+) bytes", rule.stdout + rule.stderr)
    assert rule_total, rule.stdout + rule.stderr
    printed = _provider("codex-chain-size")(root, base)
    print_total = re.search(r"chain (\d+)\s*B", printed)
    assert print_total, printed
    assert int(print_total.group(1)) == int(rule_total.group(1)) == 10000 + 100 + 3000, printed


def test_codex_chain_arithmetic_lives_only_in_check_canon() -> None:
    """The print calls check_canon's chain function; invariants keeps no copy."""
    inv = RR.invariants()
    assert not hasattr(inv, "_max_chain"), "invariants still defines its own chain summation"
    source = (SCRIPTS / "lib" / "invariants.py").read_text(encoding="utf-8")
    assert re.search(r"check_canon(?!\.py)", source), \
        "invariants never reaches check_canon's chain function"


# --------------------------------------------------------------------------- #
# R16 — the PR 2 prints and `verify --pr-draft` (SDD §5.9, §5.3.3; PR2-D17)
# --------------------------------------------------------------------------- #

PR2_PRINTS = ("co-movers", "parked-lessons", "shared-sentences", "dev-pointers", "sizes")


@pytest.mark.parametrize("print_id", PR2_PRINTS)
def test_pr2_print_is_active(print_id: str) -> None:
    prints = {p.id: p for p in RR.invariants().PRINTS}
    assert print_id in prints, f"no print `{print_id}`"
    row = prints[print_id]
    assert row.status == "active" and callable(row.provider), (print_id, row.status)
    if print_id == "parked-lessons":
        assert getattr(row, "local", False) is True, "the parked-lessons count is --local only"


def test_nothing_waits_for_pr2_any_more() -> None:
    pending_prints = [p.id for p in RR.invariants().PRINTS if p.status != "active" and p.pr <= 2]
    options = [o.flag for o in getattr(RR.invariants(), "PENDING_OPTIONS", []) if o.pr <= 2]
    assert not pending_prints and not options, (pending_prints, options)


def test_no_print_says_its_subject_arrives_in_pr2() -> None:
    """The subjects exist now: no print text still reads `arrives in PR 2`."""
    source = (SCRIPTS / "lib" / "invariants.py").read_text(encoding="utf-8")
    assert "arrives in PR 2" not in source


def test_sizes_print_measures_the_authorship_section(capsys, monkeypatch, tmp_path) -> None:
    """The hot size of the Authorship section is a number once AGENTS.md has one."""
    root, _, _ = _repo_with_moved_tip(tmp_path)
    (root / "AGENTS.md").write_text(
        "# Contract\n\n## 2. Authorship\n\n- A fact → dev/README.md\n\n## 3. The stance\n",
        encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "authorship")
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN)], prints=None)
    code, out, err = _run_verify(capsys, root)
    assert code == 0, out + err
    sizes = " ".join(_lines_naming(out + err, "sizes"))
    assert "Authorship section" in sizes and "Authorship section n/a" not in sizes, sizes


PROOF_DOC = (
    "# Proof\n\n## Which proof a change needs\n\n"
    "| who meets it | proof | kinds |\n|---|---|---|\n"
    "| an existing clone | `fleet`: old releases updated | migration |\n"
    "| a routine | `walk`: one run to its end | contract doc |\n")


def _canon_repo(tmp_path: Path) -> Path:
    """The canon fixture of `test_check_canon.py` as a repository: `origin/main` has moved
    on a contract doc since the feature branched; the feature adds a migration."""
    import test_check_canon as TC

    files = TC._canon_files()
    TC._append(files, "dev/closure.md",
               "\n## The change description\n\nEvery engine change carries three lines:\n\n"
               "`Engine canon: <dev/file → heading — evidence> | parked: <case> | nothing — <why>`\n\n"
               "`dev rows: <rows worked under>`\n\n"
               "`Proof: <scenarios | walk | fleet | replay> — <result, verdict> | tests only — <why>`\n")
    files["dev/verification.md"] = PROOF_DOC
    root = TC._tree(tmp_path, files)
    c0 = _git(root, "rev-parse", "HEAD")
    sysconfig = root / "zettelkasten" / "_system" / "docs" / "SYSTEM_CONFIG.md"
    sysconfig.write_text(sysconfig.read_text(encoding="utf-8") + "\n## 3. Three\n",
                         encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "main moves a contract doc")
    _git(root, "update-ref", "refs/remotes/origin/main", _git(root, "rev-parse", "HEAD"))
    _git(root, "checkout", "--quiet", "-b", "feature", c0)
    (root / "scripts" / "migrations" / "002-second.sh").write_text(
        "#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "feature adds a migration")
    return root


def test_pr_draft_prefills_both_lines_from_the_diff(capsys, monkeypatch, tmp_path) -> None:
    """`verify --pr-draft`: the diff since the merge base touches the `migration` kind,
    so the draft names that kind, its `dev/closure.md` row and the matching
    `dev/README.md` router row, and pre-fills `Engine canon:` and `dev rows:`. The
    contract doc `origin/main` changed after the branch point is not in the diff.
    It runs no invariant."""
    root = _canon_repo(tmp_path)
    calls: list = []
    RR.install(monkeypatch, [RR.invariant("alpha", _boom("alpha"), calls=calls)])
    code, out, err = _run_verify(capsys, root, "--pr-draft")
    output = out + err
    assert code == 0, output
    assert calls == [], "--pr-draft runs no invariant"
    lines = [ln.strip() for ln in output.splitlines()]
    canon = [ln for ln in lines if ln.startswith("Engine canon:")]
    rows = [ln for ln in lines if ln.startswith("dev rows:")]
    assert canon and rows, output
    assert "change a migration" in rows[0], rows
    assert "migration" in output and "dev/closure.md" in output, output
    assert "change a contract doc" not in output, "a change made on main after the branch point"


def _proof_line(output: str) -> str:
    (line,) = [ln.strip() for ln in output.splitlines() if ln.strip().startswith("Proof:")]
    return line


def test_pr_draft_names_the_proof_the_touched_kinds_suggest(capsys, monkeypatch, tmp_path) -> None:
    """The third line: the instrument `dev/verification.md` names for a migration, and the
    refusal beside it, since the author decides."""
    root = _canon_repo(tmp_path)
    code, out, err = _run_verify(capsys, root, "--pr-draft")
    assert code == 0, out + err
    assert _proof_line(out) == "Proof: fleet — <result, verdict> | tests only — <why>"


def test_pr_draft_says_tests_only_when_nobody_else_meets_the_change(capsys, monkeypatch, tmp_path) -> None:
    root = _canon_repo(tmp_path)
    _git(root, "rm", "--quiet", "scripts/migrations/002-second.sh")
    (root / "scripts" / "migrations" / "tests").mkdir()
    (root / "scripts" / "migrations" / "tests" / "test_x.sh").write_text("exit 0\n", encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "a test only")
    code, out, err = _run_verify(capsys, root, "--pr-draft")
    assert code == 0, out + err
    assert _proof_line(out) == "Proof: tests only — <why>"


@pytest.mark.parametrize("text", [None, "# Proof\n", PROOF_DOC.replace("migration", "migratoin")])
def test_pr_draft_without_a_readable_proof_table_is_no_draft(text, capsys, monkeypatch, tmp_path) -> None:
    """A table that is gone, or names a kind nobody has, must not come out as `tests only`."""
    root = _canon_repo(tmp_path)
    path = root / "dev" / "verification.md"
    path.unlink() if text is None else path.write_text(text, encoding="utf-8")
    code, out, err = _run_verify(capsys, root, "--pr-draft")
    assert code == 2 and "dev/verification.md" in err, out + err
    assert "Proof:" not in out


@pytest.mark.parametrize("path, proofs", [
    ("AGENTS.md", ["scenarios"]),
    ("scripts/scheduler/run-steps.json", ["walk"]),
    ("integrations/claude-code/skills/minder-mem-lint/SKILL.md", ["walk"]),
    ("scripts/migrations/001-example.sh", ["fleet"]),
    ("zettelkasten/_system/scripts/people_core.py", ["replay"]),
    ("zettelkasten/_system/scripts/tests/test_verify.py", []),
    ("docs/onboarding.md", []),
])
def test_the_canon_suggests_the_proof_of_each_kind(path, proofs) -> None:
    import check_canon

    kinds = check_canon.change_map(REPO_ROOT, [path]).kinds
    assert kinds, f"{path} is under no kind, so it proves nothing here"
    assert list(check_canon.suggested_proofs(REPO_ROOT, kinds)) == proofs


def test_pr_draft_without_origin_main_never_reads_as_red(capsys, monkeypatch, tmp_path) -> None:
    root = _canon_repo(tmp_path)
    _git(root, "update-ref", "-d", "refs/remotes/origin/main")
    RR.install(monkeypatch, [RR.invariant("alpha", GREEN)])
    code, out, err = _run_verify(capsys, root, "--pr-draft")
    assert code in (0, 2), out + err
    assert "origin/main" in out + err, out + err


# --------------------------------------------------------------------------- #
# --fast names where the proportion rule lives
# --------------------------------------------------------------------------- #
#
# The fast banner is the text a session reads right before it decides whether
# to launch the full run. How much proof a change needs,
# and when the full run belongs, is stated in one home; the banner points at it
# rather than restating it, so the two cannot drift.

PROPORTION_HOME = ("dev/verification.md", "Running the tests")


def test_real_fast_output_names_where_the_proportion_rule_lives() -> None:
    """On the real tree, a `--fast` run that skips a row names
    `dev/verification.md → Running the tests`. `--only pytest` keeps it cheap:
    the one row selected is `fast: false`, so it is skipped and nothing runs."""
    result = _verify_cli("--fast", "--only", "pytest")
    output = result.stdout + result.stderr
    assert FAST_BANNER in output, output
    doc, heading = PROPORTION_HOME
    assert f"{doc} → {heading}" in output, (
        f"the --fast output does not point at {doc} → {heading}:\n{output}")


def test_the_proportion_home_the_banner_names_exists() -> None:
    """SIBLING: the pointer the banner carries resolves — the file holds a `##`
    heading of exactly that name — so the banner never sends a reader nowhere."""
    doc, heading = PROPORTION_HOME
    text = (REPO_ROOT / doc).read_text(encoding="utf-8")
    assert f"## {heading}" in text.splitlines(), f"{doc} has no `## {heading}` heading"


# --------------------------------------------------------------------------- #
# --fast keeps the maintainer suite's tests in the authoring tree
# --------------------------------------------------------------------------- #
#
# The maintainer suite's tests read engine text that is not code — the entry,
# its mirror, the arm patches built against them — so a canon edit can break
# them without touching a file any «tests of what you touched» rule leads to.
# Their row runs in about three minutes and stays in the edit loop; only the
# engine's own full pytest (40–45 minutes) is left to the full run. In a
# released tree the row is not applicable, `--fast` or not.

def _list_line(output: str, row_id: str) -> str:
    lines = [ln for ln in output.splitlines() if ln.strip().startswith(row_id + " ")]
    assert len(lines) == 1, f"`--list` has no single line for {row_id}:\n{output}"
    return lines[0]


def test_real_maintainer_tests_row_runs_under_fast() -> None:
    output = _verify_cli("--list").stdout
    assert "fast=yes" in _list_line(output, "maintainer-tests"), _list_line(output, "maintainer-tests")


def test_real_full_engine_pytest_is_still_skipped_by_fast() -> None:
    """SIBLING: the slow row stays out of the edit loop."""
    output = _verify_cli("--list").stdout
    assert "fast=no" in _list_line(output, "pytest"), _list_line(output, "pytest")


def test_fast_runs_the_maintainer_tests_row_in_an_authoring_tree(capsys, authoring) -> None:
    """With the real registry: `--fast` evaluates the row (in this fixture it has
    no suite to run, so its verdict is not green — what matters is that it was
    run, not skipped)."""
    code, out, err = _run_verify(capsys, authoring, "--fast", "--only", "maintainer-tests")
    output = out + err
    assert not any("skipped" in ln for ln in _lines_naming(output, "maintainer-tests")), output
    assert FAST_BANNER not in output, output


def test_the_maintainer_tests_row_is_not_applicable_in_a_released_tree(capsys, released) -> None:
    for args in (("--fast",), ()):
        code, out, err = _run_verify(capsys, released, *args, "--only", "maintainer-tests")
        _assert_row(out + err, "maintainer-tests", "not applicable here (authoring only)")
        assert code == 0, out + err


def test_fast_still_skips_the_full_engine_pytest_in_an_authoring_tree(capsys, authoring) -> None:
    """SIBLING: the real `pytest` row is skipped by `--fast` and named in the banner."""
    code, out, err = _run_verify(capsys, authoring, "--fast", "--only", "pytest")
    output = out + err
    _assert_row(output, "pytest", "skipped (--fast)")
    banner = [ln for ln in output.splitlines() if FAST_BANNER in ln]
    assert banner and "pytest" in banner[0], output


# --------------------------------------------------------------------------- #
# maintainer-tests needs the maintainer layer
# --------------------------------------------------------------------------- #
#
# The row runs the maintainer suite's tests, which only a tree holding the
# maintainer layer has (`lib.manifest.holds_maintainer_layer`). In a tree
# without it — a fork of the source, authoring-shaped but a user's clone by the
# role test — there is nothing to run, and «could not run» there would make
# `verify --fast` exit 2 by construction. So the row is not applicable there,
# with or without `--fast`; where the layer is held, a failing maintainer test
# is still red (here, and in `test_verify_red.py::test_red_maintainer_tests` on
# a real copy).

@pytest.mark.parametrize("args", [("--fast",), ()], ids=["fast", "full"])
def test_maintainer_tests_is_not_applicable_without_the_maintainer_layer(
        capsys, authoring, args) -> None:
    assert not (authoring / "maintainer").exists()
    code, out, err = _run_verify(capsys, authoring, *args, "--only", "maintainer-tests")
    _assert_row(out + err, "maintainer-tests", "not applicable")
    assert code == 0, out + err


def test_maintainer_tests_is_still_red_on_a_broken_suite_where_the_layer_is_held(
        capsys, authoring) -> None:
    """SIBLING: an authoring tree holding the maintainer layer, its suite with a
    failing test, is red — under `--fast` too."""
    tests = authoring / "maintainer" / "suite" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_planted_failure.py").write_text(
        "def test_planted_failure():\n    assert False, 'planted'\n", encoding="utf-8")
    code, out, err = _run_verify(capsys, authoring, "--only", "maintainer-tests")
    _assert_row(out + err, "maintainer-tests", "RED")
    assert code == 1, out + err
