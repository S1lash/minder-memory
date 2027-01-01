#!/usr/bin/env python3
"""The single reader of `.engine-manifest.yml`.

The manifest declares what leaves this instance for the public skeleton. Four
tools need that answer — the release copier, the personal-data gate, the
seed-contract gate, the portability gate — and a fifth (the scheduler's path
classifier) needs it inside a sandbox that has no PyYAML. Before this module
each had its own reader, and they had already drifted: the personal-data gate
expanded `engine:` + `template:` but never subtracted `exclude:`, so a file the
manifest says never ships still tripped the gate.

Two readers live here, on purpose, with a test that pins them together:

- `load_manifest` — PyYAML, full document. For tooling that already depends on
  PyYAML and needs the whole structure (`seed_skill:`, `version:`).
- `read_section_lite` — dependency-free line parser for the three list-shaped
  sections. The scheduler sandbox runs `_classify_paths.py` with nothing but a
  stock python, so it cannot import PyYAML; that constraint is real and is why
  a second reader exists rather than being a DRY violation.

`test_engine_lib.py::ManifestTests::test_lite_matches_yaml_on_every_list_section`
asserts the two agree on every section of the live manifest, so they cannot
diverge silently. It has already earned its keep: it caught the lite reader
keeping an inline `# comment` that YAML strips.

The manifest's sections overlap on purpose — `zettelkasten/_system/state/` is
excluded while `zettelkasten/_system/state/batches/README.md` beneath it ships —
so «which section is this path in» needs one precedence rule, and `classify` is
its one home. Release, the gates' `scan_targets`, `ownership.in_owner_space`,
the tick's path classifier and `retire_paths`' guard all ask it; none keeps a
matcher of its own. It works on the output of either reader.

Which files ship from a tree is `shipped_files`, and nothing enumerates them a
second way: the release copies that set, `scan_targets` narrows it for the
gates, and the canon check reads it for its kinds and its corpus. A second
enumeration drifts from the first in the cases that matter: it copies a
git-ignored file, or counts bytecode as a shipped file under no kind.
"""

from __future__ import annotations

import operator
import re
from pathlib import Path
from typing import Callable, Iterable, NamedTuple

__all__ = [
    "TEXT_SUFFIXES",
    "LIST_SECTIONS",
    "repo_root",
    "load_manifest",
    "read_section_lite",
    "CLASS_SECTIONS",
    "ManifestTieError",
    "covers",
    "specificity",
    "most_specific",
    "classify",
    "classify_listed",
    "expand_paths",
    "BUILD_ARTIFACT_DIRS",
    "BUILD_ARTIFACT_NAMES",
    "BUILD_ARTIFACT_SUFFIXES",
    "is_build_artifact",
    "DISCOVERY_REL",
    "AGENTS_SKILLS_REL",
    "AGENTS_SKILLS_TARGET",
    "holds_agents_link",
    "discovery_skip_reason",
    "checks_out_no_links",
    "ShippedSet",
    "shipped_files",
    "scan_targets",
    "is_authoring_tree",
    "MAINTAINER_LAYER_REL",
    "holds_maintainer_layer",
    "strip_template_suffix",
    "SKILLS_SOURCE_REL",
    "PROMPTS_SOURCE_REL",
    "MAINTAINER_SKILLS_REL",
]

# Text file kinds any engine gate can read line-by-line. A suffix absent here is
# treated as binary and skipped rather than guessed at.
TEXT_SUFFIXES = frozenset(
    {".md", ".yml", ".yaml", ".sh", ".py", ".txt", ".json", ".toml", ".cfg", ".ini", ".ps1"}
)

# Where a clone holds its skill sources, one directory per skill — relative to
# the repository root. The set of skills an install links, an update expects
# and a release ships is read from here; nothing spells the path a second time.
SKILLS_SOURCE_REL = "integrations/skills"

# Where a clone holds the bodies of its scheduled runs, one file per tick and
# the README that restates each one's sequence.
PROMPTS_SOURCE_REL = "integrations/scheduler"

# Where the source repository holds its maintainer-only skills, one directory per
# skill. It sits under `maintainer/`, which never ships: a discovery entry
# linking here is skipped by every release and is its own class in the
# composition check.
MAINTAINER_SKILLS_REL = "maintainer/skills"

