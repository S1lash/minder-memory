"""The publish step of a release: the assembled tree becomes a commit on a release branch of the skeleton.

This is the one step that reaches every user, so it first establishes where it stands: `origin` of the
source and of the skeleton clone are the two repositories `maintainer/MAINTAINER.md` declares, the
engine is committed and is what `main` holds, the version is new, and the remote takes a push from
this account. A maintainer's word stands in for none of these. A build, a dry run and the gates ask
nothing of this, so a fork builds and tests as the maintainer does.

Nothing here is destructive. The commit is made from the assembled tree through an index of its own:
the files, the branch and the index of the skeleton clone stay as they are, the commit holds the
assembly path for path, and the only things written are a new branch, on the remote first, and the
marker by which the installer leaves this clone alone. A push that fails leaves nothing to undo.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import NamedTuple, Optional, Sequence

from . import ownership, version_floor
from .manifest import classify, covers, is_build_artifact
from .portable import read_text_utf8

GUIDE_REL = "maintainer/MAINTAINER.md"
VERSION_REL = "integrations/VERSION"
CHANGELOG_REL = "docs/CHANGELOG.md"
MAIN = "main"
SHIPPED_CLASSES = ("engine", "template")
TIMEOUT = 300

_ROLE_ROW = re.compile(r"^\|\s*(Source|Skeleton)\b[^|]*\|\s*`([^`]+)`", re.MULTILINE)
_WITH_SCHEME = re.compile(r"^(?P<scheme>[a-z][a-z0-9+.-]*)://(?:[^@/]*@)?(?P<host>[^/:]*)(?::\d+)?/(?P<path>.*)$",
                          re.IGNORECASE)
# Two letters at least before the colon: `C:\clone` is a folder.
_SCP = re.compile(r"^(?:[^@/\\]+@)?(?P<host>[^@/\\:]{2,}):(?P<path>[^\\]+)$")
_PASSWORD = re.compile(r"://[^/@\s]*@")


class Refused(Exception):
    """The step must not go on; nothing reached the remote."""


class Place(NamedTuple):
    """Where a release goes, established by `check`."""
    clone: Path
    version: str
    branch: str
    base: str           # the skeleton's `main`, on the remote and in the clone
    built_from: str     # the source commit


class Plan(NamedTuple):
    added: list
    changed: list
    removed: list
    undeclared: list    # would leave the skeleton, and neither `retired:` nor `--remove` says so
    title: str


# --------------------------------------------------------------------------- #
# git
# --------------------------------------------------------------------------- #

def _shown(text: str) -> str:
    return _PASSWORD.sub("://", text)


def _run(where: Path, *args: str, stdin: Optional[bytes] = None, **env: str) -> subprocess.CompletedProcess:
    # A `GIT_DIR` of the caller would turn every question to another repository.
    clean = {k: v for k, v in os.environ.items()
             if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
                          "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")}
    clean.update(LC_ALL="C", GIT_TERMINAL_PROMPT="0", **env)
    feed = {"stdin": subprocess.DEVNULL} if stdin is None else {"input": stdin}
    try:
        return subprocess.run(["git", *args], cwd=str(where), env=clean, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=TIMEOUT, **feed)
    except subprocess.TimeoutExpired:
        raise Refused(f"`git {args[0]}` in {where} did not answer in {TIMEOUT} seconds") from None
    except OSError as exc:
        raise Refused(f"cannot run git in {where}: {exc}") from None


def _git(where: Path, *args: str, stdin: Optional[bytes] = None, **env: str) -> str:
    ran = _run(where, *args, stdin=stdin, **env)
    if ran.returncode != 0:
        said = _shown(ran.stderr.decode("utf-8", "replace")).strip()
        raise Refused(f"`git {args[0]}` in {where} failed: {said or ran.returncode}")
    return ran.stdout.decode("utf-8", "surrogateescape")


def _has_commit(where: Path, commit: str) -> bool:
    return _run(where, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def _heads(where: Path) -> dict[str, str]:
    """The branches of `origin` as the remote answers now, never as the last fetch left them."""
    rows = (line.split("\t", 1) for line in _git(where, "ls-remote", "--heads", "origin").splitlines())
    return {ref[len("refs/heads/"):]: commit for commit, ref in rows}


def _paths(listed: str) -> list[str]:
    return [path for path in listed.split("\0") if path]


# --------------------------------------------------------------------------- #
# identity
# --------------------------------------------------------------------------- #

def _repository(url: str) -> tuple[str, str]:
    url = url.strip()
    found = _WITH_SCHEME.match(url) or _SCP.match(url)
    host = found["host"] if found else ""
    path = found["path"] if found else url
    if found and found.groupdict().get("scheme", "").lower() == "file":
        host, path = "", "/" + path
    path = path.rstrip("/")
    path = path[:-len(".git")] if path.endswith(".git") else path
    # A host treats the names of its repositories without case; a disk may not.
    return (host.lower(), path.strip("/").lower()) if host else ("", path)


def same_repository(a: str, b: str) -> bool:
    """One repository, whichever way its address is written: https, ssh, with or without `.git`."""
    return bool(a.strip()) and bool(b.strip()) and _repository(a) == _repository(b)


def declared(root: Path) -> tuple[str, str]:
    """The source and the skeleton, from the Identity section of the maintainer's guide."""
    guide = root / GUIDE_REL
    if not guide.is_file():
        raise Refused(f"there is no {GUIDE_REL}: only the maintainer's clone publishes. "
                      "A build with --target alone works in any clone")
    section = re.search(r"^## Identity\b.*?(?=^## |\Z)", read_text_utf8(guide), re.MULTILINE | re.DOTALL)
    rows = _ROLE_ROW.findall(section.group(0)) if section else []
    if sorted(role for role, _ in rows) != ["Skeleton", "Source"]:
        raise Refused(f"the Identity section of {GUIDE_REL} does not name one Source and one Skeleton")
    named = dict(rows)
    return named["Source"], named["Skeleton"]


