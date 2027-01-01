"""One manifest precedence rule, one function — `lib.manifest.classify`.

The manifest's sections overlap on purpose: `zettelkasten/_system/state/` is
`exclude:` while `zettelkasten/_system/state/batches/README.md` beneath it is
`engine:`. Without a stated rule every reader picked its own — release shipped
the nested engine file, `scan_targets` subtracted it, `in_owner_space` called it
the owner's — so the same 22 files were shipped by one tool and never scanned by
two others (PRE-FLIGHT P1).

The rule (PR1-D3): every `engine:` / `template:` / `exclude:` entry that covers a
path is a candidate; a file entry covers itself, a `dir/` entry everything under
it, a `*` segment exactly one path segment; the most specific candidate wins
(an exact file entry first, then the number of path segments, then the number
of literal — non-`*` — segments); two candidates of DIFFERENT sections at equal
specificity are a manifest defect, `lib.manifest.ManifestTieError`. `seed_skill:`
and `retired:` classify nothing.

Every consumer of the rule is pinned here: `classify` itself, `scan_targets`,
the release copier, `retire_paths`' coverage test, and
`ownership.in_owner_space` over the real tracked tree.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

_THIS = Path(__file__).resolve()
REPO_ROOT = _THIS.parents[4]
SCRIPTS = REPO_ROOT / "scripts"
DATA = _THIS.parent / "fixtures" / "manifest_precedence"
sys.path.insert(0, str(SCRIPTS))

from lib import manifest as lm  # noqa: E402
from lib import ownership  # noqa: E402

def _classify(rel: str, sections: dict):
    return lm.classify(rel, sections)


def _data_lines(name: str) -> list[str]:
    text = (DATA / name).read_text(encoding="utf-8")
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]


def _tracked(root: Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"],
                         capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def _write(root: Path, rel: str, text: str = "x\n") -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _require_authoring_tree() -> dict:
    """The real-tree expectations describe the AUTHORING tree.

    A released clone holds `SOUL.md` where this tree holds `SOUL.template.md`,
    so its table is a different one — the suite runs there too (the update asks
    users to run it), and it must not report the authoring tree's numbers as a
    defect of theirs.
    """
    manifest = lm.load_manifest(REPO_ROOT)
    if not lm.is_authoring_tree(REPO_ROOT, manifest):
        pytest.skip("released clone: these expectations belong to the authoring tree")
    return manifest


# --------------------------------------------------------------------------- #
# classify — the rule itself, on fixture sections
# --------------------------------------------------------------------------- #

def test_an_exact_file_entry_beats_the_directory_around_it():
    sections = {
        "exclude": ["zettelkasten/_system/state/"],
        "engine": ["zettelkasten/_system/state/batches/README.md"],
    }
    assert _classify("zettelkasten/_system/state/batches/README.md", sections) == (
        "engine", "zettelkasten/_system/state/batches/README.md")
    assert _classify("zettelkasten/_system/state/log_process.md", sections) == (
        "exclude", "zettelkasten/_system/state/")


def test_an_excluded_file_entry_beats_the_engine_directory_around_it():
    sections = {"engine": ["scripts/"], "exclude": ["scripts/personal.py"]}
    assert _classify("scripts/personal.py", sections) == ("exclude", "scripts/personal.py")
    assert _classify("scripts/keep.py", sections) == ("engine", "scripts/")


def test_a_deeper_directory_beats_a_shallower_one_in_either_direction():
    exclude_inside_engine = {"engine": ["scripts/"], "exclude": ["scripts/private/"]}
    assert _classify("scripts/private/a.py", exclude_inside_engine) == (
        "exclude", "scripts/private/")
    assert _classify("scripts/private/deeper/b.py", exclude_inside_engine) == (
        "exclude", "scripts/private/")
    assert _classify("scripts/a.py", exclude_inside_engine) == ("engine", "scripts/")

    engine_inside_exclude = {"exclude": ["zettelkasten/_system/state/"],
                             "engine": ["zettelkasten/_system/state/batches/"]}
    assert _classify("zettelkasten/_system/state/batches/x.json", engine_inside_exclude) == (
        "engine", "zettelkasten/_system/state/batches/")
    assert _classify("zettelkasten/_system/state/x.md", engine_inside_exclude) == (
        "exclude", "zettelkasten/_system/state/")


def test_a_template_entry_is_classified_as_template():
    sections = {"exclude": ["zettelkasten/_system/views/"],
                "template": ["zettelkasten/_system/views/INDEX.template.md"]}
    assert _classify("zettelkasten/_system/views/INDEX.template.md", sections) == (
        "template", "zettelkasten/_system/views/INDEX.template.md")
    assert _classify("zettelkasten/_system/views/INDEX.md", sections) == (
        "exclude", "zettelkasten/_system/views/")


def test_a_star_matches_exactly_one_segment():
    sections = {"exclude": ["zettelkasten/_system/roles/*/"],
                "engine": ["zettelkasten/_system/roles/_run-frame.md"]}
    assert _classify("zettelkasten/_system/roles/digest/role.md", sections) == (
        "exclude", "zettelkasten/_system/roles/*/")
    assert _classify("zettelkasten/_system/roles/digest/state/deep/x.md", sections) == (
        "exclude", "zettelkasten/_system/roles/*/")
    assert _classify("zettelkasten/_system/roles/_run-frame.md", sections) == (
        "engine", "zettelkasten/_system/roles/_run-frame.md")
    # A file BESIDE the starred directories is not under any of them — reading
    # the star as a plain prefix is the approximation this rule replaces.
    assert _classify("zettelkasten/_system/roles/notes.md",
                     {"exclude": ["zettelkasten/_system/roles/*/"]}) is None


def test_a_star_matches_neither_zero_nor_two_segments():
    sections = {"exclude": ["a/*/c/"]}
    assert _classify("a/x/c/f.md", sections) == ("exclude", "a/*/c/")
    assert _classify("a/c/f.md", sections) is None
    assert _classify("a/x/y/c/f.md", sections) is None


def test_a_star_entry_counts_its_segments_for_specificity():
    sections = {"engine": ["zettelkasten/_system/roles/"],
                "exclude": ["zettelkasten/_system/roles/*/"]}
    assert _classify("zettelkasten/_system/roles/digest/role.md", sections) == (
        "exclude", "zettelkasten/_system/roles/*/")
    assert _classify("zettelkasten/_system/roles/_minder.md", sections) == (
        "engine", "zettelkasten/_system/roles/")


def test_a_file_entry_covers_only_itself():
    sections = {"engine": ["integrations/VERSION"]}
    assert _classify("integrations/VERSION", sections) == ("engine", "integrations/VERSION")
    assert _classify("integrations/VERSION/x", sections) is None
    assert _classify("integrations/VERSION.bak", sections) is None


def test_a_path_no_entry_covers_is_unclassified():
    assert _classify("presentation/index.html", {"engine": ["scripts/"]}) is None


def test_overlay_sections_classify_nothing():
    """`seed_skill:` annotates a path `template:` already holds (SDD §5.8, F46)."""
    rel = "zettelkasten/_system/state/insights-config.yaml.template"
    assert _classify(rel, {"seed_skill": [rel]}) is None
    assert _classify(rel, {"seed_skill": [rel], "template": [rel]}) == ("template", rel)


@pytest.mark.parametrize("rel, sections", [
    ("docs/x.md", {"engine": ["docs/"], "exclude": ["docs/"]}),
    ("a/b.md", {"engine": ["a/b.md"], "template": ["a/b.md"]}),
    ("docs/guide/x.md", {"template": ["docs/guide/"], "exclude": ["docs/guide/"]}),
], ids=["dir-engine-vs-exclude", "file-engine-vs-template", "dir-template-vs-exclude"])
def test_an_equal_specificity_tie_across_sections_is_a_manifest_defect(rel, sections):
    tie_error = lm.ManifestTieError  # outside the block: a missing name is not "a defect raised"
    assert issubclass(tie_error, ValueError)
    with pytest.raises(tie_error) as caught:
        lm.classify(rel, sections)
    message = str(caught.value)
    assert rel in message, f"the defect must name the path: {message}"
    for section, entries in sections.items():
        assert section in message, f"the defect must name each section: {message}"
        for entry in entries:
            assert entry in message, f"the defect must name the colliding entries: {message}"


def test_a_literal_segment_beats_a_star_at_equal_depth():
    """Specificity is (exact file, segments, literal segments): not a tie."""
    sections = {"exclude": ["zettelkasten/_system/roles/*/"],
                "engine": ["zettelkasten/_system/roles/_shared/"]}
    assert _classify("zettelkasten/_system/roles/_shared/frame.md", sections) == (
        "engine", "zettelkasten/_system/roles/_shared/")
    assert _classify("zettelkasten/_system/roles/digest/role.md", sections) == (
        "exclude", "zettelkasten/_system/roles/*/")
    # And the other way round: the literal wins whichever section holds it.
    flipped = {"engine": ["a/*/c/"], "exclude": ["a/b/c/"]}
    assert _classify("a/b/c/f.md", flipped) == ("exclude", "a/b/c/")
    assert _classify("a/x/c/f.md", flipped) == ("engine", "a/*/c/")


def test_two_star_entries_of_equal_specificity_across_sections_tie():
    tie_error = lm.ManifestTieError
    with pytest.raises(tie_error):
        lm.classify("a/x/c/f.md", {"engine": ["a/*/c/"], "exclude": ["a/*/c/"]})


def test_retired_classifies_nothing():
    """A present path under `retired:` is check_retirements' violation, not a class."""
    sections = {"engine": ["scripts/"], "retired": ["scripts/old.py", "scripts/gone/"]}
    assert _classify("scripts/old.py", sections) == ("engine", "scripts/")
    assert _classify("scripts/gone/x.py", sections) == ("engine", "scripts/")
    assert _classify("scripts/old.py", {"retired": ["scripts/old.py"]}) is None


