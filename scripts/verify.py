#!/usr/bin/env python3
"""verify — run every invariant of the engine over a tree, in one command.

Failure it prevents. Before one runner existed, "is this change sound?" meant
remembering five gate scripts, a pytest invocation and two steps that lived only
inside a CI workflow — and a gate that could not look (a shallow clone, a missing
dependency) answered the same way as one that found a defect, or the same way as
one that found nothing. A check you have to remember is a check that stops
being run; a check that cannot say "I could not look" reads as clean.

What it runs. Every row of `scripts/lib/invariants.INVARIANTS` (read at call
time — this file restates none of it):

- an `active` row whose scope fits the tree runs its adapter;
- an `active` row out of scope prints `not applicable here (authoring only)` or
  `(released only)` — the tree kind is told once, by the strip-seed template
  sources (`lib.manifest.is_authoring_tree`, through the dependency-free reader);
- an `active` row that asks the maintainer layer prints `not applicable here (no
  maintainer layer …)` in a tree without it (`lib.manifest.holds_maintainer_layer`);
- a `pending` row prints `pending (PR n)` and never runs;
- an `elsewhere` row is listed with where it runs.

Then the growth prints (`PRINTS`), each comparing this change against the merge
base with `origin/main` — never the tip, which moves with every merged change.

Exit code: `1` if any applicable row is red; otherwise `2` if any could not
run; otherwise `0`. Every red and every could-not-run is printed with its
reason. Prints never change the exit code.

Usage:
  python3 scripts/verify.py                 # every row and every print (closure evidence)
  python3 scripts/verify.py --fast          # skips the `fast: false` rows; says so
  python3 scripts/verify.py --only ID[,ID]  # the named rows only, no prints
  python3 scripts/verify.py --list          # every row, its PR, scope and red test; runs nothing
  python3 scripts/verify.py --json          # one JSON document on stdout
  python3 scripts/verify.py --local         # also the maintainer's machine-state prints
  python3 scripts/verify.py --pr-draft      # the change description, pre-filled from the diff; runs no row
  python3 scripts/verify.py --root PATH     # another tree (default: this file's repository)

Stdlib only (Python 3.9+): it runs in users' clones, where nothing else is
guaranteed. The gates it calls carry their own dependencies and say so when one
is missing.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import invariants as registry  # noqa: E402
from lib.manifest import holds_maintainer_layer, is_authoring_tree, read_section_lite  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

MANIFEST = ".engine-manifest.yml"
FAST_BANNER = "FAST — not closure evidence: skipped"
# How much proof a change needs and when the full run belongs has one home; the
# banner points at it rather than restating it.
PROPORTION_POINTER = ("  how much proof a change needs, and when the full run belongs: "
                      "dev/verification.md → Running the tests")

# Statuses as `--json` reports them.
NOT_APPLICABLE = "not_applicable"
PENDING = "pending"

_TOKEN = {
    registry.GREEN: "ok",
    registry.RED: "RED",
    registry.COULD_NOT_RUN: "could not run",
}


class CannotRun(Exception):
    """`verify` itself cannot start — a usage error or an unreadable tree."""


def tree_kind(root: Path) -> str:
    """`authoring` or `released`, told by the strip-seed template sources."""
    manifest_path = root / MANIFEST
    if not manifest_path.is_file():
        raise CannotRun(f"no {MANIFEST} at {root} — not an engine tree")
    try:
        sections = {name: read_section_lite(manifest_path, name)
                    for name in ("template", "seed_skill")}
    except (OSError, UnicodeDecodeError) as exc:
        raise CannotRun(f"cannot read {manifest_path}: {exc}") from exc
    return registry.AUTHORING if is_authoring_tree(root, sections) else registry.RELEASED


def _applies(scope: str, kind: str) -> bool:
    return scope == registry.BOTH or scope == kind


def _git(root: Path, *args: str) -> Optional[str]:
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              encoding="utf-8", errors="replace")
    except OSError:
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def merge_base(root: Path) -> Tuple[Optional[str], str]:
    """(commit id, '') or (None, why the prints cannot compare)."""
    if _git(root, "rev-parse", "--is-inside-work-tree") != "true":
        return None, "n/a — not a git repository"
    if _git(root, "rev-parse", "--verify", "--quiet", "refs/remotes/origin/main") is None:
        return None, "n/a — no origin/main"
    base = _git(root, "merge-base", "HEAD", "refs/remotes/origin/main")
    if not base:
        return None, "n/a — HEAD shares no history with origin/main"
    return base, ""


def _select(only: Optional[str]) -> Tuple[List, List[str]]:
    rows = list(registry.INVARIANTS)
    if not only:
        return rows, []
    wanted = [i.strip() for i in only.split(",") if i.strip()]
    known = {row.id for row in rows}
    unknown = [i for i in wanted if i not in known]
    if unknown:
        raise CannotRun("unknown invariant id(s): " + ", ".join(unknown)
                        + " — `verify --list` shows every id")
    return [row for row in rows if row.id in wanted], wanted


def _is_elsewhere(row) -> bool:
    return getattr(row, "kind", "invariant") == registry.ELSEWHERE


def _run_rows(rows: List, root: Path, kind: str, fast: bool) -> Tuple[List[dict], List[str]]:
    """Evaluate each row in registry order. Returns (entries, skipped-by-fast ids)."""
    entries: List[dict] = []
    skipped: List[str] = []
    for row in rows:
        entry = {"id": row.id, "pr": row.pr, "reason": None, "details": "",
                 "scope": getattr(row, "scope", registry.BOTH)}
        if _is_elsewhere(row):
            entry.update(status="elsewhere", reason=getattr(row, "where", ""))
        elif row.status != registry.ACTIVE:
            entry.update(status=PENDING)
        elif not _applies(row.scope, kind):
            entry.update(status=NOT_APPLICABLE,
                         reason=f"not applicable here ({row.scope} only)")
        elif getattr(row, "maintainer_layer", False) and not holds_maintainer_layer(root):
            entry.update(status=NOT_APPLICABLE,
                         reason="not applicable here (no maintainer layer — a user's clone)")
        elif fast and not row.fast:
            skipped.append(row.id)
            entry.update(status="skipped")
        else:
            result = registry.call(row, root)
            entry.update(status=result.status, reason=result.reason, details=result.details)
        entries.append(entry)
    return entries, skipped


def exit_code(entries: List[dict]) -> int:
    statuses = {e["status"] for e in entries}
    if registry.RED in statuses:
        return 1
    if registry.COULD_NOT_RUN in statuses:
        return 2
    return 0


def _run_prints(root: Path, local: bool) -> List[dict]:
    rows = [p for p in registry.PRINTS if not getattr(p, "local", False)]
    out: List[dict] = []
    base, why_not = merge_base(root)
    try:
        for p in rows:
            out.append({"id": p.id, "value": _print_value(p, root, base, why_not)})
        if local:
            out.extend(_local_prints(root, base, why_not))
    finally:
        registry.release_snapshots()
    return out


def _print_value(p, root: Path, base: Optional[str], why_not: str) -> str:
    if p.status != registry.ACTIVE or not callable(p.provider):
        return f"n/a — {p.subject} arrives in PR {p.pr} — pending (PR {p.pr})"
    if base is None:
        return why_not
    try:
        return str(p.provider(root, base))
    except Exception as exc:  # noqa: BLE001 — a print never changes the outcome
        return f"could not compute: {type(exc).__name__}: {exc}"


def _local_prints(root: Path, base: Optional[str], why_not: str) -> List[dict]:
    if not holds_maintainer_layer(root):
        return [{"id": "local", "value": "n/a — not a maintainer clone"}]
    return [{"id": p.id, "value": _print_value(p, root, base, why_not)}
            for p in registry.PRINTS if getattr(p, "local", False)]


def _render_row(entry: dict) -> List[str]:
    status, row_id = entry["status"], entry["id"]
    if status == PENDING:
        return [f"  pending (PR {entry['pr']})   {row_id}"]
    if status == NOT_APPLICABLE:
        return [f"  {entry['reason']}   {row_id}"]
    if status == "elsewhere":
        return [f"  elsewhere   {row_id}: {entry['reason']}"]
    if status == "skipped":
        return [f"  skipped (--fast)   {row_id}"]
    token = _TOKEN[status]
    if status == registry.GREEN:
        return [f"  {token}   {row_id}"]
    lines = [f"  {token}: {entry['reason']}   {row_id}" if status == registry.COULD_NOT_RUN
             else f"  {token}   {row_id}: {entry['reason']}"]
    detail = [ln for ln in (entry.get("details") or "").splitlines() if ln.strip()]
    lines.extend(f"      | {ln}" for ln in detail[-40:])
    return lines


def _list(root: Path) -> int:
    print("invariants (scripts/lib/invariants.py):")
    for row in registry.INVARIANTS:
        if _is_elsewhere(row):
            print(f"  {row.id}  elsewhere — {getattr(row, 'where', '')}")
            continue
        state = f"{'active' if row.status == registry.ACTIVE else 'pending'} (PR {row.pr})"
        print(f"  {row.id}  {state}  scope={row.scope}  release={row.release_phase}  "
              f"fast={'yes' if row.fast else 'no'}  red_test={row.red_test or '-'}")
    print("prints:")
    for p in registry.PRINTS:
        state = "active" if p.status == registry.ACTIVE else f"pending (PR {p.pr})"
        local = "  (--local)" if getattr(p, "local", False) else ""
        print(f"  {p.id}  {state}  {p.subject}{local}")
    print("options:")
    for option in getattr(registry, "OPTIONS", []):
        name = option.flag.lstrip("-")
        print(f"  {name}  active (PR {option.pr})  `verify {option.flag}` — {option.subject}")
    for option in getattr(registry, "PENDING_OPTIONS", []):
        name = option.flag.lstrip("-")
        print(f"  {name}  pending (PR {option.pr})  `verify {option.flag}` — {option.subject}")
    return 0


def _pr_draft(root: Path) -> int:
    """The change description's lines, pre-filled from the diff since the merge
    base with `origin/main`: the part kinds the diff touches, their closure rows,
    the router rows naming them, the co-movers a closure row names that did not
    move, and the proofs those kinds suggest. Runs no invariant. Exit 0 drafted, 2 could not draft."""
    base, why_not = merge_base(root)
    if base is None:
        print(f"verify --pr-draft: cannot draft — {why_not}; the draft maps the diff since "
              f"the merge base with origin/main (fetch it, or branch from it)", file=sys.stderr)
        return 2
    canon = registry._check_canon()
    try:
        paths = registry.changed_paths(root, base)
        change = canon.change_map(root, paths)
        proofs = canon.suggested_proofs(root, change.kinds)
    except (canon.CouldNotRun, subprocess.CalledProcessError, OSError) as exc:
        print(f"verify --pr-draft: cannot draft — {exc}", file=sys.stderr)
        return 2
    print(f"pr-draft: {len(paths)} path(s) changed since {base[:12]} (merge base with origin/main)")
    print("kinds touched (dev/map.md → Part kinds):")
    for kind, under in sorted(change.kinds.items()):
        shown = ", ".join(under[:5]) + (f" … (+{len(under) - 5})" if len(under) > 5 else "")
        print(f"  {kind} — {shown}")
    if change.unmapped:
        print(f"  under no kind: {', '.join(change.unmapped)}")
    if not change.kinds:
        print("  none")
    print("closure rows (dev/closure.md → What moves, per part kind):")
    for kind in sorted(change.kinds):
        print(f"  {kind}: {change.closure.get(kind) or 'no row'}")
    print("router rows (dev/README.md):")
    for row, kind in change.routers:
        print(f"  {row} ({kind})")
    if not change.routers:
        print("  none")
    if change.not_moved:
        print("named co-movers that did not move:")
        for kind, missing in sorted(change.not_moved.items()):
            print(f"  {kind}: {', '.join(missing)}")
    print("proofs suggested (dev/verification.md → Which proof a change needs) — you decide:")
    for proof, kinds in proofs.items():
        print(f"  {proof} ({', '.join(kinds)})")
    if not proofs:
        print("  none")
    rows = "; ".join(dict.fromkeys(row for row, _ in change.routers))
    canon_line = change.formats.get("Engine canon:")
    rows_line = change.formats.get("dev rows:")
    proof_line = change.formats.get("Proof:")
    if canon_line is None or rows_line is None or proof_line is None:
        print("change description: n/a — dev/closure.md → The change description holds no "
              "`Engine canon:` / `dev rows:` / `Proof:` format", file=sys.stderr)
        return 2
    print("change description (format: dev/closure.md → The change description):")
    print(f"  {canon_line}")
    print(f"  {_fill(rows_line, rows) if rows else rows_line}")
    print(f"  {_proof_draft(proof_line, list(proofs))}")
    return 0


def _proof_draft(template: str, proofs: List[str]) -> str:
    """`Proof: <instruments> — <result> | tests only — <why>`: its first alternative once
    per suggested proof beside the refusal, or the refusal alone when none is suggested."""
    prefix, _, body = template.partition(":")
    # ` | ` inside `<…>` lists the instruments; outside, it parts the alternatives.
    measured, *refusal = re.split(r" \| (?![^<>]*>)", body.strip())
    drafted = ["; ".join(_fill(measured, proof) for proof in proofs)] if proofs else []
    return f"{prefix}: " + " | ".join(drafted + refusal)


def _fill(template: str, value: str) -> str:
    """The template with its first `<…>` placeholder replaced by `value`."""
    start = template.find("<")
    end = template.find(">", start)
    if start < 0 or end < 0:
        return f"{template} {value}"
    return template[:start] + value + template[end + 1:]


def main(argv: Optional[List[str]] = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=None, help="the tree to verify (default: this repository)")
    parser.add_argument("--fast", action="store_true", help="skip the rows marked fast: false")
    parser.add_argument("--only", default=None, help="comma-separated row ids")
    parser.add_argument("--list", action="store_true", help="list every row; run nothing")
    parser.add_argument("--json", action="store_true", help="one JSON document on stdout")
    parser.add_argument("--local", action="store_true",
                        help="also the maintainer's machine-state prints")
    parser.add_argument("--pr-draft", action="store_true",
                        help="print the change description pre-filled from the diff; runs no row")
    args = parser.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parents[1]
    if args.list:
        return _list(root)
    if args.pr_draft:
        return _pr_draft(root)

    try:
        rows, _ = _select(args.only)
        kind = tree_kind(root)
    except CannotRun as exc:
        if args.json:
            print(json.dumps({"exit": 2, "error": str(exc), "invariants": [], "prints": []}))
        else:
            print(f"verify: cannot run — {exc}", file=sys.stderr)
        return 2

    entries, skipped = _run_rows(rows, root, kind, args.fast)
    code = exit_code(entries)
    prints = [] if args.only else _run_prints(root, args.local)

    if args.json:
        print(json.dumps({
            "exit": code,
            "tree": kind,
            "fast_skipped": skipped,
            "invariants": [{"id": e["id"], "status": e["status"], "reason": e["reason"],
                            "pr": e["pr"]} for e in entries],
            "prints": prints,
        }, ensure_ascii=False, indent=2))
        return code

    print(f"verify: {root} ({kind} tree)")
    for entry in entries:
        for line in _render_row(entry):
            print(line)
    if skipped:
        print(f"{FAST_BANNER} {', '.join(skipped)}")
        print(PROPORTION_POINTER)
    if prints:
        print("prints (growth against the merge base with origin/main):")
        for p in prints:
            print(f"  {p['id']}: {p['value']}")
    counts: Dict[str, int] = {}
    for entry in entries:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    summary = ", ".join(f"{counts[s]} {label}" for s, label in (
        (registry.GREEN, "ok"), (registry.RED, "red"), (registry.COULD_NOT_RUN, "could not run"),
        (NOT_APPLICABLE, "not applicable"), (PENDING, "pending"), ("skipped", "skipped"),
        ("elsewhere", "elsewhere")) if counts.get(s))
    print(f"verify: {summary} — exit {code}")
    return code


if __name__ == "__main__":
    sys.exit(main())
