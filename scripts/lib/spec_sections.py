#!/usr/bin/env python3
"""The one writer of a live registry's spec sections.

Some registries are owner data with engine text inside them: a live
`AUDIENCES.md` / `DOMAINS.md` holds the owner's `## Extensions` rows beside
sections that explain the vocabulary and that every user's file must carry
exactly as the engine ships it. The template's `registry:` header declares
which headings are which (`spec_sections:` / `owner_sections:`). Release copies
the template once and update never touches the live path, so without a writer
the engine text in every existing file freezes at the day it was seeded, and a
hand edit of it would break the rule that owner data changes only through its
declared writer. This module is that writer — the only one — and it exists to
prevent two failures:

  * **An owner's byte lost.** The frontmatter and every owner section are
    carried through byte for byte, in the live file's own newline convention;
    after reassembly the output is split again and compared slice by slice, and
    any difference is a refusal with nothing written.
  * **An owner's words overwritten as if they were the engine's.** The spec
    text is replaced only when it is text the engine wrote. In the authoring
    tree that is the current template or any committed blob of the template
    path, compared as a whole. In a released clone it is each spec section on
    its own: it equals the current template's, or its hash is listed under its
    name in the spec-section history the engine ships
    (`zettelkasten/_system/registries/spec-sections-history.json`). A clone's
    git history is never provenance there — not its root commit, which is the
    skeleton's first release for a `git clone` and possibly the owner's own
    edit for a template clone — and nothing fetched, no environment variable
    and no commit of the owner's ever is. Anything else is refused, naming every
    spec section whose text no engine version holds and the remedy (move that
    text under an owner section, or into a note).

Sections. The text after the frontmatter up to the first heading of level two
or deeper is the section `_preamble`; every later heading starts a section. A
spec section runs to the next heading of any level; an owner section runs to
the next heading of the same or a higher level, so a heading the owner adds
inside it is owner content. Headings inside fenced code are not headings.

Prose sections. A registry whose rows are the owner's throughout (`PEOPLE.md`)
declares `prose_sections:` instead, every heading of the template in it: the
engine's text is what stands between a section's heading and its first table,
and everything else — the tables, a section the template does not have, the
order of the sections, a `**Last Updated:**` line — is the owner's. Each such
text is judged by the history on its own: one the engine wrote is replaced
where it stands, one the owner edited is refused and named, and refusing one
does not hold up the others. A section the live file lacks is not added. In the
authoring tree the live file is the maintainer's data and never a finding of an
unnamed `--check`: its text lagging there says nothing about what ships.

Pairs: every strip-seed `template:` entry of `.engine-manifest.yml` whose
header declares `spec_sections:` or `prose_sections:`, with its live sibling at
the stripped path.
In the authoring tree the template text is the working-tree template; in a
released clone the caller passes the ref that holds it (`--template-ref`).

The history file. `{<template path>: {<section name>: [sha256 hex, ...]}}`,
a section named as `split` names it (`_preamble`, or the heading line with its
`#` marks), each hash taken over the spec segment's text exactly as `split`
yields it, LF-normalised, UTF-8; keys sorted, lists sorted and unique, two-space
indent, trailing newline. `--write-history` (authoring tree only) writes it from
every committed blob of each spec-bearing template plus the working-tree
template, each split by the current template's classification, added to what
the file already lists — the file only grows; `--check-history` is red when the
file is missing or lacks any of those hashes (extra hashes are history the
engine shipped, never a finding). Both could not run in a shallow clone, whose
truncated history would read as complete. Generate it before committing a
template change.

Usage (result protocol: 0 nothing to do or done · 1 differs (`--check`),
refused, or the history is incomplete (`--check-history`) · 2 could not run,
with the reason):

  python3 scripts/lib/spec_sections.py --check [<live path> ...]
  python3 scripts/lib/spec_sections.py --apply [<live path> ...]
  python3 scripts/lib/spec_sections.py --apply --template-ref upstream/main
  python3 scripts/lib/spec_sections.py --write-history
  python3 scripts/lib/spec_sections.py --check-history

Standard library only: `scripts/` is landed by every updater before anything
installs dependencies.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Collection, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lib import manifest as _manifest  # noqa: E402
    from lib.portable import configure_std_streams, write_bytes_atomic  # noqa: E402
else:
    from . import manifest as _manifest
    from .portable import configure_std_streams, write_bytes_atomic

__all__ = [
    "PREAMBLE",
    "SpecSectionError",
    "CannotRun",
    "Classification",
    "Segment",
    "Outcome",
    "Pair",
    "header_lists",
    "template_headings",
    "classification",
    "split",
    "spec_part",
    "lagging_sections",
    "reconcile",
    "find_pairs",
    "provenance_texts",
    "HISTORY_REL",
    "section_digest",
    "build_history",
    "history_json",
    "load_history",
    "history_gaps",
    "write_history",
    "assess",
    "main",
]

PREAMBLE = "_preamble"
MANIFEST = ".engine-manifest.yml"
HISTORY_REL = "zettelkasten/_system/registries/spec-sections-history.json"
UNCHANGED, REWRITTEN, REFUSED = "unchanged", "rewritten", "refused"

_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+.*)?$")
_FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
_LINE_RE = re.compile(r"[^\n]*\n|[^\n]+\Z")
_MARKER_RE = re.compile(r"<!--\s*(BEGIN|END)\s+([^\s>]+)\s*-->")
_TOP_KEY_RE = re.compile(r"^([A-Za-z_][\w-]*)\s*:(.*)$")


class SpecSectionError(ValueError):
    """A template's header does not classify its headings exactly once."""