def test_the_same_entry_twice_in_one_section_is_not_a_tie():
    assert _classify("docs/x.md", {"engine": ["docs/", "docs/"]}) == ("engine", "docs/")


def test_equal_depth_entries_of_different_sections_that_do_not_both_cover_are_not_a_tie():
    sections = {"engine": ["docs/a/"], "exclude": ["docs/b/"]}
    assert _classify("docs/a/x.md", sections) == ("engine", "docs/a/")
    assert _classify("docs/b/x.md", sections) == ("exclude", "docs/b/")


def test_classify_reads_both_readers_output_of_the_live_manifest_alike():
    """It has to run in the scheduler sandbox, which has only the lite reader."""
    path = REPO_ROOT / ".engine-manifest.yml"
    lite = {s: lm.read_section_lite(path, s) for s in ("engine", "template", "exclude")}
    full = lm.load_manifest(REPO_ROOT)
    expected = {
        "scripts/verify.py": ("engine", "scripts/"),
        "zettelkasten/_system/state/batches/README.md":
            ("engine", "zettelkasten/_system/state/batches/README.md"),
        "zettelkasten/_system/views/INDEX.template.md":
            ("template", "zettelkasten/_system/views/INDEX.template.md"),
        "zettelkasten/_system/views/INDEX.md": ("exclude", "zettelkasten/_system/views/"),
        "zettelkasten/_records/meetings/x.md": ("exclude", "zettelkasten/_records/meetings/"),
        "zettelkasten/_system/roles/digest/role.md":
            ("exclude", "zettelkasten/_system/roles/*/"),
        "zettelkasten/_system/roles/_run-frame.md":
            ("engine", "zettelkasten/_system/roles/_run-frame.md"),
        "platform/canon-rework/SDD.md": ("exclude", "platform/"),
    }
    for rel, want in expected.items():
        assert _classify(rel, lite) == want, rel
        assert _classify(rel, full) == want, rel


