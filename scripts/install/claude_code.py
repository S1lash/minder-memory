"""Claude Code's home: imports, every skill, the agent of the roles, and what older installers left.

It is the runtime that has been wired since the first release. So this part also carries a home
from a rendered rule and two commands to links, and keeps a copy of the clone's entry on a device
where `AGENTS.md` alone is not read.
"""

import os
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from lib import landing, ownership

from . import ancestors, block, files, record
from .machine import INSTALL, INTEGRATION, PLACEHOLDER, SKILLS, WAITS, Entry, Machine, Options, Say, \
    Step, as_text, same
from .tables import AGENT, GLOBAL_FILES

# What an older installer left: it rendered the rule and two commands into `built/`, putting the
# base in place of the placeholder, and linked or copied them from there.
BUILT = f"{INTEGRATION}/built"
COMMAND_DIR = "commands/minder/mem"
AGENT_ENTRY = "agents/minder-mem-role.md"
STAYS = f"works as an older installer wired it; what takes its place waits for the commit that brings it; after the commit run {INSTALL} again"
KEPT = f"works as an older installer wired it; its source in this clone is of an older release; run: bash scripts/sync_engine.sh, then {INSTALL}"
MOVES = f"works; its newer folder waits for the commit that brings it; after the commit run {INSTALL} again"
ABSENT = "is not in this clone yet; the next run of the update brings it"


