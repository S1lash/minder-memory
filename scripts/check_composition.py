#!/usr/bin/env python3
"""Composition check — the lists the engine keeps in several places, compared from the tree.

Failure it prevents. The engine states the same composition more than once: a
skill is a source directory, a discovery entry and a manifest line; a tick is a
prompt and a row of the prompts README; a lens is a registry row, a folder and
a frontmatter block; a gate is a script, a registry row, a release step and a
CI step. Each copy is correct the day it is written and drifts the first time
one side moves — a skill nothing discovers, a tick whose README promises a step
the prompt no longer runs, a metric-day source that silently falls back to the
biometric profile, a gate CI runs and `verify` does not. None of it fails
anything at the moment it happens; it surfaces weeks later as something that
quietly stopped working. Every row below is computed from the tree; none
restates a list it checks.

Rows:

  skills-discovery      skill sources ↔ `.claude/skills` ↔ manifest
  skills-agents         `.agents/skills` ↔ `.claude/skills` ↔ manifest
  skills-maintainer-class  each `.claude/skills` entry is an engine skill or a maintainer-only one
  base-paragraph        every skill says how it finds its base, or the clone it works in
  skill-set-source      the skill set `check_update` expects is the skill sources
  legacy-skill-catalog  `ownership.ENGINE_LEGACY_SKILL_NAMES` ⊇ every retired skill under the former prefix
  ticks-skills          tick prompts ↔ the skills they name ↔ the prompts README
  lenses                lens table ↔ lens folders ↔ prompt frontmatter ↔ the list of shipped lenses
  sources               source families ↔ the routing table ↔ metric-day profiles
  gates-verify-ci       `scripts/check_*.py` ↔ the invariant registry ↔ release ↔ CI ↔ red tests
  docs-reachable        every engine doc is reachable from `dev/README.md` or `dev/map.md`
  retired-doc-homes     every retired engine document ↔ its row in `dev/map.md`, each home live
  moved-forwarders      every older name of `ownership.MOVED` answers with the text of its new place
  published-interfaces  the table of published interfaces in `dev/users.md` ↔ the tree

Every row but `gates-verify-ci` and `skills-maintainer-class` means something in
a released tree as well; those two are about the authoring repository (its
registry, its release, its CI, its maintainer-only skills) and read
`not applicable here (authoring only)` elsewhere.

Exit codes: 0 every row green · 1 a row is red (it names what it found) · 2 a
row could not run (the reason on stderr) and none is red.

Usage:
  python3 scripts/check_composition.py [--root PATH] [--only ROW[,ROW]]
"""

from __future__ import annotations

import argparse
import ast
import functools
import importlib
import inspect
import os
import re
import sys
from pathlib import Path
from typing import Callable

EXIT_GREEN, EXIT_RED, EXIT_COULD_NOT_RUN = 0, 1, 2
GREEN, RED, COULD_NOT_RUN, NOT_APPLICABLE = "green", "red", "could_not_run", "not_applicable"

ENGINE_ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ".engine-manifest.yml"

# Where Claude Code discovers project-level skills, one entry per skill source.
DISCOVERY_REL = ".claude/skills"
# The prompts' README, which restates each one's sequence.
PROMPTS_README = "README.md"
# The CI workflows the maintainer repository declares, by file name, with the
# one job each has. Gates reach CI through `verify` or the fleet harness only;
# the identity gate is its own workflow.
CI_WORKFLOWS_REL = ".github/workflows"
CI_WORKFLOWS: dict[str, str] = {
    "minder-memory-verify.yml": "verify",
    "minder-memory-fleet.yml": "fleet",
    "minder-memory-identity-gate.yml": "identity",
}
CI_ROLE_COMMAND: dict[str, str] = {
    "verify": "scripts/verify.py",
    "fleet": "fleet.py",
}
# The family whose sources are read by a metric-day profile.
METRIC_DAY_FAMILY = "metric-day"
_DAY_ABBREVIATIONS = {
    "mon": "monday", "tue": "tuesday", "wed": "wednesday", "thu": "thursday",
    "fri": "friday", "sat": "saturday", "sun": "sunday",
}
_LENS_SECTION_STATUS = {
    "Active Lenses": ("active",),
    "Draft Lenses": ("draft",),
    "Paused/Archived Lenses": ("paused", "archived"),
}

_SLASH_SKILL_RE = re.compile(r"/minder:mem:((?:[a-z0-9-]+:)*(?:\{[a-z0-9,:-]+\}|[a-z0-9-]+))")
_STEP_RE = re.compile(r"^\s*\d+(?:\.\d+)*\.\s+`?(.*)$")
_CLOSE_TICK_RE = re.compile(r"close-tick\.sh\s+(scheduler/[A-Za-z0-9_-]+)(\s+--checkpoint)?")
_CHAIN_TOKEN_RE = re.compile(
    r"/minder:mem:((?:[a-z0-9-]+:)*(?:\{[a-z0-9,:-]+\}|[a-z0-9-]+))"
    r"|close-tick\.sh\s+(scheduler/[A-Za-z0-9_-]+)")
_PAREN_RE = re.compile(r"\([^()]*\)")


class CouldNotRun(Exception):
    """The row's question cannot be asked of this tree; the message says why."""


class RowResult:
    def __init__(self, status: str, findings: list[str] | None = None, reason: str = ""):
        self.status = status
        self.findings = findings or []
        self.reason = reason
        self.notes: list[str] = []   # information, never a verdict


def _verdict(findings: list[str]) -> RowResult:
    return RowResult(RED if findings else GREEN, findings)


# --------------------------------------------------------------------------- #
# the tree under check
# --------------------------------------------------------------------------- #

class Tree:
    """The tree under check, and the engine modules OF THAT TREE.

    A row compares the tree's own code (its registry, its catalog, its update
    probe) with the tree's own files, so a planted defect in a copy is seen in
    the copy and nothing is read from wherever this script happens to live.
    """

    def __init__(self, root: Path):
        self.root = root
        if not (root / MANIFEST).is_file():
            raise CouldNotRun(f"{root} holds no {MANIFEST} — not an engine tree")
        self._manifest_lib = None
        self._sections: dict | None = None
        self._authoring: bool | None = None
        self._ownership = None

    @property
    def manifest_lib(self):
        """The tree's own `lib.manifest`, loaded on the first row that needs it —
        a row that reads only text (docs-reachable) runs on a tree without one."""
        if self._manifest_lib is None:
            scripts = self.root / "scripts"
            if not (scripts / "lib" / "manifest.py").is_file():
                raise CouldNotRun(f"{self.root} holds no scripts/lib/manifest.py — not an "
                                  f"engine tree")
            sys.path.insert(0, str(scripts))
            for name in [m for m in sys.modules if m == "lib" or m.startswith("lib.")]:
                del sys.modules[name]
            self._manifest_lib = importlib.import_module("lib.manifest")
        return self._manifest_lib

    @property
    def sections(self) -> dict:
        if self._sections is None:
            try:
                self._sections = {s: self.manifest_lib.read_section_lite(self.root / MANIFEST, s)
                                  for s in self.manifest_lib.LIST_SECTIONS}
            except (OSError, UnicodeDecodeError) as exc:
                raise CouldNotRun(f"{MANIFEST} is unreadable: {exc}") from exc
        return self._sections

    @property
    def authoring(self) -> bool:
        if self._authoring is None:
            self._authoring = bool(self.manifest_lib.is_authoring_tree(self.root, self.sections))
        return self._authoring

    @property
    def kind(self) -> str:
        return "authoring" if self.authoring else "released"

    def ownership(self):
        if self._ownership is None:
            self._ownership = importlib.import_module("lib.ownership")
        return self._ownership

    def base(self) -> Path:
        return self.root / self.ownership().base_dir_name(self.root)

    def skills_source_rel(self) -> str:
        return self.manifest_lib.SKILLS_SOURCE_REL

    def prompts_rel(self) -> str:
        return self.manifest_lib.PROMPTS_SOURCE_REL

    def maintainer_skills_rel(self) -> str:
        return self.manifest_lib.MAINTAINER_SKILLS_REL


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" in line and not line.startswith((" ", "\t")):
            key, value = line.split(":", 1)
            out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def _visible_children(directory: Path) -> list[Path]:
    return sorted((p for p in directory.iterdir() if not p.name.startswith(".")),
                  key=lambda p: p.name)