def test_no_tracked_path_has_an_equal_specificity_tie():
    """AC3: 0 ties over the real tree — a tie raises, so none may raise."""
    full = lm.load_manifest(REPO_ROOT)
    for rel in _tracked(REPO_ROOT):
        lm.classify(rel, full)


# --------------------------------------------------------------------------- #
# scan_targets — the gates scan what ships
# --------------------------------------------------------------------------- #

def test_scan_targets_includes_an_engine_file_nested_under_an_exclude_dir(tmp_path):
    _write(tmp_path, "zettelkasten/_system/state/batches/README.md")
    _write(tmp_path, "zettelkasten/_system/state/log_process.md")
    manifest = {"engine": ["zettelkasten/_system/state/batches/README.md"],
                "exclude": ["zettelkasten/_system/state/"]}
    got = {p.relative_to(tmp_path).as_posix() for p in lm.scan_targets(tmp_path, manifest)}
    assert got == {"zettelkasten/_system/state/batches/README.md"}


def test_scan_targets_includes_a_template_file_nested_under_an_exclude_dir(tmp_path):
    _write(tmp_path, "zettelkasten/_system/views/INDEX.template.md")
    _write(tmp_path, "zettelkasten/_system/views/INDEX.md")
    manifest = {"template": ["zettelkasten/_system/views/INDEX.template.md"],
                "exclude": ["zettelkasten/_system/views/"]}
    got = {p.relative_to(tmp_path).as_posix() for p in lm.scan_targets(tmp_path, manifest)}
    assert got == {"zettelkasten/_system/views/INDEX.template.md"}
    assert lm.scan_targets(tmp_path, manifest, include_template=False) == []


