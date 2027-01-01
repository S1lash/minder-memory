#!/usr/bin/env python3
"""Canon check — the engine's text keeps the canon's vocabulary, its pointers
resolve, the Codex instruction chain fits its budget, and the author canon in
`dev/` stays whole: every part kind has its recipe, closure and router rows,
every rule is reviewed, every hot fact points home.

Failures this prevents, none of which any other gate can see:

  * **A banned word creeps back.** `dev/glossary.md` fixes what each thing in
    this engine is called and which words must not stand in for it. Prose is
    written by many hands and models over months; without a detector the old
    word returns one sentence at a time, and a reader cannot tell which of two
    names is current. A word that is also a registered vocabulary value (an
    audience tag) is the hard case: owner data stores it, so it must stay
    exactly where a parser reads it as that value — and nowhere else.
  * **A pointer into a contract document dies.** `ENGINE_DOCTRINE.md §3.8`,
    `write-territory.md → Files`: a reader follows these to the rule
    they cite. When the heading is renumbered or renamed the pointer still reads
    as authoritative and leads nowhere — or, worse, to a different section that
    happens to carry the old number.
  * **The Codex instruction chain silently truncates.** Codex concatenates
    `AGENTS.override.md` (else `AGENTS.md`) from the repository root down to the
    working directory and stops reading at 32 KiB. A contract that grows past it
    loses its tail for that runtime with no error anywhere.
  * **The author canon decays one edit at a time.** A pointer into `dev/` dies
    when a heading moves; a new kind of shipped file arrives with no recipe or
    closure row; a rule section is added that no review check asks; two files
    claim one question; an unattended run gains a way to write the canon. Each
    is invisible until a session follows the stale text.

Rules (the `RULES` table below; rows marked pending are listed, never run):

`glossary` — for every banned synonym of a glossary row: a whole-word,
case-insensitive match in the corpus is a finding unless it lies in one of three
places, and only these:
  1. an immutable-history span the glossary header declares
     (`glossary.exempt_history`: `docs/CHANGELOG.md` entries of releases up to a
     named version — from a `## X.Y.Z` heading to the next `## ` heading);
  2. a table row of the glossary's own Terms table (the cells define the word);
  3. a parsed site of a kind that ANOTHER row declares for its term, where the
     hit equals that term exactly (case-sensitive) and the parsed value is that
     term. Sites are structural — recognised by parsing, never by syntax alone,
     so prose, comments and docstrings stay banned even inside backticks:
       audience-field           a value of the key `audience_tags` — YAML
                                (frontmatter, `.yml`/`.yaml`, fenced `yaml`
                                blocks) and JSON (files, fenced `json` blocks):
                                a flow or block list of identifiers; Python: a
                                dict entry keyed "audience_tags" (AST); Markdown
                                text: an `audience_tags=[…]` / `audience_tags:
                                […]` assignment of identifiers; and the `Tag`
                                column of a table whose nearest preceding
                                non-blank line names `audience_tags`
       audience-registry        inside the AUDIENCES registry (template and live
                                file): the key cells of the canonical-tag table,
                                and code spans whose words are all canonical
                                tags — alone, bracketed, or joined by set
                                operators
       audience-vocabulary-code the elements of the collection literal assigned
                                to `AUDIENCE_CANONICAL` in `_common.py` (AST)
       audience-parser-test     in a module named `test_*.py`, a string constant
                                in a list / tuple / set literal whose every
                                string element is a canonical tag (AST)
  A banned synonym equal to its own row's term is a finding on the glossary.
  Corpus: every shipped file (`lib.manifest.shipped_files`, the one definition
  of what ships: the tree's listing — what git lists, tracked or untracked and
  not ignored, or every file in a tree without git — classified engine or
  template, minus build artifacts) plus every listed file under `dev/` that is
  not a build artifact. A file with a NUL byte in its first 8 KiB is binary and
  skipped.

`contract-anchors` — contract documents are every `.md` under
`<base>/_system/docs/`, plus `<base>/5_meta/PROCESSING_PRINCIPLES.md`,
`<base>/5_meta/CONCEPT.md` and `<base>/0_constitution/CONSTITUTION.md`. An
anchor is a contract document's name (file name with or without `.md`,
optionally in backticks; a `README.md` only with its parent directory; the
alias `doctrine` for `ENGINE_DOCTRINE.md`) followed directly by `§n(.n)*`,
`→ Heading` or `«Heading»`. `§n.m` resolves to a heading whose number is
exactly `n.m` (`§4.1` is not `4.10` or `4.1.5`); a heading text resolves by a
case-insensitive match of the whole heading (with or without its section
number), each segment of a `A → B` chain naming a heading; a delimited text
(`«…»`, a code span, `"…"`) may wrap onto the next lines of its paragraph, an
undelimited one runs to the end of its line and may continue past a word
boundary. Headings inside fenced code do not count. A Python module under a
`tests/` directory is read for its comments and docstrings only — its string
literals are fixtures; every other module is read whole, since a string literal
there can be a pointer a user follows (an error message naming a section). An
anchor on a line that
places it `in the <name> repo(sitory)` points outside this repository and is
dead. A Markdown link `[t](<path>#<fragment>)` whose path, resolved against
the linking file, is a contract document resolves when the fragment is the
GitHub slug of one of its headings outside fences (lowercase; every character
other than a letter, digit, space, `-` or `_` dropped; each space a `-`; a
repeated slug suffixed `-1`, `-2`, … in document order). An anchor of any form
naming a contract document the manifest lists under `retired:` is dead and
reported `retired: <path>`; so is a path-qualified pointer (`<path> →`, `§`,
`«` in one span of text) into `dev/` or the contract-docs directory whose file
does not exist — outside test modules, whose prose names fixture files. A code
span `AGENTS.md → <heading>` in a shipped file, a `dev/` file or a document
under `maintainer/` must name a heading the entry holds, read whole (a heading may itself hold `→`) or as a chain. Known
blind spot: a bare `§3.6` whose document is named only in the previous sentence
is not seen.

`dev-references` — every code span in `dev/` naming a root-relative path, a
`path → Heading` pointer, a `path §n` pointer or a `python3 scripts/…` /
`bash scripts/…` command resolves (for a command, only the script must exist;
a span holding a `<…>` placeholder is a pattern; a glob must match a file). A
path the manifest classes `exclude:` outside the base exists only in the source
repository: it stands only in maintainer-role text — a file whose preamble, or a
`##` section whose first body line, is `Applies in the maintainer role.` — or on
a `Design record (maintainer-only):` line of `dev/decisions.md`; there it is
checked in a tree that holds the maintainer layer
(`lib.manifest.holds_maintainer_layer`) and printed `n/a — maintainer-only
reference` in one that does not — a user's clone or a contributor's fork, which
hold the same files. The body of a superseded decision stays as written, so what it
names may be gone. In a released tree a strip-seed template source is looked
for under its released name.

`owns-not-here` — every `dev/` file has one `Owns:` line and at least one
`Not here →` line; each `<question>: `<path>`` entry is claimed by an `Owns:`
phrase of its target (a `dev/` file, or an external file carrying an `Owns:`
line; an external target without one is printed `unclaimed external target`);
no phrase is owned twice; a maintainer-role marker follows the file's `Owns:`
and `Not here →` lines.

`kind-coverage` — `dev/map.md → Part kinds` (`kind | globs | home | consumers |
doc`): every shipped file falls under exactly one kind (a released seed by its
`template:` source name); every kind matches a shipped file and has a recipe
heading in `dev/extending.md`, a row under `dev/closure.md → What moves, per
part kind` and a router row in `dev/README.md`.

`review-bijection` — every check of `dev/review.md → Checks` asks one live
`dev/<file> → <heading>`; every `##` section of a rule file is asked or says
`review: none — <reason>`. A `dev/` file is a rule file unless its preamble —
before its first `##` heading — declares `review: none — <reason>`, the file
form of the section line; a declaration without a reason is red.

`hot-facts` — each bullet of `AGENTS.md`'s Authorship and Hard rules sections
ends with a resolving `→ dev/<file>.md` or `→ <base>/_system/docs/<file>.md`
(either optionally `→ <heading>`), or `→ section N`; any other non-blank line
there is red, except a label ending in `:` that introduces the bullets after it;
the maintainer-only paths of section 1 exist in a tree that holds the maintainer
layer.

`decisions` — every `### ADR-NNN:` entry of `dev/decisions.md` is unique and
carries `**Status:** live`, `superseded by ADR-NNN` or `refines ADR-NNN` with
NNN an entry; a log in which no entry parses is red; no operational `dev/` file
(all but decisions.md and README.md) cites a decision number.

`write-zones` — no `dev/` path is the owner's to `lib.ownership.in_owner_space`,
staged as owner data by the tick classifier (`scheduler/_classify_paths.py`), or
accepted by the roles write allowlist (`roles_config`), each asked through its
own function.

`one-entry` — `AGENTS.md` is the entry of every agent. The path of a machine's
own copy (`install/ancestors.py`) is under no `engine:` or `template:` entry, and
no shipped or `dev/` file names it, spelled from the repository's root; the same
path in a runtime's home is another file. Not read: `OTHER_ENTRY_NAMED_IN`, test
modules, and the two records of its retirement.

`codex-chain` — for every directory holding a tracked file, the bytes of
(`AGENTS.override.md` if present, else `AGENTS.md`) summed from the root down to
it; the maximum must stay within 32 768 bytes. In a tree without git every file
counts as tracked. `--local` also prints the maximum including untracked
`AGENTS.override.md` files on disk — machine state, not the tree, so it never
changes the exit code.

Usage:
  python3 scripts/check_canon.py [--root PATH] [--rule ID[,ID]] [--report] [--local]
  python3 scripts/check_canon.py [--root PATH] --resolve FILE

  `--resolve FILE` reads any Markdown file and prints `<FILE>:<line>` for every
  code-span pointer (`path`, `path → Heading`, `path §n`, root-relative) that does
  not resolve in the tree; exit 0 all resolve, 1 one does not, 2 FILE unreadable.

  With no `--rule`, every active rule runs and every pending row is printed on
  its own line as `<id>  pending (PR n)`. A finding prints as `<path>:<line>:
  <what>`, the path relative to the root with POSIX separators. `--report`
  (glossary) adds one line per exemption kind, every kind always present —
  `exempt <kind>: <n>` — and `non-exempt: <n>`; counts are hits, not lines.

Exit codes (the result protocol every gate speaks):
  0  green
  1  red — at least one rule found a violation (wins over could-not-run)
  2  could not run — the reason on stderr (unknown rule id, no manifest, no
     glossary or an unreadable one, no AUDIENCES registry when a row declares
     audience sites)
"""

from __future__ import annotations

import argparse
import ast
import os
import posixpath
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ENGINE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_ROOT / "scripts"))

from install.ancestors import COPY_REL  # noqa: E402
from lib import retired_docs  # noqa: E402
from lib.manifest import (CLASS_SECTIONS, LIST_SECTIONS, MAINTAINER_LAYER_REL,  # noqa: E402
                          classify, holds_maintainer_layer, is_authoring_tree,
                          is_build_artifact, read_section_lite, scan_targets, shipped_files,
                          strip_template_suffix)
from lib.ownership import BASE_PREFIX, base_dir_name  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402
from lib.tree import TreeError, listed_files, tree_files  # noqa: E402
from lib.version_floor import parse as parse_version  # noqa: E402

EXIT_GREEN = 0
EXIT_RED = 1
EXIT_COULD_NOT_RUN = 2

MANIFEST_REL = ".engine-manifest.yml"
GLOSSARY_REL = "dev/glossary.md"
DEV_DIR = "dev"
BINARY_SNIFF_BYTES = 8192

CODEX_CHAIN_LIMIT = 32 * 1024
AGENTS_FILE = "AGENTS.md"
AGENTS_OVERRIDE_FILE = "AGENTS.override.md"

SITE_AUDIENCE_FIELD = "audience-field"
SITE_AUDIENCE_REGISTRY = "audience-registry"
SITE_AUDIENCE_VOCABULARY_CODE = "audience-vocabulary-code"
SITE_AUDIENCE_PARSER_TEST = "audience-parser-test"
SITE_KINDS = (
    SITE_AUDIENCE_FIELD,
    SITE_AUDIENCE_REGISTRY,
    SITE_AUDIENCE_VOCABULARY_CODE,
    SITE_AUDIENCE_PARSER_TEST,
)
# Site kinds that need the canonical tag set read from the AUDIENCES registry.
SITE_KINDS_NEEDING_REGISTRY = (SITE_AUDIENCE_REGISTRY, SITE_AUDIENCE_PARSER_TEST)
EXEMPT_HISTORY = "history"
EXEMPT_GLOSSARY = "glossary"
REPORT_KINDS = (EXEMPT_HISTORY, EXEMPT_GLOSSARY) + SITE_KINDS

AUDIENCE_KEY = "audience_tags"
AUDIENCE_CANONICAL_NAME = "AUDIENCE_CANONICAL"
AUDIENCE_CANONICAL_MODULE = "_common.py"
AUDIENCE_REGISTRY_NAMES = ("AUDIENCES.template.md", "AUDIENCES.md")
REGISTRIES_REL_TO_BASE = "_system/registries"
TEST_MODULE_RE = re.compile(r"\Atest_.*\.py\Z")

CONTRACT_DOCS_DIR_REL_TO_BASE = "_system/docs"
CONTRACT_DOCS_NAMED_REL_TO_BASE = (
    "5_meta/PROCESSING_PRINCIPLES.md",
    "5_meta/CONCEPT.md",
    "0_constitution/CONSTITUTION.md",
)
CONTRACT_DOC_ALIASES = {"doctrine": "ENGINE_DOCTRINE.md"}
OTHER_REPOSITORY_RE = re.compile(r"\bin the [\w.-]+ repo(?:sitory)?\b", re.IGNORECASE)


class CouldNotRun(Exception):
    """The rule cannot reach a verdict; the message says why."""


# --------------------------------------------------------------------------
# the rule table
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Outcome:
    status: str                      # green / red / could_not_run
    reason: str = ""
    findings: Tuple[str, ...] = ()   # `path:line: what`, one per non-exempt finding
    notes: Tuple[str, ...] = ()      # prints that never change the verdict


@dataclass(frozen=True)
class Options:
    root: Path
    report: bool
    local: bool


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    status: str                      # active / pending
    pr: int
    run: Optional[Callable[[Options], Outcome]] = None


# --------------------------------------------------------------------------
# shared: text, files, the corpus
# --------------------------------------------------------------------------

def _tree_files(root: Path) -> List[str]:
    """`lib.tree.tree_files`, with a tree that cannot be listed as could-not-run."""
    try:
        return tree_files(root)
    except TreeError as exc:
        raise CouldNotRun(str(exc)) from exc


def _listed(root: Path) -> Set[str]:
    """The tree's files as `lib.tree.listed_files` lists them — the listing the
    shipped set is built on — with an unreadable tree as could-not-run, never
    silently skipped."""
    try:
        return set(listed_files(root).paths)
    except TreeError as exc:
        raise CouldNotRun(str(exc)) from exc