def _skill_sources(tree: Tree) -> tuple[dict[str, str], list[str]]:
    """{source dir name: frontmatter name}, plus findings about sources that are not skills."""
    source_rel = tree.skills_source_rel()
    source = tree.root / source_rel
    if not source.is_dir():
        return {}, [f"{source_rel}/ does not exist — the tree ships no skill"]
    skills: dict[str, str] = {}
    findings: list[str] = []
    for entry in _visible_children(source):
        if not entry.is_dir():
            findings.append(f"{source_rel}/{entry.name} is not a skill directory")
            continue
        skill_md = entry / "SKILL.md"
        if not skill_md.is_file():
            findings.append(f"{source_rel}/{entry.name}/ has no SKILL.md")
            continue
        name = _frontmatter(_read(skill_md)).get("name", "")
        if not name:
            findings.append(f"{source_rel}/{entry.name}/SKILL.md declares no `name:`")
            continue
        skills[entry.name] = name
    return skills, findings


def _shipped_skill_names(tree: Tree) -> set[str]:
    skills, _ = _skill_sources(tree)
    return set(skills.values())


def _strictly_under(path: Path, top: Path) -> bool:
    return path != top and top in path.parents


def _links_into(entry: Path, top: Path) -> bool:
    """True when `entry` is a link whose target lies inside the directory `top`."""
    return entry.is_symlink() and _strictly_under(entry.resolve(), top.resolve())


# --------------------------------------------------------------------------- #
# skills-discovery
# --------------------------------------------------------------------------- #

def row_skills_discovery(tree: Tree) -> RowResult:
    source_rel = tree.skills_source_rel()
    skills, findings = _skill_sources(tree)
    discovery = tree.root / DISCOVERY_REL
    for dirname, name in skills.items():
        # name → dir is deterministic (`:` → `-`); dir → name is not.
        expected = name.replace(":", "-")
        if dirname != expected:
            findings.append(f"{source_rel}/{dirname}: its skill is `{name}`, so its "
                            f"directory must be `{expected}`")
        entry = discovery / dirname
        source_skill_md = tree.root / source_rel / dirname / "SKILL.md"
        if tree.authoring:
            target = f"../../{source_rel}/{dirname}"
            if not entry.is_symlink():
                what = "is missing" if not entry.exists() else "is a copy, not a link"
                findings.append(f"{DISCOVERY_REL}/{dirname} {what} — the authoring tree "
                                f"discovers each skill through a link to {target}")
            elif os.readlink(entry).replace("\\", "/") != target:
                findings.append(f"{DISCOVERY_REL}/{dirname} links to "
                                f"{os.readlink(entry)}, not to {target}")
        else:
            if entry.is_symlink() or not entry.is_dir():
                what = "is missing" if not os.path.lexists(entry) else "is not a real directory"
                findings.append(f"{DISCOVERY_REL}/{dirname} {what} — a released tree holds "
                                "a real directory per skill (a link does not survive a "
                                "clone without symlink support)")
            elif not (entry / "SKILL.md").is_file() or \
                    (entry / "SKILL.md").read_bytes() != source_skill_md.read_bytes():
                findings.append(f"{DISCOVERY_REL}/{dirname}/SKILL.md differs from "
                                f"{source_rel}/{dirname}/SKILL.md")
        for rel in (f"{source_rel}/{dirname}/SKILL.md", f"{DISCOVERY_REL}/{dirname}/SKILL.md"):
            try:
                found = tree.manifest_lib.classify(rel, tree.sections)
            except ValueError as exc:  # ManifestTieError
                findings.append(f"{rel}: {exc}")
                continue
            if found is None or found[0] not in ("engine", "template"):
                cls = "unclassified" if found is None else f"{found[0]} via {found[1]}"
                wanted = rel.rsplit("/", 1 if rel.startswith(DISCOVERY_REL) else 2)[0]
                findings.append(f"{rel} is not shipped by {MANIFEST} ({cls}) — "
                                f"`{wanted}/` must be an `engine:` entry")
    for entry in tree.sections.get("engine") or []:
        inside = entry.rstrip("/")
        if inside == DISCOVERY_REL or DISCOVERY_REL.startswith(inside + "/"):
            findings.append(f"{MANIFEST} lists {entry} under `engine:` — name each skill there "
                            f"(`{DISCOVERY_REL}/<name>/`): the updater of a published release empties "
                            "the folder the list names, with the owner's own skills in it")
        elif inside.startswith(DISCOVERY_REL + "/") and inside[len(DISCOVERY_REL) + 1:] not in skills:
            findings.append(f"{MANIFEST} lists {entry} under `engine:`, and {source_rel}/ has no such "
                            "skill — remove the line")
    notes: list[str] = []
    if discovery.is_dir():
        maintainer = tree.root / tree.maintainer_skills_rel()
        for entry in _visible_children(discovery):
            if entry.name in skills:
                continue
            if tree.authoring and _links_into(entry, maintainer):
                # Not an engine skill: a maintainer-only one, judged by its own row.
                notes.append(f"{DISCOVERY_REL}/{entry.name} is a maintainer-only skill "
                             "(skills-maintainer-class)")
                continue
            if tree.authoring:
                # The authoring tree holds no owner skills: every entry is the engine's.
                findings.append(f"{DISCOVERY_REL}/{entry.name} has no skill source under "
                                f"{source_rel}/")
            else:
                # In a user's clone an entry the engine does not ship is the owner's own skill.
                notes.append(f"{DISCOVERY_REL}/{entry.name} is not shipped by the engine — "
                             "the owner's own skill, left alone")
    elif skills:
        findings.append(f"{DISCOVERY_REL}/ does not exist — no skill is discovered")
    result = _verdict(findings)
    result.notes = notes
    return result


# --------------------------------------------------------------------------- #
# skills-agents
# --------------------------------------------------------------------------- #

