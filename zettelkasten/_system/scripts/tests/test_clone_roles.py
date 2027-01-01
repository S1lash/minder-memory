"""Clone roles — what a user's clone holds, and how the checks treat it.

The role is read from the tree (`AGENTS.md → 1. Which clone this is`): a clone
without `maintainer/` is a user's. Three behaviours follow from that and are
pinned here, each with a sibling that proves the check is sharp:

- `upstream-notes/` is owner space. A user's agent drafts a contribution note
  there instead of editing the engine; the manifest never classes it engine or
  template, `lib.ownership.in_owner_space` calls it the owner's, the canon
  check never treats it as a maintainer-only path, and the release never ships
  a file planted in it.
- A tree without `maintainer/` is never red by construction. The assembled
  release of this tree (what a user clones) and an authoring-shaped tree
  without `maintainer/` (a fork of the source) run the canon check, and the
  released tree `verify --fast`, with no row red — while a real defect planted
  in either is still red.
- The user branch of `AGENTS.md → 2. Authorship` names the two homes a user's
  agent needs when it meets an engine defect: the note directory
  `upstream-notes/`, and `docs/upstream-sync.md` for what to do meanwhile. Both
  resolve: the note directory is owner space, the sync doc exists and ships.

None of these pins a sentence: they read classifications, exit codes, red rows
and code spans, so the canon's wording stays free to change.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_THIS = Path(__file__).resolve()
REPO = _THIS.parents[4]
SCRIPTS = REPO / "scripts"
sys.path.insert(0, str(SCRIPTS))

from lib import manifest as lm  # noqa: E402
from lib import ownership  # noqa: E402

NOTES_DIR = "upstream-notes/"
SYNC_DOC = "docs/upstream-sync.md"
NOTE_PATHS = (
    NOTES_DIR,
    NOTES_DIR + "2026-10-22-help-header.md",
    NOTES_DIR + "archive/2026-09-01-older-note.md",
)
SHIPPING = ("engine", "template")

# A dead pointer planted into a `dev/` file of a copy: the real defect the
# sibling tests expect to stay red.
DEAD_POINTER = "\nSee `dev/closure.md → No such heading in any clone`.\n"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def _commit_all(root: Path) -> None:
    _git(root.parent, "init", "--quiet", str(root))
    _git(root, "config", "user.email", "roles@test")
    _git(root, "config", "user.name", "roles")
    _git(root, "config", "core.autocrlf", "false")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "--allow-empty", "-m", "seed")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k != "MINDER_MEMORY_BASE"}


def _run(script: Path, *args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(script), *args], capture_output=True,
                          encoding="utf-8", errors="replace", timeout=timeout, env=_env())


def _out(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + (proc.stderr or "")


def _red_lines(output: str) -> list[str]:
    return [ln for ln in output.splitlines() if re.search(r"\bRED\b", ln)]


def _require_authoring_tree() -> dict:
    manifest = lm.load_manifest(REPO)
    if not lm.is_authoring_tree(REPO, manifest):
        pytest.skip("released clone: these trees are assembled from the authoring tree")
    return manifest


# --------------------------------------------------------------------------- #
# 1. `upstream-notes/` is owner space
# --------------------------------------------------------------------------- #

def _shipping_classes(sections: dict) -> list[tuple[str, tuple[str, str]]]:
    """The note paths a manifest classes engine or template — each with the
    entry that claims it. Empty is the only acceptable answer."""
    out = []
    for rel in NOTE_PATHS:
        found = lm.classify(rel, sections)
        if found is not None and found[0] in SHIPPING:
            out.append((rel, found))
    return out


def test_the_manifest_never_classes_upstream_notes_engine_or_template() -> None:
    assert _shipping_classes(lm.load_manifest(REPO)) == []


def test_a_manifest_that_ships_upstream_notes_is_caught() -> None:
    """SIBLING (the check is sharp): the same question over the real manifest
    with `upstream-notes/` added under `engine:` names every note path."""
    sections = dict(lm.load_manifest(REPO))
    sections["engine"] = list(sections.get("engine") or []) + [NOTES_DIR]
    assert [rel for rel, _ in _shipping_classes(sections)] == list(NOTE_PATHS)


def test_upstream_notes_is_owner_space() -> None:
    """`ownership.in_owner_space` is the one answer to «whose path is this»: a
    note directory the user's agent writes and the user forwards is theirs.
    Declared in `scripts/lib/ownership.py` (outside the base nothing is the
    owner's unless declared)."""
    not_owner = [rel for rel in NOTE_PATHS if not ownership.in_owner_space(rel, REPO)]
    assert not not_owner, f"not owner space: {not_owner}"
    assert not ownership.is_engine_path(NOTES_DIR, REPO)


def test_a_shipped_neighbour_is_not_owner_space() -> None:
    """SIBLING: the declaration is not a blanket — the sync doc beside the
    notes' story is the engine's, shipped, and not the owner's."""
    assert ownership.is_engine_path(SYNC_DOC, REPO)
    assert not ownership.in_owner_space(SYNC_DOC, REPO)


def test_the_canon_check_never_treats_upstream_notes_as_maintainer_only() -> None:
    """Every clone may hold `upstream-notes/`, so user-facing canon names it
    freely; a maintainer-only class (an `exclude:` entry outside the base) would
    turn each mention into a red `dev-references` finding."""
    import check_canon  # noqa: PLC0415

    canon = check_canon.Canon(REPO)
    held = [rel for rel in NOTE_PATHS if canon.maintainer_scope(rel)]
    assert not held, f"treated as maintainer-only: {held}"
    assert canon.maintainer_scope("maintainer/"), (
        "SIBLING: `maintainer/` itself must stay maintainer-only")


def _planted_tree(tmp_path: Path, *, git: bool) -> Path:
    """A tree under the real manifest holding a planted note and the sync doc."""
    root = (tmp_path / ("git" if git else "walk")).resolve()
    shutil.copy2(REPO / ".engine-manifest.yml", _dest(root, ".engine-manifest.yml"))
    _write(root / "AGENTS.md", "# Agents\n")
    _write(root / SYNC_DOC, "# Upstream sync\n")
    for rel in NOTE_PATHS[1:]:
        _write(root / rel, "# A contribution note\n\nA synthetic reproduction.\n")
    if git:
        _commit_all(root)
    return root


def _dest(root: Path, rel: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


@pytest.mark.parametrize("git", [True, False], ids=["git", "no-git"])
def test_shipped_files_never_lists_a_planted_note(tmp_path, git) -> None:
    root = _planted_tree(tmp_path, git=git)
    shipped = set(lm.shipped_files(root, lm.load_manifest(root)).paths)
    assert not [p for p in shipped if p.startswith(NOTES_DIR)], sorted(shipped)
    assert SYNC_DOC in shipped, f"SIBLING: the sync doc beside it ships: {sorted(shipped)}"


def test_the_release_never_copies_a_planted_note(tmp_path, capsys) -> None:
    """The release's own copier over every manifest entry: the note stays
    behind, the sync doc is copied."""
    import release_engine  # noqa: PLC0415

    root = _planted_tree(tmp_path, git=True)
    manifest = lm.load_manifest(root)
    shipped = lm.shipped_files(root, manifest)
    target = tmp_path / "release-target"
    seed_skill = {p.rstrip("/") for p in manifest.get("seed_skill") or []}
    for section in SHIPPING:
        for entry in manifest.get(section) or []:
            strip = section == "template" and entry.rstrip("/") not in seed_skill
            release_engine.copy_path(root, target, entry, strip_template=strip, dry_run=False,
                                     manifest=manifest, skipped={}, shipped=shipped)
    capsys.readouterr()   # entries this small tree lacks print «missing in source»
    released = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
    assert not [p for p in released if p.startswith(NOTES_DIR)], sorted(released)
    assert SYNC_DOC in released, sorted(released)


# --------------------------------------------------------------------------- #
# 2. A tree without `maintainer/` is never red by construction
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def released_tree(tmp_path_factory) -> Path:
    """This tree's release, assembled by `release_engine.py` and committed —
    what a user's fresh clone holds."""
    _require_authoring_tree()
    target = tmp_path_factory.mktemp("release") / "skeleton"
    proc = _run(SCRIPTS / "release_engine.py", "--target", str(target), "--skip-gates")
    assert proc.returncode == 0, _out(proc)
    assert not (target / "maintainer").exists(), "a release never carries maintainer/"
    _commit_all(target)
    return target


# The owner-data folders whose bulk the canon check never reads; a fork of the
# source carries them, but copying them only slows the test. What the manifest
# ships from under them (READMEs, seeds) is kept.
_BULK = tuple(f"{ownership.BASE_PREFIX}{d}/" for d in (
    "_records", "_sources", "1_projects", "2_areas", "3_resources", "4_archive",
    "5_meta/mocs", "6_posts"))


@pytest.fixture(scope="module")
def fork_tree(tmp_path_factory) -> Path:
    """An authoring-shaped tree without `maintainer/`: this tree's files — the
    template sources, `dev/`, the design records — minus `maintainer/` and the
    owner-data bulk. `is_authoring_tree` calls it authoring; the role test of
    `AGENTS.md` section 1 calls it a clone without the maintainer layer."""
    from lib.tree import listed_files  # noqa: PLC0415

    manifest = _require_authoring_tree()
    shipped = set(lm.shipped_files(REPO, manifest).paths)
    root = (tmp_path_factory.mktemp("fork") / "fork").resolve()
    for rel in listed_files(REPO).paths:
        if rel.startswith("maintainer/") or (rel.startswith(_BULK) and rel not in shipped):
            continue
        src = REPO / rel
        if src.is_symlink():
            os.symlink(os.readlink(src), _dest(root, rel))
        elif src.is_file():
            shutil.copy2(src, _dest(root, rel))
    assert lm.is_authoring_tree(root, lm.load_manifest(root)), "the fork must be authoring-shaped"
    assert not (root / "maintainer").exists()
    return root


def _defective_copy(tree: Path, tmp_path: Path) -> Path:
    """A copy of `tree` with one real defect: a dead pointer in `dev/`."""
    copy = tmp_path / "defective"
    shutil.copytree(tree, copy, symlinks=True)
    with open(copy / "dev" / "verification.md", "a", encoding="utf-8", newline="\n") as handle:
        handle.write(DEAD_POINTER)
    return copy


def test_the_release_is_green_on_every_canon_rule(released_tree) -> None:
    proc = _run(SCRIPTS / "check_canon.py", "--root", str(released_tree))
    assert proc.returncode == 0 and not _red_lines(_out(proc)), _out(proc)


def test_the_release_runs_verify_fast_with_no_red_row(released_tree) -> None:
    """The release's own `verify.py`, run the way a user runs it in their clone."""
    proc = _run(released_tree / "scripts" / "verify.py", "--fast")
    output = _out(proc)
    assert not _red_lines(output), output
    assert proc.returncode == 0, output


def test_a_real_defect_in_the_release_is_still_red(released_tree, tmp_path) -> None:
    """SIBLING: the release is green because it is sound, not because nothing
    is looked at — a dead `dev/` pointer is red in the check and in `verify`."""
    copy = _defective_copy(released_tree, tmp_path)
    proc = _run(SCRIPTS / "check_canon.py", "--root", str(copy), "--rule", "dev-references")
    assert proc.returncode == 1 and "No such heading in any clone" in _out(proc), _out(proc)
    proc = _run(copy / "scripts" / "verify.py", "--fast", "--only", "canon-dev-paths")
    assert proc.returncode == 1 and _red_lines(_out(proc)), _out(proc)


def test_a_fork_without_maintainer_is_green_on_every_canon_rule(fork_tree) -> None:
    """The maintainer-only paths `dev/` and `AGENTS.md` section 1 name are not
    looked for where `maintainer/` is absent: no `canon-dev-paths` /
    `canon-hot-facts` row a user or a contributor cannot make green."""
    proc = _run(SCRIPTS / "check_canon.py", "--root", str(fork_tree))
    output = _out(proc)
    dead = [ln for ln in output.splitlines() if "maintainer/" in ln and "does not exist" in ln]
    assert not dead, "maintainer-only paths reported dead:\n" + "\n".join(dead)
    assert proc.returncode == 0 and not _red_lines(output), output


def test_a_fork_without_maintainer_runs_the_two_canon_rows_of_verify_green(fork_tree) -> None:
    proc = _run(fork_tree / "scripts" / "verify.py", "--fast",
                "--only", "canon-dev-paths,canon-hot-facts")
    output = _out(proc)
    assert proc.returncode == 0 and not _red_lines(output), output


def test_a_real_defect_in_a_fork_without_maintainer_is_still_red(fork_tree, tmp_path) -> None:
    """SIBLING: in the fork, too, a dead `dev/` pointer is red."""
    copy = _defective_copy(fork_tree, tmp_path)
    proc = _run(SCRIPTS / "check_canon.py", "--root", str(copy), "--rule", "dev-references")
    assert proc.returncode == 1 and "No such heading in any clone" in _out(proc), _out(proc)


# --------------------------------------------------------------------------- #
# 3. The user branch of `AGENTS.md → 2. Authorship` names homes that resolve
# --------------------------------------------------------------------------- #

_SPAN = re.compile(r"`([^`]+)`")


def _user_branch(agents: str) -> str:
    """The text of section 2 under its user-clone label: from a non-bullet line
    ending in `:` that mentions a user, to the next such label or the section's
    end. Empty when section 2 or the label is missing."""
    lines = agents.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.match(r"##\s+2\.", ln)), None)
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
               len(lines))
    section = lines[start + 1:end]

    def is_label(line: str) -> bool:
        s = line.strip()
        return bool(s) and not s.startswith(("-", "*", "|")) and s.endswith(":")

    out: list[str] = []
    inside = False
    for line in section:
        if is_label(line):
            inside = "user" in line.casefold()
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def _missing_homes(agents: str) -> list[str]:
    """Which of the two homes the user branch fails to name as a code span."""
    spans = [s.strip() for s in _SPAN.findall(_user_branch(agents))]
    missing = []
    if not any(s.startswith(NOTES_DIR) for s in spans):
        missing.append(NOTES_DIR)
    if not any(s == SYNC_DOC or s.startswith(SYNC_DOC + " ") for s in spans):
        missing.append(SYNC_DOC)
    return missing


