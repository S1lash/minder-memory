"""Tests for scripts/check_canon.py — the canon check (PR 1 and PR 2 rules).

PR 1 activates three rules of `check_canon.py` and lists the rest as pending
(PRE-FLIGHT PR1-D5, PR1-D6; SDD §5.3.3, §5.9, §8.3):

- `glossary` — every banned synonym of a `dev/glossary.md` row is absent from
  the shipped files and `dev/`, except at exactly three kinds of place: the
  glossary's own table rows; the immutable-history spans its header declares
  (`docs/CHANGELOG.md` entries of releases up to 1.6.2); and the parsed sites a
  row declares for a registered vocabulary value equal to a banned word (the
  audience tag: `audience-field`, `audience-registry`,
  `audience-vocabulary-code`, `audience-parser-test`). Sites are structural:
  prose, comments and docstrings stay banned even inside backticks.
- `contract-anchors` — a reference into a contract document (`§n.m`,
  `Doc → Heading`, `Doc «Heading»`) resolves to a heading of that document; a
  reference qualified as living in another repository is dead.
- `codex-chain` — for every tracked directory, the bytes of
  (`AGENTS.override.md` if present, else `AGENTS.md`) summed from the git root
  down to it stay within 32 768.

Coverage:
- each parsed site kind is allowed; prose, singular, capitalised, code-span,
  comment, docstring and stray-literal uses are red
- CHANGELOG entries <= the header's release are exempt; `Unreleased`, a later
  release, the preamble and a non-release `##` section are red
- the glossary's own table rows are exempt; its prose is not; a banned term
  equal to its own row's term is red; sites come from the row's declaration
- contract-anchor forms, each with an accepting sibling for a live anchor
- the chain is summed in bytes, an override replaces its sibling, the limit is
  inclusive, `--local` adds untracked override files
- the rule table: ten active rules — three from PR 1, seven from PR 2 (the
  PR 2 rules, `--resolve` and `docs-reachable` are pinned in the PR 2 section
  at the end of this file, with their own interface resolutions)
- exit codes per the PR1-D1 result protocol: 0 green, 1 red, 2 could not run
- the real tree: the sweep's end state (AC4), 0 dead anchors (AC8), the chain
  within budget (AC9)

The banned words never appear literally in this file: this file ships, so the
glossary rule scans it. Every fixture builds them at run time from fragments.

Interface resolutions (recorded in PRE-FLIGHT PR1-D5, "Resolutions during G5
test authoring"):
- `python3 scripts/check_canon.py [--root PATH] [--rule ID[,ID]] [--report]
  [--local]`. `--root` names the tree (default: the repository holding the
  script). With no `--rule`, every active rule runs and every pending row is
  printed on its own line as `<id> … pending (PR 2)`.
- The rule table is `RULES`: rows with `id`, `status` (`active` / `pending`)
  and `pr`, read as attributes or mapping keys.
- A finding is printed as `<path>:<line>` (path relative to the root, POSIX
  separators). Only non-exempt hits are printed this way.
- `--report` (glossary) also prints one line per exemption kind, each kind
  always present: `exempt <kind>: <n>` for `history`, `glossary`,
  `audience-field`, `audience-registry`, `audience-vocabulary-code`,
  `audience-parser-test`; and `non-exempt: <n>`. Counts are hits, not lines.
- The glossary corpus is every shipped file (manifest precedence,
  `scan_targets` with no suffix filter) plus every file under `dev/` whether
  the manifest names it or not; a file with a NUL byte in its first 8 KiB is
  binary and skipped. The SDD acceptance is `grep -rniwE` over shipped paths,
  and `.gitattributes` (no suffix) carries a hit today.
- Matching is whole-word and case-insensitive (`friendly`, `friendship` and
  `befriended` are not hits). Only the lowercase plural sits at a site.
- `audience-field` in Markdown text covers an `audience_tags=[…]` /
  `audience_tags: […]` assignment of bare identifiers, and the `Tag` column of a
  table whose nearest preceding non-blank line outside the table names the key
  `audience_tags`. Other columns of that table stay banned.
- `audience-parser-test` applies in a module whose basename is `test_*.py`.
- `audience-registry` applies only in `zettelkasten/_system/registries/
  AUDIENCES.template.md` and the live `AUDIENCES.md`: the key cells of the
  canonical-tag table and code spans whose words are all canonical tags, alone,
  bracketed, or joined by set operators. The description cells are prose.
- A missing `dev/glossary.md` makes `glossary` could-not-run (exit 2), never
  green. An unknown `--rule` id exits 2.
- A `--root` that is not a git work tree (release's assembled skeleton) is
  checked, never refused: the file set is every file under the root except
  `.git/`, and every rule runs on it.
- Contract-doc names: the file name with or without `.md`, optionally inside
  backticks; `manifest-schema/README.md` only with its `manifest-schema/`
  prefix; the alias `doctrine` names `ENGINE_DOCTRINE.md`. A `§n.m` number is
  compared as a whole: `§4.1` does not resolve to `4.10` or `4.1.5`. A
  reference is qualified as being in another repository when its line says
  `in the <name> repo` or `in the <name> repository`.
- `codex-chain` prints the maximum chain in bytes as plain digits; with
  `--local` it also prints the maximum including untracked
  `AGENTS.override.md` files on disk — a print only, never the exit code.
- A Markdown table listing the audience vocabulary under a label that is not
  on the nearest preceding non-blank line is a restatement of the AUDIENCES
  registry, not a site; it is replaced by a pointer to the registry.
"""

from __future__ import annotations

import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[4]
SCRIPT = _REPO / "scripts" / "check_canon.py"

# The banned words, assembled so this file carries none of them literally.
F = "fri" + "ends"          # plural — also the audience-tag value
F1 = "fri" + "end"          # singular
FC = "Fri" + "ends"         # capitalised
FU = F.upper()

SITE_KINDS = (
    "audience-field",
    "audience-registry",
    "audience-vocabulary-code",
    "audience-parser-test",
)
REPORT_KINDS = ("history", "glossary") + SITE_KINDS

CHAIN_LIMIT = 32 * 1024


# --------------------------------------------------------------------------
# fixture tree
# --------------------------------------------------------------------------

MANIFEST = """\
engine:
  - .engine-manifest.yml
  - .gitattributes
  - AGENTS.md
  - dev/
  - docs/
  - scripts/
  - integrations/
  - zettelkasten/_system/docs/
  - zettelkasten/_system/scripts/
  - zettelkasten/5_meta/PROCESSING_PRINCIPLES.md
  - zettelkasten/5_meta/CONCEPT.md
  - zettelkasten/0_constitution/CONSTITUTION.md
template:
  - zettelkasten/_system/registries/AUDIENCES.template.md
exclude:
  - notes/
  - docs/private/
"""

AUDIENCES_REL = "zettelkasten/_system/registries/AUDIENCES.template.md"
COMMON_REL = "zettelkasten/_system/scripts/_common.py"
GLOSSARY_REL = "dev/glossary.md"
CHANGELOG_REL = "docs/CHANGELOG.md"


def _glossary(*, through: str = "1.6.2", user_banned: str | None = None,
              tag_sites: str | None = None, prose: str = "") -> str:
    """`dev/glossary.md` as PR1-D6 writes it, with knobs for the red cases."""
    if user_banned is None:
        user_banned = f"{F1}, {F}"
    if tag_sites is None:
        tag_sites = ", ".join(f"`{kind}`" for kind in SITE_KINDS) + \
            " (each defined and parsed by `scripts/check_canon.py`)"
    return f"""\
---
registry:
  identity: term — the first column of the Terms table
  writers: an engine PR that changes the canon's vocabulary; the review reads the whole row
  readers: [scripts/check_canon.py]
  completeness: closed
  checked_by: scripts/check_canon.py — rule glossary
glossary:
  # Immutable history: text written before a term was banned. A detector cannot tell a new
  # quotation from history, so nothing else is exempt. Adding a location is a reviewed edit here.
  exempt_history:
    - path: docs/CHANGELOG.md
      release_entries_through: "{through}"
---

# Glossary

Owns: what each thing in this engine is called, and which words must not stand in for it.
{prose}
| Term | Means | Banned synonyms | Exempt sites |
|---|---|---|---|
| user | a person who runs their own clone of the engine; the owner of that clone | {user_banned} | — |
| `{F}` | an audience-tag value — one of the canonical values of the AUDIENCES registry; content the owner would share with their chosen close circle | — | {tag_sites} |
"""


def _audiences(extra: str = "") -> str:
    """A minimal AUDIENCES template: canonical table, tag spans, all exempt."""
    return f"""\
# Audiences

A note can be `origin=work, audience_tags=[{F}], is_sensitive=false`.

### The canonical five

| Tag | Meaning | What distinguishes it |
|---|---|---|
| `family` | The owner's immediate family circle | Kinship-bound. |
| `{F}` | The owner's chosen close circle | Voluntary chosen relationships. |
| `work` | Current work team | Bounded by current employment. |
| `professional-network` | Broader career relationships | Public-professional voice. |
| `world` | Public broadcast | Anyone. |

`world ⊃ {F} ⊃ family` looks plausible but is wrong in practice.
A choice — `[work, {F}]` says "I want both circles, separately".
Send it to the people tagged `{F}`.
{extra}"""


COMMON = f"""\
AUDIENCE_CANONICAL: frozenset[str] = frozenset({{
    "family", "{F}", "work", "professional-network", "world",
}})
"""


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True, check=True,
    ).stdout


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_bytes(data.encode("utf-8"))


def _tree(tmp_path: Path, files: dict | None = None, *, base: bool = True,
          git: bool = True, untracked: dict | None = None) -> Path:
    """A fixture tree: the base files, then `files` ({rel: text|bytes|None}).

    A `None` value removes a base file. Everything in `files` is committed;
    `untracked` is written after the commit.
    """
    root = (tmp_path / "tree").resolve()
    root.mkdir(parents=True)
    content: dict = {}
    if base:
        content.update({
            ".engine-manifest.yml": MANIFEST,
            "AGENTS.md": "# Agents\n",
            GLOSSARY_REL: _glossary(),
            AUDIENCES_REL: _audiences(),
            COMMON_REL: COMMON,
        })
    content.update(files or {})
    for rel, data in content.items():
        if data is not None:
            _write(root / rel, data)
    if git:
        _git(root.parent, "init", "--quiet", str(root))
        _git(root, "config", "user.email", "canon@test")
        _git(root, "config", "user.name", "canon")
        _git(root, "config", "core.autocrlf", "false")
        _git(root, "add", "-A")
        _git(root, "commit", "--quiet", "--allow-empty", "-m", "seed")
    for rel, data in (untracked or {}).items():
        _write(root / rel, data)
    return root


def _require_script() -> None:
    if not SCRIPT.is_file():
        pytest.fail("scripts/check_canon.py does not exist yet (PR1-D5, group G5)")


def _run(root: Path, *args: str) -> subprocess.CompletedProcess:
    _require_script()
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root), *args],
        capture_output=True, encoding="utf-8", errors="replace",
        env=dict(os.environ), timeout=300,
    )


def _out(proc: subprocess.CompletedProcess) -> str:
    return (proc.stdout or "") + (proc.stderr or "")


def _reported_lines(proc: subprocess.CompletedProcess, rel: str) -> set[int]:
    pattern = re.compile(r"(?<![\w./-])" + re.escape(rel) + r":(\d+)(?!\d)")
    return {int(m) for m in pattern.findall(_out(proc))}


def _assert_exit(proc: subprocess.CompletedProcess, code: int) -> None:
    assert proc.returncode == code, (
        f"expected exit {code}, got {proc.returncode}\n--- output ---\n{_out(proc)}"
    )


def _assert_glossary(root: Path, rel: str, red_lines: set[int]) -> subprocess.CompletedProcess:
    proc = _run(root, "--rule", "glossary")
    _assert_exit(proc, 1 if red_lines else 0)
    assert _reported_lines(proc, rel) == red_lines, _out(proc)
    return proc


def _report_counts(proc: subprocess.CompletedProcess) -> tuple[dict, int | None]:
    out = _out(proc)
    kinds = {k: int(n) for k, n in re.findall(
        r"^\s*exempt\s+([a-z-]+)\s*:\s*(\d+)\s*$", out, re.M)}
    m = re.search(r"^\s*non-exempt\s*:\s*(\d+)\s*$", out, re.M)
    return kinds, (int(m.group(1)) if m else None)


def _field(row, name: str):
    if isinstance(row, dict):
        return row[name]
    return getattr(row, name)


def _load_module():
    _require_script()
    sys.path.insert(0, str(_REPO / "scripts"))
    try:
        import importlib
        return importlib.import_module("check_canon")
    finally:
        sys.path.pop(0)


# --------------------------------------------------------------------------
# glossary — the clean base and the corpus
# --------------------------------------------------------------------------

def test_base_fixture_is_green(tmp_path):
    """Every base file holds the tag only at a site or in the glossary table."""
    root = _tree(tmp_path)
    proc = _run(root, "--rule", "glossary")
    _assert_exit(proc, 0)


@pytest.mark.parametrize("line", [
    "Tell your {F} about it.",                 # plural, prose
    "Run it on a {F1}'s clone.",                # singular possessive
    "{FC} running older versions keep working.",  # capitalised
    "LOUD: {FU} ONLY.",                         # upper case
    "Share it with `{F}` first.",               # code span in prose
    "A {F1}-facing setup.",                     # hyphenated compound
    'He said "{F}" twice.',                     # quoted literal in prose
])
def test_prose_use_is_red(tmp_path, line):
    text = "# Doc\n\n" + line.format(F=F, F1=F1, FC=FC, FU=FU) + "\n"
    root = _tree(tmp_path, {"docs/prose.md": text})
    _assert_glossary(root, "docs/prose.md", {3})


def test_word_parts_are_not_hits(tmp_path):
    text = (f"A {F1}ly tone.\n"
            f"A {F1}ship lasts.\n"
            f"He be{F1}ed them.\n")
    root = _tree(tmp_path, {"docs/parts.md": text})
    _assert_glossary(root, "docs/parts.md", set())


def test_unshipped_file_is_not_scanned(tmp_path):
    root = _tree(tmp_path, {
        "notes/private.md": f"Tell your {F}.\n",            # under exclude:
        "docs/private/draft.md": f"Tell your {F}.\n",       # exclude nested in engine docs/
        "loose/elsewhere.md": f"Tell your {F}.\n",          # in no section
    })
    proc = _run(root, "--rule", "glossary")
    _assert_exit(proc, 0)


def test_dev_is_scanned_even_without_a_manifest_entry(tmp_path):
    manifest = MANIFEST.replace("  - dev/\n", "")
    root = _tree(tmp_path, {
        ".engine-manifest.yml": manifest,
        "dev/notes.md": f"# Notes\n\nTell your {F}.\n",
    })
    _assert_glossary(root, "dev/notes.md", {3})


def test_suffixless_shipped_file_is_scanned(tmp_path):
    text = f"*.sh text eol=lf    # so Windows {F} get LF\n"
    root = _tree(tmp_path, {".gitattributes": text})
    _assert_glossary(root, ".gitattributes", {1})


def test_binary_shipped_file_is_skipped(tmp_path):
    blob = b"\x00\x01binary " + F.encode() + b" payload\n"
    root = _tree(tmp_path, {"docs/blob.bin": blob})
    proc = _run(root, "--rule", "glossary")
    _assert_exit(proc, 0)


# --------------------------------------------------------------------------
# glossary — audience-field
# --------------------------------------------------------------------------

def test_frontmatter_audience_tags_flow_list_is_allowed(tmp_path):
    text = f"---\ntitle: x\naudience_tags: [{F}, work]\n---\n\nBody.\n"
    root = _tree(tmp_path, {"docs/note.md": text})
    _assert_glossary(root, "docs/note.md", set())


def test_frontmatter_audience_tags_block_list_is_allowed(tmp_path):
    text = f"---\ntitle: x\naudience_tags:\n  - {F}\n  - work\n---\n\nBody.\n"
    root = _tree(tmp_path, {"docs/note.md": text})
    _assert_glossary(root, "docs/note.md", set())


def test_frontmatter_other_key_is_red(tmp_path):
    text = f"---\ntitle: x\ntags: [{F}]\n---\n\nBody.\n"
    root = _tree(tmp_path, {"docs/note.md": text})
    _assert_glossary(root, "docs/note.md", {3})