def row_skills_agents(tree: Tree) -> RowResult:
    """In the source `.agents/skills` is one link to the discovery folder, so there is nothing to
    keep in step; in a release each skill there is a real copy, since a link does not survive
    every clone."""
    lib = tree.manifest_lib
    rel = lib.AGENTS_SKILLS_REL
    place = tree.root / rel
    skills, _ = _skill_sources(tree)
    findings: list[str] = []
    notes: list[str] = []
    if tree.authoring:
        if not lib.holds_agents_link(tree.root):
            if place.is_file() and not place.is_symlink() and lib.checks_out_no_links(tree.root):
                raise CouldNotRun(f"this checkout has a text file where git holds the link {rel} "
                                  "(`git config core.symlinks` is false); work on the source where "
                                  "links are supported")
            what = f"links to {os.readlink(place)}" if place.is_symlink() else \
                "is a file or folder of its own" if place.exists() else "is missing"
            findings.append(f"{rel} {what} — the source holds one link to {lib.AGENTS_SKILLS_TARGET}")
    elif place.is_symlink() or place.parent.is_symlink() or not place.is_dir():
        what = "is not a real folder" if os.path.lexists(place) else "is missing"
        findings.append(f"{rel} {what} — a released tree holds the skills there as real files (a link "
                        "does not survive a clone without symlink support)")
    else:
        for name in skills:
            why = _stand_alike(place / name, tree.root / DISCOVERY_REL / name, lib.is_build_artifact)
            if why:
                findings.append(f"{rel}/{name} {why} — it must hold the text of {DISCOVERY_REL}/{name}")
        notes = [f"{rel}/{entry.name} is not shipped by the engine — the owner's own skill, left alone"
                 for entry in _visible_children(place) if entry.name not in skills]
    try:
        found = lib.classify(f"{rel}/", tree.sections)
    except ValueError as exc:  # ManifestTieError
        findings.append(f"{rel}/: {exc}")
    else:
        if found is None or found[0] != "engine":
            findings.append(f"{rel}/ is not shipped by {MANIFEST} — it must be an `engine:` entry")
    result = _verdict(findings)
    result.notes = notes
    return result


# --------------------------------------------------------------------------- #
# base-paragraph
# --------------------------------------------------------------------------- #

# The skills a session runs from any folder. Each says for itself which base it works
# on, because it must be able to refuse where the global core is missing.
ANYWHERE_SKILLS: tuple[str, ...] = ("minder-mem-search", "minder-mem-recap",
                                    "minder-mem-capture-candidate", "minder-mem-check-decision")
_BASE_PARAGRAPH_RE = re.compile(r"^> \*\*Base\.\*\*.*\n(?:>.*\n)*", re.M)


_CLONE_PARAGRAPH_RE = re.compile(r"^> \*\*Clone\.\*\*.*\n(?:>.*\n)*", re.M)


def row_base_paragraph(tree: Tree) -> RowResult:
    """The four carry one paragraph, equal to the letter, above their first `##`; every
    other skill, installed for each folder too, carries the one about its clone."""
    others = [name for name in _skill_sources(tree)[0] if name not in ANYWHERE_SKILLS]
    return _verdict(_one_paragraph(tree, ANYWHERE_SKILLS, "Base", _BASE_PARAGRAPH_RE)
                    + _one_paragraph(tree, others, "Clone", _CLONE_PARAGRAPH_RE))


def _one_paragraph(tree: Tree, names, label: str, pattern) -> list[str]:
    findings: list[str] = []
    said: dict[str, list[str]] = {}
    for name in names:
        rel = f"{tree.skills_source_rel()}/{name}/SKILL.md"
        path = tree.root / rel
        if not path.is_file():
            findings.append(f"{rel} does not exist, and it runs from any folder")
            continue
        head = re.split(r"^## ", _read(path), maxsplit=1, flags=re.M)[0]
        found = pattern.findall(head)
        if len(found) != 1:
            findings.append(f"{rel} holds {len(found)} paragraphs `> **{label}.**` above its first "
                            "section — it must say once where it works")
            continue
        said.setdefault(found[0], []).append(name)
    if len(said) > 1:
        findings.append(f"the paragraph `> **{label}.**` differs between "
                        + " | ".join(", ".join(names) for names in said.values())
                        + " — one rule, the same words in each")
    return findings


# --------------------------------------------------------------------------- #
# skills-maintainer-class
# --------------------------------------------------------------------------- #

def row_skills_maintainer_class(tree: Tree) -> RowResult:
    """Each discovery entry links into the skills source (an engine skill) or into
    the maintainer-only skills directory; each directory of the maintainer-only
    skills directory is a skill with its SKILL.md, and is discovered; no
    maintainer-only skill takes an engine skill's name."""
    source_rel = tree.skills_source_rel()
    maintainer_rel = tree.maintainer_skills_rel()
    source = tree.root / source_rel
    maintainer = tree.root / maintainer_rel
    discovery = tree.root / DISCOVERY_REL
    findings: list[str] = []
    discovered: set[str] = set()
    if discovery.is_dir():
        for entry in _visible_children(discovery):
            if _links_into(entry, source):
                continue
            if _links_into(entry, maintainer):
                discovered.add(entry.resolve().name)
                continue
            what = f"links to {os.readlink(entry)}" if entry.is_symlink() else "is not a link"
            findings.append(f"{DISCOVERY_REL}/{entry.name} {what} — an entry links into "
                            f"{source_rel}/ (engine) or {maintainer_rel}/ (maintainer-only)")
    engine_names = _shipped_skill_names(tree)
    if maintainer.is_dir():
        for skill_dir in _visible_children(maintainer):
            skill_md = skill_dir / "SKILL.md"
            if not skill_dir.is_dir() or skill_dir.name.startswith("__"):
                continue
            if not skill_md.is_file():
                findings.append(f"{maintainer_rel}/{skill_dir.name} has no SKILL.md — a half-made "
                                "maintainer skill is discovered by nothing and judged by no row; "
                                "write its SKILL.md or remove the directory")
                continue
            if skill_dir.name not in discovered:
                findings.append(f"{maintainer_rel}/{skill_dir.name} has no discovery entry — "
                                f"{DISCOVERY_REL}/{skill_dir.name} links to "
                                f"../../{maintainer_rel}/{skill_dir.name}")
            name = _frontmatter(_read(skill_md)).get("name", "")
            if not name:
                findings.append(f"{maintainer_rel}/{skill_dir.name}/SKILL.md declares no `name:`")
            elif name in engine_names:
                findings.append(f"{maintainer_rel}/{skill_dir.name} is named `{name}`, the name "
                                "of an engine skill — a maintainer-only skill takes a name of "
                                "its own")
    return _verdict(findings)


# --------------------------------------------------------------------------- #
# docs-reachable
# --------------------------------------------------------------------------- #

