"""Shared fixtures for the spec-section tests (PRE-FLIGHT PR1-D10, PR1-D21).

One spec-bearing registry in miniature, in the shape the real AUDIENCES /
DOMAINS templates take once their `registry:` header declares `spec_sections:`
and `owner_sections:`: a level-1 title, spec sections at two levels, one owner
section (`## Extensions`) holding the paired extension markers, a spec section
after it, and a fenced block whose `#` line is not a heading.

Three consumers read it — `test_spec_sections.py` (the writer),
`test_check_registries.py` (the template <-> live invariant) and
`test_check_update.py` (the `registry-spec` probe) — so the fixture text has
one home.

Headers are written as block YAML with double-quoted heading strings: a bare
`- ## Semantics` would be a YAML comment, so the quotes are load-bearing.
`completeness` is a mapping with a `kind` (G3 resolution). The text before the
first `##` heading — the `# Title` line and its prose — is the section named
`_preamble`, classified like any heading; frontmatter is never a section.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
ENGINE_LIB = REPO / "scripts" / "lib"

REGISTRIES = "zettelkasten/_system/registries"
TEMPLATE_REL = f"{REGISTRIES}/AUDIENCES.template.md"
LIVE_REL = f"{REGISTRIES}/AUDIENCES.md"
SECOND_TEMPLATE_REL = f"{REGISTRIES}/DOMAINS.template.md"
SECOND_LIVE_REL = f"{REGISTRIES}/DOMAINS.md"
# The spec-section history the engine ships (review-fix round K): every
# spec-section version it ever shipped, per spec-bearing template, by hash.
HISTORY_REL = f"{REGISTRIES}/spec-sections-history.json"
PLAIN_TEMPLATE_REL = f"{REGISTRIES}/TAGS.template.md"
PLAIN_LIVE_REL = f"{REGISTRIES}/TAGS.md"

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_NOSYSTEM": "1",
}

PREAMBLE = "_preamble"
SPEC_HEADINGS = (
    PREAMBLE,
    "## Semantics",
    "## Format",
    "### Canonical",
    "## Examples",
)
OWNER_HEADINGS = ("## Extensions",)


def header(spec=SPEC_HEADINGS, owner=OWNER_HEADINGS, *, extra: str = "") -> str:
    """The template frontmatter: a `registry:` header beside an ordinary key."""
    lines = [
        "---",
        "last_updated: 2026-05-02",
        "registry:",
        "  identity: the audience tag a row declares",
        "  writers:",
        "    - scripts/lib/spec_sections.py",
        "  readers:",
        "    - zettelkasten/_system/scripts/_common.py",
        "  completeness:",
        "    kind: closed",
        "  checked_by: check_registries",
    ]
    if spec is not None:
        lines.append("  spec_sections:")
        lines.extend(f'    - "{h}"' for h in spec)
    if owner is not None:
        lines.append("  owner_sections:")
        lines.extend(f'    - "{h}"' for h in owner)
    if extra:
        lines.append(extra.rstrip("\n"))
    lines.append("---")
    return "\n".join(lines) + "\n"


LIVE_FRONTMATTER = "---\nlast_updated: 2026-09-30\n---\n"

EXTENSIONS_TEMPLATE = (
    "## Extensions\n"
    "\n"
    "Append rows below.\n"
    "\n"
    "<!-- BEGIN extensions -->\n"
    "\n"
    "| Tag | Added | Status |\n"
    "|---|---|---|\n"
    "| _(none yet)_ | — | — |\n"
    "\n"
    "<!-- END extensions -->\n"
    "\n"
)

# The owner's lane in a live file: rows, plus a heading the owner added INSIDE
# the owner section (a lower level, so it is owner content and carried through).
EXTENSIONS_OWNED = (
    "## Extensions\n"
    "\n"
    "Append rows below.\n"
    "\n"
    "<!-- BEGIN extensions -->\n"
    "\n"
    "| Tag | Added | Status |\n"
    "|---|---|---|\n"
    "| семья | 2026-06-01 | active |\n"
    "| book-club | 2026-07-14 | active |\n"
    "\n"
    "<!-- END extensions -->\n"
    "\n"
    "### Мои заметки\n"
    "\n"
    "Owner prose that no engine step may touch.\n"
    "\n"
)


def body(intro: str = "Whitelist of audience tags.",
         semantics: str = "Tags say who may see a thing.",
         examples: str = "Example one.",
         extensions: str = EXTENSIONS_TEMPLATE) -> str:
    """Everything after the frontmatter. `semantics` / `examples` vary by version."""
    return (
        "\n"
        "# Audiences Registry\n"
        "\n"
        f"{intro}\n"
        "\n"
        "## Semantics\n"
        "\n"
        f"{semantics}\n"
        "\n"
        "## Format\n"
        "\n"
        "Rows are pipe tables.\n"
        "\n"
        "```text\n"
        "# not a heading - it sits inside a fence\n"
        "```\n"
        "\n"
        "### Canonical\n"
        "\n"
        "| Tag | Meaning |\n"
        "|---|---|\n"
        "| `family` | relatives |\n"
        "\n"
        + extensions
        + "## Examples\n"
        "\n"
        f"{examples}\n"
    )


V1 = {"semantics": "Tags say who may see a thing.", "examples": "Example one."}
V2 = {"semantics": "Tags say who may see a thing, and nothing else.",
      "examples": "Example one, revised."}
V3 = {**V2, "intro": "Whitelist of audience tags, one per row."}


def template_text(version: dict = V1) -> str:
    return header() + body(**version)


def live_text(version: dict = V1, *, extensions: str = EXTENSIONS_OWNED) -> str:
    """A live file: its own frontmatter (no header), the owner's rows."""
    return LIVE_FRONTMATTER + body(extensions=extensions, **version)