class CannotRun(RuntimeError):
    """The writer cannot look: no manifest, no template text, no git lineage."""


# --------------------------------------------------------------------------- #
# lines, headings, the header
# --------------------------------------------------------------------------- #

def _lines(text: str) -> List[Tuple[int, str]]:
    """(offset, line without its end-of-line) for every line of `text`."""
    return [(m.start(), m.group(0).rstrip("\n").rstrip("\r")) for m in _LINE_RE.finditer(text)]


def _frontmatter_end(text: str) -> int:
    """Offset just past the frontmatter's closing `---` line; 0 when none."""
    lines = _lines(text)
    if not lines or lines[0][1] != "---":
        return 0
    for index in range(1, len(lines)):
        if lines[index][1] == "---":
            return lines[index + 1][0] if index + 1 < len(lines) else len(text)
    return 0


def _headings(text: str, start: int) -> List[Tuple[int, int, str]]:
    """(offset, level, heading text) of every heading at or after `start`,
    fenced code excluded. The heading text is the line, stripped."""
    out: List[Tuple[int, int, str]] = []
    fence: Optional[str] = None
    for offset, line in _lines(text):
        if offset < start:
            continue
        opened = _FENCE_RE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
            continue
        if opened:
            fence = opened.group(1)
            continue
        match = _HEADING_RE.match(line)
        if match:
            out.append((offset, len(match.group(1)), line.strip()))
    return out


def _scalar(raw: str, where: str) -> str:
    raw = raw.strip()
    if raw.startswith('"'):
        out, index = [], 1
        while index < len(raw):
            char = raw[index]
            if char == "\\" and index + 1 < len(raw):
                out.append({"n": "\n", "t": "\t"}.get(raw[index + 1], raw[index + 1]))
                index += 2
                continue
            if char == '"':
                rest = raw[index + 1:].strip()
                if rest and not rest.startswith("#"):
                    raise SpecSectionError(f"{where}: text after a quoted heading: {raw!r}")
                return "".join(out)
            out.append(char)
            index += 1
        raise SpecSectionError(f"{where}: unterminated quoted heading: {raw!r}")
    if raw.startswith("'"):
        end = raw.find("'", 1)
        while end != -1 and raw[end:end + 2] == "''":
            end = raw.find("'", end + 2)
        if end == -1:
            raise SpecSectionError(f"{where}: unterminated quoted heading: {raw!r}")
        return raw[1:end].replace("''", "'")
    if raw.startswith(("#", "[", "{")):
        raise SpecSectionError(
            f"{where}: {raw!r} — write each heading as a double-quoted item of a block list "
            "(a bare `- ## Heading` is a YAML comment)")
    return re.sub(r"\s+#.*$", "", raw)


def header_lists(text: str) -> Optional[Dict[str, List[str]]]:
    """`spec_sections` / `owner_sections` / `prose_sections` of a Markdown file's `registry:`
    frontmatter header, as written; None when the file has no such header.

    Reads the one shape the headers use — block lists of quoted headings under
    a top-level `registry:` key — and refuses any other shape of those keys
    rather than guessing at it. A key absent from the header is absent from the
    result.
    """
    end = _frontmatter_end(text.replace("\r\n", "\n"))
    if not end:
        return None
    lines = [line for _, line in _lines(text.replace("\r\n", "\n")[:end])][1:-1]
    found: Optional[Dict[str, List[str]]] = None
    index = 0
    while index < len(lines):
        line = lines[index]
        top = _TOP_KEY_RE.match(line)
        if top and top.group(1) == "registry" and not line.startswith((" ", "\t")):
            found = {}
            index += 1
            while index < len(lines) and (not lines[index].strip()
                                          or lines[index].startswith((" ", "\t"))):
                key = re.match(r"^(\s+)(spec_sections|owner_sections|prose_sections)\s*:(.*)$", lines[index])
                if not key:
                    index += 1
                    continue
                name, inline = key.group(2), key.group(3).split(" #", 1)[0].strip()
                if inline:
                    raise SpecSectionError(
                        f"registry.{name}: {inline!r} — write it as a block list of "
                        "double-quoted headings")
                depth = len(key.group(1))
                items: List[str] = []
                index += 1
                while index < len(lines):
                    item = lines[index]
                    if not item.strip() or item.strip().startswith("#"):
                        index += 1
                        continue
                    indent = len(item) - len(item.lstrip(" "))
                    if indent <= depth or not item.strip().startswith("-"):
                        break
                    items.append(_scalar(item.strip()[1:], f"registry.{name}"))
                    index += 1
                found[name] = items
            continue
        index += 1
    return found


