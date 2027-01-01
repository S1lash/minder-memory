"""Every invariant `verify` runs goes red on a planted defect, green after (PRE-FLIGHT AC2).

One test per invariant. Each copies the repository's tracked files — the
working-tree bytes, so uncommitted edits are what gets proven — into a temp
directory (`_throwaway_tree.throwaway_tree`), plants one defect, runs the COPY's
own `python3 scripts/verify.py --only <id>` inside the copy and asserts it is
red (exit 1, the row printed `RED`), restores the copy and asserts it is green
again (exit 0, the row printed `ok`). The real work tree is never written and
no git worktree is ever created; the copy is removed in `finally`.

Every active PR 1 row's `red_test` field in `scripts/lib/invariants.py` names
its test here. One exception, by construction: `pytest` — a real-copy red test
would run the whole suite twice and recurse into this module; its red test is
the adapter test in `test_gate_outcomes.py`. `skeleton-leaks` is no `verify`
row at all (release only), so it has no test here either.

The per-invariant tests share ONE git-initialised copy per module (copying is
seconds, initialising git tens of seconds): each plants, amends the copy's
single commit, proves red, then restores and amends in `finally`, and proves
green on the clean copy. Each test names its row and the group that activates
it — `[G3 · template-live]` — so a test that is red only because that group's
script has not landed yet says whose it is.

PR 2 adds the real-copy tests of the rows it activates (`canon-*`,
`skills-maintainer-class`, `docs-reachable`). Their red halves need the
rows active (G1, G2); their green halves need the canon they check — `dev/`
(G4) and the new `AGENTS.md` (G6).

PR 3 adds the rows of the installer and the update: `portability-bare-python`,
`global-table`, `runtimes-table` and `stale-stamps`.

The helper's own contract is pinned first, on a small source repository, so a
red test can never pass because the copy silently copied the wrong thing.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

_TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_TESTS))

import _throwaway_tree as TT  # noqa: E402

REPO_ROOT = TT.REPO_ROOT


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
         "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(root), *args],
        capture_output=True, encoding="utf-8", check=True,
    ).stdout


def _digest(root: Path) -> str:
    """A hash over every file under `root` except `.git/` — path and bytes."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if rel == ".git" or rel.startswith(".git/"):
            continue
        h.update(rel.encode("utf-8"))
        if p.is_symlink():
            h.update(b"->" + os.readlink(p).encode("utf-8"))
        elif p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


@pytest.fixture
def source_repo(tmp_path: Path) -> Path:
    """A source repository with every state the copy has to tell apart."""
    root = tmp_path / "src"
    root.mkdir()
    _git(root, "init", "--quiet")
    (root / "a.txt").write_text("committed\n", encoding="utf-8")
    (root / "sub").mkdir()
    (root / "sub" / "заметка.md").write_text("кириллица\n", encoding="utf-8")
    (root / "gone.txt").write_text("deleted on disk\n", encoding="utf-8")
    (root / "staged-only.txt").write_text("x\n", encoding="utf-8")
    (root / ".gitignore").write_text("ignored.log\n", encoding="utf-8")
    os.symlink("a.txt", root / "link.txt")
    _git(root, "add", "a.txt", "sub", "gone.txt", ".gitignore", "link.txt")
    _git(root, "commit", "--quiet", "-m", "seed")
    (root / "a.txt").write_text("edited, not committed\n", encoding="utf-8")
    _git(root, "add", "staged-only.txt")
    (root / "gone.txt").unlink()
    (root / "untracked.txt").write_text("u\n", encoding="utf-8")
    (root / "ignored.log").write_text("i\n", encoding="utf-8")
    return root


# --------------------------------------------------------------------------- #
# The helper's contract
# --------------------------------------------------------------------------- #

def test_copy_holds_the_working_tree_bytes_of_every_tracked_file(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo) as tree:
        assert (tree.root / "a.txt").read_text(encoding="utf-8") == "edited, not committed\n"
        assert (tree.root / "sub" / "заметка.md").read_text(encoding="utf-8") == "кириллица\n"
        assert (tree.root / "staged-only.txt").is_file()
        assert (tree.root / ".gitignore").is_file()


def test_copy_holds_what_git_lists_and_leaves_out_ignored_and_deleted(source_repo: Path) -> None:
    """The copy is what git lists for the source — tracked, or untracked and not
    ignored — so an untracked new file is in it; an ignored file and an index
    entry deleted on disk are not."""
    with TT.throwaway_tree(source_repo) as tree:
        assert (tree.root / "untracked.txt").read_text(encoding="utf-8") == "u\n"
        assert not (tree.root / "ignored.log").exists()
        assert not (tree.root / "gone.txt").exists()


def test_copy_keeps_a_tracked_symlink_as_a_symlink(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo) as tree:
        link = tree.root / "link.txt"
        assert link.is_symlink()
        assert os.readlink(link) == "a.txt"


def test_copy_without_git_has_no_repository(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo, git=False) as tree:
        assert not (tree.root / ".git").exists()
        with pytest.raises(RuntimeError):
            tree.commit("needs git")


def test_copy_with_git_is_its_own_repository_with_one_clean_commit(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo, git=True) as tree:
        assert (tree.root / ".git").is_dir()
        assert _git(tree.root, "rev-list", "--count", "HEAD").strip() == "1"
        assert _git(tree.root, "status", "--porcelain").strip() == ""
        assert _git(tree.root, "show", "HEAD:a.txt") == "edited, not committed\n"