class ClaudeCode(Machine):

    ID, LABEL, FILE = "claude-code", "Claude Code", "CLAUDE.md"
    FOLDERS = ("minder-memory", "skills", "agents")
    OLD_FOLDERS = ("commands", "commands/minder")
    OUR_NAMES = ("commands/minder",)
    MARKS = (f"/{INTEGRATION}/", f"/{SKILLS}/", "/zettelkasten/_system/", "/.claude/agents/",
             *(f"/{rel}" for rel in ownership.DISCOVERED_FIRST))

    def __init__(self, clone: Path, env: Mapping[str, str], say: Say):
        self._head_skills: Optional[Set[str]] = None
        self._head_renders: Optional[bool] = None
        self._need: Optional[ancestors.Need] = None
        super().__init__(clone, env, say, ownership.claude_home(env))
        self.is_default = same(self.home, ownership.default_claude_home(env))

    # -- what this clone gives ---------------------------------------------- #

    def block(self, base: Optional[str] = None) -> str:
        prefix = "~/.claude/minder-memory" if self.is_default \
            else f"{self.home.as_posix()}/minder-memory"
        return block.render(GLOBAL_FILES, prefix, base or self.base())

    def wiring(self) -> List[Entry]:
        """Everything this clone gives a home."""
        found = [self._rule()] + [Entry(f"minder-memory/{row.name}", self.clone / row.source)
                                  for row in GLOBAL_FILES[1:]]
        found += [Entry(f"skills/{path.name}", path) for path in self._skills()]
        if (self.clone / AGENT).is_file():
            found.append(Entry(AGENT_ENTRY, self.clone / AGENT))
        return found

    def _rule(self) -> Entry:
        return Entry(f"minder-memory/{GLOBAL_FILES[0].name}", self.clone / GLOBAL_FILES[0].source)

    def _commands(self) -> Entry:
        """The commands of an older installer; the source is named for its history alone."""
        return Entry(COMMAND_DIR, self.clone / INTEGRATION / COMMAND_DIR)

    def _ever_given(self) -> List[Entry]:
        return self.wiring() + [self._commands()]

    def standing(self, options: Options) -> Tuple[str, str]:
        """Without a home this run makes one, as for a program about to be used. Not beside a
        Codex home that is to be wired: there it may be a program this machine does not have."""
        other = self.beside
        if other and other.is_there() and not other.is_left_out(options) and not self.is_there() \
                and not (self.env.get("CLAUDE_HOME") or self.env.get("CLAUDE_CONFIG_DIR")):
            return "absent", (f"no {self.home} here: Claude Code is not wired, and no folder is made "
                              f"for it. When Claude Code has run once: {INSTALL}")
        self._guard_home(options)
        return "", ""

    def _missing_sources(self) -> List[str]:
        return self._absent([row.source for row in GLOBAL_FILES]
                            + [f"{path.relative_to(self.clone).as_posix()}/SKILL.md"
                               for path in self._skills()] + ([] if self._skills() else [SKILLS]))

    def _written_folders(self) -> Tuple[str, ...]:
        old = self.OLD_FOLDERS if os.path.lexists(self.home / COMMAND_DIR) else ()
        return self.FOLDERS + old

    # -- what an older installer left ---------------------------------------- #

    def _held(self) -> List[str]:
        """The rendered entries of this clone that stay for now. An update can be thrown away
        before its commit, and the files it brought go with it: the commands stay until both
        skills of their names are linked, the rendered rule until no text needs rendering."""
        held = []
        if self._told_by_rule() == self.base() and self._is_rendered(self._rule()) \
                and self._still_renders():
            held.append(self._rule().rel)
        linked = {path.name for path in self._skills()}
        if self._is_rendered(self._commands()) and not all(
                rel.rpartition("/")[2] in linked for rel in ownership.DISCOVERED_FIRST):
            held.append(COMMAND_DIR)
        return held

    def _is_rendered(self, entry: Entry) -> bool:
        """Does a render of this clone stand there, to be read?"""
        path = self.home / entry.rel
        if path.is_symlink():
            target = ownership.link_target(path)
            return path.exists() and same(target, self.clone / BUILT / (
                COMMAND_DIR if entry.rel == COMMAND_DIR else f"rules/{path.name}"))
        return self._is_ours(entry)

    def _still_renders(self) -> bool:
        """Does the rule hold the placeholder, here or in the commit an update can go back to?"""
        if self._head_renders is None:
            try:
                said = landing.Git(self.clone).run(
                    "cat-file", "blob", f"HEAD:{GLOBAL_FILES[0].source}", check=False).stdout
            except OSError:
                said = b""
            self._head_renders = PLACEHOLDER in said
        return self._head_renders or self._holds_placeholder()

    def _holds_placeholder(self) -> bool:
        source = self._rule().source
        return source.is_file() and PLACEHOLDER in source.read_bytes()

    def _told_by_rule(self, folder: str = "minder-memory") -> Optional[str]:
        """The base a rendered rule names to the sessions of this home."""
        path = self.home / folder / GLOBAL_FILES[0].name
        return block.base_in(as_text(path.read_bytes())) if path.is_file() else None

    def wired_base(self) -> Optional[str]:
        """The base a session of this home is told: by the block, or by the rendered rule, which
        the oldest installers put into `rules/`."""
        blocks = block.current(self._text_there())
        return (block.base_in(blocks[0]) or self._told_by_rule() or self._told_by_rule("rules")) \
            if blocks else None

    def _is_built_read(self) -> bool:
        """Does another home of this machine that we know of still read `built/`?"""
        others = {ownership.default_claude_home(self.env)}
        others |= {Path(os.path.abspath(self.env["CLAUDE_CONFIG_DIR"]))} \
            if self.env.get("CLAUDE_CONFIG_DIR") else set()
        places = [self._rule().rel, COMMAND_DIR, f"rules/{GLOBAL_FILES[0].name}"]
        return any(ownership.path_within(target, self.clone / BUILT)
                   for home in others if not same(home, self.home) for rel in places
                   for target in [ownership.link_target(home / rel)] if target)

    # -- skills ---------------------------------------------------------------- #

    def _skills(self) -> List[Path]:
        """Each skill at its new place once the last commit holds it, at the old one until then.
        An update can be thrown away before its commit, and a link to a place only the working
        tree has would then lead nowhere."""
        unlinked = self._unlinked()
        return [self.clone / next((place for place in places if place in self._committed()), places[0])
                for name, places in ownership.skill_sources(self.clone).items() if name not in unlinked]

    def _unlinked(self) -> List[str]:
        """The skills that the last commit holds at no place: they are linked once one does.
        A link that leads to one already is left to work. A commit without one skill of this
        release is nothing to go back to: there all of them are linked."""
        sources = ownership.skill_sources(self.clone)
        held = {place.rpartition("/")[2] for place in self._committed()} & set(sources)
        return [name for name, places in sources.items() if held and name not in held
                and not any(same(self.home / "skills" / name, self.clone / place) for place in places)]

    def waiting(self) -> List[Tuple[str, str]]:
        """(entry, why) of what a later run of this installer still has to do here."""
        found = [(rel, KEPT if rel == self._rule().rel and self._holds_placeholder() else STAYS)
                 for rel in self._held()]
        found += [(f"skills/{name}", WAITS) for name in self._unlinked()]
        if not (self.clone / AGENT).is_file():
            found.append((AGENT_ENTRY, ABSENT))
        sources = ownership.skill_sources(self.clone)
        return found + [(f"skills/{path.name}", MOVES) for path in self._skills()
                        if path != self.clone / sources[path.name][0]]

    def _works_by_older_name(self, entry: Entry) -> bool:
        """Does the link lead to an older place of the same skill, with its text there?"""
        path = self.home / entry.rel
        return entry.rel.startswith("skills/") and path.is_symlink() \
            and os.access(path / "SKILL.md", os.R_OK) and any(
                same(path, self.clone / place)
                for place in ownership.skill_sources(self.clone)[entry.source.name][1:])

    def _committed(self) -> Set[str]:
        """The places of skills in the last commit; empty when there is no release to go back to."""
        if self._head_skills is None:
            try:
                said = landing.Git(self.clone).out(
                    "ls-tree", "-z", "--name-only", "HEAD",
                    *(f"{folder}/" for folder in ownership.skill_folders()),
                    *ownership.DISCOVERED_FIRST)
            except (landing.LandingError, OSError):
                said = ""
            self._head_skills = set(filter(None, said.split("\0")))
        return self._head_skills

    # -- whose is it, and what goes ------------------------------------------- #

    def owner(self) -> Optional[Path]:
        """The clone this home is wired to. An installer older than the record moves only the
        links, so links that all name another live clone outweigh a finished record."""
        roots = [root for root in (self._engine_root(self.home / "minder-memory" / row.name)
                                   for row in GLOBAL_FILES) if root]
        if self.record:
            named = Path(self.record["clone"])
            if self.record["state"] == "ok" and roots and ownership.is_clone(roots[0]) \
                    and all(same(root, roots[0]) for root in roots) and not same(roots[0], named):
                return roots[0]
            return named
        # Older installers linked the global files into `rules/`, and before that everything
        # under the former name.
        links = ownership.removable_retired_rule_links(self.home, self.clone) \
            + [self.home / entry.rel for entry in self._ever_given()] \
            + [self.home / folder / name for folder, names in ownership.ENGINE_LEGACY_HARNESS.items()
               for name in names]
        roots += [root for root in map(self._engine_root, links) if root]
        if roots:
            return roots[0]
        return self._told_owner() if any((self.home / folder / GLOBAL_FILES[0].name).is_file()
                                         for folder in ("minder-memory", "rules")) else None

    def strays(self, entries: List[Entry]) -> List[Path]:
        """Our own entries that this clone no longer gives: they load nothing, or the wrong thing.
        The commands come last: the skills that take their place stand by then."""
        wanted = {entry.rel for entry in entries} | {*self._held(), COMMAND_DIR}
        found = ownership.removable_retired_rule_links(self.home, self.clone)
        found += [path for path in super().strays(entries) if path != self.home / COMMAND_DIR]
        for folder in self.FOLDERS + self.OLD_FOLDERS + ("rules",):
            place = self.home / folder
            for path in sorted(place.iterdir()) if place.is_dir() else []:
                if not path.is_symlink() or f"{folder}/{path.name}" in wanted or path in found:
                    continue
                target = ownership.link_target(path)
                dead = not path.exists() and target and ownership.path_within(target, self.clone)
                skill = folder == "skills" and path.name.startswith("minder-mem-") \
                    and self._engine_root(path)
                if dead or skill:
                    found.append(path)
        commands = self.home / COMMAND_DIR
        if COMMAND_DIR not in self._held() and (
                self._engine_root(commands) or self._is_ours(self._commands())):
            found.append(commands)
        return found

    # -- the entry of this clone ---------------------------------------------- #

    def need(self) -> ancestors.Need:
        """Asked once: one of its questions starts a program."""
        if self._need is None:
            self._need = ancestors.need(self.clone, self.file, self.env)
        return self._need

    def entry_copy(self) -> str:
        """The state of this machine's copy of `AGENTS.md`: `not needed`, `missing`, `present`,
        `outdated` (ours, to be rewritten or to go); `tracked` and `not ignored`, where nothing is
        written and the owner has to act; `owner file`, untracked and not ours."""
        path, needed = self.clone / ancestors.COPY_REL, self._is_copy_needed()
        if ancestors.is_tracked(self.clone, self.env):
            return "tracked"
        if os.path.lexists(path) and not self._is_our_entry_copy():
            return "owner file"
        may = needed and self._may_keep_copy()
        if not os.path.lexists(path):
            if needed:
                return "missing" if may else "not ignored"
            return "outdated" if ancestors.has_line(self.clone, self.env) else "not needed"
        return "present" if may and path.read_bytes() == ancestors.text(self.clone) and (
            not ancestors.has_git(self.clone) or ancestors.is_ignored(self.clone, self.env)) \
            else "outdated"

    def _is_copy_needed(self) -> bool:
        return bool(self.need().reason) and (self.clone / ancestors.ENTRY).is_file()

    def _may_keep_copy(self) -> bool:
        return not ancestors.has_git(self.clone) or ancestors.may_be_ignored(self.clone, self.env)

    def _is_our_entry_copy(self) -> bool:
        path = self.clone / ancestors.COPY_REL
        if path.is_symlink() or not path.is_file():
            return False
        data, noted = path.read_bytes(), (self.record or {}).get("entry_copy")
        return data == ancestors.text(self.clone) or bool(
            noted and same(noted["path"], path) and record.knows(noted, files.digest(data)))

    def _put_entry_copy(self, was: Optional[files.Content]) -> None:
        """Git ignores the path for as long as the copy stands there."""
        path, text = self.clone / ancestors.COPY_REL, ancestors.text(self.clone)
        if text is not None and self._is_copy_needed() and self._may_keep_copy():
            ancestors.ignore(self.clone, self.env)
            files.write(path, text, was)
        else:
            files.remove(path, was)
            ancestors.let_go(self.clone, self.env)

    # -- the steps that are its own ------------------------------------------- #

    def _bridge(self, text: str, then: List[Step], backup: Path) -> Tuple[str, List[Step], List[Step]]:
        """Another clone's rendered rule: the block says the same until that rule is gone."""
        told, rule = self._told_by_rule(), self._rule().rel
        if told in (None, self.base()) or not block.current(text) \
                or not any(name == rule for name, _ in then):
            return text, [], then
        now = block.put(text, self.block(told))
        steps = [(self.FILE, lambda: self._put_block(text, now, backup))] if now != text else []
        return now, steps + [step for step in then if step[0] == rule], \
            [step for step in then if step[0] != rule]

    def _clone_steps(self) -> List[Step]:
        steps = self._built_steps()
        copy = files.snapshot(self.clone / ancestors.COPY_REL)
        if self._is_clone_behind():
            steps.append((ancestors.COPY_REL, lambda: self._put_entry_copy(copy)))
        return steps

    def _is_clone_behind(self) -> bool:
        return self.entry_copy() in ("missing", "outdated")

    def left_to_owner(self) -> List[str]:
        return [{"tracked": ancestors.TRACKED, "not ignored": ancestors.NOT_IGNORED}[state]
                for state in [self.entry_copy()] if state in ("tracked", "not ignored")]

    def notes(self) -> List[str]:
        said = self.need().said
        return [said] if said else []

    def _clone_leave_steps(self) -> List[Step]:
        steps = self._built_steps(held=False)
        path, state = self.clone / ancestors.COPY_REL, self.entry_copy()
        if state in ("present", "outdated") and os.path.lexists(path):
            steps.append(self._removal(ancestors.COPY_REL, path))
        if state != "owner file" and ancestors.has_line(self.clone, self.env):
            steps.append(("the clone's info/exclude",
                          lambda: ancestors.let_go(self.clone, self.env)))
        return steps

    def _other_places(self) -> List[Path]:
        places = [self.home / COMMAND_DIR, self.clone / ancestors.COPY_REL, self.clone / BUILT]
        exclude = ancestors.exclude_file(self.clone, self.env)
        return places + ([exclude] if exclude else [])

    def _next_record(self, entries: List[Entry], mode: str, backup: Path) -> Dict[str, Any]:
        new = super()._next_record(entries, mode, backup)
        text = ancestors.text(self.clone)
        if text is not None and self._is_copy_needed() and self._may_keep_copy() \
                and self.entry_copy() in ("present", "missing", "outdated"):
            new["entry_copy"] = {"path": str(self.clone / ancestors.COPY_REL),
                                 "sha256": files.digest(text)}
        return new

    def _while_applying(self, wanted: Dict[str, Any]) -> Dict[str, Any]:
        """The entry's copy, too, is ours by both digests."""
        new = super()._while_applying(wanted)
        copy = wanted["entry_copy"] or (self.record or record.empty(self.clone))["entry_copy"]
        if copy and self._is_our_entry_copy():
            copy = dict(copy, was=files.digest((self.clone / ancestors.COPY_REL).read_bytes()))
        return dict(new, entry_copy=copy)

    def _waiting_rows(self) -> List[Dict[str, str]]:
        """A skill at its older place has a row of its own: its link works."""
        return [row for row in super()._waiting_rows() if row["detail"] != MOVES]

    def _built_steps(self, held: bool = True) -> List[Step]:
        """`built/` goes when nothing reads it: generated, in no commit, and rendered by nobody."""
        root = self.clone / BUILT
        if not os.path.lexists(root) or held and self._held() or self._is_built_read():
            return []
        return [("built/", lambda: files.remove(root))]