def test_the_user_branch_names_the_note_directory_and_the_sync_doc() -> None:
    agents = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    assert _user_branch(agents).strip(), "AGENTS.md section 2 has no user-clone branch"
    missing = _missing_homes(agents)
    assert not missing, f"the user branch of AGENTS.md section 2 does not name: {missing}"


@pytest.mark.parametrize("text, missing", [
    ("## 2. Authorship\n\nIn the maintainer's clone:\n\n- `upstream-notes/` → dev/x.md\n\n"
     "In a user's clone:\n\n- A note in `upstream-notes/<date>-<slug>.md`; meanwhile "
     "`docs/upstream-sync.md → While a fix is pending` → dev/x.md\n\n## 3. Next\n", []),
    ("## 2. Authorship\n\nIn a user's clone:\n\n- Meanwhile `docs/upstream-sync.md` → dev/x.md\n"
     "\n## 3. Next\n\n- `upstream-notes/` here is outside section 2\n", [NOTES_DIR]),
    ("## 2. Authorship\n\nIn the maintainer's clone:\n\n- `docs/upstream-sync.md` → dev/x.md\n\n"
     "In a user's clone:\n\n- A note in `upstream-notes/` → dev/x.md\n", [SYNC_DOC]),
], ids=["both-named", "notes-outside-the-branch", "sync-doc-in-the-maintainer-branch"])
def test_the_user_branch_reader_accepts_and_rejects(text, missing) -> None:
    """SIBLING: the reader finds both homes in a user branch, and does not
    count a name that stands outside it."""
    assert _missing_homes(text) == missing