@pytest.mark.parametrize("value", [F1, FC])
def test_frontmatter_singular_or_capitalised_is_red(tmp_path, value):
    text = f"---\naudience_tags: [{value}]\n---\n"
    root = _tree(tmp_path, {"docs/note.md": text})
    _assert_glossary(root, "docs/note.md", {2})


def test_yaml_file_audience_tags_allowed_other_key_and_comment_red(tmp_path):
    text = (f"audience_tags: [{F}]\n"
            f"circle: {F}\n"
            f"# share with {F}\n")
    root = _tree(tmp_path, {"docs/sample.yml": text})
    _assert_glossary(root, "docs/sample.yml", {2, 3})


def test_json_audience_tags_allowed_other_key_red(tmp_path):
    text = ('{\n'
            f'  "audience_tags": ["{F}"],\n'
            f'  "circle": "{F}"\n'
            '}\n')
    root = _tree(tmp_path, {"docs/sample.json": text})
    _assert_glossary(root, "docs/sample.json", {3})


def test_fenced_yaml_block_audience_tags_allowed(tmp_path):
    text = ("# Example\n"
            "\n"
            "```yaml\n"
            f"audience_tags: [{F}]\n"
            f"circle: {F}\n"
            "```\n")
    root = _tree(tmp_path, {"docs/example.md": text})
    _assert_glossary(root, "docs/example.md", {5})


def test_python_dict_keyed_audience_tags_allowed(tmp_path):
    text = (f'RECORD = {{"audience_tags": ["work", "{F}"]}}\n'
            f'LABEL = "{F}"\n')
    root = _tree(tmp_path, {"scripts/emit.py": text})
    _assert_glossary(root, "scripts/emit.py", {2})


def test_markdown_inline_assignment_allowed(tmp_path):
    text = (f"A note can be `origin=work, audience_tags=[{F}], is_sensitive=false`.\n"
            f"Or plainly audience_tags: [{F}, work] in running text.\n"
            f"Tagged circles=[{F}] are not the audience field.\n")
    root = _tree(tmp_path, {"docs/inline.md": text})
    _assert_glossary(root, "docs/inline.md", {3})


def test_assignment_table_tag_column_allowed_other_column_red(tmp_path):
    text = ("**`audience_tags` (list, conservative):**\n"
            "\n"
            "| Tag | Trigger |\n"
            "|---|---|\n"
            "| `[work]` | Shared with the work team. |\n"
            f"| `[{F}]` | Framed for the close circle. |\n"
            f"| `[family]` | Not for {F}. |\n")
    root = _tree(tmp_path, {"integrations/skill/SKILL.md": text})
    _assert_glossary(root, "integrations/skill/SKILL.md", {7})


def test_table_not_introduced_by_audience_tags_is_red(tmp_path):
    text = ("**`tags` (list):**\n"
            "\n"
            "| Tag | Trigger |\n"
            "|---|---|\n"
            f"| `[{F}]` | Framed for the close circle. |\n")
    root = _tree(tmp_path, {"integrations/skill/SKILL.md": text})
    _assert_glossary(root, "integrations/skill/SKILL.md", {5})


# --------------------------------------------------------------------------
# glossary — audience-registry
# --------------------------------------------------------------------------

def test_registry_key_cells_and_tag_spans_allowed(tmp_path):
    root = _tree(tmp_path)
    _assert_glossary(root, AUDIENCES_REL, set())


def test_registry_live_file_is_a_registry_site_too(tmp_path):
    manifest = MANIFEST.replace(
        "template:\n", "  - zettelkasten/_system/registries/AUDIENCES.md\ntemplate:\n")
    root = _tree(tmp_path, {
        ".engine-manifest.yml": manifest,
        "zettelkasten/_system/registries/AUDIENCES.md": _audiences(),
    })
    _assert_glossary(root, "zettelkasten/_system/registries/AUDIENCES.md", set())


@pytest.mark.parametrize("extra", [
    "Not something you'd send to your close {F}.",   # prose in the registry
    "A `{F} circle` span mixes a tag and a word.",    # span with a non-tag word
])
def test_registry_prose_is_red(tmp_path, extra):
    text = _audiences(extra.format(F=F) + "\n")
    red_line = text.count("\n")   # the extra line is the last one
    root = _tree(tmp_path, {AUDIENCES_REL: text})
    _assert_glossary(root, AUDIENCES_REL, {red_line})


def test_registry_description_cell_is_red(tmp_path):
    text = _audiences().replace("The owner's chosen close circle", f"The owner's {F} circle")
    root = _tree(tmp_path, {AUDIENCES_REL: text})
    _assert_glossary(root, AUDIENCES_REL, {10})


def test_registry_span_outside_the_registry_is_red(tmp_path):
    text = f"`world ⊃ {F} ⊃ family` looks plausible.\n"
    root = _tree(tmp_path, {"docs/elsewhere.md": text})
    _assert_glossary(root, "docs/elsewhere.md", {1})


# --------------------------------------------------------------------------
# glossary — audience-vocabulary-code
# --------------------------------------------------------------------------

def test_audience_canonical_literal_allowed(tmp_path):
    root = _tree(tmp_path)
    _assert_glossary(root, COMMON_REL, set())


def test_other_collection_in_common_is_red(tmp_path):
    text = COMMON + (f'OTHER = frozenset({{"family", "{F}"}})\n'
                     f"# shared with {F}\n")
    root = _tree(tmp_path, {COMMON_REL: text})
    _assert_glossary(root, COMMON_REL, {4, 5})


# --------------------------------------------------------------------------
# glossary — audience-parser-test
# --------------------------------------------------------------------------

def test_parser_test_tag_collections_allowed_mixed_red(tmp_path):
    text = (f'TAGS = ("family", "{F}", "work")\n'
            f'MIXED = ["{F}", "colleagues"]\n'
            "\n"
            "def test_parse():\n"
            f'    assert parse(["{F}"]) == ["{F}"]\n')
    rel = "zettelkasten/_system/scripts/tests/test_audience_fixture.py"
    root = _tree(tmp_path, {rel: text})
    _assert_glossary(root, rel, {2})


def test_tag_collection_outside_a_test_module_is_red(tmp_path):
    text = f'TAGS = ("family", "{F}", "work")\n'
    root = _tree(tmp_path, {"scripts/audience_helper.py": text})
    _assert_glossary(root, "scripts/audience_helper.py", {1})


# --------------------------------------------------------------------------
# glossary — comments and docstrings stay banned, even in backticks
# --------------------------------------------------------------------------

def test_comment_and_docstring_are_red(tmp_path):
    text = ('"""Module for sharing with `' + F + '`."""\n'
            "\n"
            f"# send it to `{F}`\n"
            "def share():\n"
            f'    """Share with `{F}`."""\n'
            "    return None\n")
    root = _tree(tmp_path, {"scripts/share.py": text})
    _assert_glossary(root, "scripts/share.py", {1, 3, 5})


def test_comment_in_a_test_module_is_red(tmp_path):
    rel = "zettelkasten/_system/scripts/tests/test_audience_fixture.py"
    text = (f'TAGS = ("family", "{F}")  # the {F} tag\n')
    root = _tree(tmp_path, {rel: text})
    _assert_glossary(root, rel, {1})


# --------------------------------------------------------------------------
# glossary — immutable history
# --------------------------------------------------------------------------

def _changelog() -> str:
    return "\n".join([
        "# Changelog",                                          # 1
        f"The preamble tells {F} what changed.",                # 2  red
        "",                                                     # 3
        "## Unreleased",                                        # 4
        f"New wording for {F}.",                                # 5  red
        "",                                                     # 6
        "## 1.6.3 — A later release",                           # 7
        f"Still new for {F}.",                                  # 8  red
        "",                                                     # 9
        "## 1.6.2 — The last exempt release",                   # 10
        f"Every new {F1} gets the change.",                     # 11 exempt
        f"### Notes for {F}",                                   # 12 exempt (### does not close)
        "",                                                     # 13
        "## 0.51.0 — An old release",                           # 14
        f"{FC} running older versions keep working.",           # 15 exempt
        "",                                                     # 16
        "## How to read this changelog",                        # 17
        f"Written for {F}.",                                    # 18 red
        "",
    ])


def test_changelog_entries_through_the_header_release_are_exempt(tmp_path):
    root = _tree(tmp_path, {CHANGELOG_REL: _changelog()})
    _assert_glossary(root, CHANGELOG_REL, {2, 5, 8, 18})


def test_history_bound_comes_from_the_glossary_header(tmp_path):
    root = _tree(tmp_path, {
        CHANGELOG_REL: _changelog(),
        GLOSSARY_REL: _glossary(through="0.51.0"),
    })
    _assert_glossary(root, CHANGELOG_REL, {2, 5, 8, 11, 12, 18})


def test_history_exemption_is_only_for_the_declared_path(tmp_path):
    root = _tree(tmp_path, {"docs/OTHER-LOG.md": _changelog()})
    _assert_glossary(root, "docs/OTHER-LOG.md", {2, 5, 8, 11, 12, 15, 18})


# --------------------------------------------------------------------------
# glossary — the glossary itself
# --------------------------------------------------------------------------

def test_glossary_table_rows_are_exempt(tmp_path):
    root = _tree(tmp_path)
    _assert_glossary(root, GLOSSARY_REL, set())


def test_glossary_prose_outside_the_table_is_red(tmp_path):
    text = _glossary(prose=f"\nNever call a user a {F1}.\n")
    red = next(i for i, line in enumerate(text.splitlines(), 1)
               if line.startswith("Never call"))
    root = _tree(tmp_path, {GLOSSARY_REL: text})
    _assert_glossary(root, GLOSSARY_REL, {red})


def test_banned_term_equal_to_its_own_row_term_is_red(tmp_path):
    root = _tree(tmp_path, {GLOSSARY_REL: _glossary(user_banned=f"user, {F1}, {F}")})
    proc = _run(root, "--rule", "glossary")
    _assert_exit(proc, 1)
    assert GLOSSARY_REL in _out(proc), _out(proc)


def test_sites_come_from_the_row_declaration(tmp_path):
    """With no declared sites, a frontmatter audience tag is an ordinary hit."""
    text = f"---\naudience_tags: [{F}]\n---\n"
    root = _tree(tmp_path, {
        "docs/note.md": text,
        GLOSSARY_REL: _glossary(tag_sites="—"),
    })
    proc = _run(root, "--rule", "glossary")
    _assert_exit(proc, 1)
    assert 2 in _reported_lines(proc, "docs/note.md"), _out(proc)


def test_missing_glossary_could_not_run(tmp_path):
    root = _tree(tmp_path, {GLOSSARY_REL: None, "docs/prose.md": f"Tell {F}.\n"})
    proc = _run(root, "--rule", "glossary")
    _assert_exit(proc, 2)
    assert GLOSSARY_REL in _out(proc), _out(proc)


# --------------------------------------------------------------------------
# glossary — --report
# --------------------------------------------------------------------------

def test_report_counts_every_kind(tmp_path):
    root = _tree(tmp_path, {
        CHANGELOG_REL: _changelog(),
        "docs/note.md": f"---\naudience_tags: [{F}]\n---\n",
        "zettelkasten/_system/scripts/tests/test_audience_fixture.py":
            f'TAGS = ("family", "{F}")\n',
    })
    proc = _run(root, "--rule", "glossary", "--report")
    _assert_exit(proc, 1)
    kinds, non_exempt = _report_counts(proc)
    assert set(REPORT_KINDS) <= set(kinds), _out(proc)
    assert non_exempt == 4, _out(proc)                 # changelog lines 2, 5, 8, 18
    assert kinds["history"] == 3, _out(proc)           # lines 11, 12, 15
    assert kinds["glossary"] == 3, _out(proc)          # banned cell x2 + term cell
    assert kinds["audience-vocabulary-code"] == 1, _out(proc)
    assert kinds["audience-parser-test"] == 1, _out(proc)
    # AUDIENCES inline assignment + the note's frontmatter
    assert kinds["audience-field"] == 2, _out(proc)
    # key cell, `world ⊃ … ⊃ family`, `[work, …]`, the tagged span
    assert kinds["audience-registry"] == 4, _out(proc)


# --------------------------------------------------------------------------
# contract-anchors
# --------------------------------------------------------------------------

DOCTRINE = """\
# Engine doctrine

## 1. Why

### The work / personal axis — first-class

## 3. Cross-skill philosophy

### 3.8 Manifest emission — bridging to downstream consumers

```
## 9.9 A heading inside a fence
```
"""

SYSTEM_CONFIG = """\
# System config

### 4.10 Ten

### 4.1.5 A subsection

### Cross-skill exclusion
"""

CONSTITUTION = """\
# Constitution

## 13. Governance Invariants
"""

ARCHITECTURE = """\
# Architecture

## 8.11 Ordering
"""

SCHEMA_README = """\
# Manifest schema

### Evolution rules (SemVer)
"""

PRINCIPLES = """\
# Processing principles

## Values Profile
"""

CONCEPT = """\
# Concept

## Three levels of value
"""


def _anchor_tree(tmp_path: Path, line: str, rel: str = "docs/ref.md") -> Path:
    return _tree(tmp_path, {
        "zettelkasten/_system/docs/ENGINE_DOCTRINE.md": DOCTRINE,
        "zettelkasten/_system/docs/SYSTEM_CONFIG.md": SYSTEM_CONFIG,
        "zettelkasten/_system/docs/ARCHITECTURE.md": ARCHITECTURE,
        "zettelkasten/_system/docs/manifest-schema/README.md": SCHEMA_README,
        "zettelkasten/0_constitution/CONSTITUTION.md": CONSTITUTION,
        "zettelkasten/5_meta/PROCESSING_PRINCIPLES.md": PRINCIPLES,
        "zettelkasten/5_meta/CONCEPT.md": CONCEPT,
        rel: "# Ref\n\n" + line + "\n",
    })


LIVE_ANCHORS = [
    "See `ENGINE_DOCTRINE.md` §3.8 for the contract.",
    "See ENGINE_DOCTRINE §3.8 for the contract.",
    "The doctrine §3.8 says so.",
    "Per CONSTITUTION.md §13, invariants hold.",
    "See `SYSTEM_CONFIG.md → Cross-skill exclusion`.",
    "See SYSTEM_CONFIG → Cross-skill exclusion",
    "See `SYSTEM_CONFIG.md → cross-skill EXCLUSION`.",
    "See SYSTEM_CONFIG.md «Cross-skill exclusion» for the matrix.",
    "See `SYSTEM_CONFIG.md` §4.10 for ten.",
    "See `ENGINE_DOCTRINE.md → The work / personal axis — first-class`.",
    "See `manifest-schema/README.md → Evolution rules (SemVer)`.",
    "Per ARCHITECTURE.md §8.11, the order holds.",
    "See `PROCESSING_PRINCIPLES.md → Values Profile`.",
    "See `CONCEPT.md → Three levels of value`.",
    "See `obsidian.md` §9.9, not a contract doc.",
]

DEAD_ANCHORS = [
    "See `ENGINE_DOCTRINE.md` §1.5 for the axis.",            # no numbered subsection
    "See ENGINE_DOCTRINE §7.7 for nothing.",                  # stem without .md
    "The doctrine §7.7 says so.",                             # alias
    "See `ENGINE_DOCTRINE.md` §9.9 inside a fence.",          # fenced heading does not count
    "See `SYSTEM_CONFIG.md` §4.1 for one.",                   # 4.10 and 4.1.5 are not 4.1
    "See `SYSTEM_CONFIG.md → Cross-skill confusion`.",
    "See SYSTEM_CONFIG → No such heading",
    "See SYSTEM_CONFIG.md «No such heading» for the matrix.",
    "See `manifest-schema/README.md → Evolution rules`.",     # full heading text, not a prefix
    "Per ARCHITECTURE.md §8.12.2, the rule holds.",
    "ARCHITECTURE.md §8.11 in the downstream-app repo (one consumer's spec).",
    "Per ARCHITECTURE.md §8.11 in the downstream-app repository, the order holds.",
]


@pytest.mark.parametrize("line", LIVE_ANCHORS)
def test_live_anchor_accepted(tmp_path, line):
    root = _anchor_tree(tmp_path, line)
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 0)
    assert _reported_lines(proc, "docs/ref.md") == set(), _out(proc)