def test_scan_targets_still_subtracts_an_exclude_dir_nested_in_an_engine_dir(tmp_path):
    """SIBLING: the rule is "most specific wins", not "engine always wins"."""
    _write(tmp_path, "scripts/keep.py")
    _write(tmp_path, "scripts/private/secret.py")
    _write(tmp_path, "scripts/private/public/shipped.py")
    manifest = {"engine": ["scripts/", "scripts/private/public/"],
                "exclude": ["scripts/private/"]}
    got = {p.relative_to(tmp_path).as_posix() for p in lm.scan_targets(tmp_path, manifest)}
    assert got == {"scripts/keep.py", "scripts/private/public/shipped.py"}


def test_scan_targets_over_the_real_tree_includes_the_22_nested_shipped_files():
    """AC3: the gates now scan the 22 files release has always shipped."""
    manifest = _require_authoring_tree()
    shipped = {p.relative_to(REPO_ROOT).as_posix()
               for p in lm.scan_targets(REPO_ROOT, manifest, suffixes=None)}
    nested = set(_data_lines("shipped_under_exclude.txt"))
    assert len(nested) == 22
    assert sorted(nested - shipped) == []


# --------------------------------------------------------------------------- #
# release_engine — copy skips an exclude nested inside an engine directory
# --------------------------------------------------------------------------- #

_RELEASE_MANIFEST = textwrap.dedent("""\
    version: 1

    engine:
      - docs/
      - docs/private/public/
      - zettelkasten/_system/state/batches/README.md

    template:
      - zettelkasten/_system/views/INDEX.template.md

    exclude:
      - docs/private/
      - zettelkasten/_system/state/
      - zettelkasten/_system/views/
    """)


