#!/usr/bin/env python3
"""Tracked-secrets gate — no plaintext credential is part of the tree.

A credential that reaches `origin` is compromised for good. Deleting it in a
later commit does not take it back: the history keeps it, every clone and fork
has it, and the only remedy is revoking it at the provider. This repository
pushes owner data on a schedule (ticks commit and push), so a token pasted into
a note, a `.env` added by accident, or a test constant copied from a real one
is one tick away from leaving the machine — and nothing on that path reads what
it is pushing.

What the tree is: in a git work tree, the INDEX (`git ls-files -z`) — what the
next commit sends, not HEAD and not untracked files on disk; in a tree without
git (release's assembled skeleton, checked before it is published), every file
under the root except `.git/`. `lib/tree.py` owns that answer.

What counts as secret-bearing in that tree:

  * by name — `.env*`, `*.pem`, `*.key`, `*.p12`, the private half of an ssh
    key pair (`id_rsa*`, `id_dsa*`, `id_ecdsa*`, `id_ed25519*`, never `.pub`),
    `credentials*`, and anything named `secrets.env` (the decrypted file the
    roles runner writes). Case-insensitive: macOS and Windows filesystems are,
    so `.ENV` is `.env` there.
  * by content — every tracked text file, owner data included, against the
    patterns of `scripts/lib/secret_rules.py`, which a tick reads too. A tracked file whose working-tree copy
    differs from the index is scanned in both forms: the index is what the next
    commit sends, the working tree is what the next `git add` stages. A file
    with a NUL byte in its first 8 KiB is binary and gets the name scan only.
  * the decrypted credential file — `roles_config.secrets_file(base)` must
    resolve outside the work tree. It does by construction (the OS temp
    directory); this makes the construction a contract, because a TMPDIR that
    points inside the clone would put plaintext credentials one `git add -A`
    from a commit.
  * the credential store — `<base>/_system/state/secrets.enc.json` is tracked
    on purpose (a cloud role reads it from a fresh clone), so it is never
    scanned as text; instead every value in it must be a Fernet token. A store
    that cannot be verified (not JSON, not an object) is red, not clean.

A finding is reported as `path:line pattern-name` (content) or `path
name:<rule>` (name) — never the value, not even part of it: this output lands
in CI logs, which are the second most public place a secret can go.

There is deliberately no exemption list and no inline marker. An exemption is
the thing a real secret would hide behind. A test that needs a credential-shaped
string assembles it at run time from fragments, so no literal in a tracked file
matches; the red message says how.

Imports the engine's own `roles_config` (from this script's tree, never the
checked tree's), so the decrypted file's location has one home.

Usage:
  python3 scripts/check_secrets.py               # check this repository
  python3 scripts/check_secrets.py --root PATH   # check another tree, git or not

Exit codes (the result protocol every gate speaks):
  0  green — nothing secret-bearing is tracked
  1  red — every finding listed on stdout
  2  could not run — the reason on stderr (the root is missing or unreadable,
     git failed, the engine's roles_config cannot be imported, a file cannot
     be read)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ENGINE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_ROOT / "scripts"))

from lib.portable import configure_std_streams  # noqa: E402
from lib.secret_rules import (  # noqa: E402,F401
    CONTENT_PATTERNS, NAME_RULES, content_hits as hits_in, display, is_binary, name_rule, store_problems as problems_of,
)
from lib.tree import GitError, TreeError, git_output, is_work_tree_top, tree_files  # noqa: E402

EXIT_GREEN = 0
EXIT_RED = 1
EXIT_COULD_NOT_RUN = 2

# The base directory the engine ships. A clone may rename its base; the checked
# tree's base is discovered through `roles_config` first, and this name is used
# only when the tree has no roles CLI at all (nothing there can decrypt).
DEFAULT_BASE_NAME = "zettelkasten"
ROLES_CONFIG_REL_TO_BASE = "_system/scripts/roles_config.py"

# Git index modes whose blob is not file content: a symlink's blob is its
# target path, a gitlink is a submodule commit.
MODE_SYMLINK = "120000"
MODE_GITLINK = "160000"

CONTENT_REMEDY = (
    "  A real credential: revoke it at the provider first — removing it from the\n"
    "  tree does not remove it from history or from any clone.\n"
    "  A test fixture: write a synthetic token assembled at run time from\n"
    "  fragments (for example \"xox\" + \"b-\" + \"fixture-1234\"), so no literal in a\n"
    "  tracked file has the credential's shape. There is no exemption list."
)
NAME_REMEDY = (
    "  Untrack it (`git rm --cached <path>`) and keep the file outside the\n"
    "  repository; a credential a role needs goes into the encrypted store\n"
    "  (`/minder:mem:role:add`). An example file is named so it matches none of\n"
    "  these rules (`env.example`, not `.env.example`)."
)


class CouldNotRun(RuntimeError):
    """The check could not look; never reported as green."""


# --------------------------------------------------------------------------
# the tree's files and their contents
# --------------------------------------------------------------------------

def _git(root: Path, *args: str, stdin: bytes | None = None) -> bytes:
    try:
        return git_output(root, *args, stdin=stdin)
    except GitError as exc:
        raise CouldNotRun(str(exc)) from exc


def _decode(raw: bytes) -> str:
    return raw.decode("utf-8", "surrogateescape")


def _index_entries(root: Path) -> dict:
    """`{path: (mode, object_id)}` for every index entry (`git ls-files -s -z`)."""
    entries = {}
    for record in _git(root, "ls-files", "-s", "-z").split(b"\0"):
        if not record:
            continue
        meta, _, raw_path = record.partition(b"\t")
        fields = meta.split()
        if len(fields) != 3 or not raw_path:
            raise CouldNotRun(f"unexpected `git ls-files -s` record: {_decode(record)!r}")
        entries[_decode(raw_path)] = (fields[0].decode("ascii"), fields[1].decode("ascii"))
    return entries


def _read_blobs(root: Path, object_ids) -> dict:
    """Every blob's bytes, keyed by object id, in one `git cat-file --batch`."""
    unique = sorted(set(object_ids))
    if not unique:
        return {}
    out = _git(root, "cat-file", "--batch",
               stdin=b"".join(oid.encode("ascii") + b"\n" for oid in unique))
    blobs = {}
    offset = 0
    for oid in unique:
        header_end = out.index(b"\n", offset)
        header = out[offset:header_end].split()
        if len(header) != 3 or header[0].decode("ascii") != oid:
            raise CouldNotRun(f"`git cat-file --batch` could not read object {oid}")
        size = int(header[2])
        start = header_end + 1
        blobs[oid] = out[start:start + size]
        offset = start + size + 1
    return blobs