def test_copy_never_writes_the_source_or_its_repository(source_repo: Path) -> None:
    before = _digest(source_repo)
    head_before = _git(source_repo, "rev-parse", "HEAD")
    status_before = _git(source_repo, "status", "--porcelain")
    with TT.throwaway_tree(source_repo, git=True) as tree:
        tree.plant("a.txt", "planted\n")
        tree.commit("planted")
    assert _digest(source_repo) == before
    assert _git(source_repo, "rev-parse", "HEAD") == head_before
    assert _git(source_repo, "status", "--porcelain") == status_before
    assert not (source_repo / ".git" / "worktrees").exists()


# A check of the copy may read a commit of the source's history (the maintainer
# suite's premise tests read files as they stood at the snapshot's engine commit).
# The copy keeps its ONE commit and gains read-only access to the source's object
# store through `.git/objects/info/alternates`: a historical object resolves, no
# ref names it, and every object the copy writes lands in its own store.

def _historical_commit(source: Path) -> str:
    """A commit of the source's history that the copy's own snapshot is not."""
    old = _git(source, "rev-parse", "HEAD").strip()
    (source / "later.txt").write_text("a later commit\n", encoding="utf-8")
    _git(source, "add", "later.txt")
    _git(source, "commit", "--quiet", "-m", "later")
    return old


def _object_files(source: Path) -> dict[str, int]:
    objects = TT.object_store(source)
    return {p.relative_to(objects).as_posix(): p.stat().st_size
            for p in objects.rglob("*") if p.is_file()}


def test_copy_with_git_reads_the_sources_history_without_holding_it(source_repo: Path) -> None:
    """[canon-rework trunk · throwaway alternates] A historical commit of the source
    resolves inside the copy, while the copy's own history stays one commit."""
    old = _historical_commit(source_repo)
    with TT.throwaway_tree(source_repo, git=True) as tree:
        probe = subprocess.run(["git", "-C", str(tree.root), "cat-file", "-e", f"{old}^{{commit}}"],
                               capture_output=True, encoding="utf-8")
        assert probe.returncode == 0, probe.stderr
        assert _git(tree.root, "show", f"{old}:a.txt") == "committed\n"
        assert _git(tree.root, "rev-list", "--count", "--all").strip() == "1"


def test_a_copy_of_a_linked_worktree_reads_the_common_object_store(source_repo: Path,
                                                                  tmp_path: Path) -> None:
    """[canon-rework trunk · throwaway alternates] A linked worktree has no object
    store of its own: the copy borrows the common one, so the source's history
    resolves in a copy of the worktree too."""
    old = _historical_commit(source_repo)
    linked = tmp_path / "linked"
    _git(source_repo, "worktree", "add", "--quiet", "--detach", str(linked), "HEAD")
    try:
        assert (linked / ".git").is_file(), "a linked worktree's .git is a file"
        assert TT.object_store(linked) == (source_repo / ".git" / "objects").resolve()
        with TT.throwaway_tree(linked, git=True) as tree:
            assert _git(tree.root, "show", f"{old}:a.txt") == "committed\n"
            assert _git(tree.root, "rev-list", "--count", "--all").strip() == "1"
    finally:
        _git(source_repo, "worktree", "remove", str(linked))


def test_a_commit_in_the_copy_writes_nothing_into_the_sources_object_store(
        source_repo: Path) -> None:
    """[canon-rework trunk · throwaway alternates] The access is read-only: planting,
    committing and amending in the copy leave every file of the source's object
    store as it was."""
    _historical_commit(source_repo)
    before = _object_files(source_repo)
    with TT.throwaway_tree(source_repo, git=True) as tree:
        tree.plant("new-object.txt", "an object only the copy holds\n")
        tree.commit("planted")
        tree.amend()
    assert _object_files(source_repo) == before


def test_copy_with_git_never_runs_gc_or_maintenance(source_repo: Path) -> None:
    """[canon-rework trunk · throwaway alternates] With alternates a gc in the copy
    could repack or prune against objects it does not own, and a detached
    maintenance races the fixture's removal: the copy's own config disables both,
    so every git started inside it — a script under test included — inherits it."""
    with TT.throwaway_tree(source_repo, git=True) as tree:
        for key, value in TT.NO_BACKGROUND_GIT:
            got = subprocess.run(["git", "-C", str(tree.root), "config", "--local", "--get", key],
                                 capture_output=True, encoding="utf-8", env=TT.scrubbed_env())
            assert got.stdout.strip() == value, (key, got.stdout, got.stderr)


# The copy's commit holds what a real clone of the source would: git's listing,
# never a file the source's `.gitignore` excludes. Bytecode and caches a script
# writes inside the copy stay out of every amend, so nothing built from the
# copy's HEAD carries them. A test that wants an ignored file committed plants
# it: a planted path is committed whatever the ignore rules say.

def _ignoring_source(tmp_path: Path) -> Path:
    root = tmp_path / "ignoring"
    root.mkdir()
    _git(root, "init", "--quiet")
    (root / ".gitignore").write_text("__pycache__/\n*.py[cod]\n.DS_Store\n", encoding="utf-8")
    (root / "a.txt").write_text("tracked\n", encoding="utf-8")
    (root / "kept.pyc").write_bytes(b"tracked despite the ignore rule")
    _git(root, "add", ".gitignore", "a.txt")
    _git(root, "add", "-f", "kept.pyc")
    _git(root, "commit", "--quiet", "-m", "seed")
    (root / "new.txt").write_text("untracked, not ignored\n", encoding="utf-8")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "x.cpython-39.pyc").write_bytes(b"bytecode")
    (root / ".DS_Store").write_bytes(b"Bud1")
    return root