def _role_bullet(agents: str, word: str) -> str:
    """The bullet of section 1 whose bold name holds `word`, or ""."""
    section = re.search(r"(?ms)^## 1\..*?(?=^## |\Z)", agents)
    for line in (section.group(0) if section else "").splitlines():
        name = re.match(r"- \*\*([^*]+)\*\*", line)
        if name and word in name.group(1).casefold():
            return line
    return ""


def test_the_entry_names_the_contributors_fork() -> None:
    """A fork and a user's clone hold the same files, so the entry says who
    decides, where a change goes, and which copy is no fork whatever is said."""
    agents = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    fork = _role_bullet(agents, "fork")
    assert fork, "AGENTS.md section 1 names no fork role"
    spans = _SPAN.findall(fork)
    for home in ("AGENTS.local.md", "CONTRIBUTING.md", "zettelkasten/_records/"):
        assert home in spans, f"the fork role does not name {home}"
    assert "fork" in _role_bullet(agents, "user"), "the user role does not exclude a fork"
    labels = [ln for ln in agents.splitlines() if ln.endswith(":") and "fork" in ln]
    assert labels, "AGENTS.md section 2 gives a fork no rules"


@pytest.mark.parametrize("text, found", [
    ("## 1. Which\n\n- **User** — no fork here\n\n## 2. Next\n\n- **A fork** — late\n", False),
    ("## 1. Which\n\n- **Contributor's fork** — `CONTRIBUTING.md`\n\n## 2. Next\n", True),
], ids=["named-outside-the-role", "named"])
def test_the_role_reader_accepts_and_rejects(text, found) -> None:
    assert bool(_role_bullet(text, "fork")) is found