def _read_file(root: Path, rel: str) -> bytes:
    try:
        return (root / rel).read_bytes()
    except OSError as exc:
        raise CouldNotRun(f"cannot read {display(rel)}: {exc.strerror or exc}") from exc


def _git_contents(root: Path, rels: list) -> dict:
    """`{path: [bytes, ...]}` over the index: the staged blob, plus the
    working-tree copy when git reports it differs. Symlinks and submodules
    carry no file content (a symlink's blob is its target path)."""
    entries = _index_entries(root)
    regular = {rel: oid for rel, (mode, oid) in entries.items()
               if mode not in (MODE_SYMLINK, MODE_GITLINK)}
    blobs = _read_blobs(root, regular.values())
    changed = {_decode(raw) for raw in
               _git(root, "diff-files", "--name-only", "-z").split(b"\0") if raw}
    contents = {}
    for rel in rels:
        if rel not in regular:
            contents[rel] = []
            continue
        versions = [blobs[regular[rel]]]
        on_disk = root / rel
        if rel in changed and on_disk.is_file() and not on_disk.is_symlink():
            versions.append(_read_file(root, rel))
        contents[rel] = versions
    return contents


def _plain_contents(root: Path, rels: list) -> dict:
    """`{path: [bytes]}` for a tree without git: every file as it is on disk."""
    return {rel: ([] if (root / rel).is_symlink() else [_read_file(root, rel)])
            for rel in rels}


# --------------------------------------------------------------------------
# the engine's roles_config
# --------------------------------------------------------------------------

def _engine_roles_config():
    """Import `roles_config` from THIS script's tree, never the checked tree's."""
    candidates = [child for child in sorted(ENGINE_ROOT.iterdir())
                  if child.joinpath(*ROLES_CONFIG_REL_TO_BASE.split("/")).is_file()]
    if len(candidates) != 1:
        raise CouldNotRun(
            f"cannot locate the engine's roles_config: {len(candidates)} directories in "
            f"{ENGINE_ROOT} contain {ROLES_CONFIG_REL_TO_BASE} (expected exactly one)")
    scripts_dir = candidates[0].joinpath(*ROLES_CONFIG_REL_TO_BASE.split("/")).parent
    sys.path.insert(0, str(scripts_dir))
    try:
        import roles_config  # noqa: PLC0415
    except ImportError as exc:
        raise CouldNotRun(
            f"cannot import the engine's roles_config from {scripts_dir}: {exc} "
            f"(install zettelkasten/_system/scripts/requirements.txt)") from exc
    return roles_config