# --------------------------------------------------------------------------- #
# classification and splitting
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Classification:
    spec: Tuple[str, ...]
    owner: Tuple[str, ...]
    prose: Tuple[str, ...] = ()

    def is_owner(self, heading: str) -> bool:
        return heading in self.owner


def template_headings(text: str) -> List[str]:
    """`_preamble` and every section heading of a template, in order."""
    text = text.replace("\r\n", "\n")
    names, seen_section = [PREAMBLE], False
    for _, level, heading in _headings(text, _frontmatter_end(text)):
        if level >= 2:
            seen_section = True
        if seen_section:
            names.append(heading)
    return names


def classification(template_text: str) -> Classification:
    """The template's declared classification, refused unless every heading of
    the template — `_preamble` included — is in exactly one of
    `spec_sections` / `owner_sections` — or all of them in `prose_sections` —
    and every listed heading exists."""
    lists = header_lists(template_text)
    if lists and "prose_sections" in lists:
        return _prose_classification(lists, template_headings(template_text))
    if lists is None or "spec_sections" not in lists:
        raise SpecSectionError("the template's registry: header declares no spec_sections")
    if "owner_sections" not in lists:
        raise SpecSectionError(
            "the template's registry: header declares spec_sections without owner_sections — "
            "every heading must be classified as one or the other")
    spec, owner = lists["spec_sections"], lists["owner_sections"]
    names = template_headings(template_text)
    problems = []
    duplicated = sorted({name for name in names if names.count(name) > 1})
    if duplicated:
        problems.append("heading(s) appear more than once in the template: "
                        + ", ".join(duplicated))
    both = sorted(set(spec) & set(owner))
    if both:
        problems.append("classified as both spec and owner: " + ", ".join(both))
    unclassified = [name for name in names if name not in spec and name not in owner]
    if unclassified:
        problems.append("not classified in spec_sections or owner_sections: "
                        + ", ".join(unclassified))
    ghosts = [name for name in list(spec) + list(owner) if name not in names]
    if ghosts:
        problems.append("listed but absent from the template: " + ", ".join(ghosts))
    if problems:
        raise SpecSectionError("; ".join(problems))
    return Classification(tuple(spec), tuple(owner))


def _prose_classification(lists: Mapping[str, List[str]], names: List[str]) -> Classification:
    prose = lists["prose_sections"]
    problems = []
    if "spec_sections" in lists or "owner_sections" in lists:
        problems.append("prose_sections stands beside spec_sections or owner_sections — a "
                        "registry declares one kind")
    if sorted(prose) != sorted(names):
        problems.append("prose_sections and the template's headings differ: "
                        + ", ".join(sorted(set(prose) ^ set(names)) or ["a heading twice"]))
    if problems:
        raise SpecSectionError("; ".join(problems))
    return Classification((), (), tuple(prose))


@dataclass(frozen=True)
class Segment:
    kind: str     # "frontmatter" | "spec" | "owner" | "prose"
    name: str
    text: str     # raw text, end-of-line bytes as in the file


def split(text: str, cls: Classification) -> List[Segment]:
    """The file as consecutive segments: its frontmatter, then `_preamble`,
    then one segment per section. A heading that is not an owner heading starts
    a spec segment named by its own text — declared or not. Under a prose
    classification a declared section is its prose, then the owner's rest."""
    end = _frontmatter_end(text)
    if cls.prose:
        return _split_prose(text, end, cls)
    segments = [Segment("frontmatter", "", text[:end])]
    starts: List[Tuple[int, str, str]] = []
    owner_level: Optional[int] = None
    seen_section = False
    for offset, level, heading in _headings(text, end):
        if level >= 2:
            seen_section = True
        if not seen_section:
            continue
        if owner_level is not None and level > owner_level:
            continue
        owner_level = level if cls.is_owner(heading) else None
        starts.append((offset, "owner" if owner_level is not None else "spec", heading))
    first = starts[0][0] if starts else len(text)
    segments.append(Segment("spec", PREAMBLE, text[end:first]))
    for index, (offset, kind, name) in enumerate(starts):
        stop = starts[index + 1][0] if index + 1 < len(starts) else len(text)
        segments.append(Segment(kind, name, text[offset:stop]))
    return segments


