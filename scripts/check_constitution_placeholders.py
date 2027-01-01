#!/usr/bin/env python3
"""Constitution gate — every principle file parses, validates, and carries an id of its own kind.

Failure it prevents. Every skill that reasons on the owner's behalf loads the
constitution through `_common.iter_principles`. A principle whose frontmatter
does not validate makes that load raise, so `/minder:mem:check-decision`, the
regenerated views and every lens that reads the tree stop on it — and a
principle whose `id` names another type or domain (`principle-tech-…` filed as
an identity axiom) is resolved, cited and deduplicated under the wrong key.
The placeholder tree the engine ships is what a fresh clone starts from, so a
defect there reaches every user on their first run.

Rule: `iter_principles` over `zettelkasten/0_constitution/` succeeds (schema,
unique ids), every id starts with `<type>-<domain>-`, and every status is one
of `active`, `candidate`, `archived`, `placeholder`.

Scope: the authoring repository. In a released clone the constitution is the
owner's own data and their skills validate it as they read it.

Usage:
  python3 scripts/check_constitution_placeholders.py [--root PATH]

Exit codes (the result protocol every gate speaks): `0` every principle valid;
`1` a principle is malformed, each one named; `2` could not run, the reason on
stderr — the pipeline library or PyYAML cannot be imported, or the tree is a
released clone.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.manifest import is_authoring_tree, read_section_lite  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

PIPELINE_SCRIPTS_REL = "zettelkasten/_system/scripts"
BASE_REL = "zettelkasten"
STATUSES = ("active", "candidate", "archived", "placeholder")


class CannotRun(Exception):
    """The gate cannot look — exit 2 with the reason."""


def _authoring(root: Path) -> bool:
    manifest = root / ".engine-manifest.yml"
    if not manifest.is_file():
        raise CannotRun(f"no .engine-manifest.yml at {root} — cannot tell the tree kind")
    sections = {name: read_section_lite(manifest, name) for name in ("template", "seed_skill")}
    return is_authoring_tree(root, sections)


def _pipeline(root: Path):
    """The TREE's own `_common` — the library the skills load principles through."""
    scripts = root / PIPELINE_SCRIPTS_REL
    if not (scripts / "_common.py").is_file():
        raise CannotRun(f"{PIPELINE_SCRIPTS_REL}/_common.py is not in this tree")
    sys.path.insert(0, str(scripts))
    try:
        import _common  # noqa: PLC0415
    except ImportError as exc:
        raise CannotRun(f"the pipeline library cannot be imported ({exc}) — "
                        f"pip install -r {PIPELINE_SCRIPTS_REL}/requirements.txt") from exc
    return _common


def violations(root: Path) -> list:
    """Every malformed principle under the tree's constitution, as messages."""
    common = _pipeline(root)
    constitution = common.constitution_root(root / BASE_REL)
    try:
        principles = common.iter_principles(constitution)
    except (common.ParseError, common.SchemaError) as exc:
        return [str(exc)]
    found = []
    for principle in principles:
        prefix = f"{principle.type}-{principle.domain}-"
        if not principle.id.startswith(prefix):
            found.append(f"{principle.id}: the id must start with `{prefix}` "
                         f"(its type and domain)")
        status = principle.frontmatter.get("status")
        if status not in STATUSES:
            found.append(f"{principle.id}: status {status!r} is not one of {', '.join(STATUSES)}")
    return found


def main(argv: list | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=None, help="the tree (default: this repository)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]

    try:
        if not _authoring(root):
            raise CannotRun("released clone — the constitution here is the owner's own data; "
                            "run this in the repository the engine is authored in")
        found = violations(root)
    except CannotRun as exc:
        print(f"constitution: cannot run — {exc}", file=sys.stderr)
        return 2

    if found:
        print(f"constitution: {len(found)} malformed principle(s)")
        for message in found:
            print(f"  {message}")
        return 1
    print("constitution: every principle parses and validates")
    return 0


if __name__ == "__main__":
    sys.exit(main())