@pytest.mark.parametrize("line", DEAD_ANCHORS)
def test_dead_anchor_red(tmp_path, line):
    root = _anchor_tree(tmp_path, line)
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "docs/ref.md") == {3}, _out(proc)


@pytest.mark.parametrize("line, dead", [
    ("The order: people → projects → hubs.", False),      # a word of the sentence
    ("See `people.md → No such heading`.", True),         # the document
    ("See people.md → Mention counting", False),
])
def test_a_document_named_like_a_word_is_named_with_its_md(tmp_path, line, dead):
    root = _anchor_tree(tmp_path, line)
    people = root / "zettelkasten/_system/docs/people.md"
    people.write_text("# People\n\n## Mention counting\n", encoding="utf-8")
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 1 if dead else 0)


def test_dead_anchor_in_a_python_comment_red(tmp_path):
    root = _tree(tmp_path, {
        "zettelkasten/_system/docs/ARCHITECTURE.md": ARCHITECTURE,
        "scripts/emit.py": "# per ARCHITECTURE.md §8.12.2\nX = 1\n",
    })
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "scripts/emit.py") == {1}, _out(proc)


def test_dead_anchor_in_an_unshipped_file_is_not_checked(tmp_path):
    root = _anchor_tree(tmp_path, "See `ENGINE_DOCTRINE.md` §1.5.", rel="notes/ref.md")
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 0)


# review-fix round J (opus 17): a Markdown link with a `#fragment` into a
# contract document resolves to one of its headings — the fragment equals the
# GitHub slug of the heading (lowercase; characters other than letters, digits,
# spaces, `-` and `_` dropped; each space becomes `-`). The link's path is
# resolved against the linking file.

DOCS = "../zettelkasten/_system/docs"

LIVE_FRAGMENT_LINKS = [
    f"See [the matrix]({DOCS}/SYSTEM_CONFIG.md#cross-skill-exclusion).",
    f"See [manifests]({DOCS}/ENGINE_DOCTRINE.md#38-manifest-emission--bridging-to-downstream-consumers).",
    f"See [the axis]({DOCS}/ENGINE_DOCTRINE.md#the-work--personal-axis--first-class).",
    f"See [SemVer]({DOCS}/manifest-schema/README.md#evolution-rules-semver).",
    f"See [ten]({DOCS}/SYSTEM_CONFIG.md#410-ten).",
    f"See [the doc]({DOCS}/SYSTEM_CONFIG.md) as a whole.",
    "See [elsewhere](obsidian.md#no-such-heading), not a contract doc.",
]

DEAD_FRAGMENT_LINKS = [
    f"See [the matrix]({DOCS}/SYSTEM_CONFIG.md#cross-skill-confusion).",
    f"See [manifests]({DOCS}/ENGINE_DOCTRINE.md#3-8-manifest-emission).",
    f"See [fenced]({DOCS}/ENGINE_DOCTRINE.md#99-a-heading-inside-a-fence).",
    f"See [SemVer]({DOCS}/manifest-schema/README.md#evolution-rules).",
]


@pytest.mark.parametrize("line", LIVE_FRAGMENT_LINKS)
def test_live_fragment_link_accepted(tmp_path, line):
    root = _anchor_tree(tmp_path, line)
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 0)
    assert _reported_lines(proc, "docs/ref.md") == set(), _out(proc)


@pytest.mark.parametrize("line", DEAD_FRAGMENT_LINKS)
def test_dead_fragment_link_red(tmp_path, line):
    root = _anchor_tree(tmp_path, line)
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "docs/ref.md") == {3}, _out(proc)


# review-fix round P (codex-work-2 P2): GitHub suffixes a repeated heading's
# slug in document order — `slug`, `slug-1`, `slug-2`, …

REPEATED = """\
# Architecture

## Контекст

### Notes

## Контекст

### Notes
"""


def _repeated_tree(tmp_path: Path, line: str) -> Path:
    return _tree(tmp_path, {
        "zettelkasten/_system/docs/ARCHITECTURE.md": REPEATED,
        "docs/ref.md": "# Ref\n\n" + line + "\n",
    })


@pytest.mark.parametrize("fragment", ["контекст", "контекст-1", "notes", "notes-1"])
def test_a_link_to_any_occurrence_of_a_repeated_heading_is_live(tmp_path, fragment):
    root = _repeated_tree(tmp_path, f"See [x]({DOCS}/ARCHITECTURE.md#{fragment}).")
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 0)


@pytest.mark.parametrize("fragment", ["контекст-2", "notes-2"])
def test_a_suffix_beyond_the_count_is_dead(tmp_path, fragment):
    root = _repeated_tree(tmp_path, f"See [x]({DOCS}/ARCHITECTURE.md#{fragment}).")
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "docs/ref.md") == {3}, _out(proc)


def test_dead_fragment_link_from_a_nested_file_red(tmp_path):
    """The path resolves against the linking file, wherever it sits."""
    root = _anchor_tree(
        tmp_path, "See [x](../../zettelkasten/_system/docs/SYSTEM_CONFIG.md#nothing-here).",
        rel="docs/guides/ref.md")
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "docs/guides/ref.md") == {3}, _out(proc)


# --------------------------------------------------------------------------
# codex-chain
# --------------------------------------------------------------------------

def _chain_tree(tmp_path: Path, files: dict, untracked: dict | None = None) -> Path:
    return _tree(tmp_path, files, untracked=untracked)


def test_chain_at_exactly_the_limit_is_green(tmp_path):
    root = _chain_tree(tmp_path, {
        "AGENTS.md": b"a" * 20000,
        "sub/AGENTS.md": b"b" * (CHAIN_LIMIT - 20000),
    })
    proc = _run(root, "--rule", "codex-chain")
    _assert_exit(proc, 0)
    assert str(CHAIN_LIMIT) in _out(proc), _out(proc)


def test_chain_one_byte_over_is_red(tmp_path):
    root = _chain_tree(tmp_path, {
        "AGENTS.md": b"a" * 20000,
        "sub/AGENTS.md": b"b" * (CHAIN_LIMIT - 20000 + 1),
    })
    proc = _run(root, "--rule", "codex-chain")
    _assert_exit(proc, 1)
    out = _out(proc)
    assert str(CHAIN_LIMIT + 1) in out, out
    assert "sub" in out, out


