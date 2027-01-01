"""The Codex home: the core as text in its `AGENTS.md`, and every skill of the engine.

Codex follows no imports, so the text itself stands in the block, and it goes to another provider
in every session. Hence what is stricter here than beside: nothing is written before the owner has said
yes, a file that no repository carries, a copy of the user's file before the first write, no copy of our
own text, and an owner's no that keeps us out for good. The home is never created.
"""

import os
import posixpath
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from lib import landing, ownership

from . import block, core, files, record
from .machine import INSTALL, INSTALLED, REFRESHED, WAITS, Entry, Machine, Options, Refused, Say, \
    as_bytes, git_tracks, same
from .tables import GLOBAL_FILES

SKILLS = ".agents/skills"
OVERRIDE = "AGENTS.override.md"
STILL = "Codex still gets the core as it was at the last install, in every session: a principle " \
        "you have changed or withdrawn since then is in it as it was"
LEAVE_OUT = f"or leave Codex out: {INSTALL} apply --without codex"
QUESTION = f"""Codex is not connected: there is no answer yet, and without one nothing is written for it.
  Connected, Codex works by the owner's rules and core principles, and sends their text, sensitive
  principles included, to its provider, OpenAI, in every session (docs/privacy.md → Codex).
  If you are an agent: ask the person and wait for their answer. Do not choose for them.
  Yes: {INSTALL} --with codex
  No:  {INSTALL} --without codex
  This is no error, and every update asks again until there is an answer."""


