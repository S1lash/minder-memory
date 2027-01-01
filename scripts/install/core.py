"""The core as text: what every session of a wired machine is told, for a reader that follows no
imports (Codex, whose block holds it) or has no home (`print --core`).

It reads one clone and nothing else: no home, no lock, no write. The constitution is selected
from its sources each time, by the one program that knows the filter, so the text is never older
than they are.
"""

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import List, Mapping, Optional, Tuple

from . import block
from .tables import GLOBAL_FILES

CODEX = "codex"
CONSTITUTION = "constitution-core.md"
SELECTS = "zettelkasten/_system/scripts/gen_constitution_core.py"
# A comment that has its lines to itself; one inside a sentence may be what the sentence is about.
_COMMENT = re.compile(r"^[ \t]*<!--(?:(?!-->).)*-->[ \t]*(?:\n|\Z)", re.MULTILINE | re.DOTALL)


def git_folder(clone: Path) -> Path:
    """`.git`, or the folder it points at where it is a file."""
    pointer = clone / ".git"
    text = pointer.read_text(encoding="utf-8", errors="surrogateescape").strip() \
        if pointer.is_file() else ""
    return clone / text[len("gitdir:"):].strip() if text.startswith("gitdir:") else pointer


def main_checkout(clone: Path) -> Path:
    """The checkout whose base is the live one: a linked worktree has a copy of the notes."""
    folder = git_folder(clone)
    if not (folder / "commondir").is_file():
        return clone
    shared = (folder / "commondir").read_text(encoding="utf-8", errors="surrogateescape").strip()
    main = Path(os.path.abspath(folder / shared)).parent
    return main if (main / "zettelkasten").is_dir() else clone


def _constitution(clone: Path, base: Path, runtime: str, env: Mapping[str, str]) -> Tuple[str, str]:
    """(the selection, why there is none)."""
    asked = subprocess.run([sys.executable, str(clone / SELECTS), "--consumer", runtime, "--dry-run"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=dict(env, MINDER_MEMORY_BASE=str(base), PYTHONIOENCODING="utf-8"))
    said = asked.stderr.decode("utf-8", "replace").strip()
    if asked.returncode != 0:
        return "", f"the constitution could not be selected: {said or f'exit {asked.returncode}'}"
    return asked.stdout.decode("utf-8", "surrogateescape").replace("\r\n", "\n"), ""


def text(clone: Path, runtime: str, env: Mapping[str, str],
         base: Optional[Path] = None) -> Tuple[str, List[str]]:
    """The base line and the global files in the order of the table, and what is missing of them.
    Without `base`, the live one of this clone."""
    base, parts, missing = base or main_checkout(clone) / "zettelkasten", [], []
    for row in GLOBAL_FILES:
        if row.name == CONSTITUTION:
            part, why = _constitution(clone, base, runtime, env)
        else:
            try:
                part, why = (clone / row.source).read_bytes().decode(
                    "utf-8", "surrogateescape").replace("\r\n", "\n"), ""
            except OSError as exc:
                part, why = "", f"{row.source} could not be read: {exc}"
        parts += [part] if part else []
        missing += [why] if why else []
    if runtime == CODEX:
        parts = [_COMMENT.sub("", part) for part in parts]
    return "\n".join([block.base_line(base.as_posix())]
                     + [part.strip("\n") + "\n" for part in parts]), missing