def test_chain_counts_bytes_not_characters(tmp_path):
    green = _chain_tree(tmp_path / "g", {"AGENTS.md": "я" * (CHAIN_LIMIT // 2)})
    _assert_exit(_run(green, "--rule", "codex-chain"), 0)
    red = _chain_tree(tmp_path / "r", {"AGENTS.md": "я" * (CHAIN_LIMIT // 2 + 1)})
    proc = _run(red, "--rule", "codex-chain")
    _assert_exit(proc, 1)
    assert str(CHAIN_LIMIT + 2) in _out(proc), _out(proc)


def test_override_file_is_counted(tmp_path):
    root = _chain_tree(tmp_path, {
        "AGENTS.md": b"a" * 1000,
        "AGENTS.override.md": b"o" * (CHAIN_LIMIT + 1),
    })
    proc = _run(root, "--rule", "codex-chain")
    _assert_exit(proc, 1)
    assert str(CHAIN_LIMIT + 1) in _out(proc), _out(proc)


def test_override_replaces_its_sibling(tmp_path):
    root = _chain_tree(tmp_path, {
        "AGENTS.md": b"a" * 40000,
        "AGENTS.override.md": b"o" * 100,
    })
    proc = _run(root, "--rule", "codex-chain")
    _assert_exit(proc, 0)


def test_chain_sums_each_level_root_to_leaf(tmp_path):
    root = _chain_tree(tmp_path, {
        "AGENTS.md": b"r" * 10000,
        "a/AGENTS.md": b"x" * 50000,              # replaced by the override
        "a/AGENTS.override.md": b"o" * 10000,
        "a/b/AGENTS.md": b"l" * (CHAIN_LIMIT - 20000),
    })
    proc = _run(root, "--rule", "codex-chain")
    _assert_exit(proc, 0)
    assert str(CHAIN_LIMIT) in _out(proc), _out(proc)


def test_untracked_override_counted_only_with_local(tmp_path):
    root = _chain_tree(
        tmp_path,
        {"AGENTS.md": b"a" * 30000, "sub/keep.txt": "x\n"},
        untracked={"sub/AGENTS.override.md": b"o" * 5000},
    )
    plain = _run(root, "--rule", "codex-chain")
    _assert_exit(plain, 0)
    assert "30000" in _out(plain), _out(plain)
    assert "35000" not in _out(plain), _out(plain)
    local = _run(root, "--rule", "codex-chain", "--local")
    assert "35000" in _out(local), _out(local)


def test_local_only_prints_and_never_changes_the_exit_code(tmp_path):
    """Untracked override files are machine state, not the tree: `--local`
    reports the larger chain but exits as the plain run does."""
    root = _chain_tree(
        tmp_path,
        {"AGENTS.md": b"a" * 30000, "sub/keep.txt": "x\n"},
        untracked={"sub/AGENTS.override.md": b"o" * 5000},   # 35000 > 32768
    )
    plain = _run(root, "--rule", "codex-chain")
    local = _run(root, "--rule", "codex-chain", "--local")
    _assert_exit(plain, 0)
    _assert_exit(local, 0)
    assert "35000" in _out(local), _out(local)


# --------------------------------------------------------------------------
# a git-less tree (release's assembled skeleton): every rule runs, never exit 2
# --------------------------------------------------------------------------

def test_gitless_tree_is_checked_green(tmp_path):
    """Every rule, PR 1 and PR 2 alike, runs on a git-less tree holding a complete
    canon (the canon fixture of the PR 2 section below) and is green."""
    root = _tree(tmp_path, _canon_files(), git=False)
    assert not (root / ".git").exists()
    proc = _run(root)
    _assert_exit(proc, 0)
    for rule_id in ALL_RULES:
        assert f"{rule_id}: ok" in _out(proc), (rule_id, _out(proc))


def test_gitless_chain_within_limit_is_green(tmp_path):
    root = _tree(tmp_path, {
        "AGENTS.md": b"a" * 20000,
        "sub/AGENTS.md": b"b" * (CHAIN_LIMIT - 20000),
    }, git=False)
    proc = _run(root, "--rule", "codex-chain")
    _assert_exit(proc, 0)
    assert str(CHAIN_LIMIT) in _out(proc), _out(proc)


def test_gitless_chain_over_limit_is_red(tmp_path):
    root = _tree(tmp_path, {
        "AGENTS.md": b"a" * 20000,
        "sub/AGENTS.override.md": b"o" * (CHAIN_LIMIT - 20000 + 1),
    }, git=False)
    proc = _run(root, "--rule", "codex-chain")
    _assert_exit(proc, 1)
    assert str(CHAIN_LIMIT + 1) in _out(proc), _out(proc)


@pytest.mark.skipif(os.name == "nt", reason="chmod does not restrict reads on Windows")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0,
                    reason="root reads a 000 directory anyway")
def test_gitless_unreadable_directory_could_not_run(tmp_path):
    """`scripts/lib/tree.py` raises `TreeError` on a directory it cannot read;
    the rule reports could-not-run with a one-line reason, never a traceback."""
    root = _tree(tmp_path, {"locked/AGENTS.md": b"x" * 10}, git=False)
    locked = root / "locked"
    locked.chmod(0)
    try:
        proc = _run(root, "--rule", "codex-chain")
    finally:
        locked.chmod(0o755)
    _assert_exit(proc, 2)
    out = _out(proc)
    assert "Traceback" not in out, out
    assert any("codex-chain" in line and "could not run" in line
               for line in out.splitlines()), out


def test_gitless_banned_term_is_red(tmp_path):
    root = _tree(tmp_path, {"docs/prose.md": f"# Doc\n\nTell your {F}.\n"}, git=False)
    _assert_glossary(root, "docs/prose.md", {3})


def test_gitless_dead_anchor_is_red(tmp_path):
    root = _tree(tmp_path, {
        "zettelkasten/_system/docs/ENGINE_DOCTRINE.md": DOCTRINE,
        "docs/ref.md": "# Ref\n\nSee `ENGINE_DOCTRINE.md` §1.5 for the axis.\n",
    }, git=False)
    proc = _run(root, "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "docs/ref.md") == {3}, _out(proc)


# --------------------------------------------------------------------------
# skeleton — the rule table, selection, exit protocol
# --------------------------------------------------------------------------

def test_rule_table_every_rule_is_active():
    """PR 2: the seven §5.3.3 rules join PR 1's three; none is pending any more."""
    module = _load_module()
    rows = list(module.RULES)
    ids = [_field(r, "id") for r in rows]
    assert len(ids) == len(set(ids))
    assert set(ids) == set(ALL_RULES), ids
    for r in rows:
        assert _field(r, "status") == "active", _field(r, "id")
        expected_pr = {**dict.fromkeys(PR1_RULES, 1), **dict.fromkeys(PR5_RULES, 5)}.get(
            _field(r, "id"), 2)
        assert _field(r, "pr") == expected_pr, (_field(r, "id"), _field(r, "pr"))


def test_no_rule_is_listed_pending(tmp_path):
    """With no `--rule`, every rule runs and prints `<id>: ok` on a complete canon."""
    root = _tree(tmp_path, _canon_files())
    proc = _run(root)
    _assert_exit(proc, 0)
    assert "pending" not in _out(proc), _out(proc)
    for rule_id in ALL_RULES:
        assert f"{rule_id}: ok" in _out(proc), (rule_id, _out(proc))


def test_rule_selection_runs_only_the_named_rule(tmp_path):
    root = _anchor_tree(tmp_path, "See `ENGINE_DOCTRINE.md` §1.5.")
    _assert_exit(_run(root, "--rule", "glossary"), 0)
    _assert_exit(_run(root, "--rule", "contract-anchors"), 1)
    _assert_exit(_run(root, "--rule", "glossary,codex-chain"), 0)


def test_unknown_rule_could_not_run(tmp_path):
    root = _tree(tmp_path)
    _assert_exit(_run(root, "--rule", "no-such-rule"), 2)


def test_red_wins_over_could_not_run(tmp_path):
    root = _anchor_tree(tmp_path, "See `ENGINE_DOCTRINE.md` §1.5.")
    (root / GLOSSARY_REL).unlink()
    _assert_exit(_run(root, "--rule", "glossary,contract-anchors"), 1)


def test_could_not_run_is_never_green(tmp_path):
    root = _tree(tmp_path, {GLOSSARY_REL: None})
    proc = _run(root, "--rule", "glossary,codex-chain")
    _assert_exit(proc, 2)
    assert GLOSSARY_REL in _out(proc), _out(proc)


def test_missing_manifest_could_not_run(tmp_path):
    root = _tree(tmp_path, {".engine-manifest.yml": None})
    _assert_exit(_run(root, "--rule", "glossary"), 2)


# --------------------------------------------------------------------------
# the real tree — the sweep's end state (AC4), anchors (AC8), chain (AC9)
# --------------------------------------------------------------------------

def test_real_tree_glossary_sweep_end_state():
    """AC4: 0 non-exempt hits; history 9; every site kind present."""
    proc = _run(_REPO, "--rule", "glossary", "--report")
    kinds, non_exempt = _report_counts(proc)
    _assert_exit(proc, 0)
    assert non_exempt == 0, _out(proc)
    assert set(REPORT_KINDS) <= set(kinds), _out(proc)
    # docs/CHANGELOG.md entries 0.51.0 and older (Appendix D.1, class H)
    assert kinds["history"] == 9, _out(proc)
    # the user row's two banned cells and the tag row's term cell
    assert kinds["glossary"] >= 3, _out(proc)
    # AUDIENCES:29, DOMAINS:125, test_common x3 (a SKILL table restating the
    # vocabulary becomes a pointer to the registry, so it adds nothing here)
    assert kinds["audience-field"] >= 5, _out(proc)
    # AUDIENCES key cell and tag spans (75, 80, 194 unchanged; 31, 77, 242, 243 rewritten)
    assert kinds["audience-registry"] >= 8, _out(proc)
    # `_common.AUDIENCE_CANONICAL` — the one code home of the canonical set
    assert kinds["audience-vocabulary-code"] == 1, _out(proc)
    # test_common tag tuple / list
    assert kinds["audience-parser-test"] >= 2, _out(proc)


def test_real_tree_has_no_dead_contract_anchors():
    """AC8: the seven anchors of Appendix D.2 are fixed."""
    proc = _run(_REPO, "--rule", "contract-anchors")
    _assert_exit(proc, 0)


# `dev/writing.md → References`: a contract is cited by its path and heading, never
# by a section number, which rots. No check_canon rule enforces it (contract-anchors
# resolves `§n` rather than refusing it), so the entry text is pinned here.
_SECTION_NUMBER_CITATION = re.compile(r"§\s*\d")


def _section_number_citations(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if _SECTION_NUMBER_CITATION.search(line)]


def test_real_tree_entry_cites_no_contract_by_section_number():
    """[PR2-review digest #7] `AGENTS.md` cites every contract by path and heading
    (`dev/writing.md → References`)."""
    found = _section_number_citations((_REPO / "AGENTS.md").read_text(encoding="utf-8"))
    assert not found, f"AGENTS.md cites a section number: {found}"


def test_a_heading_pointer_is_not_a_section_number_citation():
    """[PR2-review digest #7] SIBLING: a path → heading pointer passes, even when the
    copied heading carries its own number."""
    text = ("- Lens proposals apply only when additive — "
            "`zettelkasten/_system/docs/ENGINE_DOCTRINE.md → 3.6 The owner-LLM contract`.\n")
    assert _section_number_citations(text) == []
    assert _section_number_citations(text.replace("→ 3.6 The owner-LLM contract", "§3.6"))


def test_real_tree_codex_chain_within_budget():
    """AC9: the measured chain is printed and within 32 KiB."""
    tracked = _git(_REPO, "ls-files", "-z").split("\0")
    by_dir: dict[str, dict[str, int]] = {}
    dirs = {""}
    for rel in filter(None, tracked):
        parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
        parts = parent.split("/") if parent else []
        for i in range(len(parts) + 1):
            dirs.add("/".join(parts[:i]))
        name = rel.rsplit("/", 1)[-1]
        if name in ("AGENTS.md", "AGENTS.override.md"):
            by_dir.setdefault(parent, {})[name] = (_REPO / rel).stat().st_size

    def level(d: str) -> int:
        files = by_dir.get(d, {})
        return files.get("AGENTS.override.md", files.get("AGENTS.md", 0))

    def chain(d: str) -> int:
        parts = d.split("/") if d else []
        return sum(level("/".join(parts[:i])) for i in range(len(parts) + 1))

    expected = max(chain(d) for d in dirs)
    proc = _run(_REPO, "--rule", "codex-chain")
    _assert_exit(proc, 0)
    assert expected <= CHAIN_LIMIT
    assert str(expected) in _out(proc), (expected, _out(proc))


# ==========================================================================
# PR 2 — the rest of check_canon (PRE-FLIGHT PR2-D8, PR2-D11, PR2-D12, PR2-D13;
# SDD §5.3.3 rows "Active from PR 2", §5.9 "every engine doc reachable")
# ==========================================================================
#
# The seven rules, each proven on a small COMPLETE canon fixture (`_canon_files`)
# on which every one of the ten rules is green; each red test plants one defect
# into it, and each refusal has a sibling accepting a legitimate unusual shape.
#
# Interface resolutions where PR2-D11 / PR2-D12 are silent (findings for the
# orchestrator, to be recorded under "Resolutions during G1 test authoring"):
#
#  R1  Rule ids and invariant rows: dev-references ↔ canon-dev-paths,
#      owns-not-here ↔ canon-not-here, kind-coverage ↔ canon-kind-coverage,
#      review-bijection ↔ canon-review-checks, hot-facts ↔ canon-hot-facts,
#      decisions ↔ canon-decisions, write-zones ↔ canon-write-zones.
#  R2  A green rule prints `<id>: ok`; a finding names the file (root-relative,
#      POSIX) and the offending token; exact wording is the implementer's.
#  R3  dev-references reads paths, pointers and commands from code spans in
#      `dev/` files. A pointer target is a full root-relative path (the fixture
#      never relies on bare `x.md` names). A code span holding a `<…>`
#      placeholder is a pattern, not a path, and is never red. A glob that
#      matches a shipped path (the map's `globs` column) is never red.
#      `python3 scripts/X …` / `bash scripts/X …`: only the script file must exist.
#  R4  Maintainer scope (PR2-D8): a path the manifest classes `exclude:` named in
#      `dev/` is legal only inside a `##` section whose first body line is exactly
#      `Applies in the maintainer role.`, or on a `decisions.md` field line
#      `Design record (maintainer-only): <path>`. There it must exist in the
#      authoring tree; in a released tree it prints `n/a — maintainer-only
#      reference` and is green. Anywhere else it is red in every tree. The
#      file-level form is R14.
#  R5  owns-not-here: one `Owns:` line and >= 1 `Not here →` line per `dev/` file.
#      Owns phrases are the `;`-separated clauses of the Owns line, normalised
#      (casefold, backticks and emphasis dropped, whitespace collapsed, trailing
#      `.` dropped). A `Not here →` line holds `;`-separated entries
#      `<clause>: <target>`, the target a code-span path. A dev/ target claims the
#      clause when the normalised clause EQUALS one of its Owns phrases (accepted
#      here); a clause sharing no Owns phrase is red. Whether a clause that is
#      merely contained in a phrase is accepted is left to the implementer.
#      An external target must exist; carrying an `Owns:` line it must claim the
#      clause; without one it prints `unclaimed external target` and stays green.
#      One normalised Owns phrase in two dev/ files is red.
#  R6  kind-coverage: `dev/map.md → Part kinds` table, columns found by header
#      name: `kind | globs | home | consumers | doc` — the fifth column `doc`
#      (`yes` on doc kinds) is how PR2-D12 "marked `doc`" is carried. Each glob
#      is its own code span; `*` stays within one path segment. Coverage is per
#      SHIPPED FILE (manifest precedence: an `exclude:` file under a shipped
#      directory needs no kind), so one manifest directory may hold several
#      kinds. Recipe: a heading in `dev/extending.md` whose text is the kind;
#      closure: a row of the table under `dev/closure.md → What moves, per part
#      kind` whose `kind` cell is the kind; router: a row of a `dev/README.md`
#      table whose `kind` cell is the kind (one kind per cell is accepted).
#  R7  review-bijection: `dev/review.md → Checks` table `id | question | asks |
#      scope | default in doubt`; `asks` is one code-span pointer `dev/<file> →
#      <heading>`; rule files are every `dev/*.md` except README, glossary,
#      decisions, map, model; only their `##` sections must be asked or carry
#      `review: none — <reason>` (an empty reason is red).
#  R8  hot-facts: the bullets of `AGENTS.md`'s `## 2. Authorship` and
#      `## 4. Hard rules`. A bullet ends — after trailing `.`, `)`, backticks and
#      whitespace are dropped — with `→ dev/<file>.md`, `→ dev/<file>.md →
#      <heading>` or `→ section 6`; the file and heading must resolve. The
#      section-1 `maintainer/MAINTAINER.md` pointer must exist in the authoring
#      tree and is not checked in a released tree.
#  R9  decisions: `### ADR-NNN: <title>` headings; a `**Status:** live` /
#      `superseded by ADR-NNN` / `refines ADR-NNN` line per entry; an `ADR-NNN`
#      token anywhere in an operational dev/ file (all but decisions.md and
#      README.md) is red.
#  R10 write-zones asks `lib.ownership.in_owner_space` with the checked tree's
#      manifest: a manifest that classes `dev/` `exclude:` makes it red. The
#      roles allowlist and the tick classifier are proven only by the real-copy
#      plant (finding: PR2-D11 names `_delivery_check.py`'s classifier, but the
#      classifier is `scripts/scheduler/_classify_paths.py`; the roles allowlist
#      is `roles_config.WritePrefix` / `_validate_explicit_prefix`).
#  R11 `docs-reachable` is a composition row (SDD §5.9 "composition: every engine
#      doc reachable"): `python3 scripts/check_composition.py --root R --only
#      docs-reachable`. An engine doc is a shipped file of a `doc: yes` kind; it
#      is reachable when named by its path in `dev/README.md`, `dev/map.md` (both
#      roots) or a doc reachable from them. A glob is not a pointer, and neither is
#      a directory (a code span ending in `/`): it names no doc.
#  R12 `check_canon.py --root R --resolve FILE`: pointers in code spans,
#      root-relative: `path`, `path → Heading` (case-insensitive full heading, not
#      inside a fence), `path §n` (a heading numbered exactly n). Exit 0 when all
#      resolve, 1 printing `<FILE>:<line>` per unresolved pointer, 2 when FILE
#      cannot be read.
#  R13 A rule whose subject file is missing (`dev/map.md`, `dev/review.md`,
#      `dev/decisions.md`) is never green and names the file.
#  R14 A file that applies only in the maintainer role opens with its `Owns:`
#      line, then its `Not here →` lines, then `Applies in the maintainer role.`;
#      the whole file is then maintainer text (R4). The marker before or between
#      them is red under owns-not-here.
#  R15 kind-coverage in a released tree maps each `template:` source name
#      through `lib.manifest.strip_template_suffix` before matching kind globs,
#      so a renamed seed stays under the same kind.
#  R18 contract-anchors: an anchor (any form) naming a contract document listed
#      under `retired:` is red, reported `retired: <path>`; a path-qualified
#      pointer into `dev/` or the contract-docs directory that does not exist is
#      red, naming the path.
#  R19 `retired-doc-homes`: a composition row, red test in `test_verify_red.py`.
#  (R16 `verify --pr-draft` and the PR 2 prints, R17 the two `--list` / `--local`
#  tests: `test_verify.py`.)

PR1_RULES = ("glossary", "contract-anchors", "codex-chain")
PR5_RULES = ("one-entry",)
PR2_RULES = ("dev-references", "owns-not-here", "kind-coverage", "review-bijection",
             "hot-facts", "decisions", "write-zones")
ALL_RULES = PR1_RULES + PR2_RULES + PR5_RULES
COMPOSITION = _REPO / "scripts" / "check_composition.py"

CANON_MANIFEST = """\
engine:
  - .engine-manifest.yml
  - AGENTS.md
  - dev/
  - docs/
  - scripts/
  - zettelkasten/_system/docs/
  - zettelkasten/_system/scripts/
template:
  - zettelkasten/_system/registries/AUDIENCES.template.md
exclude:
  - maintainer/
  - platform/
  - docs/private/
"""

# (kind, globs, doc kind?) — every shipped file of the fixture under exactly one.
KINDS = [
    ("entry", ["AGENTS.md"], False),
    ("manifest", [".engine-manifest.yml"], False),
    ("author canon", ["dev/*.md"], True),
    ("user doc", ["docs/*.md"], True),
    ("contract doc", ["zettelkasten/_system/docs/*.md"], True),
    ("script", ["scripts/*.py"], False),
    ("migration", ["scripts/migrations/*.sh"], False),
    ("pipeline script", ["zettelkasten/_system/scripts/*.py"], False),
    ("registry template", ["zettelkasten/_system/registries/*.template.md"], False),
]

DEV_FILES = ("README", "map", "extending", "closure", "review", "decisions", "writing",
             "scripts", "glossary")


def _kind_row(kind: str, globs, doc: bool) -> str:
    cells = ", ".join(f"`{g}`" for g in globs)
    return f"| {kind} | {cells} | where the {kind} lives | its readers | {'yes' if doc else '—'} |\n"


def _recipe(kind: str) -> str:
    return f"### {kind}\n\nAdd it beside its siblings, then follow its closure row.\n\n"


def _closure_row(kind: str) -> str:
    return f"| {kind} | the co-movers of a {kind} |\n"


def _router_row(kind: str) -> str:
    return f"| change a {kind} | {kind} | `dev/closure.md` |\n"


AGENTS_CANON = """\
# minder-memory — repository contract

## 1. Which clone this is

If `maintainer/` exists, read `maintainer/MAINTAINER.md` first.

## 2. Authorship

- This repository is the engine's source and its maintainer's live instance → dev/README.md
- When you change an engine path, open `dev/README.md` first and work under the rows it names → dev/README.md.
- Text an agent follows is written to one standard (`→ dev/writing.md`).

## 3. The stance

Decide what the canon answers; ask only for intent.

## 4. Hard rules

- Scripts run on Windows Git Bash, macOS bash 3.2 and Linux → dev/scripts.md.
- A template and its live sibling move together → dev/closure.md → What moves, per part kind
- Owner data only through skills → section 6

## 5. Authority order

The contract documents, then the author canon.

## 6. Owner data → the skill that writes it

| Path | Skill |
|---|---|
| records | the process skill |
"""


# [PR2-review addendum E] A `dev/` file that holds no rules says so in its own
# preamble — a `review: none — <reason>` line before its first `##` heading, the
# file-scope form of the section line — and `review-bijection` reads that line,
# never a list of file names kept in the check.
FILE_REVIEW_NONE = {
    "README": "review: none — the router and how this canon changes; it states no rule of its own.",
    "map": "review: none — a catalog of what is where; the rules it serves live elsewhere.",
    "decisions": "review: none — the decision log; each entry records a choice, not a rule in force.",
    "glossary": "review: none — the vocabulary table; the glossary rule checks it.",
}


def _canon_files(kinds=None) -> dict:
    """A complete canon on which every rule and `docs-reachable` are green."""
    kinds = KINDS if kinds is None else kinds
    files_line = ", ".join(f"`dev/{name}.md`" for name in DEV_FILES)
    return {
        ".engine-manifest.yml": CANON_MANIFEST,
        "AGENTS.md": AGENTS_CANON,
        "maintainer/MAINTAINER.md": "# Maintainer\n\nRelease details.\n",
        "platform/design.md": "# A design record\n",
        "docs/onboarding.md": "# Onboarding\n\n## Install\n\nInstall the engine.\n",
        "zettelkasten/_system/docs/SYSTEM_CONFIG.md": "# System config\n\n## 1. One\n\n## 2. Two\n",
        "scripts/check_canon.py": "# a stub: the fixture only needs the file to exist\n",
        "scripts/migrations/001-first.sh": "#!/usr/bin/env bash\nexit 0\n",
        GLOSSARY_REL: _glossary(prose="\nNot here → how text is written: `dev/writing.md`.\n\n"
                                       + FILE_REVIEW_NONE["glossary"] + "\n"),
        "dev/README.md": (
            "# Engine canon — start here\n\n"
            "Owns: where to start for a change; how this canon changes.\n\n"
            "Not here → how text is written: `dev/writing.md`.\n\n"
            + FILE_REVIEW_NONE["README"] + "\n\n"
            "## Router\n\n"
            "| change | kind | read |\n|---|---|---|\n"
            + "".join(_router_row(k) for k, _, _ in kinds)
            + f"\n## The files\n\n{files_line}.\n\n"
            "Each decision is a numbered entry such as ADR-001.\n"),
        "dev/map.md": (
            "# What is where\n\n"
            "Owns: what is where; the part-kind table.\n\n"
            "Not here → what moves with a change: `dev/closure.md`.\n\n"
            + FILE_REVIEW_NONE["map"] + "\n\n"
            "## Part kinds\n\n"
            "| kind | globs | home | consumers | doc |\n|---|---|---|---|---|\n"
            + "".join(_kind_row(k, g, d) for k, g, d in kinds)
            + "\n## Where the docs are\n\n"
            "User setup: `docs/onboarding.md`. The system contract: "
            "`zettelkasten/_system/docs/SYSTEM_CONFIG.md`.\n"),
        "dev/extending.md": (
            "# Adding one more of a kind\n\n"
            "Owns: recipes for one more of a kind.\n\n"
            "Not here → what moves with a change: `dev/closure.md`.\n\n"
            "## Recipes\n\n" + "".join(_recipe(k) for k, _, _ in kinds)),
        "dev/closure.md": (
            "# What moves, and when a change is done\n\n"
            "Owns: what moves with a change; when a change is done.\n\n"
            "Not here → what is where: `dev/map.md`.\n\n"
            "## What moves, per part kind\n\n"
            "| kind | moves with it |\n|---|---|\n"
            + "".join(_closure_row(k) for k, _, _ in kinds)
            + "\n## When a change is done\n\nEvery surface it touches has moved.\n"),
        "dev/review.md": (
            "# How a change is judged\n\n"
            "Owns: how a change is judged; the check list.\n\n"
            "Not here → how text is written: `dev/writing.md`.\n\n"
            "## Checks\n\n"
            "review: none — this section is the check list itself.\n\n"
            "| id | question | asks | scope | default in doubt |\n|---|---|---|---|---|\n"
            "| R1 | Did every co-mover move? | `dev/closure.md → What moves, per part kind` | diff | red |\n"
            "| R2 | Is the change done? | `dev/closure.md → When a change is done` | diff | red |\n"
            "| R3 | Was the recipe followed? | `dev/extending.md → Recipes` | diff | red |\n"
            "| R4 | Is the text in the present tense? | `dev/writing.md → Present tense` | diff | red |\n"
            "| R5 | Does the script run everywhere? | `dev/scripts.md → Portability` | diff | red |\n"),
        "dev/decisions.md": (
            "# Why it is this way\n\n"
            "Owns: why the engine is the way it is; the decision log.\n\n"
            "Not here → what is where: `dev/map.md`.\n\n"
            + FILE_REVIEW_NONE["decisions"] + "\n\n"
            "### ADR-001: Git is the single source\n\n**Status:** live\n\n"
            "The base is plain files under git.\n\n"
            "### ADR-002: The entry is generated\n\n**Status:** refines ADR-001\n\n"
            "Design record (maintainer-only): `platform/design.md`\n\n"
            "The mirror is rendered from the entry.\n\n"
            "### ADR-003: A hand-kept twin\n\n**Status:** superseded by ADR-002\n\n"
            "Two entry files were kept by hand.\n"),
        "dev/writing.md": (
            "# How text is written\n\n"
            "Owns: how text is written; the present-tense defect list.\n\n"
            "Not here → what each thing in this engine is called, and which words must not "
            "stand in for it: `dev/glossary.md`.\n\n"
            "## Present tense\n\n"
            "Write what is. Done means `dev/closure.md → When a change is done`.\n\n"
            "## Maintainer notes\n\n"
            "Applies in the maintainer role.\n\n"
            "review: none — a pointer for the maintainer role.\n\n"
            "The release recipe's local half is in `maintainer/MAINTAINER.md`.\n"),
        "dev/scripts.md": (
            "# How a script is written\n\n"
            "Owns: how a script is written; portability.\n\n"
            "Not here → how text is written: `dev/writing.md`.\n\n"
            "## Portability\n\n"
            "Run `python3 scripts/check_canon.py --rule glossary` or "
            "`bash scripts/migrations/001-first.sh`; a new migration is "
            "`scripts/migrations/<NNN>-<slug>.sh`.\n"),
    }


def _edit(files: dict, rel: str, old: str, new: str) -> None:
    assert files[rel].count(old) == 1, f"fixture anchor {old!r} not exactly once in {rel}"
    files[rel] = files[rel].replace(old, new)


def _append(files: dict, rel: str, text: str) -> None:
    files[rel] = files[rel] + text


def _released(files: dict) -> dict:
    """The fixture as a user's clone holds it: strip-seed template renamed, no
    maintainer-only paths."""
    out = {rel: text for rel, text in files.items()
           if not rel.startswith(("maintainer/", "platform/"))}
    out[AUDIENCES_REL.replace(".template.md", ".md")] = out.pop(AUDIENCES_REL, _audiences())
    out[AUDIENCES_REL] = None   # `_tree`'s base would otherwise add the template back
    return out


def _canon_tree(tmp_path: Path, files: dict | None = None, *, git: bool = True) -> Path:
    files = _canon_files() if files is None else files
    # `_tree`'s base adds the PR 1 base files; the canon files override them.
    return _tree(tmp_path, files, git=git)


def _rule(root: Path, rule: str) -> subprocess.CompletedProcess:
    return _run(root, "--rule", rule)


def _green(proc: subprocess.CompletedProcess, rule: str) -> None:
    _assert_exit(proc, 0)
    assert f"{rule}: ok" in _out(proc), _out(proc)


def _red(proc: subprocess.CompletedProcess, *needles: str) -> None:
    _assert_exit(proc, 1)
    for needle in needles:
        assert needle in _out(proc), f"the finding does not name {needle!r}:\n{_out(proc)}"


def _not_green(proc: subprocess.CompletedProcess, *needles: str) -> None:
    assert proc.returncode != 0, _out(proc)
    for needle in needles:
        assert needle in _out(proc), f"the output does not name {needle!r}:\n{_out(proc)}"


# --------------------------------------------------------------------------
# the fixture itself
# --------------------------------------------------------------------------

def test_canon_fixture_is_green_on_every_rule(tmp_path):
    root = _canon_tree(tmp_path)
    proc = _run(root)
    _assert_exit(proc, 0)
    for rule_id in ALL_RULES:
        assert f"{rule_id}: ok" in _out(proc), (rule_id, _out(proc))


@pytest.mark.parametrize("rule", PR2_RULES)
def test_each_pr2_rule_runs_alone_and_is_green_on_the_fixture(tmp_path, rule):
    _green(_rule(_canon_tree(tmp_path), rule), rule)


# --------------------------------------------------------------------------
# dev-references (canon-dev-paths)
# --------------------------------------------------------------------------

def test_dev_references_dead_path_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/scripts.md", "\nSee `scripts/missing_tool.py` for the details.\n")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"),
         "dev/scripts.md", "scripts/missing_tool.py")


def test_dev_references_dead_heading_pointer_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/scripts.md", "\nSee `dev/closure.md → No such heading here`.\n")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"),
         "dev/scripts.md", "No such heading here")


def test_dev_references_heading_matches_case_insensitively(tmp_path):
    """ACCEPTS: a heading pointer is a case-insensitive match of the whole heading."""
    files = _canon_files()
    _append(files, "dev/scripts.md", "\nSee `dev/closure.md → when a CHANGE is done`.\n")
    _green(_rule(_canon_tree(tmp_path, files), "dev-references"), "dev-references")


def test_dev_references_heading_inside_a_fence_does_not_count(tmp_path):
    files = _canon_files()
    _append(files, "dev/closure.md", "\n```\n## Fenced heading\n```\n")
    _append(files, "dev/scripts.md", "\nSee `dev/closure.md → Fenced heading`.\n")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"), "Fenced heading")


def test_dev_references_pointer_into_a_file_outside_dev(tmp_path):
    """A pointer to a heading of a non-dev file resolves like any other: live, then dead."""
    files = _canon_files()
    _append(files, "dev/scripts.md", "\nSetup: `docs/onboarding.md → Install`.\n")
    _green(_rule(_canon_tree(tmp_path / "live", files), "dev-references"), "dev-references")
    files = _canon_files()
    _append(files, "dev/scripts.md", "\nSetup: `docs/onboarding.md → Uninstall`.\n")
    _red(_rule(_canon_tree(tmp_path / "dead", files), "dev-references"),
         "dev/scripts.md", "Uninstall")


@pytest.mark.parametrize("command", [
    "python3 scripts/missing_tool.py --rule glossary",
    "bash scripts/migrations/999-missing.sh",
])
def test_dev_references_command_whose_script_is_missing_is_red(tmp_path, command):
    files = _canon_files()
    _append(files, "dev/scripts.md", f"\nRun `{command}`.\n")
    script = command.split()[1]
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"), "dev/scripts.md", script)


def test_dev_references_placeholder_and_command_arguments_accepted(tmp_path):
    """ACCEPTS (base): `python3 scripts/check_canon.py --rule glossary` (only the script
    must exist), `bash scripts/migrations/001-first.sh`, `scripts/migrations/<NNN>-<slug>.sh`
    (a placeholder), and the map's globs."""
    _green(_rule(_canon_tree(tmp_path), "dev-references"), "dev-references")


def test_dev_references_maintainer_path_in_ordinary_text_is_red(tmp_path):
    """PR2-D8: an `exclude:` path outside maintainer-role text is red even when it exists."""
    files = _canon_files()
    _append(files, "dev/scripts.md", "\nThe steps are in `maintainer/MAINTAINER.md`.\n")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"),
         "dev/scripts.md", "maintainer/MAINTAINER.md")


def test_dev_references_missing_maintainer_path_in_maintainer_section_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/writing.md", "`maintainer/MAINTAINER.md`", "`maintainer/NO-SUCH.md`")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"), "maintainer/NO-SUCH.md")