def _split_prose(text: str, end: int, cls: Classification) -> List[Segment]:
    headings = _headings(text, end)
    tops = [(offset, name) for offset, level, name in headings if level == 2]
    # The blank lines a file opens with belong to nobody's text.
    first = end + len(text[end:]) - len(text[end:].lstrip("\r\n"))
    starts = [(first, PREAMBLE)] + tops
    segments = [Segment("frontmatter", "", text[:first])]
    for index, (offset, name) in enumerate(starts):
        stop = starts[index + 1][0] if index + 1 < len(starts) else len(text)
        if name not in cls.prose:
            segments.append(Segment("owner", name, text[offset:stop]))
            continue
        inner = [o for o, level, _ in headings if level > 2 and offset < o < stop]
        # A `|` line inside a fence is an example, not the owner's table.
        table = [offset + o for o, line in _unfenced(text[offset:stop]) if line.startswith("|")]
        rest = min(inner[:1] + table[:1] + [stop])
        segments.append(Segment("prose", name, text[offset:rest]))
        if rest < stop:
            segments.append(Segment("owner", name, text[rest:stop]))
    return segments


def _unfenced(text: str) -> List[Tuple[int, str]]:
    out: List[Tuple[int, str]] = []
    fence: Optional[str] = None
    for offset, line in _lines(text):
        opened = _FENCE_RE.match(line)
        if fence is not None:
            if opened and opened.group(1)[0] == fence[0] and len(opened.group(1)) >= len(fence):
                fence = None
        elif opened:
            fence = opened.group(1)
        else:
            out.append((offset, line))
    return out


SpecPart = Tuple[Tuple[str, str, Optional[str]], ...]


def spec_part(segments: Sequence[Segment]) -> SpecPart:
    """The comparable spec part: each spec section's newline-normalised text,
    and a placeholder where an owner section sits."""
    out = []
    for segment in segments:
        if segment.kind == "spec":
            out.append(("spec", segment.name, segment.text.replace("\r\n", "\n")))
        elif segment.kind == "owner":
            out.append(("owner", segment.name, None))
    return tuple(out)


def lagging_sections(live: SpecPart, target: SpecPart) -> List[str]:
    """The spec sections whose live text differs from (or is missing against)
    `target`, in the target's order, then any the live file adds."""
    live_text = {name: text for kind, name, text in live if kind == "spec"}
    target_text = {name: text for kind, name, text in target if kind == "spec"}
    out = [name for name in target_text if live_text.get(name) != target_text[name]]
    out += [name for name in live_text if name not in target_text]
    if not out and live != target:
        out = [name for kind, name, _ in target if kind == "owner"]
    return out


def _owner_slices(segments: Sequence[Segment]) -> Dict[str, List[str]]:
    slices: Dict[str, List[str]] = {}
    for segment in segments:
        if segment.kind == "owner":
            slices.setdefault(segment.name, []).append(segment.text)
    return slices


def _unpaired_markers(text: str) -> List[str]:
    """Owner markers (`<!-- BEGIN x -->` … `<!-- END x -->`) that do not pair."""
    open_names: List[str] = []
    problems: List[str] = []
    for match in _MARKER_RE.finditer(text):
        kind, name = match.group(1), match.group(2)
        if kind == "BEGIN":
            if name in open_names:
                problems.append(f"BEGIN {name} opened twice")
            open_names.append(name)
        elif name in open_names:
            open_names.remove(name)
        else:
            problems.append(f"END {name} without its BEGIN")
    problems += [f"BEGIN {name} without its END" for name in open_names]
    return problems


# --------------------------------------------------------------------------- #
# reconcile
# --------------------------------------------------------------------------- #

@dataclass
class Outcome:
    status: str                     # unchanged | rewritten | refused
    reason: str = ""
    data: Optional[bytes] = None    # the new bytes, when rewritten
    lagging: List[str] = field(default_factory=list)
    unmatched: List[str] = field(default_factory=list)


_DATED_RE = re.compile(r"^\*\*Last Updated:\*\*[^\r\n]*", re.MULTILINE)


def _undated(text: str) -> str:
    return _DATED_RE.sub("**Last Updated:**", text.replace("\r\n", "\n"))