def test_contributing_agrees_with_the_fork_role() -> None:
    """A contributor is told how the entry learns of the fork, never that it
    takes the fork for somebody's base."""
    paragraphs = [" ".join(p.split()) for p in
                  (REPO / "CONTRIBUTING.md").read_text(encoding="utf-8").split("\n\n")]
    assert not [p for p in paragraphs if "every copy but the maintainer's" in p]
    assert [p for p in paragraphs
            if "fork" in p and "`AGENTS.local.md`" in p and "`AGENTS.md`" in p]


def test_the_sync_doc_exists_and_ships() -> None:
    manifest = lm.load_manifest(REPO)
    assert (REPO / SYNC_DOC).is_file(), f"{SYNC_DOC} does not exist"
    found = lm.classify(SYNC_DOC, manifest)
    assert found is not None and found[0] == "engine", found
    assert SYNC_DOC in lm.shipped_files(REPO, manifest).paths


# --------------------------------------------------------------------------- #
# 4. «Does this tree hold the maintainer layer?» has one home
# --------------------------------------------------------------------------- #
#
# The role test of `AGENTS.md → 1. Which clone this is` is asked by four
# consumers: the canon check (are maintainer-only pointers looked for), verify
# (`--local` prints), the `skeleton-leaks` invariant and the release's own leak
# refusal. One helper answers it — `lib.manifest.holds_maintainer_layer(root)`,
# beside `is_authoring_tree` — and every consumer gives that answer, whatever
# shape the thing at `maintainer` has. The answer is the strict one the leak
# checks need: ANYTHING at `maintainer` — a directory (empty or not), a plain
# file, a link to a directory, a dangling link — means the layer is held; only
# an absent path means it is not. A weaker answer would let a release ship a
# file or a link named `maintainer`.