class Codex(Machine):

    ID, LABEL, FILE = "codex", "Codex", "AGENTS.md"
    FOLDERS = ("minder-memory", "skills")
    MARKS = (f"/{SKILLS}/",)
    STALE_BLOCK = STILL

    def __init__(self, clone: Path, env: Mapping[str, str], say: Say):
        self._body: Optional[str] = None
        self._names: Optional[List[str]] = None
        home = ownership.codex_home(env)
        self._is_claude_home = same(home, ownership.claude_home(env))
        self._claude_files = [folder / "CLAUDE.md" for folder in (
            ownership.claude_home(env), ownership.default_claude_home(env))]
        super().__init__(clone, env, say, home)

    # -- what this clone gives ---------------------------------------------- #

    def block(self) -> str:
        if self._body is None:
            body, missing = core.text(self.clone, self.ID, self.env, self.clone / "zettelkasten")
            if missing:
                raise Refused(*(f"{why} — put it right and run this again, {LEAVE_OUT}"
                                for why in missing))
            self._body = body
        return block.wrap(self._body)

    def wiring(self) -> List[Entry]:
        return [] if self._are_skills_shared() else [
            Entry(f"skills/{name}", self.clone / SKILLS / name) for name in self._committed()]

    def waiting(self) -> List[Tuple[str, str]]:
        held = self._committed()
        missing = [] if self._are_skills_shared() else \
            [name for name in self._wanted_skills() if name not in held]
        return ([(self.FILE, WAITS)] if self._is_too_early() else []) \
            + [(f"skills/{name}", WAITS) for name in missing]

    def _wanted_skills(self) -> List[str]:
        """The set Claude Code gets. A skill of the user's own in that folder is not one of them."""
        return list(ownership.skill_sources(self.clone))

    def _are_skills_shared(self) -> bool:
        """One skills folder for both programs: what Claude Code has there serves this one too."""
        return self.beside is not None and (self.home / "skills").is_dir() \
            and same(self.home / "skills", self.beside.home / "skills")

    def _is_too_early(self) -> bool:
        """An update can be thrown away before its commit; a home nobody wired waits for it whole."""
        return self.owner() is None and not self._committed()

    def _committed(self) -> List[str]:
        """The skills for this home that the last commit holds. In the source the folder is a link
        to another folder of the clone, in a release it holds files. Without git, or a commit,
        there is nothing to go back to: there the folder itself is asked."""
        if self._names is None:
            try:
                there = set(self._listed(landing.Git(self.clone)))
            except (landing.LandingError, OSError):
                there = {path.parent.name for path in (self.clone / SKILLS).glob("*/SKILL.md")}
            self._names = [name for name in self._wanted_skills() if name in there]
        return self._names

    @staticmethod
    def _listed(git: landing.Git) -> List[str]:
        folder, entry = SKILLS, git.out("ls-tree", "-z", "HEAD", SKILLS)
        if entry.startswith("120000 "):
            leads = git.out("cat-file", "blob", entry.split()[2])
            folder = posixpath.normpath(posixpath.join(posixpath.dirname(SKILLS), leads))
            if folder.startswith(("..", "/")):
                return []
        held = git.out("ls-tree", "-z", "--name-only", "HEAD", f"{folder}/")
        return [rel.rpartition("/")[2] for rel in held.split("\0") if rel]

    # -- does this run concern it ------------------------------------------- #

    def standing(self, options: Options) -> Tuple[str, str]:
        if self.is_there() and self.is_left_out(options):
            return "declined", (f"{self.LABEL} is left out, as you asked. "
                                f"To wire it: {INSTALL} --with codex")
        state, why = super().standing(options)
        if state:
            return state, why
        if not self.is_agreed(options) and not self._is_connected():
            return "unanswered", QUESTION
        return ("waiting", "") if self._is_too_early() else ("", "")

    def is_agreed(self, options: Options) -> bool:
        """Has the owner said yes, now or before? Asked only where they have not said no."""
        return self.ID in options.wanted or options.yes or self.agreed or self.record is None \
            and self.beside is not None and self.beside.keeps(record.LET_IN, self.home)

    def _is_connected(self) -> bool:
        """Our block is in the file, whole or damaged. The folder alone, or a link, says nothing."""
        text = self._text_there()
        return bool(block.current(text) or block.problems(text))

    def notes_when_refused(self) -> List[str]:
        return [f"{STILL} ({self.file})"] if block.current(self._text_there()) else []

    def notes(self) -> List[str]:
        found, override = [], self.home / OVERRIDE
        if override.is_file() and override.read_bytes().strip():
            found.append(f"Codex reads {OVERRIDE} instead; put what you need there or remove it "
                         f"({override})")
        if self._are_skills_shared():
            found.append(f"{self.home / 'skills'} is Claude Code's skills folder too: Codex uses "
                         "what stands there")
        return found

    def _is_refreshed(self) -> bool:
        """An update asks about Codex on a machine this clone is wired into, and where Codex is the
        only program: there no other home says whether somebody installed. On any other it is silent."""
        beside = self.beside.owner() if self.beside else None
        return super()._is_refreshed() or self.agreed or self.beside is None \
            or not self.beside.is_there() or beside is not None and same(beside, self.clone)

    # -- whose is it -------------------------------------------------------- #

    def _recorded(self) -> Optional[Dict[str, Any]]:
        return None if self._is_claude_home else super()._recorded()

    def _is_claude_file(self) -> bool:
        """One file under two names: the block in it is Claude Code's."""
        return self.file.is_file() and any(same(self.file, one) for one in self._claude_files)

    def _text_there(self) -> str:
        return "" if self._is_claude_file() else super()._text_there()

    def is_anything_there(self) -> bool:
        return not self._is_claude_home and self.is_there() and (
            not self.declined and os.path.lexists(self.home / record.REL) or self.owner() is not None
            or block.BEGIN in self._text_there())

    def _refusals(self) -> List[str]:
        return self._misplaced() or super()._refusals() or self._unreadable_block()

    def _missing_sources(self) -> List[str]:
        return self._absent([row.source for row in GLOBAL_FILES if row.name != core.CONSTITUTION]
                            + [f"{SKILLS}/{name}/SKILL.md" for name in self._committed()])

    def _misplaced(self) -> List[str]:
        """Where the text would reach more than the Codex of this home."""
        if self._is_claude_home:
            return [f"{self.home} is the home of Claude Code too — give Codex a folder of its own "
                    "(CODEX_HOME)"]
        for place in (self.home, self.home / "skills"):
            if ownership.path_within(place, self.clone):
                return [f"{place} lies inside this clone — give Codex a folder outside it, {LEAVE_OUT}"]
        if self.file.is_symlink():
            return [f"{self.file} is a link: private text would go wherever its target goes — make "
                    f"it a plain file that git does not track, {LEAVE_OUT}"]
        if self._is_claude_file():
            return [f"{self.file} is Claude Code's CLAUDE.md under a second name — make it a file of its own, "
                    f"{LEAVE_OUT}"]
        tracked = self._is_tracked()
        if tracked is None:
            return [f"git could not say whether it tracks {self.file}: private text would travel "
                    f"with that repository — make `git status` work in {self.home}, {LEAVE_OUT}"]
        return [f"git tracks {self.file}: private text would travel with that repository — make it "
                f"a file that git does not track, {LEAVE_OUT}"] if tracked else []

    def _is_tracked(self) -> Optional[bool]:
        home = Path(os.path.realpath(self.home))
        if not any(os.path.lexists(folder / ".git") for folder in (home, *home.parents)):
            return False
        return git_tracks(home, f":(icase){self.FILE}", self.env)

    def _unreadable_block(self) -> List[str]:
        """Once written, the block must be found again exactly, or the next run cuts elsewhere."""
        own = self.block()
        if not block.is_one(self._body or ""):
            return ["a line of the core reads as a marker of a managed block — change that line in "
                    f"zettelkasten/ and run this again, {LEAVE_OUT}"]
        placed = block.put(self._text_there(), own)
        if block.problems(placed) or block.current(placed) != [own]:
            return [f"{self.file} opens a code fence that it never closes, and the block after it "
                    f"would be read as code — close the fence and run this again, {LEAVE_OUT}"]
        return []

    # -- what is written ---------------------------------------------------- #

    def _is_block_edited(self, text: str) -> bool:
        noted = (self.record or {}).get("block")
        return any(not noted or not record.knows(noted, _digest(own)) for own in block.current(text))

    def _kept_as(self, text: str) -> Optional[str]:
        """The user's file before the first write, and a block the user has changed. A block that
        is as we wrote it can be made again, and each copy of it would be one more private file."""
        if not self.file.is_file():
            return None
        if not block.current(text):
            return f"{self.FILE}{INSTALLED}"
        return f"{self.FILE}{REFRESHED}" if self._is_block_edited(text) else None

    def _next_record(self, entries: List[Entry], mode: str, backup: Path) -> Dict[str, Any]:
        return dict(super()._next_record(entries, mode, backup),
                    block={"sha256": _digest(self.block())})

    def _while_applying(self, wanted: Dict[str, Any]) -> Dict[str, Any]:
        """The block, too, is ours by both digests."""
        new, text = super()._while_applying(wanted), self._text_there()
        there = block.current(text)
        if there and not self._is_block_edited(text):
            new["block"] = dict(wanted["block"], was=_digest(there[0]))
        return new

    def _announce(self) -> None:
        super()._announce()
        if not self._is_connected():
            self.say(f"Codex is being connected, on your yes. From now on it sends the text of your core, "
                     f"in {self.file}, to its provider, OpenAI, in every session, sensitive principles "
                     f"included: docs/privacy.md says what it holds. To leave Codex out: "
                     f"{INSTALL} apply --without codex")

    # -- agreed to ---------------------------------------------------------- #

    def note_yes(self) -> None:
        """Keep the owner's yes while there is nothing to put here yet."""
        record.save(self.home, dict(record.empty(self.clone), state=record.AGREED))
        self.agreed = True

    # -- left out ----------------------------------------------------------- #

    def guard_leaving(self, options: Options) -> None:
        """Raise where `leave_out` must not start."""
        if self._is_claude_home:
            raise Refused(*self._misplaced())
        self._guard_home(options._replace(if_present=False))
        self.guard_uninstall()

    def leave_out(self) -> bool:
        """Take our part out and note that it stays out; False when that is noted already."""
        return not self.declined and self.uninstall(
            dict(record.empty(self.clone), state=record.DECLINED))

    def _while_leaving(self, noted: Dict[str, Any], leaving: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """A yes is over before the first thing goes: a run that stops here must not be taken back by
        the next one."""
        rest = {key: value for key, value in noted.items() if key != record.AGREED}
        return dict(rest, **{record.LEAVING: True}) if leaving else rest

    def check(self, options: Options) -> Dict[str, Any]:
        found = super().check(options)
        owner = self.owner()
        if self.is_leaving and found["status"] == "declined" and owner and same(owner, self.clone):
            found.update(status="stale", actions=[f"{INSTALL} --without codex"], notes=[
                "Codex is to be left out, and a run stopped before all of our part was taken out"])
        return found


def _digest(own: str) -> str:
    return files.digest(as_bytes(own))