def _reconcile_prose(text: str, eol: str, template_text: str, cls: Classification,
                     shipped: Mapping[str, Collection[str]], label: str) -> Outcome:
    """The live file with every prose text the engine wrote brought to the template's.
    `data` holds what may be written, beside a refusal too."""
    segments = split(text, cls)
    target = {s.name: s.text for s in split(template_text.replace("\r\n", "\n"), cls)
              if s.kind == "prose"}
    names = [s.name for s in segments if s.kind == "prose"]
    lagging, unmatched, rebuilt = [], [], []
    for segment in segments:
        body = segment.text
        if segment.kind == "prose" and _undated(body) != _undated(target[segment.name]):
            lagging.append(segment.name)
            known = section_digest(_undated(body)) in shipped.get(segment.name, ())
            if known and names.count(segment.name) == 1:
                dated = _DATED_RE.search(body)
                new = target[segment.name]
                if dated:
                    new = _DATED_RE.sub(lambda _: dated.group(0), new, count=1)
                body = new.replace("\n", eol)
            else:
                unmatched.append(segment.name)
        rebuilt.append(body)
    if not lagging:
        return Outcome(UNCHANGED)
    output = "".join(rebuilt)

    def rest(pieces: Sequence[Segment]) -> List[Tuple[str, str]]:
        return [(s.name, s.text) for s in pieces if s.kind != "prose"]

    if rest(split(output, cls)) != rest(segments):
        return Outcome(REFUSED, f"{label}: reassembly would change a table or a section of the "
                                "owner's — nothing written", lagging=lagging)
    data = output.encode("utf-8") if output != text else None
    if unmatched:
        return Outcome(
            REFUSED,
            f"{label}: the text above the table of {', '.join(unmatched)} is not one the engine "
            "wrote, so it stays. To have it kept current, move your own lines below the table or "
            "into a note and put the engine's back"
            + (f"; the other sections ({', '.join(n for n in lagging if n not in unmatched)}) are "
               "the engine's" if data else ""),
            data=data, lagging=lagging, unmatched=unmatched)
    return Outcome(REWRITTEN, data=data, lagging=lagging)


def _remedy(cls: Classification) -> str:
    owners = ", ".join(f"`{name}`" for name in cls.owner) or "an owner section"
    return (f"move your own text under {owners} (an owner section, carried through every "
            "update) or into a note, then run the writer again")


def reconcile(live: bytes, template_text: str, provenance: Iterable[str] = (),
              *, history: Optional[Mapping[str, Collection[str]]] = None,
              label: str = "live file") -> Outcome:
    """Decide what the live file's spec sections become.

    `unchanged` — the live spec part already equals the template's.
    `rewritten` — it is engine text; `data` holds the live file with the
    template's spec text in place. Engine text is, without `history`, a spec
    part equal as a whole to a version in `provenance` (the authoring tree's
    committed template blobs); with `history` (a released clone: section name →
    the hashes the engine shipped), every live spec section equal to the
    template's section of its name or listed by hash under it.
    `refused` — anything else, with the reason; nothing may be written.
    Raises `SpecSectionError` when the template's header is not a total
    classification.
    """
    cls = classification(template_text)
    try:
        text = live.decode("utf-8")
    except UnicodeDecodeError as exc:
        return Outcome(REFUSED, f"{label}: not UTF-8 ({exc})")
    crlf = text.count("\r\n")
    if crlf and text.count("\n") != crlf:
        return Outcome(REFUSED, f"{label}: mixed CRLF and LF line endings — reassembling it would "
                                "change some owner byte; normalise the file's line endings first")
    eol = "\r\n" if crlf else "\n"
    if cls.prose:
        shipped = history if history is not None else _prose_digests(provenance, cls)
        return _reconcile_prose(text, eol, template_text, cls, shipped, label)

    segments = split(text, cls)
    owners = _owner_slices(segments)
    missing = [name for name in cls.owner if name not in owners]
    doubled = [name for name, texts in owners.items() if len(texts) > 1]
    markers = _unpaired_markers(text)
    if missing or doubled or markers:
        detail = "; ".join(
            ([f"owner section(s) missing: {', '.join(missing)}"] if missing else [])
            + ([f"owner section(s) duplicated: {', '.join(doubled)}"] if doubled else [])
            + ([f"owner markers unpaired: {', '.join(markers)}"] if markers else []))
        return Outcome(REFUSED, f"{label}: {detail} — the owner's sections cannot be carried "
                                "through unambiguously; repair them by hand, then run the writer again")

    template = template_text.replace("\r\n", "\n")
    target_segments = split(template, cls)
    target = spec_part(target_segments)
    current = spec_part(segments)
    lagging = lagging_sections(current, target)
    if current == target:
        return Outcome(UNCHANGED)

    if history is not None:
        target_text = {name: body for kind, name, body in target if kind == "spec"}
        unmatched = [name for kind, name, body in current
                     if kind == "spec" and body != target_text.get(name)
                     and section_digest(body or "") not in history.get(name, ())]
        engine_text = not unmatched
    else:
        versions = [target]
        for older in provenance:
            versions.append(spec_part(split(older.replace("\r\n", "\n"), cls)))
        engine_text = current in versions[1:]
        if not engine_text:
            known = {(kind, name, body) for version in versions for kind, name, body in version}
            unmatched = [name for kind, name, body in current
                         if kind == "spec" and (kind, name, body) not in known]
    if not engine_text:
        if not unmatched:
            unmatched = lagging
        return Outcome(
            REFUSED,
            f"{label}: spec section(s) {', '.join(unmatched)} match neither the engine's current "
            "text nor any version the engine shipped — the spec sections of this file are "
            f"engine text; {_remedy(cls)}",
            lagging=lagging, unmatched=unmatched)

    rebuilt = [segments[0].text]
    for segment in target_segments[1:]:
        if segment.kind == "owner":
            rebuilt.append(owners[segment.name][0])
        else:
            rebuilt.append(segment.text.replace("\n", eol))
    output = "".join(rebuilt)

    again = split(output, cls)
    if (again[0].text != segments[0].text or _owner_slices(again) != owners
            or spec_part(again) != target):
        return Outcome(REFUSED, f"{label}: reassembly would change the frontmatter or an owner "
                                "section — nothing written", lagging=lagging)
    return Outcome(REWRITTEN, data=output.encode("utf-8"), lagging=lagging)


