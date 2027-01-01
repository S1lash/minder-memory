#!/usr/bin/env python3
"""The installer's tables against the files and the page that repeat them, and aged runtime facts.

What the engine puts into every session is decided by two tables (`scripts/install/tables.py`).
A rule file without a row is loaded by nothing; a row without a shipped source leaves
users with a wiring that is refused; a page that shows another table misleads whoever wires a
runtime by hand. And a delivery change that leans on what a runtime did several versions ago
leans on nothing.

Rules:
  global-table    every row's source exists and ships; every global rule has a row
  runtimes-table  the generated table in docs/runtimes.md equals the render of `RUNTIMES`
  stale-stamps    when the diff against origin/main touches delivery, every `LIVE` stamp in
                  docs/runtimes.md names the full version installed on this machine; a runtime
                  that is absent (CI) is named as not run. The fix is to re-run the row's
                  probe and restamp it, never to edit the version alone

Usage:
  python3 scripts/check_runtimes.py [--rule RULE] [--root PATH]
  python3 scripts/check_runtimes.py --write      # put the generated table into the page

Exit codes: 0 green, 1 red (findings on stdout), 2 could not run (the reason on stderr).
"""

from __future__ import annotations

import argparse
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import manifest  # noqa: E402
from lib.portable import configure_std_streams, write_text_utf8  # noqa: E402

PAGE = "docs/runtimes.md"
TABLES = "scripts/install/tables.py"
RULES_DIR = "integrations/claude-code/rules"
BEGIN = f"<!-- BEGIN GENERATED: runtimes from {TABLES} — `python3 scripts/check_runtimes.py --write` -->\n"
END = "<!-- END GENERATED: runtimes -->\n"
# What reaches a user's machine, or decides what a runtime loads there.
DELIVERY = ("scripts/install/", "scripts/migrations/", "scripts/sync_engine.sh",
            "scripts/lib/landing.py", "integrations/claude-code/", "AGENTS.md", PAGE)
VERSION_COMMANDS = {"Claude Code": "claude", "codex-cli": "codex"}
_LIVE = re.compile(r"`LIVE ([^`]*)`")
_VERSION = re.compile(r"\d+\.\d+\.\d+")


class CannotRun(Exception):
    pass


def _tables(root: Path) -> dict:
    try:
        return runpy.run_path(str(root / TABLES))
    except Exception as exc:  # noqa: BLE001 — whatever is wrong with that file, it was not read
        raise CannotRun(f"cannot read {TABLES}: {exc!r}") from exc


def _page(root: Path) -> str:
    try:
        return (root / PAGE).read_text(encoding="utf-8")
    except OSError as exc:
        raise CannotRun(f"cannot read {PAGE}: {exc}") from exc


def _git(root: Path, *args: str) -> str:
    ran = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if ran.returncode != 0:
        raise CannotRun(f"git {args[0]}: {ran.stderr.strip()}")
    return ran.stdout


def global_table(root: Path) -> list[str]:
    rows = _tables(root)["GLOBAL_FILES"]
    try:
        declared = manifest.load_manifest(root)
        shipped = set(manifest.shipped_files(root, declared).paths)
    except Exception as exc:  # noqa: BLE001 — no listing, no verdict
        raise CannotRun(f"cannot list what ships: {exc}") from exc
    # A seed ships without its suffix; in a release only the declaration still carries it.
    shipped |= {manifest.strip_template_suffix(rel) for rel in shipped | set(declared.get("template") or [])}
    found = []
    for row in rows:
        if not (root / row.source).is_file():
            found.append(f"{row.name}: its source {row.source} does not exist")
        elif row.source not in shipped:
            found.append(f"{row.name}: its source {row.source} does not ship")
    named = {row.name for row in rows}
    found += [f"{RULES_DIR}/{path.name} has no row in GLOBAL_FILES: nothing loads it"
              for path in sorted((root / RULES_DIR).glob("*.md")) if path.name not in named]
    return found


def _span(page: str) -> tuple[int, int]:
    if page.count(BEGIN) != 1 or page.count(END) != 1 or page.index(BEGIN) > page.index(END):
        raise CannotRun(f"{PAGE} does not hold the generated table's two markers once each")
    return page.index(BEGIN) + len(BEGIN), page.index(END)


def runtimes_table(root: Path) -> list[str]:
    page = _page(root)
    start, stop = _span(page)
    return [] if page[start:stop] == _tables(root)["runtimes_table"]() else [
        f"the generated table in {PAGE} is not the render of RUNTIMES — "
        "python3 scripts/check_runtimes.py --write"]


def _installed() -> dict[str, str]:
    """The version of each runtime on this machine; a runtime that does not answer is absent."""
    found = {}
    for name, command in VERSION_COMMANDS.items():
        path = shutil.which(command)
        if path is None:
            continue
        try:
            ran = subprocess.run([path, "--version"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=60,
                                 stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        version = _VERSION.search(ran.stdout)
        if ran.returncode == 0 and version:
            found[name] = version.group(0)
    return found


def stale_stamps(root: Path) -> list[str]:
    try:
        _git(root, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/main")
    except CannotRun:
        print("stale-stamps: n/a — no origin/main to compare with")
        return []
    base = _git(root, "merge-base", "HEAD", "refs/remotes/origin/main").strip()
    changed = _git(root, "diff", "--name-only", "-z", base, "--").split("\0")
    changed += _git(root, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    delivery = DELIVERY + tuple(row.source for row in _tables(root)["GLOBAL_FILES"])
    if not any(path.startswith(delivery) for path in changed if path):
        print("stale-stamps: the diff touches no delivery")
        return []
    installed = _installed()
    absent = [name for name in VERSION_COMMANDS if name not in installed]
    if absent:
        print(f"stale-stamps: not run for {', '.join(absent)} — runtime absent")
    found = []
    for line in _page(root).splitlines():
        for stamp in _LIVE.findall(line):
            for name, here in installed.items():
                named = re.search(re.escape(name) + r" (\d+\.\d+\.\d+)", stamp)
                if named and named.group(1) != here:
                    found.append(f"{PAGE} {line.split('|')[1].strip()}: proven on {name} "
                                 f"{named.group(1)}, installed is {here} — re-run its probe")
    return found


RULES = {"global-table": global_table, "runtimes-table": runtimes_table, "stale-stamps": stale_stamps}


def main(argv: list[str] | None = None) -> int:
    configure_std_streams()
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rule", choices=sorted(RULES))
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--write", action="store_true", help=f"write the generated table into {PAGE}")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    try:
        if args.write:
            page = _page(root)
            start, stop = _span(page)
            write_text_utf8(root / PAGE, page[:start] + _tables(root)["runtimes_table"]() + page[stop:])
            return 0
        found = {name: check(root) for name, check in RULES.items() if args.rule in (None, name)}
    except CannotRun as exc:
        print(f"check_runtimes: {exc}", file=sys.stderr)
        return 2
    for name, findings in found.items():
        for finding in findings:
            print(f"{name}: {finding}")
    if any(found.values()):
        return 1
    print(f"check_runtimes: {', '.join(found)} ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