def test_dev_references_missing_design_record_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/decisions.md", "`platform/design.md`", "`platform/no-such-design.md`")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"), "platform/no-such-design.md")


def test_dev_references_released_tree_maintainer_references_are_not_applicable(tmp_path):
    """ACCEPTS: in a released tree (no maintainer/, no platform/) the marked maintainer
    section and the design-record field print `n/a — maintainer-only reference`."""
    root = _canon_tree(tmp_path, _released(_canon_files()))
    proc = _rule(root, "dev-references")
    _green(proc, "dev-references")
    assert "n/a — maintainer-only reference" in _out(proc), _out(proc)


def test_dev_references_released_tree_maintainer_path_in_ordinary_text_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/scripts.md", "\nThe steps are in `maintainer/MAINTAINER.md`.\n")
    root = _canon_tree(tmp_path, _released(files))
    _red(_rule(root, "dev-references"), "dev/scripts.md", "maintainer/MAINTAINER.md")


def test_dev_references_marker_must_be_the_first_body_line(tmp_path):
    """The marker opens the section; a marker further down does not make it maintainer text."""
    files = _canon_files()
    _edit(files, "dev/writing.md", "Applies in the maintainer role.\n\n"
          "review: none — a pointer for the maintainer role.\n\n",
          "review: none — a pointer for the maintainer role.\n\n"
          "Applies in the maintainer role.\n\n")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"), "maintainer/MAINTAINER.md")


# --------------------------------------------------------------------------
# owns-not-here (canon-not-here)
# --------------------------------------------------------------------------

def test_owns_missing_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Owns: how a script is written; portability.\n\n", "")
    _red(_rule(_canon_tree(tmp_path, files), "owns-not-here"), "dev/scripts.md")


def test_two_owns_lines_are_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Owns: how a script is written; portability.\n",
          "Owns: how a script is written.\nOwns: portability.\n")
    _red(_rule(_canon_tree(tmp_path, files), "owns-not-here"), "dev/scripts.md")


def test_not_here_missing_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.\n\n", "")
    _red(_rule(_canon_tree(tmp_path, files), "owns-not-here"), "dev/scripts.md")


def test_not_here_clause_no_owns_phrase_claims_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.",
          "Not here → the colour of the sky: `dev/writing.md`.")
    _red(_rule(_canon_tree(tmp_path, files), "owns-not-here"),
         "dev/scripts.md", "the colour of the sky")


def test_not_here_target_in_dev_missing_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.",
          "Not here → how text is written: `dev/no-such-file.md`.")
    _red(_rule(_canon_tree(tmp_path, files), "owns-not-here"), "dev/no-such-file.md")


def test_not_here_several_entries_on_one_line_accepted(tmp_path):
    """ACCEPTS: `;`-separated entries, each claimed by one phrase of a multi-phrase Owns."""
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.",
          "Not here → how text is written: `dev/writing.md`; the part-kind table: "
          "`dev/map.md`; when a change is done: `dev/closure.md`.")
    _green(_rule(_canon_tree(tmp_path, files), "owns-not-here"), "owns-not-here")


def test_one_owns_phrase_in_two_files_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/writing.md",
          "Owns: how text is written; the present-tense defect list.",
          "Owns: how text is written; the present-tense defect list; portability.")
    _red(_rule(_canon_tree(tmp_path, files), "owns-not-here"),
         "dev/writing.md", "dev/scripts.md")


def test_not_here_external_target_missing_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.",
          "Not here → how text is written: `dev/writing.md`; user setup steps: "
          "`docs/no-such-guide.md`.")
    _red(_rule(_canon_tree(tmp_path, files), "owns-not-here"), "docs/no-such-guide.md")


def test_not_here_external_target_without_owns_is_printed_not_red(tmp_path):
    """ACCEPTS (PR2-D11 deviation, SDD §5.3.3): contract docs gain `Owns:` only in PR 6."""
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.",
          "Not here → how text is written: `dev/writing.md`; user setup steps: "
          "`docs/onboarding.md`.")
    proc = _rule(_canon_tree(tmp_path, files), "owns-not-here")
    _green(proc, "owns-not-here")
    out = _out(proc)
    assert "unclaimed external target" in out and "docs/onboarding.md" in out, out


def test_not_here_external_target_with_owns_must_claim(tmp_path):
    entry = ("Not here → how text is written: `dev/writing.md`; user setup steps: "
             "`docs/onboarding.md`.")
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.", entry)
    _edit(files, "docs/onboarding.md", "# Onboarding\n", "# Onboarding\n\nOwns: user setup steps.\n")
    proc = _rule(_canon_tree(tmp_path / "claimed", files), "owns-not-here")
    _green(proc, "owns-not-here")
    assert "unclaimed external target" not in _out(proc), _out(proc)
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.", entry)
    _edit(files, "docs/onboarding.md", "# Onboarding\n",
          "# Onboarding\n\nOwns: the uninstall procedure.\n")
    _red(_rule(_canon_tree(tmp_path / "unclaimed", files), "owns-not-here"),
         "docs/onboarding.md", "user setup steps")


# --------------------------------------------------------------------------
# kind-coverage (canon-kind-coverage)
# --------------------------------------------------------------------------

def test_kind_coverage_shipped_file_under_no_kind_is_red(tmp_path):
    files = _canon_files()
    files["docs/notes.txt"] = "plain notes\n"
    _red(_rule(_canon_tree(tmp_path, files), "kind-coverage"), "docs/notes.txt")


def test_kind_coverage_shipped_file_under_two_kinds_is_red(tmp_path):
    kinds = KINDS + [("any doc file", ["docs/*"], True)]
    _red(_rule(_canon_tree(tmp_path, _canon_files(kinds)), "kind-coverage"),
         "docs/onboarding.md")


def test_kind_coverage_kind_matching_nothing_is_red(tmp_path):
    kinds = KINDS + [("lens prompt", ["zettelkasten/_system/registries/lenses/*/prompt.md"], False)]
    _red(_rule(_canon_tree(tmp_path, _canon_files(kinds)), "kind-coverage"), "lens prompt")


def test_kind_coverage_kind_without_a_recipe_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/extending.md", _recipe("migration"), "")
    _red(_rule(_canon_tree(tmp_path, files), "kind-coverage"), "migration", "dev/extending.md")


def test_kind_coverage_kind_without_a_closure_row_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/closure.md", _closure_row("migration"), "")
    _red(_rule(_canon_tree(tmp_path, files), "kind-coverage"), "migration", "dev/closure.md")


def test_kind_coverage_kind_without_a_router_row_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/README.md", _router_row("migration"), "")
    _red(_rule(_canon_tree(tmp_path, files), "kind-coverage"), "migration", "dev/README.md")


def test_kind_coverage_counts_files_so_one_directory_holds_several_kinds(tmp_path):
    """ACCEPTS (base): the manifest's `scripts/` entry holds a script and a migration."""
    _green(_rule(_canon_tree(tmp_path), "kind-coverage"), "kind-coverage")


def test_kind_coverage_excluded_file_under_a_shipped_directory_needs_no_kind(tmp_path):
    files = _canon_files()
    files["docs/private/scratch.txt"] = "not shipped\n"
    _green(_rule(_canon_tree(tmp_path, files), "kind-coverage"), "kind-coverage")


def test_kind_coverage_a_kind_with_two_globs(tmp_path):
    """ACCEPTS: one cell names two places."""
    kinds = [(k, (g + ["ENTRY.md"]) if k == "entry" else g, d) for k, g, d in KINDS]
    files = _canon_files(kinds)
    _edit(files, ".engine-manifest.yml", "  - AGENTS.md\n", "  - AGENTS.md\n  - ENTRY.md\n")
    files["ENTRY.md"] = AGENTS_CANON
    _green(_rule(_canon_tree(tmp_path, files), "kind-coverage"), "kind-coverage")


def test_kind_coverage_without_the_map_is_never_green(tmp_path):
    files = _canon_files()
    files["dev/map.md"] = None
    _not_green(_rule(_canon_tree(tmp_path, files), "kind-coverage"), "dev/map.md")


# --------------------------------------------------------------------------
# review-bijection (canon-review-checks)
# --------------------------------------------------------------------------