def _read_text(path: Path) -> Optional[str]:
    """UTF-8 text of a file, or None for a binary one."""
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise CouldNotRun(f"cannot read {path}: {exc}") from exc
    if b"\0" in data[:BINARY_SNIFF_BYTES]:
        return None
    return data.decode("utf-8", "replace")


def _lines(text: str) -> List[str]:
    """Lines as `grep -n` numbers them; a trailing CR is dropped."""
    out = text.split("\n")
    if out and out[-1] == "":
        out.pop()
    return [line[:-1] if line.endswith("\r") else line for line in out]


def _manifest_sections(root: Path) -> Dict[str, List[str]]:
    path = root / MANIFEST_REL
    if not path.is_file():
        raise CouldNotRun(f"{MANIFEST_REL} is missing under {root}")
    try:
        return {section: read_section_lite(path, section) for section in CLASS_SECTIONS}
    except (OSError, UnicodeDecodeError) as exc:
        raise CouldNotRun(f"{MANIFEST_REL} cannot be read: {exc}") from exc


def corpus(root: Path) -> List[str]:
    """Every shipped file (`lib.manifest.scan_targets`) plus every listed file
    under `dev/` that is not a build artifact, root-relative, sorted."""
    sections = _manifest_sections(root)
    try:
        shipped = scan_targets(root, sections, suffixes=None)
    except ValueError as exc:   # ManifestTieError
        raise CouldNotRun(f"{MANIFEST_REL}: {exc}") from exc
    except TreeError as exc:
        raise CouldNotRun(str(exc)) from exc
    rels = {p.relative_to(root).as_posix() for p in shipped}
    rels |= {rel for rel in _listed(root) if rel.startswith(DEV_DIR + "/")
             and not is_build_artifact(rel) and (root / rel).is_file()}
    return sorted(rels)


def _logical_name(rel: str) -> str:
    """The file name with its `.template` marker removed: `X.template.md` and
    `x.yaml.template` are read as `X.md` and `x.yaml`."""
    name = rel.rsplit("/", 1)[-1]
    if name.endswith(".template"):
        name = name[: -len(".template")]
    return name.replace(".template.", ".")


def _suffix(rel: str) -> str:
    name = _logical_name(rel)
    return name[name.rfind("."):].lower() if "." in name[1:] else ""