# Where the source repository holds the maintainer layer — the tracked directory
# the manifest excludes and no release carries.
MAINTAINER_LAYER_REL = "maintainer"

# Where a clone's skill discovery entries live, one link per skill. Only a link
# into `SKILLS_SOURCE_REL` ships (`discovery_skip_reason`).
DISCOVERY_REL = ".claude/skills"

# The same skills for the runtimes that read this folder. The source holds one link
# to `DISCOVERY_REL`, so a new skill needs nothing here; a release holds real files.
AGENTS_SKILLS_REL = ".agents/skills"
AGENTS_SKILLS_TARGET = "../" + DISCOVERY_REL

# Build artifacts and editor noise that live on disk under engine paths and are
# never part of the engine: a directory of one of these names anywhere in a
# path, a file of one of these names, or a file with one of these suffixes.
# Running any script writes bytecode beside it in every clone, and a test run
# leaves its cache, so a definition of "shipped" that saw them would go red or
# copy them on one machine and not on another. The one list; `shipped_files`
# applies it.
BUILD_ARTIFACT_DIRS = frozenset({
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".idea",
    "node_modules",
})
BUILD_ARTIFACT_NAMES = frozenset({".DS_Store"})
BUILD_ARTIFACT_SUFFIXES = (".pyc", ".pyo", ".pyd")

# Manifest sections whose value is a flat list of path entries.
LIST_SECTIONS = ("engine", "template", "exclude", "seed_skill", "retired")

# The sections that classify a path. `seed_skill:` is an overlay on `engine:`
# and `retired:` names paths that must be absent; neither classifies anything.
CLASS_SECTIONS = ("engine", "template", "exclude")

_ENTRY_RE = re.compile(r"^\s*-\s+(.+?)\s*$")
# YAML ends a scalar at a `#` preceded by whitespace. The lite reader has to do
# the same or an entry with a trailing note — `.gitattributes  # forces LF` —
# reaches a caller as a path that does not exist. `test_engine_lib` pins the two
# readers together precisely so this cannot drift back.
_INLINE_COMMENT_RE = re.compile(r"\s+#.*$")


def repo_root() -> Path:
    """The GIT REPO root — the parent of `scripts/`, resolved from this file.

    Not to be confused with `_system/scripts/_common.py::repo_root`, which
    despite the name returns the ZETTELKASTEN BASE (`<repo>/zettelkasten`, or
    whatever `MINDER_MEMORY_BASE` points at). The two live in separate `sys.path` worlds
    and no module imports both, so the collision is latent rather than live —
    but a future module that imported the wrong one would get a path one level
    off and no error. If you are in `_system/scripts/`, you want that one.
    """
    return Path(__file__).resolve().parents[2]


def load_manifest(root: Path | None = None) -> dict:
    """Parse the whole manifest with PyYAML.

    `encoding="utf-8"` is not optional: the manifest's comments carry em-dashes,
    and python on Windows would otherwise decode the file through the ANSI code
    page and either raise or corrupt them.
    """
    import yaml  # imported lazily so `read_section_lite` callers need no PyYAML

    p = (root or repo_root()) / ".engine-manifest.yml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def read_section_lite(manifest_path: Path, section: str) -> list[str]:
    """Return one list-shaped manifest section without importing PyYAML.

    Handles exactly the shape the manifest uses for `engine:` / `template:` /
    `exclude:` / `seed_skill:` — a top-level key followed by indented `- entry`
    lines, with `#` comments and blank lines interleaved. Anything richer is out
    of scope by design; use `load_manifest` for that.
    """
    if section not in LIST_SECTIONS:
        raise ValueError(f"read_section_lite: {section!r} is not a list-shaped section")
    out: list[str] = []
    current: str | None = None
    for raw in manifest_path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        if not line.startswith((" ", "\t", "-")):
            current = line.split(":", 1)[0].strip()
            continue
        if current != section:
            continue
        m = _ENTRY_RE.match(line)
        if m:
            value = _INLINE_COMMENT_RE.sub("", m.group(1)).strip()
            if value:
                out.append(value.strip('"').strip("'"))
    return out


class ManifestTieError(ValueError):
    """Two entries of different classes cover a path with equal specificity.

    The manifest then gives two answers of equal weight to «what is this path»,
    and picking one would be a coin toss that a reader of the manifest cannot
    reproduce. It is an authoring defect: make one entry more specific.
    """