def _committed(root: Path) -> set[str]:
    return set(_git(root, "ls-tree", "-r", "--name-only", "HEAD").split())


def test_the_copys_commit_is_what_git_lists_for_the_source(tmp_path: Path) -> None:
    """[trunk · throwaway listing] Untracked bytecode and an ignored `.DS_Store`
    are in neither the copy nor its commit; a tracked file (one force-tracked past
    an ignore rule included) and an untracked, not ignored file are in both."""
    source = _ignoring_source(tmp_path)
    with TT.throwaway_tree(source, git=True) as tree:
        assert _committed(tree.root) == {".gitignore", "a.txt", "kept.pyc", "new.txt"}
        assert not (tree.root / "__pycache__").exists()
        assert not (tree.root / ".DS_Store").exists()


def test_an_amend_never_commits_what_the_copy_ignores(tmp_path: Path) -> None:
    """[trunk · throwaway listing] Bytecode a script writes inside the copy stays
    out of the amended commit; a planted file that is not ignored goes in."""
    source = _ignoring_source(tmp_path)
    with TT.throwaway_tree(source, git=True) as tree:
        (tree.root / "__pycache__").mkdir()
        (tree.root / "__pycache__" / "y.cpython-39.pyc").write_bytes(b"written by a run")
        (tree.root / "z.pyc").write_bytes(b"beside a module")
        tree.plant("planted.txt", "a defect\n")
        tree.amend()
        committed = _committed(tree.root)
        assert "planted.txt" in committed, committed
        assert not {p for p in committed if p.endswith(".pyc") and p != "kept.pyc"}, committed
        assert _git(tree.root, "rev-list", "--count", "--all").strip() == "1"


def test_a_planted_ignored_file_is_committed_and_restored_away(tmp_path: Path) -> None:
    """[trunk · throwaway listing] SIBLING: a test that wants an ignored file in
    the commit plants it — planting is the explicit act — and restore + amend
    takes it out again."""
    source = _ignoring_source(tmp_path)
    with TT.throwaway_tree(source, git=True) as tree:
        tree.plant("sub/.DS_Store", b"planted on purpose")
        tree.amend()
        assert "sub/.DS_Store" in _committed(tree.root)
        tree.restore()
        tree.amend()
        assert "sub/.DS_Store" not in _committed(tree.root)
        assert _committed(tree.root) == {".gitignore", "a.txt", "kept.pyc", "new.txt"}


def test_copy_is_removed_on_exit_and_when_the_body_raises(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo) as tree:
        kept = tree.root
        assert kept.is_dir()
    assert not kept.exists()

    with pytest.raises(ValueError):
        with TT.throwaway_tree(source_repo, git=True) as tree:
            raised = tree.root
            raise ValueError("body failed")
    assert not raised.exists()


def test_plant_then_restore_returns_every_byte(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo) as tree:
        before = _digest(tree.root)
        tree.plant("a.txt", "defect\n")
        tree.plant("new/planted.sh", b"mapfile -t x < y\n")
        assert _digest(tree.root) != before
        tree.restore()
        assert not (tree.root / "new" / "planted.sh").exists()
        assert (tree.root / "a.txt").read_text(encoding="utf-8") == "edited, not committed\n"
        tree.plant("a.txt", "second defect\n")
        tree.plant("a.txt", "third defect\n")  # the FIRST original is what restores
        tree.restore()
        assert (tree.root / "a.txt").read_text(encoding="utf-8") == "edited, not committed\n"


def test_restore_removes_the_directories_a_plant_created(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo) as tree:
        tree.plant("new/deeper/planted.md", "x\n")
        tree.plant("sub/inside-existing.md", "x\n")
        tree.restore()
        assert not (tree.root / "new").exists()
        assert (tree.root / "sub").is_dir()
        assert not (tree.root / "sub" / "inside-existing.md").exists()


def test_remove_and_restore_bring_back_a_symlink(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo) as tree:
        tree.remove("link.txt")
        assert not (tree.root / "link.txt").is_symlink()
        tree.restore()
        assert os.readlink(tree.root / "link.txt") == "a.txt"


def test_amend_keeps_history_at_one_commit(source_repo: Path) -> None:
    with TT.throwaway_tree(source_repo, git=True) as tree:
        tree.remove("a.txt")
        tree.amend()
        assert _git(tree.root, "show", "HEAD:sub/заметка.md") == "кириллица\n"
        tree.restore()
        tree.amend()
        assert _git(tree.root, "rev-list", "--count", "--all").strip() == "1"
        assert _git(tree.root, "show", "HEAD:a.txt") == "edited, not committed\n"
        assert _git(tree.root, "status", "--porcelain").strip() == ""


def test_run_cannot_reach_the_real_base(source_repo: Path, monkeypatch) -> None:
    monkeypatch.setenv("MINDER_MEMORY_BASE", str(REPO_ROOT / "zettelkasten"))
    with TT.throwaway_tree(source_repo) as tree:
        tree.plant("probe.py", "import os, sys\nsys.stdout.write(os.environ.get('MINDER_MEMORY_BASE', '-'))\n")
        result = tree.run("probe.py")
    assert result.returncode == 0
    assert result.stdout == "-"


