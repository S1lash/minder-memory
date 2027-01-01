#!/usr/bin/env python3
"""The one home of «is this name the engine's, or the owner's».

minder-memory-rebrand: keep-legacy-tokens — the former names in this file are
its subject matter, not a surface that missed a rename.

Why this module exists. Seven walkthroughs of the rename produced defects of one
single shape: a boundary between engine-owned and owner-owned names, drawn one
notch too narrow. By file (a store protected, its declaration not); by pair (a
credential renamed on one side only); by alphabet (an ASCII-only tail); by
prefix (every `ztn-` assumed to be a skill the engine shipped). Each was fixed
where it was found, and each fix then had to be restated in two or three places
and pinned equal to itself by tests.

That is the wrong shape for a rule that decides who owns a name. The rule has one
home now, and every consumer imports it: the rename map, the post-update check,
migrations 031 and 033, the vault seeder and the installer. Nothing restates it.

The questions it answers:

  is_engine_env_name              — is this environment variable the engine's?
  own_name_spans                  — which spans of this text are names the OWNER chose?
  is_engine_legacy_harness_entry  — did the ENGINE ship this harness file?
  is_engine_retired_harness_entry — did it ship this name at a place it left?
  claude_home, codex_home         — which folder is that program's home here?
  is_clone                        — is this folder a clone of the engine?
  in_owner_space                  — is this path the owner's to write, and so to name?
  is_own_lens                     — is this a lens the owner made?
  is_engine_owned_name            — does this token name something the engine owns?
  MOVED, resolve, skill_sources   — which published paths have a new place, and where is
                                    one of them, or a skill's source, in this clone?

The bias throughout is the same and is deliberate: **when a name could be either,
it is the owner's.** Renaming something of theirs produces a path that does not
exist, silently, in the one place they would look for their own files; leaving
one of ours alone produces a stale word. The second is cheap; the first is not.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Mapping

from lib.manifest import (  # dependency-free: the tick sandbox imports this module
    CLASS_SECTIONS as _CLASS_SECTIONS,
    DISCOVERY_REL,
    SKILLS_SOURCE_REL,
    classify,
    most_specific,
    read_section_lite,
)

__all__ = [
    "ENGINE_ENV_NAMES",
    "ENGINE_LEGACY_SKILL_NAMES",
    "ENGINE_LEGACY_HARNESS",
    "ENGINE_RETIRED_HARNESS",
    "ENGINE_RETIRED_RULE_TARGETS",
    "ENGINE_SLUG_TAILS_HYPHEN",
    "ENGINE_SLUG_TAILS_DOT",
    "ENGINE_SLUG_TAILS_UNDERSCORE",
    "ENGINE_EXTENDED_SKILL_TOKENS",
    "ENGINE_EXTENDED_SKILL_SUFFIXES",
    "former_spellings",
    "sync_remote_and_branch",
    "OWNER_DATA_PREFIXES",
    "OWNER_DATA_FILES",
    "OWNER_SPACE_OUTSIDE_BASE",
    "OWNER_FILES_OUTSIDE_BASE",
    "is_engine_env_name",
    "owner_env_names",
    "own_name_spans",
    "is_engine_legacy_harness_entry",
    "is_engine_retired_harness_entry",
    "removable_retired_rule_links",
    "claude_home",
    "default_claude_home",
    "is_clone",
    "engine_global_files",
    "GlobalFilesUnreadable",
    "link_target",
    "path_within",
    "in_owner_space",
    "base_dir_name",
    "is_engine_owned_name",
    "is_engine_path",
    "MOVED",
    "resolve",
    "skill_sources",
    "DISCOVERED_FIRST",
    "is_own_lens",
    "SHIPPED_LENSES",
]

# --------------------------------------------------------------------------- #
# (a) environment variables
# --------------------------------------------------------------------------- #

# Every `ZTN_*` the engine itself ever read, recovered from the tree as it stood
# before the rename. Bare suffixes; the caller supplies the prefix.
ENGINE_ENV_NAMES: tuple[str, ...] = (
    "BASE_PATH",              # longest-first, so `BASE` cannot shadow it
    "BASE",
    "CONCEPT_TYPE_JAVA",
    "DEV",
    "PATH",
    "ROLES_AUTONOMOUS_ACK",
    "ROLES_KEY",
    "SECRET_MASTER_KEY",
    "SYMLINK_REEXEC",
)

_SECRETS_REL = "_system/state/secrets.enc.json"
_ROLES_REL = "_system/roles"
_SECRETS_DECL = re.compile(r"^\s*-\s*([A-Za-z_][\w]*)\s*$")


def owner_env_names(base: Path | None) -> frozenset[str]:
    """Environment names the OWNER has claimed, by declaring or by storing one.

    A name a role declares in its `secrets:` block, or that the credential store
    holds, is theirs — even when it collides with the engine's own list. The
    engine cannot know what a user called their token, and getting this
    backwards costs a role that fails at its next tick naming a variable the
    owner never wrote.
    """
    if base is None:
        return frozenset()
    claimed: set[str] = set()
    store = Path(base) / _SECRETS_REL
    if store.is_file():
        try:
            data = json.loads(store.read_bytes().decode("utf-8"))
            if isinstance(data, dict):
                claimed.update(str(key) for key in data)
        except (OSError, ValueError):
            pass
    roles = Path(base) / _ROLES_REL
    if roles.is_dir():
        for role in sorted(roles.glob("*/role.md")):
            try:
                text = role.read_bytes().decode("utf-8", "replace")
            except OSError:
                continue
            in_block = False
            for line in text.splitlines():
                if re.match(r"^\s*secrets\s*:", line):
                    in_block = True
                    continue
                if not in_block:
                    continue
                hit = _SECRETS_DECL.match(line)
                if hit:
                    claimed.add(hit.group(1))
                elif line.strip():
                    in_block = False
    return frozenset(claimed)


def is_engine_env_name(name: str, base: Path | None = None) -> bool:
    """True only when the engine owns this variable AND the owner has not claimed it."""
    bare = name
    for prefix in ("MINDER_MEMORY_", "MINDER_ZTN_", "ZTN_"):
        if bare.startswith(prefix):
            bare = bare[len(prefix):]
            break
    if bare not in ENGINE_ENV_NAMES:
        return False
    return name not in owner_env_names(base)


# --------------------------------------------------------------------------- #
# (c) the harness home
# --------------------------------------------------------------------------- #

# The legacy skill catalog: every bare name the engine ever shipped as a
# `ztn-<name>` skill, the agent's `ztn-role` among them. It is history, not
# the current skill set — that one is derived from the skill sources a clone
# holds (`check_update`'s skill probe). Two consumers read it: the legacy
# harness map below, which says which `ztn-*` entries in the harness home the
# engine put there, and the 1.0.0 rename and its inversion, which turn
# `ztn-<name>` into `minder-mem-<name>` and back. The harness home lives outside
# the repository, so the manifest's `retired:` rows — which name repository
# paths — cannot speak for what the installer once linked there; the catalog is
# declared, and a bare `ztn-` prefix is no proof of ownership: an owner's own
# `skills/ztn-мой-скилл/` is theirs, and removing it would be the engine
# destroying work it did not write and cannot restore. Every `ztn-<name>` skill
# directory `retired:` names is in it (`check_composition.py`, row
# `legacy-skill-catalog`). Ordered longest-first within a family, so an
# alternation built from it tries `role-add` before `role`.
ENGINE_LEGACY_SKILL_NAMES: tuple[str, ...] = (
    "resolve-clarifications", "regen-constitution", "backfill-concepts",
    "capture-candidate", "agent-lens-add", "check-decision", "check-content",
    "source-add", "agent-lens", "bootstrap", "sync-data", "sync-pull",
    "role-list", "role-edit", "role-add", "role-ask",
    "maintain", "process", "content", "update", "roles", "role", "save", "lint",
)
ENGINE_LEGACY_HARNESS: dict[str, tuple[str, ...]] = {
    "rules": ("ztn.md", "ztn-engine-doctrine.md"),
    "commands": ("ztn-recap.md", "ztn-search.md"),
    "agents": ("ztn-role.md",),
    "skills": tuple("ztn-" + name for name in ENGINE_LEGACY_SKILL_NAMES),
}


def is_engine_legacy_harness_entry(name: str, kind: str) -> bool:
    """Did the ENGINE ship a harness entry under this exact name?

    Exact names only. A prefix test reads an owner's own rule or skill as the
    engine's and deletes it — and unlike a stale word, that is not recoverable
    from anything the engine holds.
    """
    return name in ENGINE_LEGACY_HARNESS.get(kind, ())


# Harness entries the engine shipped under its CURRENT name at a place it does
# not use: six links in `rules/`, a directory Claude Code loads by itself, so
# anything there loads in every session beside the managed block. Each name maps
# to the repository file its link pointed at — what makes a link under that name
# the engine's, whichever clone it points into.
ENGINE_RETIRED_RULE_TARGETS: dict[str, str] = {
    "minder-memory.md": "integrations/claude-code/built/rules/minder-memory.md",
    "constitution-capture.md": "zettelkasten/_system/docs/constitution-capture.md",
    "communication-baseline.md": "zettelkasten/_system/docs/communication-baseline.md",
    "advisory-baseline.md": "zettelkasten/_system/docs/advisory-baseline.md",
    "constitution-core.md": "zettelkasten/_system/views/constitution-core.md",
    "minder-memory-engine-doctrine.md": "zettelkasten/_system/docs/ENGINE_DOCTRINE.md",
}
ENGINE_RETIRED_HARNESS: dict[str, tuple[str, ...]] = {
    "rules": tuple(ENGINE_RETIRED_RULE_TARGETS),
}


def is_engine_retired_harness_entry(name: str, kind: str) -> bool:
    """Did the engine ship this exact name at a harness place it no longer uses?

    The name alone does not make an entry removable — `rules/constitution-core.md`
    can be the owner's own file; `removable_retired_rule_links` adds the rest.
    """
    return name in ENGINE_RETIRED_HARNESS.get(kind, ())


def claude_home(env: Mapping[str, str] | None = None) -> Path:
    """The Claude Code home: `CLAUDE_HOME`, else `CLAUDE_CONFIG_DIR`, else `~/.claude`.

    Claude Code itself reads the second; the first is this engine's own override and wins.
    An empty variable names nothing.
    """
    env = os.environ if env is None else env
    named = env.get("CLAUDE_HOME") or env.get("CLAUDE_CONFIG_DIR")
    return Path(os.path.abspath(named)) if named else default_claude_home(env)


def default_claude_home(env: Mapping[str, str] | None = None) -> Path:
    """`~/.claude`, where `~` is what Claude Code reads it as on this platform."""
    return _user_folder(os.environ if env is None else env) / ".claude"


def codex_home(env: Mapping[str, str] | None = None) -> Path:
    """The Codex home: `CODEX_HOME`, else `~/.codex`. An empty variable names nothing."""
    env = os.environ if env is None else env
    named = env.get("CODEX_HOME")
    return Path(os.path.abspath(named)) if named else _user_folder(env) / ".codex"


def _user_folder(env: Mapping[str, str]) -> Path:
    user = env.get("USERPROFILE" if os.name == "nt" else "HOME") or os.path.expanduser("~")
    return Path(os.path.abspath(user))


# In the git folder of the maintainer's clone of the skeleton, written by `publish.py`: a clone that
# holds it is where releases are made, and the installer does not wire it.
RELEASE_CLONE_MARKER = "info/minder-release-clone"

_INSTALLER_RELS = ("integrations/claude-code/install.sh", "scripts/install/cli.py")
_TABLES_REL = "scripts/install/tables.py"


def is_clone(root: Path) -> bool:
    """Is this folder a clone of the engine, of whichever release?"""
    return (root / ".engine-manifest.yml").is_file() and any(
        (root / rel).is_file() for rel in _INSTALLER_RELS)


class GlobalFilesUnreadable(Exception):
    """The installer's global-files table could not be read — never read as «none»."""