# --------------------------------------------------------------------------- #
# the repository: pairs, provenance
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Pair:
    template_rel: str
    live_rel: str
    template_text: str
    authoring: bool       # the template sits in the working tree beside its live file

    @property
    def prose(self) -> bool:
        """Is this a registry of the owner's rows, with engine prose above its tables?"""
        return "prose_sections" in (header_lists(self.template_text) or {})


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=false", *args],
        capture_output=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )


def _show(repo: Path, rev: str, rel: str) -> Optional[str]:
    proc = _git(repo, "show", f"{rev}:{rel}")
    if proc.returncode != 0:
        return None
    try:
        return proc.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _declares_spec(text: str) -> bool:
    lists = header_lists(text)
    return bool(lists) and ("spec_sections" in lists or "prose_sections" in lists)


def find_pairs(repo: Path, *, template_ref: Optional[str] = None,
               names: Sequence[str] = ()) -> List[Pair]:
    """The spec-bearing pairs of `repo`, or those of them `names` selects
    (a live path or its template path, repository-relative)."""
    manifest_path = repo / MANIFEST
    if not manifest_path.is_file():
        raise CannotRun(f"{manifest_path} is missing — the clone cannot say which registries "
                        "carry engine spec; the next update restores it")
    try:
        templates = _manifest.read_section_lite(manifest_path, "template")
        skill_seed = set(_manifest.read_section_lite(manifest_path, "seed_skill"))
    except (OSError, UnicodeDecodeError) as exc:
        raise CannotRun(f"{manifest_path} cannot be read: {exc}") from exc
    wanted = set(names)
    pairs: List[Pair] = []
    for entry in templates:
        if entry.endswith("/") or entry in skill_seed or not entry.endswith(".md"):
            continue
        live_rel = _manifest.strip_template_suffix(entry)
        if wanted and entry not in wanted and live_rel not in wanted:
            continue
        on_disk = (repo / entry).is_file()
        if template_ref:
            text = _show(repo, template_ref, entry)
            if text is None:
                text = _show(repo, template_ref, live_rel)
            if text is None:
                if wanted:
                    raise CannotRun(f"{template_ref} holds neither {entry} nor {live_rel}")
                continue
        elif on_disk:
            try:
                text = (repo / entry).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise CannotRun(f"{entry} cannot be read: {exc}") from exc
        else:
            raise CannotRun(
                f"{entry} is not in this tree (a released clone) — pass --template-ref <ref> "
                "naming the fetched engine commit that holds the template text")
        if _declares_spec(text):
            pairs.append(Pair(entry, live_rel, text, on_disk))
    found = {p.live_rel for p in pairs} | {p.template_rel for p in pairs}
    strays = sorted(wanted - found)
    if strays:
        raise CannotRun("not a spec-bearing registry (no template entry whose header declares "
                        "spec_sections): " + ", ".join(strays))
    return pairs


def provenance_texts(repo: Path, pair: Pair) -> List[str]:
    """Engine-written versions of an authoring pair's spec text: every committed
    blob of the template path. A commit of the live path — the owner's file — is
    never provenance. A released clone's provenance is the shipped history
    (`load_history`), never its git lineage."""
    if not pair.authoring:
        raise CannotRun(f"{pair.template_rel} is not in this tree — a released clone's "
                        f"provenance is {HISTORY_REL}, not its git history")
    if _git(repo, "rev-parse", "--git-dir").returncode != 0:
        return []
    out: List[str] = []
    for revision in _template_revisions(repo, pair.template_rel):
        text = _show(repo, revision, pair.template_rel)
        if text is not None and text not in out:
            out.append(text)
    return out


def _template_revisions(repo: Path, rel: str) -> List[str]:
    log = _git(repo, "log", "--format=%H", "--", rel)
    return log.stdout.decode("utf-8", "replace").split() if log.returncode == 0 else []


# --------------------------------------------------------------------------- #
# the spec-section history the engine ships
# --------------------------------------------------------------------------- #

def section_digest(text: str) -> str:
    """SHA-256 hex of one spec segment's text, LF-normalised, UTF-8."""
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _section_digests(text: str, cls: Classification) -> Dict[str, str]:
    segments = split(text.replace("\r\n", "\n"), cls)
    return {segment.name: section_digest(_undated(segment.text) if segment.kind == "prose"
                                         else segment.text)
            for segment in segments if segment.kind in ("spec", "prose")}