def expected_rewrite(version: dict, *, extensions: str = EXTENSIONS_OWNED,
                     frontmatter: str = LIVE_FRONTMATTER) -> str:
    """What the writer must produce: the live frontmatter and owner slice, the
    template's spec text — composed independently of any splitter."""
    return frontmatter + body(extensions=extensions, **version)


PLAIN_TEMPLATE = (
    "# Tag Registry\n\nOwner preamble.\n\n## Notes\n\n- owner notes\n"
)


# --------------------------------------------------------------------------- #
# repositories
# --------------------------------------------------------------------------- #

def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", "-C", str(root), "-c", "core.autocrlf=false", *args],
        capture_output=True, env={**os.environ, **GIT_ENV},
    )
    if check and proc.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed: {proc.stderr.decode('utf-8', 'replace')}")
    return proc


def write(root: Path, rel: str, data) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    return path


def manifest_text(templates=(TEMPLATE_REL,), *, engine=("scripts/",),
                  exclude=(), seed_skill=()) -> str:
    out = [
        "version: 1",
        "",
        "registry:",
        "  identity: the path of one shipped, excluded or retired file or directory",
        "  writers:",
        "    - maintainer",
        "  readers:",
        "    - scripts/lib/manifest.py",
        "  completeness:",
        "    kind: closed",
        "  checked_by: check_registries",
        "",
        "engine:",
    ]
    out += [f"  - {e}" for e in engine] or []
    out += ["", "template:"] + [f"  - {t}" for t in templates]
    if seed_skill:
        out += ["", "seed_skill:"] + [f"  - {s}" for s in seed_skill]
    out += ["", "exclude:"] + [f"  - {x}" for x in exclude]
    out += ["", "retired:", ""]
    return "\n".join(out) + "\n"


def copy_engine_lib(root: Path) -> Path:
    """The engine's `scripts/lib/` inside the fixture, so the writer run from the
    fixture resolves its repository the same way whether it uses its own
    location or the working directory."""
    dest = root / "scripts" / "lib"
    shutil.copytree(ENGINE_LIB, dest, ignore=shutil.ignore_patterns("__pycache__"))
    return dest / "spec_sections.py"