def engine_global_files(root: Path) -> list[tuple[str, str]]:
    """The global files the installer of the engine at `root` links and imports.

    Read from `GLOBAL_FILES` in its `scripts/install/tables.py` — the one list; the
    links, the managed block and the post-update check all follow from it. Each item
    is (link name, source path under the repository). Fails closed: a table that is
    missing, broken or empty raises `GlobalFilesUnreadable`, because a check that read
    «no global files» would pass with every one of them absent.
    """
    import runpy  # noqa: PLC0415
    tables = Path(root) / _TABLES_REL
    try:
        rows = [(row.name, row.source) for row in runpy.run_path(str(tables))["GLOBAL_FILES"]]
    except Exception as exc:  # noqa: BLE001 — whatever is wrong with that file, it was not read
        raise GlobalFilesUnreadable(f"cannot read the global files from {tables}: {exc!r}") from exc
    if not rows:
        raise GlobalFilesUnreadable(f"GLOBAL_FILES in {tables} has no rows")
    return rows


def link_target(link: Path) -> Path | None:
    """Where a symlink points, made absolute against the link's own directory."""
    try:
        raw = os.readlink(link)
    except OSError:
        return None
    target = Path(raw) if os.path.isabs(raw) else link.parent / raw
    return Path(os.path.normpath(target))