def covers(entry: str, rel: str) -> bool:
    """Does one manifest entry cover one repository-relative path?

    A file entry covers exactly itself. A `dir/` entry covers everything beneath
    it; a `*` segment in it matches exactly one path segment, so
    `_system/roles/*/` covers the role directories and not `_run-frame.md`
    beside them. A `rel` ending in `/` names a directory, which its own entry
    also covers — that is how a retired directory is tested against owner space.
    """
    entry = entry.strip()
    if not entry or not rel:
        return False
    if not entry.endswith("/"):
        return rel == entry
    pattern = entry.rstrip("/").split("/")
    names_directory = rel.endswith("/")
    parts = rel.rstrip("/").split("/")
    if len(parts) < len(pattern) or (len(parts) == len(pattern) and not names_directory):
        return False
    return all(want == "*" or want == got for want, got in zip(pattern, parts))


def specificity(entry: str) -> tuple[int, int, int]:
    """(exact file entry, path segments, literal segments) — larger is more specific."""
    entry = entry.strip()
    segments = entry.rstrip("/").split("/")
    return (0 if entry.endswith("/") else 1, len(segments),
            sum(1 for segment in segments if segment != "*"))


def most_specific(
    rel: str,
    candidates: Iterable[tuple[str, str]],
    *,
    same_class: Callable[[str, str], bool] = operator.eq,
) -> tuple[str, str] | None:
    """The (class, entry) among `candidates` that covers `rel` most specifically.

    `same_class` says which two classes give the same answer, so that a caller
    adding its own class (the owner-data prefixes in `ownership`) can declare it
    agrees with `exclude`. Covering candidates of different classes at the top
    specificity raise `ManifestTieError`; `None` means nothing covers `rel`.
    """
    best: list[tuple[str, str]] = []
    best_rank: tuple[int, int, int] | None = None
    for cls, entry in candidates:
        if not covers(entry, rel):
            continue
        rank = specificity(entry)
        if best_rank is None or rank > best_rank:
            best, best_rank = [(cls, entry)], rank
        elif rank == best_rank:
            best.append((cls, entry))
    if not best:
        return None
    winner = best[0]
    clashing = [c for c in best if not same_class(c[0], winner[0])]
    if clashing:
        named = ", ".join(f"{cls}: {entry}" for cls, entry in best)
        raise ManifestTieError(
            f"{rel}: covered with equal specificity by entries of different sections "
            f"({named}) — make one of them more specific in .engine-manifest.yml")
    return winner


def classify(rel: str, sections: dict) -> tuple[str, str] | None:
    """The manifest's one answer for `rel`: (section, entry as written), or None.

    Every `engine:` / `template:` / `exclude:` entry covering `rel` is a
    candidate and the most specific wins — an exact file entry first, then the
    deeper path, then the one with more literal (non-`*`) segments. `sections`
    is either reader's output: `load_manifest`'s document or a dict of
    `read_section_lite` lists.
    """
    return most_specific(
        rel,
        ((section, str(entry)) for section in CLASS_SECTIONS
         for entry in (sections.get(section) or [])),
    )


def classify_listed(root: Path, rel: str, sections: dict) -> tuple[str, str] | None:
    """`classify` for a path git lists: a link to a folder is one path to git, and where no entry
    names the link, the entry of the folder it stands for answers."""
    found = classify(rel, sections)
    path = root / rel
    if found is None and path.is_symlink() and path.is_dir():
        return classify(rel + "/", sections)
    return found


def expand_paths(
    root: Path,
    entries: list[str] | None,
    *,
    suffixes: frozenset[str] | None = TEXT_SUFFIXES,
) -> set[Path]:
    """Expand manifest entries into the concrete files they cover.

    A trailing `/` entry expands recursively; a bare entry is one file. An entry
    naming a path that does not exist yet is skipped silently — the release
    copier is the tool that errors on a missing manifested path, and a gate
    should not duplicate that judgement.

    `suffixes=None` returns every file regardless of kind (for gates that read
    bytes, such as the CRLF check).
    """
    out: set[Path] = set()
    for entry in entries or []:
        p = root / entry.rstrip("/")
        if p.is_dir():
            for sub in p.rglob("*"):
                if sub.is_file() and (suffixes is None or sub.suffix in suffixes):
                    out.add(sub)
        elif p.is_file():
            if suffixes is None or p.suffix in suffixes:
                out.add(p)
    return out


