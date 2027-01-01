#!/usr/bin/env python3
# Classify paths from `git status --porcelain` output as engine vs owner-data.
# Stdin: one path per line. Stdout: `ENGINE\t<path>`, `OWNER\t<path>` or
# `OUTSIDE_OWNER\t<path>` per line. Used by stage.sh: a tick stages OWNER paths
# only, notes ENGINE paths as drift, and leaves OUTSIDE_OWNER paths alone.
#
# A tick writes owner data, and owner data lives only in the base. So a path is
# OWNER iff it is under the base directory, `ownership.in_owner_space` calls it
# the owner's (the manifest's one precedence rule), and its name is not
# template-shaped. Everything else is ENGINE and never staged by a tick — a new
# top-level directory included, without anyone remembering to list it.
#
# The one exception is owner space declared outside the base
# (`ownership.OWNER_SPACE_OUTSIDE_BASE`, `OWNER_FILES_OUTSIDE_BASE`: a user's
# contribution notes and the clone's own instructions): it is the owner's, so it is not engine drift, and it
# lies outside the base, so a tick never stages it. It gets the OUTSIDE_OWNER
# label, which stage.sh ignores.
#
# The base's name is the owner's choice: it is resolved by
# `ownership.base_dir_name`, the same answer stage.sh's own loop gives, and the
# manifest and the owner-data classes — written for `zettelkasten/` — are asked
# about the path in that canonical form.

import sys
from pathlib import Path

# `scripts/` on the path so the shared primitives are importable. Every module
# used here is dependency-free on purpose: this helper runs inside the
# scheduler sandbox, where PyYAML is not guaranteed to be installed.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.manifest import read_section_lite  # noqa: E402
from lib.ownership import (  # noqa: E402
    BASE_PREFIX,
    OWNER_FILES_OUTSIDE_BASE,
    OWNER_SPACE_OUTSIDE_BASE,
    base_dir_name,
    in_owner_space,
    is_engine_path,
)
from lib.portable import configure_stdin, emit_lines  # noqa: E402


def is_template_name(path: str) -> bool:
    """A strip-seed source (`X.template.<ext>`) or a skill-seed (`X.yaml.template`).

    Matched on the basename, so `x.templates-notes.md` stays an ordinary name.
    """
    name = path.rsplit("/", 1)[-1]
    return ".template." in name or name.endswith(".template")


def canonical(path: str, base_prefix: str) -> str:
    """The path as the manifest names it, whatever the base is called here."""
    return BASE_PREFIX + path[len(base_prefix):] if path.startswith(base_prefix) else path


def is_owner(path: str, base_prefix: str, repo_root: Path) -> bool:
    return path.startswith(base_prefix) and not is_template_name(path) \
        and in_owner_space(canonical(path, base_prefix), repo_root)


def label(path: str, base_prefix: str, repo_root: Path) -> str:
    if is_owner(path, base_prefix, repo_root):
        return "OWNER"
    declared = path.startswith(OWNER_SPACE_OUTSIDE_BASE) or path in OWNER_FILES_OUTSIDE_BASE
    if declared and in_owner_space(path, repo_root):
        return "OUTSIDE_OWNER"
    return "ENGINE"


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    manifest = repo_root / ".engine-manifest.yml"
    if not manifest.exists():
        print(f"_classify_paths: {manifest} missing", file=sys.stderr)
        return 2

    # Owner space is «unknown» without engine entries; refuse rather than guess.
    if not read_section_lite(manifest, "engine"):
        print("_classify_paths: no engine entries parsed from manifest", file=sys.stderr)
        return 2

    # Stdin carries owner filenames, which are not ASCII. Without this it is
    # decoded through the platform default and a Cyrillic path raises on
    # Windows, killing the tick's staging outright.
    configure_stdin()
    base_prefix = base_dir_name(repo_root) + "/"
    if sys.argv[1:] == ["--engine"]:   # for `/minder:mem:save`: the engine's files alone
        emit_lines(path for path in (raw.strip() for raw in sys.stdin)
                   if path and is_engine_path(canonical(path, base_prefix), repo_root))
        return 0

    # `emit_lines` rather than `print`: stage.sh reads this stdout with
    # `while IFS=$'\t' read -r label path`, and python's text-mode stdout on Git
    # Bash would append a `\r` to every path — which then reaches `git add` as
    # part of the pathspec and fails, silently costing the tick its commit.
    emit_lines(
        f"{label(path, base_prefix, repo_root)}\t{path}"
        for path in (raw.strip() for raw in sys.stdin)
        if path
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