def path_within(target: Path, root: Path) -> bool:
    """`target` lies in `root`, whichever spelling each was recorded through.

    A link may name the repository through an alias, `/var` for `/private/var`,
    or a relative path; all of them are the same tree.
    """
    for base in {root, root.resolve()}:
        for path in {target, target.resolve()}:
            if path == base or base in path.parents:
                return True
    return False


def _engine_file_of_a_clone(entry: Path, target: Path) -> bool:
    """Is `target` the file the engine linked under this name, in some clone?

    The path alone proves nothing — an unrelated tree can hold the same relative
    path. A live target counts only when the tree around it is a clone of the
    engine (its manifest and installer are there). A dangling target can no
    longer be checked and holds nothing, so the name and the path are enough.
    """
    suffix = ENGINE_RETIRED_RULE_TARGETS[entry.name]
    posix = target.as_posix()
    if not posix.endswith("/" + suffix):
        return False
    if not entry.exists():
        return True
    return is_clone(Path(posix[: -len(suffix) - 1]))


def removable_retired_rule_links(home: Path, repo: Path) -> list[Path]:
    """The `rules/` entries the engine's installer removes, whichever clone runs it.

    A retired name and a symlink — and a target that is the engine's: inside
    the running clone however its path is spelled, or the very file the engine
    linked under that name in another clone (a live one verified as a clone, a
    deleted one by its name and path). Two clones on
    one machine therefore converge on whichever installed last, and a clone
    that is gone leaves nothing behind. An owner's own file under a retired
    name, or a link of that name to anything else, is not the engine's. The
    installer and the post-update check decide
    by this one function.
    """
    rules = home / "rules"
    if not rules.is_dir():
        return []
    found: list[Path] = []
    for entry in sorted(rules.iterdir()):
        if not entry.is_symlink() or not is_engine_retired_harness_entry(entry.name, "rules"):
            continue
        target = link_target(entry)
        if target is None:
            continue
        if path_within(target, repo) or _engine_file_of_a_clone(entry, target):
            found.append(entry)
    return found


# --------------------------------------------------------------------------- #
# (b) the owner's own names, in running text
# --------------------------------------------------------------------------- #