def is_build_artifact(rel: str) -> bool:
    """Is this root-relative path a build artifact or editor noise, by
    `BUILD_ARTIFACT_DIRS`, `BUILD_ARTIFACT_NAMES` and `BUILD_ARTIFACT_SUFFIXES`?"""
    parts = rel.replace("\\", "/").split("/")
    if any(part in BUILD_ARTIFACT_DIRS for part in parts[:-1]):
        return True
    name = parts[-1]
    return name in BUILD_ARTIFACT_DIRS or name in BUILD_ARTIFACT_NAMES \
        or name.endswith(BUILD_ARTIFACT_SUFFIXES)


class ShippedSet(NamedTuple):
    """The files that ship from one tree, how its files were listed, and the
    discovery entries left out."""

    paths: list           # root-relative POSIX paths, sorted; a symlink is one entry
    listed_by: str        # `lib.tree.Listing.source`, for an evidence line
    skipped: dict         # discovery entry name → (reason, maintainer-only?)
    own_lenses: tuple = ()  # lens ids of the owner's own, left out


def _strictly_under(path: Path, top: Path) -> bool:
    return path != top and top in path.parents


def discovery_skip_reason(root: Path, name: str) -> tuple[str, bool] | None:
    """None when the discovery entry `.claude/skills/<name>` ships; else (why it
    does not, whether it is a maintainer-only skill). Only a link into the skills
    source ships: a maintainer-only skill links under `MAINTAINER_SKILLS_REL`,
    which never ships, and any other entry is neither the engine's nor the
    maintainer's."""
    entry = root / DISCOVERY_REL / name
    source = (root / SKILLS_SOURCE_REL).resolve()
    maintainer = (root / MAINTAINER_SKILLS_REL).resolve()
    if not entry.is_symlink():
        return (f"not a link into {SKILLS_SOURCE_REL}/", False)
    import os  # noqa: PLC0415

    resolved = entry.resolve()
    if _strictly_under(resolved, source):
        return None
    if _strictly_under(resolved, maintainer):
        return (f"maintainer-only skill (links into {MAINTAINER_SKILLS_REL}/)", True)
    return (f"links to {os.readlink(entry)}, outside {SKILLS_SOURCE_REL}/", False)


def checks_out_no_links(root: Path) -> bool:
    """Does git write a link of this repository as a text file that holds its target?"""
    import subprocess  # noqa: PLC0415 — a question of the release and the source's gates

    said = subprocess.run(["git", "-C", str(root), "config", "--type=bool", "core.symlinks"],
                          capture_output=True, text=True)
    return said.stdout.strip() == "false"


def holds_agents_link(root: Path) -> bool:
    """Is `.agents/skills` the source's one link to `.claude/skills`?"""
    import os  # noqa: PLC0415

    place = root / AGENTS_SKILLS_REL
    return place.is_symlink() and os.readlink(place).replace("\\", "/") == AGENTS_SKILLS_TARGET


def _discovery_name(rel: str) -> str | None:
    """The `<name>` of a path at or under `<name>` in either discovery folder, else None."""
    for prefix in (DISCOVERY_REL + "/", AGENTS_SKILLS_REL + "/"):
        if rel.startswith(prefix):
            return rel[len(prefix):].split("/", 1)[0] or None
    return None