def _canon():
    """`check_canon` beside this script: the part kinds, the shipped set and the
    pointer reading have their one home there."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    return importlib.import_module("check_canon")


def row_docs_reachable(tree: Tree) -> RowResult:
    """Every engine doc — a shipped file of a kind `dev/map.md → Part kinds` marks
    `doc` — is named by its path in `dev/README.md`, `dev/map.md` or a doc reached
    from them. Neither a glob nor a directory is a pointer: a doc only one of them
    covers is one no reader is sent to."""
    canon = _canon()
    try:
        missing, total = canon.unreachable_docs(tree.root)
    except canon.CouldNotRun as exc:
        raise CouldNotRun(str(exc)) from exc
    result = _verdict([f"{rel} is reachable from neither dev/README.md nor dev/map.md — name "
                       f"it by its path in one of them, or in a doc they reach, where a reader "
                       f"is meant to be sent to it" for rel in missing])
    result.notes.append(f"{total - len(missing)} of {total} engine docs reachable")
    return result


# --------------------------------------------------------------------------- #
# retired-doc-homes
# --------------------------------------------------------------------------- #

def _home_path(tree: Tree, rel: str) -> Path:
    """A home written against the canonical base name, in this tree."""
    prefix = tree.ownership().BASE_PREFIX
    if rel.startswith(prefix):
        return tree.base() / rel[len(prefix):]
    return tree.root / rel


def row_retired_doc_homes(tree: Tree) -> RowResult:
    """Every retired engine document has exactly one row in the table that records
    where it went, and every home that row names exists — with the heading it
    names. Lint and the post-update check send a reader to those homes, so a
    missing row or a dead home is a reader sent nowhere."""
    tree.manifest_lib  # puts the tree's own `scripts/` on the path
    try:
        retired_docs = importlib.import_module("lib.retired_docs")
    except Exception as exc:  # noqa: BLE001 — without the reader the question cannot be asked
        raise CouldNotRun(f"scripts/lib/retired_docs.py cannot be imported: {exc}") from exc
    table_rel = retired_docs.TABLE_FILE_REL
    section = f"{table_rel} → {retired_docs.TABLE_HEADING}"
    documents = [entry for entry in tree.sections.get("retired") or []
                 if retired_docs.is_engine_document(entry)]
    table_path = tree.root / table_rel
    try:
        rows = retired_docs.read_table(_read(table_path)) if table_path.is_file() else None
    except retired_docs.TableUnreadable as exc:
        return _verdict([f"{exc} — it is the one record of where each retired engine "
                         f"document went ({len(documents)} retired: " + ", ".join(documents)
                         + ")"])
    if rows is None:
        return _verdict([f"{section} does not exist — it is the one record of where each "
                         f"retired engine document went ({len(documents)} retired: "
                         + ", ".join(documents) + ")"])
    findings: list[str] = []
    by_path: dict[str, list] = {}
    for row in rows:
        by_path.setdefault(row.retired, []).append(row)
    retired_all = set(tree.sections.get("retired") or [])
    for entry in documents:
        found = by_path.get(entry, [])
        if not found:
            findings.append(f"{entry} is retired and has no row in {section} — add the row "
                            "naming where its content lives now")
        elif len(found) > 1:
            findings.append(f"{entry} has {len(found)} rows in {section} (lines "
                            + ", ".join(str(r.line) for r in found) + ") — keep one")
    for row in rows:
        where = f"{table_rel}:{row.line}"
        if row.retired not in retired_all:
            findings.append(f"{where}: {row.retired} is not under `retired:` in {MANIFEST} — "
                            "the row records a retirement that did not happen")
        if not row.homes and not row.cell.startswith(retired_docs.NO_HOME_PREFIX):
            findings.append(f"{where}: {row.retired} names no home — write each home as a code "
                            f"span, or `{retired_docs.NO_HOME_PREFIX} <reason>`")
        for home in row.homes:
            rel, wanted = retired_docs.split_home(home)
            path = _home_path(tree, rel)
            if not path.is_file():
                findings.append(f"{where}: the home {rel} of {row.retired} does not exist")
                continue
            present = retired_docs.headings(_read(path))
            for heading in wanted:
                if heading not in present:
                    findings.append(f"{where}: the home {rel} of {row.retired} has no heading "
                                    f"«{heading}»")
    result = _verdict(findings)
    result.notes.append(f"{len(documents)} retired engine document(s), {len(rows)} row(s)")
    return result


# --------------------------------------------------------------------------- #
# moved-forwarders
# --------------------------------------------------------------------------- #

def _file_set(path: Path, is_artifact: Callable[[str], bool]) -> dict[str, Path]:
    """What a path holds: itself, or the files below it by their place there."""
    if path.is_file():
        return {"": path}
    return {rel: p for p, rel in ((p, p.relative_to(path).as_posix()) for p in path.rglob("*"))
            if not p.is_dir() and not is_artifact(rel)}


def _stand_alike(old: Path, new: Path, is_artifact: Callable[[str], bool]) -> str | None:
    """Why a release's older name is not a real copy of its new place, or None."""
    if not os.path.lexists(old):
        return "is missing"
    here, there = _file_set(old, is_artifact), _file_set(new, is_artifact)
    if old.is_symlink() or any(p.is_symlink() for p in here.values()):
        return "is a link, which a clone without link support does not receive"
    differing = sorted(set(here) ^ set(there)) or sorted(
        rel for rel in here if here[rel].read_bytes() != there[rel].read_bytes())
    return f"differs from {new.name}: {', '.join(rel or old.name for rel in differing[:5])}" \
        if differing else None


def row_moved_forwarders(tree: Tree) -> RowResult:
    """In the source an older name is one link to its counterpart, so there is one text to
    edit; in a release it is a real copy of it, since a link does not survive every clone."""
    moved = tree.ownership().MOVED
    findings: list[str] = []
    notes: list[str] = []
    no_links = False
    for old, new in moved.items():
        here, there = tree.root / old, tree.root / new
        if not there.exists():
            findings.append(f"{new} does not exist, and {old} answers for it")
            continue
        if not tree.authoring:
            why = _stand_alike(here, there, tree.manifest_lib.is_build_artifact)
            if why:
                findings.append(f"{old} {why} — it must hold the text of {new}")
            continue
        target = os.path.relpath(new, os.path.dirname(old)).replace("\\", "/")
        if not here.is_symlink():
            no_links = no_links or here.is_file()
            what = "is a file or folder of its own" if here.exists() else "is missing"
            findings.append(f"{old} {what} — the source holds a link to {target}")
        elif os.readlink(here).replace("\\", "/") != target:
            findings.append(f"{old} links to {os.readlink(here)}, not to {target}")
    if no_links and tree.manifest_lib.checks_out_no_links(tree.root):
        raise CouldNotRun("this checkout has text files where git holds links (`git config "
                          "core.symlinks` is false), so its older names are no paths; work on "
                          "the source where links are supported")
    for folder in sorted({old.rpartition("/")[0] for old in moved}):
        for entry in _visible_children(tree.root / folder) if (tree.root / folder).is_dir() else []:
            rel = f"{folder}/{entry.name}"
            if rel in moved or tree.manifest_lib.is_build_artifact(rel):
                continue
            if tree.authoring:
                findings.append(f"{rel} is not in lib.ownership.MOVED — the table is closed: a "
                                "skill or a prompt that never had an older name gets none")
            else:
                notes.append(f"{rel} is not the engine's, left alone")
    result = _verdict(findings)
    result.notes = notes
    return result


# --------------------------------------------------------------------------- #
# published-interfaces
# --------------------------------------------------------------------------- #

