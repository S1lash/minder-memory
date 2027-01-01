"""The entry of this clone on one machine: what keeps Claude Code from reading `AGENTS.md` here,
and the copy that stands in for it.

A `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` in the clone or in any folder above it
turns `AGENTS.md` off, silently (`docs/runtimes.md`, F1); an `AGENTS.md` above only adds its text.
So do a version older than `FLOOR` and an owner's setting. There the text stands in `COPY_REL`,
which belongs to this machine alone: git is told to ignore it before it is written, so no commit
takes it to a machine that does not need it. Whether it may be written is the caller's question.

This module is the only one that names the path; whoever needs it takes `COPY_REL` from here.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import List, Mapping, NamedTuple, Optional

from . import files

ENTRY = "AGENTS.md"
COPY_REL = ".claude/CLAUDE.md"
_MUTES = ("CLAUDE.md", COPY_REL, "CLAUDE.local.md")
_ADDS = ("AGENTS.md", ".claude/AGENTS.md")

FLOOR = (2, 1, 277)     # the first version of Claude Code that reads `AGENTS.md`
_PLUGINS = ("cc-plugin-agents-md@builtin", "agents-md@builtin")
CLAUDE_ONLY, BOTH, MANAGED_ONLY = "claude-md", "claude-md-and-agents-md", "managed-only"

HEADER = ("<!-- This machine's copy of AGENTS.md, which Claude Code does not read here; written by "
          "integrations/claude-code/install.sh and ignored by git. Edit AGENTS.md. -->\n")
_IGNORED = (b"# This machine's copy of AGENTS.md; integrations/claude-code/install.sh keeps this line.",
            f"/{COPY_REL}".encode("ascii"))
_LINES = re.compile(rb"(?m)^" + rb"\r?\n".join(map(re.escape, _IGNORED)) + rb"[ \t]*\r?(?:\n|\Z)")

YOURS = ("Move the lines you wrote in it to AGENTS.local.md, which every session here reads, then: "
         f"git rm {COPY_REL}, and commit")
TRACKED = (f"{COPY_REL} is committed in this clone, and Claude Code reads it instead of {ENTRY}. "
           f"The next update removes it when its text is the engine's. If you changed it: {YOURS}")
NOT_IGNORED = (f"Claude Code does not read {ENTRY} here, and no copy is kept: a rule of yours stops "
               f"git from ignoring {COPY_REL}, so a commit would take the copy along. Remove the line "
               f"with !, which `git check-ignore -v --no-index {COPY_REL}` names")
UNHELPED = ("Claude Code is set to read only the instructions an organization manages (the option "
            f"instructionFiles is {MANAGED_ONLY}): {ENTRY} of this clone is not read, and no file here "
            "changes that")


class Found(NamedTuple):
    path: Path
    effect: str     # "mutes" | "adds"


class Need(NamedTuple):
    """Why this machine needs the copy: `muted`, `setting`, `version`; "" where it needs none."""
    reason: str
    found: List[Found]
    said: str       # what the owner should know of the reason, "" where `found` says it


# -- does Claude Code read `AGENTS.md` here ------------------------------------ #

def scan(root: Path, user_file: Path, setting: str = "") -> List[Found]:
    """What stands in `root` and above it. The clone's own `COPY_REL` is the caller's question."""
    user = Path(os.path.realpath(user_file.parent)) / user_file.name
    found = []
    for folder in (root, *root.parents):
        names = [(name, "adds" if setting == BOTH else "mutes") for name in _MUTES
                 if folder != root or name != COPY_REL]
        names += [(name, "adds") for name in _ADDS if folder != root]
        for name, effect in names:
            path = folder / name
            if path.is_file() and Path(os.path.realpath(path.parent)) / path.name != user:
                found.append(Found(path, effect))
    return found


def setting(home: Path) -> str:
    """The option of the plugin that reads `AGENTS.md`; "" when unset or not to be read."""
    try:
        plugins = json.loads((home / "settings.json").read_text(encoding="utf-8-sig"))["pluginConfigs"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    for name in _PLUGINS:
        try:
            return str(plugins[name]["options"]["instructionFiles"])
        except (KeyError, TypeError):
            continue
    return ""


def version(env: Mapping[str, str]) -> Optional[str]:
    """What `claude --version` says; None where there is no such command or no answer."""
    command = shutil.which("claude", path=env.get("PATH"))
    if not command:
        return None
    try:
        said = subprocess.run([command, "--version"], stdin=subprocess.DEVNULL, timeout=30,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=dict(env))
    except (OSError, subprocess.SubprocessError):
        return None
    number = re.search(rb"\d+\.\d+\.\d+", said.stdout)
    return number.group(0).decode("ascii") if said.returncode == 0 and number else None


def need(clone: Path, user_file: Path, env: Mapping[str, str]) -> Need:
    """The program is asked last, and only where nothing else has answered."""
    chosen = setting(user_file.parent)
    found = scan(clone, user_file, chosen)
    if chosen == MANAGED_ONLY:
        return Need("", found, UNHELPED)
    if chosen == CLAUDE_ONLY:
        return Need("setting", found, "Claude Code is set to read CLAUDE.md files only (the option "
                    f"instructionFiles in {user_file.parent / 'settings.json'})")
    if any(item.effect == "mutes" for item in found):
        return Need("muted", found, "")
    here = version(env)
    if here and tuple(map(int, here.split("."))) < FLOOR:
        return Need("version", found, f"Claude Code {here} does not read AGENTS.md; "
                    f"{'.'.join(map(str, FLOOR))} is the first that does")
    return Need("", found, "")


def advice(found: Found, root: Path) -> str:
    if found.effect == "adds":
        return f"{found.path} is read in this clone's sessions too, beside its AGENTS.md"
    text = f"{found.path} stops Claude Code from reading this clone's AGENTS.md. "
    if root in found.path.parents:
        return text + "Move its text to AGENTS.local.md, which every session here reads"
    if found.path.parent.name == ".claude" and found.path.parent.parent == Path.home():
        return text + ("It belongs to a Claude Code home this environment does not use; if only our "
                       "block is in it: CLAUDE_HOME=~/.claude bash integrations/claude-code/uninstall.sh")
    return text + ("Best: move the clone out of that folder, or rename that file to AGENTS.md if it "
                   "is yours")


# -- the copy and git ------------------------------------------------------------ #

def text(clone: Path) -> Optional[bytes]:
    """What the copy holds; None in a clone without the entry."""
    source = clone / ENTRY
    return HEADER.encode("utf-8") + source.read_bytes().replace(b"\r\n", b"\n") \
        if source.is_file() else None


def _git(clone: Path, env: Mapping[str, str], *args: str, stdin: bytes = b"") -> Optional[bytes]:
    """Its output, also where it answers no (1); None when it does not answer."""
    env = {k: v for k, v in env.items() if k not in (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}
    try:
        done = subprocess.run(["git", "-C", str(clone), *args], input=stdin, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    return done.stdout if done.returncode in (0, 1) else None


def has_git(clone: Path) -> bool:
    return (clone / ".git").exists()


def is_tracked(clone: Path, env: Mapping[str, str]) -> bool:
    """Does the index hold it? A copy that an update took out of the index and has not committed
    yet is gone; one that stands there is committed, or about to be."""
    return has_git(clone) and bool((_git(clone, env, "ls-files", "--", COPY_REL) or b"").strip())


def is_local(clone: Path, env: Mapping[str, str]) -> bool:
    """Does something stand there that belongs to this machine alone, and to no commit?"""
    return os.path.lexists(clone / COPY_REL) and not is_tracked(clone, env) \
        and (not has_git(clone) or is_ignored(clone, env))


def _decides(clone: Path, env: Mapping[str, str]) -> Optional[bytes]:
    """The ignore pattern that decides about the copy, b"" for none; None when git does not say."""
    said = _git(clone, env, "check-ignore", "-v", "-z", "--no-index", "--stdin",
                stdin=COPY_REL.encode("ascii") + b"\0")
    if said is None:
        return None
    parts = said.split(b"\0")       # source, line, pattern, path
    return parts[2] if len(parts) > 3 else b""


def is_ignored(clone: Path, env: Mapping[str, str]) -> bool:
    pattern = _decides(clone, env)
    return bool(pattern) and not pattern.startswith(b"!")


def may_be_ignored(clone: Path, env: Mapping[str, str]) -> bool:
    """Would our line settle it? An owner's `!` for this path stands, wherever it is written."""
    pattern = _decides(clone, env)
    return pattern is not None and not pattern.startswith(b"!")