def test_review_rule_section_no_check_asks_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/scripts.md", "\n## Planted section\n\nA rule nobody reviews.\n")
    _red(_rule(_canon_tree(tmp_path, files), "review-bijection"),
         "dev/scripts.md", "Planted section")


def test_review_check_asking_a_missing_heading_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/review.md",
            "| R6 | Is it fast? | `dev/scripts.md → No such section` | diff | red |\n")
    _red(_rule(_canon_tree(tmp_path, files), "review-bijection"), "No such section")


def test_review_check_asking_outside_dev_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/review.md",
            "| R6 | Can a user install it? | `docs/onboarding.md → Install` | diff | red |\n")
    _red(_rule(_canon_tree(tmp_path, files), "review-bijection"), "docs/onboarding.md")


def test_review_none_without_a_reason_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/review.md", "review: none — this section is the check list itself.",
          "review: none —")
    _red(_rule(_canon_tree(tmp_path, files), "review-bijection"), "dev/review.md")


def test_review_two_checks_asking_one_section_accepted(tmp_path):
    files = _canon_files()
    _append(files, "dev/review.md",
            "| R6 | Is it really done? | `dev/closure.md → When a change is done` | tree | red |\n")
    _green(_rule(_canon_tree(tmp_path, files), "review-bijection"), "review-bijection")


def test_review_sections_of_router_map_and_decisions_need_no_check(tmp_path):
    """ACCEPTS: a file whose preamble declares `review: none — <reason>` is not a rule
    file; its sections need no check ([PR2-review addendum E])."""
    files = _canon_files()
    _append(files, "dev/map.md", "\n## Paths whose names are historical\n\nNone yet.\n")
    _append(files, "dev/README.md", "\n## Clone policy\n\nA user's clone does not edit dev/.\n")
    _append(files, "dev/decisions.md", "\n## ADR triggers\n\nA new registry.\n")
    _green(_rule(_canon_tree(tmp_path, files), "review-bijection"), "review-bijection")


def test_review_an_undeclared_non_rule_file_is_a_rule_file(tmp_path):
    """[PR2-review addendum E] The repro M5b: `dev/map.md` is exempt only because a
    list in the check names it. Without its preamble declaration it is a rule file,
    and an unasked section in it is red."""
    files = _canon_files()
    _edit(files, "dev/map.md", FILE_REVIEW_NONE["map"] + "\n\n", "")
    _append(files, "dev/map.md", "\n## A planted rule\n\nEvery path has one owner.\n")
    _red(_rule(_canon_tree(tmp_path, files), "review-bijection"), "dev/map.md", "A planted rule")


def test_review_a_file_declaration_without_a_reason_is_red(tmp_path):
    """[PR2-review addendum E] The file-scope line carries its reason, as the section
    line does."""
    files = _canon_files()
    _edit(files, "dev/map.md", FILE_REVIEW_NONE["map"], "review: none —")
    _red(_rule(_canon_tree(tmp_path, files), "review-bijection"), "dev/map.md")


def test_review_a_rule_file_may_declare_itself_exempt(tmp_path):
    """[PR2-review addendum E] SIBLING: the declaration is what exempts, not the
    file name — a file outside today's list that declares it is not a rule file."""
    files = _canon_files()
    _edit(files, "dev/scripts.md", "Not here → how text is written: `dev/writing.md`.\n\n",
          "Not here → how text is written: `dev/writing.md`.\n\n"
          "review: none — a planted catalog; it states no rule.\n\n")
    _append(files, "dev/scripts.md", "\n## Planted catalog\n\nWhat exists.\n")
    _edit(files, "dev/review.md",
          "| R5 | Does the script run everywhere? | `dev/scripts.md → Portability` | diff | red |\n", "")
    _green(_rule(_canon_tree(tmp_path, files), "review-bijection"), "review-bijection")


def test_review_subsections_need_no_check(tmp_path):
    """ACCEPTS (base): the `###` recipe headings of extending.md are under one asked `##`."""
    _green(_rule(_canon_tree(tmp_path), "review-bijection"), "review-bijection")


def test_review_without_the_review_file_is_never_green(tmp_path):
    files = _canon_files()
    files["dev/review.md"] = None
    _not_green(_rule(_canon_tree(tmp_path, files), "review-bijection"), "dev/review.md")


# --------------------------------------------------------------------------
# hot-facts (canon-hot-facts)
# --------------------------------------------------------------------------

def test_hot_facts_authorship_bullet_without_home_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "AGENTS.md", "## 2. Authorship\n\n",
          "## 2. Authorship\n\n- A planted fact that names no home.\n")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "AGENTS.md", "planted fact")


def test_hot_facts_hard_rule_pointing_at_a_missing_dev_file_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "AGENTS.md", "→ dev/scripts.md.", "→ dev/no-such-file.md.")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "dev/no-such-file.md")


def test_hot_facts_hard_rule_homed_outside_dev_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "AGENTS.md", "→ dev/scripts.md.", "→ docs/onboarding.md.")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "AGENTS.md")


@pytest.mark.parametrize("home, why", [
    ("zettelkasten/_system/docs/planted.md → Granted", None),
    ("zettelkasten/_system/docs/planted.md", None),
    ("zettelkasten/_system/docs/planted.md → No such heading", "No such heading"),
    ("zettelkasten/_system/docs/no-such-file.md", "no-such-file.md"),
    ("zettelkasten/_system/registries/planted.md", "names no home"),
], ids=["heading", "document", "dead-heading", "dead-document", "not-a-contract-document"])
def test_hot_facts_a_contract_document_is_a_home(tmp_path, home, why):
    """A hard rule may live in a contract document; its pointer is resolved as
    one into `dev/` is."""
    files = _canon_files()
    files["zettelkasten/_system/docs/planted.md"] = "# Planted\n\n## Granted\n\nText.\n"
    files["zettelkasten/_system/registries/planted.md"] = "# Planted\n"
    _edit(files, "AGENTS.md", "→ dev/scripts.md.", f"→ {home}.")
    proc = _rule(_canon_tree(tmp_path, files), "hot-facts")
    if why is None:
        _green(proc, "hot-facts")
    else:
        _red(proc, "AGENTS.md", why)


def test_hot_facts_home_must_end_the_bullet(tmp_path):
    files = _canon_files()
    _edit(files, "AGENTS.md",
          "- Scripts run on Windows Git Bash, macOS bash 3.2 and Linux → dev/scripts.md.",
          "- Scripts run everywhere → dev/scripts.md, and some words follow the home.")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "AGENTS.md")


def test_hot_facts_heading_pointer_must_resolve(tmp_path):
    files = _canon_files()
    _edit(files, "AGENTS.md", "→ dev/closure.md → What moves, per part kind",
          "→ dev/closure.md → No such heading")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "No such heading")


def test_hot_facts_a_bullet_stripped_to_prose_is_red(tmp_path):
    """[PR2-review addendum F] The repro M1: a hot fact with its `- ` removed is no
    longer read as a bullet and passed unchecked. A prose line inside the
    Authorship section is red — even one that still ends with a home."""
    files = _canon_files()
    _edit(files, "AGENTS.md",
          "- This repository is the engine's source and its maintainer's live instance → dev/README.md\n",
          "This repository is the engine's source and its maintainer's live instance → dev/README.md\n")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "AGENTS.md:9")


def test_hot_facts_prose_in_the_hard_rules_is_red(tmp_path):
    """[PR2-review addendum F] A prose line among the hard rules, with no home."""
    files = _canon_files()
    _edit(files, "AGENTS.md", "## 4. Hard rules\n\n",
          "## 4. Hard rules\n\nA planted rule written as a sentence.\n\n")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "planted rule")


def test_hot_facts_a_label_introducing_bullets_is_green(tmp_path):
    """[PR2-review addendum F] SIBLING: a line ending in `:` that introduces the
    bullets after it (the real entry groups its Authorship facts this way: "In the
    maintainer's clone:") states no fact and stays green."""
    files = _canon_files()
    _edit(files, "AGENTS.md", "## 2. Authorship\n\n",
          "## 2. Authorship\n\nIn the maintainer's clone:\n\n")
    _green(_rule(_canon_tree(tmp_path, files), "hot-facts"), "hot-facts")


def test_hot_facts_accepted_forms(tmp_path):
    """ACCEPTS (base): `→ dev/x.md`, a trailing period, `(`→ dev/x.md`).`,
    `→ dev/x.md → Heading` and `→ section 6`."""
    _green(_rule(_canon_tree(tmp_path), "hot-facts"), "hot-facts")


def test_hot_facts_maintainer_pointer_must_exist_in_the_authoring_tree(tmp_path):
    files = _canon_files()
    files["maintainer/MAINTAINER.md"] = None
    files["maintainer/README.md"] = "# Something else\n"
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "maintainer/MAINTAINER.md")


def test_hot_facts_maintainer_pointer_is_not_checked_in_a_released_tree(tmp_path):
    root = _canon_tree(tmp_path, _released(_canon_files()))
    _green(_rule(root, "hot-facts"), "hot-facts")


# --------------------------------------------------------------------------
# decisions (canon-decisions)
# --------------------------------------------------------------------------

def test_decisions_duplicate_number_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/decisions.md",
            "\n### ADR-002: A second record under one number\n\n**Status:** live\n\nText.\n")
    _red(_rule(_canon_tree(tmp_path, files), "decisions"), "ADR-002")


def test_decisions_entry_without_status_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/decisions.md", "**Status:** live\n\nThe base", "The base")
    _red(_rule(_canon_tree(tmp_path, files), "decisions"), "ADR-001")


def test_decisions_unknown_status_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/decisions.md", "**Status:** live\n", "**Status:** probably\n")
    _red(_rule(_canon_tree(tmp_path, files), "decisions"), "ADR-001")


def test_decisions_status_naming_an_absent_number_is_red(tmp_path):
    files = _canon_files()
    _edit(files, "dev/decisions.md", "superseded by ADR-002", "superseded by ADR-099")
    _red(_rule(_canon_tree(tmp_path, files), "decisions"), "ADR-099")


def test_decisions_operational_file_citing_a_number_is_red(tmp_path):
    files = _canon_files()
    _append(files, "dev/writing.md", "\nThis rule exists because of ADR-001.\n")
    _red(_rule(_canon_tree(tmp_path, files), "decisions"), "dev/writing.md", "ADR-001")


def test_decisions_router_may_cite_a_number(tmp_path):
    """ACCEPTS (base): `dev/README.md` cites ADR-001; refines / superseded statuses resolve."""
    _green(_rule(_canon_tree(tmp_path), "decisions"), "decisions")


def test_decisions_a_log_whose_entries_parse_as_none_is_never_green(tmp_path):
    """[PR2-review addendum G] The repro M2: every `### ADR-` heading demoted to
    `## ADR-` leaves a log full of records and zero parsed entries — the rule must
    not read that as `ok, 0 decision entries`."""
    files = _canon_files()
    files["dev/decisions.md"] = files["dev/decisions.md"].replace("### ADR-", "## ADR-")
    assert "## ADR-001" in files["dev/decisions.md"]
    proc = _rule(_canon_tree(tmp_path, files), "decisions")
    _not_green(proc, "dev/decisions.md")


def test_decisions_counts_the_entries_it_parsed(tmp_path):
    """[PR2-review addendum G] SIBLING: the fixture's three entries parse and the
    rule is green."""
    proc = _rule(_canon_tree(tmp_path), "decisions")
    _green(proc, "decisions")
    assert "3 decision entries" in _out(proc), _out(proc)


def test_decisions_without_the_log_is_never_green(tmp_path):
    files = _canon_files()
    files["dev/decisions.md"] = None
    _not_green(_rule(_canon_tree(tmp_path, files), "decisions"), "dev/decisions.md")


# --------------------------------------------------------------------------
# write-zones (canon-write-zones)
# --------------------------------------------------------------------------

def test_write_zones_dev_in_owner_space_is_red(tmp_path):
    files = _canon_files()
    _edit(files, ".engine-manifest.yml", "  - dev/\n", "")
    _edit(files, ".engine-manifest.yml", "exclude:\n", "exclude:\n  - dev/\n")
    _red(_rule(_canon_tree(tmp_path, files), "write-zones"), "dev/")


def test_write_zones_green_when_dev_ships_as_engine(tmp_path):
    _green(_rule(_canon_tree(tmp_path), "write-zones"), "write-zones")


# --------------------------------------------------------------------------
# docs-reachable (composition row, R11)
# --------------------------------------------------------------------------

def _reachable(root: Path) -> subprocess.CompletedProcess:
    if not COMPOSITION.is_file():
        pytest.fail("scripts/check_composition.py is missing")
    return subprocess.run(
        [sys.executable, str(COMPOSITION), "--root", str(root), "--only", "docs-reachable"],
        capture_output=True, encoding="utf-8", errors="replace", timeout=300,
        env=dict(os.environ),
    )


def test_docs_reachable_green_on_the_fixture(tmp_path):
    _assert_exit(_reachable(_canon_tree(tmp_path)), 0)


def test_docs_reachable_unnamed_doc_is_red(tmp_path):
    """The map's `docs/*.md` glob does not reach it: a glob is not a pointer."""
    files = _canon_files()
    files["docs/extra.md"] = "# Extra\n"
    proc = _reachable(_canon_tree(tmp_path, files))
    _assert_exit(proc, 1)
    assert "docs/extra.md" in _out(proc), _out(proc)


def test_docs_reachable_through_a_reachable_doc(tmp_path):
    """ACCEPTS: map → docs/onboarding.md → docs/extra.md."""
    files = _canon_files()
    files["docs/extra.md"] = "# Extra\n"
    _append(files, "docs/onboarding.md", "\nMore in `docs/extra.md`.\n")
    _assert_exit(_reachable(_canon_tree(tmp_path, files)), 0)


def test_docs_reachable_a_directory_pointer_reaches_no_doc(tmp_path):
    """[PR2-review addendum D] A code span ending in `/` names a directory, not a
    doc: `dev/map.md → Part kinds` home cells hold `docs/` and `dev/`, so counting
    it would reach every new doc by construction. The repro: a new doc nothing
    names, beside a directory pointer to its folder, is red. The sibling — a doc
    named from a reachable doc — is `test_docs_reachable_through_a_reachable_doc`."""
    files = _canon_files()
    files["docs/orphan.md"] = "# Orphan\n"
    _append(files, "dev/map.md", "\nEvery user doc lives in `docs/`.\n")
    proc = _reachable(_canon_tree(tmp_path, files))
    _assert_exit(proc, 1)
    assert "docs/orphan.md" in _out(proc), _out(proc)


def test_docs_reachable_a_chain_no_root_reaches_is_red(tmp_path):
    files = _canon_files()
    files["docs/a.md"] = "# A\n\nSee `docs/b.md`.\n"
    files["docs/b.md"] = "# B\n\nSee `docs/a.md`.\n"
    proc = _reachable(_canon_tree(tmp_path, files))
    _assert_exit(proc, 1)
    assert "docs/a.md" in _out(proc) and "docs/b.md" in _out(proc), _out(proc)


def test_docs_reachable_ignores_kinds_that_are_not_docs(tmp_path):
    files = _canon_files()
    files["scripts/helper.py"] = "# a helper nobody names\n"
    _assert_exit(_reachable(_canon_tree(tmp_path, files)), 0)


# --------------------------------------------------------------------------
# --resolve (AC6, AC14)
# --------------------------------------------------------------------------

RESOLVE_LIVE = [
    "`dev/closure.md`",
    "`dev/closure.md → When a change is done`",
    "`dev/closure.md → what moves, per part kind`",
    "`zettelkasten/_system/docs/SYSTEM_CONFIG.md §2`",
    "`docs/onboarding.md → Install`",
]
RESOLVE_DEAD = [
    "`dev/no-such.md`",
    "`dev/closure.md → No such heading`",
    "`zettelkasten/_system/docs/SYSTEM_CONFIG.md §9`",
    "`docs/onboarding.md → Uninstall`",
]


def _resolve(tmp_path: Path, lines, *, base: Path | None = None) -> tuple:
    root = _canon_tree(base or tmp_path)
    target = tmp_path / "anchor-map.md"
    target.write_text("# Anchor map\n\n" + "".join(f"- {ln}\n" for ln in lines), encoding="utf-8")
    return root, target, _run(root, "--resolve", str(target))


