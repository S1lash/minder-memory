#!/usr/bin/env python3
"""What an engine update does to each file of this clone, and doing it.

    landing.py plan   --remote R --branch B [--dry-run]   fetch, pin the commit, answer per file
    landing.py plan   --commit C                          the same for a commit already fetched
    landing.py pick   --plan P --to F [--under DIR] [--take PATH]
                                                          which of these files land; the gate
    landing.py land   --commit C --paths-file F           check out exactly those files
    landing.py begin  [--commit C]                        start, or go on with a stopped update:
                                                          notes the commit it lands, gives back
                                                          what an older one removed
    landing.py step -- CMD ...                            run a step of the update, noting what
                                                          it writes; exits as CMD does
    landing.py wrote [--from OLD] [--was FILE] -- PATH .. a program inside a step names what it
                                                          has just written; `--from` a file it
                                                          moved, `--was` holds the text it replaced
    landing.py changed                                    the files the update wrote
    landing.py commit --message M                         commit exactly those files

The update skill and `scripts/sync_engine.sh` both call this, so what is the engine's
to replace is decided once. `plan` prints one TAB-separated line per file:

    new            the clone has no such file
    same           nothing to do
    update         the engine's own text, which the release replaces
    resume         a landing that stopped half way; landing it again finishes it
    owner-changed  the owner's text: kept, and named
    collision      a file of the owner's where the release brings one: stops the update
    unknown        a shallow history cannot tell the engine's text from the owner's: kept, named

and, beside them, `commit` (the pinned commit), `version` (here, there), `open` (an
owner's text that is not committed: stops the update), `leaving` (a file the engine
shipped into `scripts/`, `.claude/skills/` or `.agents/skills/` and no longer does), `staying` (such a file
the owner has edited), `replaced` (the owner's committed text, over which the release
already stands), `settled` (a kept file whose own text this release did not change) and
`hunk` (a kept entry file: the path, the nearest heading, and the lines that differ as a
JSON string).

Whose text it is follows from the releases' own history, which the fetch brings: a clone
made from a template shares no commit with it, so no merge base is asked for. A text is
the engine's when the release the clone is on shipped it, or when another release did and
the owner did not put it there in place of a newer one.

What the update writes is noted as it writes it, in the git folder: `land` before it
touches a file, `step` around the command it runs. The note outlives an interrupted run
and goes with the commit, so a retry commits the first run's files too. The owner may save a
note while a step runs, so a file that changed meanwhile is the update's only when its text is
one the update makes at that path (`Explained`), or the one a program named (`Work`, `wrote`).
Migrations that an older program runs without a step name theirs too, and `begin` takes in what
such a run left uncommitted. Any other, and a file that held an open edit of the owner's or got one since, is named and stays
out of the commit. A file
that git ignores and the index does not hold is this machine's alone: to the update it is not
there, so a commit that removes the path removes it, and leaves that file where it is.

Exit codes: 0 done · 1 could not (nothing decided, or a landing that stopped; run it
again) · 2 wrong use · 3 `pick` only: the update must not go on. `step` has its
command's, and 70 when what the command wrote could not be noted.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lib import manifest as manifest_lib  # noqa: E402
from lib import ownership  # noqa: E402
from lib.migrations import undone  # noqa: E402
from lib.portable import configure_std_streams  # noqa: E402

MANIFEST = ".engine-manifest.yml"
VERSION_FILE = "integrations/VERSION"
LEDGERS = (".engine-migrations.jsonl", ".engine-migrations-applied")
DISCOVERY = manifest_lib.DISCOVERY_REL + "/"
SKILLS = manifest_lib.SKILLS_SOURCE_REL + "/"
FORMER_SKILLS = "integrations/claude-code/skills/"
AGENTS_SKILLS = manifest_lib.AGENTS_SKILLS_REL + "/"
SCRIPTS = "scripts/"
# The folders whose engine files leave as soon as a release no longer holds them.
EMPTIED = (SCRIPTS, DISCOVERY, AGENTS_SKILLS)
ENTRY = "AGENTS.md"
# The vault's help pages: copies `integrations/obsidian/seed.sh` makes of pages in these folders.
VAULT, VAULT_SEED = "zettelkasten/", "integrations/obsidian/"
HELP, HELP_SOURCES = VAULT + "5_meta/help/", ("docs/", VAULT_SEED)
# In the git folder: what the update wrote, what its programs name as written; and the variable
# that tells them to.
NOTES, JOURNAL = "minder-update-notes", "minder-update-wrote"
UPDATING = "MINDER_UPDATE_STEP"

NEW, SAME, UPDATE, RESUME = "new", "same", "update", "resume"
OWNER, COLLISION, UNKNOWN = "owner-changed", "collision", "unknown"
LANDS = (NEW, UPDATE, RESUME)
LEAVING, STAYING, OPEN, REPLACED = "leaving", "staying", "open", "replaced"
SETTLED = "settled"
HUNK = "hunk"

# States of a path in the working tree that are not a blob name.
FOLDER, BLOCKED, SPECIAL = "<folder>", "<blocked>", "<special>"
UNREADABLE = "<unreadable>"

EXIT_OK, EXIT_FAILED, EXIT_USAGE, EXIT_STOP = 0, 1, 2, 3
EXIT_NOTING = 70      # no command an update runs ends with it
# Windows caps a command line at 32 767 characters.
ARGUMENT_BUDGET = 20_000


class LandingError(Exception):
    """The command could not do its work; the message says why and what to do."""


class NotingError(LandingError):
    """What a step wrote could not be noted; the step's own outcome is another matter."""


def _unit(path: str) -> Tuple[str, ...]:
    """The files that are kept or replaced together: a skill's file and the same file in the
    two discovery folders."""
    for folder in (SKILLS, DISCOVERY, AGENTS_SKILLS):
        rest = path[len(folder):]
        if path.startswith(folder) and "/" in rest:
            return SKILLS + rest, DISCOVERY + rest, AGENTS_SKILLS + rest
    return (path,)


# --------------------------------------------------------------------------- #
# git
# --------------------------------------------------------------------------- #

