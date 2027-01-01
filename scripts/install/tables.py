"""What the installer wires and for whom — the two tables every other part derives from.

A list kept in a second place wires a file nothing imports, or imports one nothing links;
the links, the managed block, `check`, `check_update.py` and the table in
`docs/runtimes.md` are all computed from these rows. No imports beyond the standard
library, and no code: `lib.ownership.engine_global_files` reads this file from any clone.
"""

from typing import NamedTuple, Optional, Tuple


class GlobalFile(NamedTuple):
    name: str       # its name in <home>/minder-memory/, and in the import
    source: str     # what the link points at, under the repository


# Every file under `integrations/claude-code/rules/` needs a row here. A source is linked as it
# is, so it holds no path of a machine: where the base is, the block says.
GLOBAL_FILES: Tuple[GlobalFile, ...] = (
    GlobalFile("minder-memory.md", "integrations/claude-code/rules/minder-memory.md"),
    GlobalFile("constitution-capture.md", "zettelkasten/_system/docs/constitution-capture.md"),
    GlobalFile("communication-baseline.md", "zettelkasten/_system/docs/communication-baseline.md"),
    GlobalFile("advisory-baseline.md", "zettelkasten/_system/docs/advisory-baseline.md"),
    GlobalFile("constitution-core.md", "zettelkasten/_system/views/constitution-core.md"),
)


# The skill set has no list — it is the folders with a SKILL.md, the same for every runtime.
AGENT = ".claude/agents/minder-mem-role.md"


class Runtime(NamedTuple):
    id: str
    status: str                 # "installed": the installer wires it; "documented": the user does
    instructions: str           # its user-level instruction file
    home: str                   # what names its home
    skills: str                 # where it finds user-level skills
    imports: bool               # does it follow `@` imports?
    project_limit: Optional[int]  # bytes of project instructions it reads, None without a limit


RUNTIMES: Tuple[Runtime, ...] = (
    Runtime("claude-code", "installed", "~/.claude/CLAUDE.md",
            "CLAUDE_HOME, else CLAUDE_CONFIG_DIR, else ~/.claude", "~/.claude/skills/", True, None),
    Runtime("codex", "installed", "~/.codex/AGENTS.md",
            "CODEX_HOME, else ~/.codex", "~/.codex/skills/", False, 32768),
)


def runtimes_table() -> str:
    """The Markdown table `docs/runtimes.md` carries between its markers."""
    lines = ["| runtime | status | user instructions | home | user skills | follows `@` imports "
             "| project instructions |", "|---|---|---|---|---|---|---|"]
    for r in RUNTIMES:
        limit = f"first {r.project_limit} bytes" if r.project_limit else "no limit known"
        lines.append(f"| {r.id} | {r.status} | `{r.instructions}` | {r.home} | `{r.skills}` "
                     f"| {'yes' if r.imports else 'no'} | {limit} |")
    return "\n".join(lines) + "\n"
