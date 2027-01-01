"""One runtime's home and one clone: what should stand there, what does, and the way between.

Nothing is rolled back. Every run looks at the disk, lists the steps that are missing and does
them, so whatever stopped a run, the same command finishes it. The whole plan is computed, and
refused if it must be, before the first write.

This is what every home has in common: a block in the user's instruction file, entries that are
links or copies, a record, backups. What a runtime is given is `claude_code.py` and `codex.py`.
"""

import hashlib
import os
import shlex
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, NamedTuple, Optional, Set, Tuple

from lib import landing, manifest, ownership

from . import block, files, record
from .core import git_folder

INTEGRATION = "integrations/claude-code"
SKILLS = manifest.SKILLS_SOURCE_REL
PLACEHOLDER = b"{{MINDER_MEMORY_BASE}}"      # an older installer put the base in its place
BACKUP = ".minder-memory-backup-"
LOCK = ".minder-memory-install.lock"
# What stood in the instruction file is kept under its name and one of these.
INSTALLED, REFRESHED, TAKEN_OUT = ".before-install", ".before-refresh", ".before-uninstall"
WORKING = ("ok", "older", "waiting")     # the rows of `check` that need no repair
INSTALL = f"bash {INTEGRATION}/install.sh"
UNINSTALL = f"{INTEGRATION}/uninstall.sh"
WAITS = f"waits for the commit that brings it; after the commit run {INSTALL} again"
OLDER = f"works, by the older name of its folder; {INSTALL} refreshes the link"

Say = Callable[[str], None]
Step = Tuple[str, Callable[[], None]]


class Refused(Exception):
    """Nothing was written; each argument is one reason with what to do about it."""


class Skipped(Exception):
    """This machine, or this clone, is not ours to wire."""


class Failed(Exception):
    """A step failed; what was done stays, and the same command goes on from there."""


class Entry(NamedTuple):
    rel: str            # its place under the home
    source: Path        # what the link points at

    def content(self) -> files.Content:
        return files.read(self.source)


class Options(NamedTuple):
    take_over: bool = False
    force_clone: bool = False
    if_present: bool = False
    without: Tuple[str, ...] = ()       # the runtimes the owner wants left out
    wanted: Tuple[str, ...] = ()        # the ones the owner wants connected
    yes: bool = False                   # the owner's own `--yes` for an update


def same(one: os.PathLike, other: os.PathLike) -> bool:
    """One place under two spellings (letter case, a composed or decomposed й) is one place."""
    try:
        return os.path.samefile(one, other)
    except OSError:     # one of them is not there: only the names are left to compare
        return os.path.normcase(os.path.realpath(one)) == os.path.normcase(os.path.realpath(other))


def as_text(data: bytes) -> str:
    return data.decode("utf-8", "surrogateescape")


def as_bytes(text: str) -> bytes:
    return text.encode("utf-8", "surrogateescape")