def _release_fixture(tmp_path: Path) -> tuple[Path, Path]:
    """A repository with its own copy of the release tooling.

    The copier is run as the maintainer runs it — `python3 scripts/release_engine.py`
    in a tree whose `scripts/` holds the tooling — so the test reads the result
    of a release, not one internal function's signature.
    """
    src = tmp_path / "src"
    (src / "scripts").mkdir(parents=True)
    for script in SCRIPTS.glob("*.py"):
        shutil.copy2(script, src / "scripts" / script.name)
    shutil.copytree(SCRIPTS / "lib", src / "scripts" / "lib",
                    ignore=shutil.ignore_patterns("__pycache__"))
    _write(src, ".engine-manifest.yml", _RELEASE_MANIFEST)
    _write(src, "docs/guide.md")
    _write(src, "docs/private/notes.md")
    _write(src, "docs/private/deeper/more.md")
    _write(src, "docs/private/public/shipped.md")
    _write(src, "zettelkasten/_system/state/batches/README.md")
    _write(src, "zettelkasten/_system/state/log_process.md")
    _write(src, "zettelkasten/_system/views/INDEX.template.md")
    _write(src, "zettelkasten/_system/views/HUB_INDEX.md")
    return src, tmp_path / "skeleton"


def _release(src: Path, target: Path) -> set[str]:
    result = subprocess.run(
        [sys.executable, str(src / "scripts" / "release_engine.py"),
         "--target", str(target), "--skip-gates"],
        capture_output=True, text=True, encoding="utf-8",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return {p.relative_to(target).as_posix() for p in target.rglob("*")
            if p.is_file() and p.name != ".gitkeep"}


def test_release_does_not_ship_an_exclude_nested_in_an_engine_dir(tmp_path):
    src, target = _release_fixture(tmp_path)
    shipped = _release(src, target)
    assert "docs/private/notes.md" not in shipped
    assert "docs/private/deeper/more.md" not in shipped


def test_release_still_ships_what_the_most_specific_entry_declares(tmp_path):
    """SIBLING: engine/template entries nested under an exclude, and an engine
    entry nested under an exclude nested under an engine dir, all ship."""
    src, target = _release_fixture(tmp_path)
    shipped = _release(src, target)
    assert "docs/guide.md" in shipped
    assert "docs/private/public/shipped.md" in shipped
    assert "zettelkasten/_system/state/batches/README.md" in shipped
    assert "zettelkasten/_system/views/INDEX.md" in shipped        # strip-seed
    assert "zettelkasten/_system/state/log_process.md" not in shipped
    assert "zettelkasten/_system/views/HUB_INDEX.md" not in shipped


# --------------------------------------------------------------------------- #
# in_owner_space over the real tracked tree — exactly the declared flips
# --------------------------------------------------------------------------- #

def _under_pre_pr1(rel: str, entry: str) -> bool:
    entry = entry.rstrip("/").rstrip("*").rstrip("/")
    return bool(entry) and (rel == entry or rel.startswith(entry + "/"))


def _in_owner_space_pre_pr1(rel: str, engine: list[str], excluded: list[str]) -> bool:
    """The rule as it stood at `b9fbc299d`, frozen as the "before" column.

    Owner prefixes and owner files first, then any `exclude:` entry, then the
    base rule over `engine:` only (`template:` never read), with the star read
    as a plain prefix. Kept verbatim so the table below measures the precedence
    change alone: both columns read the same manifest, so a G1 `exclude:`
    addition moves neither.
    """
    if rel.startswith(ownership.OWNER_DATA_PREFIXES) or rel in ownership.OWNER_DATA_FILES:
        return True
    if any(_under_pre_pr1(rel, entry) for entry in excluded):
        return True
    if engine and rel.startswith("zettelkasten/"):
        return not any(_under_pre_pr1(rel, entry) for entry in engine)
    return False


def test_in_owner_space_over_the_tracked_tree_flips_exactly_the_declared_paths():
    """AC3 / CR-1: 36 flips, every one owner → engine, nothing else moves."""
    _require_authoring_tree()
    path = REPO_ROOT / ".engine-manifest.yml"
    engine = lm.read_section_lite(path, "engine")
    excluded = lm.read_section_lite(path, "exclude")
    expected = sorted(_data_lines("owner_space_flips.txt"))
    assert len(expected) == 36

    became_engine, became_owner = [], []
    for rel in _tracked(REPO_ROOT):
        before = _in_owner_space_pre_pr1(rel, engine, excluded)
        after = ownership.in_owner_space(rel, REPO_ROOT)
        if before and not after:
            became_engine.append(rel)
        elif after and not before:
            became_owner.append(rel)
    assert became_owner == [], "the precedence change may only narrow owner space"
    assert sorted(became_engine) == expected


def test_the_exclude_additions_move_exactly_their_own_paths():
    """The second table: what PR1-D3's `exclude:` additions move into owner space.

    Measured with the frozen rule on both sides, so the precedence change above
    does not leak into it; then the live `in_owner_space` must agree.
    """
    _require_authoring_tree()
    table: dict[str, list[str]] = {"added": [], "removed": [], "flip": []}
    for line in _data_lines("exclude_additions.txt"):
        key, value = (part.strip() for part in line.split(":", 1))
        table[key].append(value)
    path = REPO_ROOT / ".engine-manifest.yml"
    engine = lm.read_section_lite(path, "engine")
    excluded = lm.read_section_lite(path, "exclude")
    assert sorted(set(table["added"]) - set(excluded)) == [], "the additions are in the manifest"
    assert sorted(set(table["removed"]) & set(excluded)) == [], "the removals are gone"
    before_excluded = [e for e in excluded if e not in table["added"]] + table["removed"]

    flips, wrong_direction = [], []
    for rel in _tracked(REPO_ROOT):
        before = _in_owner_space_pre_pr1(rel, engine, before_excluded)
        after = _in_owner_space_pre_pr1(rel, engine, excluded)
        if after and not before:
            flips.append(rel)
        elif before and not after:
            wrong_direction.append(rel)
    assert wrong_direction == []
    stray = [rel for rel in flips
             if not any(_under_pre_pr1(rel, entry) for entry in table["added"])]
    assert stray == [], "every flip sits under an added entry"
    assert sorted(set(table["flip"]) - set(flips)) == []
    for rel in flips:
        assert ownership.in_owner_space(rel, REPO_ROOT), rel


# --------------------------------------------------------------------------- #
# retire_paths — its owner-space guard covers by the same matcher
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("entry, rel", [
    ("zettelkasten/_system/roles/*/", "zettelkasten/_system/roles/digest/role.md"),
    ("zettelkasten/_system/roles/*/", "zettelkasten/_system/roles/_run-frame.md"),
    ("a/*/c/", "a/x/c/f.md"),
    ("a/*/c/", "a/c/f.md"),
    ("a/*/c/", "a/x/y/c/f.md"),
    ("scripts/", "scripts/lib/x.py"),
    ("scripts/", "scripts.py"),
    ("integrations/VERSION", "integrations/VERSION"),
    ("integrations/VERSION", "integrations/VERSION/x"),
])
def test_retire_paths_covers_a_file_exactly_as_classify_does(entry, rel):
    import retire_paths  # noqa: PLC0415
    by_classify = lm.classify(rel, {"exclude": [entry]}) is not None
    assert retire_paths._covered_by(entry, rel) is by_classify


def test_retire_paths_still_refuses_a_retired_directory_inside_a_star_entry():
    """SIBLING: a retired DIRECTORY under owner role dirs stays refused."""
    import retire_paths  # noqa: PLC0415
    retired = ["zettelkasten/_system/roles/digest/", "scripts/old.py"]
    assert retire_paths.guard(retired, ["zettelkasten/_system/roles/*/"]) == [
        "zettelkasten/_system/roles/digest/"]