def _prose_digests(texts: Iterable[str], cls: Classification) -> Dict[str, Collection[str]]:
    found: Dict[str, set] = {}
    for text in texts:
        for name, digest in _section_digests(text, cls).items():
            found.setdefault(name, set()).add(digest)
    return dict(found)


def build_history(repo: Path) -> Dict[str, Dict[str, List[str]]]:
    """The history the authoring tree's template versions make: for every
    spec-bearing template, every committed blob plus the working-tree text,
    each split by the current template's classification."""
    pairs = find_pairs(repo)
    released = [pair.template_rel for pair in pairs if not pair.authoring]
    if released:
        raise CannotRun("not applicable here (authoring only): " + ", ".join(released)
                        + " is not in this tree")
    if pairs and _git(repo, "rev-parse", "--git-dir").returncode != 0:
        raise CannotRun(f"{repo} is not a git repository — the template versions cannot be read")
    if pairs:
        shallow = _git(repo, "rev-parse", "--is-shallow-repository")
        if shallow.returncode != 0 or shallow.stdout.decode("utf-8", "replace").strip() != "false":
            raise CannotRun(f"{repo} is a shallow clone — its truncated history would read as "
                            "every template version there is and drop shipped provenance; "
                            "run `git fetch --unshallow` first")
    data: Dict[str, Dict[str, List[str]]] = {}
    for pair in pairs:
        cls = classification(pair.template_text)
        sections: Dict[str, set] = {}
        texts = [pair.template_text]
        for revision in _template_revisions(repo, pair.template_rel):
            text = _show(repo, revision, pair.template_rel)
            if text is not None:
                texts.append(text)
        for text in texts:
            for name, digest in _section_digests(text, cls).items():
                sections.setdefault(name, set()).add(digest)
        data[pair.template_rel] = {name: sorted(found) for name, found in sorted(sections.items())}
    return data


