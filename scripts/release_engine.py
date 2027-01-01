#!/usr/bin/env python3
"""
Release engine — copy engine + template paths into a target directory.

Reads `.engine-manifest.yml`. For each `engine` path, copies as-is. Each
`template` path ships one of two ways, per the seed contract:

  - strip-seed (`template:`) — the `.template`
    segment is dropped from the destination name, whatever the extension
    (`SOUL.template.md` → `SOUL.md`, `x.template.json` → `x.json`), so a
    fresh clone opens with the file already in place.
  - skill-seed (`engine:` ∩ `seed_skill:`) — copied verbatim, name
    intact; the owning skill materialises it on first run.

What it copies is `lib.manifest.shipped_files` — the one definition of what
ships, which the canon check and the gates' `scan_targets` read too: the
source tree's listing (what git lists, tracked or untracked and not ignored; a
full walk in a tree without git), each path classified by
`lib.manifest.classify` as `engine:` or `template:` — a more specific
`exclude:` entry nested in a directory carves its files out — minus build
artifacts. A git-ignored file under an engine path does not ship. The output
names which listing answered.

No link ships: a git symlink does not survive a Windows clone. Three kinds stand
in the source and are turned into real files from the files they lead to, which
must ship themselves: a discovery entry (`.claude/skills/<name>`), the one link
`.agents/skills` to the folder of those entries, and an older
name of a moved path, a link to exactly the place `ownership.MOVED` gives it. Any
other link among the shipped files stops the release before it writes, and so
does a checkout that holds text files where git holds links.

Only engine skills ship. A `.claude/skills/<name>` entry ships, dereferenced,
only when its link target lies in the skills source; any other entry — a
maintainer-only skill linking under `maintainer/skills/`, or a link anywhere
else — is left out of the shipped set by `lib.manifest.discovery_skip_reason`,
and the release lists each one with that reason. `.agents/skills` gets the same
skills by the same rule.

Used by the owner to assemble the public skeleton (`minder-memory`) from
the personal instance.

Usage:
  scripts/release_engine.py --target /tmp/minder-memory-skeleton
  scripts/release_engine.py --target /tmp/skeleton --dry-run
  scripts/release_engine.py --target /tmp/skeleton --skip-gates   # no gate runs
  scripts/release_engine.py --target /tmp/skeleton --compare DIR  # and compare what is
                                      # staged in the repository DIR with the assembly
  scripts/release_engine.py --target /tmp/skeleton --publish CLONE          # and say what it would publish
  scripts/release_engine.py --target /tmp/skeleton --publish CLONE --push   # and publish it

`--compare` reads the index of DIR, which is what its commit will hold, and exits
1 naming each path that only one side has or whose content, mode or kind differs.

Gates. The release names none itself; it reads them from the invariant
registry (`scripts/lib/invariants.py`) at call time:

  - before copying — every active row with `release_phase: pre-copy`, over
    the source tree. A row that is red OR could not run aborts the release
    with nothing copied: a release that could not look has not been checked.
  - after assembling — every active `both`-scope row plus every active row
    with `release_phase: assembled`, over the assembled tree. Any non-green
    row aborts the release.

Whatever `--skip-gates` says, each name of `ownership.MOVED` in the assembled tree
is a real file, or a folder of them, with the text of its source, and `.agents/skills`
is one equal to `.claude/skills`; and the tree
holds nothing under `maintainer/`: the maintainer's apparatus never ships, and since a more
specific `engine:` entry legally beats `exclude: maintainer/`, this refusal —
naming every such path — is the one thing between a maintainer file and every
user.

`--skip-gates` skips both phases. It exists for the seed-contract gate, which
builds a throwaway release in order to scan it; that gate runs the scan
itself, so anything less than skipping both phases would recurse.

`--publish CLONE` adds the last step, the one that reaches users (`scripts/lib/publish.py`): the
assembly becomes a commit on `release/<version>` of the skeleton. It works in the maintainer's clone
alone, and asks before the build whether both repositories are the declared ones, the version is new
and the remote takes a push. Without `--push` it only says what it would do. The pull request into
the skeleton's `main` is opened by the maintainer, with the command the step prints. Without
`--publish` nothing about the repositories is asked, so a fork builds and tests as the maintainer does.

Exit codes: 0 done; 1 `--compare` found a difference; 2 stopped, the reason on stderr.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# `repo_root` / `load_manifest` are re-exported so the historical
# `from release_engine import ...` call sites keep working; `lib.manifest` is
# the single owner of both.
from lib.manifest import (  # noqa: E402,F401
    ShippedSet, classify, is_build_artifact, load_manifest, repo_root, shipped_files,
    strip_template_suffix,
)
from lib import ownership  # noqa: E402
from lib import manifest as manifest_lib  # noqa: E402 — its skill paths are read at call time
from lib.ownership import SHIPPED_LENSES  # noqa: E402
from lib import publish  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402
from lib.publish import built_entries  # noqa: E402


def parse_source_ids_from_template(template_path: Path) -> list[str]:
    """Read SOURCES.template.md, return ordered list of IDs from the
    `## Active Sources` and `## Reserved Sources` tables. Skips
    `## Deprecated Sources`. ID is the first column of the markdown table.
    """
    if not template_path.exists():
        return []
    ids: list[str] = []
    section: str | None = None
    for raw in template_path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if line.startswith("## "):
            heading = line[3:].strip().lower()
            if heading.startswith("active sources") or heading.startswith("reserved sources"):
                section = heading
            else:
                section = None
            continue
        if section is None:
            continue
        # Table row: `| id | ... |` — skip header and separator rows.
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells:
            continue
        first = cells[0]
        if not first or first.lower() == "id" or set(first) <= set("-: "):
            continue
        # Strip backticks/markdown around the ID if any.
        first = first.strip("`").strip()
        # A deliberately-empty table still needs a row to render, and the
        # placeholder in that row is prose, not an identifier. Taken as one it
        # becomes a real directory in every user's vault, named with
        # parentheses the whole engine otherwise keeps out of paths. A source
        # ID is the portable identifier `/minder:mem:source-add` validates, so
        # anything outside that shape is a rendering artifact and not a source.
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", first):
            continue
        ids.append(first)
    return ids


DISCOVERY_REL = manifest_lib.DISCOVERY_REL
AGENTS_SKILLS_REL = manifest_lib.AGENTS_SKILLS_REL


def _tracked_links(root: Path) -> list[str] | None:
    """The paths git holds as links; None in a tree without git."""
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-s", "-z"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if listed.returncode != 0:
        return None
    return [row.split("\t", 1)[1] for row in listed.stdout.decode("utf-8", "surrogateescape").split("\0")
            if row.startswith("120000 ")]


def _lost_agents_link(root: Path, shipped: ShippedSet, manifest: dict) -> list[str]:
    """A source whose skills ship, and whose `.agents/skills` is not the link that ships them."""
    if classify(AGENTS_SKILLS_REL + "/", manifest) is None or manifest_lib.holds_agents_link(root) \
            or not any(rel.startswith(DISCOVERY_REL + "/") for rel in shipped.paths):
        return []
    return [f"{AGENTS_SKILLS_REL}: not a link to {manifest_lib.AGENTS_SKILLS_TARGET} — the source "
            "holds that one link, and the release makes the files"]


def refused_links(root: Path, shipped: ShippedSet, manifest: dict) -> list[str]:
    """Every link among the shipped files that must not become a file, with the reason."""
    ships = set(shipped.paths)
    leads = ships | {f"{DISCOVERY_REL}/{name}" for name in shipped.skipped} | {AGENTS_SKILLS_REL}
    refused = [f"{rel}: git holds a link there and this checkout a text file (`git config "
               "core.symlinks` is false) — its text would ship as the content; release from a "
               "checkout that has links"
               for rel in _tracked_links(root) or []
               if rel in leads and (root / rel).is_file() and not (root / rel).is_symlink()]
    if not refused:
        refused = _lost_agents_link(root, shipped, manifest)
    top = root.resolve()
    for rel in shipped.paths:
        path = root / rel
        if not path.is_symlink():
            continue
        target = os.readlink(path)
        if rel.startswith((DISCOVERY_REL + "/", AGENTS_SKILLS_REL + "/")):
            wanted = None      # a link into the skills source, or it would not be in the set
        elif rel in ownership.MOVED:
            wanted = ownership.MOVED[rel]
        else:
            refused.append(f"{rel}: a link to {target} that nothing declares — ship the file itself")
            continue
        place = path.resolve()
        inside = place.relative_to(top).as_posix() if top in place.parents else None
        if wanted is not None and inside != wanted:
            refused.append(f"{rel}: links to {target}, and lib.ownership.MOVED says {wanted}")
        elif inside is None or not place.exists() or not any(
                p == inside or p.startswith(inside + "/") for p in ships):
            refused.append(f"{rel}: links to {target}, which does not ship")
    return refused


def unequal_names(assembly: Path) -> list[str]:
    """The older names of `ownership.MOVED`, and `.agents/skills`, that are not real files equal to
    their source in the assembled tree. A release that ships neither the source nor the name is no
    finding, nor is one without `.agents/skills`."""
    def files(top: Path) -> dict[str, bytes | None]:
        found = [top] if top.is_symlink() or top.is_file() else \
            [p for p in top.rglob("*") if p.is_symlink() or p.is_file()]
        return {p.relative_to(top).as_posix(): None if p.is_symlink() else p.read_bytes()
                for p in found}

    refused = []
    names = dict(ownership.MOVED)
    if os.path.lexists(assembly / AGENTS_SKILLS_REL):
        names[AGENTS_SKILLS_REL] = DISCOVERY_REL
    for old, new in names.items():
        here, source = files(assembly / old), files(assembly / new)
        if here != source or None in here.values():
            differing = sorted(rel for rel in {*here, *source}
                               if here.get(rel) is None or here.get(rel) != source.get(rel))
            refused.append(f"{old}: not real files equal to {new} ({', '.join(differing[:3])})")
    return refused


def staged_differences(repo: Path, assembly: Path) -> list[str]:
    """Paths whose content, mode or kind the index of `repo` and the assembled tree do not agree on."""
    listed = subprocess.run(["git", "-C", str(repo), "ls-files", "-s", "-z"],
                            capture_output=True, check=True).stdout.decode("utf-8", "surrogateescape")
    staged = {}
    for row in filter(None, listed.split("\0")):
        head, path = row.split("\t", 1)
        mode, blob, _stage = head.split(" ")
        # Windows has no executable bit for the assembly to carry.
        staged[path] = ("100644" if os.name == "nt" and mode == "100755" else mode, blob)
    built = built_entries(assembly)

    def why(rel: str) -> str:
        if rel not in staged:
            return "not staged"
        if rel not in built:
            return "not in the assembly"
        return "another content is staged" if staged[rel][1] != built[rel][1] else \
            f"staged with mode {staged[rel][0]}, assembled with {built[rel][0]}"

    return [f"{rel}: {why(rel)}" for rel in sorted(set(staged) | set(built))
            if staged.get(rel) != built.get(rel)]


def _report_skipped(skipped: dict) -> None:
    """List every discovery entry the release left out; a stray one is a warning."""
    if not skipped:
        return
    print(f"\nskipped {len(skipped)} {DISCOVERY_REL}/ entr{'y' if len(skipped) == 1 else 'ies'} "
          f"outside {manifest_lib.SKILLS_SOURCE_REL}/ (not shipped):")
    for name, (reason, maintainer_only) in sorted(skipped.items()):
        line = f"  - {DISCOVERY_REL}/{name}: {reason}"
        if maintainer_only:
            print(line)
        else:
            print(line + " — neither an engine nor a maintainer-only skill: link it into "
                  f"{manifest_lib.SKILLS_SOURCE_REL}/ or {manifest_lib.MAINTAINER_SKILLS_REL}/, "
                  "or remove it", file=sys.stderr)


def _copy_deref_symlink(src: Path, dst: Path, dry_run: bool, label: Path,
                        src_root: Path | None = None, shipped: set | None = None) -> int:
    """Dereference a symlink and copy its target as real file(s) at dst.

    A target file inside `src_root` is copied only when it is itself in
    `shipped`, so a dereferenced link carries exactly the shipped files it
    points at; outside the source tree, build artifacts are left out.
    Returns the count of files written. A broken symlink is reported and
    skipped (returns 0) rather than aborting the release.
    """
    resolved = src.resolve()
    if not resolved.exists():
        print(f"  ! broken symlink, cannot dereference: {label}", file=sys.stderr)
        return 0

    if not resolved.is_dir():
        if dry_run:
            print(f"  + {label} (dereferenced file)")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(resolved, dst)
        return 1

    root = src_root.resolve() if src_root is not None else None
    count = 0
    for f in sorted(resolved.rglob("*")):
        rel_in = f.relative_to(resolved)
        if f.is_dir():
            continue
        if root is not None and shipped is not None and root in f.parents:
            if f.relative_to(root).as_posix() not in shipped:
                continue
        elif is_build_artifact(rel_in.as_posix()):
            continue
        target = dst / rel_in
        if dry_run:
            print(f"  + {label}/{rel_in.as_posix()} (dereferenced)")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
        count += 1
    return count


def _demote_lens_status(skeleton_root: Path, *, lens_ids: tuple[str, ...]) -> int:
    """Demote each lens's `status: active` → `status: draft` in two
    places under the freshly-extracted skeleton:

      1. `_system/registries/lenses/<id>/prompt.md` frontmatter.
      2. `_system/registries/AGENT_LENSES.md` rows — moves them out of
         the `## Active Lenses` table into `## Draft Lenses`.

    Idempotent: if a lens row is already `draft` (or missing), no-op
    on that lens. Returns count of lenses demoted (across both files).
    """
    import re

    demoted = 0
    # 1) Per-prompt frontmatter
    for lens in lens_ids:
        prompt = skeleton_root / "zettelkasten" / "_system" / "registries" / "lenses" / lens / "prompt.md"
        if not prompt.exists():
            continue
        text = prompt.read_text(encoding="utf-8")
        new_text = re.sub(
            r"^(status:\s*)active\s*$", r"\1draft",
            text, count=1, flags=re.MULTILINE,
        )
        if new_text != text:
            prompt.write_text(new_text, encoding="utf-8")
            demoted += 1

    # 2) Registry table — move rows from Active Lenses → Draft Lenses
    registry = skeleton_root / "zettelkasten" / "_system" / "registries" / "AGENT_LENSES.md"
    if not registry.exists():
        return demoted
    text = registry.read_text(encoding="utf-8")
    moved_rows: list[str] = []
    new_lines: list[str] = []
    for line in text.splitlines():
        is_target_active_row = (
            line.startswith("|")
            and any(f"| {lid} " in line for lid in lens_ids)
            and line.rstrip().endswith("| active |")
        )
        if is_target_active_row:
            moved_rows.append(line.replace("| active |", "| draft |"))
            continue  # skip from output (will re-insert in Draft Lenses)
        new_lines.append(line)
    if not moved_rows:
        return demoted
    # Insert moved rows under `## Draft Lenses` (replacing the
    # `_(empty)_` placeholder if present, else appending under header).
    out: list[str] = []
    i = 0
    while i < len(new_lines):
        line = new_lines[i]
        out.append(line)
        if line.startswith("## Draft Lenses"):
            # Skip blank + `_(empty)_` placeholder if present
            j = i + 1
            while j < len(new_lines) and (new_lines[j].strip() == "" or new_lines[j].strip() == "_(empty)_"):
                j += 1
            # Emit blank + table header + moved rows
            out.append("")
            out.append("| ID | Name | Type | Input | Cadence | Self-history | Status |")
            out.append("|---|---|---|---|---|---|---|")
            out.extend(moved_rows)
            out.append("")
            i = j
            continue
        i += 1
    registry.write_text("\n".join(out) + "\n", encoding="utf-8")
    return demoted + len(moved_rows)


def _shipped_under(shipped: ShippedSet, rel_clean: str) -> list:
    """The shipped paths an entry covers: itself, or everything under it."""
    prefix = rel_clean + "/"
    return [rel for rel in shipped.paths if rel == rel_clean or rel.startswith(prefix)]


def copy_path(src_root: Path, dst_root: Path, rel: str, *, strip_template: bool, dry_run: bool,
              manifest: dict | None = None, skipped: dict | None = None,
              shipped: ShippedSet | None = None) -> int:
    """Copy the shipped files a manifest entry covers. Returns count of files copied.

    The files are the entry's share of `shipped` (`lib.manifest.shipped_files`,
    computed from `manifest` — read from `src_root` when not given — unless the
    caller passes the set it computed once). A discovery entry that is not a
    link into the skills source is not in the set (`lib.manifest.shipped_files`
    decides it); the ones this entry covers are recorded in `skipped`.
    """
    if shipped is None:
        shipped = shipped_files(src_root, manifest if manifest is not None
                                else load_manifest(src_root))
    shipped_paths = set(shipped.paths)
    rel_clean = rel.rstrip("/")
    src = src_root / rel_clean
    inside_skipped = False
    for name, verdict in shipped.skipped.items():
        link = f"{DISCOVERY_REL}/{name}"
        within = rel_clean == link or rel_clean.startswith(link + "/")
        if within or link.startswith(rel_clean + "/"):
            if skipped is not None:
                skipped.setdefault(name, verdict)
            inside_skipped = inside_skipped or within
    if inside_skipped:
        return 0
    if not os.path.lexists(src):
        print(f"  ! missing in source: {rel_clean}", file=sys.stderr)
        return 0

    # A file entry, or a top-level symlink: one path, renamed when it is a
    # strip-seed template. What `.agents/skills` leads to is in the set by name.
    if (src.is_symlink() and rel_clean != AGENTS_SKILLS_REL) or not src.is_dir():
        if rel_clean not in shipped_paths:
            print(f"  ! not shipped: {rel_clean} — git ignores it or it is a build artifact",
                  file=sys.stderr)
            return 0
        sub_rel = Path(rel_clean)
        if src.is_symlink():
            return _copy_deref_symlink(src, dst_root / sub_rel, dry_run, sub_rel,
                                       src_root, shipped_paths)
        dst_name = strip_template_suffix(sub_rel.name) if strip_template else sub_rel.name
        dst = dst_root / sub_rel.parent / dst_name
        if dry_run:
            print(f"  + {sub_rel.parent / dst_name}{' (renamed from template)' if dst_name != sub_rel.name else ''}")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        return 1

    count = 0
    for sub_posix in _shipped_under(shipped, rel_clean):
        sub_rel = Path(sub_posix)
        sub = src_root / sub_rel
        dst = dst_root / sub_rel
        # Checked before is_dir(), which follows links.
        if sub.is_symlink():
            count += _copy_deref_symlink(sub, dst, dry_run, sub_rel, src_root, shipped_paths)
            continue
        if sub.is_dir():
            continue  # a nested repository git lists as one path holds no file of ours
        if dry_run:
            print(f"  + {sub_rel}")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(sub, dst)
        count += 1
    return count


PRE_COPY = "pre-copy"
ASSEMBLED = "assembled"
# The maintainer's apparatus: never part of an assembled tree.
MAINTAINER_DIR = manifest_lib.MAINTAINER_LAYER_REL


def maintainer_paths(tree: Path) -> list[str]:
    """Every path under `maintainer/` in an assembled tree, sorted."""
    if not manifest_lib.holds_maintainer_layer(tree):
        return []
    top = tree / MAINTAINER_DIR
    if not top.is_dir() or top.is_symlink():
        return [MAINTAINER_DIR]
    found = sorted(p.relative_to(tree).as_posix() for p in top.rglob("*")
                   if p.is_file() or p.is_symlink())
    return found or [MAINTAINER_DIR + "/"]


def _phase_rows(phase: str) -> list:
    """The registry rows a release phase runs, read at call time (one home).

    pre-copy: every active row with `release_phase: pre-copy`. assembled: every
    active `both`-scope row plus every row with `release_phase: assembled` — the
    release-only rows (kind `elsewhere`) included, since this phase is where they run.
    """
    from lib import invariants  # noqa: PLC0415 — read at call time, never copied

    active = [r for r in invariants.INVARIANTS if invariants.runnable(r)]
    if phase == PRE_COPY:
        return [r for r in active if r.release_phase == PRE_COPY]
    release_only = [r for r in invariants.INVARIANTS
                    if getattr(r, "kind", "invariant") == invariants.ELSEWHERE
                    and r.release_phase == ASSEMBLED and callable(r.run)]
    return [r for r in invariants.INVARIANTS if r in release_only or (
        r in active and (r.scope == invariants.BOTH or r.release_phase == ASSEMBLED))]


def _gates_pass(rows: list, tree: Path, phase: str) -> bool:
    """Run each row over `tree`; True only when every one is green."""
    from lib import invariants  # noqa: PLC0415

    ok = True
    for row in rows:
        print(f"running gate {row.id} ({phase})...")
        result = invariants.call(row, tree)
        if result.status == invariants.GREEN:
            continue
        ok = False
        label = "RED" if result.status == invariants.RED else "could not run"
        print(f"error: gate {row.id} ({phase}) {label}: {result.reason}", file=sys.stderr)
        for line in [ln for ln in (result.details or "").splitlines() if ln.strip()][-40:]:
            print(f"    | {line}", file=sys.stderr)
    return ok


def _not_published(why: Exception) -> int:
    print(f"error: not published — {why}", file=sys.stderr)
    return 2


def _publish(place: publish.Place, assembly: Path, manifest: dict, remove: list[str], push: bool) -> int:
    try:
        planned = publish.plan(place, assembly, manifest.get("retired") or [], remove)
        print("\n" + publish.told(place, planned))
        publish.refuse_undeclared(planned)
        if not push:
            print("\nnothing was written; the same command with --push and an empty --target publishes it")
            return 0
        commit = publish.write(place, assembly, planned)
    except publish.Refused as exc:
        return _not_published(exc)
    print(f"\npushed {commit[:12]} to {place.branch}. Users receive it when its pull request is merged. "
          f"Open it, in {place.clone}:\n"
          f"  gh pr create --base {publish.MAIN} --head {place.branch} --fill")
    return 0


def main() -> int:
    # Owner text is not ASCII; std streams must not use the platform default.
    configure_std_streams()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--target", required=True, help="destination directory (must not exist or be empty)")
    ap.add_argument("--dry-run", action="store_true", help="list files without copying")
    ap.add_argument("--skip-gates", action="store_true",
                    help="run no gate, before or after copying (the seed-contract gate's own build)")
    ap.add_argument("--compare", metavar="DIR", default=None,
                    help="compare what is staged in the repository DIR with the assembled tree")
    ap.add_argument("--publish", metavar="CLONE", type=Path, default=None,
                    help="the skeleton clone; check it, build, and say what a release would change there")
    ap.add_argument("--push", action="store_true",
                    help="with --publish: make the release commit and push its branch")
    ap.add_argument("--remove", metavar="PATH", action="append", default=[],
                    help="with --publish: a skeleton file that leaves without a `retired:` entry")
    args = ap.parse_args()
    if args.compare and args.dry_run:
        ap.error("--compare needs the assembled tree, which --dry-run does not build")
    if args.publish and args.dry_run:
        ap.error("--publish without --push is the look at a release; --dry-run (or --push with it) does not go with it")
    if (args.push or args.remove) and not args.publish:
        ap.error("--push and --remove belong to --publish")
    if args.push and args.skip_gates:
        ap.error("--push publishes what the gates have passed; it does not go with --skip-gates")

    root = repo_root()
    manifest = load_manifest(root)

    target = Path(args.target).resolve()
    if not args.dry_run and target.exists() and any(target.iterdir()):
        print(f"error: target {target} exists and is not empty", file=sys.stderr)
        return 2

    place = None
    if args.publish:
        try:
            place = publish.check(root, args.publish, manifest, args.push)
        except publish.Refused as exc:
            return _not_published(exc)

    if not args.skip_gates and not _gates_pass(_phase_rows(PRE_COPY), root, "pre-copy"):
        print("error: release aborted before copying — fix the source and re-run",
              file=sys.stderr)
        return 2

    shipped = shipped_files(root, manifest)
    refused = refused_links(root, shipped, manifest)
    if refused:
        print(f"error: release aborted before copying — {len(refused)} link(s) must not ship:",
              file=sys.stderr)
        for line in refused:
            print(f"  - {line}", file=sys.stderr)
        return 2

    if not args.dry_run:
        target.mkdir(parents=True, exist_ok=True)

    total = 0
    skipped: dict = {}
    print(f"\nshipped set: {len(shipped.paths)} path(s), listed by {shipped.listed_by}")
    print(f"\nengine paths → {target}")
    for entry in manifest.get("engine", []):
        total += copy_path(root, target, entry, strip_template=False, dry_run=args.dry_run,
                           manifest=manifest, skipped=skipped, shipped=shipped)

    # Seed contract: strip-seed entries get `.template` stripped; skill-seed
    # entries (declared in `seed_skill:`) shipped verbatim above, so the owning skill can
    # materialise the live file on first run. Intent is declared, never inferred.
    seed_skill = {p.rstrip("/") for p in manifest.get("seed_skill", [])}
    unknown_skill = seed_skill - {p.rstrip("/") for p in manifest.get("engine", [])}
    if unknown_skill:
        print(f"error: seed_skill entries not in engine: {sorted(unknown_skill)}", file=sys.stderr)
        return 2
    print(f"\ntemplate paths → {target} (renamed)")
    for entry in manifest.get("template", []):
        total += copy_path(root, target, entry, strip_template=True, dry_run=args.dry_run,
                           manifest=manifest, skipped=skipped, shipped=shipped)

    print(f"\n{'would copy' if args.dry_run else 'copied'} {total} files")
    _report_skipped(skipped)
    if shipped.own_lenses:
        print(f"\nleft out, the owner's own lenses: {', '.join(shipped.own_lenses)} — a lens for every user "
              "joins `SHIPPED_LENSES` in scripts/lib/ownership.py")

    if not args.dry_run:
        # Source folders are derived from SOURCES.template.md (single source
        # of truth). After release_engine copied templates and stripped the
        # `.template` suffix, the file lives at registries/SOURCES.md in
        # the target.
        sources_template = target / "zettelkasten/_system/registries/SOURCES.md"
        source_ids = parse_source_ids_from_template(sources_template)
        if not source_ids:
            print(
                "warning: no source IDs found in SOURCES.template — "
                "skeleton will ship without inbox/processed source folders",
                file=sys.stderr,
            )

        source_dirs: list[str] = []
        for sid in source_ids:
            source_dirs.append(f"zettelkasten/_sources/inbox/{sid}")
            source_dirs.append(f"zettelkasten/_sources/processed/{sid}")

        # Non-source layout dirs that always ship empty.
        layout_dirs = [
            "zettelkasten/_records/meetings",
            "zettelkasten/_records/observations",
            "zettelkasten/0_constitution/axiom",
            "zettelkasten/0_constitution/principle",
            "zettelkasten/0_constitution/rule",
            "zettelkasten/1_projects",
            "zettelkasten/2_areas",
            "zettelkasten/3_resources/people",
            "zettelkasten/3_resources/ideas",
            "zettelkasten/3_resources/tech",
            "zettelkasten/4_archive",
            "zettelkasten/5_meta/mocs",
            "zettelkasten/6_posts",
            "zettelkasten/_system/state/batches",
            "zettelkasten/_system/state/lint-context",
        ]
        empty_dirs = source_dirs + layout_dirs
        for d in empty_dirs:
            (target / d).mkdir(parents=True, exist_ok=True)
            keep = target / d / ".gitkeep"
            if not keep.exists():
                keep.touch()

        # The maintainer runs every lens; a user gets the ones whose data they
        # have to provide first as drafts (`SHIPPED_LENSES`). Only the assembled
        # tree is touched.
        _demote_lens_status(target, lens_ids=tuple(
            lens for lens, status in SHIPPED_LENSES.items() if status == "draft"))

        leaked = maintainer_paths(target)
        if leaked:
            print(f"error: release aborted — the assembled tree holds {len(leaked)} path(s) "
                  f"under {MAINTAINER_DIR}/, which never ships: " + ", ".join(leaked)
                  + " — drop the engine: / template: entry that names it", file=sys.stderr)
            return 2

        unequal = unequal_names(target)
        if unequal:
            print(f"error: release aborted — {len(unequal)} name(s) that stand for another path "
                  "do not hold its text:", file=sys.stderr)
            for line in unequal:
                print(f"  - {line}", file=sys.stderr)
            return 2

        # The assembled tree is what users receive; the rows that mean something
        # in a released tree run over it before the operator publishes it.
        if not args.skip_gates and not _gates_pass(_phase_rows(ASSEMBLED), target, "assembled"):
            print("error: release aborted — the assembled tree fails a gate; fix the "
                  "manifest / source and re-run", file=sys.stderr)
            return 2

        if args.compare:
            differing = staged_differences(Path(args.compare), target)
            if differing:
                print(f"error: {len(differing)} path(s) staged in {args.compare} are not as "
                      "assembled:", file=sys.stderr)
                for line in differing:
                    print(f"  - {line}", file=sys.stderr)
                return 1
            print(f"\nwhat is staged in {args.compare} is the assembly, path for path")
            return 0

        print(f"\nlayout ready at {target}")
        if place:
            return _publish(place, target, manifest, args.remove, args.push)

    return 0


if __name__ == "__main__":
    sys.exit(main())