# --------------------------------------------------------------------------- #
# Per-invariant red tests (real tree, one shared throwaway copy)
# --------------------------------------------------------------------------- #

def _row_line(output: str, row_id: str) -> str:
    import re

    pattern = re.compile(rf"(?<![\w-]){re.escape(row_id)}(?![\w-])")
    lines = [ln for ln in output.splitlines() if pattern.search(ln)]
    assert lines, f"no output line names `{row_id}`:\n{output}"
    return "\n".join(lines)


def _assert_red(result: subprocess.CompletedProcess, row_id: str) -> None:
    output = result.stdout + result.stderr
    assert result.returncode == 1, f"expected exit 1 (red), got {result.returncode}:\n{output}"
    assert "RED" in _row_line(output, row_id), output


def _assert_green(result: subprocess.CompletedProcess, row_id: str) -> None:
    output = result.stdout + result.stderr
    assert result.returncode == 0, f"expected exit 0 (green), got {result.returncode}:\n{output}"
    assert "ok" in _row_line(output, row_id), output


@pytest.fixture(scope="module")
def shared():
    with TT.throwaway_tree(git=True) as tree:
        yield tree


def _prove(tree: TT.ThrowawayTree, row_id: str, plant) -> None:
    """Plant → red; restore → green. The copy is clean again whatever happens."""
    try:
        plant(tree)
        tree.amend()
        _assert_red(tree.verify("--only", row_id), row_id)
    finally:
        tree.restore()
        tree.amend()
    _assert_green(tree.verify("--only", row_id), row_id)


def _append(tree: TT.ThrowawayTree, rel: str, text: str) -> None:
    tree.plant(rel, tree.read(rel) + text)


def _replace_once(tree: TT.ThrowawayTree, rel: str, old: str, new: str) -> None:
    text = tree.read(rel)
    assert text.count(old) >= 1, f"{rel} no longer holds {old!r} — re-anchor this planted defect"
    tree.plant(rel, text.replace(old, new, 1))


# ---- G1 / G2: the existing gates and the CI steps ------------------------- #

def test_red_portability(shared) -> None:
    """[G2 · portability] A bash-4 construct in a shipped script."""
    _prove(shared, "portability", lambda t: t.plant(
        "scripts/planted_portability_defect.sh",
        "#!/usr/bin/env bash\nmapfile -t lines < input.txt\n"))


def test_red_personal_data(shared) -> None:
    """[G2 · personal-data] An owner pattern reaching a shipped file."""
    def plant(t):
        _append(t, "personal-data-blacklist.txt", "\nPlantedownername\n")
        t.plant("scripts/planted-leak.md", "# Planted\n\nWritten by Plantedownername.\n")
    _prove(shared, "personal-data", plant)


def test_red_retirements(shared) -> None:
    """[G2 · retirements] A shipped file deleted in history and not declared in `retired:`.

    The only test that needs a second commit: the deletion must be history. It
    is undone with a SOFT reset to the snapshot and an amend, so the deletion
    never stays reachable from any ref.
    """
    rel = "scripts/portability-allowlist.txt"
    try:
        shared.remove(rel)
        shared.commit("planted: delete a shipped file")
        _assert_red(shared.verify("--only", "retirements"), "retirements")
    finally:
        TT._git(shared.root, "reset", "--quiet", "--soft", "HEAD~1")
        shared.restore()
        shared.amend()
    assert _git(shared.root, "rev-list", "--count", "--all").strip() == "1"
    _assert_green(shared.verify("--only", "retirements"), "retirements")


def test_red_migration_coverage(shared) -> None:
    """[G2 · migration-coverage] A migration no suite runs."""
    _prove(shared, "migration-coverage", lambda t: t.plant(
        "scripts/migrations/099-planted-uncovered.sh", "#!/usr/bin/env bash\nexit 0\n"))


def test_red_seed_contract(shared) -> None:
    """[G2 · seed-contract] An owner override under an engine directory leaks into the build."""
    _prove(shared, "seed-contract", lambda t: t.plant(
        "scripts/planted.local.yaml", "threshold: 3\n"))


PLANTED_PRINCIPLE = "zettelkasten/0_constitution/axiom/identity/999-planted-defect.md"
_PRINCIPLE_WITH_A_FOREIGN_ID = textwrap.dedent("""\
    ---
    id: principle-tech-999
    title: Planted defect
    type: axiom
    domain: identity
    statement: >
      An id whose prefix is not its own type and domain.
    priority_tier: 3
    framing: positive
    binding: soft
    core: false
    scope: shared
    applies_to: [claude-code]
    derived_from: []
    contradicts: []
    confidence: tentative
    status: active
    created: 2026-01-01
    last_reviewed: 2026-01-01
    last_applied: null
    source_weight:
      own_experience: 1
      external_author: 0
    ---

    # Planted defect
    """)


def test_red_constitution_placeholders(shared) -> None:
    """[G2 · constitution-placeholders] A principle whose id is not `<type>-<domain>-NNN`.

    The schema refusing it is the defect being caught, so it reads `RED`, never
    `could not run`.
    """
    _prove(shared, "constitution-placeholders",
           lambda t: t.plant(PLANTED_PRINCIPLE, _PRINCIPLE_WITH_A_FOREIGN_ID))