def test_resolve_all_live_exits_0(tmp_path):
    _, _, proc = _resolve(tmp_path, RESOLVE_LIVE)
    _assert_exit(proc, 0)


def test_resolve_reports_each_unresolved_pointer_by_line(tmp_path):
    lines = RESOLVE_LIVE + RESOLVE_DEAD
    _, target, proc = _resolve(tmp_path, lines)
    _assert_exit(proc, 1)
    dead_lines = {3 + len(RESOLVE_LIVE) + i for i in range(len(RESOLVE_DEAD))}
    reported = {int(n) for n in re.findall(re.escape(target.name) + r":(\d+)", _out(proc))}
    assert reported == dead_lines, (reported, _out(proc))


def test_resolve_unreadable_file_could_not_run(tmp_path):
    root = _canon_tree(tmp_path)
    _assert_exit(_run(root, "--resolve", str(tmp_path / "absent.md")), 2)


def test_resolve_on_a_non_ascii_root(tmp_path):
    """The resolver on a tree whose path holds non-ASCII characters."""
    _, _, proc = _resolve(tmp_path, RESOLVE_LIVE + RESOLVE_DEAD[:1],
                          base=tmp_path / "дерево-проверки")
    _assert_exit(proc, 1)
    assert "dev/no-such.md" in _out(proc), _out(proc)


# --------------------------------------------------------------------------
# glossary — PR 2 additions (PR2-D9, PR2-D13)
# --------------------------------------------------------------------------

def test_decision_bodies_are_not_exempt_from_the_glossary(tmp_path):
    """No ADR-range exemption (SDD §5.3.3 as amended): a banned word in a decision
    body is a finding like anywhere else."""
    files = _canon_files()
    _append(files, "dev/decisions.md", f"\nEvery {F1} runs a clone.\n")
    root = _canon_tree(tmp_path, files)
    proc = _rule(root, "glossary")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "dev/decisions.md"), _out(proc)


# --------------------------------------------------------------------------
# the real tree — PR 2 end state (green once dev/ and the new AGENTS.md land)
# --------------------------------------------------------------------------

@pytest.mark.parametrize("rule", PR2_RULES)
def test_real_tree_pr2_rule_is_green(rule):
    """[end state · G1 + G4 + G6] Red until the rule is active AND the canon it checks exists."""
    _green(_rule(_REPO, rule), rule)


def test_real_tree_docs_are_reachable():
    """[end state · G1 + G4] every engine doc reachable from the router or the map."""
    _assert_exit(_reachable(_REPO), 0)


GLOSSARY_TERMS = (
    "user", "owner", "maintainer", "instance", "clone", "skeleton", "engine", "owner data",
    "record", "knowledge note", "hub", "lens", "role", "tick", "batch", "manifest", "seed",
    "template", "clarification", "migration", "retirement", "published interface",
    "forwarder", "host harness", "concierge",
    "minder memory",   # the product-name row: forms per context, keyed by the prose name
)


def _glossary_terms() -> set:
    text = (_REPO / GLOSSARY_REL).read_text(encoding="utf-8")
    terms = set()
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and not set(cells[0]) <= set("-: "):
            terms.add(cells[0].strip("*` ").casefold())
    return terms


@pytest.mark.parametrize("term", GLOSSARY_TERMS)
def test_real_glossary_has_a_row_for_every_sdd_term(term):
    """[end state · G4] SDD §5.3 `glossary.md` row: every listed term has a Terms row
    (term cell equal to the term, case-insensitive)."""
    assert term in _glossary_terms(), sorted(_glossary_terms())


def test_real_glossary_never_spells_the_former_product_name():
    """PR2-D13: the former name's only ban home is the residue probe (`RESIDUE_EXCLUDE`)."""
    sys.path.insert(0, str(_REPO / "scripts"))
    import check_update  # noqa: PLC0415

    token = check_update.LEGACY_TOKEN
    text = (_REPO / GLOSSARY_REL).read_text(encoding="utf-8")
    assert not re.search(rf"(?i)(?<![a-z]){re.escape(token)}(?![a-z])", text)


def test_real_glossary_points_at_writing():
    """[end state · G4] PR2-D13: the glossary gains `Not here → … dev/writing.md`."""
    text = (_REPO / GLOSSARY_REL).read_text(encoding="utf-8")
    assert any(ln.startswith("Not here →") and "writing.md" in ln for ln in text.splitlines())


def test_real_glossary_declares_no_decision_range_exemption():
    """SDD §5.3.3 as amended: the header's history list holds the CHANGELOG only."""
    text = (_REPO / GLOSSARY_REL).read_text(encoding="utf-8")
    paths = re.findall(r"^\s*-\s*path:\s*(\S+)\s*$", text, re.M)
    assert paths == ["docs/CHANGELOG.md"], paths


# --------------------------------------------------------------------------
# R14 — a file that applies only in the maintainer role
# --------------------------------------------------------------------------
#
# It opens with its `Owns:` line, then its `Not here →` lines, then the line
# `Applies in the maintainer role.`; the whole file is then maintainer text for
# dev-references (R4's file-level form).

MAINTAINER_FILE_REL = "dev/release.md"
_RELEASE_OWNS = "Owns: versioning and the release.\n\n"
_RELEASE_NOT_HERE = "Not here → what moves with a change: `dev/closure.md`.\n\n"
_RELEASE_MARKER = "Applies in the maintainer role.\n\n"
_RELEASE_BODY = ("## Steps\n\nreview: none — the steps are the maintainer's.\n\n"
                 "Tag from the machine described in `maintainer/MAINTAINER.md`.\n")


def _maintainer_file(order=(_RELEASE_OWNS, _RELEASE_NOT_HERE, _RELEASE_MARKER)) -> dict:
    files = _canon_files()
    files[MAINTAINER_FILE_REL] = "# Releasing\n\n" + "".join(order) + _RELEASE_BODY
    return files


@pytest.mark.parametrize("rule", ["owns-not-here", "dev-references"])
def test_maintainer_file_owns_then_not_here_then_marker_accepted(tmp_path, rule):
    _green(_rule(_canon_tree(tmp_path, _maintainer_file()), rule), rule)


@pytest.mark.parametrize("order", [
    (_RELEASE_MARKER, _RELEASE_OWNS, _RELEASE_NOT_HERE),
    (_RELEASE_OWNS, _RELEASE_MARKER, _RELEASE_NOT_HERE),
], ids=["marker-first", "marker-between"])
def test_maintainer_file_marker_out_of_order_is_red(tmp_path, order):
    _red(_rule(_canon_tree(tmp_path, _maintainer_file(order)), "owns-not-here"),
         MAINTAINER_FILE_REL)


def test_maintainer_file_reference_not_applicable_in_a_released_tree(tmp_path):
    root = _canon_tree(tmp_path, _released(_maintainer_file()))
    proc = _rule(root, "dev-references")
    _green(proc, "dev-references")
    assert "n/a — maintainer-only reference" in _out(proc), _out(proc)


# --------------------------------------------------------------------------
# R15 — kind coverage in a released tree: a renamed seed keeps its kind
# --------------------------------------------------------------------------

def test_kind_coverage_released_tree_renamed_template_is_covered(tmp_path):
    """`AUDIENCES.template.md` ships as `AUDIENCES.md`; mapped through
    `lib.manifest.strip_template_suffix`, it stays under the `registry template` kind."""
    root = _canon_tree(tmp_path, _released(_canon_files()))
    _green(_rule(root, "kind-coverage"), "kind-coverage")


def test_kind_coverage_released_tree_renamed_template_without_its_kind_is_red(tmp_path):
    kinds = [k for k in KINDS if k[0] != "registry template"]
    root = _canon_tree(tmp_path, _released(_canon_files(kinds)))
    _red(_rule(root, "kind-coverage"), "AUDIENCES")


# --------------------------------------------------------------------------
# R18 — contract-anchors: an anchor into a document that no longer exists
# --------------------------------------------------------------------------
#
# An anchor whose target document is absent is the stale pointer this rule exists
# for. Red, naming the document: a contract-document name the manifest lists under
# `retired:` (any anchor form — `→ Heading`, `«Heading»`, `§n`, a Markdown link);
# and a path-qualified pointer into `dev/` or the contract-docs directory that does
# not exist. A retired one is reported as `retired: <path>`; the new home is named
# when the retirement declares it (the declaration has no machine-readable field
# today — finding — so only `retired: <path>` is pinned).

RETIRED_DOC = "zettelkasten/_system/docs/ENGINE_MAP.md"


def _retired_anchor_tree(tmp_path: Path, line: str) -> Path:
    files = {
        ".engine-manifest.yml": MANIFEST + f"retired:\n  - {RETIRED_DOC}\n",
        "zettelkasten/_system/docs/SYSTEM_CONFIG.md": SYSTEM_CONFIG,
        "docs/ref.md": "# Ref\n\n" + line + "\n",
    }
    return _tree(tmp_path, files)