def init_repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")


def commit_all(root: Path, message: str) -> str:
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", message)
    return git(root, "rev-parse", "HEAD").stdout.decode().strip()


def authoring_repo(root: Path, *, live: str | bytes | None = None,
                   template_v1: str | None = None) -> Path:
    """An authoring tree: template v1 and its live sibling committed together."""
    init_repo(root)
    copy_engine_lib(root)
    write(root, ".engine-manifest.yml", manifest_text())
    write(root, TEMPLATE_REL, template_v1 if template_v1 is not None else template_text(V1))
    write(root, LIVE_REL, live if live is not None else live_text(V1))
    commit_all(root, "engine: template v1 and its live file")
    return root


def released_clone(root: Path, *, seed: str | None = None,
                   history: tuple | None = (V1,)) -> Path:
    """A user's clone: no template path; the live file arrived in the root commit
    (the seed) carrying the template's header, as release copies it verbatim,
    beside the spec-section history the release shipped (`history`: the
    template versions it covers; None = a clone without the file)."""
    init_repo(root)
    copy_engine_lib(root)
    write(root, ".engine-manifest.yml", manifest_text())
    write(root, LIVE_REL, seed if seed is not None else template_text(V1))
    if history is not None:
        write(root, HISTORY_REL, history_json([template_text(v) for v in history]))
    commit_all(root, "seed")
    return root


# --------------------------------------------------------------------------- #
# the spec-section history (review-fix round K)
# --------------------------------------------------------------------------- #

def _engine_spec_sections():
    """The engine's own splitter — `split` / `classification` predate the
    history file, so the hashes below are computed independently of whatever
    function the engine uses to write the file."""
    scripts = str(REPO / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return importlib.import_module("lib.spec_sections")


def section_hashes(text: str, classifying_template: str | None = None) -> dict:
    """{section name: SHA-256 hex} of every spec segment of `text`, split with
    the classification of `classifying_template` (default: the fixture's
    current template). The hash is over the segment's text exactly as `split`
    yields it, LF-normalised, UTF-8 encoded."""
    ss = _engine_spec_sections()
    cls = ss.classification(classifying_template or template_text(V1))
    out = {}
    for segment in ss.split(text.replace("\r\n", "\n"), cls):
        if segment.kind == "spec":
            out[segment.name] = hashlib.sha256(
                segment.text.replace("\r\n", "\n").encode("utf-8")).hexdigest()
    return out


def history_data(texts, rel: str = TEMPLATE_REL) -> dict:
    """The history file's data for one template entry: every section name of
    every text → its sorted, unique hashes."""
    sections: dict = {}
    for text in texts:
        for name, digest in section_hashes(text).items():
            sections.setdefault(name, set()).add(digest)
    return {rel: {name: sorted(hashes) for name, hashes in sorted(sections.items())}}


def history_json(texts, rel: str = TEMPLATE_REL) -> str:
    """The history file's bytes: keys sorted, two-space indent, trailing newline."""
    return json.dumps(history_data(texts, rel), indent=2, sort_keys=True,
                      ensure_ascii=False) + "\n"


def fetch_upstream_ref(clone: Path, upstream_live: str, *, ref: str = "upstream/main") -> str:
    """An upstream with unrelated history whose live path holds `upstream_live`,
    fetched into the clone as `refs/remotes/<ref>`."""
    up = clone.parent / (clone.name + "-upstream")
    init_repo(up)
    write(up, ".engine-manifest.yml", manifest_text())
    write(up, LIVE_REL, upstream_live)
    commit_all(up, "upstream release")
    remote, branch = ref.split("/", 1)
    git(clone, "fetch", "-q", str(up), f"+refs/heads/main:refs/remotes/{remote}/{branch}")
    return ref


def to_crlf(text: str) -> bytes:
    return text.replace("\n", "\r\n").encode("utf-8")
