#!/usr/bin/env python3
"""Where each retired engine document went — the one reader of that record.

Failure it prevents. When an engine document retires (`.engine-manifest.yml →
retired:`), four readers need to know where its content lives now: lint, which
reports an owner's note still linking it; the post-update check, which reports
an engine file a user kept local that still names it; retirement, which removes
the document only where its home stands; and the composition check, which proves
every retired document has its home recorded. Each one parsing the record on its
own is four readings of one table, and the first format change leaves three of them answering from a shape that no longer exists.

The record is the table under `## Retired engine documents` in `dev/map.md`:
columns `retired path` and `home(s)`. The retired path is the manifest entry as
written (a code span or plain text); each home is a code span, `<path>` or
`<path> → <heading>`, and a document whose content went nowhere carries a cell
that reads `none — <reason>` with no code span. The manifest's `retired:`
stays a plain path list, because old updaters read it.

A record that cannot be read — the file absent or undecodable, the section
missing, or a section whose table lacks those two columns — raises
`TableUnreadable` naming what is missing. It is never an empty table: "this
document has no row" and "this clone could not say" are two answers, and a
reader that gets the first when the truth is the second tells the owner the
engine recorded no home when it recorded one the clone does not hold.

Dependency-free: lint runs this from the base, where nothing but a stock
python is guaranteed.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

from lib.manifest import read_section_lite
from lib.ownership import BASE_PREFIX

MANIFEST_REL = ".engine-manifest.yml"
TABLE_FILE_REL = "dev/map.md"
TABLE_HEADING = "Retired engine documents"
RETIRED_COLUMN = "retired path"
HOMES_COLUMN = "home(s)"
HEADING_SEPARATOR = " → "
NO_HOME_PREFIX = "none —"

# Where an engine document lives, as the composition row reads it: the user
# docs, the author canon and the contract-docs directory (any depth), and the
# base's knowledge-base doctrine files directly in `5_meta/`; and a runtime's
# entry file directly in `.claude/`. A retired note
# template or quick-reference page is not an engine document.
DOCUMENT_PREFIXES = ("docs/", "dev/", BASE_PREFIX + "_system/docs/")
DOCUMENT_FLAT_DIRS = (BASE_PREFIX + "5_meta/", ".claude/")

_CODE_SPAN_RE = re.compile(r"`([^`]+)`")
_HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")


class TableUnreadable(Exception):
    """The record of retired documents cannot be read; the message says why."""


class Row(NamedTuple):
    retired: str        # the retired path, backticks removed
    cell: str           # the home(s) cell as written
    homes: list[str]    # its code spans, in cell order
    line: int           # 1-based line of the row in the table file


def retired_documents(manifest_path: Path) -> list[str]:
    """Every `retired:` entry that is a Markdown file, in manifest order."""
    if not manifest_path.is_file():
        return []
    out: list[str] = []
    for entry in read_section_lite(manifest_path, "retired"):
        if entry.endswith(".md") and entry not in out:
            out.append(entry)
    return out


def is_engine_document(entry: str) -> bool:
    """Is this retired path an engine document — one that needs a home row?"""
    if not entry.endswith(".md"):
        return False
    if entry.startswith(DOCUMENT_PREFIXES):
        return True
    return entry.rpartition("/")[0] + "/" in DOCUMENT_FLAT_DIRS


def base_relative(entry: str) -> str | None:
    """The retired path as a session in the base spells it, or None outside the base."""
    return entry[len(BASE_PREFIX):] if entry.startswith(BASE_PREFIX) else None


def split_home(home: str) -> tuple[str, list[str]]:
    """`<path>` or `<path> → <heading>[ → <heading>]` → (path, headings)."""
    parts = [part.strip() for part in home.split(HEADING_SEPARATOR)]
    return parts[0], [part for part in parts[1:] if part]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def read_table(text: str) -> list[Row] | None:
    """The rows of the table under the section, or None when the section is absent.

    Raises `TableUnreadable` when the section holds no table with the
    `retired path` and `home(s)` columns."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines)
                  if line.strip() == f"## {TABLE_HEADING}"), None)
    if start is None:
        return None
    rows: list[Row] = []
    columns: dict[str, int] | None = None
    fence = False
    for index in range(start + 1, len(lines)):
        line = lines[index]
        if line.strip().startswith("```"):
            fence = not fence
        if fence:
            continue
        if line.startswith("## "):
            break
        if not line.lstrip().startswith("|"):
            if columns is not None and rows:
                break
            continue
        cells = _cells(line)
        if columns is None:
            names = [cell.strip("`*").strip().casefold() for cell in cells]
            if RETIRED_COLUMN in names and HOMES_COLUMN in names:
                columns = {RETIRED_COLUMN: names.index(RETIRED_COLUMN),
                           HOMES_COLUMN: names.index(HOMES_COLUMN)}
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        width = max(columns.values()) + 1
        cells += [""] * (width - len(cells))
        retired = cells[columns[RETIRED_COLUMN]].strip().strip("`").strip()
        cell = cells[columns[HOMES_COLUMN]].strip()
        if retired:
            rows.append(Row(retired, cell, _CODE_SPAN_RE.findall(cell), index + 1))
    if columns is None:
        raise TableUnreadable(f"{TABLE_FILE_REL} → {TABLE_HEADING} holds no table with the "
                              f"`{RETIRED_COLUMN}` and `{HOMES_COLUMN}` columns")
    return rows


def _rows(repo: Path) -> list[Row]:
    path = repo / TABLE_FILE_REL
    if not path.is_file():
        raise TableUnreadable(f"{TABLE_FILE_REL} does not exist in this clone")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise TableUnreadable(f"{TABLE_FILE_REL} cannot be read: {exc}") from None
    rows = read_table(text)
    if rows is None:
        raise TableUnreadable(f"{TABLE_FILE_REL} has no `## {TABLE_HEADING}` section")
    return rows


def row_of(repo: Path, entry: str) -> Row | None:
    """The clone's row of one retired document, None without one. A table that cannot be
    read raises `TableUnreadable`."""
    return next((row for row in _rows(repo) if row.retired == entry), None)


def homes_by_document(repo: Path) -> dict[str, list[str]]:
    """Retired path → its homes as written, from the clone's table. A document
    with no row is absent from the result; a table that cannot be read raises
    `TableUnreadable`."""
    out: dict[str, list[str]] = {}
    for row in _rows(repo):
        out.setdefault(row.retired, row.homes)
    return out


def headings(text: str) -> set[str]:
    """The text of every Markdown heading outside fenced code."""
    out: set[str] = set()
    fence = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if fence:
            continue
        m = _HEADING_RE.match(line)
        if m:
            out.add(m.group(1).strip())
    return out