def _checked_base(roles_config, root: Path) -> Path:
    try:
        return roles_config.discover_base(root)
    except roles_config.RoleConfigError as exc:
        # Several bases is a broken tree; none is a fixture or a tree without
        # the roles CLI, where the engine's own base name locates the store.
        marker = roles_config.ROLES_CLI_REL_TO_BASE.split("/")
        if any(child.is_dir() and child.joinpath(*marker).is_file()
               for child in root.iterdir()):
            raise CouldNotRun(str(exc)) from exc
        return root / DEFAULT_BASE_NAME


# --------------------------------------------------------------------------
# the scans
# --------------------------------------------------------------------------

def check(root: Path) -> tuple:
    """Check the tree at `root`; raises `CouldNotRun` when it cannot look.

    Returns `(findings, notes, any_name_hit, any_content_hit)`: findings are the
    red lines, notes the green-side facts printed either way.
    """
    if not root.exists():
        raise CouldNotRun(f"{root} does not exist")
    if not root.is_dir():
        raise CouldNotRun(f"{root} is not a directory")
    root = root.resolve()
    git_tree = is_work_tree_top(root)
    try:
        rels = tree_files(root)
    except TreeError as exc:
        raise CouldNotRun(str(exc)) from exc
    contents = _git_contents(root, rels) if git_tree else _plain_contents(root, rels)

    roles_config = _engine_roles_config()
    try:
        base = _checked_base(roles_config, root)
    except OSError as exc:
        raise CouldNotRun(f"cannot read {root}: {exc.strerror or exc}") from exc
    store_rel = roles_config.secrets_store(base).relative_to(root).as_posix()

    findings = []
    notes = []

    # The decrypted file: outside the tree, or a `git add -A` commits it.
    decrypted = roles_config.secrets_file(base).resolve()
    if decrypted == root or root in decrypted.parents:
        findings.append(
            f"{decrypted.relative_to(root).as_posix()} name:decrypted-secrets — "
            f"roles_config.secrets_file resolves inside the tree (the temp "
            f"directory is inside it); point TMPDIR/TEMP outside it")

    name_hits = set()
    content_hits = set()
    store_seen = False
    store_problems = []
    for rel in rels:
        rule = name_rule(rel)
        if rule:
            name_hits.add((display(rel), rule))
        for data in contents[rel]:
            if rel == store_rel:
                store_seen = True
                for problem in problems_of(data):
                    if problem not in store_problems:
                        store_problems.append(problem)
                continue
            if is_binary(data):
                continue
            for line, name in hits_in(data):
                content_hits.add((display(rel), line, name))

    for path, rule in sorted(name_hits):
        findings.append(f"{path} name:{rule}")
    for path, line, name in sorted(content_hits):
        findings.append(f"{path}:{line} {name}")
    for problem in store_problems:
        findings.append(f"{store_rel} {problem}")

    if store_seen and not store_problems:
        notes.append(f"credential store {store_rel}: ok (every value is Fernet ciphertext)")
    elif not store_seen:
        notes.append("credential store: ok (no store tracked)")
    subject = "files in git's index" if git_tree else "files under the root (no git)"
    notes.append(f"{len(rels)} {subject} checked")
    return findings, notes, bool(name_hits), bool(content_hits)


def main(argv: list | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail when a plaintext credential is part of the tree.")
    parser.add_argument("--root", type=Path, default=ENGINE_ROOT,
                        help="the tree to check: a git work tree (its index) or a tree without git "
                             "(every file under it); default: this script's repository")
    args = parser.parse_args(argv)

    try:
        findings, notes, any_name, any_content = check(args.root)
    except CouldNotRun as exc:
        print(f"check_secrets: could not run: {exc}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN

    if not findings:
        print("check_secrets: ok — no secret-bearing path or content is tracked")
        for note in notes:
            print(f"  {note}")
        return EXIT_GREEN

    print(f"check_secrets: RED — {len(findings)} secret-bearing finding(s) "
          f"(values are never printed):")
    for finding in findings:
        print(finding)
    if any_content:
        print(CONTENT_REMEDY)
    if any_name:
        print(NAME_REMEDY)
    for note in notes:
        print(f"  {note}")
    return EXIT_RED


if __name__ == "__main__":
    configure_std_streams()
    sys.exit(main())
