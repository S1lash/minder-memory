#!/usr/bin/env python3
"""Minder Memory lint Scan A.1 — links to retired engine documents, as one class.

Failure it prevents. When an engine document retires (`.engine-manifest.yml →
retired:`), the owner's notes that link it stay as they are: they are owner
data, and the engine never rewrites them. Read as ordinary broken links, each
one becomes its own `link-broken-unresolvable` CLARIFICATION — a flood that
tells the owner nothing they can act on, about a removal they did not make.
This helper reports them as one class instead, `link-to-retired-engine-doc`:
one event per retired document, naming every note line that links it and the
homes its content moved to.

A link counts when it does not resolve in the base and its target names a
retired `.md` path: a wikilink by stem (`[[NAME]]`, with `|label` or
`#section`, or the path form `[[dir/NAME]]`) or a Markdown link whose target
ends in the retired path. A file in a folder whose name starts with a dot is linked only by its
path in the repository: its bare name, and the same path in a home folder, are other files.
Retired paths come from the clone's manifest; the
homes from the table under `## Retired engine documents` in its `dev/map.md`,
read through `scripts/lib/retired_docs.py` — the one reader of that table.

Output: JSONL on stdout, one event per linked retired document, in manifest
order —
  {"class": "link-to-retired-engine-doc", "doc": <repo-relative retired path>,
   "new_homes": [<home>, ...], "sources": ["<base-relative note>:<line>", ...]}
— one source per line holding such a link, in path then line order;
`new_homes` is `[]` only for a document the readable table holds no row for.
It writes nothing.

Exit codes, the protocol every check speaks: `0` — it looked, and every event
it found is on stdout (none is a valid answer); `2` — it could not look, the
reason on stderr and nothing on stdout. It could not look when the base does
not exist, when the clone has no manifest (it cannot know which documents
retired, whatever the notes hold), and when a note links a retired document
but the homes table in the clone's `dev/map.md` cannot be read — the clone
lacks the record of where that content went, which is not the same answer as
"no home was recorded". With no such link the table is never needed, and an
unreadable one does not stop the scan.

Usage (from the base):
    python3 _system/scripts/lint_retired_doc_links.py --root . [--repo <clone>]
"""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import sys
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

from lib import retired_docs  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

CLASS = "link-to-retired-engine-doc"
EXIT_OK, EXIT_COULD_NOT_RUN = 0, 2
# Commands of a runtime: a note that links `[[search]]` means a note of the owner's.
NOT_DOCUMENTS = "integrations/claude-code/commands/"

_WIKILINK_RE = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
_MARKDOWN_LINK_RE = re.compile(r"\[[^\]\n]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


class Base:
    """What resolves in the base: every file by name and by path, casefolded."""

    def __init__(self, root: Path):
        self.root = root
        self.notes: list[Path] = []
        self.names: set[str] = set()     # stem of a note, or full name of any file
        self.paths: set[str] = set()     # base-relative path, with and without `.md`
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root)
            if any(part.startswith(".") for part in rel.parts) or not path.is_file():
                continue
            posix = rel.as_posix().casefold()
            self.paths.add(posix)
            self.names.add(path.name.casefold())
            if path.suffix == ".md":
                self.notes.append(path)
                self.names.add(path.stem.casefold())
                self.paths.add(posix[:-3])

    def resolves_wikilink(self, target: str) -> bool:
        key = target.casefold()
        if "/" in key:
            key = key.lstrip("/")
            return key in self.paths or any(p.endswith("/" + key) for p in self.paths)
        return key in self.names

    def resolves_file(self, note: Path, target: str) -> bool:
        joined = posixpath.normpath(posixpath.join(note.parent.as_posix(), target))
        return Path(joined).is_file()


class Document:
    """One retired document and every spelling a link to it may take."""

    def __init__(self, entry: str):
        self.entry = entry
        self.stem = posixpath.basename(entry)[:-3].casefold()
        spelled = [entry]
        inside = retired_docs.base_relative(entry)
        if inside is not None:
            spelled.append(inside)
        self.paths = [p.casefold() for p in spelled]
        self.paths_no_suffix = [p[:-3] for p in self.paths]
        self.by_path_only = entry.startswith(".")

    def named_by_wikilink(self, target: str) -> bool:
        key = target.casefold().lstrip("/")
        if key.endswith(".md"):
            key = key[:-3]
        if "/" not in key:
            return key == self.stem and not self.by_path_only
        return any(p == key or p.endswith("/" + key) for p in self.paths_no_suffix)

    def named_by_markdown_link(self, target: str, resolved: str | None) -> bool:
        candidates = [target.casefold()]
        if resolved is not None:
            candidates.append(resolved.casefold())
        return any(c == p or c.endswith("/" + p) and not self.by_path_only
                   for c in candidates for p in self.paths)