def shipped_files(root: Path, manifest: dict, *, include_template: bool = True) -> ShippedSet:
    """The one definition of what ships from a tree.

    The tree's listing (`lib.tree.listed_files`: what git lists — tracked, or
    untracked and not ignored — or every file when the tree has no git or git
    cannot list it), each path classified by `classify` (most specific entry
    wins, so an `exclude:` carve-out holds), kept when its section is `engine:`
    or `template:`, minus build artifacts (`is_build_artifact`), minus every
    path at or under a discovery entry that `discovery_skip_reason` leaves out
    (recorded in `skipped`), minus every lens of the owner's own
    (`lib.ownership.is_own_lens`, recorded in `own_lenses`). The release copies exactly these; `scan_targets`
    and the canon check read them. A git-ignored file therefore does not ship,
    whatever sits on disk, and neither does a maintainer-only skill's link.

    The source's link `.agents/skills` stands in the set as what is seen through it:
    one entry per discovery entry that ships.

    Raises `lib.tree.TreeError` when the tree cannot be listed, and
    `ManifestTieError` from `classify`.
    """
    from lib.ownership import LENSES_PREFIX, is_own_lens  # noqa: PLC0415 — it imports this module
    from lib.tree import listed_files  # noqa: PLC0415 — a sibling primitive, kept lazy

    wanted = ("engine", "template") if include_template else ("engine",)
    listing = listed_files(root)
    verdicts: dict = {}
    out = []
    own = set()
    listed = list(listing.paths)
    if AGENTS_SKILLS_REL in listed and holds_agents_link(root):
        listed += [AGENTS_SKILLS_REL + rel[len(DISCOVERY_REL):] for rel in listing.paths
                   if rel.startswith(DISCOVERY_REL + "/")]
    for rel in listed:
        if is_build_artifact(rel):
            continue
        name = _discovery_name(rel)
        if name is not None:
            if name not in verdicts:
                verdicts[name] = discovery_skip_reason(root, name)
            if verdicts[name] is not None:
                continue
        found = classify(rel, manifest) if name is None else classify_listed(root, rel, manifest)
        if found is None or found[0] not in wanted:
            continue
        if is_own_lens(rel):
            own.add(rel[len(LENSES_PREFIX):].split("/", 1)[0])
            continue
        out.append(rel)
    skipped = {name: verdict for name, verdict in verdicts.items() if verdict is not None}
    return ShippedSet(sorted(out), listing.source, skipped, tuple(sorted(own)))


def scan_targets(
    root: Path,
    manifest: dict,
    *,
    suffixes: frozenset[str] | None = TEXT_SUFFIXES,
    include_template: bool = True,
) -> list[Path]:
    """The shipped files a gate reads (`shipped_files`) that are files on disk —
    a symlink to a directory ships by being dereferenced, and its target's files
    are shipped entries of their own — narrowed to `suffixes` (`None`: every
    kind, for gates that read bytes, such as the CRLF check)."""
    shipped = shipped_files(root, manifest, include_template=include_template)
    targets = []
    for rel in shipped.paths:
        path = root / rel
        if path.is_file() and (suffixes is None or path.suffix in suffixes):
            targets.append(path)
    return targets


_TEMPLATE_SUFFIX_RE = re.compile(r"^(.*)\.template(\.[^./]+)$")


def strip_template_suffix(name: str) -> str:
    """The path a strip-seed `template:` entry lands at in a release:
    `SOUL.template.md` → `SOUL.md`, `x.template.json` → `x.json`. The
    `.template` segment before the final extension goes, for any extension; a
    name without one comes back unchanged. Apply it to strip-seed entries only
    — skill-seed entries (`seed_skill:`) ship verbatim."""
    m = _TEMPLATE_SUFFIX_RE.match(name)
    return m.group(1) + m.group(2) if m else name


def holds_maintainer_layer(root: Path) -> bool:
    """Does this tree hold the maintainer layer? The role test of `AGENTS.md → 1.
    Which clone this is`, in its one home.

    The answer is the strict one: ANYTHING at `maintainer` — a directory, empty
    or not, a plain file, a link to a directory, a dangling link — holds it; only
    an absent path does not. The leak checks need exactly that, because a
    weaker answer would let a release ship a file or a link of that name; and a
    tree that holds anything there is never treated as a user's clone.
    """
    path = Path(root) / MAINTAINER_LAYER_REL
    return path.exists() or path.is_symlink()


def is_authoring_tree(root: Path, manifest: dict) -> bool:
    """True in the repo the engine is authored in, false in a released clone.

    The discriminator is the STRIP-SEED template sources. Those are the entries
    release renames — `X.template.md` here becomes `X.md` in a clone — so their
    presence means upstream and their absence means downstream.

    An entry `seed_skill:` names is useless here, under whichever section an older
    manifest holds it: release copies it verbatim, `.template` and all, so it exists on
    both sides and testing it would call every clone an authoring tree.
    """
    skill_seed = {str(p) for p in (manifest.get("seed_skill") or [])}
    strip_seed = [str(p) for p in (manifest.get("template") or [])
                  if str(p) not in skill_seed]
    if not strip_seed:
        return True  # nothing to discriminate on; assume authoring
    return any((root / t).exists() for t in strip_seed)