def test_red_regen_smoke_and_it_never_writes_the_tree(shared) -> None:
    """[G2 · regen-smoke] `regen_all` failing on the committed tree; it runs on an archive of HEAD.

    The defect is amended into the copy's commit because the smoke reads `git
    archive HEAD -- zettelkasten`, not the working tree; after the green run the
    copy's working tree is still clean — the smoke regenerates a throwaway
    extraction, never the tree it checks.
    """
    regen = "zettelkasten/_system/scripts/regen_all.py"
    _prove(shared, "regen-smoke", lambda t: _append(t, regen, "\ndef broken(:\n"))
    assert _git(shared.root, "status", "--porcelain").strip() == ""


def test_red_maintainer_tests(shared) -> None:
    """[G2 · maintainer-tests] A failing test in the maintainer suite.

    The copy keeps one test file per folder: the row runs what is there, and whether the real
    suite passes is what the row itself says of the real tree."""
    planted = "maintainer/suite/tests/test_planted.py"
    kept = ("maintainer/suite/tests/test_suite_verdict.py",
            "maintainer/suite/crossing/tests/test_verdict.py")
    try:
        for folder in ("maintainer/suite/tests", "maintainer/suite/crossing/tests"):
            for path in sorted((shared.root / folder).glob("test_*.py")):
                rel = path.relative_to(shared.root).as_posix()
                if rel not in kept:
                    shared.remove(rel)
        for word, answer in (("False", _assert_red), ("True", _assert_green)):
            shared.plant(planted, f"def test_planted():\n    assert {word}, 'planted'\n")
            shared.amend()
            answer(shared.verify("--only", "maintainer-tests"), "maintainer-tests")
    finally:
        shared.restore()
        shared.amend()


# ---- G4: composition ------------------------------------------------------ #

def test_red_skills_discovery(shared) -> None:
    """[G4 · skills-discovery] A skill source with no discovery entry."""
    _prove(shared, "skills-discovery", lambda t: t.remove(".claude/skills/minder-mem-save"))


def test_red_skills_agents(shared) -> None:
    """[skills-agents] The folder other runtimes read is gone."""
    _prove(shared, "skills-agents", lambda t: t.remove(".agents/skills"))


def test_red_skill_set_source(shared) -> None:
    """[G4 · skill-set-source] The update probe keeps a hand-kept skill count again."""
    _prove(shared, "skill-set-source",
           lambda t: _append(t, "scripts/check_update.py", "\nSKILL_COUNT = 20\n"))


def test_red_base_paragraph(shared) -> None:
    """[G4 · base-paragraph] One of the four skills says something else about its base."""
    _prove(shared, "base-paragraph", lambda t: _replace_once(
        t, "integrations/skills/minder-mem-recap/SKILL.md",
        "Work on the base your caller", "Work on whatever base your caller"))


def test_red_legacy_skill_catalog(shared) -> None:
    """[G4 · legacy-skill-catalog] `retired:` names a ztn- skill the catalog lacks."""
    _prove(shared, "legacy-skill-catalog", lambda t: _replace_once(
        t, ".engine-manifest.yml", "\nretired:\n",
        "\nretired:\n  - .claude/skills/ztn-planted-skill/\n"))


def test_red_ticks_skills(shared) -> None:
    """[G4 · ticks-skills] A tick prompt step invokes a skill that does not ship."""
    _prove(shared, "ticks-skills", lambda t: _append(
        t, "integrations/scheduler/agent-lens-nightly.md",
        "\n6. Run `/minder:mem:planted-skill` once more.\n"))


def test_red_lenses(shared) -> None:
    """[G4 · lenses] A shipped lens without its registry row. A folder the engine does not
    ship is a lens of the owner's own: accepted."""
    own = "zettelkasten/_system/registries/lenses/planted-lens/prompt.md"
    text = "---\nid: planted-lens\nname: Planted\nstatus: draft\n---\n\n# Planted\n"
    try:
        shared.plant(own, text)
        _assert_green(shared.verify("--only", "lenses"), "lenses")
    finally:
        shared.restore()

    def plant(t):
        registry = "zettelkasten/_system/registries/AGENT_LENSES.md"
        lines = t.read(registry).splitlines(keepends=True)
        kept = [line for line in lines if not line.startswith("| energy-pattern |")]
        assert len(kept) == len(lines) - 1, "re-anchor this planted defect"
        t.plant(registry, "".join(kept))
    _prove(shared, "lenses", plant)


def test_red_sources(shared) -> None:
    """[G4 · sources] The metric-day routing row names a script that does not exist."""
    _prove(shared, "sources", lambda t: _replace_once(
        t, "zettelkasten/_system/registries/SOURCES.template.md",
        "`_system/scripts/process_metric_day.py`", "`_system/scripts/process_planted_missing.py`"))


def test_red_gates_verify_ci(shared) -> None:
    """[G4 · gates-verify-ci] A gate script with no registry row.

    Its green half also needs G8: the row declares the verify and fleet
    workflows that G8 creates and the engine-tests workflow it retires.
    """
    _prove(shared, "gates-verify-ci", lambda t: t.plant(
        "scripts/check_planted.py", '"""A planted gate no registry row declares."""\n'))


# ---- G3: registries ------------------------------------------------------- #

def test_red_manifest_completeness(shared) -> None:
    """[G3 · manifest-completeness] A tracked path outside the base that no section classifies."""
    _prove(shared, "manifest-completeness",
           lambda t: t.plant("planted-unclassified.txt", "planted\n"))