def exclude_file(clone: Path, env: Mapping[str, str]) -> Optional[Path]:
    """The ignore file of this clone that no commit holds."""
    said = _git(clone, env, "rev-parse", "--git-path", "info/exclude") if has_git(clone) else None
    return Path(os.path.realpath(clone / os.fsdecode(said.rstrip(b"\r\n")))) if said else None


def has_line(clone: Path, env: Mapping[str, str]) -> bool:
    path = exclude_file(clone, env)
    return bool(path and path.is_file() and _LINES.search(path.read_bytes()))


def ignore(clone: Path, env: Mapping[str, str]) -> None:
    """Keep the copy out of git, before it is written."""
    if not has_git(clone) or is_ignored(clone, env):
        return
    path = exclude_file(clone, env)
    if path is None:
        raise OSError("git does not name the clone's info/exclude")
    was = files.snapshot(path)
    held = was if isinstance(was, bytes) else b""
    between = b"" if not held or held.endswith(b"\n") else b"\n"
    files.write(path, held + between + b"\n".join(_IGNORED) + b"\n", was)
    if not is_ignored(clone, env):
        files.write(path, held)
        raise OSError(f"git does not ignore {COPY_REL}, although {path} says so")


def let_go(clone: Path, env: Mapping[str, str]) -> None:
    """Take our line out; the owner's stay as they are."""
    path = exclude_file(clone, env)
    if path is None or not path.is_file():
        return
    was = path.read_bytes()
    rest = _LINES.sub(b"", was)
    if rest != was:
        files.write(path, rest, was)