# --------------------------------------------------------------------------
# Markdown structure: frontmatter, fences, tables, code spans
# --------------------------------------------------------------------------

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([^\s`]*)")


@dataclass
class MarkdownLayout:
    frontmatter: Optional[Tuple[int, int]] = None   # 0-based inclusive content lines
    fences: List[Tuple[int, int, str]] = field(default_factory=list)  # content lines, info
    in_fence: Set[int] = field(default_factory=set)  # 0-based, fence lines and content


def markdown_layout(lines: Sequence[str]) -> MarkdownLayout:
    layout = MarkdownLayout()
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                layout.frontmatter = (1, i - 1)
                start = i + 1
                break
    i = start
    while i < len(lines):
        m = FENCE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        marker, info = m.group(1), m.group(2).lower()
        j = i + 1
        while j < len(lines):
            close = lines[j].strip()
            if close.startswith(marker[0] * len(marker)) and set(close) <= {marker[0]}:
                break
            j += 1
        layout.fences.append((i + 1, j - 1, info))
        layout.in_fence.update(range(i, min(j, len(lines) - 1) + 1))
        i = j + 1
    return layout


@dataclass(frozen=True)
class Cell:
    text: str
    start: int   # column of the cell's first character (after the `|`)
    end: int


def table_cells(line: str) -> List[Cell]:
    """Split a Markdown table row into cells with their columns. A `|` inside a
    code span or escaped as `\\|` does not split."""
    cells: List[Cell] = []
    first = line.find("|")
    if first < 0:
        return cells
    start = first + 1
    in_code = False
    i = start
    while i < len(line):
        ch = line[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        elif ch == "|" and not in_code:
            cells.append(Cell(line[start:i], start, i))
            start = i + 1
        i += 1
    if line[start:].strip():
        cells.append(Cell(line[start:], start, len(line)))
    return cells


TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{2,}")


@dataclass
class Table:
    header_line: int          # 0-based
    header: List[Cell]
    rows: List[Tuple[int, List[Cell]]]   # (0-based line, cells)


def markdown_tables(lines: Sequence[str], skip: Set[int]) -> List[Table]:
    tables: List[Table] = []
    i = 0
    while i < len(lines):
        if (i in skip or not lines[i].lstrip().startswith("|") or i + 1 >= len(lines)
                or not TABLE_SEPARATOR_RE.match(lines[i + 1])
                or not lines[i + 1].lstrip().startswith("|")):
            i += 1
            continue
        table = Table(i, table_cells(lines[i]), [])
        j = i + 2
        while j < len(lines) and j not in skip and lines[j].lstrip().startswith("|"):
            table.rows.append((j, table_cells(lines[j])))
            j += 1
        tables.append(table)
        i = j
    return tables


def _bare(text: str) -> str:
    """A cell's text without surrounding whitespace, emphasis or backticks."""
    return text.strip().strip("*").strip().strip("`").strip()


CODE_SPAN_RE = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")


# --------------------------------------------------------------------------
# glossary — the glossary file
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class HistorySpan:
    path: str
    through: Tuple[int, int, int]
    through_text: str


@dataclass(frozen=True)
class TermRow:
    line: int                        # 1-based
    term: str
    banned: Tuple[str, ...]
    sites: Tuple[str, ...]


@dataclass
class Glossary:
    history: List[HistorySpan]
    rows: List[TermRow]
    table_lines: Set[int]            # 1-based lines of the Terms table
    defects: List[str]               # findings on the glossary itself


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _frontmatter_history(lines: Sequence[str], layout: MarkdownLayout) -> List[HistorySpan]:
    """`glossary.exempt_history` — a list of `{path, release_entries_through}`."""
    if layout.frontmatter is None:
        raise CouldNotRun(f"{GLOSSARY_REL} has no frontmatter header")
    first, last = layout.frontmatter
    entries: List[Dict[str, str]] = []
    key_indent: Optional[int] = None
    current: Optional[Dict[str, str]] = None
    for raw in lines[first:last + 1]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if key_indent is None:
            if stripped == "exempt_history:":
                key_indent = indent
            continue
        if indent <= key_indent:
            break
        if stripped.startswith("- "):
            current = {}
            entries.append(current)
            stripped = stripped[2:].strip()
        if current is None:
            raise CouldNotRun(f"{GLOSSARY_REL}: exempt_history is not a list of entries")
        key, sep, value = stripped.partition(":")
        if not sep:
            raise CouldNotRun(f"{GLOSSARY_REL}: exempt_history line is not `key: value`: {raw!r}")
        current[key.strip()] = _unquote(value)
    spans: List[HistorySpan] = []
    for entry in entries:
        path = entry.get("path")
        through = entry.get("release_entries_through")
        unknown = set(entry) - {"path", "release_entries_through"}
        if not path or not through or unknown:
            raise CouldNotRun(
                f"{GLOSSARY_REL}: an exempt_history entry needs exactly `path` and "
                f"`release_entries_through`, got {sorted(entry)}")
        try:
            spans.append(HistorySpan(path, parse_version(through), through))
        except ValueError as exc:
            raise CouldNotRun(f"{GLOSSARY_REL}: {through!r} is not a release version") from exc
    return spans


def _split_terms(cell: str) -> Tuple[str, ...]:
    text = cell.strip()
    if text in ("", "—", "-", "–"):
        return ()
    return tuple(word for word in (_bare(part) for part in text.split(",")) if word)


SITE_TOKEN_RE = re.compile(r"`([a-z]+(?:-[a-z]+)+)`")


def load_glossary(root: Path) -> Glossary:
    path = root / GLOSSARY_REL
    if not path.is_file():
        raise CouldNotRun(f"{GLOSSARY_REL} is missing — the glossary rule has nothing to "
                          f"read its terms from")
    text = _read_text(path)
    if text is None:
        raise CouldNotRun(f"{GLOSSARY_REL} is not a text file")
    lines = _lines(text)
    layout = markdown_layout(lines)
    history = _frontmatter_history(lines, layout)
    skip = set(layout.in_fence)
    if layout.frontmatter is not None:
        skip.update(range(0, layout.frontmatter[1] + 2))
    terms_table: Optional[Table] = None
    for table in markdown_tables(lines, skip):
        names = [_bare(cell.text).lower() for cell in table.header]
        if "term" in names and "banned synonyms" in names:
            terms_table = table
            break
    if terms_table is None:
        raise CouldNotRun(f"{GLOSSARY_REL} has no Terms table "
                          f"(a header with `Term` and `Banned synonyms`)")
    names = [_bare(cell.text).lower() for cell in terms_table.header]
    col_term = names.index("term")
    col_banned = names.index("banned synonyms")
    col_sites = names.index("exempt sites") if "exempt sites" in names else None
    rows: List[TermRow] = []
    defects: List[str] = []
    for index, cells in terms_table.rows:
        if len(cells) <= max(col_term, col_banned, col_sites or 0):
            raise CouldNotRun(f"{GLOSSARY_REL}:{index + 1}: a Terms row has too few cells")
        term = _bare(cells[col_term].text)
        banned = _split_terms(cells[col_banned].text)
        declared = tuple(SITE_TOKEN_RE.findall(cells[col_sites].text)) if col_sites is not None else ()
        for kind in declared:
            if kind not in SITE_KINDS:
                defects.append(f"{GLOSSARY_REL}:{index + 1}: declares site kind `{kind}`, "
                               f"which check_canon does not define — known: {', '.join(SITE_KINDS)}")
        for word in banned:
            if word.lower() == term.lower():
                defects.append(f"{GLOSSARY_REL}:{index + 1}: banned synonym `{word}` equals its "
                               f"own row's term — a term cannot ban itself")
        rows.append(TermRow(index + 1, term, banned,
                            tuple(kind for kind in declared if kind in SITE_KINDS)))
    table_lines = {terms_table.header_line + 1, terms_table.header_line + 2}
    table_lines.update(index + 1 for index, _ in terms_table.rows)
    return Glossary(history, rows, table_lines, defects)


# --------------------------------------------------------------------------
# glossary — parsed sites
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Site:
    start: Tuple[int, int]   # (0-based line, column)
    end: Tuple[int, int]     # exclusive
    kind: str
    value: str

    def holds(self, line: int, start: int, end: int) -> bool:
        return self.start <= (line, start) and (line, end) <= self.end


KEY_ASSIGNMENT_RE = re.compile(r"(?<![\w-])([\"']?)" + AUDIENCE_KEY + r"\1\s*[:=]\s*")
LIST_ITEM_RE = re.compile(r"\s*([\"']?)([A-Za-z0-9_][A-Za-z0-9_.-]*)\1\s*")
BLOCK_ITEM_RE = re.compile(r"^(\s*)-\s+([\"']?)([A-Za-z0-9_][A-Za-z0-9_.-]*)\2\s*(?:#.*)?$")


def _flow_list(lines: Sequence[str], line: int, col: int, last: int,
               multiline: bool) -> List[Site]:
    """Parse `[a, "b", …]` opening at (line, col); each item becomes a site. A
    list that does not parse as identifiers yields nothing."""
    sites: List[Site] = []
    i, j = line, col + 1
    expecting_item = True
    while True:
        text = lines[i]
        rest = text[j:]
        if not rest.strip():
            if not multiline or i >= last:
                return []
            i, j = i + 1, 0
            continue
        stripped = rest.lstrip()
        j += len(rest) - len(stripped)
        if stripped.startswith("]"):
            return sites
        if not expecting_item:
            if stripped.startswith(","):
                j += 1
                expecting_item = True
                continue
            return []
        m = LIST_ITEM_RE.match(text, j)
        if not m or not m.group(2):
            return []
        sites.append(Site((i, m.start(2)), (i, m.end(2)), SITE_AUDIENCE_FIELD, m.group(2)))
        j = m.end()
        expecting_item = False


def _assignment_sites(lines: Sequence[str], first: int, last: int, mode: str) -> List[Site]:
    """`audience_tags` values in a block of lines. Modes: `yaml` (flow and block
    lists), `json` (flow lists over lines), `text` (same-line flow lists)."""
    sites: List[Site] = []
    for i in range(first, last + 1):
        for m in KEY_ASSIGNMENT_RE.finditer(lines[i]):
            after = m.end()
            if after < len(lines[i]) and lines[i][after] == "[":
                sites.extend(_flow_list(lines, i, after, last, multiline=mode != "text"))
                continue
            if mode != "yaml" or m.group(0).rstrip().endswith("="):
                continue
            tail = lines[i][after:].strip()
            if tail and not tail.startswith("#"):
                continue
            key_indent = len(lines[i]) - len(lines[i].lstrip())
            k = i + 1
            while k <= last:
                if not lines[k].strip():
                    k += 1
                    continue
                item = BLOCK_ITEM_RE.match(lines[k])
                if not item or len(item.group(1)) < key_indent:
                    break
                sites.append(Site((k, item.start(3)), (k, item.end(3)),
                                  SITE_AUDIENCE_FIELD, item.group(3)))
                k += 1
    return sites


TABLE_LIST_CELL_RE = re.compile(
    r"\A\s*`?\s*\[?\s*[a-z0-9][a-z0-9-]*(?:\s*,\s*[a-z0-9][a-z0-9-]*)*\s*\]?\s*`?\s*\Z")
TAG_TOKEN_RE = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")


def _tag_column_sites(lines: Sequence[str], tables: Iterable[Table]) -> List[Site]:
    """The `Tag` column of a table introduced by an `audience_tags` label."""
    sites: List[Site] = []
    label_re = re.compile(r"(?<![\w-])" + AUDIENCE_KEY + r"(?![\w-])")
    for table in tables:
        label = next((lines[k] for k in range(table.header_line - 1, -1, -1)
                      if lines[k].strip()), "")
        if not label_re.search(label):
            continue
        names = [_bare(cell.text).lower() for cell in table.header]
        if "tag" not in names:
            continue
        col = names.index("tag")
        for index, cells in table.rows:
            if len(cells) <= col or not TABLE_LIST_CELL_RE.match(cells[col].text):
                continue
            cell = cells[col]
            for m in TAG_TOKEN_RE.finditer(lines[index], cell.start, cell.end):
                sites.append(Site((index, m.start()), (index, m.end()),
                                  SITE_AUDIENCE_FIELD, m.group(0)))
    return sites


REGISTRY_SPAN_SEPARATORS = set(" \t[],⊃⊂⊇⊆∪∩∖+|&")


def _canonical_table(tables: Sequence[Table]) -> Optional[Table]:
    for table in tables:
        if table.header and _bare(table.header[0].text).lower() == "tag":
            return table
    return None


def _registry_sites(lines: Sequence[str], tables: Sequence[Table], skip: Set[int],
                    canonical: Set[str]) -> List[Site]:
    """Key cells of the canonical-tag table and code spans of canonical tags."""
    sites: List[Site] = []
    table = _canonical_table(tables)
    if table is not None:
        for index, cells in table.rows:
            if not cells:
                continue
            cell = cells[0]
            m = TAG_TOKEN_RE.search(lines[index], cell.start, cell.end)
            if m and _bare(cell.text) == m.group(0):
                sites.append(Site((index, m.start()), (index, m.end()),
                                  SITE_AUDIENCE_REGISTRY, m.group(0)))
    for i, text in enumerate(lines):
        if i in skip:
            continue
        for span in CODE_SPAN_RE.finditer(text):
            body_start = span.start(2)
            body = span.group(2)
            words = list(TAG_TOKEN_RE.finditer(body))
            if not words or any(w.group(0) not in canonical for w in words):
                continue
            remainder = TAG_TOKEN_RE.sub("", body)
            if not set(remainder) <= REGISTRY_SPAN_SEPARATORS:
                continue
            for w in words:
                sites.append(Site((i, body_start + w.start()), (i, body_start + w.end()),
                                  SITE_AUDIENCE_REGISTRY, w.group(0)))
    return sites


def _python_sites(rel: str, text: str, lines: Sequence[str],
                  canonical: Optional[Set[str]]) -> List[Site]:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    name = rel.rsplit("/", 1)[-1]
    sites: List[Site] = []

    def site(node: ast.AST, kind: str) -> Site:
        def column(line: int, byte_col: int) -> int:
            raw = lines[line - 1].encode("utf-8") if 0 < line <= len(lines) else b""
            return len(raw[:byte_col].decode("utf-8", "replace"))
        start = (node.lineno - 1, column(node.lineno, node.col_offset))
        end = (node.end_lineno - 1, column(node.end_lineno, node.end_col_offset))
        return Site(start, end, kind, node.value)

    def strings(node: ast.AST) -> List[ast.Constant]:
        if isinstance(node, ast.Call) and node.args:
            node = node.args[0]
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return [e for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        return []

    claimed: Set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == AUDIENCE_KEY:
                    for element in strings(value):
                        sites.append(site(element, SITE_AUDIENCE_FIELD))
                        claimed.add(id(element))
        targets: List[ast.AST] = []
        if isinstance(node, ast.Assign):
            targets, value = list(node.targets), node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        if (name == AUDIENCE_CANONICAL_MODULE and targets
                and any(isinstance(t, ast.Name) and t.id == AUDIENCE_CANONICAL_NAME for t in targets)):
            for element in strings(value):
                if id(element) not in claimed:
                    sites.append(site(element, SITE_AUDIENCE_VOCABULARY_CODE))
                    claimed.add(id(element))
    if canonical is not None and TEST_MODULE_RE.match(name):
        for node in ast.walk(tree):
            if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
                continue
            elements = [e for e in node.elts
                        if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if elements and all(e.value in canonical for e in elements):
                for element in elements:
                    if id(element) not in claimed:
                        sites.append(site(element, SITE_AUDIENCE_PARSER_TEST))
                        claimed.add(id(element))
    return sites


def file_sites(rel: str, text: str, lines: Sequence[str], kinds: Set[str],
               canonical: Optional[Set[str]], registry_rels: Set[str]) -> List[Site]:
    """Every parsed audience-tag site of a file, in precedence order."""
    suffix = _suffix(rel)
    sites: List[Site] = []
    if suffix == ".py":
        sites = _python_sites(rel, text, lines, canonical)
    elif suffix in (".yml", ".yaml"):
        sites = _assignment_sites(lines, 0, len(lines) - 1, "yaml")
    elif suffix == ".json":
        sites = _assignment_sites(lines, 0, len(lines) - 1, "json")
    elif suffix == ".md":
        layout = markdown_layout(lines)
        structured: Set[int] = set()
        if layout.frontmatter is not None:
            first, last = layout.frontmatter
            sites += _assignment_sites(lines, first, last, "yaml")
            structured.update(range(first - 1, last + 2))
        for first, last, info in layout.fences:
            if info in ("yaml", "yml", "json") and first <= last:
                sites += _assignment_sites(lines, first, last, "json" if info == "json" else "yaml")
                structured.update(range(first, last + 1))
        for i in range(len(lines)):
            if i not in structured:
                sites += _assignment_sites(lines, i, i, "text")
        skip = set(layout.in_fence) | structured
        tables = markdown_tables(lines, skip)
        sites += _tag_column_sites(lines, tables)
        if rel in registry_rels and canonical is not None:
            sites += _registry_sites(lines, tables, skip, canonical)
    return [s for s in sites if s.kind in kinds]


# --------------------------------------------------------------------------
# glossary — history spans
# --------------------------------------------------------------------------

RELEASE_HEADING_RE = re.compile(r"^##\s+v?(\d+\.\d+(?:\.\d+)?)(?=\s|$)")


def history_lines(lines: Sequence[str], through: Tuple[int, int, int]) -> Set[int]:
    """1-based lines of release entries up to `through`: a `## X.Y.Z` heading to
    the next `## ` heading (a `###` does not close it)."""
    out: Set[int] = set()
    exempt = False
    for i, text in enumerate(lines, 1):
        if text.startswith("## ") or text == "##":
            m = RELEASE_HEADING_RE.match(text)
            exempt = bool(m) and parse_version(m.group(1)) <= through
        if exempt:
            out.add(i)
    return out


# --------------------------------------------------------------------------
# glossary — the rule
# --------------------------------------------------------------------------

def _registry_rels(root: Path) -> List[str]:
    base = base_dir_name(root)
    return [f"{base}/{REGISTRIES_REL_TO_BASE}/{name}" for name in AUDIENCE_REGISTRY_NAMES]


def canonical_tags(root: Path) -> Set[str]:
    """The keys of the AUDIENCES registry's canonical-tag table (template first)."""
    for rel in _registry_rels(root):
        path = root / rel
        if not path.is_file():
            continue
        text = _read_text(path)
        if text is None:
            continue
        lines = _lines(text)
        layout = markdown_layout(lines)
        table = _canonical_table(markdown_tables(lines, set(layout.in_fence)))
        if table is None:
            raise CouldNotRun(f"{rel} has no canonical-tag table (a header starting `Tag`)")
        tags = {_bare(cells[0].text) for _, cells in table.rows if cells}
        tags = {tag for tag in tags if TAG_TOKEN_RE.fullmatch(tag)}
        if tags:
            return tags
        raise CouldNotRun(f"{rel}: the canonical-tag table lists no tags")
    raise CouldNotRun("no AUDIENCES registry (" + ", ".join(_registry_rels(root)) +
                      ") — a glossary row declares audience sites and the canonical tags "
                      "come from it")


def run_glossary(options: Options) -> Outcome:
    root = options.root
    glossary = load_glossary(root)
    files = corpus(root)
    term_rows = {row.term: row for row in glossary.rows if row.sites}
    declared: Set[str] = {kind for row in glossary.rows for kind in row.sites}
    canonical: Optional[Set[str]] = None
    if any(kind in SITE_KINDS_NEEDING_REGISTRY for kind in declared):
        canonical = canonical_tags(root)
    defects = list(glossary.defects)
    if canonical is not None:
        for row in glossary.rows:
            if row.sites and row.term not in canonical:
                defects.append(f"{GLOSSARY_REL}:{row.line}: `{row.term}` declares audience "
                               f"sites but is not a canonical audience tag")
    patterns: List[Tuple[re.Pattern, TermRow]] = []
    for row in glossary.rows:
        for word in row.banned:
            if word.lower() == row.term.lower():
                continue
            patterns.append((re.compile(r"\b" + re.escape(word) + r"\b", re.IGNORECASE), row))
    lowered_words = [row_word.lower() for row in glossary.rows for row_word in row.banned]
    history = {span.path: span for span in glossary.history}
    registry_rels = set(_registry_rels(root))

    counts = {kind: 0 for kind in REPORT_KINDS}
    findings: List[str] = []
    for rel in files:
        text = _read_text(root / rel)
        if text is None:
            continue
        lowered = text.lower()
        if not any(word in lowered for word in lowered_words):
            continue
        lines = _lines(text)
        hits: List[Tuple[int, int, int, str, TermRow]] = []
        for index, line in enumerate(lines):
            for pattern, row in patterns:
                for m in pattern.finditer(line):
                    hits.append((index, m.start(), m.end(), m.group(0), row))
        if not hits:
            continue
        exempt_history: Set[int] = set()
        if rel in history:
            exempt_history = history_lines(lines, history[rel].through)
        exempt_glossary = glossary.table_lines if rel == GLOSSARY_REL else set()
        sites: Optional[List[Site]] = None
        for index, start, end, word, row in sorted(hits, key=lambda h: (h[0], h[1])):
            if index + 1 in exempt_history:
                counts[EXEMPT_HISTORY] += 1
                continue
            if index + 1 in exempt_glossary:
                counts[EXEMPT_GLOSSARY] += 1
                continue
            owner = term_rows.get(word)
            if owner is not None and owner is not row:
                if sites is None:
                    sites = file_sites(rel, text, lines, declared, canonical, registry_rels)
                held = next((s for s in sites if s.kind in owner.sites and s.value == word
                             and s.holds(index, start, end)), None)
                if held is not None:
                    counts[held.kind] += 1
                    continue
            findings.append(f"{rel}:{index + 1}: `{word}` — banned synonym of "
                            f"`{row.term}` (dev/glossary.md)")
    notes: List[str] = []
    if options.report:
        notes += [f"exempt {kind}: {counts[kind]}" for kind in REPORT_KINDS]
        notes.append(f"non-exempt: {len(findings)}")
    all_findings = tuple(defects + findings)
    if all_findings:
        return Outcome("red", f"{len(findings)} non-exempt hit(s), "
                       f"{len(defects)} glossary defect(s)", all_findings, tuple(notes))
    return Outcome("green", "", (), tuple(notes))


# --------------------------------------------------------------------------
# contract-anchors
# --------------------------------------------------------------------------

HEADING_RE = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
HEADING_NUMBER_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?(?=\s|$)")
SECTION_NUMBER_RE = re.compile(r"§\s*(\d+(?:\.\d+)*)")
SECTION_TEXT_RE = re.compile(r"§\s*")
# A delimited heading may wrap onto the next lines of a paragraph.
CONTINUATION_LINES = 2
# Opening delimiter of a heading text → its closing delimiter.
HEADING_DELIMITERS = {"«": "»", "`": "`", '"': '"'}
CHAIN_SEPARATOR = "→"
TESTS_DIR = "tests"
# A Markdown link with a fragment: `[text](<path>#<fragment>)`.
FRAGMENT_LINK_RE = re.compile(r"\[[^\]]*\]\((?P<path>[^)\s#]+)#(?P<fragment>[^)\s]+)\)")
SLUG_DROP_RE = re.compile(r"[^\w\- ]")


def _normalise_heading(text: str) -> str:
    text = text.replace("`", "").replace("**", "")
    return " ".join(text.split()).casefold()


def github_slug(heading: str) -> str:
    """The fragment GitHub gives a heading: lowercase; every character other
    than a letter, digit, space, `-` or `_` dropped; each space a `-`."""
    return SLUG_DROP_RE.sub("", heading.lower()).replace(" ", "-")


@dataclass
class ContractDoc:
    rel: str
    numbers: Set[str]
    headings: Set[str]   # each heading's full text, and its text after its number
    slugs: Set[str]      # each heading's GitHub fragment


def _contract_doc(root: Path, rel: str) -> ContractDoc:
    text = _read_text(root / rel) or ""
    lines = _lines(text)
    layout = markdown_layout(lines)
    numbers: Set[str] = set()
    headings: Set[str] = set()
    slugs: Set[str] = set()
    seen_slugs: Dict[str, int] = {}
    for i, line in enumerate(lines):
        if i in layout.in_fence:
            continue
        m = HEADING_RE.match(line)
        if not m:
            continue
        heading = m.group(2)
        headings.add(_normalise_heading(heading))
        # GitHub suffixes a repeated slug in document order: slug, slug-1, slug-2, …
        slug = github_slug(heading)
        count = seen_slugs.get(slug, 0)
        seen_slugs[slug] = count + 1
        slugs.add(slug if count == 0 else f"{slug}-{count}")
        number = HEADING_NUMBER_RE.match(heading)
        if number:
            numbers.add(number.group(1))
            unnumbered = heading[number.end():].strip()
            if unnumbered:
                headings.add(_normalise_heading(unnumbered))
    return ContractDoc(rel, numbers, headings, slugs)


def _doc_name_forms(parts: Sequence[str]) -> Tuple[str, ...]:
    """The names prose calls a document by. Without its `.md` a name counts only when
    it cannot be read as a word: `people → …` in a sentence is not a pointer into
    `people.md`."""
    filename = parts[-1]
    if filename.lower() == "readme.md":
        return f"{parts[-2]}/{filename}", f"{parts[-2]}/{filename[:-3]}"
    stem = filename[:-3]
    return (filename,) if stem.isalpha() and stem.islower() else (filename, stem)


def contract_docs(root: Path) -> Dict[str, List[ContractDoc]]:
    """Every name a contract document answers to → the documents of that name."""
    base = base_dir_name(root)
    rels: List[str] = []
    docs_dir = root / base / CONTRACT_DOCS_DIR_REL_TO_BASE
    if docs_dir.is_dir():
        rels += sorted(p.relative_to(root).as_posix() for p in docs_dir.rglob("*.md") if p.is_file())
    rels += [f"{base}/{rel}" for rel in CONTRACT_DOCS_NAMED_REL_TO_BASE
             if (root / base / rel).is_file()]
    names: Dict[str, List[ContractDoc]] = {}
    by_file: Dict[str, ContractDoc] = {}
    for rel in rels:
        doc = _contract_doc(root, rel)
        parts = rel.split("/")
        filename = parts[-1]
        by_file.setdefault(filename, doc)
        if filename.lower() == "readme.md" and len(parts) < 2:
            continue
        forms = _doc_name_forms(parts)
        for form in forms:
            names.setdefault(form, []).append(doc)
    for alias, filename in CONTRACT_DOC_ALIASES.items():
        if filename in by_file:
            names.setdefault(alias, []).append(by_file[filename])
    return names


def _anchor_regex(names: Iterable[str]) -> re.Pattern:
    alternatives = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)
                            if n not in CONTRACT_DOC_ALIASES)
    aliases = "|".join(re.escape(a) for a in CONTRACT_DOC_ALIASES)
    named = rf"(?<![\w.-])(?P<name>{alternatives})(?![\w-])" if alternatives else r"(?!x)x"
    alias = rf"(?<![\w.-])(?P<alias>(?i:{aliases}))(?![\w-])" if aliases else r"(?!x)x"
    return re.compile(rf"(?P<open>`?)(?:{named}|{alias})(?P<close>`?)\s*(?P<marker>§|→|«)")


def _python_prose(text: str, lines: Sequence[str]) -> List[str]:
    """A Python module's prose — its comments and docstrings — at their original
    columns, everything else blanked; for a test module, whose other string
    literals are fixtures."""
    import io
    import tokenize

    try:
        tree = ast.parse(text)
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (SyntaxError, ValueError, tokenize.TokenError, IndentationError):
        return list(lines)
    prose = [[" "] * len(line) for line in lines]

    def keep(start: Tuple[int, int], end: Tuple[int, int]) -> None:
        for row in range(start[0], end[0] + 1):
            if not 0 <= row < len(lines):
                continue
            first = start[1] if row == start[0] else 0
            last = end[1] if row == end[0] else len(lines[row])
            prose[row][first:last] = lines[row][first:last]

    for token in tokens:
        if token.type == tokenize.COMMENT:
            keep((token.start[0] - 1, token.start[1]), (token.end[0] - 1, token.end[1]))

    def column(row: int, byte_col: int) -> int:
        raw = lines[row].encode("utf-8") if 0 <= row < len(lines) else b""
        return len(raw[:byte_col].decode("utf-8", "replace"))

    for node in ast.walk(tree):
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            first, last = node.lineno - 1, node.end_lineno - 1
            keep((first, column(first, node.col_offset)), (last, column(last, node.end_col_offset)))
    return ["".join(chars) for chars in prose]


def _under_tests(rel: str) -> bool:
    """A module under a `tests/` directory: a test module or one of its helpers,
    whose string literals are fixtures."""
    return TESTS_DIR in rel.split("/")[:-1]


def _delimited(text: str, start: int) -> Optional[str]:
    """The text inside the delimiter that opens at `start`, or None."""
    opening = text[start:start + 1]
    closing = HEADING_DELIMITERS.get(opening)
    if closing is None:
        return None
    end = text.find(closing, start + 1)
    return text[start + 1:end] if end >= 0 else text[start + 1:]


def _heading_target(line: str, extended: str, after: int,
                    inside_code_span: bool) -> Tuple[str, bool]:
    """(heading text, delimited) starting at column `after`. `extended` is the
    line with the next lines of its paragraph appended, for a delimited heading
    that wraps."""
    if inside_code_span:
        end = extended.find("`", after)
        return (extended[after:end] if end >= 0 else extended[after:]), True
    gap = len(extended[after:]) - len(extended[after:].lstrip())
    inner = _delimited(extended, after + gap)
    if inner is not None:
        return inner, True
    return line[after:], False


def _clean_target(target: str) -> str:
    target = target.strip().lstrip("#").strip()
    for opening, closing in HEADING_DELIMITERS.items():
        if len(target) >= 2 and target[0] == opening and target[-1] == closing:
            target = target[1:-1].strip()
    return target


def _heading_resolves(docs: Sequence[ContractDoc], target: str, delimited: bool) -> bool:
    """The whole target names a heading (a heading may itself hold `→`), or every
    `→`-separated segment of it does; an undelimited last segment may run on into
    the sentence after a word boundary."""
    whole = _normalise_heading(_clean_target(target))
    if whole and any(whole in doc.headings for doc in docs):
        return True
    segments = [_clean_target(part) for part in target.split(CHAIN_SEPARATOR)]
    if not segments or not all(segments):
        return False
    for doc in docs:
        known = doc.headings
        *leading, last = [_normalise_heading(part) for part in segments]
        if not all(part in known for part in leading):
            continue
        if last in known:
            return True
        if not delimited and any(last.startswith(h) and not re.match(r"\w", last[len(h)])
                                 for h in known if len(last) > len(h)):
            return True
    return False


def _resolves(docs: Sequence[ContractDoc], line: str, extended: str,
              m: re.Match) -> Tuple[bool, str]:
    marker = m.group("marker")
    inside_code_span = m.group("open") == "`" and not m.group("close")
    if marker == "§":
        number = SECTION_NUMBER_RE.match(line, m.start("marker"))
        if number:
            ref = number.group(1)
            return any(ref in doc.numbers for doc in docs), f"§{ref}"
        after = SECTION_TEXT_RE.match(line, m.start("marker")).end()
    elif marker == "«":
        after = m.start("marker")   # the guillemet opens the delimited heading
    else:
        after = m.end()
    target, delimited = _heading_target(line, extended, after, inside_code_span)
    shown = " ".join(_clean_target(target).split())
    return _heading_resolves(docs, target, delimited), f"{marker} {shown}"


def _dead_fragment_links(rel: str, index: int, line: str,
                         by_rel: Dict[str, ContractDoc]) -> List[str]:
    """A Markdown link `[t](<path>#<fragment>)` whose path, resolved against the
    linking file, is a contract document: the fragment must be the GitHub slug
    of one of its headings outside fences."""
    out: List[str] = []
    for link in FRAGMENT_LINK_RE.finditer(line):
        target = link.group("path")
        if "://" in target or target.startswith(("/", "mailto:")):
            continue
        resolved = posixpath.normpath(posixpath.join(posixpath.dirname(rel), target))
        doc = by_rel.get(resolved)
        if doc is None or link.group("fragment") in doc.slugs:
            continue
        out.append(f"{rel}:{index + 1}: link {target}#{link.group('fragment')} — no heading "
                   f"of {doc.rel} has that fragment")
    return out


def retired_contract_docs(root: Path) -> Dict[str, str]:
    """Every name a contract document the manifest lists under `retired:` answers
    to → its retired path. A name a live contract document also answers to is
    left out: it still resolves."""
    base = base_dir_name(root)
    try:
        retired = read_section_lite(root / MANIFEST_REL, "retired") \
            if (root / MANIFEST_REL).is_file() else []
    except (OSError, UnicodeDecodeError) as exc:
        raise CouldNotRun(f"{MANIFEST_REL} cannot be read: {exc}") from exc
    docs_dir = f"{base}/{CONTRACT_DOCS_DIR_REL_TO_BASE}/"
    named = {f"{base}/{rel}" for rel in CONTRACT_DOCS_NAMED_REL_TO_BASE}
    out: Dict[str, str] = {}
    for entry in retired:
        rel = str(entry).strip()
        if rel.startswith(BASE_PREFIX):
            rel = f"{base}/{rel[len(BASE_PREFIX):]}"
        if not rel.endswith(".md") or not (rel.startswith(docs_dir) or rel in named):
            continue
        if (root / rel).exists():
            continue
        parts = rel.split("/")
        for form in _doc_name_forms(parts):
            out.setdefault(form, rel)
    return out


def _missing_path_pointers(root: Path, base: str) -> re.Pattern:
    """A path-qualified pointer into `dev/` or the contract-docs directory: the
    path, then `→`, `§` or `«` in the same span of text (a code span closing
    between them makes the arrow prose — `a.md` → `b.md` — not an anchor)."""
    docs_dir = re.escape(f"{base}/{CONTRACT_DOCS_DIR_REL_TO_BASE}/")
    return re.compile(rf"(?<![\w./-])(?P<path>(?:dev/|{docs_dir})[\w./-]*\.md)\s*(?:§|→|«)")


MAINTAINER_DOCS_DIR = MAINTAINER_LAYER_REL


def _entry_pointer_findings(root: Path) -> List[str]:
    """A code span `AGENTS.md → <heading>` in a shipped file, a `dev/` file or a
    maintainer document must name a heading the entry holds. The entry is not a contract document, so the anchor scan
    below never asks of it; its numbered sections are renamed as the entry
    evolves, and a pointer at a gone heading still reads as authoritative."""
    listed = _listed(root)
    maintainer = {rel for rel in listed
                  if rel.startswith(MAINTAINER_DOCS_DIR + "/") and rel.endswith(".md")}
    doc = _contract_doc(root, AGENTS_FILE) if (root / AGENTS_FILE).is_file() else None
    findings: List[str] = []
    for rel in sorted(set(corpus(root)) | maintainer):
        if _under_tests(rel):
            continue
        text = _read_text(root / rel)
        if text is None or f"{AGENTS_FILE} {CHAIN_SEPARATOR}" not in text:
            continue
        for index, line in enumerate(_lines(text)):
            for span in _spans(line):
                if "<" in span and ">" in span:
                    continue   # a placeholder: a pattern, never a pointer
                entry, sep, heading = span.strip().partition(f" {CHAIN_SEPARATOR} ")
                if not sep or entry != AGENTS_FILE or not heading.strip():
                    continue
                if doc is None:
                    findings.append(f"{rel}:{index + 1}: `{span}` — {entry} does not exist")
                elif not _heading_resolves([doc], heading, True):
                    findings.append(f"{rel}:{index + 1}: `{span}` — no heading "
                                    f"«{heading.strip()}» in {entry}; copy the heading from "
                                    f"the opened file")
    return findings


def run_contract_anchors(options: Options) -> Outcome:
    root = options.root
    names = contract_docs(root)
    retired = {name: rel for name, rel in retired_contract_docs(root).items()
               if name not in names}
    base = base_dir_name(root)
    path_pointer = _missing_path_pointers(root, base)
    entry_findings = _entry_pointer_findings(root)
    if not names and not retired:
        if entry_findings:
            return Outcome("red", f"{len(entry_findings)} dead anchor(s)", tuple(entry_findings))
        return Outcome("green", "", (), ("no contract documents in this tree",))
    pattern = _anchor_regex(list(names) + list(retired))
    quick = re.compile("|".join(re.escape(n) for n in list(names) + list(retired)
                                + ["dev/", f"{base}/{CONTRACT_DOCS_DIR_REL_TO_BASE}/"]),
                       re.IGNORECASE)
    by_rel = {doc.rel: doc for docs in names.values() for doc in docs}
    retired_rels = set(retired.values())
    findings: List[str] = list(entry_findings)
    for rel in corpus(root):
        text = _read_text(root / rel)
        if text is None or not quick.search(text):
            continue
        lines = _lines(text)
        if _suffix(rel) == ".py" and _under_tests(rel):
            lines = _python_prose(text, lines)
        for index, line in enumerate(lines):
            where = f"{rel}:{index + 1}"
            findings += _dead_fragment_links(rel, index, line, by_rel)
            for link in FRAGMENT_LINK_RE.finditer(line):
                target = posixpath.normpath(posixpath.join(posixpath.dirname(rel),
                                                           link.group("path")))
                if target in retired_rels:
                    findings.append(f"{where}: link {link.group('path')} — retired: {target}; "
                                    f"point at the home that replaced it")
            reported: Set[str] = set()
            # A test module's prose names fixture files as often as real ones, so
            # only a pointer's contract-document NAME is checked there.
            qualified = [] if _under_tests(rel) else list(path_pointer.finditer(line))
            for m in qualified:
                target = m.group("path")
                if (root / target).is_file() or target in reported:
                    continue
                reported.add(target)
                if target in retired_rels:
                    findings.append(f"{where}: `{target}` — retired: {target}; point at the "
                                    f"home that replaced it")
                else:
                    findings.append(f"{where}: `{target}` does not exist — the pointer leads "
                                    f"nowhere")
            matches = list(pattern.finditer(line))
            if not matches:
                continue
            following = lines[index + 1:index + 1 + CONTINUATION_LINES]
            extended = line + "".join(" " + more.strip() for more in following)
            other_repo = OTHER_REPOSITORY_RE.search(line)
            for m in matches:
                name = m.group("name") or m.group("alias").lower()
                if name in retired:
                    if retired[name] not in reported:
                        reported.add(retired[name])
                        findings.append(f"{where}: `{name}` — retired: {retired[name]}; the "
                                        f"document no longer exists, point at the home that "
                                        f"replaced it")
                    continue
                docs = names[name]
                if other_repo:
                    findings.append(f"{where}: `{name}` anchor is placed "
                                    f"«{other_repo.group(0)}» — it does not resolve in this "
                                    f"repository; point at a section here or state the rule")
                    continue
                ok, shown = _resolves(docs, line, extended, m)
                if not ok:
                    findings.append(f"{where}: `{name}` {shown} — no such heading "
                                    f"in {docs[0].rel}")
    if findings:
        return Outcome("red", f"{len(findings)} dead contract anchor(s)", tuple(findings))
    return Outcome("green")


# --------------------------------------------------------------------------
# one-entry
# --------------------------------------------------------------------------

# Who may name the other place: what tells of the past or of the runtime, the one module that
# keeps a machine's copy there, and the migrations that ran while an entry stood there.
OTHER_ENTRY_NAMED_IN = (
    "docs/CHANGELOG.md", "docs/runtimes.md", "docs/upgrade-1.0.0.md", "dev/decisions.md",
    "scripts/install/ancestors.py", "scripts/migrations/031-minder-memory-harness-wiring.sh",
    "scripts/migrations/_031_harness_wiring.py", "scripts/migrations/036-hot-context-wiring.sh",
)


def run_one_entry(options: Options) -> Outcome:
    root = options.root
    sections = _manifest_sections(root)
    named = re.compile(rf"(?<![\w./~-]){re.escape(COPY_REL)}(?![\w-])")
    findings = []
    answer = classify(COPY_REL, sections)
    if answer and answer[0] in ("engine", "template"):
        findings.append(f"{MANIFEST_REL}: {COPY_REL} ships, and where it stands Claude Code reads "
                        f"it instead of {AGENTS_FILE}")
    try:
        row = retired_docs.row_of(root, COPY_REL)
    except retired_docs.TableUnreadable:
        row = None
    for rel in corpus(root):
        if rel in OTHER_ENTRY_NAMED_IN or _under_tests(rel):
            continue
        for index, line in enumerate(_lines(_read_text(root / rel) or "")):
            recorded = rel == MANIFEST_REL and line.strip() == f"- {COPY_REL}" \
                or rel == MAP_REL and row is not None and index + 1 == row.line
            if named.search(line) and not recorded:
                findings.append(f"{rel}:{index + 1}: names {COPY_REL}; the entry is {AGENTS_FILE}")
    if findings:
        return Outcome("red", f"{len(findings)} place(s) know another entry", tuple(findings))
    return Outcome("green")


# --------------------------------------------------------------------------
# codex-chain
# --------------------------------------------------------------------------

def _chain_maximum(levels: Dict[str, Dict[str, int]], dirs: Set[str]) -> Tuple[int, str]:
    def level(directory: str) -> int:
        files = levels.get(directory, {})
        return files.get(AGENTS_OVERRIDE_FILE, files.get(AGENTS_FILE, 0))

    best, where = -1, ""
    for directory in sorted(dirs):
        parts = directory.split("/") if directory else []
        total = sum(level("/".join(parts[:i])) for i in range(len(parts) + 1))
        if total > best:
            best, where = total, directory
    return max(best, 0), where


def codex_chain_maximum(sizes: Dict[str, int]) -> Tuple[int, str]:
    """The largest Codex project chain over `{rel: bytes}` of tracked instruction
    files (`AGENTS.md`, `AGENTS.override.md`; other paths ignored), and where it
    peaks — the one home of the chain arithmetic, which `verify`'s
    `codex-chain-size` print also calls."""
    levels: Dict[str, Dict[str, int]] = {}
    dirs: Set[str] = {""}
    for rel, size in sizes.items():
        parent, _, name = rel.rpartition("/")
        if name in (AGENTS_FILE, AGENTS_OVERRIDE_FILE):
            levels.setdefault(parent, {})[name] = size
            dirs.update(_ancestors(parent))
    return _chain_maximum(levels, dirs)


def _raise_unreadable(exc: OSError) -> None:
    raise CouldNotRun(f"cannot read {exc.filename}: {exc.strerror or exc}") from exc


def _ancestors(rel_dir: str) -> List[str]:
    parts = rel_dir.split("/") if rel_dir else []
    return ["/".join(parts[:i]) for i in range(len(parts) + 1)]


def run_codex_chain(options: Options) -> Outcome:
    root = options.root
    tracked = _tree_files(root)
    levels: Dict[str, Dict[str, int]] = {}
    dirs: Set[str] = {""}
    for rel in tracked:
        parent, _, name = rel.rpartition("/")
        dirs.update(_ancestors(parent))
        if name in (AGENTS_FILE, AGENTS_OVERRIDE_FILE):
            try:
                levels.setdefault(parent, {})[name] = (root / rel).stat().st_size
            except OSError:
                continue
    maximum, where = _chain_maximum(levels, dirs)
    shown = where or "."
    notes = [f"codex chain: max {maximum} bytes at {shown} (limit {CODEX_CHAIN_LIMIT})"]
    if options.local:
        local_levels = {d: dict(files) for d, files in levels.items()}
        local_dirs = set(dirs)
        for current, subdirs, filenames in os.walk(root, onerror=_raise_unreadable):
            subdirs[:] = [d for d in subdirs if d != ".git"]
            if AGENTS_OVERRIDE_FILE in filenames:
                rel_dir = Path(current).relative_to(root).as_posix()
                rel_dir = "" if rel_dir == "." else rel_dir
                local_levels.setdefault(rel_dir, {})[AGENTS_OVERRIDE_FILE] = (
                    Path(current, AGENTS_OVERRIDE_FILE).stat().st_size)
                local_dirs.update(_ancestors(rel_dir))
        local_max, local_where = _chain_maximum(local_levels, local_dirs)
        notes.append(f"codex chain with local override files: max {local_max} bytes at "
                     f"{local_where or '.'} (machine state, not the tree — never the verdict)")
    if maximum > CODEX_CHAIN_LIMIT:
        over = []
        for directory in sorted(dirs):
            total, _ = _chain_maximum(levels, {directory})
            if total > CODEX_CHAIN_LIMIT:
                over.append(f"{directory or '.'}: chain {total} bytes > {CODEX_CHAIN_LIMIT} — "
                            f"Codex stops reading there; move text out of the AGENTS files "
                            f"on this path")
        return Outcome("red", f"chain {maximum} bytes over the {CODEX_CHAIN_LIMIT}-byte budget",
                       tuple(over), tuple(notes))
    return Outcome("green", "", (), tuple(notes))


# --------------------------------------------------------------------------
# the author canon: shared readers (pointers, tables, kinds)
# --------------------------------------------------------------------------

MAP_REL = "dev/map.md"
README_REL = "dev/README.md"
EXTENDING_REL = "dev/extending.md"
CLOSURE_REL = "dev/closure.md"
REVIEW_REL = "dev/review.md"
DECISIONS_REL = "dev/decisions.md"
KINDS_HEADING = "Part kinds"
CLOSURE_KINDS_HEADING = "What moves, per part kind"
CHECKS_HEADING = "Checks"
KIND_COLUMNS = ("kind", "globs", "home", "consumers", "doc")
CHECK_COLUMNS = ("id", "question", "asks", "scope", "default in doubt")
MAINTAINER_MARKER = "Applies in the maintainer role."
DESIGN_RECORD_PREFIX = "Design record (maintainer-only):"
OWNS_PREFIX = "Owns:"
NOT_HERE_PREFIX = "Not here →"
# `dev/` files that hold no rule of their own: the router, the vocabulary, the
# decision log, the map and the model. Every other file's `##` sections are rules.
# Operational files: every `dev/` file but these may not cite a decision number.
DECISION_CITING_FILES = ("decisions.md", "README.md")
REVIEW_NONE_RE = re.compile(r"^\s*review:\s*none\s*(?:—|--)\s*(.*?)\s*$")
DECISION_HEADING_RE = re.compile(r"^###\s+ADR-(\d+):\s*\S")
DECISION_STATUS_RE = re.compile(r"^\s*\*\*Status:\*\*\s*(.*?)\s*$")
DECISION_VALUE_RE = re.compile(r"live|superseded by ADR-(\d+)|refines ADR-(\d+)")
DECISION_TOKEN_RE = re.compile(r"(?<![\w-])ADR-\d+(?!\w)")
AUTHORSHIP_SECTION = "authorship"
HARD_RULES_SECTION = "hard rules"
MAINTAINER_SECTION_NUMBER = "1"
OWNER_DATA_SECTION = "6"
BULLET_RE = re.compile(r"^(\s*)[-*]\s+(.*)$")
HOT_SECTION_HOME_RE = re.compile(r"→\s*section\s+(\d+)$")
HOT_FILE_HOME_RE = re.compile(
    rf"→\s*((?:{DEV_DIR}|{re.escape(BASE_PREFIX + CONTRACT_DOCS_DIR_REL_TO_BASE)})/[^\s`→]+\.md)")
COMMAND_RE = re.compile(r"^(?:python3?|bash)\s+(\S+)")
SECTION_POINTER_RE = re.compile(r"^(\S+)\s+§\s*(\d+(?:\.\d+)*)$")
PATH_CHARS_RE = re.compile(r"^[\w.*+@-]+(?:/[\w.*+@-]*)*$")
NOT_APPLICABLE_MAINTAINER = "n/a — maintainer-only reference"


@dataclass(frozen=True)
class Pointer:
    """A path named in canon text: a file or directory, a glob, the script of a
    command, optionally narrowed to a heading chain or a section number."""

    path: str
    headings: Tuple[str, ...] = ()
    number: Optional[str] = None
    command: bool = False

    @property
    def glob(self) -> bool:
        return "*" in self.path


def _top_names(root: Path, sections: Dict[str, List[str]]) -> Set[str]:
    """The names a root-relative path may start with: what the tree's top holds,
    and the first segment of every manifest entry (so a path into a directory a
    released tree lacks is still read as a path)."""
    names = {p.name for p in root.iterdir()} if root.is_dir() else set()
    for entries in sections.values():
        names |= {str(e).split("/", 1)[0] for e in entries if str(e).strip()}
    names.discard(".git")
    return names


def _path_like(token: str, tops: Set[str], *, bare_markdown: bool = False) -> bool:
    """A full root-relative path: no space, no placeholder, its first segment a
    top-level name of the tree. A bare `x.md` counts only where `bare_markdown`
    allows (the left side of a `→` pointer)."""
    if not token or not PATH_CHARS_RE.match(token) or token.startswith(("../", "./")):
        return False
    first = token.split("/", 1)[0]
    if "/" not in token:
        return bare_markdown and token.endswith(".md") and token in tops
    return first in tops


def parse_pointer(span: str, tops: Set[str]) -> Optional[Pointer]:
    """The pointer a code span holds, or None when the span is not one. A span
    holding a `<…>` placeholder is a pattern, never a pointer."""
    text = span.strip()
    if not text or ("<" in text and ">" in text) or "{" in text:
        return None
    command = COMMAND_RE.match(text)
    if command:
        operand = command.group(1)
        return Pointer(operand, command=True) if _path_like(operand, tops) and "/" in operand \
            else None
    if CHAIN_SEPARATOR in text:
        left, _, rest = text.partition(CHAIN_SEPARATOR)
        left = left.strip()
        if not _path_like(left, tops, bare_markdown=True):
            return None
        headings = tuple(part.strip() for part in rest.split(CHAIN_SEPARATOR))
        return Pointer(left, headings=headings)
    section = SECTION_POINTER_RE.match(text)
    if section:
        if not _path_like(section.group(1), tops, bare_markdown=True):
            return None
        return Pointer(section.group(1), number=section.group(2))
    if " " in text or not _path_like(text, tops):
        return None
    return Pointer(text)


def glob_regex(pattern: str) -> re.Pattern:
    """A kind glob as a regex over root-relative file paths: `**` any depth,
    `*` within one path segment."""
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


class Canon:
    """The tree as the author-canon rules read it: its manifest, its files, and
    every Markdown document parsed once."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.sections = _manifest_sections(root)
        try:
            self.all_sections = {s: read_section_lite(root / MANIFEST_REL, s)
                                 for s in LIST_SECTIONS}
        except (OSError, UnicodeDecodeError) as exc:
            raise CouldNotRun(f"{MANIFEST_REL} cannot be read: {exc}") from exc
        self.authoring = bool(is_authoring_tree(root, self.all_sections))
        # The role test of `AGENTS.md → 1. Which clone this is`: a tree without
        # `maintainer/` is a user's clone or a contributor's fork, also when it
        # holds the template sources; the tree cannot tell the two apart.
        # Maintainer-only paths are looked for only where the directory that
        # holds them exists.
        self.holds_maintainer = holds_maintainer_layer(root)
        self.tops = _top_names(root, self.all_sections)
        self.base = base_dir_name(root)
        self._listed: Optional[Set[str]] = None
        self._docs: Dict[str, ContractDoc] = {}
        self._shipped: Optional[Dict[str, str]] = None
        self._shipped_set = None

    # files -----------------------------------------------------------------

    def listed(self) -> Set[str]:
        if self._listed is None:
            self._listed = _listed(self.root)
        return self._listed

    def classify(self, rel: str) -> Optional[Tuple[str, str]]:
        try:
            return classify(rel, self.sections)
        except ValueError as exc:   # ManifestTieError
            raise CouldNotRun(f"{MANIFEST_REL}: {exc}") from exc

    def shipped(self) -> Dict[str, str]:
        """Every shipped file → the name its kind globs are matched against: the
        file itself, or — in a released tree — the `template:` source a renamed
        seed was released from (`lib.manifest.strip_template_suffix`)."""
        if self._shipped is not None:
            return self._shipped
        out: Dict[str, str] = {rel: rel for rel in self.shipped_set().paths}
        if not self.authoring:
            skill_seed = set(self.all_sections.get("seed_skill") or [])
            for source in self.sections.get("template") or []:
                if source in skill_seed:
                    continue
                stripped = posixpath.join(posixpath.dirname(source),
                                          strip_template_suffix(posixpath.basename(source)))
                if stripped in self.listed():
                    out[stripped] = source
        self._shipped = out
        return out

    def shipped_set(self):
        """`lib.manifest.shipped_files` for this tree — the one definition of what
        ships, with its listing's source for an evidence line."""
        if self._shipped_set is None:
            try:
                self._shipped_set = shipped_files(self.root, self.sections)
            except ValueError as exc:   # ManifestTieError
                raise CouldNotRun(f"{MANIFEST_REL}: {exc}") from exc
            except TreeError as exc:
                raise CouldNotRun(str(exc)) from exc
        return self._shipped_set

    def dev_files(self) -> List[str]:
        return sorted(rel for rel in self.listed()
                      if rel.startswith(DEV_DIR + "/") and rel.endswith(".md"))

    def text(self, rel: str) -> Optional[str]:
        path = self.root / rel
        if not path.is_file():
            return None
        return _read_text(path)

    def doc(self, rel: str) -> ContractDoc:
        if rel not in self._docs:
            self._docs[rel] = _contract_doc(self.root, rel)
        return self._docs[rel]

    def released_name(self, rel: str) -> str:
        """Where a path lands in this tree: in a released tree a strip-seed
        `template:` source is found under its released name; anything else is
        itself."""
        if self.authoring or (self.root / rel).exists():
            return rel
        skill_seed = set(self.all_sections.get("seed_skill") or [])
        if rel in (self.sections.get("template") or []) and rel not in skill_seed:
            return posixpath.join(posixpath.dirname(rel),
                                  strip_template_suffix(posixpath.basename(rel)))
        return rel

    def maintainer_scope(self, rel: str) -> bool:
        """A path only the source repository holds: one the manifest classes
        `exclude:` outside the base, which release never ships. An excluded path
        inside the base is owner data, which every clone has."""
        if rel.startswith(self.base + "/") or rel.startswith(BASE_PREFIX):
            return False
        found = self.classify(rel)
        if found is None and not rel.endswith("/"):
            found = self.classify(rel + "/")
        return found is not None and found[0] == "exclude"

    # resolution -------------------------------------------------------------

    def unresolved(self, pointer: Pointer) -> Optional[str]:
        """Why the pointer does not resolve, or None when it does."""
        if pointer.glob:
            rx = glob_regex(pointer.path)
            names = self.listed() | set(self.shipped().values())
            if any(rx.match(rel) for rel in names):
                return None
            return "no file of the tree matches this glob"
        path = self.root / self.released_name(pointer.path).rstrip("/")
        if pointer.command:
            return None if path.is_file() else "the script does not exist"
        if not path.exists():
            return "does not exist"
        if pointer.path.endswith("/") and not path.is_dir():
            return "is not a directory"
        if not pointer.headings and pointer.number is None:
            return None
        if not path.is_file():
            return "a heading pointer names a directory"
        doc = self.doc(self.released_name(pointer.path))
        if pointer.number is not None:
            return None if pointer.number in doc.numbers else f"no heading numbered {pointer.number}"
        if _heading_resolves([doc], f" {CHAIN_SEPARATOR} ".join(pointer.headings), True):
            return None
        return f"no heading «{f' {CHAIN_SEPARATOR} '.join(pointer.headings)}»"


def _spans(line: str) -> List[str]:
    return [m.group(2) for m in CODE_SPAN_RE.finditer(line)]


def _headings(lines: Sequence[str], layout: MarkdownLayout) -> List[Tuple[int, int, str]]:
    """(index, level, text) of every heading outside fences and frontmatter."""
    out = []
    skip = set(layout.in_fence)
    if layout.frontmatter:
        skip |= set(range(0, layout.frontmatter[1] + 2))
    for i, line in enumerate(lines):
        if i in skip:
            continue
        m = HEADING_RE.match(line)
        if m:
            out.append((i, len(m.group(1)), m.group(2)))
    return out


def _section_lines(lines: Sequence[str], heads: Sequence[Tuple[int, int, str]],
                   name: str) -> Optional[Tuple[int, int]]:
    """(first body line, end) of the first section whose heading, with or
    without its number, is `name` (case-insensitive)."""
    wanted = _normalise_heading(name)
    for n, (index, level, text) in enumerate(heads):
        number = HEADING_NUMBER_RE.match(text)
        bare = text[number.end():].strip() if number else text
        if _normalise_heading(text) != wanted and _normalise_heading(bare) != wanted:
            continue
        end = len(lines)
        for later, later_level, _ in heads[n + 1:]:
            if later_level <= level:
                end = later
                break
        return index + 1, end
    return None


def _first_table(lines: Sequence[str], layout: MarkdownLayout,
                 span: Tuple[int, int]) -> Optional[Table]:
    for table in markdown_tables(lines, layout.in_fence):
        if span[0] <= table.header_line < span[1]:
            return table
    return None


def _columns(table: Table) -> Dict[str, int]:
    return {_bare(cell.text).casefold(): i for i, cell in enumerate(table.header)}


def _cell(cells: Sequence[Cell], index: Optional[int]) -> str:
    if index is None or index >= len(cells):
        return ""
    return cells[index].text


def _parsed(canon: Canon, rel: str) -> Tuple[List[str], MarkdownLayout, List[Tuple[int, int, str]]]:
    text = canon.text(rel) or ""
    lines = _lines(text)
    layout = markdown_layout(lines)
    return lines, layout, _headings(lines, layout)


@dataclass(frozen=True)
class Kind:
    name: str
    globs: Tuple[str, ...]
    doc: bool
    line: int


def read_kinds(canon: Canon) -> List[Kind]:
    """The rows of `dev/map.md → Part kinds`. CouldNotRun when the map or its
    table is missing: a rule over the kinds is never green without them."""
    if canon.text(MAP_REL) is None:
        raise CouldNotRun(f"{MAP_REL} is missing — the part kinds cannot be read")
    lines, layout, heads = _parsed(canon, MAP_REL)
    span = _section_lines(lines, heads, KINDS_HEADING)
    if span is None:
        raise CouldNotRun(f"{MAP_REL} has no `{KINDS_HEADING}` heading")
    table = _first_table(lines, layout, span)
    if table is None:
        raise CouldNotRun(f"{MAP_REL} → {KINDS_HEADING} holds no table")
    columns = _columns(table)
    missing = [c for c in KIND_COLUMNS if c not in columns]
    if missing:
        raise CouldNotRun(f"{MAP_REL} → {KINDS_HEADING}: the table lacks the column(s) "
                          f"{', '.join(missing)} (expected {' | '.join(KIND_COLUMNS)})")
    kinds = []
    for index, cells in table.rows:
        name = _bare(_cell(cells, columns["kind"]))
        if not name:
            continue
        globs = tuple(g.strip() for g in _spans(_cell(cells, columns["globs"])) if g.strip())
        doc = _bare(_cell(cells, columns["doc"])).casefold() == "yes"
        kinds.append(Kind(name, globs, doc, index + 1))
    return kinds


def _names_of(rel: str, source: str) -> Tuple[str, ...]:
    return (rel,) if rel == source else (rel, source)


def file_kinds(canon: Canon, kinds: Sequence[Kind]) -> Dict[str, List[Kind]]:
    """Every shipped file → the kinds it falls under."""
    compiled = [(kind, [glob_regex(g) for g in kind.globs]) for kind in kinds]
    out: Dict[str, List[Kind]] = {}
    for rel, source in canon.shipped().items():
        names = _names_of(rel, source)
        out[rel] = [kind for kind, rxs in compiled
                    if any(rx.match(name) for rx in rxs for name in names)]
    return out


def _kind_table_cells(canon: Canon, rel: str, heading: Optional[str]) -> Tuple[Set[str], bool]:
    """The normalised `kind` cells of the tables in `rel` (under `heading` when
    named), and whether the file exists."""
    if canon.text(rel) is None:
        return set(), False
    lines, layout, heads = _parsed(canon, rel)
    span = (0, len(lines))
    if heading is not None:
        found = _section_lines(lines, heads, heading)
        if found is None:
            return set(), True
        span = found
    cells: Set[str] = set()
    for table in markdown_tables(lines, layout.in_fence):
        if not span[0] <= table.header_line < span[1]:
            continue
        column = _columns(table).get("kind")
        if column is None:
            continue
        cells |= {_normalise_heading(_bare(_cell(row, column))) for _, row in table.rows}
    return cells, True


def router_rows(canon: Canon, kind_names: Iterable[str]) -> List[Tuple[str, str]]:
    """(first cell, kind) of every `dev/README.md` table row whose `kind` cell
    names one of the kinds."""
    wanted = {_normalise_heading(k): k for k in kind_names}
    out = []
    if canon.text(README_REL) is None:
        return out
    lines, layout, _ = _parsed(canon, README_REL)
    for table in markdown_tables(lines, layout.in_fence):
        column = _columns(table).get("kind")
        if column is None:
            continue
        for _, row in table.rows:
            key = _normalise_heading(_bare(_cell(row, column)))
            if key in wanted:
                out.append((_bare(_cell(row, 0)), wanted[key]))
    return out


def closure_rows(canon: Canon) -> Dict[str, str]:
    """Normalised kind → its `moves with it` text in `dev/closure.md`."""
    out: Dict[str, str] = {}
    if canon.text(CLOSURE_REL) is None:
        return out
    lines, layout, heads = _parsed(canon, CLOSURE_REL)
    span = _section_lines(lines, heads, CLOSURE_KINDS_HEADING)
    if span is None:
        return out
    for table in markdown_tables(lines, layout.in_fence):
        if not span[0] <= table.header_line < span[1]:
            continue
        columns = _columns(table)
        column = columns.get("kind")
        if column is None:
            continue
        for _, row in table.rows:
            others = [c.text.strip() for i, c in enumerate(row) if i != column]
            out[_normalise_heading(_bare(_cell(row, column)))] = " | ".join(o for o in others if o)
    return out


# --------------------------------------------------------------------------
# dev-references
# --------------------------------------------------------------------------

def _maintainer_lines(lines: Sequence[str], layout: MarkdownLayout,
                      heads: Sequence[Tuple[int, int, str]]) -> Set[int]:
    """Lines of maintainer-role text: the whole file when the marker stands in
    its preamble (before the first `##`), or a `##` section whose first body
    line is the marker (its subsections included)."""
    first_section = next((i for i, level, _ in heads if level == 2), len(lines))
    preamble = [i for i in range(first_section) if i not in layout.in_fence
                and lines[i].strip() == MAINTAINER_MARKER]
    if preamble:
        return set(range(len(lines)))
    out: Set[int] = set()
    for n, (index, level, _) in enumerate(heads):
        if level != 2:
            continue
        body = next((j for j in range(index + 1, len(lines)) if lines[j].strip()), None)
        if body is None or lines[body].strip() != MAINTAINER_MARKER:
            continue
        end = next((later for later, later_level, _ in heads[n + 1:] if later_level <= 2),
                   len(lines))
        out |= set(range(index, end))
    return out


def _replaced_lines(lines: List[str], heads: List[Tuple[int, int, str]]) -> Set[int]:
    """The bodies of superseded decisions: they stay as written, and name what is gone since."""
    replaced: Set[int] = set()
    for index, level, _ in heads:
        if not DECISION_HEADING_RE.match(lines[index]):
            continue
        end = next((i for i, other, _ in heads if i > index and other <= level), len(lines))
        found = [m for m in map(DECISION_STATUS_RE.match, lines[index:end]) if m]
        if found and found[0].group(1).startswith("superseded by "):
            replaced |= set(range(index, end))
    return replaced


def run_dev_references(options: Options) -> Outcome:
    canon = Canon(options.root)
    findings: List[str] = []
    notes: List[str] = []
    for rel in canon.dev_files():
        lines, layout, heads = _parsed(canon, rel)
        maintainer = _maintainer_lines(lines, layout, heads)
        replaced = _replaced_lines(lines, heads) if rel == DECISIONS_REL else set()
        for index, line in enumerate(lines):
            if index in layout.in_fence:
                continue
            design_record = (rel == DECISIONS_REL
                             and line.strip().startswith(DESIGN_RECORD_PREFIX))
            for span in _spans(line):
                pointer = parse_pointer(span, canon.tops)
                if pointer is None:
                    continue
                where = f"{rel}:{index + 1}"
                if not pointer.glob and canon.maintainer_scope(pointer.path):
                    if index not in maintainer and not design_record:
                        findings.append(
                            f"{where}: `{pointer.path}` is maintainer-only — name it only in "
                            f"text that opens with `{MAINTAINER_MARKER}` or on a "
                            f"`{DESIGN_RECORD_PREFIX}` line, or refer to it by role")
                        continue
                    if not canon.holds_maintainer:
                        notes.append(f"{where}: `{pointer.path}` — {NOT_APPLICABLE_MAINTAINER}")
                        continue
                why = canon.unresolved(pointer) if index not in replaced else None
                if why:
                    findings.append(f"{where}: `{span.strip()}` — {why}")
    if findings:
        return Outcome("red", f"{len(findings)} dead or misplaced reference(s) in dev/",
                       tuple(findings), tuple(notes))
    return Outcome("green", "", (), tuple(notes))


# --------------------------------------------------------------------------
# owns-not-here
# --------------------------------------------------------------------------

def _normalise_phrase(text: str) -> str:
    text = text.replace("`", "").replace("**", "").replace("__", "")
    text = re.sub(r"(?<!\w)[*_](?=\S)|(?<=\S)[*_](?!\w)", "", text)
    text = " ".join(text.split()).casefold()
    return text[:-1].rstrip() if text.endswith(".") else text


@dataclass
class Ownership:
    rel: str
    owns_lines: List[int]
    phrases: List[str]
    not_here: List[Tuple[int, str]]   # (line, text after the arrow)
    marker_lines: List[int]


def _ownership(canon: Canon, rel: str) -> Ownership:
    lines, layout, heads = _parsed(canon, rel)
    skip = set(layout.in_fence)
    if layout.frontmatter:
        skip |= set(range(0, layout.frontmatter[1] + 2))
    first_section = next((i for i, level, _ in heads if level == 2), len(lines))
    owns_lines: List[int] = []
    phrases: List[str] = []
    not_here: List[Tuple[int, str]] = []
    markers: List[int] = []
    for i, line in enumerate(lines):
        if i in skip:
            continue
        stripped = line.strip()
        if stripped.startswith(OWNS_PREFIX):
            owns_lines.append(i)
            phrases += [p for p in (_normalise_phrase(part) for part in
                                    stripped[len(OWNS_PREFIX):].split(";")) if p]
        elif stripped.startswith(NOT_HERE_PREFIX):
            not_here.append((i, stripped[len(NOT_HERE_PREFIX):].strip()))
        elif stripped == MAINTAINER_MARKER and i < first_section:
            markers.append(i)
    return Ownership(rel, owns_lines, phrases, not_here, markers)


def _not_here_entries(text: str) -> List[Tuple[str, Optional[str]]]:
    """`<clause>: <code-span target>` entries of a Not here line."""
    out = []
    for part in text.split(";"):
        part = part.strip().rstrip(".").strip()
        if not part:
            continue
        m = re.match(r"^(.*?):\s*`([^`]+)`\s*$", part)
        out.append((m.group(1).strip(), m.group(2).strip()) if m else (part, None))
    return out


def _claims(phrases: Sequence[str], clause: str) -> bool:
    return _normalise_phrase(clause) in phrases


def run_owns_not_here(options: Options) -> Outcome:
    canon = Canon(options.root)
    findings: List[str] = []
    notes: List[str] = []
    owners: Dict[str, Ownership] = {rel: _ownership(canon, rel) for rel in canon.dev_files()}
    phrase_homes: Dict[str, List[str]] = {}
    for rel, own in owners.items():
        if len(own.owns_lines) != 1:
            findings.append(f"{rel}: {len(own.owns_lines)} `{OWNS_PREFIX}` lines — a canon file "
                            f"has exactly one, naming the questions it answers")
        if not own.not_here:
            findings.append(f"{rel}: no `{NOT_HERE_PREFIX}` line — name at least one neighbour "
                            f"question this file does not answer, with its home")
        last_header = max([i for i in own.owns_lines] + [i for i, _ in own.not_here], default=-1)
        for marker in own.marker_lines:
            if marker < last_header:
                findings.append(f"{rel}:{marker + 1}: `{MAINTAINER_MARKER}` stands before the "
                                f"file's `{OWNS_PREFIX}` / `{NOT_HERE_PREFIX}` lines — it follows them")
        for phrase in set(own.phrases):
            phrase_homes.setdefault(phrase, []).append(rel)
    for phrase, homes in sorted(phrase_homes.items()):
        if len(homes) > 1:
            findings.append(f"{', '.join(sorted(homes))}: the `{OWNS_PREFIX}` phrase «{phrase}» is "
                            f"claimed by more than one file — one question, one home")
    for rel, own in owners.items():
        for index, text in own.not_here:
            where = f"{rel}:{index + 1}"
            for clause, target in _not_here_entries(text):
                if target is None:
                    findings.append(f"{where}: Not here entry «{clause}» names no home — write "
                                    f"`<question>: `<path>``")
                    continue
                path = target.split(CHAIN_SEPARATOR, 1)[0].strip()
                if path in owners:
                    if not _claims(owners[path].phrases, clause):
                        findings.append(f"{where}: «{clause}» is not claimed by the `{OWNS_PREFIX}` "
                                        f"line of {path} — reword it to one of that file's phrases "
                                        f"or add the phrase there")
                    continue
                if not (canon.root / path.rstrip("/")).exists():
                    findings.append(f"{where}: `{path}` (home of «{clause}») does not exist")
                    continue
                external = None
                if path.endswith(".md") and (canon.root / path).is_file():
                    external = _ownership(canon, path)
                if external is not None and external.owns_lines:
                    if not _claims(external.phrases, clause):
                        findings.append(f"{where}: «{clause}» is not claimed by the `{OWNS_PREFIX}` "
                                        f"line of {path}")
                else:
                    notes.append(f"unclaimed external target: {path} (for «{clause}», {where})")
    if findings:
        return Outcome("red", f"{len(findings)} ownership defect(s) in dev/", tuple(findings),
                       tuple(notes))
    return Outcome("green", "", (), tuple(notes))


# --------------------------------------------------------------------------
# kind-coverage
# --------------------------------------------------------------------------

def run_kind_coverage(options: Options) -> Outcome:
    canon = Canon(options.root)
    kinds = read_kinds(canon)
    findings: List[str] = []
    seen: Dict[str, int] = {}
    for kind in kinds:
        key = _normalise_heading(kind.name)
        if key in seen:
            findings.append(f"{MAP_REL}:{kind.line}: kind «{kind.name}» is listed twice")
        seen[key] = kind.line
        if not kind.globs:
            findings.append(f"{MAP_REL}:{kind.line}: kind «{kind.name}» has no glob")
    by_file = file_kinds(canon, kinds)
    matched: Set[str] = set()
    for rel, under in sorted(by_file.items()):
        matched |= {k.name for k in under}
        if not under:
            findings.append(f"{rel}: shipped, under no kind of {MAP_REL} → {KINDS_HEADING} — "
                            f"add it to a kind's globs, or add a kind with its recipe, closure "
                            f"row and router row")
        elif len(under) > 1:
            findings.append(f"{rel}: under {len(under)} kinds ({', '.join(k.name for k in under)}) "
                            f"— narrow the globs so it falls under exactly one")
    for kind in kinds:
        if kind.globs and kind.name not in matched:
            findings.append(f"{MAP_REL}:{kind.line}: kind «{kind.name}» matches no shipped file")
    recipes: Set[str] = set()
    if canon.text(EXTENDING_REL) is not None:
        _, _, heads = _parsed(canon, EXTENDING_REL)
        recipes = {_normalise_heading(text) for _, _, text in heads}
    closure = set(closure_rows(canon))
    router, router_exists = _kind_table_cells(canon, README_REL, None)
    for kind in kinds:
        key = _normalise_heading(kind.name)
        if key not in recipes:
            findings.append(f"{EXTENDING_REL}: no recipe heading for kind «{kind.name}»")
        if key not in closure:
            findings.append(f"{CLOSURE_REL} → {CLOSURE_KINDS_HEADING}: no row for kind "
                            f"«{kind.name}»")
        if key not in router:
            findings.append(f"{README_REL}: no router row for kind «{kind.name}»"
                            + ("" if router_exists else " (the file is missing)"))
    if findings:
        return Outcome("red", f"{len(findings)} kind-coverage gap(s)", tuple(findings))
    return Outcome("green", "", (), (f"{len(by_file)} shipped files under {len(kinds)} kinds, "
                                     f"listed by {canon.shipped_set().listed_by}",))


# --------------------------------------------------------------------------
# review-bijection
# --------------------------------------------------------------------------

def _file_review_none(lines: Sequence[str], layout: MarkdownLayout,
                      heads: Sequence[Tuple[int, int, str]]) -> Optional[Tuple[int, str]]:
    """(line, reason) of a `review: none — <reason>` line in the file's preamble —
    after any frontmatter, before its first `##` heading, outside fences — or None.
    The declaration says the file holds no rule, so no section of it is asked."""
    first = next((index for index, level, _ in heads if level == 2), len(lines))
    start = layout.frontmatter[1] + 2 if layout.frontmatter else 0
    for i in range(start, first):
        if i in layout.in_fence:
            continue
        m = REVIEW_NONE_RE.match(lines[i])
        if m:
            return i, m.group(1)
    return None


def run_review_bijection(options: Options) -> Outcome:
    canon = Canon(options.root)
    if canon.text(REVIEW_REL) is None:
        raise CouldNotRun(f"{REVIEW_REL} is missing — the review checks cannot be read")
    lines, layout, heads = _parsed(canon, REVIEW_REL)
    span = _section_lines(lines, heads, CHECKS_HEADING)
    table = _first_table(lines, layout, span) if span else None
    if table is None:
        raise CouldNotRun(f"{REVIEW_REL} has no `{CHECKS_HEADING}` table")
    columns = _columns(table)
    missing = [c for c in CHECK_COLUMNS if c not in columns]
    if missing:
        raise CouldNotRun(f"{REVIEW_REL} → {CHECKS_HEADING}: the table lacks the column(s) "
                          f"{', '.join(missing)}")
    findings: List[str] = []
    asked: Set[Tuple[str, str]] = set()
    for index, cells in table.rows:
        where = f"{REVIEW_REL}:{index + 1}"
        check = _bare(_cell(cells, columns["id"]))
        spans = _spans(_cell(cells, columns["asks"]))
        if len(spans) != 1:
            findings.append(f"{where}: check {check} — `asks` holds {len(spans)} pointers; "
                            f"it names exactly one `dev/<file> → <heading>`")
            continue
        pointer = parse_pointer(spans[0], canon.tops)
        if pointer is None or not pointer.headings or not pointer.path.startswith(DEV_DIR + "/"):
            findings.append(f"{where}: check {check} asks `{spans[0]}` — not a "
                            f"`dev/<file> → <heading>` pointer into the author canon")
            continue
        why = canon.unresolved(pointer)
        if why:
            findings.append(f"{where}: check {check} asks `{spans[0]}` — {why}")
            continue
        asked.add((pointer.path, _normalise_heading(pointer.headings[-1])))
    for rel in canon.dev_files():
        lines, layout, heads = _parsed(canon, rel)
        declared = _file_review_none(lines, layout, heads)
        if declared is not None:
            index, reason = declared
            if not reason:
                findings.append(f"{rel}:{index + 1}: the file says `review: none` without a "
                                f"reason")
            continue
        for n, (index, level, text) in enumerate(heads):
            if level != 2:
                continue
            number = HEADING_NUMBER_RE.match(text)
            names = {_normalise_heading(text)}
            if number:
                names.add(_normalise_heading(text[number.end():]))
            if any((rel, name) in asked for name in names):
                continue
            end = next((later for later, later_level, _ in heads[n + 1:] if later_level <= 2),
                       len(lines))
            reasons = [REVIEW_NONE_RE.match(lines[j]) for j in range(index + 1, end)
                       if j not in layout.in_fence]
            reasons = [m for m in reasons if m]
            if not reasons:
                findings.append(f"{rel}:{index + 1}: section «{text}» is asked by no check of "
                                f"{REVIEW_REL} and carries no `review: none — <reason>` line")
            elif not reasons[0].group(1):
                findings.append(f"{rel}:{index + 1}: section «{text}» says `review: none` "
                                f"without a reason")
    if findings:
        return Outcome("red", f"{len(findings)} review ↔ rule gap(s)", tuple(findings))
    return Outcome("green")


# --------------------------------------------------------------------------
# hot-facts
# --------------------------------------------------------------------------

def _bullets(lines: Sequence[str], layout: MarkdownLayout,
             span: Tuple[int, int]) -> Tuple[List[Tuple[int, str]], List[Tuple[int, str]]]:
    """(bullets, prose) of the span: (line, text) of every bullet, continuation
    lines joined; and (line, text) of every other non-blank line outside fences
    that is neither a heading nor a label — a line ending in `:` that introduces
    the bullets after it."""
    out: List[Tuple[int, str]] = []
    prose: List[Tuple[int, str]] = []
    for i in range(span[0], span[1]):
        if i in layout.in_fence:
            continue
        m = BULLET_RE.match(lines[i])
        if m:
            out.append((i, m.group(2).strip()))
        elif out and lines[i].strip() and lines[i].startswith((" ", "\t")) \
                and out[-1][0] < i and not HEADING_RE.match(lines[i]):
            out[-1] = (out[-1][0], out[-1][1] + " " + lines[i].strip())
        elif lines[i].strip() and not HEADING_RE.match(lines[i]) \
                and not lines[i].rstrip().endswith(":"):
            prose.append((i, lines[i].strip()))
    return out, prose


def _home_finding(canon: Canon, numbers: Set[str], text: str) -> Optional[str]:
    """Why a hot fact does not end with a resolving home, or None."""
    end = text.rstrip()
    while end and end[-1] in ".)`" + " \t":
        end = end[:-1].rstrip()
    section = HOT_SECTION_HOME_RE.search(end)
    if section:
        return None if section.group(1) in numbers else \
            f"section {section.group(1)} does not exist in {AGENTS_FILE}"
    homes = list(HOT_FILE_HOME_RE.finditer(end))
    if not homes:
        return "names no home — end it with `→ dev/<file>.md` or a contract document " \
               f"`→ {BASE_PREFIX}{CONTRACT_DOCS_DIR_REL_TO_BASE}/<file>.md` (or a heading " \
               "of it), or `→ section 6` for the owner-data rule"
    last = homes[-1]
    rest = end[last.end():]
    heading = None
    if rest.strip():
        m = re.match(rf"^\s*{CHAIN_SEPARATOR}\s*(.+)$", rest)
        if not m:
            return f"the home `{last.group(1)}` does not end the line — words follow it"
        heading = m.group(1).strip()
    pointer = Pointer(last.group(1), headings=(heading,) if heading else ())
    why = canon.unresolved(pointer)
    if why:
        shown = last.group(1) + (f" → {heading}" if heading else "")
        return f"home `{shown}` — {why}"
    return None


def run_hot_facts(options: Options) -> Outcome:
    canon = Canon(options.root)
    text = canon.text(AGENTS_FILE)
    if text is None:
        raise CouldNotRun(f"{AGENTS_FILE} is missing")
    lines = _lines(text)
    layout = markdown_layout(lines)
    heads = _headings(lines, layout)
    numbers = {HEADING_NUMBER_RE.match(t).group(1) for _, level, t in heads
               if level == 2 and HEADING_NUMBER_RE.match(t)}
    findings: List[str] = []
    for name in (AUTHORSHIP_SECTION, HARD_RULES_SECTION):
        span = _section_lines(lines, heads, name)
        if span is None:
            findings.append(f"{AGENTS_FILE}: no `{name.capitalize()}` section")
            continue
        bullets, prose = _bullets(lines, layout, span)
        for index, bullet in bullets:
            why = _home_finding(canon, numbers, bullet)
            if why:
                findings.append(f"{AGENTS_FILE}:{index + 1}: «{bullet[:70]}» — {why}")
        for index, line in prose:
            findings.append(f"{AGENTS_FILE}:{index + 1}: «{line[:70]}» — a prose line among the "
                            f"hot facts, which no home check reads; write it as a bullet ending "
                            f"in its home, or end a line that introduces bullets with `:`")
    first = None
    for i, level, heading in heads:
        number = HEADING_NUMBER_RE.match(heading)
        if level == 2 and number and number.group(1) == MAINTAINER_SECTION_NUMBER:
            first = i
            break
    # The role test of section 1 names maintainer-only paths; they exist in a
    # tree that holds `maintainer/` and are not looked for in one without it —
    # a user's clone or a contributor's fork.
    if canon.holds_maintainer and first is not None:
        end = next((i for i, level, _ in heads if i > first and level <= 2), len(lines))
        for i in range(first + 1, end):
            for span in _spans(lines[i]):
                pointer = parse_pointer(span, canon.tops)
                if pointer is None or pointer.glob or not canon.maintainer_scope(pointer.path):
                    continue
                why = canon.unresolved(pointer)
                if why:
                    findings.append(f"{AGENTS_FILE}:{i + 1}: maintainer pointer "
                                    f"`{pointer.path}` — {why}")
    if findings:
        return Outcome("red", f"{len(findings)} hot fact(s) without a resolving home",
                       tuple(findings))
    return Outcome("green")


# --------------------------------------------------------------------------
# decisions
# --------------------------------------------------------------------------

def run_decisions(options: Options) -> Outcome:
    canon = Canon(options.root)
    if canon.text(DECISIONS_REL) is None:
        raise CouldNotRun(f"{DECISIONS_REL} is missing — the decision log cannot be read")
    lines, layout, heads = _parsed(canon, DECISIONS_REL)
    findings: List[str] = []
    entries: Dict[str, int] = {}
    statuses: List[Tuple[str, int, str]] = []
    decision_heads = [(i, level) for i, level, _ in heads]
    for n, (index, level, text) in enumerate(heads):
        m = DECISION_HEADING_RE.match(lines[index])
        if not m:
            continue
        number = m.group(1)
        ident = f"ADR-{number}"
        if ident in entries:
            findings.append(f"{DECISIONS_REL}:{index + 1}: {ident} is used twice "
                            f"(first at line {entries[ident]}) — a number names one record")
        else:
            entries[ident] = index + 1
        end = next((later for later, later_level in decision_heads if later > index
                    and later_level <= level), len(lines))
        found = [DECISION_STATUS_RE.match(lines[j]) for j in range(index + 1, end)
                 if j not in layout.in_fence]
        found = [f for f in found if f]
        if not found:
            findings.append(f"{DECISIONS_REL}:{index + 1}: {ident} has no `**Status:**` line")
            continue
        statuses.append((ident, index + 1, found[0].group(1)))
    if not entries:
        findings.append(f"{DECISIONS_REL}: no entry parses as `### ADR-NNN: <title>` — a log "
                        f"whose records the rule cannot read is checked by nothing; write each "
                        f"entry under a `###` heading of that form")
    for ident, line, value in statuses:
        m = DECISION_VALUE_RE.fullmatch(value)
        if not m:
            findings.append(f"{DECISIONS_REL}:{line}: {ident} status «{value}» — use `live`, "
                            f"`superseded by ADR-NNN` or `refines ADR-NNN`")
            continue
        target = m.group(1) or m.group(2)
        if target and f"ADR-{target}" not in entries:
            findings.append(f"{DECISIONS_REL}:{line}: {ident} names ADR-{target}, which has no entry")
    for rel in canon.dev_files():
        if rel.rsplit("/", 1)[-1] in DECISION_CITING_FILES:
            continue
        text = canon.text(rel) or ""
        for index, line_text in enumerate(_lines(text)):
            for token in DECISION_TOKEN_RE.findall(line_text):
                findings.append(f"{rel}:{index + 1}: cites {token} — an operational file states "
                                f"the rule; the reasoning stays in {DECISIONS_REL}")
    if findings:
        return Outcome("red", f"{len(findings)} decision-log defect(s)", tuple(findings))
    return Outcome("green", "", (), (f"{len(entries)} decision entries",))


# --------------------------------------------------------------------------
# write-zones
# --------------------------------------------------------------------------

def _load_module(name: str, path: Path):
    import importlib.util  # noqa: PLC0415

    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise CouldNotRun(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run_write_zones(options: Options) -> Outcome:
    """Each zone asked through its own module's function: the owner space of
    `lib.ownership`, the tick classifier, and the roles write allowlist."""
    root = options.root
    canon = Canon(root)
    probes = sorted({DEV_DIR + "/"} | set(canon.dev_files()))
    findings: List[str] = []
    from lib import ownership  # noqa: PLC0415

    for rel in probes:
        try:
            if ownership.in_owner_space(rel, root):
                findings.append(f"{rel}: lib.ownership.in_owner_space calls it the owner's — an "
                                f"unattended run may write it")
        except ValueError as exc:   # ManifestTieError
            findings.append(f"{rel}: the manifest gives two answers ({exc})")
    scripts = ENGINE_ROOT / "scripts"
    try:
        classifier = _load_module("_canon_classify_paths", scripts / "scheduler" / "_classify_paths.py")
    except Exception as exc:  # noqa: BLE001
        raise CouldNotRun(f"the tick classifier cannot be loaded: {exc}") from exc
    base_prefix = canon.base + "/"
    for rel in probes:
        if classifier.is_owner(rel, base_prefix, root):
            findings.append(f"{rel}: the tick classifier (_classify_paths.is_owner) stages it as "
                            f"owner data")
    pipeline = ENGINE_ROOT / BASE_PREFIX.rstrip("/") / "_system" / "scripts"
    if str(pipeline) not in sys.path:
        sys.path.insert(0, str(pipeline))
    try:
        roles_config = _load_module("_canon_roles_config", pipeline / "roles_config.py")
    except Exception as exc:  # noqa: BLE001 — a missing dependency, a broken module
        raise CouldNotRun(f"the roles write allowlist (roles_config) cannot be loaded: "
                          f"{type(exc).__name__}: {exc}") from exc
    base = root / canon.base
    role_file = base / "_system" / "roles" / "canon-check" / "role.md"
    sugar = [roles_config.WritePrefix(path=roles_config.state_prefix_for(base, "canon-check")),
             roles_config.WritePrefix(path=roles_config.inbox_prefix(base), flat=True)]
    for rel in probes:
        if any(prefix.covers(rel.rstrip("/")) for prefix in sugar):
            findings.append(f"{rel}: a role's default write zone covers it")
        try:
            roles_config._validate_explicit_prefix(role_file, base, rel)
        except roles_config.RoleConfigError:
            continue
        findings.append(f"{rel}: the roles write allowlist accepts it as a `writes` entry "
                        f"(roles_config._validate_explicit_prefix)")
    if findings:
        return Outcome("red", f"{len(findings)} way(s) an unattended run may write dev/",
                       tuple(findings))
    return Outcome("green", "", (), (f"{len(probes)} dev/ paths outside every unattended write zone",))


# --------------------------------------------------------------------------
# docs-reachable (run by check_composition.py; the reading lives here with the kinds)
# --------------------------------------------------------------------------

DOC_ROOTS = (README_REL, MAP_REL)
PLAIN_PATH_RE = re.compile(r"(?<![\w./-])([\w.-]+(?:/[\w.-]+)+/?)")
MARKDOWN_LINK_RE = re.compile(r"\]\(([^)\s#]+)(?:#[^)\s]*)?\)")


def unreachable_docs(root: Path) -> Tuple[List[str], int]:
    """(engine docs no root reaches, engine doc count). An engine doc is a shipped
    file of a kind marked `doc`; it is reached when named — by its path or a
    Markdown link — in `dev/README.md`, `dev/map.md`, or a doc reached from them.
    Neither a glob nor a directory (a code span ending `/`) is a pointer to a doc:
    the part-kind table names `docs/` and `dev/` as homes, so a directory would
    reach every new doc by construction, whether or not any reader is sent to it."""
    canon = Canon(root)
    kinds = read_kinds(canon)
    shipped = canon.shipped()
    docs: Dict[str, Tuple[str, ...]] = {}
    for rel, under in file_kinds(canon, kinds).items():
        if any(k.doc for k in under):
            docs[rel] = _names_of(rel, shipped[rel])
    by_name: Dict[str, str] = {}
    for rel, names in docs.items():
        for name in names:
            by_name[name] = rel
    reached: Set[str] = set()
    queue = [rel for rel in DOC_ROOTS if canon.text(rel) is not None]
    visited: Set[str] = set()
    while queue:
        rel = queue.pop()
        if rel in visited:
            continue
        visited.add(rel)
        text = canon.text(rel) or ""
        named: Set[str] = set()
        for line in _lines(text):
            for span in _spans(line):
                token = span.strip().split(" ", 1)[0]
                token = token.split(CHAIN_SEPARATOR, 1)[0].strip()
                if "*" in token or token.endswith("/"):
                    continue
                named.add(token)
            named |= {m.group(1).rstrip(".") for m in PLAIN_PATH_RE.finditer(line)
                      if not m.group(1).endswith("/")}
            for target in MARKDOWN_LINK_RE.findall(line):
                if "://" in target:
                    continue
                named.add(posixpath.normpath(posixpath.join(posixpath.dirname(rel), target)))
        for name in named:
            doc = by_name.get(name)
            if doc and doc not in reached:
                reached.add(doc)
                queue.append(doc)
    missing = sorted(set(docs) - reached - set(DOC_ROOTS))
    return missing, len(docs)


# --------------------------------------------------------------------------
# what a change touches: kinds, closure rows, router rows, co-movers
# (read by `verify --pr-draft` and verify's `co-movers` and `weakening` prints)
# --------------------------------------------------------------------------

CHANGE_DESCRIPTION_HEADING = "The change description"
CHANGE_LINE_PREFIXES = ("Engine canon:", "dev rows:", "Proof:")
VERIFICATION_REL = f"{DEV_DIR}/verification.md"
PROOF_HEADING = "Which proof a change needs"
PROOF_COLUMNS = ("proof", "kinds")
_TEST_PATH_RE = re.compile(r"(^|/)tests/")


@dataclass
class ChangeMap:
    kinds: Dict[str, List[str]]                  # kind → changed paths under it
    unmapped: List[str]                          # changed paths under no kind
    closure: Dict[str, str]                      # kind → its closure row text
    routers: List[Tuple[str, str]]               # (router row, kind)
    not_moved: Dict[str, List[str]]              # kind → listed co-movers that did not move
    formats: Dict[str, str]                      # line prefix → the format closure.md owns


def change_description_formats(canon: Canon) -> Dict[str, str]:
    """The change-description lines as `dev/closure.md → The change
    description` writes them (code spans opening with each prefix)."""
    out: Dict[str, str] = {}
    if canon.text(CLOSURE_REL) is None:
        return out
    lines, layout, heads = _parsed(canon, CLOSURE_REL)
    span = _section_lines(lines, heads, CHANGE_DESCRIPTION_HEADING)
    if span is None:
        return out
    for i in range(*span):
        if i in layout.in_fence:
            continue
        for text in _spans(lines[i]):
            for prefix in CHANGE_LINE_PREFIXES:
                if text.strip().startswith(prefix):
                    out.setdefault(prefix, text.strip())
    return out


def change_map(root: Path, paths: Iterable[str]) -> ChangeMap:
    """Map changed root-relative paths to the part kinds of `dev/map.md`, their
    closure rows, the router rows of `dev/README.md` naming those kinds, and the
    co-movers a closure row names that are not among the changed paths."""
    canon = Canon(root)
    kinds = read_kinds(canon)
    changed = sorted(set(paths))
    compiled = [(kind, [glob_regex(g) for g in kind.globs]) for kind in kinds]
    touched: Dict[str, List[str]] = {}
    unmapped: List[str] = []
    for path in changed:
        under = [kind.name for kind, rxs in compiled if any(rx.match(path) for rx in rxs)]
        if not under:
            unmapped.append(path)
        for name in under:
            touched.setdefault(name, []).append(path)
    rows = closure_rows(canon)
    closure = {name: rows.get(_normalise_heading(name), "") for name in touched}
    not_moved: Dict[str, List[str]] = {}
    for name, text in closure.items():
        missing = []
        for span in _spans(text):
            pointer = parse_pointer(span, canon.tops)
            if pointer is None or pointer.glob:
                continue
            target = pointer.path
            moved = any(path == target or (target.endswith("/") and path.startswith(target))
                        for path in changed)
            if not moved and target not in missing:
                missing.append(target)
        if missing:
            not_moved[name] = missing
    return ChangeMap(touched, unmapped, closure, router_rows(canon, touched), not_moved,
                     change_description_formats(canon))


def suggested_proofs(root: Path, kinds: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Proof (the first code span of its cell) → the touched kinds whose row of
    `dev/verification.md → Which proof a change needs` names it, in the table's order.
    A kind touched only by its tests suggests nothing: nobody but the suite meets a test.
    CouldNotRun when the table cannot be read or names a kind the map does not hold: an
    empty answer reads as "tests are enough", so it is given only when that is so."""
    canon = Canon(root)
    where = f"{VERIFICATION_REL} → {PROOF_HEADING}"
    if canon.text(VERIFICATION_REL) is None:
        raise CouldNotRun(f"{VERIFICATION_REL} is missing — the proofs cannot be read")
    lines, layout, heads = _parsed(canon, VERIFICATION_REL)
    span = _section_lines(lines, heads, PROOF_HEADING)
    table = _first_table(lines, layout, span) if span is not None else None
    if table is None:
        raise CouldNotRun(f"{where}: no such section, or it holds no table")
    columns = _columns(table)
    if any(name not in columns for name in PROOF_COLUMNS):
        raise CouldNotRun(f"{where}: the table lacks a column of {' | '.join(PROOF_COLUMNS)}")
    known = {_normalise_heading(kind.name) for kind in read_kinds(canon)}
    touched = {_normalise_heading(name): name for name, paths in kinds.items()
               if not all(_TEST_PATH_RE.search(path) for path in paths)}
    out: Dict[str, List[str]] = {}
    for index, cells in table.rows:
        proof = next(iter(_spans(_cell(cells, columns["proof"]))), "").strip()
        if not proof:
            raise CouldNotRun(f"{VERIFICATION_REL}:{index + 1}: the row names no proof in backticks")
        for name in _bare(_cell(cells, columns["kinds"])).split(","):
            key = _normalise_heading(name.strip())
            if key not in known:
                raise CouldNotRun(f"{VERIFICATION_REL}:{index + 1}: no kind «{name.strip()}» in "
                                  f"{MAP_REL} → {KINDS_HEADING}")
            if key in touched:
                out.setdefault(proof, []).append(touched[key])
    return out


def canon_parts(tree: Path) -> Optional[Dict[str, Set[str]]]:
    """The named parts of the author canon a change can weaken by removing them:
    review checks (ids), router rows (first cells) and recipes (`###` headings of
    `dev/extending.md`). None when the tree holds no `dev/`."""
    if not (tree / DEV_DIR).is_dir():
        return None

    def parsed(rel: str):
        path = tree / rel
        text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        lines = _lines(text)
        layout = markdown_layout(lines)
        return lines, layout, _headings(lines, layout)

    parts: Dict[str, Set[str]] = {"review checks": set(), "router rows": set(), "recipes": set()}
    lines, layout, heads = parsed(REVIEW_REL)
    span = _section_lines(lines, heads, CHECKS_HEADING)
    table = _first_table(lines, layout, span) if span else None
    if table is not None and "id" in _columns(table):
        column = _columns(table)["id"]
        parts["review checks"] = {_bare(_cell(row, column)) for _, row in table.rows} - {""}
    lines, layout, _ = parsed(README_REL)
    for table in markdown_tables(lines, layout.in_fence):
        parts["router rows"] |= {_bare(_cell(row, 0)) for _, row in table.rows} - {""}
    _, _, heads = parsed(EXTENDING_REL)
    parts["recipes"] = {text for _, level, text in heads if level >= 3}
    return parts


# --------------------------------------------------------------------------
# --resolve FILE
# --------------------------------------------------------------------------

def resolve_file(root: Path, target: Path) -> int:
    """Print every unresolved pointer in an arbitrary Markdown file; 0 / 1 / 2."""
    try:
        text = target.read_bytes().decode("utf-8", "replace")
    except OSError as exc:
        print(f"check_canon: could not run: cannot read {target}: {exc.strerror or exc}",
              file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    try:
        canon = Canon(root)
    except CouldNotRun as exc:
        print(f"check_canon: could not run: {exc}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    lines = _lines(text)
    layout = markdown_layout(lines)
    dead = checked = 0
    for index, line in enumerate(lines):
        if index in layout.in_fence:
            continue
        for span in _spans(line):
            pointer = parse_pointer(span, canon.tops)
            if pointer is None:
                continue
            checked += 1
            why = canon.unresolved(pointer)
            if why:
                dead += 1
                print(f"{target}:{index + 1}: `{span.strip()}` — {why}")
    print(f"resolve: {checked} pointer(s), {dead} unresolved")
    return EXIT_RED if dead else EXIT_GREEN


# --------------------------------------------------------------------------
# the table and the runner
# --------------------------------------------------------------------------

RULES: Tuple[Rule, ...] = (
    Rule("glossary", "banned synonyms absent outside history, the glossary table and "
         "declared parsed sites", "active", 1, run_glossary),
    Rule("contract-anchors", "every pointer into a contract document resolves to a heading",
         "active", 1, run_contract_anchors),
    Rule("one-entry", "AGENTS.md is the one entry: nothing ships or names another", "active", 5,
         run_one_entry),
    Rule("codex-chain", "the Codex AGENTS chain stays within 32 768 bytes", "active", 1,
         run_codex_chain),
    Rule("dev-references", "every path, `file → heading` pointer and `python3 scripts/…` "
         "command named in dev/ exists; a maintainer-only path stands only in maintainer text",
         "active", 2, run_dev_references),
    Rule("owns-not-here", "every `Not here → X` is claimed back by X's `Owns`; no `Owns` "
         "phrase is claimed twice", "active", 2, run_owns_not_here),
    Rule("kind-coverage", "every shipped path falls under exactly one kind of the map, with "
         "its recipe, closure row and router row", "active", 2, run_kind_coverage),
    Rule("review-bijection", "every review check names a live dev/ section; every rule "
         "section is asked or says why not", "active", 2, run_review_bijection),
    Rule("hot-facts", "each Authorship fact and hard rule of AGENTS.md ends with a resolving "
         "home", "active", 2, run_hot_facts),
    Rule("decisions", "decision entries carry a valid status, resolve and are unique; "
         "operational dev/ files cite none", "active", 2, run_decisions),
    Rule("write-zones", "dev/ lies outside every unattended write zone", "active", 2,
         run_write_zones),
)


def _select(spec: Optional[str]) -> List[Rule]:
    by_id = {rule.id: rule for rule in RULES}
    if spec is None:
        return list(RULES)
    wanted = [part.strip() for part in spec.split(",") if part.strip()]
    unknown = [rule_id for rule_id in wanted if rule_id not in by_id]
    if unknown or not wanted:
        raise CouldNotRun(f"unknown rule id(s): {', '.join(unknown) or '(none given)'} — "
                          f"known: {', '.join(by_id)}")
    return [by_id[rule_id] for rule_id in wanted]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check the canon: glossary vocabulary, contract anchors, Codex chain.")
    parser.add_argument("--root", type=Path, default=ENGINE_ROOT,
                        help="the tree to check (default: this script's repository)")
    parser.add_argument("--rule", help="comma-separated rule ids (default: every active rule)")
    parser.add_argument("--report", action="store_true",
                        help="glossary: also count exempt hits per kind")
    parser.add_argument("--local", action="store_true",
                        help="codex-chain: also print the chain with untracked override files")
    parser.add_argument("--resolve", type=Path, metavar="FILE",
                        help="print every unresolved pointer in FILE (any Markdown file); "
                             "runs no rule")
    args = parser.parse_args(argv)

    if args.resolve is not None:
        return resolve_file(args.root.resolve(), args.resolve)

    try:
        rules = _select(args.rule)
    except CouldNotRun as exc:
        print(f"check_canon: could not run: {exc}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN
    options = Options(args.root.resolve(), args.report, args.local)

    red = could_not_run = False
    for rule in rules:
        if rule.status != "active" or rule.run is None:
            print(f"{rule.id}  pending (PR {rule.pr}) — {rule.title}")
            continue
        try:
            outcome = rule.run(options)
        except (CouldNotRun, TreeError) as exc:
            outcome = Outcome("could_not_run", " ".join(str(exc).split()))
        except OSError as exc:   # a path the rule had to read and could not
            outcome = Outcome("could_not_run",
                              f"cannot read {exc.filename}: {exc.strerror or exc}")
        if outcome.status == "green":
            print(f"{rule.id}: ok")
        elif outcome.status == "red":
            red = True
            print(f"{rule.id}: RED — {outcome.reason}")
            for finding in outcome.findings:
                print(finding)
        else:
            could_not_run = True
            print(f"{rule.id}: could not run: {outcome.reason}", file=sys.stderr)
        for note in outcome.notes:
            print(f"  {note}")
    if red:
        return EXIT_RED
    if could_not_run:
        return EXIT_COULD_NOT_RUN
    return EXIT_GREEN


if __name__ == "__main__":
    configure_std_streams()
    sys.exit(main())