INTERFACES_REL = "dev/users.md"
INTERFACES_HEADER = "| interface | promise | held by |"


def row_published_interfaces(tree: Tree) -> RowResult:
    """Every path the table names exists, and every `/minder:mem:` name in it is a skill of
    this tree. What is neither (a marker, a line in a user's file) is prose here."""
    page = tree.root / INTERFACES_REL
    if not page.is_file():
        raise CouldNotRun(f"no {INTERFACES_REL} in this tree")
    tables = _tables(_read(page), INTERFACES_HEADER)
    rows = [row for _, _, data in tables for row in data]
    if not rows:
        return _verdict([f"{INTERFACES_REL} holds no table `{INTERFACES_HEADER}`"])
    names = _shipped_skill_names(tree)
    findings: list[str] = []
    for row in rows:
        interface = row[0]
        if interface.startswith("/minder:"):
            if interface[1:] not in names:
                findings.append(f"{INTERFACES_REL}: {interface} is published, and no skill "
                                "has that name")
        elif re.fullmatch(r"[\w.][\w./-]*/[\w./-]+", interface) and \
                not (tree.root / interface).exists():
            findings.append(f"{INTERFACES_REL}: {interface} is published at that path, and it is "
                            "not there")
    return _verdict(findings)


# --------------------------------------------------------------------------- #
# skill-set-source
# --------------------------------------------------------------------------- #

def row_skill_set_source(tree: Tree) -> RowResult:
    try:
        check_update = importlib.import_module("check_update")
    except Exception as exc:  # noqa: BLE001 — any import failure means the probe cannot be read
        raise CouldNotRun(f"scripts/check_update.py cannot be imported: {exc}") from exc
    findings: list[str] = []
    if hasattr(check_update, "SKILL_COUNT"):
        findings.append("check_update.SKILL_COUNT is a hand-kept count; the expected skill "
                        "set is derived from the skill sources")
    if getattr(check_update, "SKILLS_SOURCE_REL", None) != tree.skills_source_rel():
        findings.append("check_update does not read the skill source through "
                        "lib.manifest.SKILLS_SOURCE_REL")
    derive = getattr(check_update, "shipped_skill_names", None)
    if not callable(derive):
        findings.append("check_update has no shipped_skill_names(repo) — the expected set "
                        "is not derived from the clone")
        return _verdict(findings)
    expected = derive(tree.root)
    skills, _ = _skill_sources(tree)
    if expected is None:
        findings.append(f"check_update finds no skill source at {tree.skills_source_rel()}/")
        return _verdict(findings)
    unseen = sorted(set(skills) - set(expected))
    extra = sorted(set(expected) - set(skills))
    if unseen:
        findings.append("skills the update probe would not expect (outside its prefix "
                        f"{getattr(check_update, 'SKILL_PREFIX', '?')!r}): " + ", ".join(unseen))
    if extra:
        findings.append("the update probe expects directories that are not skills: "
                        + ", ".join(extra))
    return _verdict(findings)


# --------------------------------------------------------------------------- #
# legacy-skill-catalog
# --------------------------------------------------------------------------- #

def _legacy_token() -> str:
    try:
        return importlib.import_module("check_update").LEGACY_TOKEN
    except Exception as exc:  # noqa: BLE001 — without the token the question cannot be asked
        raise CouldNotRun(f"check_update.LEGACY_TOKEN cannot be read: {exc}") from exc


def row_legacy_skill_catalog(tree: Tree) -> RowResult:
    catalog = getattr(tree.ownership(), "ENGINE_LEGACY_SKILL_NAMES", None)
    if catalog is None:
        return _verdict(["lib.ownership has no ENGINE_LEGACY_SKILL_NAMES"])
    findings: list[str] = []
    duplicates = sorted({n for n in catalog if list(catalog).count(n) > 1})
    if duplicates:
        findings.append("ENGINE_LEGACY_SKILL_NAMES lists twice: " + ", ".join(duplicates))
    # The former product's prefix has one home: the residue probe's own token.
    legacy_prefix = _legacy_token() + "-"
    retired_skill_re = re.compile("^" + re.escape(legacy_prefix) + r"([^/]+)(?:/.*)?$")
    prefixes = {DISCOVERY_REL + "/", tree.skills_source_rel() + "/"} \
        | {old.rpartition("/")[0] + "/" for old in tree.ownership().MOVED}
    retired: dict[str, str] = {}
    for entry in tree.sections.get("retired") or []:
        rel = entry.rstrip("/")
        for prefix in prefixes:
            if rel.startswith(prefix):
                hit = retired_skill_re.match(rel[len(prefix):])
                if hit:
                    retired.setdefault(hit.group(1), entry)
    for name in sorted(set(retired) - set(catalog)):
        findings.append(f"`retired:` names the skill {legacy_prefix}{name} ({retired[name]}), which "
                        "lib.ownership.ENGINE_LEGACY_SKILL_NAMES does not list — the harness "
                        "cleanup and the rename cannot recognise it as the engine's")
    return _verdict(findings)


# --------------------------------------------------------------------------- #
# ticks-skills
# --------------------------------------------------------------------------- #

def _expand(token: str) -> list[str]:
    """`role:{add,edit}` → [`role:add`, `role:edit`]; a plain token is itself."""
    if "{" not in token:
        return [token]
    head, _, rest = token.partition("{")
    return [head + member for member in rest.rstrip("}").split(",") if member]


def _invocations(text: str) -> tuple[list[str], list[str]]:
    """The skills a prompt invokes (tokens opening a numbered step), in order,
    and the tags of its closing steps."""
    invoked: list[str] = []
    closes: list[str] = []
    for line in text.splitlines():
        step = _STEP_RE.match(line)
        if not step:
            continue
        body = step.group(1)
        if body.startswith("/minder:mem:"):
            hit = _SLASH_SKILL_RE.match(body)
            if hit:
                invoked.extend(_expand(hit.group(1)))
            continue
        close = _CLOSE_TICK_RE.match(re.sub(r"^(?:bash\s+)?(?:scripts/scheduler/)?", "", body))
        if close and not close.group(2):
            closes.append(close.group(1))
    return invoked, closes


