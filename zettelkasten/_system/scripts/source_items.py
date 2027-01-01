"""What lies in `_sources/`: the items of the registered sources and their names.

An item is one delivery — a folder a recording, or a file — and its key is
`(source type, name)`. The name is the portable one, so an item in the inbox and
the same item moved to `processed/` have one key, and it is compared without case
(`Name`): two disks may keep one name in two cases. Which file of a folder is read
follows from the source's `Layout` in `_system/registries/SOURCES.md`.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

from _common import normalize_portable_name, read_source_registry, registry_tables, table_cells
from repair_split_names import FOLDER_LAYOUTS, find_candidates

PROCESSED_REL = "_system/state/PROCESSED.md"
CITING_FOLDERS = ("_records", "1_projects", "2_areas", "3_resources", "4_archive", "5_meta", "6_posts")

_SOURCE_PATH = re.compile(
    r"_sources/(inbox|processed)/([^/\n|]+)/([^/\n|]+?)(?:\.md\b|/|[\"'`]?[ \t]*(?:\||$))", re.M)


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


class Name(str):
    """An item's name: written as it is, equal to itself in any case."""

    def __eq__(self, other):
        return isinstance(other, str) and self.casefold() == other.casefold()

    def __ne__(self, other):
        return not self == other

    def __hash__(self):
        return hash(self.casefold())


def key(kind: str, name: str) -> tuple:
    """The key of an item. A key kept as text — in a ledger — is read back through it."""
    return kind, Name(name)


def name_of(raw: str) -> str:
    """A source's name as the base keeps it: names no other system can hold are
    renamed before a file is moved, so both spellings have to be one source."""
    plain = unicodedata.normalize("NFC", raw).strip()
    return normalize_portable_name(plain) or plain


def places(text: str) -> set:
    """(area, key) of every source path a text names, whichever way its slashes lean."""
    return {(area, key(kind, name_of(name))) for area, kind, name in _SOURCE_PATH.findall(text.replace("\\", "/"))}


def keys(text: str) -> set:
    return {each for _, each in places(text)}


def listed(text: str) -> set:
    """The sources a text of PROCESSED.md has rows for. Its first column names them; a
    source named in another column — the original of a repeat — has no row by that."""
    rows = (table_cells(line) for line in text.splitlines() if line.lstrip().startswith("|"))
    return set().union(*(keys(row[0]) for row in rows if row), set())


def _spelled(parts) -> tuple:
    return tuple(name_of(part) for part in parts)


def asked(path: str, lie: dict):
    """The place, of `(area, key) -> file to read`, a path names: that very file, or the
    folder of its recording. None when it names neither."""
    head, mark, tail = path.replace("\\", "/").rpartition("_sources/")
    wanted = _spelled(part for part in tail.split("/") if part not in ("", "."))
    for place, file in lie.items():
        area, (kind, name) = place
        at = file.as_posix().rpartition("_sources/")[2].split("/")
        if len(at) == 3:                # a file a recording
            same = (at, [area, kind, name])
        else:
            same = (at, at[:-1], [area, kind, name, at[-1]], [area, kind, name])
        if mark and wanted in {_spelled(each) for each in same}:
            return place
    return None


def source_types(base: Path) -> dict:
    """The registry's rows a run reads: id -> layout, skipped folders, family."""
    registry = base / "_system/registries/SOURCES.md"
    rows = read_source_registry(registry)
    lines = read(registry).splitlines()
    out = {}
    for table in registry_tables(lines):
        if not re.match(r"#+\s+(Active|Reserved)\b", table.heading or "") or not table.headers:
            continue
        for index in table.row_indexes:
            row = dict(zip(table.headers, table_cells(lines[index])))
            name = row.get("ID", "").strip("`")
            if name in rows:
                out[name] = {**rows[name], "family": row.get("Family", "") or "transcript"}
    return out


def _is_source_file(path: Path) -> bool:
    return path.suffix == ".md" and path.name != "README.md" \
        and not path.name.endswith(".template.md") and path.is_file()


def _picked(folder: Path, layout: str) -> Path | None:
    """The one file of an item folder its layout reads; None when it cannot be told."""
    marks = ("transcript_with_summary.md", "transcript.md") if layout == "dir-with-summary" \
        else ("transcript.md",)
    for mark in marks:
        if (folder / mark).is_file():
            return folder / mark
    found = [path for path in folder.iterdir() if _is_source_file(path)]
    return found[0] if len(found) == 1 else None


def unclear(base: Path, types: dict) -> list:
    """(folder, names of its files) of the inbox folders with several files and none that
    says it is the transcript. No run takes one of them: which to read is the owner's to say."""
    out = []
    for kind, row in types.items():
        home = base / "_sources/inbox" / kind
        if row["layout"] not in FOLDER_LAYOUTS or not home.is_dir():
            continue
        for path in sorted(home.iterdir()):
            if path.is_dir() and not path.name.startswith(".") and path.name not in row["skip"] \
                    and _picked(path, row["layout"]) is None:
                files = sorted(each.name for each in path.iterdir() if _is_source_file(each))
                if files:
                    out.append((path, files))
    return out


def lying(base: Path, area: str, types: dict) -> dict:
    """key -> the file to read, for every item under `_sources/<area>/`. Of two names
    that differ in case alone the first is told; the other is there the next time."""
    root = base / "_sources" / area
    out = {}
    for kind, row in types.items():
        home = root / kind
        if not home.is_dir():
            continue
        for path in sorted(home.iterdir()):
            if path.name.startswith(".") or path.name in row["skip"]:
                continue
            if row["layout"] not in FOLDER_LAYOUTS:
                if _is_source_file(path):
                    out.setdefault(key(kind, name_of(path.stem)), path)
            elif path.is_dir():
                picked = _picked(path, row["layout"])
                if picked:
                    out.setdefault(key(kind, name_of(path.name)), picked)
    if area == "inbox":
        # A title with a slash arrives as two folders and is joined before it is moved.
        for entry in find_candidates(root):
            if entry["verdict"] == "join" and entry["source"] in types:
                picked = _picked(root / entry["parent"] / entry["child"], types[entry["source"]]["layout"])
                if picked:
                    out.setdefault(key(entry["source"], name_of(entry["target"].split("/", 1)[1])), picked)
    return out


def notes(base: Path, folders):
    for folder in folders:
        for here, inner, files in os.walk(str(base / folder)):
            inner.sort()
            for name in sorted(files):
                if name.endswith(".md"):
                    yield Path(here) / name


def cited(base: Path, wanted: set) -> set:
    """Those of `wanted` some note names."""
    found: set = set()
    for path in notes(base, CITING_FOLDERS) if wanted else ():
        text = read(path)
        if "_sources/" in text:
            found |= keys(text) & wanted
    return found


def accounted(base: Path, wanted: set) -> set:
    """Those of `wanted` a finished run answers for: a row of PROCESSED.md, or a note
    that names the source."""
    rows = listed(read(base / PROCESSED_REL)) & wanted
    return rows | cited(base, wanted - rows)