def test_red_registry_headers(shared) -> None:
    """[G3 · registry-headers] A registry header missing `checked_by`."""
    def plant(t):
        text = t.read("dev/glossary.md")
        kept = [ln for ln in text.splitlines(keepends=True)
                if not ln.lstrip().startswith("checked_by:")]
        assert len(kept) < len(text.splitlines()), "dev/glossary.md has no checked_by line"
        t.plant("dev/glossary.md", "".join(kept))
    _prove(shared, "registry-headers", plant)


def test_red_concept_types(shared) -> None:
    """[G3 · concept-types] The manifest schema's enum loses an emitted concept type."""
    _prove(shared, "concept-types", lambda t: _replace_once(
        t, "zettelkasten/_system/docs/manifest-schema/v2.json", '"technical", ', ""))


def test_red_telemetry_ids(shared) -> None:
    """[G3 · telemetry-ids] A tick prompt closes under a tag the tick guard does not know."""
    _prove(shared, "telemetry-ids", lambda t: _replace_once(
        t, "integrations/scheduler/agent-lens-nightly.md",
        "close-tick.sh scheduler/agent-lens", "close-tick.sh scheduler/planted-tag"))


def test_red_write_territory(shared) -> None:
    """The table names a program that never writes the file."""
    _prove(shared, "write-territory", lambda t: _replace_once(
        t, "zettelkasten/_system/docs/write-territory.md",
        "| Concepts in use | `build_concept_registry.py`", "| Concepts in use | `render_tags.py`"))


def test_red_registry_completeness(shared) -> None:
    """A type a program raises loses its row."""
    _prove(shared, "registry-completeness", lambda t: _replace_once(
        t, "zettelkasten/_system/docs/clarifications.md", "| `soul-focus-drift`", "| `planted-type`"))


def test_red_sources_routing(shared) -> None:
    """A shipped metric-day source loses its profile."""
    _prove(shared, "sources-routing", lambda t: _replace_once(
        t, "zettelkasten/_system/scripts/metric_day_profiles.py", '    "oura": BIOMETRIC,\n', ""))


def test_red_telemetry_ids_guard(shared) -> None:
    """The recorder names a sub-agent in a way the table of ids does not know."""
    _prove(shared, "telemetry-ids-guard", lambda t: _replace_once(
        t, "scripts/scheduler/record_tick_telemetry.py", 'return "agent:" +', 'return "planted:" +'))


def test_red_skill_loads(shared) -> None:
    """A skill opens the index of the contract as if the rules stood there."""
    _prove(shared, "skill-loads", lambda t: _replace_once(
        t, "integrations/skills/minder-mem-save/SKILL.md", "\n## ",
        "\nRead `_system/docs/SYSTEM_CONFIG.md` first.\n\n## "))


def test_red_template_live(shared) -> None:
    """[G3 · template-live] A spec section of the AUDIENCES template drifts from the live file."""
    rel = "zettelkasten/_system/registries/AUDIENCES.template.md"

    def plant(t):
        lines = t.read(rel).splitlines(keepends=True)
        start = next(i for i, ln in enumerate(lines)
                     if ln.startswith("## ") and ln.strip() != "## Extensions")
        target = next(i for i in range(start + 1, len(lines)) if lines[i].strip()
                      and not lines[i].startswith("#"))
        lines[target] = lines[target].rstrip("\n") + " Planted drift.\n"
        t.plant(rel, "".join(lines))
    _prove(shared, "template-live", plant)


def test_red_spec_history(shared) -> None:
    """[review-fix K · spec-history] A spec section of the AUDIENCES template changes and
    the shipped spec-section history is not regenerated: the current text's hash is missing."""
    rel = "zettelkasten/_system/registries/AUDIENCES.template.md"

    def plant(t):
        lines = t.read(rel).splitlines(keepends=True)
        start = next(i for i, ln in enumerate(lines)
                     if ln.startswith("## ") and ln.strip() != "## Extensions")
        target = next(i for i in range(start + 1, len(lines)) if lines[i].strip()
                      and not lines[i].startswith("#"))
        lines[target] = lines[target].rstrip("\n") + " Planted unrecorded version.\n"
        t.plant(rel, "".join(lines))
    _prove(shared, "spec-history", plant)


# ---- G5: canon ------------------------------------------------------------ #

def test_red_glossary(shared) -> None:
    """[G5 · glossary] A banned synonym in shipped prose (green once G5's sweep is complete)."""
    _prove(shared, "glossary", lambda t: t.plant(
        "scripts/planted-glossary.md",
        # assembled at run time: this module ships, and the banned word must not sit in it
        "# Planted\n\nEvery " + "fri" + "end runs their own clone.\n"))


def test_red_contract_anchors(shared) -> None:
    """[G5 · contract-anchors] A shipped file cites a section a contract document lacks."""
    _prove(shared, "contract-anchors", lambda t: t.plant(
        "scripts/planted-anchor.md", "# Planted\n\nSee SYSTEM_CONFIG.md §99.9 for the rule.\n"))


def test_red_codex_chain(shared) -> None:
    """[G5 · codex-chain] The root AGENTS.md grows past 32 KiB."""
    _prove(shared, "codex-chain", lambda t: _append(
        t, "AGENTS.md", "\n" + "planted padding line to grow the codex chain past its budget\n" * 600))


# ---- G6: tracked secrets -------------------------------------------------- #