def _place(root: Path, shape: str, outside: Path) -> None:
    """Put `shape` at `root/maintainer`; `outside` is a scratch directory."""
    path = root / "maintainer"
    if shape == "absent":
        return
    if shape == "directory":
        _write(path / "README.md", "# Maintainer layer\n")
    elif shape == "empty-directory":
        path.mkdir(parents=True)
    elif shape == "file":
        _write(path, "")
    else:
        target = outside / "maintainer-target"
        if shape == "link-to-directory":
            target.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(target, path, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            pytest.skip(f"symbolic links are not available here: {exc}")


SHAPES = {
    "absent": False,
    "directory": True,
    "empty-directory": True,
    "file": True,
    "link-to-directory": True,
    "dangling-link": True,
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_role_test_has_one_home(tmp_path, shape) -> None:
    holds_maintainer_layer = getattr(lm, "holds_maintainer_layer", None)
    assert holds_maintainer_layer is not None, (
        "lib.manifest has no holds_maintainer_layer(root): the role test has no one home")
    root = tmp_path / "tree"
    root.mkdir()
    _place(root, shape, tmp_path)
    assert holds_maintainer_layer(root) is SHAPES[shape], shape


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_canon_check_answers_the_role_test_alike(tmp_path, shape) -> None:
    """Held: the maintainer pointers of `AGENTS.md` section 1 are looked for
    (and, the layer holding no `MAINTAINER.md`, reported). Not held: not looked
    for."""
    sys.path.insert(0, str(_THIS.parent))
    import test_check_canon as tcc  # noqa: PLC0415

    root = tcc._canon_tree(tmp_path / "canon", tcc._without_maintainer(tcc._canon_files()))
    _place(root, shape, tmp_path)
    output = tcc._out(tcc._rule(root, "hot-facts"))
    looked_for = "maintainer pointer" in output
    assert looked_for is SHAPES[shape], f"{shape}: looked for = {looked_for}\n{output}"


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_verify_local_answers_the_role_test_alike(tmp_path, shape) -> None:
    import verify  # noqa: PLC0415

    root = tmp_path / "tree"
    root.mkdir()
    _place(root, shape, tmp_path)
    prints = verify._local_prints(root, None, "n/a — test")
    not_a_maintainer_clone = any("not a maintainer clone" in str(p.get("value")) for p in prints)
    assert (not not_a_maintainer_clone) is SHAPES[shape], f"{shape}: {prints}"


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_leak_invariant_answers_the_role_test_alike(tmp_path, shape) -> None:
    from lib import invariants  # noqa: PLC0415

    root = tmp_path / "tree"
    root.mkdir()
    _place(root, shape, tmp_path)
    result = invariants._maintainer_only_not_shipped(root)
    assert (result.status != invariants.GREEN) is SHAPES[shape], f"{shape}: {result}"


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_release_refusal_answers_the_role_test_alike(tmp_path, shape) -> None:
    import release_engine  # noqa: PLC0415

    root = tmp_path / "tree"
    root.mkdir()
    _place(root, shape, tmp_path)
    assert bool(release_engine.maintainer_paths(root)) is SHAPES[shape], shape


# --------------------------------------------------------------------------- #
# 5. `verify --fast` on a fork without the maintainer layer exits 0
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def fork_repo(fork_tree, tmp_path_factory) -> Path:
    """The fork as a committed repository — a contributor's clone of it."""
    root = (tmp_path_factory.mktemp("fork-repo") / "fork").resolve()
    shutil.copytree(fork_tree, root, symlinks=True)
    _commit_all(root)
    return root


@pytest.mark.parametrize("args", [("--fast",), ()], ids=["fast", "full"])
def test_a_fork_without_maintainer_has_no_maintainer_tests_to_run(fork_tree, args) -> None:
    proc = _run(fork_tree / "scripts" / "verify.py", *args, "--only", "maintainer-tests")
    output = _out(proc)
    lines = [ln for ln in output.splitlines() if "maintainer-tests" in ln]
    assert any("not applicable" in ln for ln in lines), output
    assert proc.returncode == 0, output


def test_a_fork_without_maintainer_runs_verify_fast_to_exit_0(fork_repo) -> None:
    """By construction: no row red and none that could not run, because nothing
    the fork cannot hold is asked of it."""
    proc = _run(fork_repo / "scripts" / "verify.py", "--fast")
    output = _out(proc)
    assert not _red_lines(output), output
    assert proc.returncode == 0, output