def _check_origin(where: Path, wanted: str, role: str) -> None:
    addresses = _git(where, "remote", "get-url", "--all", "origin").splitlines()
    addresses += _git(where, "remote", "get-url", "--push", "--all", "origin").splitlines()
    for address in addresses:
        if not same_repository(address, wanted):
            raise Refused(f"`origin` of {where} is {_shown(address)}, and {GUIDE_REL} names "
                          f"{_shown(wanted)} as the {role}")


# --------------------------------------------------------------------------- #
# before the build
# --------------------------------------------------------------------------- #

def _shipped(paths: Sequence[str], manifest: dict) -> list[str]:
    found = ((path, classify(path, manifest)) for path in paths)
    return [path for path, answer in found if answer is not None and answer[0] in SHIPPED_CLASSES]


def _some(paths: Sequence[str]) -> str:
    return ", ".join(paths[:5]) + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")


def _check_source(root: Path, manifest: dict) -> str:
    """The commit the release is built from. The notes of a live base may be open or newer."""
    head = _git(root, "rev-parse", "HEAD").strip()
    main = _heads(root).get(MAIN)
    if main is None or not _has_commit(root, main):
        raise Refused(f"this clone does not hold the `{MAIN}` of its origin: git -C {root} fetch origin")
    open_files = _shipped(_paths(_git(root, "diff", "--name-only", "--no-renames", "-z", "HEAD", "--"))
                          + _paths(_git(root, "ls-files", "--others", "--exclude-standard", "-z")), manifest)
    if open_files:
        raise Refused(f"engine files that no commit holds: {_some(open_files)}. Commit them and push")
    if _run(root, "merge-base", "--is-ancestor", head, main).returncode != 0:
        raise Refused(f"{head[:12]} is not on `{MAIN}` of the origin yet. Merge it and push first")
    newer = _shipped(_paths(_git(root, "diff", "--name-only", "--no-renames", "-z", head, main, "--")), manifest)
    if newer:
        raise Refused(f"`{MAIN}` of the origin holds a newer engine than this checkout: {_some(newer)}")
    return head