def history_json(data: Mapping[str, Mapping[str, Iterable[str]]]) -> str:
    """The history file's bytes: keys sorted, lists sorted and unique, two-space
    indent, trailing newline."""
    normal = {rel: {name: sorted(set(found)) for name, found in sections.items()}
              for rel, sections in data.items()}
    return json.dumps(normal, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _parse_history(text: str) -> Dict[str, Dict[str, List[str]]]:
    data = json.loads(text)
    ok = isinstance(data, dict) and all(
        isinstance(rel, str) and isinstance(sections, dict) and all(
            isinstance(name, str) and isinstance(found, list)
            and all(isinstance(d, str) for d in found)
            for name, found in sections.items())
        for rel, sections in data.items())
    if not ok:
        raise ValueError("not a mapping of template path → section name → list of hashes")
    return data


def load_history(repo: Path, template_rel: str) -> Dict[str, Collection[str]]:
    """The shipped hashes of one template's spec sections, by section name.
    A missing, unreadable or malformed file — or one without the template —
    cannot run: refusing the owner's file on a broken history would call engine
    text the owner's."""
    path = repo / HISTORY_REL
    remedy = "the next update restores it"
    if not path.is_file():
        raise CannotRun(f"{HISTORY_REL} is missing — the versions the engine shipped cannot be "
                        f"told from the owner's text; {remedy}")
    try:
        data = _parse_history(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise CannotRun(f"{HISTORY_REL} cannot be read ({exc}); {remedy}") from exc
    if template_rel not in data:
        raise CannotRun(f"{HISTORY_REL} lists no versions of {template_rel}; {remedy}")
    return {name: set(found) for name, found in data[template_rel].items()}


def history_gaps(repo: Path) -> List[str]:
    """What the working-tree history file lacks against `build_history` — the
    file missing, unreadable, or without a hash some template version makes.
    Hashes beyond that are history the engine shipped and never a gap."""
    expected = build_history(repo)
    path = repo / HISTORY_REL
    remedy = "run `python3 scripts/lib/spec_sections.py --write-history` and commit it"
    if not path.is_file():
        return [f"{HISTORY_REL} is missing — {remedy}"] if expected else []
    try:
        found = _parse_history(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return [f"{HISTORY_REL} cannot be read ({exc}) — {remedy}"]
    gaps: List[str] = []
    for rel, sections in expected.items():
        for name, digests in sections.items():
            missing = [d for d in digests if d not in set(found.get(rel, {}).get(name, ()))]
            if missing:
                gaps.append(f"{HISTORY_REL}: {rel} section {name!r} lacks {len(missing)} "
                            f"version(s) — {remedy}")
    return gaps


def write_history(repo: Path) -> bool:
    """Write the union of the history file and `build_history`; True when its
    bytes changed. The file only grows: a hash it already lists was shipped, and
    a user seeded from that release needs it however much history this clone
    still holds."""
    path = repo / HISTORY_REL
    merged: Dict[str, Dict[str, set]] = {}
    sources = [build_history(repo)]
    if path.is_file():
        try:
            sources.insert(0, _parse_history(path.read_bytes().decode("utf-8")))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            raise CannotRun(f"{HISTORY_REL} cannot be read ({exc}) — writing over it would drop "
                            "the versions it lists; restore it from git first") from exc
    for source in sources:
        for rel, sections in source.items():
            for name, digests in sections.items():
                merged.setdefault(rel, {}).setdefault(name, set()).update(digests)
    data = history_json(merged).encode("utf-8")
    if path.is_file() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, data)
    return True


def assess(repo: Path, pair: Pair) -> Outcome:
    """Reconcile one pair's live file against its template, writing nothing."""
    live_path = repo / pair.live_rel
    if not live_path.is_file():
        return Outcome(UNCHANGED, f"{pair.live_rel}: absent — nothing to reconcile")
    live = live_path.read_bytes()
    if pair.authoring:
        return reconcile(live, pair.template_text, provenance_texts(repo, pair),
                         label=pair.live_rel)
    try:
        history = load_history(repo, pair.template_rel)
    except CannotRun:
        # A file already equal to the engine's text needs no provenance.
        current = reconcile(live, pair.template_text, label=pair.live_rel)
        if current.status == UNCHANGED:
            return current
        raise
    return reconcile(live, pair.template_text, history=history, label=pair.live_rel)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _relative(repo: Path, raw: str) -> str:
    path = Path(raw)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(repo.resolve()).as_posix()
        except ValueError:
            return path.as_posix()
    return path.as_posix()


def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true",
                      help="report what --apply would do; write nothing")
    mode.add_argument("--apply", action="store_true", help="reconcile the live files")
    mode.add_argument("--write-history", action="store_true",
                      help=f"write {HISTORY_REL} from the template versions (authoring only)")
    mode.add_argument("--check-history", action="store_true",
                      help=f"red when {HISTORY_REL} lacks a template version (authoring only)")
    parser.add_argument("--template-ref", default=None,
                        help="the git ref holding the template text (required in a released clone)")
    parser.add_argument("paths", nargs="*", help="live registry paths (default: every pair)")
    args = parser.parse_args(argv)

    repo = Path(__file__).resolve().parents[2]
    if args.write_history or args.check_history:
        if args.paths or args.template_ref:
            parser.error("--write-history / --check-history take no paths and no --template-ref")
        return _history_main(repo, write=args.write_history)
    names = [_relative(repo, raw) for raw in args.paths]
    from lib import landing  # noqa: PLC0415 — it reads this module in its turn
    work, texts = landing.Work(repo), {}
    try:
        pairs = find_pairs(repo, template_ref=args.template_ref, names=names)
        for pair in pairs if args.apply else ():
            live = repo / pair.live_rel
            texts[pair.live_rel] = live.read_bytes() if live.is_file() else None
        outcomes = [(pair, assess(repo, pair)) for pair in pairs]
    except (CannotRun, SpecSectionError) as exc:
        print(f"spec_sections: could not run — {exc}", file=sys.stderr)
        return 2

    failed = False
    for pair, outcome in outcomes:
        if outcome.status == UNCHANGED:
            print(f"ok   {pair.live_rel}: spec sections equal the template"
                  + (f" ({outcome.reason})" if outcome.reason else ""))
        elif pair.prose and pair.authoring and args.check and not names:
            print(f"ok   {pair.live_rel}: the maintainer's data here; its text above the tables of "
                  f"{', '.join(outcome.lagging)} lags the template")
        elif outcome.status == REFUSED:
            failed = True
            print(f"REFUSED {outcome.reason}", file=sys.stderr)
            if args.apply and outcome.data:
                work.writes(pair.live_rel, texts[pair.live_rel], outcome.data)
                write_bytes_atomic(repo / pair.live_rel, outcome.data)
        elif args.check:
            failed = True
            print(f"DIFFERS {pair.live_rel}: spec section(s) {', '.join(outcome.lagging)} lag the "
                  "template — `--apply` rewrites them")
        else:
            work.writes(pair.live_rel, texts[pair.live_rel], outcome.data or b"")
            write_bytes_atomic(repo / pair.live_rel, outcome.data or b"")
            print(f"wrote {pair.live_rel}: spec section(s) {', '.join(outcome.lagging)} "
                  "now equal the template; frontmatter and owner sections untouched")
    if not pairs:
        print("spec_sections: no spec-bearing registry declared")
    return 1 if failed else 0


def _history_main(repo: Path, *, write: bool) -> int:
    try:
        if write:
            changed = write_history(repo)
            print(f"{'wrote' if changed else 'ok   '} {HISTORY_REL}")
            return 0
        gaps = history_gaps(repo)
    except (CannotRun, SpecSectionError) as exc:
        print(f"spec_sections: could not run — {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"spec_sections: could not run — {exc}", file=sys.stderr)
        return 2
    for gap in gaps:
        print(gap)
    if not gaps:
        print(f"ok   {HISTORY_REL} holds every template version")
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