# `minder-ztn` joined by `-` OR `_` to a tail in any script. The lookbehind is
# what separates a NAME from a slug: a name starts a token, while
# `20260519-reflection-minder-ztn-origin-story` is a note's own slug with the
# product named inside it, and that one moves with the product.
_OWN_SLUG_RE = re.compile(r"(?i)(?<![\w-])minder[-_.]?ztn[-_.][^\W_][\w-]*")
# Tails the ENGINE owns — SEPARATELY per separator, because the two are
# different kinds of thing, and one list serving both was wrong in the expensive
# direction. A hyphen form is a repository or project identifier, and the engine
# has exactly one: `minder-ztn-platform`, its retired project id. An underscore
# form is how the engine writes python identifiers and config keys, and an
# owner's folder name is indistinguishable from one by shape alone —
# `minder_ztn_ivanov` against `minder_ztn_session`.
#
# Applying the underscore list to hyphens meant `~/minder-ztn-env`, an ordinary
# owner folder, was rewritten to `~/minder-memory-env` — and since the engine
# renaming its own slug is not damage, it left no trace anywhere for the owner
# to find.
#
# Derived from the tree as it stood BEFORE the rename (`git grep -oE
# 'minder[-_]ztn[-_][A-Za-z0-9][A-Za-z0-9_-]*'` over the engine paths), which is
# the only place these forms ever lived: hyphen gave `mcp`, `skeleton` and the
# `backup-` prefix, none of which the engine needs renamed — `minder-ztn-mcp`
# survives on purpose in the manifest's `retired:` row, and the backup directory
# is matched by name in `is_engine_owned_name`. `test_ownership.py` re-derives
# the underscore side from the shipped tree and fails when a new one appears.
ENGINE_SLUG_TAILS_HYPHEN = frozenset({"platform"})
# A DOT tail is a file extension or a suffix an owner appends — `~/minder-ztn.bak`,
# `~/minder-ztn.2024` are theirs. The engine has three of its own, from the same
# pre-rename grep: the repository URL suffix, the dashboard file, and a template.
ENGINE_SLUG_TAILS_DOT = frozenset({"git", "md", "template"})
ENGINE_SLUG_TAILS_UNDERSCORE = frozenset({
    "platform", "session", "constitution", "env", "deploy_key", "rebrand",
})
# Any `ZTN_` name at all — no `[A-Z]` anchor after the underscore, because
# `ZTN_2FA_SECRET` and `ZTN_Telegram_Token` are names people really write.
# Which of these the engine owns is decided by `is_engine_env_name`, not here.
_ENV_CANDIDATE_RE = re.compile(r"(?<![\w-])ZTN_\w+")
# `ztn-<skill>-<tail>`: the skill rules stop at a word boundary, so a skill name
# with something of the owner's glued on falls through to the generic `ztn-`
# rule and gets the product spliced into the middle of a name they chose.
_SKILLISH_RE = re.compile(r"(?<![\w-])ztn-([\w-]+)")
# `ztn-roles-<suffix>` is the roles tick's own temp-directory prefix, generated
# at run time and never written down, so it is matched by its HEAD. The three
# skills retired before 1.0.0 are never a head an owner extended: the rename
# turns `ztn-<one of them>-<anything>` into the skill's new name by a rule of
# its own (migration 032), and a shipped migration's output does not move.
_SKILLISH_EXCLUDE = frozenset({"roles", "backfill-concepts", "check-content", "sync-pull"})
# The engine's own forms that extend a skill name. Everything else shaped like
# one is the owner's — whatever alphabet it is in.
#
# The earlier rule claimed only non-ASCII tails, which made the answer depend on
# what alphabet a user's name happens to use: `ztn-process-иванов` was kept and
# `ztn-process-ivanov` was renamed. Latin-named users are the majority, so the
# rule was wrong for most of the people it exists to protect.
#
# Derived by grepping the shipped tree for what a skill-extending engine name
# looks like today (`minder-mem-<skill>-<tail>` / `minder-memory-<skill>-<tail>`)
# and mapping it back. `test_ownership.py` re-runs that derivation and fails when
# a new engine form appears unlisted, so the list cannot go stale in silence.
ENGINE_EXTENDED_SKILL_SUFFIXES: tuple[str, ...] = (
    "-skill",          # the quick-reference card ids: `ztn-<skill>-skill`
)
ENGINE_EXTENDED_SKILL_TOKENS: tuple[str, ...] = (
    # A note slug in which `update` is the English word and not the skill. It
    # names the product, so it moves with the product.
    "ztn-update-distribution-mechanism",
)


def own_name_spans(text: str, base: Path | None = None) -> list[tuple[int, int]]:
    """Every span of `text` that is a name the OWNER chose. Non-overlapping, in order."""
    spans: list[tuple[int, int]] = []
    for match in _OWN_SLUG_RE.finditer(text):
        token = match.group(0)
        pieces = re.split(r"([-_.])", token, maxsplit=4)
        separator, tail = pieces[3], pieces[4].lower()
        engine_tails = {"-": ENGINE_SLUG_TAILS_HYPHEN,
                        "_": ENGINE_SLUG_TAILS_UNDERSCORE,
                        ".": ENGINE_SLUG_TAILS_DOT}[separator]
        if tail in engine_tails:
            continue
        # `MINDER_ZTN_BASE` is the engine's own environment variable wearing the
        # same shape. The env question answers it — in one place, as everything
        # about ownership now is.
        if is_engine_env_name(token.upper().replace("-", "_"), base):
            continue
        spans.append(match.span())
    for match in _ENV_CANDIDATE_RE.finditer(text):
        if not is_engine_env_name(match.group(0), base):
            spans.append(match.span())
    for match in _SKILLISH_RE.finditer(text):
        tail = match.group(1)
        if tail in ENGINE_LEGACY_SKILL_NAMES:
            continue                      # the skill itself — the engine's
        token = match.group(0)
        if token in ENGINE_EXTENDED_SKILL_TOKENS:
            continue
        if token.endswith(ENGINE_EXTENDED_SKILL_SUFFIXES):
            continue
        parts = tail.split("-")
        for length in range(len(parts) - 1, 0, -1):
            head = "-".join(parts[:length])
            if head not in ENGINE_LEGACY_SKILL_NAMES or head in _SKILLISH_EXCLUDE:
                continue
            spans.append(match.span())
            break
    spans.sort()
    merged: list[tuple[int, int]] = []
    for start, end in spans:
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