def test_red_tracked_secrets(shared) -> None:
    """[G6 · tracked-secrets] A secret-bearing file name in git's index (needs G6's script tracked)."""
    _prove(shared, "tracked-secrets", lambda t: t.plant(".env.planted", "TOKEN=planted\n"))


# ---- PR 2 · G1: the canon rows, doc reachability, the maintainer class ------ #
#
# Each plant targets a file PR 2 creates (`dev/…`, the new `AGENTS.md`), so the
# GREEN half of these tests needs G4's `dev/` and G6's `AGENTS.md`; the RED half
# needs the row active (G1). A plant is chosen so that only its own row can see it.

def _insert_after_heading(tree: TT.ThrowawayTree, rel: str, contains: str, text: str) -> None:
    lines = tree.read(rel).splitlines(keepends=True)
    index = next((i for i, ln in enumerate(lines)
                  if ln.startswith("#") and contains in ln), None)
    assert index is not None, f"{rel} has no heading containing {contains!r} — re-anchor this plant"
    lines.insert(index + 1, text)
    tree.plant(rel, "".join(lines))


def test_red_canon_dev_paths(shared) -> None:
    """[G1 · canon-dev-paths] dev/ names a script that does not exist."""
    _prove(shared, "canon-dev-paths", lambda t: _append(
        t, "dev/writing.md", "\nSee `scripts/planted_missing_script.py` for the planted rule.\n"))


def test_red_canon_not_here(shared) -> None:
    """[G1 · canon-not-here] a `Not here` clause no `Owns` phrase of its target claims."""
    _prove(shared, "canon-not-here", lambda t: _replace_once(
        t, "dev/writing.md", "Not here → ",
        "Not here → a planted phrase nobody owns: `dev/README.md`; "))


def test_red_canon_kind_coverage(shared) -> None:
    """[G1 · canon-kind-coverage] a shipped path that no part kind of dev/map.md covers."""
    def plant(t):
        _replace_once(t, ".engine-manifest.yml", "\nengine:\n", "\nengine:\n  - planted-kindless/\n")
        t.plant("planted-kindless/planted.txt", "planted\n")
    _prove(shared, "canon-kind-coverage", plant)


def test_red_canon_review_checks(shared) -> None:
    """[G1 · canon-review-checks] a rule section no review check asks."""
    _prove(shared, "canon-review-checks", lambda t: _append(
        t, "dev/writing.md", "\n## Planted unreviewed rule\n\nA rule no check asks.\n"))


def test_red_canon_hot_facts(shared) -> None:
    """[G1 · canon-hot-facts] an Authorship bullet that ends with no home."""
    _prove(shared, "canon-hot-facts", lambda t: _insert_after_heading(
        t, "AGENTS.md", "Authorship", "\n- A planted fact that names no home.\n"))


def test_red_canon_decisions(shared) -> None:
    """[G1 · canon-decisions] an operational dev/ file cites a decision number."""
    _prove(shared, "canon-decisions", lambda t: _append(
        t, "dev/writing.md", "\nThis planted rule exists because of ADR-001.\n"))


def test_red_canon_write_zones(shared) -> None:
    """[G1 · canon-write-zones] the ownership module calls a dev/ file the owner's."""
    _prove(shared, "canon-write-zones", lambda t: _replace_once(
        t, "scripts/lib/ownership.py", "OWNER_DATA_FILES: tuple[str, ...] = (\n",
        'OWNER_DATA_FILES: tuple[str, ...] = (\n    "dev/glossary.md",\n'))


def test_red_skills_maintainer_class(shared) -> None:
    """[G7/G1 · skills-maintainer-class] a discovery entry that is neither an engine
    skill nor a maintainer-only one (a real directory in the authoring tree)."""
    _prove(shared, "skills-maintainer-class", lambda t: t.plant(
        ".claude/skills/planted-stray/SKILL.md",
        "---\nname: planted-stray\ndescription: a planted stray entry\n---\n\n# Planted\n"))


def _plant_kind_row(t: TT.ThrowawayTree, values: dict) -> None:
    """Insert a row into `dev/map.md → Part kinds`, cells placed by the header's names."""
    rel = "dev/map.md"
    lines = t.read(rel).splitlines(keepends=True)
    start = next((i for i, ln in enumerate(lines)
                  if ln.startswith("#") and "Part kinds" in ln), None)
    assert start is not None, "dev/map.md has no `Part kinds` heading — re-anchor this plant"
    header = next(i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("|"))
    names = [c.strip().strip("`*").casefold() for c in lines[header].strip().strip("|").split("|")]
    row = "| " + " | ".join(values.get(name, "planted") for name in names) + " |\n"
    lines.insert(header + 2, row)
    t.plant(rel, "".join(lines))


def test_red_docs_reachable(shared) -> None:
    """[G1 · docs-reachable] a shipped doc of a `doc` kind that nothing names.

    A new kind is planted with its own manifest entry, so no existing directory
    pointer can reach the planted doc; its only mention is the kind's glob."""
    def plant(t):
        _replace_once(t, ".engine-manifest.yml", "\nengine:\n", "\nengine:\n  - planted-docs/\n")
        t.plant("planted-docs/guide.md", "# A planted guide\n")
        _plant_kind_row(t, {"kind": "planted doc", "globs": "`planted-docs/*.md`",
                            "doc": "yes"})
    _prove(shared, "docs-reachable", plant)