class Git:
    def __init__(self, root: Path):
        self.root = root

    def run(self, *args: str, stdin: Optional[bytes] = None,
            check: bool = True, env: Optional[Dict[str, str]] = None
            ) -> subprocess.CompletedProcess:
        env = dict(env or os.environ, GIT_OPTIONAL_LOCKS="0", MSYS_NO_PATHCONV="1")
        done = subprocess.run(["git", "-C", str(self.root), "-c", "core.quotepath=false", *args],
                              input=stdin if stdin is not None else b"",
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        if check and done.returncode != 0:
            raise LandingError(f"git {args[0]} failed: {_text(done.stderr).strip()[-600:]}")
        return done

    def out(self, *args: str, stdin: Optional[bytes] = None) -> str:
        return _text(self.run(*args, stdin=stdin).stdout)

    def blobs(self, names: Iterable[str]) -> Dict[str, bytes]:
        """The contents of the named blobs."""
        wanted = sorted(set(names))
        if not wanted:
            return {}
        raw = self.run("cat-file", "--batch", stdin=("\n".join(wanted) + "\n").encode()).stdout
        found: Dict[str, bytes] = {}
        at = 0
        while at < len(raw):
            end = raw.index(b"\n", at)
            head = raw[at:end].split(b" ")
            at = end + 1
            if len(head) == 3:
                size = int(head[2])
                found[head[0].decode()] = raw[at:at + size]
                at += size + 1
        return found


def _text(raw: bytes) -> str:
    return raw.decode("utf-8", "surrogateescape")


def _batches(paths: Sequence[str]) -> Iterable[List[str]]:
    held: List[str] = []
    size = 0
    for path in paths:
        if held and size + len(path) > ARGUMENT_BUDGET:
            yield held
            held, size = [], 0
        held.append(path)
        size += len(path) + 3
    if held:
        yield held


def _tree(git: Git, commit: str) -> Dict[str, Tuple[str, str]]:
    """path → (mode, blob) of every file of a commit."""
    found = {}
    for entry in git.out("ls-tree", "-r", "-z", "--full-tree", commit).split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            mode, kind, blob = meta.split(" ")
            if kind == "blob":
                found[path] = (mode, blob)
    return found


def _index(git: Git) -> Dict[str, Tuple[str, str]]:
    """path → (mode, blob); a path in conflict holds a blob no text has."""
    found = {}
    for entry in git.out("ls-files", "-s", "-z").split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            mode, blob, stage = meta.split(" ")
            found[path] = (mode, blob if stage == "0" else "<conflict>")
    return found


# --------------------------------------------------------------------------- #
# what was ever shipped, and what the owner committed
# --------------------------------------------------------------------------- #

class Change(NamedTuple):
    commit: str
    path: str
    before: Optional[str]
    after: Optional[str]


def _changes(git: Git, *args: str) -> List[Change]:
    """The file changes of a `git log`, in its order."""
    raw = git.out("-c", "log.showroot=true", "log", "--raw", "-z", "--no-renames", "--no-abbrev",
                  "--no-ext-diff", "--no-show-signature", "--format=%x01%H", *args)
    found: List[Change] = []
    commit = ""
    tokens = iter(raw.split("\0"))
    for token in tokens:
        token = token.strip("\n")
        if token.startswith("\x01"):
            commit = token[1:]
        elif token.startswith(":"):
            _old, _new, before, after, _how = token[1:].split(" ")
            found.append(Change(commit, next(tokens), _blob(before), _blob(after)))
    return found


def _blob(name: str) -> Optional[str]:
    return None if set(name) == {"0"} else name


class Releases:
    """The mainline of the fetched branch: which text each path had when."""

    def __init__(self, git: Git, commit: str):
        order = git.out("rev-list", "--first-parent", "--reverse", commit).split()
        at = {name: i for i, name in enumerate(order)}
        self.order, self.count = order, len(order)
        self.events: Dict[str, List[Tuple[int, Optional[str]]]] = {}
        for change in _changes(git, "--first-parent", "-m", "--reverse", commit):
            self.events.setdefault(change.path, []).append((at[change.commit], change.after))
        versions = self.events.get(VERSION_FILE, [])
        texts = git.blobs(blob for _, blob in versions if blob)
        self._versions = [(i, texts[blob].decode("utf-8", "replace").strip() if blob else "")
                          for i, blob in versions]
        cut = _cut_commits(git)
        self.cut = bool(cut & set(order))

    def span(self, version: str) -> Optional[Tuple[int, int]]:
        """The first and last commit whose VERSION is this one."""
        held = []
        for n, (start, value) in enumerate(self._versions):
            end = self._versions[n + 1][0] - 1 if n + 1 < len(self._versions) else self.count - 1
            if value == version:
                held += [start, end]
        return (min(held), max(held)) if held else None

    def texts(self, path: str) -> Set[str]:
        return {blob for _, blob in self.events.get(path, ()) if blob}

    def during(self, path: str, span: Optional[Tuple[int, int]]) -> Set[str]:
        """The texts `path` had at any commit of the span."""
        if span is None:
            return set()
        held: Set[str] = set()
        events = self.events.get(path, [])
        for n, (start, blob) in enumerate(events):
            end = events[n + 1][0] - 1 if n + 1 < len(events) else self.count - 1
            if blob and start <= span[1] and end >= span[0]:
                held.add(blob)
        return held

    def first(self, path: str, blob: Optional[str] = None) -> Optional[int]:
        for i, held in self.events.get(path, ()):
            if held and (blob is None or held == blob):
                return i
        return None


def _cut_commits(git: Git) -> Set[str]:
    path = Path(git.out("rev-parse", "--git-path", "shallow").strip())
    path = path if path.is_absolute() else git.root / path
    return set(path.read_text(encoding="ascii").split()) if path.is_file() else set()


class Owned:
    """What the clone's own commits did to the engine's paths; read when first asked."""

    def __init__(self, git: Git, commit: str):
        self._git, self._commit = git, commit
        self._own: Optional[Dict[str, List[Change]]] = None
        self._all: Optional[Dict[str, Set[str]]] = None
        self._cut = _cut_commits(git)

    def _load(self) -> None:
        own = set(self._git.out("rev-list", "HEAD", "^" + self._commit).split())
        self._own, self._all = {}, {}
        for change in _changes(self._git, "HEAD"):
            if change.after:
                self._all.setdefault(change.path, set()).add(change.after)
            if change.commit in own:
                self._own.setdefault(change.path, []).append(change)

    def setting(self, path: str, blob: str) -> Optional[Change]:
        """The newest commit of the owner's that gave `path` this text."""
        if self._own is None:
            self._load()
        assert self._own is not None
        return next((c for c in self._own.get(path, ()) if c.after == blob), None)

    def held(self, path: str) -> Set[str]:
        if self._all is None:
            self._load()
        assert self._all is not None
        return self._all.get(path, set())

    def is_cut(self, commit: str) -> bool:
        return commit in self._cut


# --------------------------------------------------------------------------- #
# the working tree
# --------------------------------------------------------------------------- #

class Worktree:
    """The working tree in git's terms: what `git add` would record for a path."""

    def __init__(self, git: Git):
        self.git, self.root = git, git.root
        self._hashed: Dict[str, str] = {}

    def link_blob(self, path: Path) -> str:
        return self.name_of(os.readlink(path).replace(os.sep, "/").encode("utf-8", "surrogateescape"))

    def name_of(self, data: bytes) -> str:
        return self.git.out("hash-object", "--no-filters", "--stdin", stdin=data).strip()

    def blocker(self, rel: str) -> Optional[str]:
        """The nearest-to-root ancestor of `rel` that is there and is no real folder."""
        parts = rel.split("/")
        for n in range(1, len(parts)):
            above = "/".join(parts[:n])
            try:
                mode = os.lstat(self.root / above).st_mode
            except OSError:
                return None
            if not stat.S_ISDIR(mode):
                return above
        return None

    def read(self, paths: Iterable[str]) -> Dict[str, Optional[str]]:
        """path → blob, None when absent, or FOLDER / BLOCKED / SPECIAL."""
        found: Dict[str, Optional[str]] = {}
        files: List[str] = []
        for rel in paths:
            if self.blocker(rel):
                found[rel] = BLOCKED
                continue
            path = self.root / rel
            try:
                mode = os.lstat(path).st_mode
            except OSError:
                found[rel] = None
                continue
            if stat.S_ISLNK(mode):
                found[rel] = self.link_blob(path)
            elif stat.S_ISDIR(mode):
                try:
                    found[rel] = FOLDER if any(path.iterdir()) else None
                except OSError:
                    found[rel] = UNREADABLE
            elif stat.S_ISREG(mode):
                files.append(rel)
            else:
                found[rel] = SPECIAL
        # On its input git reads a name line by line, and a quoted one as an escaped one.
        odd = [f for f in files if f.startswith('"') or "\n" in f or "\r" in f]
        self._hash([f for f in files if f not in odd], found)
        for name in odd:
            self._hash([name], found, listed=False)
        return found

    def _hash(self, files: List[str], found: Dict[str, Optional[str]], listed: bool = True) -> None:
        """Name the files' texts; one that git cannot open is UNREADABLE and spoils no other."""
        if not files:
            return
        done = self.git.run("hash-object", "--stdin-paths", check=False,
                            stdin="".join(f"{f}\n" for f in files).encode("utf-8", "surrogateescape")
                            ) if listed else self.git.run("hash-object", "--", *files, check=False)
        names = done.stdout.decode("ascii").split()
        if done.returncode == 0 and len(names) == len(files):
            found.update(zip(files, names))
        elif len(files) == 1:
            found[files[0]] = UNREADABLE
        else:
            half = len(files) // 2
            self._hash(files[:half], found)
            self._hash(files[half:], found)


def hidden(git: Git, paths: Iterable[str]) -> Set[str]:
    """Those of the paths that the index does not hold and git ignores: whatever stands there
    is this machine's own, and no commit takes it."""
    index, worktree = _index(git), Worktree(git)
    asked = [p for p in paths if p not in index and not worktree.blocker(p)]
    if not asked:
        return set()
    done = git.run("check-ignore", "-z", "--stdin", check=False,
                   stdin="".join(f"{p}\0" for p in asked).encode("utf-8", "surrogateescape"))
    if done.returncode not in (0, 1):
        raise LandingError(f"git check-ignore failed: {_text(done.stderr).strip()[-600:]}")
    return set(filter(None, _text(done.stdout).split("\0")))


def not_shipped(releases: "Releases", worktree: Worktree, index: Dict[str, Tuple[str, str]],
                paths: Sequence[str]) -> List[str]:
    """Which of these files hold, on disk or in the index, a text the engine never shipped
    there. The one answer to «may a file the engine no longer ships be removed». A shipped
    text the engine's own rename map has rewritten in the clone is the engine's too, and a
    file whose twin is the owner's (`_unit`) stays with it."""
    files = {p for path in paths for p in _unit(path)}
    disk = worktree.read(files)
    theirs = set()
    for path in files:
        held = {disk[path], index[path][1] if path in index else None} - {None, BLOCKED}
        if not all(was_shipped(releases, worktree, path, text) for text in held):
            theirs.add(path)
    return [p for p in paths if theirs & set(_unit(p))]


def was_shipped(releases: "Releases", worktree: Worktree, path: str, blob: str) -> bool:
    """Is this text one the engine shipped at this path, or its rename map made of one?"""
    texts = releases.texts(path)
    return blob in texts or blob in _renamed(texts, worktree, path)


def _rename_map(root: Path):
    """The rename map of migration 032, set to this clone's names; None once it is retired."""
    migrations = str(Path(__file__).resolve().parents[1] / "migrations")
    sys.path.insert(0, migrations)
    try:
        import _032_minder_memory_rebrand as rename_map  # noqa: PLC0415
    except ImportError:
        return None
    finally:
        sys.path.remove(migrations)
    base = root / "zettelkasten"
    rename_map._OWNER_BASE = base if base.is_dir() else None      # whose names it protects
    return rename_map


def _is_code(rename_map, path: str) -> bool:
    name = Path(path)
    return rename_map.is_code_path(path, name.name, name.suffix.lower())


def _renamed(shipped: Set[str], worktree: Worktree, path: str) -> Set[str]:
    """What the rename map makes of these texts."""
    rename_map = _rename_map(worktree.root)
    if rename_map is None:
        return set()
    code = _is_code(rename_map, path)
    found = set()
    for raw in worktree.git.blobs(shipped).values():
        try:
            text = rename_map.rebrand_text(raw.decode("utf-8"), code=code)
        except UnicodeDecodeError:
            continue
        found.add(worktree.name_of(text.encode("utf-8")))
    return found


def _files_under(root: Path, rel: str) -> List[str]:
    """Every file below a folder, links included, never followed."""
    found = []
    for base, dirs, names in os.walk(root / rel):
        here = Path(base)
        links = [d for d in dirs if (here / d).is_symlink()]
        dirs[:] = [d for d in dirs if d not in links]
        found += [(here / name).relative_to(root).as_posix() for name in names + links]
    return found


def _prune(root: Path, rel: str, stop: str) -> None:
    """Remove the folders `rel` leaves empty, up to and without `stop`."""
    above = Path(rel).parent
    while above.as_posix() not in (stop.rstrip("/"), "."):
        try:
            (root / above).rmdir()
        except OSError:
            return
        above = above.parent


# --------------------------------------------------------------------------- #
# the plan
# --------------------------------------------------------------------------- #

def _sections(git: Git, commit: str, tree: Dict[str, Tuple[str, str]]) -> Dict[str, List[str]]:
    """The lists of a release's own manifest."""
    if MANIFEST not in tree:
        raise LandingError(f"{commit} holds no {MANIFEST}: it is no engine release")
    with tempfile.TemporaryDirectory(prefix="minder-landing-") as holder:
        path = Path(holder) / "manifest.yml"
        path.write_bytes(git.blobs([tree[MANIFEST][1]])[tree[MANIFEST][1]])
        return {name: manifest_lib.read_section_lite(path, name)
                for name in (*manifest_lib.CLASS_SECTIONS, "retired")}


def retires(retired: Iterable[str], path: str) -> bool:
    """Is the file one of these retired paths, or in one? A folder may stand there without `/`."""
    return any(manifest_lib.covers(entry, path) or path.startswith(entry.rstrip("/") + "/")
               for entry in retired)


class Plan:
    def __init__(self, root: Path, commit: str, remote: Optional[str] = None):
        self.git = Git(root)
        self.commit = commit
        self.tree = _tree(self.git, commit)
        self.sections = _sections(self.git, commit, self.tree)
        self.releases = Releases(self.git, commit)
        self.owned = Owned(self.git, commit)
        self.worktree = Worktree(self.git)
        self.head = _tree(self.git, "HEAD")
        self.index = _index(self.git)
        self.written = {p: note.disk for p, note in Notes(self.git).files.items() if note.ours}
        self.version = self._version(self.head.get(VERSION_FILE))
        self.release_version = self._version(self.tree.get(VERSION_FILE))
        self.span = self.releases.span(self.version)
        self.branch_release = self._branch_release(remote)
        self.engine = sorted(p for p in self.tree if self._is_engine(p))
        if not self.engine:
            raise LandingError(
                f"not one of the engine paths of {MANIFEST} is in {commit}. An up-to-date clone "
                "never looks like this: something mangled the paths, or this is no engine release.\n"
                "  Recover with:  bash scripts/sync_engine.sh --self-heal\n"
                "  (and the --remote and --branch of this run)")
        self.disk = self.worktree.read(self.engine)
        self.answers: Dict[str, str] = {}
        self.notes: List[Tuple[str, str]] = []
        self._answer_all()

    # -- reading ----------------------------------------------------------- #

    def _is_engine(self, path: str) -> bool:
        try:
            answer = manifest_lib.classify(path, self.sections)
        except manifest_lib.ManifestTieError as exc:
            raise LandingError(str(exc)) from exc
        return answer is not None and answer[0] == "engine"

    def _version(self, entry: Optional[Tuple[str, str]]) -> str:
        if entry is None:
            return ""
        return self.git.blobs([entry[1]])[entry[1]].decode("utf-8", "replace").strip()

    def _branch_release(self, remote: Optional[str]) -> Dict[str, Tuple[str, str]]:
        """The files of the release the clone is on, when it was published on a branch of its
        own (`release/<version>`): what differs there is on no commit of the mainline."""
        if not remote or not self.version:
            return {}
        ref = f"refs/remotes/{remote}/release/{self.version}"
        if self.git.run("rev-parse", "--verify", "--quiet", ref, check=False).returncode != 0:
            return {}
        tree = _tree(self.git, ref)
        return tree if self._version(tree.get(VERSION_FILE)) == self.version else {}

    # -- whose text is it --------------------------------------------------- #

    def untouched(self, path: str, blob: str) -> Optional[bool]:
        """Is this committed text the engine's, there by the engine's doing? None: cannot tell."""
        if blob in self.releases.during(path, self.span) \
                or self.branch_release.get(path, ("", ""))[1] == blob:
            return True
        shipped = self.releases.texts(path)
        if blob not in shipped:
            if was_shipped(self.releases, self.worktree, path, blob):
                return True       # the engine's rename of the product went over it
            return None if self.releases.cut else False
        change = self.owned.setting(path, blob)
        if change is None:
            return True
        if change.before is None:
            return None if self.owned.is_cut(change.commit) else True
        if change.before not in shipped:
            return False
        return self._rank(path, change.before) < self._rank(path, blob)

    def _rank(self, path: str, blob: str) -> int:
        found = self.releases.first(path, blob)
        return -1 if found is None else found

    def _theirs(self, path: str) -> str:
        """The owner's text at an engine path: a changed file, or one that was there first?"""
        first = self.releases.first(path)
        if path in self.branch_release or self.span and first is not None and first <= self.span[1]:
            return OWNER      # the clone's own release ships it, or an earlier one did
        return OWNER if self.owned.held(path) & self.releases.texts(path) else COLLISION

    # -- per file ----------------------------------------------------------- #

    def _answer_all(self) -> None:
        for path in self.engine:
            self.answers[path] = self._answer(path)
        for unit in dict.fromkeys(map(_unit, self.engine)):
            # A missing file is not replaced: a skill whose copy is absent would not load. Except
            # in `.agents/skills`: beside a kept skill another runtime would load another text.
            here = [p for p in unit if p in self.answers]
            held = [p for p in here if self.answers[p] != NEW]
            for word in (COLLISION, UNKNOWN, OWNER):
                if word in [self.answers[p] for p in held]:
                    held += [p for p in here if p not in held and p.startswith(AGENTS_SKILLS)
                             and word != COLLISION]
                    self.answers.update({p: word for p in held})
                    break
        for path in self._gone():
            self.notes.append((self._leaves(path), path))
        self.notes += [(SETTLED, path) for path in self.engine
                       if self.answers[path] == OWNER
                       and self.tree[path][1] in self.releases.during(path, self.span)]

    def _answer(self, path: str) -> str:
        mode, target = self.tree[path]
        head = self.head[path][1] if path in self.head else None
        index = self.index[path][1] if path in self.index else None
        disk = self.disk[path]
        if path == VERSION_FILE and disk not in (FOLDER, BLOCKED, SPECIAL):
            # It says which engine stands here: nobody's text, and never a reason to stop.
            if head == index == disk:
                return NEW if head is None else SAME if head == target else UPDATE
            return RESUME
        if disk == BLOCKED:
            above = self.worktree.blocker(path)
            assert above is not None
            if self.engines_stand_in(above):
                disk = None
        elif disk == FOLDER and mode == "120000" and self.is_engine_copy(path):
            # Where links do not work, the skill itself stands at the link's name.
            disk = None
        if head == index == disk:
            if head is None:
                return NEW
            if head == target:
                return SAME if self.head[path][0] == mode else UPDATE
            mine = self.untouched(path, head)
            if mine:
                return UPDATE
            return UNKNOWN if mine is None else self._theirs(path)

        noted = path in self.written and disk == self.written[path] and index in (head, target, disk)
        engines = head is None or head == target or bool(self.untouched(path, head))
        if noted:      # written by an update that is not committed yet
            return RESUME if engines or disk == target else self._theirs(path)
        if engines:
            allowed = {None, head, target}
            if index in allowed and disk in allowed:
                if head is None and disk is None and index is None:
                    return NEW
                return RESUME
            if head is not None and self._moved_on(path, head, index) and self._moved_on(path, head, disk):
                return RESUME
        elif disk == target and index in (head, target):
            self.notes.append((REPLACED, path))
            return RESUME
        self.notes.append((OPEN, path))
        return self._theirs(path)

    def _moved_on(self, path: str, head: str, blob: Optional[str]) -> bool:
        """Absent, as committed, or a release's text newer than the committed one: what an
        update to a release that has since been followed by another leaves behind."""
        if blob is None or blob == head:
            return True
        return (blob in self.releases.texts(path)
                and self._rank(path, blob) > self._rank(path, head))

    # -- the engine's shapes in the discovery folder ------------------------- #

    def engines_stand_in(self, rel: str) -> bool:
        """Is what stands at a folder's name the engine's link, or the text file a checkout
        without link support writes in its place?"""
        path = self.git.root / rel
        blob = self.worktree.read([rel])[rel]
        if blob in self.releases.texts(rel):
            return True
        if not rel.startswith(DISCOVERY):
            return False
        try:
            said = os.readlink(path) if path.is_symlink() else path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return False
        name = rel[len(DISCOVERY):]
        parts = said.strip().replace("\\", "/").rstrip("/").split("/")
        return "\n" not in said.strip() and len(parts) > 2 and parts[0] == ".." \
            and parts[-2:] == ["skills", name] and "integrations" in parts

    def _copied(self, rel: str) -> Tuple[List[str], List[str]]:
        """The files below a discovery folder that are a copy of a shipped skill, and the rest."""
        source = SKILLS + rel[len(DISCOVERY):]
        sources = [source, *(old for old, new in ownership.MOVED.items() if new == source)]
        files = [f for f in _files_under(self.git.root, rel)
                 if not manifest_lib.is_build_artifact(f)]
        disk = self.worktree.read(files)
        copied, rest = [], []
        for name in files:
            texts: Set[str] = set()
            for twin in (place + name[len(rel):] for place in sources):
                texts |= self.releases.texts(twin)
                texts |= {self.index[twin][1]} if twin in self.index else set()
            (copied if disk[name] in texts else rest).append(name)
        return copied, rest

    def is_engine_copy(self, rel: str) -> bool:
        if not rel.startswith(DISCOVERY):
            return False
        copied, rest = self._copied(rel)
        return bool(copied) and not rest

    # -- what the release no longer ships ------------------------------------ #

    def _gone(self) -> List[str]:
        """Files the engine shipped into the folders it empties itself, still here."""
        found = []
        for path in self.releases.events:
            if not path.startswith(EMPTIED) or path in self.tree:
                continue
            if not self.releases.texts(path):
                continue
            here = self.git.root / path
            if here.is_dir() and not here.is_symlink() and any(
                    other.startswith(path + "/") for other in self.releases.events):
                continue      # a link once, a folder since: its files answer for themselves
            if path in self.index or os.path.lexists(here) and not self.worktree.blocker(path):
                found.append(path)
        return sorted(found)

    def pending(self) -> List[str]:
        """The files whose text landing this release would still change on the disk, or remove.
        One that has landed and waits for its commit is none, nor one the owner removed in a commit."""
        return [p for p in self.engine if self.answers[p] in LANDS and self.disk[p] != self.tree[p][1]
                and not (self.answers[p] == NEW and self.disk[p] is None and self.owned.held(p))] \
            + [p for word, p in self.notes if word == LEAVING and os.path.lexists(self.git.root / p)]

    def _leaves(self, path: str) -> str:
        here = self.git.root / path
        if here.is_dir() and not here.is_symlink():
            return LEAVING if self.is_engine_copy(path) else STAYING
        return STAYING if not_shipped(self.releases, self.worktree, self.index, [path]) else LEAVING

    def lines(self) -> List[str]:
        out = [f"commit\t{self.commit}", f"version\t{self.version}\t{self.release_version}"]
        out += [f"{self.answers[p]}\t{p}" for p in self.engine]
        out += [f"{word}\t{path}" for word, path in sorted(set(self.notes))]
        return out + ["\t".join((HUNK, path, heading, json.dumps(text)))
                      for path in (ENTRY,) for heading, text in self._entry_hunks(path)]

    def _entry_hunks(self, path: str) -> List[Tuple[str, str]]:
        """Where the owner's kept entry file differs from the shipped text nearest to it, so
        that what is listed is the owner's hand and not what releases changed since."""
        if self.answers.get(path) not in (OWNER, UNKNOWN) or path not in self.head:
            return []
        name = self.head[path][1]
        shipped = self.releases.texts(path) - {name}
        if name in self.releases.texts(path) or not shipped:
            return []
        texts = {blob: _text(raw).splitlines()
                 for blob, raw in self.git.blobs({name} | shipped).items()}
        mine = texts.pop(name)
        nearest = max(sorted(texts), key=lambda blob: (
            difflib.SequenceMatcher(None, texts[blob], mine, autojunk=False).ratio(),
            self._rank(path, blob)))
        return hunks(texts[nearest], mine)


def hunks(before: Sequence[str], after: Sequence[str]) -> List[Tuple[str, str]]:
    """(nearest heading above, the lines removed and added) for each place the two differ."""
    above, heading, fence = [], "", ""
    for line in after:
        above.append(heading)
        mark = re.match(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if mark and not fence:
            fence = mark.group(1)
        elif mark and mark.group(1).startswith(fence) and not mark.group(2).strip():
            fence = ""
        elif not fence and re.match(r"#{1,6}\s", line):
            heading = " ".join(line.split())
    above.append(heading)
    match = difflib.SequenceMatcher(None, before, after, autojunk=False)
    return [(above[j1], "\n".join([f"- {line}" for line in before[i1:i2]]
                                  + [f"+ {line}" for line in after[j1:j2]]))
            for how, i1, i2, j1, j2 in match.get_opcodes() if how != "equal"]


def _fetch(git: Git, remote: str, branch: str, dry: bool) -> str:
    """Bring the branch's history and name the commit it stands at."""
    ref = f"refs/heads/{branch}"
    version = git.run("show", f"HEAD:{VERSION_FILE}", check=False)
    own = f"refs/heads/release/{_text(version.stdout).strip()}"
    said = dict(reversed(line.split("\t")) for line in
                git.out("ls-remote", remote, ref, own).splitlines())
    if ref not in said:
        raise LandingError(f"{remote} has no branch '{branch}'")
    commit = said[ref]
    configured = remote in git.out("remote").split()
    if dry:
        args = ["--no-write-fetch-head", "--refmap=", remote, ref]
    elif configured:
        args = [remote] + [f"+{r}:{r.replace('refs/heads/', f'refs/remotes/{remote}/', 1)}"
                           for r in dict.fromkeys((ref, own)) if r in said]
    else:
        args = [remote, ref]
    git.run("-c", "gc.auto=0", "-c", "maintenance.auto=false", "fetch", "--quiet", "--no-tags", *args)
    if git.run("cat-file", "-e", commit + "^{commit}", check=False).returncode != 0:
        raise LandingError(f"{remote}/{branch} moved while it was being fetched; run it again")
    return commit


def _root() -> Path:
    done = subprocess.run(["git", "rev-parse", "--show-toplevel"], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE)
    if done.returncode != 0:
        raise LandingError("run it inside the clone")
    return Path(_text(done.stdout).rstrip("\r\n"))


def cmd_plan(args) -> int:
    root = _root()
    git = Git(root)
    if args.commit:
        commit = git.out("rev-parse", "--verify", args.commit + "^{commit}").strip()
    else:
        commit = _fetch(git, args.remote, args.branch, args.dry_run)
    lines = Plan(root, commit, args.remote).lines()
    print("\n".join(lines))
    return EXIT_OK


# --------------------------------------------------------------------------- #
# which files land
# --------------------------------------------------------------------------- #

class Read(NamedTuple):
    commit: str
    versions: Tuple[str, str]
    words: Dict[str, List[str]]


def _read_plan(path: Path) -> Read:
    commit, versions = "", ("", "")
    words: Dict[str, List[str]] = {}
    for line in path.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
        word, _, rest = line.partition("\t")
        if word == "commit":
            commit = rest
        elif word == "version":
            here, _, there = rest.partition("\t")
            versions = (here, there)
        elif rest:
            words.setdefault(word, []).append(rest)
    if not commit:
        raise LandingError(f"{path} is no output of `landing.py plan`")
    return Read(commit, versions, words)


def cmd_pick(args) -> int:
    plan = _read_plan(Path(args.plan))

    def of(*names: str) -> List[str]:
        return sorted(p for n in names for p in plan.words.get(n, ())
                      if not args.under or p.startswith(args.under))

    collisions, opened = of(COLLISION), of(OPEN)
    if collisions:
        print("STOP: the release brings a file where you keep one of your own:", file=sys.stderr)
        for path in collisions:
            print(f"  collision: {path}", file=sys.stderr)
        print("  Move or rename yours (and commit that), then update again.", file=sys.stderr)
    opened = [p for p in opened if p not in collisions]
    if opened:
        print("STOP: engine files have uncommitted changes, which the update would lose:",
              file=sys.stderr)
        for path in opened:
            print(f"  open: {path}", file=sys.stderr)
        print("  Commit those files alone, or put them back, then update again. When all of them "
              "are under scripts/:\n    git add scripts && git commit\n  "
              "(your notes must not go into that commit).", file=sys.stderr)
    if collisions or opened:
        return EXIT_STOP

    take = set(args.take or ())
    kept = [p for p in of(OWNER, UNKNOWN)]
    strangers = sorted(take - set(kept))
    if strangers:
        raise LandingError("--take names files the plan does not keep: " + ", ".join(strangers))
    take |= {p for taken in take for p in _unit(taken)} & set(kept)
    lands = of(*LANDS, LEAVING) + sorted(take)
    with open(args.to, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        handle.write("".join(f"{p}\n" for p in lands))

    for path in of(*LANDS):
        print(f"  + {path}")
    for path in of(LEAVING):
        print(f"  - {path} (the engine no longer ships it)")
    for path in sorted(take):
        print(f"  + {path} (your version is replaced; it stays in your git history)")
    replaced = of(REPLACED)
    head = Git(_root()).out("rev-parse", "HEAD").strip() if replaced else ""
    for path in replaced:
        print(f"  ! {path}: the release's version replaced the one you committed; yours: "
              f"git show {shlex.quote(f'{head}:{path}')}")
    for path in of(STAYING):
        print(f"  = {path}: the engine no longer ships it, and you changed it. It stays.")
    moved_on = plan.versions[0] != plan.versions[1]
    unknown = set(plan.words.get(UNKNOWN, ()))
    done: Set[str] = set()
    for path in [p for p in kept if p not in take]:
        if path in done:
            continue
        group = [p for p in _unit(path) if p in kept]
        done |= set(group)
        why = ("this clone's shallow history cannot tell whether you changed it"
               if path in unknown else "you changed it")
        if moved_on and set(group) <= set(plan.words.get(SETTLED, ())):
            why += ", and this release brings nothing new to it"
        names = " ".join(shlex.quote(p) for p in group)
        print(f"  = {', '.join(group)}: {why}. It stays, and the release's text differs:")
        print(f"      to see how:       git diff {plan.commit} -- {names}")
        print(f"      to take that one: git checkout {plan.commit} -- {names}")
        for new in dict.fromkeys(new for p in group for old, new in ownership.MOVED.items()
                                 if p == old or p.startswith(old + "/")):
            print(f"      It is no longer the text that runs. That one is {new}: carry your change "
                  "over to it.")
        _print_hunks(group, plan.words.get(HUNK, ()))
    if unknown - take:
        print("    (or let the update tell: git fetch --unshallow, then update again)")
    return EXIT_OK


def _print_hunks(group: Sequence[str], rows: Iterable[str]) -> None:
    """What differs in a kept entry file."""
    mine = [row.split("\t", 2) for row in rows if row.split("\t", 1)[0] in group]
    if mine:
        print("    what differs from the engine's text; rules of your own belong in "
              "AGENTS.local.md, which every session reads and no update replaces:")
    for path, heading, said in mine:
        print(f"      {path}, under «{heading.lstrip('# ') or 'the top of the file'}»:")
        for line in json.loads(said).split("\n"):
            print(f"        {line}")


# --------------------------------------------------------------------------- #
# landing
# --------------------------------------------------------------------------- #

def _remove(root: Path, rel: str) -> None:
    path = root / rel
    if path.is_symlink() or path.exists():
        try:
            path.unlink()
        except PermissionError:
            os.chmod(path, stat.S_IWRITE)      # Windows: a read-only file is not deleted
            path.unlink()


def _untrack(git: Git, paths: Sequence[str]) -> None:
    if paths:
        git.run("update-index", "--force-remove", "-z", "--stdin",
                stdin="".join(f"{p}\0" for p in paths).encode("utf-8", "surrogateescape"))


def cmd_land(args) -> int:
    root = _root()
    git = Git(root)
    commit = git.out("rev-parse", "--verify", args.commit + "^{commit}").strip()
    text = Path(args.paths_file).read_text(encoding="utf-8", errors="surrogateescape")
    wanted = list(dict.fromkeys(line.rstrip("\r") for line in text.split("\n") if line.strip()))
    if not wanted:
        return EXIT_OK
    plan = Plan(root, commit)
    words = {path: word for word, path in plan.notes}
    strangers = [p for p in wanted if p not in plan.answers and p in plan.tree]
    if strangers:
        raise LandingError("not the engine's to write: " + ", ".join(strangers))
    absent = [p for p in wanted if p not in plan.tree and p not in words
              and (p in plan.index or os.path.lexists(root / p))]
    if absent:
        raise LandingError(f"{commit} does not hold: " + ", ".join(absent))

    unsafe = [p for p in wanted if plan.answers.get(p) == COLLISION or (OPEN, p) in plan.notes]
    if unsafe:
        raise LandingError("yours, and not committed: " + ", ".join(unsafe)
                           + ". Nothing was written; commit or move them, then update again")

    # The folders the engine empties itself; `scripts/` alone leaves the others as they are.
    whole = any(not p.startswith(SCRIPTS) for p in wanted)
    goes = [p for p, word in words.items()
            if word == LEAVING and (p in wanted or whole and p.startswith(EMPTIED[1:]))]
    lands = [p for p in wanted if p in plan.tree]
    blockers = {above for above in map(plan.worktree.blocker, lands) if above}
    cleared = [f for p in [*goes, *lands] for f in _cleared(plan, p)]
    notes = Notes(git)
    notes.expect({**{p: None for p in [*cleared, *blockers]},
                  **{p: plan.tree[p][1] for p in lands if plan.answers[p] != SAME}})

    for name in cleared:
        _remove(root, name)
        _prune(root, name, next((f for f in EMPTIED if name.startswith(f)), SCRIPTS))
    for path in goes:
        print(f"- {path}", flush=True)
    _untrack(git, [p for p in goes if p in plan.index])

    for above in blockers:
        _remove(root, above)
    _untrack(git, [above for above in blockers if above in plan.index])
    lands = [p for p in lands
             if plan.index.get(p) != plan.tree[p] or plan.disk[p] != plan.tree[p][1]]
    # The version last: until every other file stands, the clone is not that release.
    lands.sort(key=lambda p: p == VERSION_FILE)
    for batch in _batches(lands):
        git.run("--literal-pathspecs", "checkout", "--quiet", commit, "--", *batch)
        for path in batch:
            print(f"+ {path}", flush=True)
    return EXIT_OK


def _cleared(plan: Plan, path: str) -> List[str]:
    """The files that go when `path` does, or before the release's text can stand there."""
    here = plan.git.root / path
    if here.is_dir() and not here.is_symlink():
        return plan._copied(path)[0]
    return [path] if path not in plan.tree and not plan.worktree.blocker(path) else []


# --------------------------------------------------------------------------- #
# what the update wrote
# --------------------------------------------------------------------------- #

# path → what the index holds, and what the file system says of the file without reading it.
State = Dict[str, List[Optional[str]]]


class Note(NamedTuple):
    """What the update left at a path, and whether all of it is the update's."""
    index: Optional[str]
    disk: Optional[str]
    ours: bool


class Explained:
    """Which files hold what the update itself makes at their path, computed again from the
    release and the last commit. A note the owner saves while a step runs is none of these."""

    def __init__(self, git: Git, commit: Optional[str], said: Set[Tuple[str, Optional[str]]]):
        self.git, self.commit, self.said = git, commit, said
        self.tree = {p: blob for p, (_, blob) in _tree(git, commit).items()} if commit else {}
        self.head = {p: blob for p, (_, blob) in _tree(git, "HEAD").items()}
        self.map = _rename_map(git.root)
        self._former: Optional[Dict[str, List[str]]] = None

    def _sources(self, path: str) -> List[str]:
        """The committed files whose text may stand here: this one, or one the map renames so."""
        if path in self.head or not self.map:
            return [path] if path in self.head else []
        if self._former is None:
            self._former = {}
            for old in self.head:
                self._former.setdefault(self._moved(old), []).append(old)
        return self._former.get(path, [])

    def made_from(self, path: str) -> bool:
        """Is there a committed file whose text may stand here?"""
        return bool(self._sources(path))

    def _moved(self, path: str) -> str:
        return self.map.rebrand_path(path, code=_is_code(self.map, path))

    def paths(self, held: Dict[str, Tuple[Optional[str], Optional[str]]]) -> Set[str]:
        """Those of the paths (→ index, disk) that hold nothing but the update's work."""
        found, rest = set(), {}
        for path, (index, disk) in held.items():
            known = self._copied(path) | {text for name, text in self.said if name == path and text}
            left = {blob for blob in (index, disk) if blob} - known
            if disk is None and (path, None) not in self.said and not self._renamed_away(path):
                continue
            if disk is not None and path in LEDGERS or not left:
                found.add(path)
            else:
                rest[path] = left
        sources = {path: self._sources(path) for path in rest}
        texts = self.git.blobs(self.head[p] for named in sources.values() for p in named)
        for path, left in rest.items():
            made = [text for p in sources[path]
                    for text in self._made(p, path, texts[self.head[p]])]
            if all(any(_is_named(blob, text) for text in made) for blob in left):
                found.add(path)
        return found

    def _copied(self, path: str) -> Set[str]:
        """The release's text, the committed one, and those of the file this one is a copy of."""
        sources = [path]
        if path.startswith(DISCOVERY):      # `ensure-skills.sh --repair`, which the installer runs
            sources += [folder + path[len(DISCOVERY):] for folder in (SKILLS, FORMER_SKILLS)]
        if path.startswith(HELP):
            sources += [folder + path[len(HELP):] for folder in HELP_SOURCES]
        elif path == VAULT + "minder-memory.md":
            sources.append(VAULT_SEED + "minder-memory.template.md")
        elif path.startswith(VAULT + ".obsidian/"):
            name = path[len(VAULT + ".obsidian/"):]
            sources.append(VAULT_SEED + "vault-config/" + (
                "graph.json" if name == "graph-defaults.json" else name))
        return {files[p] for p in sources for files in (self.tree, self.head) if p in files}

    def _renamed_away(self, path: str) -> bool:
        return bool(self.map) and path in self.head and self._moved(path) != path \
            and os.path.lexists(self.git.root / self._moved(path))

    def _made(self, source: str, path: str, text: bytes) -> List[bytes]:
        """What the programs that rewrite the owner's files make of a committed text."""
        found = [text]
        if self.map:
            try:
                found.append(self.map.rebrand_text(
                    text.decode("utf-8"), code=_is_code(self.map, source)).encode("utf-8"))
            except UnicodeDecodeError:
                return found
        return found + [new for new in (self._sections(path, one) for one in found) if new]

    def _sections(self, path: str, text: bytes) -> Optional[bytes]:
        """The file with the release's own sections in it, where it is such a registry."""
        from lib import spec_sections as spec  # noqa: PLC0415
        try:
            pair = spec.find_pairs(self.git.root, template_ref=self.commit, names=[path])[0]
            return spec.reconcile(text, pair.template_text, label=path, history=spec.load_history(
                self.git.root, pair.template_rel)).data
        except (spec.CannotRun, spec.SpecSectionError):
            return None


def _is_named(blob: str, text: bytes) -> bool:
    """Is this what git calls the text?"""
    return _blob_name(text, len(blob)) == blob


def _blob_name(text: bytes, length: int) -> str:
    kind = "sha1" if length == 40 else "sha256"
    return hashlib.new(kind, b"blob %d\0" % len(text) + text).hexdigest()


def _in_git(git: Git, name: str) -> Path:
    path = Path(git.out("rev-parse", "--git-path", name).strip())
    return path if path.is_absolute() else git.root / path


def recording(root: Path) -> Dict[str, str]:
    """The environment for the programs of an update, with the journal they write to in place. A
    step has opened it already; what older programs run without one is kept for `begin`."""
    if not os.environ.get(UPDATING):
        try:
            _in_git(Git(root), JOURNAL).touch()
        except (LandingError, OSError):
            return dict(os.environ)      # no repository: nothing is committed here
    return {**os.environ, UPDATING: "1"}


def _open_journal(git: Git) -> Optional[Path]:
    """The journal, for a program that an update runs; None for any other."""
    if not os.environ.get(UPDATING):
        return None
    try:
        journal = _in_git(git, JOURNAL)
    except LandingError:
        return None
    return journal if journal.is_file() else None


def _named(journal: Path) -> Set[Tuple[str, Optional[str]]]:
    """The rows of a journal; a line cut short by a kill says nothing."""
    found = set()
    for line in journal.read_text(encoding="utf-8").splitlines() if journal.is_file() else ():
        try:
            path, blob = json.loads(line)
        except ValueError:
            continue
        found.add((path, blob))
    return found


def _name(journal: Path, rows: Iterable[Tuple[str, Optional[str]]]) -> None:
    with journal.open("a", encoding="utf-8", newline="\n") as handle:
        handle.writelines(json.dumps(row) + "\n" for row in rows)


def wrote(root: Path, paths: Iterable[str]) -> None:
    """For a program that an update runs: these files, as they stand now, are its work. In any
    other run nothing is kept. A program that changes a file of the owner's uses `Work`."""
    git, paths = Git(root), list(paths)
    journal = _open_journal(git)
    if paths and journal:
        _name(journal, _read(git, paths).items())


class Work:
    """For a program that an update runs over the owner's files. It names each change just before
    making it, with the text it read: only what was made of a committed text, or of the update's
    own, is the update's. A file that held an open edit, or got one while the program ran, is so
    left to the owner, and a run that is killed has named what it wrote. In any other run this
    does nothing."""

    def __init__(self, root: Path):
        git = Git(root)
        self.journal = _open_journal(git)
        self.own: Dict[str, Set[Optional[str]]] = {}
        if self.journal:
            notes = _in_git(git, NOTES)
            noted = json.loads(notes.read_text(encoding="utf-8")) if notes.is_file() else {}
            for path, blob in [
                    *((p, blob) for p, (_, blob) in _tree(git, "HEAD").items()),
                    *((p, Note(*n).disk) for p, n in noted.get("files", {}).items() if Note(*n).ours),
                    *_named(self.journal)]:
                self.own.setdefault(path, set()).add(blob)
            self.kind = next((len(b) for texts in self.own.values() for b in texts if b), 40)

    def writes(self, path: str, before: Optional[bytes], after: Optional[bytes],
               source: Optional[str] = None) -> None:
        """`after` is about to stand at `path`; None removes the file. `before` is the text the
        program read there, None where no file was; `source` names the file it read instead. The
        text of a link is where it leads."""
        if not self.journal:
            return
        known = self.own.get(source or path, set())
        if not known <= {None} if before is None else not (self._blobs(before) & known):
            return
        rows = [(path, blob) for text in (before, after) if text is not None
                for blob in self._blobs(text)]
        if after is None:
            rows = [(path, None)]
        self.own.setdefault(path, set()).update(blob for _, blob in rows)
        _name(self.journal, rows)

    def moves(self, old: str, new: str, before: bytes, after: Optional[bytes] = None) -> None:
        """The file `old` is about to become `new`, with the text `after` when it changes."""
        self.writes(new, before, before if after is None else after, source=old)
        self.writes(old, before, None)

    def puts(self, blobs: Dict[str, str]) -> None:
        """These texts of the clone's own history are about to stand at their paths again. The
        caller has seen that no open edit of the owner's is there."""
        if self.journal:
            _name(self.journal, blobs.items())

    def _blobs(self, text: bytes) -> Set[str]:
        """What git may call the text: a checkout with Windows line ends holds the committed one."""
        return {_blob_name(t, self.kind) for t in (text, text.replace(b"\r\n", b"\n"))}


class Notes:
    """The running update: the commit it lands and the files it wrote, kept in the git folder
    until its own commit."""

    def __init__(self, git: Git):
        self.git = git
        self.path, self.journal = _in_git(git, NOTES), _in_git(git, JOURNAL)
        raw = json.loads(self.path.read_text(encoding="utf-8")) if self.path.is_file() else {}
        self.commit: Optional[str] = raw.get("commit")
        head = {p: blob for p, (_, blob) in _tree(git, "HEAD").items()} if raw else {}
        # A text that HEAD holds is committed, by whomever: nothing left to remember.
        self.files = {p: Note(*n) for p, n in raw.get("files", {}).items() if head.get(p) != n[1]}
        if raw.get("step"):      # a step that was killed before it could be noted
            self._note(*raw["step"])

    def expect(self, texts: Dict[str, Optional[str]]) -> None:
        """Note a landing before its first write; what it replaces is known to be nobody's."""
        self.files.update({p: Note(blob, blob, True) for p, blob in texts.items()})
        self._save()

    def step(self, command: Sequence[str]) -> int:
        try:
            before = _state(self.git)
            held = [p for p in before if p in self.files and self.files[p].ours]
            disk = _read(self.git, held)
            own = [p for p in held if disk[p] == self.files[p].disk]
            self._save([before, own])
            self.journal.write_bytes(b"")
        except (LandingError, OSError) as exc:
            raise NotingError(f"{exc}. The step was not run") from exc
        said = "was interrupted"
        try:
            code = subprocess.run([shutil.which(command[0]) or command[0], *command[1:]],
                                  env={**os.environ, UPDATING: "1"}).returncode
            said = f"ended with {code}"
            return code
        finally:
            try:
                self._note(before, own)
                self._save()
            except (LandingError, OSError) as exc:
                raise NotingError(f"{exc}. The step itself {said}; run the update again") from exc

    def _note(self, before: State, own: Sequence[str]) -> None:
        """Take in what moved since `before`; `own` are the files that held the update's text.
        A text the update does not account for leaves the note of its last own one as it is."""
        now = _state(self.git)
        for path in set(before) - set(now):
            self.files.pop(path, None)
        moved = [p for p in now if before.get(p) != now[p]]
        if not moved:
            return
        disk = _read(self.git, moved)
        clean = {p: (now[p][0], disk[p]) for p in moved
                 if (p not in before or p in own or p in LEDGERS) and disk[p] != UNREADABLE}
        ours = Explained(self.git, self.commit, _named(self.journal)).paths(clean) if clean else set()
        for path in moved:
            if path in ours or path not in self.files or not self.files[path].ours:
                self.files[path] = Note(now[path][0], disk[path], path in ours)

    def adopt(self, commit: str) -> None:
        """Take in the committed files that an older program changed for this release without a
        note: what the update makes of them, and what a migration named."""
        now = {p: s for p, s in _state(self.git).items() if p not in self.files}
        explained = Explained(self.git, commit, _named(self.journal))
        disk, head = _read(self.git, list(now)), explained.head
        held = {p: (now[p][0], disk[p]) for p in now if disk[p] not in (UNREADABLE, head.get(p, ""))
                and (explained.made_from(p) or any(p == name for name, _ in explained.said))}
        self.files.update({p: Note(*held[p], True) for p in explained.paths(held)})

    def _save(self, step: Optional[list] = None) -> None:
        fresh = self.path.with_name(self.path.name + ".new")
        fresh.write_text(json.dumps({"commit": self.commit, "files": self.files, "step": step}),
                         encoding="utf-8")
        os.replace(fresh, self.path)
        if step is None and self.journal.exists():
            self.journal.unlink()

    def split(self) -> Tuple[List[str], List[str]]:
        """The files to commit, and those the owner has a hand in. An untracked help page of the
        engine's is neither: this machine's own copy, which stays out for the reason `_unnoted`
        gives, and which nobody has to look at."""
        now, head = _state(self.git), _tree(self.git, "HEAD")
        there = sorted(set(self.files) & set(now))
        disk = _read(self.git, there)
        ours, shared = [], []
        for path in there:
            note, index = self.files[path], now[path][0]
            known = (note.index, note.disk, head[path][1] if path in head else None)
            (ours if note.ours and disk[path] == note.disk and index in known else shared).append(path)
        pages = [p for p in shared if p.startswith(HELP) and p not in head and now[p][0] is None]
        if pages and self.commit:
            tree = _tree(self.git, self.commit)
            shared = [p for p in shared if p not in pages or disk[p] not in
                      {tree[f + p[len(HELP):]][1] for f in HELP_SOURCES if f + p[len(HELP):] in tree}]
        return ours, shared


def installed_here(git: Git) -> Optional[str]:
    """`installed`, asked of the remote and branch this clone is updated from."""
    remote, branch = ownership.sync_remote_and_branch(git.root)
    return installed(git, Releases(git, f"refs/remotes/{remote or 'upstream'}/{branch}"))


def installed(git: Git, releases: Releases) -> Optional[str]:
    """The commit of the release that stands here: the one the running update pinned, else the
    last on the mainline that carries this clone's version. None when neither can be read."""
    path = git.root / VERSION_FILE
    version = path.read_text(encoding="utf-8", errors="replace").strip() if path.is_file() else ""
    pinned = Notes(git).commit
    # A pin the clone does not stand at is an update that stopped before it had landed.
    if pinned:
        there = git.run("show", f"{pinned}:{VERSION_FILE}", check=False)
        if there.returncode == 0 and _text(there.stdout).strip() == version:
            return pinned
    span = releases.span(version) if version else None
    return releases.order[span[1]] if span else None


def _state(git: Git) -> State:
    """Every path that differs from HEAD or is untracked. No file is read: an owner's file may
    be one git cannot open, or too many to read before and after each step."""
    head, index = _tree(git, "HEAD"), _index(git)
    paths = {p for p in set(head) | set(index) if head.get(p) != index.get(p)}
    paths |= {p for p in git.out("ls-files", "-z", "--modified", "--deleted", "--others",
                                 "--exclude-standard").split("\0") if p}
    own = hidden(git, [p for p in head if p not in index])
    return {p: [index[p][1] if p in index else None, None if p in own else _stamp(git.root / p)]
            for p in sorted(paths) if not manifest_lib.is_build_artifact(p)}


def _read(git: Git, paths: Sequence[str]) -> Dict[str, Optional[str]]:
    """`Worktree.read`, with this machine's own files not there."""
    return {**Worktree(git).read(paths), **{p: None for p in hidden(git, paths)}}


def _stamp(path: Path) -> Optional[str]:
    try:
        there = os.lstat(path)
    except OSError:
        return None
    return f"{there.st_mode} {there.st_size} {there.st_mtime_ns}"


def _taken(git: Git, commit: str) -> Tuple[List[str], List[str]]:
    """Committed files that an older updater removed on its way here: (the owner's, which its
    `--self-heal` took from `scripts/` with everything the release does not hold; the engine's,
    those and the ones the release retires)."""
    head, index, tree = _tree(git, "HEAD"), _index(git), _tree(git, commit)
    retired = _sections(git, commit, tree)["retired"]
    healed = any(p.startswith(SCRIPTS) and index.get(p) == tree[p] != head.get(p) for p in tree)
    own = hidden(git, [p for p in head if p not in tree and retires(retired, p)])
    gone = [p for p in head if p not in tree and (p in own or not os.path.lexists(git.root / p))
            and (healed and p.startswith(SCRIPTS) and p not in index
                 or retires(retired, p))]
    if not gone:
        return [], []
    releases, worktree = Releases(git, commit), Worktree(git)
    engines = [p for p in gone if was_shipped(releases, worktree, p, head[p][1])]
    return [p for p in gone if healed and p not in engines and p.startswith(SCRIPTS)
            and p not in index and p not in own], engines


def _unnoted(notes: Notes, commit: str) -> Dict[str, Optional[str]]:
    """What an update that stopped, or an older text, wrote without a note and left uncommitted:
    the ledgers, and the committed help pages that hold a text the engine shipped. An untracked
    page stays out: once committed, it would stop the pull of another machine that has its own."""
    git, head = notes.git, _tree(notes.git, "HEAD")
    open_ = [p for p in _state(git) if p not in notes.files]
    found = Worktree(git).read([p for p in open_ if p in LEDGERS])
    pages = Worktree(git).read([p for p in open_ if p.startswith(HELP) and p in head])
    if pages:
        releases = Releases(git, commit)
        found.update({p: blob for p, blob in pages.items() if any(
            blob in releases.texts(folder + p[len(HELP):]) for folder in HELP_SOURCES)})
    return found


def holds_ledger(root: Path) -> bool:
    """Does the record of the running update hold the ledger, so that its lines are its own?"""
    return any(path in Notes(Git(root)).files for path in LEDGERS)


def _thrown_away(git: Git) -> bool:
    """Did the owner undo an update that was not committed? The committed engine stands here
    again, and the ledger tells of migrations for another one."""
    entry = _tree(git, "HEAD").get(VERSION_FILE)
    return entry is not None and Worktree(git).read([VERSION_FILE])[VERSION_FILE] == entry[1] \
        and bool(undone(git.root))


def cmd_begin(args) -> int:
    git = Git(_root())
    notes = Notes(git)
    gone = _thrown_away(git)
    if gone:
        for path in LEDGERS:
            notes.files.pop(path, None)
    waiting = sum(note.ours for note in notes.files.values())
    remote, branch = ownership.sync_remote_and_branch(git.root)
    commit = args.commit or f"refs/remotes/{remote}/{branch}"
    found = git.run("rev-parse", "--verify", "--quiet", commit + "^{commit}", check=False)
    notes.commit = _text(found.stdout).strip() or None
    if notes.commit and not gone:
        notes.adopt(notes.commit)
    theirs, engines = _taken(git, notes.commit) if notes.commit else ([], [])
    for batch in _batches(theirs):
        git.run("--literal-pathspecs", "checkout", "--quiet", "HEAD", "--", *batch)
    notes.expect({**{p: None for p in engines},
                  **({p: blob for p, blob in _unnoted(notes, notes.commit).items()
                      if not (gone and p in LEDGERS)} if notes.commit else {})})
    for path in theirs:
        print(f"  given back: {path} — a file of yours that the older updater had removed",
              file=sys.stderr)
    if waiting:
        print(f"note: an earlier update was not committed; its {waiting} file(s) join this one",
              file=sys.stderr)
    return EXIT_OK


def cmd_step(args) -> int:
    command = args.argv[1:] if args.argv[:1] == ["--"] else args.argv
    if not command:
        raise LandingError("step needs a command")
    return Notes(Git(_root())).step(command)


def cmd_wrote(args) -> int:
    root = _root()

    def inside(path: str) -> str:
        there = os.path.join(os.path.realpath(os.path.dirname(path) or "."), os.path.basename(path))
        return Path(os.path.relpath(there, os.path.realpath(root))).as_posix()

    paths = [inside(p) for p in args.paths]
    if not (args.was or args.moved_from):
        wrote(root, paths)
        return EXIT_OK
    if len(paths) != 1:
        raise LandingError("--from and --was speak of one file")
    text, work = (root / paths[0]).read_bytes(), Work(root)
    before = Path(args.was).read_bytes() if args.was else text
    if args.moved_from:
        work.moves(inside(args.moved_from), paths[0], before, text)
    else:
        work.writes(paths[0], before, text)
    return EXIT_OK


def _name_shared(shared: Sequence[str]) -> None:
    for path in shared:
        print(f"  left to you: {path} — it changed while the update ran, and not by the update "
              "alone as far as it can tell; look at it and commit it yourself", file=sys.stderr)


def cmd_changed(_args) -> int:
    ours, shared = Notes(Git(_root())).split()
    for path in ours:
        print(path)
    _name_shared(shared)
    return EXIT_OK


def cmd_commit(args) -> int:
    git = Git(_root())
    notes = Notes(git)
    paths, shared = notes.split()
    if paths:
        _commit(git, paths, args.message)
    else:
        print("nothing to commit")
    # Landed and then edited: what is staged is the release's text, not the owner's.
    index = _index(git)
    staged = [p for p in shared if p in index and index[p][1] == notes.files[p].disk]
    if staged:
        git.run("reset", "--quiet", "--pathspec-from-file=-", "--pathspec-file-nul",
                stdin="".join(f"{p}\0" for p in staged).encode("utf-8", "surrogateescape"))
    _name_shared(shared)
    for path in (notes.path, notes.journal):
        if path.is_file():
            path.unlink()
    return EXIT_OK


def _commit(git: Git, paths: List[str], message: str) -> None:
    head = _tree(git, "HEAD")
    own = hidden(git, paths)
    listed = "".join(f"{p}\0" for p in paths if p not in own).encode("utf-8", "surrogateescape")
    stage = ("update-index", "--add", "--remove", "-z", "--stdin")
    git.run(*stage, stdin=listed)
    # A path that is gone and was never committed is nothing git can be asked to commit.
    paths = [p for p in paths if p in head or p not in own and os.path.lexists(git.root / p)]
    call, env = ["git", "-C", str(git.root), "--literal-pathspecs", "commit", "--quiet",
                 "--message", message], dict(os.environ)
    if own & set(head):
        # Asked for such a path by name, git would commit the file that stands there. The same
        # commit is made of an index that holds the last one and what the update wrote.
        if any(git.run("rev-parse", "--verify", "--quiet", ref, check=False).returncode == 0
               for ref in ("MERGE_HEAD", "CHERRY_PICK_HEAD")):
            raise LandingError("a merge or cherry-pick is open here; finish it, then run it again")
        place = _in_git(git, "minder-update-index")
        env["GIT_INDEX_FILE"] = str(place)
        try:
            git.run("read-tree", "HEAD", env=env)
            git.run(*stage, stdin=listed, env=env)
            git.run("update-index", "--force-remove", "-z", "--stdin", env=env,
                    stdin="".join(f"{p}\0" for p in own).encode("utf-8", "surrogateescape"))
            done = subprocess.run(call, stdin=subprocess.DEVNULL, env=env)
        finally:
            if place.exists():
                place.unlink()
    else:
        done = subprocess.run([*call, "--pathspec-from-file=-", "--pathspec-file-nul"], env=env,
                              input="".join(f"{p}\0" for p in paths).encode("utf-8", "surrogateescape"))
    if done.returncode != 0:
        raise LandingError("git commit failed; what it said is above")
    print(f"committed {len(paths)} file(s): {git.out('rev-parse', '--short', 'HEAD').strip()}")


# --------------------------------------------------------------------------- #

def main(argv: Optional[Sequence[str]] = None) -> int:
    configure_std_streams()
    sys.stdout.reconfigure(errors="surrogateescape")
    parser = argparse.ArgumentParser(prog="landing.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    plan = sub.add_parser("plan")
    plan.add_argument("--remote", default="upstream")
    plan.add_argument("--branch", default="main")
    plan.add_argument("--commit")
    plan.add_argument("--dry-run", action="store_true",
                      help="move no ref and write no FETCH_HEAD")
    plan.set_defaults(run=cmd_plan)
    pick = sub.add_parser("pick")
    pick.add_argument("--plan", required=True)
    pick.add_argument("--to", required=True)
    pick.add_argument("--under", default="")
    pick.add_argument("--take", action="append")
    pick.set_defaults(run=cmd_pick)
    land = sub.add_parser("land")
    land.add_argument("--commit", required=True)
    land.add_argument("--paths-file", required=True)
    land.set_defaults(run=cmd_land)
    step = sub.add_parser("step")
    step.add_argument("argv", nargs=argparse.REMAINDER, metavar="-- CMD")
    step.set_defaults(run=cmd_step)
    said = sub.add_parser("wrote")
    said.add_argument("--from", dest="moved_from", metavar="OLD")
    said.add_argument("--was", metavar="FILE")
    said.add_argument("paths", nargs="+", metavar="PATH")
    said.set_defaults(run=cmd_wrote)
    begin = sub.add_parser("begin")
    begin.add_argument("--commit", help="the release; the fetched branch when not given")
    begin.set_defaults(run=cmd_begin)
    sub.add_parser("changed").set_defaults(run=cmd_changed)
    commit = sub.add_parser("commit")
    commit.add_argument("--message", required=True)
    commit.set_defaults(run=cmd_commit)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except LandingError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_NOTING if isinstance(exc, NotingError) else EXIT_FAILED
    except OSError as exc:
        print(f"error: {exc}. Nothing after that was written; run it again.", file=sys.stderr)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