# --------------------------------------------------------------------------- #
# (b2) what a name USED to be called
# --------------------------------------------------------------------------- #

# Every shape the 1.0.0 map could turn an owner's name into. Both the single
# form and the doubled one it produced by splicing the product into the middle,
# in the hyphen and the underscore spelling.
# Both separators are captured, because they need not be the same one. A real
# clone carried `minder-ztn_ивaнов`; 1.0.0's underscore rule fired inside it and
# left `minder-minder_memory_ивaнов` — a hyphen in front, underscores behind.
# Rebuilding it with a single separator produces a name that never existed, the
# lookup fails, and the finding is dropped in silence.
_DAMAGED_FORMS = (
    re.compile(r"^minder([-_.])minder([-_.])memory([-_.])(.+)$"),
    re.compile(r"^minder([-_.])()memory([-_.])(.+)$"),
)


def former_spellings(token: str) -> list[str]:
    """What this token could have been called before the rename, best first.

    One home for the inversion. The damage check and migration 033 both need to
    ask «what did this used to say», and a second regex set answering it beside
    the map's is exactly the drift this module exists to remove. The candidates
    are proposed here; what decides between them is the pre-rename text itself,
    which is the only authority that cannot be wrong.
    """
    out: list[str] = []
    for pattern in _DAMAGED_FORMS:
        hit = pattern.match(token)
        if not hit:
            continue
        lead, inner, tail = hit.group(1), hit.group(3), hit.group(4)
        out.append("minder" + lead + "ztn" + inner + tail)
        # `minder-memory-process-иванов` came from `ztn-process-иванов`: the map
        # rewrote a skill name the owner had extended, not the product slug.
        head = re.split(r"[-_.]", tail)[0]
        if head in ENGINE_LEGACY_SKILL_NAMES:
            out.append("ztn" + inner + tail)
        break
    seen: set[str] = set()
    return [c for c in out if not (c in seen or seen.add(c))]


# --------------------------------------------------------------------------- #
# (d) + (e) paths
# --------------------------------------------------------------------------- #

# The owner-data classes. They join the manifest's entries as candidates of one
# precedence rule (`lib.manifest.most_specific`), so the two answers to «whose
# file is this» cannot drift apart.
OWNER_DATA_PREFIXES: tuple[str, ...] = (
    "zettelkasten/_records/",
    "zettelkasten/1_projects/",
    "zettelkasten/2_areas/",
    "zettelkasten/3_resources/",
    "zettelkasten/4_archive/",
    "zettelkasten/5_meta/mocs/",
    "zettelkasten/6_posts/",
    "zettelkasten/0_constitution/axiom/",
    "zettelkasten/0_constitution/principle/",
    "zettelkasten/0_constitution/rule/",
    "zettelkasten/_system/roles/",
    "zettelkasten/_system/state/",
    "zettelkasten/.obsidian/",
)
OWNER_DATA_FILES: tuple[str, ...] = (
    "zettelkasten/_system/SOUL.md",
    "zettelkasten/_system/TASKS.md",
    "zettelkasten/_system/CALENDAR.md",
    "zettelkasten/_system/POSTS.md",
    "zettelkasten/_system/registries/TAGS.md",
    "zettelkasten/_system/registries/SOURCES.md",
    "zettelkasten/_system/registries/AUDIENCES.md",
    "zettelkasten/_system/registries/DOMAINS.md",
    "zettelkasten/_system/registries/CONCEPTS.md",
    "zettelkasten/minder-memory.md",
)

# Owner space beside the base, at the repository root. `upstream-notes/` holds
# the contribution notes a user's agent drafts when it meets an engine defect,
# instead of editing the engine: the user reads them and forwards them upstream.
# The engine never ships, syncs or retires anything under it, and it is never
# read by process: no pipeline takes it as data. A tick neither stages it nor
# reports it as engine drift — the scheduler's classifier gives it a label of
# its own. Checks that read owner space (the post-update name-damage check)
# read it like any other owner file. `AGENTS.local.md` holds this clone's own
# instructions beside the engine's `AGENTS.md`, under the same terms. Outside the
# base nothing is the owner's unless one of these two declares it.
OWNER_SPACE_OUTSIDE_BASE: tuple[str, ...] = (
    "upstream-notes/",
)
OWNER_FILES_OUTSIDE_BASE: tuple[str, ...] = (
    "AGENTS.local.md",
)

BASE_PREFIX = "zettelkasten/"