def git_tracks(folder: Path, pathspec: str, env: Mapping[str, str]) -> Optional[bool]:
    """Is it in the index of the repository around `folder`? None when git does not answer."""
    env = {k: v for k, v in env.items() if k not in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
    try:
        asked = subprocess.run(["git", "-C", str(folder), "ls-files", "--", pathspec],
                               capture_output=True, env=env)
    except OSError:
        return None
    return bool(asked.stdout.strip()) if asked.returncode == 0 else None


class Machine:

    ID = ""             # its row in `RUNTIMES`
    LABEL = ""          # what a person calls it
    FILE = ""           # its instruction file, under the home
    FOLDERS: Tuple[str, ...] = ()       # what the entries stand in
    OLD_FOLDERS: Tuple[str, ...] = ()   # what those of an older installer stood in
    OUR_NAMES: Tuple[str, ...] = ()     # of those, the ones named for us: they go with our last entry
    MARKS: Tuple[str, ...] = ()         # what the target of a link of ours holds, after the clone
    STALE_BLOCK = "the managed block"   # what `check` says of a block that is not as it should be

    def __init__(self, clone: Path, env: Mapping[str, str], say: Say, home: Path):
        self.clone, self.env, self.say, self.home = clone, env, say, home
        self.file = home / self.FILE
        self.beside: Optional["Machine"] = None     # the other runtime's home on this machine
        self.record = self._recorded()
        self.record_unreadable = self.record is None and os.path.lexists(home / record.REL)
        self.words: Dict[str, List[str]] = {word: (self.record or {}).get(word, [])
                                            for word in (record.LEFT_OUT, record.LET_IN)}
        state = (self.record or {}).get("state")
        self.declined = state == record.DECLINED
        self.agreed = state == record.AGREED or bool((self.record or {}).get(record.AGREED))
        self.is_leaving = bool((self.record or {}).get(record.LEAVING))     # a no, not carried out to the end
        if state in (record.DECLINED, record.AGREED):
            self.record = None      # it says that nothing of ours is here
        self._texts: Optional[Set[Tuple[str, Optional[str]]]] = None
        # One folder has several spellings (/var and /private/var, a linked parent), and the base's
        # path is written into the block: the spelling this home is wired with stays the one in use.
        wired = self.owner()
        if wired is not None and same(wired, clone):
            self.clone = wired

    # -- what this clone gives ---------------------------------------------- #

    def base(self) -> str:
        return (self.clone / "zettelkasten").as_posix()

    def block(self) -> str:
        raise NotImplementedError

    def wiring(self) -> List[Entry]:
        """Everything this clone gives a home."""
        raise NotImplementedError

    def entries(self) -> List[Entry]:
        """What this run puts there: the wiring without what an older entry still stands for."""
        held = self._held()
        return [entry for entry in self.wiring() if entry.rel not in held]

    def waiting(self) -> List[Tuple[str, str]]:
        """(entry, why) of what a later run of this installer still has to do here."""
        return []

    def notes(self) -> List[str]:
        """What the owner should know and no run of the installer changes."""
        return []

    def notes_when_refused(self) -> List[str]:
        """What a home that no run may write to goes on giving its sessions."""
        return []

    def _held(self) -> List[str]:
        """The entries of an older installer that stay for now."""
        return []

    def _ever_given(self) -> List[Entry]:
        """The wiring, and what older installers of this clone put there."""
        return self.wiring()

    def _works_by_older_name(self, entry: Entry) -> bool:
        return False

    # -- does this run concern it ------------------------------------------- #

    def is_there(self) -> bool:
        """Is the runtime on this machine, as far as its home tells?"""
        return self.home.is_dir()

    def standing(self, options: Options) -> Tuple[str, str]:
        """(state, why) where this run has nothing to write, and that is no fault: `absent`,
        `declined`, `unanswered`, `waiting`. Two empty words where it goes on; `Skipped` where it is not ours."""
        if not self.is_there():
            return "absent", f"no {self.home} here: {self.LABEL} is not wired, and no folder is made for it"
        self._guard_home(options)
        return "", ""

    def is_left_out(self, options: Options) -> bool:
        """The word kept beside counts for as long as this home holds no record of its own."""
        said = self.declined or self.is_leaving or self.record is None and not self.agreed and self.beside is not None \
            and self.beside.keeps(record.LEFT_OUT, self.home)
        return self.ID in options.without or said and self.ID not in options.wanted

    def keeps(self, word: str, home: Path) -> bool:
        """Does this home keep that word of the owner's about that other one?"""
        return any(same(kept, home) for kept in self.words[word])

    def keep(self, word: Optional[str], home: Path) -> bool:
        """Keep that word and no other, or none; False when nothing changes. A home that is not
        there yet cannot hold it, and none is made for it."""
        if self.record is None or all(self.keeps(each, home) == (each == word) for each in self.words):
            return False
        for each, homes in self.words.items():
            self.words[each] = [kept for kept in homes if not same(kept, home)] \
                + ([str(home)] if each == word else [])
        rest = {key: value for key, value in self.record.items() if key not in self.words}
        self._save(dict(rest, **self._kept_words()))
        return True

    def _kept_words(self) -> Dict[str, List[str]]:
        return {word: homes for word, homes in self.words.items() if homes}

    def word(self) -> Optional[Dict[str, Any]]:
        """The record that an uninstall leaves: what the owner wants left out outlives our part."""
        out = self.words[record.LEFT_OUT]
        if not self.declined and not self.is_leaving and not out:
            return None
        return dict(record.empty(self.clone), state=record.DECLINED,
                    **({record.LEFT_OUT: out} if out else {}))

    # -- whose is it -------------------------------------------------------- #

    def _recorded(self) -> Optional[Dict[str, Any]]:
        return record.load(self.home)

    def _engine_root(self, link: Path) -> Optional[Path]:
        """The clone a link of ours points into, live or gone; None for anything else."""
        target = ownership.link_target(link) if link.is_symlink() else None
        if target is None:
            return None
        posix = target.as_posix()
        for mark in self.MARKS:
            at = posix.rfind(mark)
            if at > 0:
                root = Path(posix[:at])
                if same(root, self.clone) or ownership.is_clone(root) or not root.exists():
                    return root
        return None

    def is_anything_there(self) -> bool:
        """Could an uninstall find something of ours?"""
        return self.is_there()

    def owner(self) -> Optional[Path]:
        """The clone this home is wired to."""
        if self.record:
            return Path(self.record["clone"])
        for entry in self._ever_given():
            root = self._engine_root(self.home / entry.rel)
            if root:
                return root
        return self._told_owner()

    def _told_owner(self) -> Optional[Path]:
        """Copies point nowhere; what a session is told names the clone."""
        told = self.wired_base()
        root = Path(told).parent if told else None
        return root if root and (same(root, self.clone) or ownership.is_clone(root)
                                 or not root.exists()) else None

    def wired_base(self) -> Optional[str]:
        """The base a session of this home is told."""
        blocks = block.current(self._text_there())
        return block.base_in(blocks[0]) if blocks else None

    def _guard_owner(self, leaving: bool = False) -> None:
        owner = self.owner()
        if owner is not None and not same(owner, self.clone) and ownership.is_clone(owner):
            what = f"To take it out, run that clone's own: " \
                   f"bash {shlex.quote((owner / UNINSTALL).as_posix())}" if leaving else \
                f"To move it to this one ({self.clone}): {INSTALL} --take-over"
            raise Skipped(f"{self.home} is wired to another clone, {owner}. {what}")

    def _is_linked_worktree(self) -> bool:
        """A submodule and `--separate-git-dir` have a `.git` file too, but no `commondir`."""
        return (git_folder(self.clone) / "commondir").is_file()

    def _is_refreshed(self) -> bool:
        """Is it a home that an update brings up to date? An older installer that could not link
        left copies, which may name no clone: there our block says that somebody installed."""
        text = self._text_there()
        return self.owner() is not None or bool(block.current(text) or block.problems(text))

    def _guard_home(self, options: Options) -> None:
        """Raise `Skipped` where the home, or the clone, is not this run's to write."""
        if options.if_present and not self._is_refreshed():
            raise Skipped(f"{self.home} is not wired to any clone. To wire it to this one: {INSTALL}")
        if self._is_linked_worktree() and not options.force_clone:
            raise Skipped(f"{self.clone} is a linked git worktree: wiring it would point every "
                          f"session at a temporary folder. If you mean it: {INSTALL} --force-clone")
        if (git_folder(self.clone) / ownership.RELEASE_CLONE_MARKER).is_file() and not options.force_clone:
            raise Skipped(f"{self.clone} is the clone releases are published from: its files change "
                          f"with every release. If you mean it: {INSTALL} --force-clone")
        if not options.take_over:
            self._guard_owner()
            if self.owner() is None and self.beside:    # one clone owns a machine, not a home
                self.beside._guard_owner()

    def refuse(self) -> None:
        """Raise `Refused` where `apply` must not start."""
        reasons = self._refusals()
        if reasons:
            raise Refused(*reasons)

    def _refusals(self) -> List[str]:
        return self._missing_sources() + self._unwritable() + self._layout()

    def _missing_sources(self) -> List[str]:
        return self._absent([])

    def _absent(self, wanted: List[str]) -> List[str]:
        return [f"{self.clone / rel} is missing — this clone is incomplete; "
                "run: bash scripts/sync_engine.sh" for rel in wanted if not (self.clone / rel).is_file()]

    def _written_folders(self) -> Tuple[str, ...]:
        return self.FOLDERS

    def _unwritable(self) -> List[str]:
        places = [self.home] + [self.home / folder for folder in self._written_folders()]
        if self.file.is_symlink():
            places.append(Path(os.path.realpath(self.file)).parent)
        found = []
        for place in places:
            if os.path.lexists(place) and not place.is_dir():
                found.append(f"{place} is not a folder — move it away and run this again")
            elif place.is_dir() and not os.access(place, os.W_OK | os.X_OK):
                found.append(f"{place} cannot be written — fix its permissions and run this again")
        above = next(folder for folder in self.home.parents if folder.exists())
        if not self.home.exists() and not os.access(above, os.W_OK | os.X_OK):
            found.append(f"{self.home} cannot be created: {above} cannot be written")
        if self.file.is_dir():
            found.append(f"{self.file} is a folder — move it away and run this again")
        return found

    def _layout(self) -> List[str]:
        return [f"{self.file}, {problem} — put the markers right by hand and run this again"
                for problem in block.problems(self._text_there())]

    def _text_there(self) -> str:
        return as_text(self.file.read_bytes()) if self.file.is_file() else ""

    # -- what stands there --------------------------------------------------- #

    def _is_our_copy(self, rel: str, path: Path) -> bool:
        """By the record alone: an equal file that stood there before us is the user's."""
        noted = (self.record or {}).get("entries", {}).get(rel)
        if not noted or path.is_symlink() or not path.exists() or self._still_to_move(rel):
            return False
        return record.knows(noted, files.digest(files.read(path)))

    def _still_to_move(self, rel: str) -> bool:
        """An interrupted run noted the user's file here and had not moved it aside yet."""
        return any(item["place"] == rel and not os.path.lexists(self.home / item["backup"])
                   for item in self.record["displaced"]) and self.record["state"] != "ok"

    def _is_ours(self, entry: Entry) -> bool:
        path = self.home / entry.rel
        return self._is_our_copy(entry.rel, path) or self._is_shipped(entry, path)

    def _is_shipped(self, entry: Entry, path: Path) -> bool:
        """A copy an installer without a record left: our block is here, and the clone's history
        holds this very text. With no block nobody installed, and an equal file is the user's.
        What the record names is judged by the record: an older text there is the user's choice."""
        if path.is_symlink() or not path.exists() or not block.current(self._text_there()) \
                or entry.rel in (self.record or {}).get("entries", {}):
            return False
        content = files.read(path)
        held = {"": content} if isinstance(content, bytes) else \
            {f"/{rel}": data for rel, data in content.items()}
        base = as_bytes(self.base())    # a copy may be of a render
        return bool(held) and any(
            all(any((source + rel, self._blob(text)) in self._history()
                    for text in (data, data.replace(base, PLACEHOLDER)))
                for rel, data in held.items())
            for source in self._source_rels(entry))

    def _source_rels(self, entry: Entry) -> List[str]:
        """The source, under each name releases have shipped it."""
        source = entry.source.relative_to(self.clone).as_posix()
        return [source] + [name for row in ownership.MOVED.items() if source in row
                           for name in row if name != source]

    @staticmethod
    def _blob(data: bytes) -> str:
        """The name git gives this text."""
        return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()

    def _history(self) -> Set[Tuple[str, Optional[str]]]:
        """Every text the sources of the entries had in the clone's and the fetched releases' history."""
        if self._texts is None:
            try:
                self._texts = {(change.path, change.after) for change in landing._changes(
                    landing.Git(self.clone), "--full-history", "-m", "HEAD", "--remotes", "--",
                    *(rel for entry in self._ever_given()
                      for rel in self._source_rels(entry)))}
            except (landing.LandingError, OSError):
                self._texts = set()     # no git, no history: nothing proves a copy is ours
        return self._texts

    def state(self, entry: Entry, mode: str) -> str:
        """`ok`, `missing`, `stale` (ours, not as it should be), `foreign` (not of this clone)."""
        path = self.home / entry.rel
        if not os.path.lexists(path):
            return "missing"
        if path.is_symlink():
            if not same(path, entry.source):
                root = self._engine_root(path)
                return "stale" if root and not ownership.is_clone(root) or \
                    root and same(root, self.clone) else "foreign"
            return "ok" if mode != "copy" else "stale"
        if not self._is_ours(entry):
            return "foreign"
        return "ok" if mode == "copy" and files.read(path) == entry.content() else "stale"

    def _is_users(self, entry: Entry) -> bool:
        """Would replacing this lose something of the user's?"""
        path = self.home / entry.rel
        if path.is_symlink():
            return not same(path, entry.source) and self._engine_root(path) is None
        return path.exists() and not self._is_ours(entry)

    def strays(self, entries: List[Entry]) -> List[Path]:
        """Our own entries that this clone no longer gives: they load nothing, or the wrong thing."""
        wanted = {entry.rel for entry in entries} | set(self._held())
        return [self.home / rel for rel in (self.record or {}).get("entries", {})
                if rel not in wanted and (self._engine_root(self.home / rel)
                                          or self._is_our_copy(rel, self.home / rel))]

    # -- apply ----------------------------------------------------------------- #

    def apply(self, forced: Optional[str]) -> bool:
        """Do what is missing; False when nothing was. `forced` is the mode the user named. Whether
        this run may write here is asked before, by `standing` and `refuse`."""
        entries, before = self.entries(), self.record
        self._announce()
        mode = forced or (before["mode"] if before else "link")
        backup = self._new_backup()
        while True:
            wanted = self._next_record(entries, mode, backup)
            steps = self._steps(entries, mode, backup)
            if not steps and wanted == before:
                return False
            self._save(self._while_applying(wanted))
            try:
                self._run(steps)
                break
            except files.LinksRefused as exc:
                if forced == "link":
                    raise Failed(f"this system refuses symbolic links ({exc})") from exc
                self.say("this system refuses symbolic links: files are copied instead; "
                         "run this again after every update")
                mode = "copy"
        wanted = self._next_record(entries, mode, backup)
        self._save(wanted)
        for item in wanted["displaced"]:
            if item["backup"].startswith(backup.name):
                self.say(f"your {item['place']} is kept in {self.home / item['backup']}")
        return True

    def _while_applying(self, wanted: Dict[str, Any]) -> Dict[str, Any]:
        """The record of a run under way: a copy it replaces is ours by its old digest until the
        replacement stands and by its new one after, whatever moment the run stops at."""
        old = self.record or record.empty(self.clone)
        entries = dict(old["entries"])
        shipped = {entry.rel for entry in self._ever_given()
                   if self._is_shipped(entry, self.home / entry.rel)}
        for rel, new in wanted["entries"].items():
            path = self.home / rel
            entries[rel] = dict(new, was=files.digest(files.read(path))) \
                if rel in shipped or self._is_our_copy(rel, path) else new
        return dict(wanted, state="applying", entries=entries)

    def _save(self, data: Dict[str, Any]) -> None:
        try:
            record.save(self.home, data)
        except OSError as exc:
            raise Failed(f"the record {self.home / record.REL} could not be written: {exc}") from exc
        self.record = data

    def _new_backup(self) -> Path:
        base = self.home / (BACKUP + time.strftime("%Y%m%d-%H%M%S"))
        path, count = base, 1
        while os.path.lexists(path):
            count += 1
            path = base.with_name(f"{base.name}-{count}")
        return path

    def _announce(self) -> None:
        """Every session loads the global files of one clone: moving them is said out loud."""
        if self.record_unreadable:
            self.say(f"{self.home / record.REL} could not be read; it is rebuilt from the links, "
                     "and files moved aside earlier stay in their backups")
        owner = self.owner()
        if owner is not None and not same(owner, self.clone):
            gone = "" if owner.exists() else ", which is gone"
            self.say(f"global files now come from this clone: {self.clone} (were: {owner}{gone})")

    def _next_record(self, entries: List[Entry], mode: str, backup: Path) -> Dict[str, Any]:
        """The record of the finished run; written before it too, so what it moves is known."""
        old, new = self.record or record.empty(self.clone), record.empty(self.clone)
        new.update(self._kept_words(), state="ok", mode=mode)
        if self.agreed:
            new[record.AGREED] = True
        new["entries"] = {entry.rel: {"link": str(entry.source)} if mode == "link" else
                          {"sha256": files.digest(entry.content())} for entry in entries}
        for rel in self._held():
            path = self.home / rel
            new["entries"][rel] = {"link": os.readlink(path)} if path.is_symlink() else \
                {"sha256": files.digest(files.read(path))}
        new["displaced"] = [item for item in old["displaced"]
                            if os.path.lexists(self.home / item["backup"])]
        new["displaced"] += [{"place": entry.rel, "backup": f"{backup.name}/{entry.rel}"}
                             for entry in entries if self._is_users(entry)]
        absent = [folder for folder in self.FOLDERS if not (self.home / folder).is_dir()]
        new["created"] = sorted(set(old["created"]) - {self.FILE} | set(absent))
        text = self._text_there()
        if not self.file.is_file():
            new["created"].append(self.FILE)
        elif block.current(text):
            new["separator"] = old["separator"]
            new["created"] += [self.FILE] if self.FILE in old["created"] else []
        else:
            new["separator"] = block.eol(text)
        return new

    def _steps(self, entries: List[Entry], mode: str, backup: Path) -> List[Step]:
        """What is missing, in the order that never leaves a session with less than it had, or
        with two answers to one question: what the block imports stands before the block, the
        block names the base before the rendered rule goes, and the old goes after the new."""
        steps = self._sweep_steps(entries)
        for folder in self.FOLDERS:
            if not (self.home / folder).is_dir():
                steps.append((folder, lambda folder=folder: os.makedirs(self.home / folder,
                                                                        exist_ok=True)))
        first: List[Step] = []
        then: List[Step] = []
        for entry in entries:
            state = self.state(entry, mode)
            if state != "ok":
                (first if state == "missing" or self._is_users(entry) else then).append(
                    (entry.rel, lambda entry=entry: self._put(entry, mode, backup)))
        steps += first
        text = self._text_there()
        now, between, then = self._bridge(text, then, backup)
        steps += between
        last = block.put(now, self.block()) if self.file.is_file() else self.block()
        if not self.file.is_file() or last != now:
            steps.append((self.FILE, lambda: self._put_block(now, last, backup)))
        steps += then
        for path in self.strays(entries):
            steps.append(self._removal(path.relative_to(self.home).as_posix(), path))
        steps += self._clone_steps()
        steps += [(path.name, lambda path=path: files.remove(path))
                  for path in self._superseded_backups(backup if self._will_back_up(text) else None)]
        return steps

    def _bridge(self, text: str, then: List[Step], backup: Path) -> Tuple[str, List[Step], List[Step]]:
        """What must happen between the new entries and the block: (the file's text after it, the
        steps, the steps left for later)."""
        return text, [], then

    def _clone_steps(self) -> List[Step]:
        """What this run still has to do in the clone itself."""
        return []

    def _is_clone_behind(self) -> bool:
        """Is something in the clone, which this home needs, not as it should be?"""
        return False

    def left_to_owner(self) -> List[str]:
        """What in the clone is not as this home needs it and no run changes: what to do about it."""
        return []

    def _clone_leave_steps(self) -> List[Step]:
        """What an uninstall takes out of the clone."""
        return []

    def _other_places(self) -> List[Path]:
        """Where else a stopped run may have left a temporary name."""
        return []

    def _sweep_steps(self, entries: List[Entry]) -> List[Step]:
        """What a stopped run left under a temporary name of one of our entries, by the tables or
        the record. A file of the user's may end the same way: it stays."""
        noted = self.record or record.empty(self.clone)
        ours: Dict[Path, Set[str]] = {self.home / folder: set() for folder in self.FOLDERS}
        places = [self.home / rel for rel in
                  [entry.rel for entry in entries] + list(noted["entries"])
                  + [item["place"] for item in noted["displaced"]] + [record.REL, LOCK]]
        places += [Path(os.path.realpath(self.file)), self.file, *self._other_places()]
        for place in places:
            ours.setdefault(place.parent, set()).add(place.name.lstrip("."))

        def swept(folder: Path) -> List[Path]:
            return list(files.leftovers(folder, lambda name: name in ours[folder] or
                                        folder == self.home and name.startswith(BACKUP[1:])))
        return [(str(path), lambda path=path: files.sweep(path))
                for folder in ours for path in swept(folder)]

    def _removal(self, name: str, path: Path) -> Step:
        """Take out what stands there now, and nothing that was put in its place meanwhile."""
        was = files.snapshot(path)

        def remove() -> None:
            files.remove(path, was)
            self._drop_empty([self.home / folder for folder in self.OUR_NAMES
                              if path.parent == self.home / folder])
        return name, remove

    def _put(self, entry: Entry, mode: str, backup: Path) -> None:
        path = self.home / entry.rel
        was = files.snapshot(path)      # before the question whose it is: the answer is about this
        aside = backup / entry.rel if self._is_users(entry) else None
        if mode == "link":
            files.link(path, entry.source, aside, was)
        else:
            files.copy(path, entry.content(), aside, was)

    def _will_back_up(self, text: str) -> bool:
        return self._kept_as(text) == f"{self.FILE}{REFRESHED}" and block.put(text, self.block()) != text

    def _kept_as(self, text: str) -> Optional[str]:
        """The name the file as it stands is kept under before it changes; None: it is not."""
        return f"{self.FILE}{REFRESHED}" if block.current(text) else None

    def _file_was(self, text: str) -> Optional[bytes]:
        """What the file held when the run read `text` from it."""
        return as_bytes(text) if text or self.file.is_file() else None

    def _put_block(self, text: str, new: str, backup: Path) -> None:
        was, kept = self._file_was(text), self._kept_as(text)
        if kept and not (backup / kept).exists():
            os.makedirs(backup, exist_ok=True)
            shutil.copy2(self.file, backup / kept)
            if kept.endswith(INSTALLED):
                self.say(f"your {self.FILE} as it was is kept in {backup / kept}")
        files.write(self.file, as_bytes(new), was)

    def _superseded_backups(self, coming: Optional[Path]) -> List[Path]:
        """Backups that hold nothing but a file with an older block of ours. Any other holds what
        the user had, the file as it stood before us among it."""
        old = [path for path in sorted(self.home.glob(BACKUP + "*")) if path.is_dir()
               and all(item.name.startswith(f"{self.FILE}.before-")
                       and item.name != f"{self.FILE}{INSTALLED}" for item in path.rglob("*"))]
        return old if coming else old[:-1]

    def _run(self, steps: List[Step]) -> None:
        done: List[str] = []
        for number, (name, do) in enumerate(steps):
            try:
                do()
            except OSError as exc:
                rest = ", ".join(step[0] for step in steps[number:])
                raise Failed(f"{name}: {exc}\n  done: {', '.join(done) or 'nothing'}\n"
                             f"  not done: {rest}") from exc
            done.append(name)
            self.say(f"{name}: done")

    # -- uninstall --------------------------------------------------------------- #

    def guard_uninstall(self) -> None:
        self._guard_owner(leaving=True)
        reasons = self._layout() + (self._unwritable() if self.home.is_dir() else [])
        if reasons:
            raise Refused(*reasons)

    def uninstall(self, leaving: Optional[Dict[str, Any]] = None) -> bool:
        """Take out what is ours and put back what was moved aside; False when nothing was ours.
        `leaving` is the record to leave; without it, the owner's word if there is one."""
        if not self.home.is_dir():
            return False
        self.guard_uninstall()
        leaving = leaving or self.word()
        noted = self.record or record.empty(self.clone)
        entries = self._ever_given()
        shipped = {entry.rel for entry in entries if self._is_shipped(entry, self.home / entry.rel)}
        rels = list(dict.fromkeys([entry.rel for entry in entries] + list(noted["entries"])))
        steps: List[Step] = []
        text = self._text_there()
        if block.current(text):
            steps.append((self.FILE, lambda: self._take_block_out(text, noted)))
        for rel in rels:
            path = self.home / rel
            if self._engine_root(path) or self._is_our_copy(rel, path) or rel in shipped:
                steps.append(self._removal(rel, path))
            elif os.path.lexists(path) and "sha256" in noted["entries"].get(rel, {}):
                self.say(f"{path} is not what was copied there: it stays")
        for path in self.strays(entries):
            if path.relative_to(self.home).as_posix() not in rels:
                steps.append(self._removal(str(path.relative_to(self.home)), path))
        steps += self._sweep_steps(entries) + self._clone_leave_steps()
        for item in reversed(noted["displaced"]):
            if os.path.lexists(self.home / item["backup"]):
                steps.append((f"your {item['place']}", lambda item=item: self._put_back(item)))
        if steps or (record.load(self.home) != leaving if leaving
                     else os.path.lexists(self.home / record.REL)):
            steps.append(("folders and the record", lambda: self._leave(noted, leaving)))
        said = self._while_leaving(noted, leaving)
        if len(steps) > 1 and said != noted:
            steps.insert(0, ("the owner's answer", lambda: self._save(said)))
        self._run(steps)
        for path in sorted(self.home.glob(BACKUP + "*")):
            self.say(f"{path} stays: it holds earlier files of yours. Look through it, take what "
                     "you need and delete it")
        return bool(steps)

    def _while_leaving(self, noted: Dict[str, Any], leaving: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """The record while our part is taken out."""
        return noted

    def _take_block_out(self, text: str, noted: Dict[str, Any]) -> None:
        if self._is_block_edited(text):
            backup = self._new_backup()
            os.makedirs(backup)
            shutil.copy2(self.file, backup / f"{self.FILE}{TAKEN_OUT}")
        rest = block.take_out(text, noted["separator"])
        if not rest and self.FILE in noted["created"] and not self.file.is_symlink():
            files.remove(self.file, as_bytes(text))
        else:       # through a link, or our text would stay where the user has moved the file since
            files.write(self.file, as_bytes(rest), as_bytes(text))

    def _is_block_edited(self, text: str) -> bool:
        return any(own != self.block() for own in block.current(text))

    def _put_back(self, item: Dict[str, str]) -> None:
        kept, place = self.home / item["backup"], self.home / item["place"]
        if os.path.lexists(place):
            self.say(f"{place} is taken by something newer; your earlier one stays in {kept}")
            return
        files.move(kept, place)
        self._drop_empty([folder for folder in kept.parents if folder != self.home
                          and self.home in folder.parents])

    @staticmethod
    def _drop_empty(folders: List[Path]) -> None:
        for folder in folders:
            if files.is_real_dir(folder) and not any(folder.iterdir()):
                os.rmdir(folder)

    def _leave(self, noted: Dict[str, Any], leaving: Optional[Dict[str, Any]]) -> None:
        made = [self.home / folder for folder in reversed(self.OLD_FOLDERS + self.FOLDERS)
                if folder in noted["created"]]
        self._drop_empty(made)
        if leaving:
            record.save(self.home, leaving)
        elif os.path.lexists(self.home / record.REL):
            files.remove(self.home / record.REL)
        self._drop_empty([self.home / "minder-memory"])

    # -- check --------------------------------------------------------------------- #

    def check(self, options: Options) -> Dict[str, Any]:
        """The same questions `apply` asks, answered without a write."""
        actions: List[str] = []
        rows: List[Dict[str, str]] = []
        notes: List[str] = []
        mode, owner = (self.record or {}).get("mode", "link"), self.owner()
        try:
            status, why = self.standing(options)
            if status:
                notes = [why]
                rows = self._waiting_rows() if status == "waiting" else []
            else:
                self.refuse()
                rows, notes, status = self.rows(mode), self.notes(), "ok"
                if any(row["status"] not in WORKING for row in rows) or self._is_clone_behind():
                    status = "stale"
                    actions = [f"{INSTALL} --if-present" if options.if_present else INSTALL]
                if self.left_to_owner():
                    status, actions = "stale", actions + self.left_to_owner()
        except Skipped as exc:
            status, actions = "skipped", [str(exc)]
        except Refused as exc:
            status, actions = "refused", [str(reason) for reason in exc.args]
            notes = self.notes_when_refused()
        return {"status": status, "home": str(self.home), "mode": mode,
                "owner": str(owner) if owner else None, "base": self.wired_base(),
                "rows": rows, "notes": notes, "actions": actions}

    def _waiting_rows(self) -> List[Dict[str, str]]:
        return [{"entry": rel, "status": "waiting", "detail": why} for rel, why in self.waiting()]

    def rows(self, mode: str) -> List[Dict[str, str]]:
        details = {"missing": "not there", "stale": "not what this clone gives now",
                   "foreign": "not from this clone", "older": OLDER, "ok": ""}
        entries = self.entries()
        found = [(entry.rel, "older" if state == "stale" and self._works_by_older_name(entry)
                  else state, "") for entry in entries for state in [self.state(entry, mode)]]
        blocks = block.current(self._text_there())
        stands = "missing" if not blocks else "ok" if blocks == [self.block()] else "stale"
        found.append((self.FILE, stands, self.STALE_BLOCK if stands == "stale" else "the managed block"))
        if self.record_unreadable or self.record and self.record["state"] != "ok":
            found.append((record.REL, "stale", "an install did not finish" if self.record
                          else "the record cannot be read"))
        found += [(path.relative_to(self.home).as_posix(), "stale", "no longer part of the wiring")
                  for path in self.strays(entries)]
        return [{"entry": rel, "status": status, "detail": detail or details[status]}
                for rel, status, detail in found] + self._waiting_rows()