@pytest.mark.parametrize("line", [
    "See `ENGINE_MAP.md → Engine paths`.",
    "See ENGINE_MAP → Engine paths",
    "See ENGINE_MAP.md «Engine paths».",
    "See `ENGINE_MAP.md` §2 for the map.",
    f"See [the map](../{RETIRED_DOC}#engine-paths).",
], ids=["arrow-code", "arrow-bare", "guillemets", "section", "link"])
def test_anchor_into_a_retired_document_is_red(tmp_path, line):
    proc = _run(_retired_anchor_tree(tmp_path, line), "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "docs/ref.md") == {3}, _out(proc)
    assert f"retired: {RETIRED_DOC}" in _out(proc), _out(proc)


@pytest.mark.parametrize("pointer", [
    "dev/no-such-file.md → Some heading",
    "zettelkasten/_system/docs/NO_SUCH_DOC.md → Some heading",
])
def test_path_qualified_anchor_into_a_missing_document_is_red(tmp_path, pointer):
    proc = _run(_retired_anchor_tree(tmp_path, f"See `{pointer}`."), "--rule", "contract-anchors")
    _assert_exit(proc, 1)
    assert pointer.split(" → ")[0] in _out(proc), _out(proc)


@pytest.mark.parametrize("line", [
    "See `SYSTEM_CONFIG.md → Cross-skill exclusion`.",
    "See `dev/glossary.md → Glossary`.",
], ids=["contract-doc", "canon-doc"])
def test_live_anchor_beside_a_retired_document_accepted(tmp_path, line):
    proc = _run(_retired_anchor_tree(tmp_path, line), "--rule", "contract-anchors")
    _assert_exit(proc, 0)


# --------------------------------------------------------------------------
# PR 2 review fix round — heading pointers into the entry
# --------------------------------------------------------------------------
#
# `AGENTS.md` is pointed at from user docs and maintainer docs
# (`AGENTS.md → <heading>`). Its headings are numbered sections that get renamed; a pointer at a heading that no longer exists sends
# the reader nowhere. `--resolve` sees it file by file; no rule runs it, so the
# canon check passes over them.

def test_a_dead_heading_pointer_into_the_entry_is_red(tmp_path):
    """[PR2-review addendum C] A shipped doc and a maintainer doc each point at an
    `AGENTS.md` heading that does not exist: the canon check (every active rule)
    is red and names both lines."""
    files = _canon_files()
    _append(files, "docs/onboarding.md",
            "\nThe gates are listed in `AGENTS.md → Verification — run before finishing`.\n")
    _append(files, "maintainer/MAINTAINER.md",
            "\nThe boundary is `AGENTS.md → Engine vs data — the boundary`.\n")
    proc = _run(_canon_tree(tmp_path, files))
    _assert_exit(proc, 1)
    assert _reported_lines(proc, "docs/onboarding.md"), _out(proc)
    assert _reported_lines(proc, "maintainer/MAINTAINER.md"), _out(proc)


def test_a_live_heading_pointer_into_the_entry_is_green(tmp_path):
    """[PR2-review addendum C] SIBLING: pointers at headings the entry holds."""
    files = _canon_files()
    _append(files, "docs/onboarding.md", "\nWho writes what: `AGENTS.md → 2. Authorship`.\n")
    _append(files, "maintainer/MAINTAINER.md",
            "\nOwner data: `AGENTS.md → 6. Owner data → the skill that writes it`.\n")
    proc = _run(_canon_tree(tmp_path, files))
    _assert_exit(proc, 0)


def _docs_pointing_into_the_entry() -> list[Path]:
    sys.path.insert(0, str(_REPO / "scripts"))
    from lib import manifest as manifest_lib  # noqa: PLC0415

    shipped = manifest_lib.scan_targets(_REPO, manifest_lib.load_manifest(_REPO))
    maintainer = sorted((_REPO / "maintainer").rglob("*.md"))
    out = []
    for path in [p for p in shipped if p.suffix == ".md"] + maintainer:
        text = path.read_text(encoding="utf-8", errors="replace")
        if "AGENTS.md →" in text:
            out.append(path)
    return out


def test_real_tree_heading_pointers_into_the_entry_resolve():
    """[PR2-review addendum C] On the real tree every `AGENTS.md → <heading>`
    pointer in a shipped or maintainer doc names a heading the file holds (read through `--resolve`, the one pointer resolver)."""
    dead = []
    for path in _docs_pointing_into_the_entry():
        proc = _run(_REPO, "--resolve", str(path))
        for line in proc.stdout.splitlines():
            if "`AGENTS.md →" in line:
                dead.append(line.replace(str(_REPO) + "/", ""))
    assert not dead, "dead heading pointers into the entry:\n" + "\n".join(dead)


# --------------------------------------------------------------------------
# PR 2 Linux verify — "shipped" is what the release ships
# --------------------------------------------------------------------------
#
# Running a script writes bytecode beside it (`scripts/__pycache__/*.pyc`) in
# every clone; pytest leaves `.pytest_cache/`. The release copies a manifest
# entry's files without those build artifacts (`release_engine.copy_path`), so
# they are not shipped — and a check that enumerates shipped files must not see
# them either, tracked or not, ignored or not, with or without git: the
# post-update `dev-canon` probe runs these rules in every user's clone, where a
# false red is a broken update the user did not cause. One definition: the
# files the release copies.

PYC = b"\x61\x0d\x0d\x0a" + b"\x00" * 12 + b"bytecode"
ARTIFACTS = {
    "scripts/__pycache__/check_canon.cpython-39.pyc": PYC,
    "scripts/check_canon.pyc": PYC,
}


@pytest.mark.parametrize("state", ["untracked", "tracked", "no-git"])
def test_kind_coverage_never_counts_bytecode(tmp_path, state):
    """[PR2 Linux verify · kind-coverage] Bytecode under an engine path is under
    no kind and is not shipped: green, untracked (a user's clone after a run),
    force-tracked (the throwaway copy's `add -f`) or in a tree without git."""
    files = _canon_files()
    if state == "tracked":
        files.update(ARTIFACTS)
        root = _canon_tree(tmp_path, files, git=True)
    else:
        root = _canon_tree(tmp_path, files, git=(state != "no-git"))
        for rel, data in ARTIFACTS.items():
            _write(root / rel, data)
    _green(_rule(root, "kind-coverage"), "kind-coverage")


def test_kind_coverage_still_reds_a_tracked_kindless_file_beside_bytecode(tmp_path):
    """[PR2 Linux verify · kind-coverage] SIBLING: the artifact rule is not a
    blanket skip — a real file under an engine path that no kind covers is red."""
    files = _canon_files()
    files["scripts/notes.txt"] = "a tracked file no kind covers\n"
    root = _canon_tree(tmp_path, files)
    for rel, data in ARTIFACTS.items():
        _write(root / rel, data)
    _red(_rule(root, "kind-coverage"), "scripts/notes.txt")


def test_glossary_never_reads_a_build_artifact(tmp_path):
    """[PR2 Linux verify · glossary] The corpus is shipped files: a banned word in
    pytest's cache under an engine path is not a finding."""
    root = _canon_tree(tmp_path)
    _write(root / "scripts" / ".pytest_cache" / "README.md", f"# cache\n\nA {F1} wrote this.\n")
    _green(_rule(root, "glossary"), "glossary")


def _release_set(root: Path) -> set[str]:
    """The files the release copies for `root`'s manifest, by the release's own
    copier (template names kept, so the set is comparable source to source)."""
    sys.path.insert(0, str(_REPO / "scripts"))
    import release_engine  # noqa: PLC0415
    from lib.manifest import load_manifest  # noqa: PLC0415

    manifest = load_manifest(root)
    target = root.parent / "release-target"
    for section in ("engine", "template"):
        for entry in manifest.get(section) or []:
            release_engine.copy_path(root, target, entry, strip_template=False, dry_run=False,
                                     manifest=manifest, skipped={})
    return {p.relative_to(target).as_posix() for p in target.rglob("*")
            if p.is_file() or p.is_symlink()}


def test_the_release_and_the_checks_agree_on_the_shipped_set(tmp_path):
    """[PR2 Linux verify · one definition] On one tree holding bytecode, a pytest
    cache, a git-ignored file and an untracked new file under engine paths, the
    release's copy, `lib.manifest.scan_targets` (portability, personal-data) and
    the canon check's shipped set (kind-coverage, docs-reachable) are the same
    set of files."""
    sys.path.insert(0, str(_REPO / "scripts"))
    import check_canon  # noqa: PLC0415
    from lib.manifest import load_manifest, scan_targets  # noqa: PLC0415

    files = _canon_files()
    files[".gitignore"] = ".DS_Store\n__pycache__/\n*.py[cod]\n.pytest_cache/\n"
    root = _canon_tree(tmp_path, files)
    for rel, data in ARTIFACTS.items():
        _write(root / rel, data)
    _write(root / "scripts" / ".pytest_cache" / "README.md", "# pytest cache\n")
    _write(root / "scripts" / ".DS_Store", b"\x00\x00\x00\x01Bud1")
    _write(root / "scripts" / "new_tool.py", "print('untracked, not ignored')\n")

    released = _release_set(root)
    scanned = {p.relative_to(root).as_posix()
               for p in scan_targets(root, load_manifest(root), suffixes=None)}
    canon = set(check_canon.Canon(root).shipped())
    assert released, "the release copied nothing — the fixture is wrong"
    assert not {r for r in released if r.endswith(".pyc") or "__pycache__" in r}, released
    assert scanned == released, (sorted(scanned - released), sorted(released - scanned))
    assert canon == released, (sorted(canon - released), sorted(released - canon))


# The release skips a discovery entry that is not a link into the engine skills
# source — the maintainer-only review skill's `.claude/skills/<name>` link points
# into `maintainer/skills/`. One set: `lib.manifest.shipped_files` decides that
# skip, and the release, `scan_targets` and the canon check inherit it.

DISCOVERY = ".claude/skills"
SOURCE_SKILLS = "integrations/skills"
MAINT_SKILLS = "maintainer/skills"


def _discovery_tree(tmp_path: Path) -> Path:
    root = (tmp_path / "discovery").resolve()
    files = {
        ".engine-manifest.yml": (f"engine:\n  - .engine-manifest.yml\n  - {DISCOVERY}/\n"
                                 f"  - {SOURCE_SKILLS}/\ntemplate:\nexclude:\n  - maintainer/\n"),
        f"{SOURCE_SKILLS}/minder-mem-save/SKILL.md": "---\nname: minder:mem:save\n---\n",
        f"{MAINT_SKILLS}/minder-mem-review/SKILL.md": "---\nname: minder:mem:review\n---\n",
    }
    for rel, text in files.items():
        _write(root / rel, text)
    (root / DISCOVERY).mkdir(parents=True)
    os.symlink(f"../../{SOURCE_SKILLS}/minder-mem-save", root / DISCOVERY / "minder-mem-save")
    os.symlink(f"../../{MAINT_SKILLS}/minder-mem-review", root / DISCOVERY / "minder-mem-review")
    _git(root.parent, "init", "--quiet", str(root))
    _git(root, "config", "user.email", "canon@test")
    _git(root, "config", "user.name", "canon")
    _git(root, "add", "-A")
    _git(root, "commit", "--quiet", "-m", "seed")
    return root


def _four_sets(root: Path) -> dict[str, set[str]]:
    sys.path.insert(0, str(_REPO / "scripts"))
    import check_canon  # noqa: PLC0415
    from lib.manifest import load_manifest, scan_targets, shipped_files  # noqa: PLC0415

    manifest = load_manifest(root)
    return {
        "shipped_files": set(shipped_files(root, manifest).paths),
        "Canon.shipped": set(check_canon.Canon(root).shipped()),
        "scan_targets": {p.relative_to(root).as_posix()
                         for p in scan_targets(root, manifest, suffixes=None)},
        "release": _release_set(root),
    }


def test_a_maintainer_only_discovery_link_ships_nowhere(tmp_path):
    """[PR2 Linux verify · one set] A `.claude/skills/<x>` link into
    `maintainer/skills/` is in none of the four sets: not `shipped_files`, not
    the canon check's shipped set, not `scan_targets` (nothing at or under it),
    not the release's copy."""
    sets = _four_sets(_discovery_tree(tmp_path))
    link = f"{DISCOVERY}/minder-mem-review"
    held = {name: sorted(p for p in paths if p == link or p.startswith(link + "/")
                         or p.startswith(MAINT_SKILLS + "/"))
            for name, paths in sets.items()}
    assert not any(held.values()), held


def test_an_engine_discovery_link_ships_everywhere(tmp_path):
    """[PR2 Linux verify · one set] SIBLING: a link into the engine skills source
    ships — the link in `shipped_files` and the canon check's set, its skill file
    in `scan_targets` (which reads files, so it sees the source's), and the
    dereferenced skill file in the release's copy."""
    sets = _four_sets(_discovery_tree(tmp_path))
    link = f"{DISCOVERY}/minder-mem-save"
    assert link in sets["shipped_files"], sets["shipped_files"]
    assert link in sets["Canon.shipped"], sets["Canon.shipped"]
    assert f"{SOURCE_SKILLS}/minder-mem-save/SKILL.md" in sets["scan_targets"], sets["scan_targets"]
    assert f"{link}/SKILL.md" in sets["release"], sets["release"]


def test_real_release_copies_exactly_the_shipped_files(tmp_path):
    """[PR2 Linux verify · one set] On the real tree, the release's copy equals
    `shipped_files` under exactly three mappings, applied here explicitly:

    - a shipped symlink under `.claude/skills/` or `.agents/skills/` is dereferenced: it becomes the
      shipped files under its target, re-rooted at the link (a link to a file
      becomes that one file);
    - a name of `ownership.MOVED` is dereferenced the same way, and no other link is;
    - a strip-seed `template:` file entry (one not under `seed_skill:`) lands
      under `strip_template_suffix` of its name.

    Every other shipped path lands as itself. A shipped path that maps to no
    file stays in the expected set as itself, so a path the release silently
    drops shows up as a difference."""
    sys.path.insert(0, str(_REPO / "scripts"))
    import release_engine  # noqa: PLC0415
    from lib import ownership  # noqa: PLC0415
    from lib.manifest import load_manifest, shipped_files, strip_template_suffix  # noqa: PLC0415

    manifest = load_manifest(_REPO)
    shipped = shipped_files(_REPO, manifest)
    paths = set(shipped.paths)
    seed_skill = {p.rstrip("/") for p in manifest.get("seed_skill") or []}
    strip_seed = {p.rstrip("/") for p in manifest.get("template") or []} - seed_skill
    root = _REPO.resolve()

    expected: set[str] = set()
    for rel in paths:
        path = _REPO / rel
        if path.is_symlink() and (rel.startswith((DISCOVERY + "/", ".agents/skills/"))
                                  or rel in ownership.MOVED):
            target = path.resolve()
            if target.is_file():
                mapped = {rel}
            else:
                mapped = {f"{rel}/{f.relative_to(target).as_posix()}"
                          for f in target.rglob("*") if f.is_file()
                          and (root not in f.parents
                               or f.relative_to(root).as_posix() in paths)}
            expected |= mapped or {rel}
        elif rel in strip_seed:
            expected.add(posixpath.join(posixpath.dirname(rel),
                                        strip_template_suffix(posixpath.basename(rel))))
        else:
            expected.add(rel)

    target = tmp_path / "release-target"
    for section in ("engine", "template"):
        for entry in manifest.get(section) or []:
            strip = section == "template" and entry.rstrip("/") not in seed_skill
            release_engine.copy_path(_REPO, target, entry, strip_template=strip, dry_run=False,
                                     manifest=manifest, skipped={}, shipped=shipped)
    released = {p.relative_to(target).as_posix() for p in target.rglob("*")
                if p.is_file() or p.is_symlink()}
    assert released, "the release copied nothing"
    assert released == expected, (f"released, not shipped: {sorted(released - expected)[:20]}; "
                                  f"shipped, not released: {sorted(expected - released)[:20]}")


# --------------------------------------------------------------------------
# A tree without `maintainer/` — the user role in an authoring-shaped tree
# --------------------------------------------------------------------------
#
# The role is read from the tree: no `maintainer/` is the user role
# (`AGENTS.md → 1. Which clone this is`). A tree can hold the template sources
# (so `is_authoring_tree` calls it authoring) and still lack `maintainer/` — a
# fork of the source repository, or the evaluation suite's user-clone fixture,
# which is the source tree minus `maintainer/`. There, `dev-references` and
# `hot-facts` looked for the maintainer-only paths they name and reported them
# dead: two red rows of `verify` that nobody in that clone can make green. In a
# tree without `maintainer/` a maintainer-only reference is not looked for; every
# other defect stays red, and a tree that holds `maintainer/` still has its
# maintainer pointers checked (`test_dev_references_missing_maintainer_path_in_
# maintainer_section_is_red`, `test_hot_facts_maintainer_pointer_must_exist_in_
# the_authoring_tree`).


def _without_maintainer(files: dict) -> dict:
    """The fixture as a fork of the source holds it: template sources and
    design records kept (an authoring-shaped tree), `maintainer/` gone."""
    return {rel: text for rel, text in files.items() if not rel.startswith("maintainer/")}


def test_a_tree_without_maintainer_is_green_on_every_rule(tmp_path):
    """No row is red by construction in a tree without `maintainer/`: the
    maintainer-only references of `dev/` and the role test of `AGENTS.md`
    section 1 are not looked for there."""
    root = _canon_tree(tmp_path, _without_maintainer(_canon_files()))
    proc = _run(root)
    _assert_exit(proc, 0)
    for rule_id in ALL_RULES:
        assert f"{rule_id}: ok" in _out(proc), (rule_id, _out(proc))


@pytest.mark.parametrize("rule", ["dev-references", "hot-facts"])
def test_a_tree_without_maintainer_never_reports_a_maintainer_path_dead(tmp_path, rule):
    root = _canon_tree(tmp_path, _without_maintainer(_canon_files()))
    proc = _rule(root, rule)
    dead = [ln for ln in _out(proc).splitlines()
            if "maintainer/" in ln and "does not exist" in ln]
    assert not dead, _out(proc)
    _green(proc, rule)


def test_a_tree_without_maintainer_still_reds_a_dead_dev_pointer(tmp_path):
    """SIBLING: the exemption covers maintainer-only paths only — a dead
    pointer anywhere else in `dev/` is red."""
    files = _without_maintainer(_canon_files())
    _append(files, "dev/scripts.md", "\nSee `dev/closure.md → No such heading here`.\n")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"),
         "dev/scripts.md", "No such heading here")


def test_a_tree_without_maintainer_still_reds_a_maintainer_path_in_ordinary_text(tmp_path):
    """SIBLING: placement is checked in every tree — a maintainer-only path in
    text that is not maintainer-role text is red without `maintainer/` too."""
    files = _without_maintainer(_canon_files())
    _append(files, "dev/scripts.md", "\nThe steps are in `maintainer/MAINTAINER.md`.\n")
    _red(_rule(_canon_tree(tmp_path, files), "dev-references"),
         "dev/scripts.md", "maintainer/MAINTAINER.md")


def test_a_tree_without_maintainer_still_reds_a_hot_fact_without_a_home(tmp_path):
    """SIBLING: `hot-facts` still reads every bullet's home without `maintainer/`."""
    files = _without_maintainer(_canon_files())
    _edit(files, "AGENTS.md", "→ dev/scripts.md.", "→ dev/no-such-file.md.")
    _red(_rule(_canon_tree(tmp_path, files), "hot-facts"), "no-such-file")


# --------------------------------------------------------------------------
# `upstream-notes/` — owner space every clone may hold
# --------------------------------------------------------------------------
#
# A user's agent drafts a contribution note in `upstream-notes/` — owner space,
# declared in `scripts/lib/ownership.py`. User-facing canon names
# that directory; it exists in a clone only once a note was drafted. Naming it
# is therefore never a maintainer-only reference and never dead.

def test_naming_upstream_notes_in_dev_is_green_whether_or_not_the_clone_holds_it(tmp_path):
    files = _canon_files()
    _append(files, "dev/scripts.md",
            "\nA defect met in a user's clone becomes a note in `upstream-notes/`.\n")
    _green(_rule(_canon_tree(tmp_path / "absent", files), "dev-references"), "dev-references")
    files["upstream-notes/2026-10-22-help-header.md"] = "# A contribution note\n"
    _green(_rule(_canon_tree(tmp_path / "present", files), "dev-references"), "dev-references")


# --------------------------------------------------------------------------
# one-entry
# --------------------------------------------------------------------------

OTHER_ENTRY = ".claude/CLAUDE.md"


def test_dev_references_a_replaced_decision_may_name_what_is_gone(tmp_path):
    files = _canon_files()
    gone = "\nThe copy is written by `scripts/no-such-tool.py`.\n"
    _append(files, "dev/decisions.md", gone)        # the last entry is superseded
    _green(_rule(_canon_tree(tmp_path / "replaced", files), "dev-references"), "dev-references")
    _edit(files, "dev/decisions.md", "superseded by ADR-002", "live")
    _red(_rule(_canon_tree(tmp_path / "live", files), "dev-references"),
         "dev/decisions.md", "no-such-tool.py")


def test_one_entry_the_real_tree_is_green():
    _green(_rule(_REPO, "one-entry"), "one-entry")


def test_one_entry_a_second_entry_that_ships_is_red(tmp_path):
    files = _canon_files()
    _edit(files, ".engine-manifest.yml", "  - AGENTS.md\n", f"  - AGENTS.md\n  - {OTHER_ENTRY}\n")
    files[OTHER_ENTRY] = "# Another\n"
    _red(_rule(_canon_tree(tmp_path, files), "one-entry"), ".engine-manifest.yml", OTHER_ENTRY)


@pytest.mark.parametrize("line", [f"Read `{OTHER_ENTRY}` first.", f"[entry]({OTHER_ENTRY})"])
@pytest.mark.parametrize("rel", ["docs/onboarding.md", "dev/scripts.md"])
def test_one_entry_a_file_that_sends_a_reader_there_is_red(tmp_path, rel, line):
    files = _canon_files()
    _append(files, rel, f"\n{line}\n")
    _red(_rule(_canon_tree(tmp_path, files), "one-entry"), rel, OTHER_ENTRY)


@pytest.mark.parametrize("rel, line", [
    ("docs/onboarding.md", f"The block is in `~/{OTHER_ENTRY}`, `<home>/{OTHER_ENTRY}` or `$HOME/{OTHER_ENTRY}`."),
    ("docs/CHANGELOG.md", f"`{OTHER_ENTRY}` leaves your repository."),
    ("docs/onboarding.md", "`.claude/CLAUDE.md5` and `.claude/CLAUDE.local.md` are other files."),
])
def test_one_entry_other_files_and_the_history_are_accepted(tmp_path, rel, line):
    files = _canon_files()
    files[rel] = (files.get(rel) or "") + f"\n{line}\n"
    _green(_rule(_canon_tree(tmp_path, files), "one-entry"), "one-entry")


def test_one_entry_the_records_of_its_retirement_are_accepted(tmp_path):
    files = _canon_files()
    _append(files, ".engine-manifest.yml", f"retired:\n  - {OTHER_ENTRY}\n")
    _append(files, "dev/map.md", "\n## Retired engine documents\n\n| retired path | home(s) |\n|---|---|\n"
                                 f"| {OTHER_ENTRY} | `AGENTS.md` |\n")
    _green(_rule(_canon_tree(tmp_path, files), "one-entry"), "one-entry")
    _append(files, "dev/map.md", f"\nThe entry is also in {OTHER_ENTRY}.\n")
    _red(_rule(_canon_tree(tmp_path / "two", files), "one-entry"), "dev/map.md", OTHER_ENTRY)