# Every lens a release ever carried, and the status it ships with. Append-only: an
# id that left would turn a user's copy of that lens into one they made. A lens
# folder that is not here is the owner's, so a new shipped lens joins this list
# with its folder and its registry row; the `lenses` row of check_composition.py
# is red until it does.
#
# `draft` is for a lens whose data comes from a collector the engine does not
# ship: over an absent source it costs a model call on every scheduled run and
# finds nothing. A lens is not a draft because it reads private notes: what it
# proposes waits for the owner anyway.
SHIPPED_LENSES: dict[str, str] = {
    "cognitive-model": "active", "content-synthesis": "active", "cross-domain-bridge": "active",
    "decision-review": "active", "energy-pattern": "active", "global-navigator": "active",
    "knowledge-emergence": "active", "opportunity": "active", "stalled-thread": "active",
    "stated-vs-lived": "active", "weekly-insights": "active",
    # health collector
    "biometric-anomaly-narrator": "draft", "biometric-cross-domain": "draft",
    "biometric-life-synthesis": "draft", "training-load-trend": "draft",
    # computer-usage collector
    "time-allocation": "draft",
}
LENSES_PREFIX = BASE_PREFIX + "_system/registries/lenses/"

# The file that marks a top-level directory as THE base. The directory's name is
# the owner's choice, so it is found, never assumed.
_BASE_MARKER = ("_system", "scripts", "roles_run.py")


def base_dir_name(repo_root: Path) -> str:
    """The base directory's name in this repository — the one Python home of it.

    The single non-hidden top-level directory holding `_system/scripts/roles_run.py`;
    none, or more than one, gives `zettelkasten`. It is exactly the loop the tick
    scripts run in bash (`for d in */` in `scheduler/stage.sh`), so a tick's shell
    and Python halves always name the same base: where stage.sh files its note,
    the classifier stages.
    """
    found: list[str] = []
    try:
        children = sorted(Path(repo_root).iterdir(), key=lambda p: p.name)
    except OSError:
        return BASE_PREFIX.rstrip("/")
    for child in children:
        if child.name.startswith("."):
            continue
        # A directory that cannot be read is not a candidate — bash's `[ -f ]`
        # is simply false there. Python 3.9's `is_dir` / `is_file` raise
        # PermissionError instead of answering False, so the error is the answer.
        try:
            if child.is_dir() and child.joinpath(*_BASE_MARKER).is_file():
                found.append(child.name)
        except OSError:
            continue
    return found[0] if len(found) == 1 else BASE_PREFIX.rstrip("/")

# The class the owner-data prefixes and files carry among the candidates. It
# gives the same answer as `exclude:`, so the two agree at equal specificity.
_OWNER = "owner"
_OWNER_CLASSES = frozenset({_OWNER, "exclude"})

_MANIFEST_CACHE: dict[str, dict[str, tuple[str, ...]]] = {}


def _manifest_sections(root: Path | None) -> dict[str, tuple[str, ...]]:
    """The classifying sections of `.engine-manifest.yml`, or empty ones."""
    empty: dict[str, tuple[str, ...]] = {section: () for section in _CLASS_SECTIONS}
    if root is None:
        return empty
    key = str(root)
    if key in _MANIFEST_CACHE:
        return _MANIFEST_CACHE[key]
    manifest = Path(root) / ".engine-manifest.yml"
    sections = empty
    if manifest.is_file():
        try:
            sections = {section: tuple(read_section_lite(manifest, section))
                        for section in _CLASS_SECTIONS}
        except Exception:  # noqa: BLE001 — an unreadable manifest is the sync's problem, not ours
            sections = empty
    _MANIFEST_CACHE[key] = sections
    return sections


def _same_answer(a: str, b: str) -> bool:
    return a == b or (a in _OWNER_CLASSES and b in _OWNER_CLASSES)


def is_own_lens(rel: str) -> bool:
    """Is this path a lens folder the owner made, or something in one?

    A name that begins with `_` is the engine's: what the lenses share."""
    if not rel.startswith(LENSES_PREFIX):
        return False
    name, inside, _ = rel[len(LENSES_PREFIX):].partition("/")
    is_folder = bool(inside) or "." not in name
    return bool(name) and is_folder and not name.startswith((".", "_")) and name not in SHIPPED_LENSES


def in_owner_space(rel: str, root: Path | None = None) -> bool:
    """Is this path the owner's to write, and therefore theirs to name?

    One precedence rule decides it — the manifest's (`lib.manifest`): every
    `engine:` / `template:` / `exclude:` entry and every owner-data prefix and
    file covering the path is a candidate, and the most specific wins. An
    `exclude:` entry and an owner-data class are both the owner's; an `engine:`
    or `template:` entry is the engine's. An owner-data class and an engine or
    template entry at equal specificity raise `ManifestTieError`: two answers of
    equal weight to «whose is this» are a defect, not a coin toss.

    A file the manifest explicitly declares engine or template is the engine's
    even under an owner prefix — a declaration is not a name «that could be
    either», so the owner-wins bias does not reach it. The one exception is a lens
    of the owner's own (`is_own_lens`): it stands among the engine's lenses.
    """
    if is_own_lens(rel):
        return True
    sections = _manifest_sections(root)
    candidates = [(section, entry) for section in _CLASS_SECTIONS
                  for entry in sections[section]]
    candidates += [(_OWNER, prefix) for prefix in OWNER_DATA_PREFIXES]
    candidates += [(_OWNER, name) for name in OWNER_DATA_FILES]
    candidates += [(_OWNER, prefix) for prefix in OWNER_SPACE_OUTSIDE_BASE]
    candidates += [(_OWNER, name) for name in OWNER_FILES_OUTSIDE_BASE]
    found = most_specific(rel, candidates, same_class=_same_answer)
    if found is not None:
        return found[0] in _OWNER_CLASSES
    # Inside the BASE, what the engine does not ship is the owner's. The engine
    # writes only what it declares, so a path under the base that the manifest
    # neither ships nor excludes was put there by them — a folder of notes the
    # engine has no name for, or a file left behind when a directory it shipped
    # was retired and kept for exactly that reason.
    #
    # Only inside the base, and only when the manifest could actually be read:
    # an empty engine list means «unknown», and unknown must not turn the whole
    # tree into owner space.
    return bool(sections["engine"]) and rel.startswith(BASE_PREFIX)