def test_red_retired_doc_homes(shared) -> None:
    """[G5 · retired-doc-homes] a retired engine document with no row in
    `dev/map.md → Retired engine documents`."""
    _prove(shared, "retired-doc-homes", lambda t: _replace_once(
        t, ".engine-manifest.yml", "\nretired:\n",
        "\nretired:\n  - docs/planted-retired-guide.md\n"))


# ---- PR 5: one entry -------------------------------------------------------- #

def test_red_one_entry(shared) -> None:
    """[one-entry] the release ships a second entry beside `AGENTS.md`."""
    def plant(tree):
        tree.plant(".claude/CLAUDE.md", b"# Another entry\n")
        _replace_once(tree, ".engine-manifest.yml", "\n  - AGENTS.md\n",
                      "\n  - AGENTS.md\n  - .claude/CLAUDE.md\n")
    _prove(shared, "one-entry", plant)


# ---- PR 3: the installer's tables, the runtimes page, the interpreter ------- #

RUNTIMES_PAGE = "docs/runtimes.md"


def test_red_portability_bare_python(shared) -> None:
    """[PR 3 · portability-bare-python] a shipped script that calls `python3` by name."""
    _prove(shared, "portability-bare-python", lambda t: t.plant(
        "scripts/planted_bare_python.sh",
        "#!/usr/bin/env bash\nset -euo pipefail\npython3 scripts/verify.py --list\n"))


def test_red_global_table(shared) -> None:
    """[PR 3 · global-table] a global rule no row of the installer's table delivers."""
    _prove(shared, "global-table", lambda t: t.plant(
        "integrations/claude-code/rules/planted.md", "# A planted rule\n"))


def test_red_runtimes_table(shared) -> None:
    """[PR 3 · runtimes-table] a cell of the generated table edited by hand."""
    _prove(shared, "runtimes-table", lambda t: _replace_once(
        t, RUNTIMES_PAGE, "| codex | installed |", "| codex | documented |"))


OLD_SKILL = "integrations/claude-code/skills/minder-mem-save"


def test_red_moved_forwarders(shared) -> None:
    """[moved-forwarders] a real file where the source holds a link to the new place."""
    def plant(t):
        assert (t.root / OLD_SKILL).is_symlink(), f"{OLD_SKILL} is no link to the new place yet"
        t.plant(OLD_SKILL, "a text of its own\n")
    _prove(shared, "moved-forwarders", plant)


def test_red_published_interfaces(shared) -> None:
    """[published-interfaces] a path that something outside the clone holds is gone."""
    _prove(shared, "published-interfaces",
           lambda t: t.remove("integrations/claude-code/SETUP_PROMPT.md"))


def _runtime_stubs(folder: Path, versions: dict) -> None:
    for command, said in versions.items():
        stub = folder / command
        stub.write_text(f"#!/bin/sh\necho '{said}'\n", encoding="utf-8")
        stub.chmod(0o755)


@pytest.mark.skipif(os.name == "nt", reason="the stub runtimes are POSIX scripts")
def test_red_stale_stamps(shared, tmp_path, monkeypatch) -> None:
    """[PR 3 · stale-stamps] a diff that touches delivery, over a page with one
    fact proven on another version than the installed one.

    The row compares with `origin/main`, so the copy gets that ref at its own
    commit and the page is planted without a commit. The page is delivery itself:
    with every stamp at the installed version the same diff is green."""
    import re

    _runtime_stubs(tmp_path, {"claude": "9.9.9 (Claude Code)", "codex": "codex-cli 9.9.9"})
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    ref = "refs/remotes/origin/main"
    current, stamps = re.subn(r"(`LIVE (?:Claude Code|codex-cli)) \d+\.\d+\.\d+", r"\1 9.9.9",
                              shared.read(RUNTIMES_PAGE))
    assert stamps, f"{RUNTIMES_PAGE} holds no version stamp — re-anchor this planted defect"
    # A fact of each program, whichever of them the page has proven live.
    current += "".join(f"\n| P{n} | planted | `LIVE {name} 9.9.9, 2026-01-01, planted` |"
                       for n, name in enumerate(("Claude Code", "codex-cli"))) + "\n"
    stale = current.replace("`LIVE Claude Code 9.9.9", "`LIVE Claude Code 9.9.8", 1)
    _git(shared.root, "update-ref", ref, "HEAD")
    try:
        shared.plant(RUNTIMES_PAGE, stale)
        _assert_red(shared.verify("--only", "stale-stamps"), "stale-stamps")
        shared.plant(RUNTIMES_PAGE, current)
        _assert_green(shared.verify("--only", "stale-stamps"), "stale-stamps")

        # Without Codex on the machine the stamps of Claude Code are still compared.
        (tmp_path / "codex").unlink()
        monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path), "/usr/bin", "/bin"]))
        only = ("--rule", "stale-stamps", "--root", str(shared.root))
        shared.plant(RUNTIMES_PAGE, stale)
        one = shared.run("scripts/check_runtimes.py", *only)
        assert one.returncode == 1, one.stdout + one.stderr
        shared.plant(RUNTIMES_PAGE, current.replace("codex-cli 9.9.9", "codex-cli 9.9.8"))
        one = shared.run("scripts/check_runtimes.py", *only)
        assert one.returncode == 0, one.stdout + one.stderr
        assert "codex" in one.stdout, "the runtime that was not checked is not named"
    finally:
        shared.restore()
        _git(shared.root, "update-ref", "-d", ref)