def _wikilink_target(inner: str) -> str:
    target = inner.split("|", 1)[0].rstrip("\\")
    target = re.split(r"[#^]", target, maxsplit=1)[0]
    return target.strip()


def _markdown_target(raw: str) -> str:
    target = re.split(r"[#?]", raw, maxsplit=1)[0]
    return unquote(target).strip()


def _canonical(base: Base, note: Path, target: str) -> str | None:
    """A relative link target as a canonical repository path, when it can be one."""
    if _SCHEME_RE.match(target) or target.startswith("/"):
        return None
    joined = posixpath.normpath(posixpath.join(note.parent.relative_to(base.root).as_posix(),
                                               target))
    if joined.startswith("../"):
        return joined[3:]
    return retired_docs.BASE_PREFIX + joined


class CouldNotLook(Exception):
    """The scan cannot answer; the message says why."""


def documents(repo: Path) -> list[Document]:
    """The engine documents the clone's manifest retired."""
    manifest = repo / retired_docs.MANIFEST_REL
    if not manifest.is_file():
        raise CouldNotLook(f"{retired_docs.MANIFEST_REL} is not in the clone {repo} — without it "
                           "the scan cannot know which engine documents retired")
    return [Document(entry) for entry in retired_docs.retired_documents(manifest)
            if not entry.startswith(NOT_DOCUMENTS)]


def scan(root: Path, repo: Path) -> list[dict]:
    retired = documents(repo)
    if not retired:
        return []
    stems = {doc.stem for doc in retired}
    base = Base(root)
    sources: dict[str, set[tuple[str, int]]] = {doc.entry: set() for doc in retired}
    for note in base.notes:
        try:
            text = note.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        folded = text.casefold()
        if not any(stem in folded for stem in stems):
            continue
        rel = note.relative_to(root).as_posix()
        for number, line in enumerate(text.splitlines(), start=1):
            if not any(stem in line.casefold() for stem in stems):
                continue
            for m in _WIKILINK_RE.finditer(line):
                target = _wikilink_target(m.group(1))
                if not target or base.resolves_wikilink(target):
                    continue
                for doc in retired:
                    if doc.named_by_wikilink(target):
                        sources[doc.entry].add((rel, number))
            for m in _MARKDOWN_LINK_RE.finditer(line):
                target = _markdown_target(m.group(1))
                if not target.casefold().endswith(".md"):
                    continue
                if not _SCHEME_RE.match(target) and base.resolves_file(note, target):
                    continue
                resolved = _canonical(base, note, target)
                for doc in retired:
                    if doc.named_by_markdown_link(target, resolved):
                        sources[doc.entry].add((rel, number))
    linked = [doc for doc in retired if sources[doc.entry]]
    if not linked:
        return []
    try:
        homes = retired_docs.homes_by_document(repo)
    except retired_docs.TableUnreadable as exc:
        raise CouldNotLook(
            f"{len(linked)} retired engine document(s) are linked from notes, but this clone "
            f"lacks the record of where their content went: {exc}. The record is the table "
            f"under `## {retired_docs.TABLE_HEADING}` in {retired_docs.TABLE_FILE_REL}; an "
            "update that lands it restores the scan") from None
    events = []
    for doc in linked:
        found = sorted(sources[doc.entry])
        if found:
            events.append({"class": CLASS, "doc": doc.entry,
                           "new_homes": list(homes.get(doc.entry, [])),
                           "sources": [f"{path}:{line}" for path, line in found]})
    return events


def main(argv: list[str] | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, required=True, help="the base (`zettelkasten/`)")
    parser.add_argument("--repo", type=Path, default=None,
                        help="the clone whose manifest lists the retired paths "
                             "(default: the base's parent)")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    repo = (args.repo or root.parent).resolve()
    if not root.is_dir():
        print(f"lint_retired_doc_links: could not run — the base {root} does not exist",
              file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    try:
        events = scan(root, repo)
    except CouldNotLook as exc:
        print(f"lint_retired_doc_links: could not run — {exc}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    for event in events:
        sys.stdout.write(json.dumps(event, ensure_ascii=False) + "\n")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