def is_engine_path(rel: str, root: Path | None = None) -> bool:
    """Does the manifest ship this path as engine?

    `rel` may name a directory without its trailing `/` —
    `integrations/minder-memory-mcp` — so it is asked both as a file and as a
    directory.
    """
    if is_own_lens(rel):
        return False
    sections = _manifest_sections(root)
    for form in (rel, rel.rstrip("/") + "/"):
        found = classify(form, sections)
        if found is not None and found[0] == "engine":
            return True
    return False


# --------------------------------------------------------------------------- #
# (f) published paths with a new place
# --------------------------------------------------------------------------- #

# Old name → the place of its content. A link in somebody's home or the loader line of a
# saved schedule holds an old name, and no release can change either, so each one keeps
# answering with the full text: a link in the source, a real file in a release
# (`check_composition.py`, row `moved-forwarders`). The table is closed: a skill or a prompt
# that never had an old name gets none. One row per line; `check_retirements.py` compares
# the rows with the ones the history held, and a row goes only with a decision that names it.
MOVED: dict[str, str] = {
    "integrations/claude-code/skills/minder-mem-agent-lens": "integrations/skills/minder-mem-agent-lens",
    "integrations/claude-code/skills/minder-mem-agent-lens-add": "integrations/skills/minder-mem-agent-lens-add",
    "integrations/claude-code/skills/minder-mem-bootstrap": "integrations/skills/minder-mem-bootstrap",
    "integrations/claude-code/skills/minder-mem-capture-candidate": "integrations/skills/minder-mem-capture-candidate",
    "integrations/claude-code/skills/minder-mem-check-decision": "integrations/skills/minder-mem-check-decision",
    "integrations/claude-code/skills/minder-mem-content": "integrations/skills/minder-mem-content",
    "integrations/claude-code/skills/minder-mem-lint": "integrations/skills/minder-mem-lint",
    "integrations/claude-code/skills/minder-mem-maintain": "integrations/skills/minder-mem-maintain",
    "integrations/claude-code/skills/minder-mem-person-add": "integrations/skills/minder-mem-person-add",
    "integrations/claude-code/skills/minder-mem-process": "integrations/skills/minder-mem-process",
    "integrations/claude-code/skills/minder-mem-regen-constitution": "integrations/skills/minder-mem-regen-constitution",
    "integrations/claude-code/skills/minder-mem-resolve-clarifications": "integrations/skills/minder-mem-resolve-clarifications",
    "integrations/claude-code/skills/minder-mem-role-add": "integrations/skills/minder-mem-role-add",
    "integrations/claude-code/skills/minder-mem-role-ask": "integrations/skills/minder-mem-role-ask",
    "integrations/claude-code/skills/minder-mem-role-edit": "integrations/skills/minder-mem-role-edit",
    "integrations/claude-code/skills/minder-mem-role-list": "integrations/skills/minder-mem-role-list",
    "integrations/claude-code/skills/minder-mem-roles": "integrations/skills/minder-mem-roles",
    "integrations/claude-code/skills/minder-mem-save": "integrations/skills/minder-mem-save",
    "integrations/claude-code/skills/minder-mem-source-add": "integrations/skills/minder-mem-source-add",
    "integrations/claude-code/skills/minder-mem-sync-data": "integrations/skills/minder-mem-sync-data",
    "integrations/claude-code/skills/minder-mem-update": "integrations/skills/minder-mem-update",
    "integrations/claude-code/scheduler-prompts/README.md": "integrations/scheduler/README.md",
    "integrations/claude-code/scheduler-prompts/agent-lens-nightly.md": "integrations/scheduler/agent-lens-nightly.md",
    "integrations/claude-code/scheduler-prompts/content-tick.md": "integrations/scheduler/content-tick.md",
    "integrations/claude-code/scheduler-prompts/lint-nightly.md": "integrations/scheduler/lint-nightly.md",
    "integrations/claude-code/scheduler-prompts/process-scheduled.md": "integrations/scheduler/process-scheduled.md",
    "integrations/claude-code/scheduler-prompts/roles-nightly.md": "integrations/scheduler/roles-nightly.md",
}