def _readme_rows(text: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for line in text.splitlines():
        hit = re.match(r"^\|\s*`([^`]+\.md)`\s*\|(.*?)\|", line)
        if hit:
            rows[hit.group(1)] = hit.group(2)
    return rows


def _chain(cell: str) -> list[str]:
    previous = None
    while previous != cell:
        previous, cell = cell, _PAREN_RE.sub("", cell)
    out: list[str] = []
    for hit in _CHAIN_TOKEN_RE.finditer(cell):
        if hit.group(1):
            out.extend(_expand(hit.group(1)))
        else:
            out.append(f"close-tick.sh {hit.group(2)}")
    return out


def row_ticks_skills(tree: Tree) -> RowResult:
    prompts_rel = tree.prompts_rel()
    prompts_dir = tree.root / prompts_rel
    readme = prompts_dir / PROMPTS_README
    if not readme.is_file():
        return _verdict([f"{prompts_rel}/{PROMPTS_README} does not exist"])
    shipped = {name[len("minder:mem:"):] for name in _shipped_skill_names(tree)
               if name.startswith("minder:mem:")}
    findings: list[str] = []
    readme_text = _read(readme)
    prompts = sorted(p for p in prompts_dir.glob("*.md") if p.name != PROMPTS_README)
    for path in [readme, *prompts]:
        for hit in _SLASH_SKILL_RE.finditer(_read(path)):
            for name in _expand(hit.group(1)):
                if name not in shipped:
                    findings.append(f"{prompts_rel}/{path.name} names /minder:mem:{name}, "
                                    "which no shipped skill is")
    rows = _readme_rows(readme_text)
    for path in prompts:
        invoked, closes = _invocations(_read(path))
        if not closes:
            findings.append(f"{path.name} has no closing `close-tick.sh scheduler/<tag>` step")
            continue
        expected = invoked + [f"close-tick.sh {closes[-1]}"]
        if path.name not in rows:
            findings.append(f"{path.name} has no row in {prompts_rel}/{PROMPTS_README}; its "
                            "sequence is " + " → ".join(_display(s) for s in expected))
            continue
        actual = _chain(rows[path.name])
        if actual != expected:
            findings.append(f"{path.name}: the README row says "
                            + " → ".join(_display(s) for s in actual)
                            + "; the prompt runs " + " → ".join(_display(s) for s in expected)
                            + " — fix the README to the prompt")
    for name in sorted(set(rows) - {p.name for p in prompts}):
        findings.append(f"{prompts_rel}/{PROMPTS_README} has a row for {name}, which is not a "
                        "prompt in this directory")
    return _verdict(findings)


def _display(step: str) -> str:
    return step if step.startswith("close-tick.sh") else f"/minder:mem:{step}"


# --------------------------------------------------------------------------- #
# lenses
# --------------------------------------------------------------------------- #

def _tables(text: str, header_start: str) -> list[tuple[str, list[str], list[list[str]]]]:
    """Every markdown table whose header row starts with `header_start`:
    (enclosing `##` heading, header cells, data rows), placeholder rows dropped."""
    out = []
    heading = ""
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("## "):
            heading = line[3:].strip()
        if line.startswith(header_start):
            header = _cells(line)
            rows = []
            i += 2  # the header and its separator
            while i < len(lines) and lines[i].startswith("|"):
                cells = _cells(lines[i])
                if cells and cells[0] and cells[0] != "_(empty)_":
                    rows.append(cells)
                i += 1
            out.append((heading, header, rows))
            continue
        i += 1
    return out


def _cells(line: str) -> list[str]:
    return [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]


def _cadence(cell: str) -> tuple[str, str]:
    hit = re.match(r"^\s*([a-z]+)\s*(?:\(([^)]*)\))?\s*$", cell)
    if not hit:
        return cell, ""
    cadence, anchor = hit.group(1), (hit.group(2) or "").strip()
    if not anchor:
        anchor = "daily" if cadence == "daily" else ""
    return cadence, _DAY_ABBREVIATIONS.get(anchor, anchor)


def _assigned_strings(path: Path, name: str):
    """The string elements of a module-level tuple/list assigned to `name`, or None."""
    tree = ast.parse(_read(path))
    for node in tree.body:
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target] if isinstance(node, ast.AnnAssign) else [])
        if any(isinstance(t, ast.Name) and t.id == name for t in targets) and node.value is not None:
            value = node.value
            if isinstance(value, (ast.Tuple, ast.List, ast.Set)):
                return [e.value for e in value.elts
                        if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if isinstance(value, ast.Dict):
                return [k.value for k in value.keys
                        if isinstance(k, ast.Constant) and isinstance(k.value, str)]
            return None
    return None


def row_lenses(tree: Tree) -> RowResult:
    registries = tree.base() / "_system" / "registries"
    registry = registries / "AGENT_LENSES.md"
    lenses_dir = registries / "lenses"
    if not registry.is_file() or not lenses_dir.is_dir():
        return _verdict([f"{registry.relative_to(tree.root)} or its lenses/ folder is missing"])
    text = _read(registry)
    findings: list[str] = []
    rows: dict[str, dict[str, str]] = {}
    for heading, header, data in _tables(text, "| ID | Name | Type |"):
        for cells in data:
            row = dict(zip(header, cells))
            lens = row.get("ID", "")
            if lens in rows:
                findings.append(f"AGENT_LENSES.md lists {lens} twice")
            rows[lens] = row
            allowed = _LENS_SECTION_STATUS.get(heading)
            if allowed and row.get("Status") not in allowed:
                findings.append(f"AGENT_LENSES.md: {lens} sits under `## {heading}` with "
                                f"status {row.get('Status')!r}")
    folders = {p.name for p in lenses_dir.iterdir()
               if p.is_dir() and not p.name.startswith(("_", "."))}
    shipped = _assigned_strings(tree.root / "scripts/lib/ownership.py", "SHIPPED_LENSES")
    if not shipped:
        return _verdict(["scripts/lib/ownership.py has no readable `SHIPPED_LENSES`"])
    for lens in sorted(set(rows) - set(shipped)):
        findings.append(f"AGENT_LENSES.md row {lens} is not in `SHIPPED_LENSES` of scripts/lib/ownership.py, so a "
                        "release would leave the lens out")
    # A folder the list does not know is a lens of the owner's own, and has no row.
    folders &= set(shipped) | set(rows)
    for lens in sorted(set(rows) - folders):
        findings.append(f"AGENT_LENSES.md row {lens} has no folder lenses/{lens}/")
    for lens in sorted(folders - set(rows)):
        findings.append(f"lenses/{lens}/ has no row in AGENT_LENSES.md")
    for lens in sorted(folders & set(rows)):
        prompt = lenses_dir / lens / "prompt.md"
        if not prompt.is_file():
            findings.append(f"lenses/{lens}/ has no prompt.md")
            continue
        fm = _frontmatter(_read(prompt))
        row = rows[lens]
        cadence, anchor = _cadence(row.get("Cadence", ""))
        expect = {
            "id": lens, "name": row.get("Name", ""), "type": row.get("Type", ""),
            "input_type": row.get("Input", ""), "cadence": cadence,
            "cadence_anchor": anchor, "self_history": row.get("Self-history", ""),
            "status": row.get("Status", ""),
        }
        for field, want in expect.items():
            got = fm.get(field, "")
            if field == "cadence_anchor" and cadence == "daily" and got in ("", "daily"):
                continue
            if got != want:
                findings.append(f"lenses/{lens}/prompt.md: {field} is {got!r}, the registry "
                                f"row says {want!r}")
    for lens, row in sorted(rows.items()):
        if row.get("Status") == "active" and not re.search(
                rf"^### {re.escape(lens)}\s*$", text, flags=re.MULTILINE):
            findings.append(f"active lens {lens} has no `### {lens}` summary in AGENT_LENSES.md")
    return _verdict(findings)


# --------------------------------------------------------------------------- #
# sources
# --------------------------------------------------------------------------- #

def row_sources(tree: Tree) -> RowResult:
    base = tree.base()
    registries = base / "_system" / "registries"
    registry = registries / ("SOURCES.template.md" if tree.authoring else "SOURCES.md")
    if not registry.is_file():
        return _verdict([f"{registry.relative_to(tree.root)} does not exist"])
    profiles = base / "_system" / "scripts" / "metric_day_profiles.py"
    try:
        profile_ids = _assigned_strings(profiles, "_BY_SOURCE")
    except (OSError, SyntaxError) as exc:
        raise CouldNotRun(f"{profiles.relative_to(tree.root)} cannot be read: {exc}") from exc
    if profile_ids is None:
        raise CouldNotRun(f"{profiles.relative_to(tree.root)} declares no `_BY_SOURCE` mapping")
    text = _read(registry)
    name = registry.name
    findings: list[str] = []
    routing: dict[str, str] = {}
    for _, header, data in _tables(text, "| Family | Branch |"):
        for cells in data:
            routing[cells[0]] = " | ".join(cells)
    raw_routing_lines = [line for line in text.splitlines() if line.startswith("| `")]
    if not routing:
        findings.append(f"{name} has no `### Family routing` table")
    for family, line in sorted(routing.items()):
        source_line = next((l for l in raw_routing_lines if l.startswith(f"| `{family}`")), line)
        for script in re.findall(r"`([^`\s]+\.py)`", source_line):
            if not _script_exists(tree, base, script):
                findings.append(f"{name}: the `{family}` routing row names {script}, which "
                                "does not exist")
    routable: set[str] = set()
    for heading, header, data in _tables(text, "| ID | Inbox Path | Family |"):
        for cells in data:
            row = dict(zip(header, cells))
            src, family = row.get("ID", ""), row.get("Family", "")
            if heading.lower().startswith(("active sources", "reserved sources")):
                routable.add(src)
            if family not in routing:
                findings.append(f"{name}: source {src} has family {family!r}, which the "
                                "Family routing table does not route")
            elif family == METRIC_DAY_FAMILY and src not in profile_ids:
                findings.append(f"{name}: metric-day source {src} has no profile in "
                                "metric_day_profiles._BY_SOURCE (it would fall back to the "
                                "biometric profile silently)")
    if tree.authoring:
        # The registry side of `_BY_SOURCE`: a profile the engine ships for a
        # source no Active or Reserved template row registers is code a new
        # install can never route to. In a user's clone SOURCES.md is the
        # owner's, and retiring a source there is their call.
        for src in sorted(set(profile_ids) - routable):
            findings.append(f"metric_day_profiles._BY_SOURCE has a profile for {src}, which no "
                            f"Active or Reserved row of {name} registers — add its row (and "
                            "release gives it its folders)")
    return _verdict(findings)


def _script_exists(tree: Tree, base: Path, script: str) -> bool:
    candidates = [base / script, tree.root / script]
    if "/" not in script:
        candidates += [base / "_system" / "scripts" / script, tree.root / "scripts" / script]
    return any(p.is_file() for p in candidates)


# --------------------------------------------------------------------------- #
# gates-verify-ci
# --------------------------------------------------------------------------- #

def _strings_of(obj, depth: int = 0, seen: set | None = None) -> list[str]:
    """Every string reachable from a registry row's adapter: partial arguments,
    closure cells, constants, defaults — how an adapter names the script it runs."""
    seen = set() if seen is None else seen
    if depth > 4 or id(obj) in seen:
        return []
    seen.add(id(obj))
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, Path):
        return [obj.as_posix()]
    if isinstance(obj, (tuple, list, set, frozenset)):
        return [s for item in obj for s in _strings_of(item, depth + 1, seen)]
    if isinstance(obj, dict):
        return [s for kv in obj.items() for item in kv for s in _strings_of(item, depth + 1, seen)]
    out: list[str] = []
    if isinstance(obj, functools.partial):
        out += _strings_of(obj.func, depth + 1, seen)
        out += _strings_of(obj.args, depth + 1, seen)
        out += _strings_of(obj.keywords, depth + 1, seen)
        return out
    func = getattr(obj, "__func__", obj)
    code = getattr(func, "__code__", None)
    if code is not None:
        out += [getattr(func, "__name__", ""), getattr(func, "__qualname__", "")]
        out += _code_strings(code)
        for cell in getattr(func, "__closure__", None) or ():
            try:
                out += _strings_of(cell.cell_contents, depth + 1, seen)
            except ValueError:  # an empty cell
                continue
        out += _strings_of(getattr(func, "__defaults__", None) or (), depth + 1, seen)
        out += _strings_of(getattr(func, "__kwdefaults__", None) or {}, depth + 1, seen)
        return out
    if callable(obj) and hasattr(obj, "__dict__"):
        out += _strings_of(vars(obj), depth + 1, seen)
    return out