def check(root: Path, clone: Path, manifest: dict, push: bool = False) -> Place:
    """Everything that can be known before a build. Raises `Refused`; writes nothing."""
    if push and os.name == "nt":
        raise Refused("Windows keeps no executable bit, so a release published from here would drop "
                      "it from every script. Publish from macOS or Linux")
    source, skeleton = declared(root)
    _check_origin(root, source, "source")
    clone = clone.resolve()
    if not (clone / ".git").exists():
        raise Refused(f"{clone} is not a git clone")
    _check_origin(clone, skeleton, "skeleton")
    built_from = _check_source(root, manifest)

    version = read_text_utf8(root / VERSION_REL).strip()
    branch = f"release/{version}"
    heads = _heads(clone)
    base = heads.get(MAIN)
    if base is None:
        raise Refused(f"the skeleton has no `{MAIN}` branch")
    if not _has_commit(clone, base):
        raise Refused(f"the skeleton clone is behind its remote: git -C {clone} fetch origin")
    published = _git(clone, "show", f"{base}:{VERSION_REL}").strip()
    try:
        newer = version_floor.parse(version) > version_floor.parse(published)
    except ValueError:
        raise Refused(f"cannot compare the versions {version!r} and {published!r}") from None
    if not newer:
        raise Refused(f"the skeleton holds {published} and this is {version}: a published number is "
                      f"never reused. Raise {VERSION_REL}")
    if branch in heads:
        raise Refused(f"{branch} stands on the skeleton's remote already: finish its pull request")
    if _run(clone, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
        raise Refused(f"the skeleton clone has a branch {branch} of its own: look at it, then rename or delete it")
    try:
        _git(clone, "push", "--dry-run", "origin", f"{base}:refs/heads/{branch}")
    except Refused as exc:
        raise Refused(f"the skeleton takes no push from here: {exc}") from None
    return Place(clone, version, branch, base, built_from)


# --------------------------------------------------------------------------- #
# after the build
# --------------------------------------------------------------------------- #

def built_entries(assembly: Path) -> dict[str, tuple[str, str]]:
    """What git would hold for the assembled tree: path to (mode, blob)."""
    built = {}
    for path in assembly.rglob("*"):
        rel = path.relative_to(assembly).as_posix()
        if is_build_artifact(rel) or not (path.is_symlink() or path.is_file()):
            continue
        if path.is_symlink():
            mode, data = "120000", os.fsencode(os.readlink(path))
        else:
            runs = os.name != "nt" and path.stat().st_mode & 0o100
            mode, data = "100755" if runs else "100644", path.read_bytes()
        built[rel] = (mode, hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest())
    return built


def _held(clone: Path, commit: str) -> dict[str, tuple[str, str]]:
    held = {}
    for row in _paths(_git(clone, "ls-tree", "-r", "-z", "--full-tree", commit)):
        head, path = row.split("\t", 1)
        mode, _kind, blob = head.split(" ")
        held[path] = (mode, blob)
    return held


def title(assembly: Path, version: str) -> str:
    """The heading of this version in the change notes, which is also the title of the release."""
    text = read_text_utf8(assembly / CHANGELOG_REL, default="")
    entries = dict(re.findall(r"^## (\S+)[^\n]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL))
    if entries.get("Unreleased", "").strip():
        raise Refused(f"{CHANGELOG_REL} still holds lines under `Unreleased`: move them into the "
                      f"entry of {version}")
    heading = re.search(rf"^## ({re.escape(version)} — \S[^\n]*)$", text, re.MULTILINE)
    if not heading or not entries.get(version, "").strip():
        raise Refused(f"{CHANGELOG_REL} has no entry `## {version} — <title>` with text")
    return heading.group(1).strip()


def plan(place: Place, assembly: Path, retired: Sequence[str], remove: Sequence[str] = ()) -> Plan:
    held, built = _held(place.clone, place.base), built_entries(assembly)
    gone = sorted(set(held) - set(built))
    undeclared = [rel for rel in gone
                  if rel not in remove and not any(covers(entry, rel) for entry in retired)]
    return Plan(sorted(set(built) - set(held)),
                sorted(rel for rel in set(built) & set(held) if built[rel] != held[rel]),
                gone, undeclared, title(assembly, place.version))


def refuse_undeclared(planned: Plan) -> None:
    if planned.undeclared:
        raise Refused("these files stand in the skeleton and the release does not hold them: "
                      + ", ".join(planned.undeclared) + ". Declare each under `retired:` in "
                      ".engine-manifest.yml, so that it leaves users' clones too, or, for a file no "
                      "clone needs to lose, name it with --remove <path>")


def write(place: Place, assembly: Path, planned: Plan) -> str:
    """Commit the assembly on the release branch and push it. Returns the commit."""
    git_dir = Path(_git(place.clone, "rev-parse", "--absolute-git-dir").strip())
    built = built_entries(assembly)
    with tempfile.TemporaryDirectory() as tmp:
        env = {"GIT_DIR": str(git_dir), "GIT_WORK_TREE": str(assembly), "GIT_INDEX_FILE": str(Path(tmp) / "index")}
        # Named path by path, so no ignore rule of the clone or the machine leaves one out.
        _git(assembly, "update-index", "--add", "-z", "--stdin",
             stdin=b"".join(os.fsencode(rel) + b"\0" for rel in sorted(built)), **env)
        tree = _git(assembly, "write-tree", **env).strip()
    held = _held(place.clone, tree)
    if held != built:
        differing = sorted(rel for rel in {*held, *built} if held.get(rel) != built.get(rel))
        raise Refused(f"git would not store the assembly as it was built: {_some(differing)}")
    message = f"{planned.title}\n\nBuilt-From: {place.built_from}\n"
    commit = _git(place.clone, "commit-tree", tree, "-p", place.base, "-F", "-",
                  stdin=message.encode("utf-8")).strip()
    mark(git_dir)
    _git(place.clone, "push", "origin", f"{commit}:refs/heads/{place.branch}")
    _git(place.clone, "update-ref", f"refs/heads/{place.branch}", commit, "")
    return commit


def mark(git_dir: Path) -> None:
    """The release clone is known by this file, never by its remote: a user who cloned the
    skeleton directly has the same `origin` and is wired like anybody else."""
    marker = git_dir / ownership.RELEASE_CLONE_MARKER
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.touch()


def told(place: Place, planned: Plan) -> str:
    """The plan in words, the same for a look and for a push."""
    lines = [f"publish {planned.title}", f"  into {place.clone}, branch {place.branch}, on top of {place.base[:12]}",
             f"  built from {place.built_from[:12]}"]
    for word, paths in (("new", planned.added), ("changed", planned.changed), ("leaves", planned.removed)):
        lines.append(f"  {word}: {len(paths)}")
        lines += [f"    {path}" for path in paths]
    return "\n".join(lines)