def resolve(root: Path, rel: str) -> str:
    """Where a path of a moved skill or prompt is in this clone, spelled either way.

    The new place when it is there, else the old one: an update run by an older text leaves
    a clone that holds only the old names, and texts of the release name the new ones. Any
    other path, and one that is at neither place, comes back as it was given.
    """
    for old, new in MOVED.items():
        for name in (old, new):
            if rel == name or rel.startswith(name + "/"):
                tail = rel[len(name):]
                return next((place + tail for place in (new, old)
                             if (Path(root) / (place + tail)).exists()), rel)
    return rel


def skill_folders() -> list[str]:
    """The folders that hold the sources of the engine's skills, the new one first."""
    return [SKILLS_SOURCE_REL, *dict.fromkeys(
        old.rpartition("/")[0] for old, new in MOVED.items()
        if new.startswith(SKILLS_SOURCE_REL + "/"))]


# The skills without an old name that take the place of something older. An update run by a text
# that does not know `integrations/skills/` brings them as discovery entries alone, real folders
# with the whole skill. The names are closed: any other entry there may be the owner's.
DISCOVERED_FIRST: tuple[str, ...] = tuple(
    f"{DISCOVERY_REL}/{name}" for name in ("minder-mem-recap", "minder-mem-search"))


def skill_sources(root: Path) -> dict[str, list[str]]:
    """Skill → the folders in this clone that hold its source, the new place first. A clone
    whose update has not finished may hold some of them, or all, at the other one only."""
    found: dict[str, list[str]] = {}
    for folder in skill_folders():
        here = Path(root) / folder
        for path in sorted(here.iterdir()) if here.is_dir() else []:
            if path.is_dir() and not path.name.startswith((".", "__")):
                found.setdefault(path.name, []).append(f"{folder}/{path.name}")
    for rel in DISCOVERED_FIRST:
        if (Path(root) / rel).is_dir():
            found.setdefault(rel.rpartition("/")[2], []).append(rel)
    return dict(sorted(found.items()))


# The harness migration's own backup directory. Named by construction rather
# than by suffix, because it is a directory the ENGINE creates outside the
# repository, where no manifest can speak for it.
_ENGINE_BACKUP = re.compile(r"\.minder[-_](?:ztn|memory)-backup-")


def _git(repo_root: Path, *args: str) -> "subprocess.CompletedProcess":
    import subprocess  # noqa: PLC0415 — only the remote question needs a subprocess
    return subprocess.run(["git", "-C", str(repo_root), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def _renamed_url(url: str) -> str | None:
    """The same URL with its last path segment renamed, or None when it is not the old name."""
    stripped = url.rstrip("/")
    for sep in ("/", ":"):
        head, sep_found, last = stripped.rpartition(sep)
        if not sep_found:
            continue
        if last.lower() == "minder-ztn":
            return head + sep + "minder-memory"
        if last.lower() == "minder-ztn.git":
            return head + sep + "minder-memory.git"
        break
    return None


def sync_remote_and_branch(repo_root: Path) -> tuple[str | None, str]:
    """The remote and branch the ENGINE syncs from — whose remote is ours.

    An ownership question like the rest of this module, and it has to have one
    answer: the harness migration repoints exactly this remote and no other,
    and the retirement step reads exactly this remote's history to decide
    whether the engine ever shipped a file. Two answers to it would let one step
    protect what the other deletes.

    The sync exports what it was invoked with (`ENGINE_SYNC_REMOTE`,
    `ENGINE_SYNC_BRANCH`) so anything it runs follows the same pair — a fork, a
    release branch, a remote not called `upstream`. Outside a sync: `upstream`
    if it exists, else the single remote whose URL names the skeleton. Several
    qualifying remotes means an owner with a fork and a mirror, and guessing
    between them would repoint one of theirs.
    """
    import os as _os  # noqa: PLC0415
    remote = _os.environ.get("ENGINE_SYNC_REMOTE", "").strip() or None
    branch = _os.environ.get("ENGINE_SYNC_BRANCH", "").strip() or None
    names = _git(repo_root, "remote").stdout.split()
    if remote is None:
        if "upstream" in names:
            remote = "upstream"
        else:
            qualifying = []
            for name in names:
                url = _git(repo_root, "remote", "get-url", name).stdout.strip()
                tail = url.rstrip("/").rstrip(".git").rsplit("/", 1)[-1].rsplit(":", 1)[-1]
                if _renamed_url(url) or tail.lower() == "minder-memory":
                    qualifying.append(name)
            if len(qualifying) == 1:
                remote = qualifying[0]
    if remote is None:
        return None, branch or "main"
    if branch is None:
        head = _git(repo_root, "symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD")
        branch = head.stdout.strip().split("/", 1)[-1] if head.returncode == 0 and head.stdout.strip() else "main"
    return remote, branch


def is_engine_owned_name(token: str, root: Path | None = None) -> bool:
    """Does this token name something the ENGINE owns?

    Not a word list of suffixes. `minder-memory-mcp` is an engine directory when
    it IS one — `integrations/minder-memory-mcp` in this repository — and is the
    owner's when they wrote `~/repos/minder-memory-mcp` in a note. The full path
    decides, never the tail on its own.
    """
    if _ENGINE_BACKUP.search(token):
        return True
    candidate = token.strip().strip("\"'`,;")
    if candidate.startswith(("~/", "./", "/")):
        return False   # an absolute or home-relative path is not a repository path
    return is_engine_path(candidate, root)