def _code_strings(code) -> list[str]:
    out: list[str] = []
    for const in code.co_consts:
        if isinstance(const, str):
            out.append(const)
        elif inspect.iscode(const):
            out += _code_strings(const)
    return out


def _row_strings(row) -> list[str]:
    import dataclasses  # noqa: PLC0415

    if dataclasses.is_dataclass(row):
        values = [getattr(row, f.name) for f in dataclasses.fields(row)]
    elif hasattr(row, "_asdict"):
        values = list(row._asdict().values())
    else:
        values = list(vars(row).values())
    out: list[str] = []
    for value in values:
        out += _strings_of(value)
    return out


def _names(stem: str, text: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(stem)}(?![A-Za-z0-9_])", text) is not None


def _red_test_exists(tree: Tree, node_id: str) -> bool:
    path_part, _, rest = node_id.partition("::")
    names = [re.sub(r"\[.*\]$", "", n) for n in rest.split("::") if n]
    if not names:
        return False
    for base in (tree.root, tree.base() / "_system" / "scripts"):
        candidate = base / path_part
        if not candidate.is_file():
            continue
        try:
            scope = ast.parse(_read(candidate)).body
        except SyntaxError:
            return False
        for i, name in enumerate(names):
            match = next((n for n in scope if isinstance(
                n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name), None)
            if match is None:
                break
            if i == len(names) - 1:
                return isinstance(match, (ast.FunctionDef, ast.AsyncFunctionDef))
            scope = match.body
    return False


def _reads_registry(module: ast.Module) -> bool:
    for node in ast.walk(module):
        if isinstance(node, ast.Import) and any(a.name == "lib.invariants" for a in node.names):
            return True
        if isinstance(node, ast.ImportFrom):
            if node.module == "lib.invariants":
                return True
            if node.module == "lib" and any(a.name == "invariants" for a in node.names):
                return True
    return False


def row_gates_verify_ci(tree: Tree) -> RowResult:
    try:
        invariants = importlib.import_module("lib.invariants")
        rows = list(invariants.INVARIANTS)
    except Exception as exc:  # noqa: BLE001 — an unreadable registry is a question not asked
        raise CouldNotRun(f"the invariant registry scripts/lib/invariants.py cannot be "
                          f"read: {exc}") from exc
    findings: list[str] = []
    gate_stems = sorted(p.stem for p in (tree.root / "scripts").glob("check_*.py") if p.is_file())

    # Every gate script has a registry row.
    row_texts = {row.id: " ".join(_row_strings(row)) for row in rows}
    for stem in gate_stems:
        if not any(_names(stem, text) for text in row_texts.values()):
            findings.append(f"scripts/{stem}.py has no row in the invariant registry "
                            "(active, pending or elsewhere)")

    # The release runs exactly the release-phase rows: it reads the registry and restates none.
    release = tree.root / "scripts" / "release_engine.py"
    if not release.is_file():
        findings.append("scripts/release_engine.py does not exist")
    else:
        source = _read(release)
        module = ast.parse(source)
        if not _reads_registry(module):
            findings.append("release_engine.py does not import lib.invariants — its gate "
                            "list is not the registry's")
        for stem in gate_stems:
            if _names(stem, source):
                findings.append(f"release_engine.py names the gate {stem} — the release runs "
                                "gates only through the registry's release_phase rows")
        phase_ids = {row.id for row in rows
                     if getattr(row, "kind", "invariant") != "elsewhere"
                     and getattr(row, "release_phase", "none") != "none"}
        restated = sorted({node.value for node in ast.walk(module)
                           if isinstance(node, ast.Constant) and node.value in phase_ids})
        if restated:
            findings.append("release_engine.py restates registry row ids ("
                            + ", ".join(restated) + ") — a list of its own leaves out "
                            "whatever row is added next")

    # CI: every workflow declared, none calls a gate directly.
    workflows_dir = tree.root / CI_WORKFLOWS_REL
    present = sorted(p for p in workflows_dir.glob("*") if p.suffix in (".yml", ".yaml")) \
        if workflows_dir.is_dir() else []
    for path in present:
        text = _read(path)
        role = CI_WORKFLOWS.get(path.name)
        if role is None:
            findings.append(f"{CI_WORKFLOWS_REL}/{path.name} is not a declared workflow "
                            f"(declared: {', '.join(sorted(CI_WORKFLOWS))})")
        for stem in gate_stems:
            if re.search(rf"(?<![A-Za-z0-9_]){re.escape(stem)}\.py", text):
                findings.append(f"{CI_WORKFLOWS_REL}/{path.name} runs scripts/{stem}.py "
                                "directly — CI reaches gates through scripts/verify.py or "
                                "the fleet harness")
        command = CI_ROLE_COMMAND.get(role or "")
        if command and command not in text:
            findings.append(f"{CI_WORKFLOWS_REL}/{path.name} is the {role} workflow and does "
                            f"not run {command}")
    for name in sorted(set(CI_WORKFLOWS) - {p.name for p in present}):
        findings.append(f"the declared {CI_WORKFLOWS[name]} workflow {CI_WORKFLOWS_REL}/{name} "
                        "does not exist")

    # Every active row proves itself with a red test that exists.
    for row in rows:
        if getattr(row, "kind", "invariant") == "elsewhere" or row.status != "active":
            continue
        if not row.red_test:
            findings.append(f"active row {row.id} names no red test")
        elif not _red_test_exists(tree, row.red_test):
            findings.append(f"active row {row.id}: its red test {row.red_test} does not exist")
    return _verdict(findings)


# --------------------------------------------------------------------------- #
# driver
# --------------------------------------------------------------------------- #

ROWS: dict[str, tuple[str, Callable[[Tree], RowResult]]] = {
    "skills-discovery": ("both", row_skills_discovery),
    "skills-agents": ("both", row_skills_agents),
    "base-paragraph": ("both", row_base_paragraph),
    "skill-set-source": ("both", row_skill_set_source),
    "legacy-skill-catalog": ("both", row_legacy_skill_catalog),
    "ticks-skills": ("both", row_ticks_skills),
    "lenses": ("both", row_lenses),
    "sources": ("both", row_sources),
    "gates-verify-ci": ("authoring", row_gates_verify_ci),
    "skills-maintainer-class": ("authoring", row_skills_maintainer_class),
    "docs-reachable": ("both", row_docs_reachable),
    "retired-doc-homes": ("both", row_retired_doc_homes),
    "moved-forwarders": ("both", row_moved_forwarders),
    "published-interfaces": ("both", row_published_interfaces),
}


def _run_row(tree: Tree, row_id: str, explicit: bool) -> RowResult:
    scope, fn = ROWS[row_id]
    try:
        if scope != "both" and scope != tree.kind:
            if explicit:
                return RowResult(COULD_NOT_RUN, reason=f"{row_id} is {scope} only and this is "
                                                       f"a {tree.kind} tree")
            return RowResult(NOT_APPLICABLE, reason=f"not applicable here ({scope} only)")
        return fn(tree)
    except CouldNotRun as exc:
        return RowResult(COULD_NOT_RUN, reason=str(exc))
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        return RowResult(COULD_NOT_RUN, reason=f"{type(exc).__name__}: {exc}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Compare the engine's restated compositions, computed from the tree.")
    parser.add_argument("--root", type=Path, default=ENGINE_ROOT,
                        help="the tree to check (default: this script's repository)")
    parser.add_argument("--only", default=None,
                        help="comma-separated row ids: " + ", ".join(ROWS))
    args = parser.parse_args(argv)

    selected = list(ROWS)
    if args.only:
        selected = [r.strip() for r in args.only.split(",") if r.strip()]
        unknown = [r for r in selected if r not in ROWS]
        if unknown or not selected:
            print(f"check_composition: could not run: unknown row {', '.join(unknown) or '(none)'}"
                  f" — the rows are {', '.join(ROWS)}", file=sys.stderr)
            return EXIT_COULD_NOT_RUN

    root = args.root.resolve()
    if not root.is_dir():
        print(f"check_composition: could not run: {root} is not a directory", file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    try:
        tree = Tree(root)
    except CouldNotRun as exc:
        print(f"check_composition: could not run: {exc}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    except Exception as exc:  # noqa: BLE001 — the tree's own library failed to load
        print(f"check_composition: could not run: the tree's scripts/lib cannot be loaded: "
              f"{exc}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN

    results = {row_id: _run_row(tree, row_id, explicit=bool(args.only)) for row_id in selected}
    try:
        kind = f"{tree.kind} tree"
    except CouldNotRun:
        kind = "not an engine tree"
    print(f"check_composition — {root} ({kind})")
    red, blocked = [], []
    for row_id, result in results.items():
        if result.status == RED:
            red.append(row_id)
            print(f"  {row_id}: RED")
            for finding in result.findings:
                print(f"    - {finding}")
        elif result.status == COULD_NOT_RUN:
            blocked.append(row_id)
            print(f"  {row_id}: could not run")
            print(f"check_composition: {row_id} could not run: {result.reason}", file=sys.stderr)
        elif result.status == NOT_APPLICABLE:
            print(f"  {row_id}: {result.reason}")
        else:
            print(f"  {row_id}: green")
        for note in result.notes:
            print(f"    info: {note}")
    if red:
        count = sum(len(results[r].findings) for r in red)
        print(f"check_composition: RED — {count} finding(s) in {', '.join(red)}")
        return EXIT_RED
    if blocked:
        print(f"check_composition: could not run {', '.join(blocked)}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    print("check_composition: ok")
    return EXIT_GREEN


if __name__ == "__main__":
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from lib.portable import configure_std_streams  # noqa: E402

        configure_std_streams()
    except Exception:  # noqa: BLE001 — stream setup is cosmetic; the check still runs
        pass
    sys.exit(main())
