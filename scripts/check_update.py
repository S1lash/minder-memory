#!/usr/bin/env python3
"""Post-update self-check — prove from the filesystem what the update should have done.

minder-memory-rebrand: keep-legacy-tokens — the former names in this file are
what it looks FOR. They are the check's subject, not a surface that missed a
rename, which is why this file is also on every allowed-residue list.

Why this exists as a script and not as prose in a skill. What an update gets
wrong is usually an ABSENCE — a rule that stopped loading, a skill nothing
resolves, a link pointing at a name that no longer exists. Nothing in the tree
announces an absence, and every artefact still looks correct. So the proof has
to be gathered deliberately, by the same run that made the change, and it has
to be the same proof every time: a probe described in a prompt is a probe that
drifts, and one whose literals must survive a rename cannot live in a file the
rename rewrites.

Each probe answers one question and reports `{probe, status, evidence}`:

  ok    — the answer is what it must be
  fail  — it is not, and that is actionable
  warn  — it is not, and a later step closes it (the evidence names which);
          reported every run, never a failed update
  skip  — the question could not be asked here (no remote ref fetched, no
          harness home, no roles configured). A skip is never a pass in
          disguise: it says so, with the reason.

Exit codes: 0 no probe failed (ok, warn or skipped) · 1 at least one failed ·
2 the check could not run at all (not a repository, no `integrations/VERSION`).

Usage:
  python3 scripts/check_update.py
  python3 scripts/check_update.py --json
  python3 scripts/check_update.py --remote upstream --branch main --before HEAD~1
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import time
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import retire_paths  # noqa: E402
from install import ancestors  # noqa: E402
from lib import landing, ownership  # noqa: E402
from lib import retired_docs  # noqa: E402
from lib import spec_sections  # noqa: E402
from lib.manifest import (  # noqa: E402
    SKILLS_SOURCE_REL,
    TEXT_SUFFIXES,
    ManifestTieError,
    classify,
    is_authoring_tree,
    is_build_artifact,
    read_section_lite,
)
from lib.portable import configure_std_streams  # noqa: E402

# --------------------------------------------------------------------------- #
# What the update must have produced
# --------------------------------------------------------------------------- #

LEGACY_TOKEN = "ztn"
LEGACY_MARKER = "MINDER-ZTN"
CURRENT_MARKER = "MINDER-MEMORY BEGIN"

# The skills an update must leave linked are the ones this clone ships: one
# directory per skill under `SKILLS_SOURCE_REL`, every one of which the
# installer links into the harness home. Derived, never counted — a count is
# wrong the day a release adds or retires a skill, and it stays silent when one
# link is missing and a foreign one makes up the number.
SKILL_PREFIX = "minder-mem-"

# What must stand in the Claude Code home, and whether it does, is the installer's own
# answer (`install.sh check`): content and targets, by the same tables it wires from.
# The engine doctrine is not part of it: it loads inside the repository only, and
# nothing of the engine's belongs in `rules/` (see `probe_rules_dir_clean`).
HOT_DIR = "minder-memory"
_ENGINE_ROOT = Path(__file__).resolve().parents[1]
INSTALLER_CLI = "scripts/install/cli.py"
INSTALL_COMMAND = "bash integrations/claude-code/install.sh"

HARNESS_SUBDIRS: tuple[str, ...] = ("skills", "rules", HOT_DIR, "commands", "agents")

VERSION_FILE = "integrations/VERSION"
DASHBOARD = "zettelkasten/minder-memory.md"
LEGACY_DASHBOARD = "zettelkasten/minder-ztn.md"
LEDGER = ".engine-migrations.jsonl"
CLARIFICATIONS = "zettelkasten/_system/state/CLARIFICATIONS.md"
SECRETS = "zettelkasten/_system/state/secrets.enc.json"
ROLES_RUNNER = "zettelkasten/_system/scripts/roles_run.py"
ROLES_DIR = "zettelkasten/_system/roles"
BASE_DIR = "zettelkasten"

# The author canon. It ships read-only: the engine's own rules for changing the
# engine, overwritten by every update. A clone on an old update route can lack
# it — the route lands no engine entry its manifest adds (the declared gap class
# `new-engine-entries`; the update that reads the upstream manifest closes it).
DEV_DIR = "dev"
DEV_GAP_CLASS = "new-engine-entries"
CANON_CHECK = "scripts/check_canon.py"
CANON_CHECK_TIMEOUT = 600

# The one place `_sources/` legitimately moves on an update: the template the
# engine ships there. Anything else under it is the owner's recording.
SOURCES_ROOT = "zettelkasten/_sources"
SOURCES_ENGINE_PREFIX = "zettelkasten/_sources/inbox/describe-me/"

# The exclusion set of `docs/upgrade-1.0.0.md` row 7 — the places where the
# former name is the subject of the line and is meant to stay. Kept here as
# data so the checklist and the check cannot drift into two different answers.
RESIDUE_EXCLUDE: tuple[str, ...] = (
    ":!zettelkasten/_sources",
    ":!docs/CHANGELOG.md",
    # The decision log records the rename itself (ADR-029). It is kept at both
    # paths: `dev/decisions.md` is where it lives, and a clone that ran
    # "[m] migrations only" or kept a local copy still holds the former path.
    ":!dev/decisions.md",
    ":!zettelkasten/5_meta/DECISION_LOG.md",
    ":!scripts/migrations",
    ":!scripts/check_update.py",
    ":!zettelkasten/_system/scripts/tests",
    ":!integrations/claude-code/rules/minder-memory.md",
    ":!.engine-manifest.yml",
    ":!integrations/obsidian/seed.sh",
    ":!platform",
    ":!docs/upgrade-1.0.0.md",
    ":!zettelkasten/5_meta/help/CHANGELOG.md",
    # The queue is where the engine RAISES a former name with the owner — an
    # item that quotes one is the mechanism working, not a surface that missed
    # a rename.
    ":!zettelkasten/_system/state/CLARIFICATIONS.md",
    # A pre-refresh backup of the vault help holds what the docs said before;
    # it exists precisely so the former wording survives.
    ":!zettelkasten/5_meta/help/.pre-refresh-backup",
    # The credential store is NEVER_TOUCH by design: a key there is the owner's
    # name for a service, and the rename that moved one side of that pair and
    # not the other is exactly the defect the engine now refuses to repeat.
    ":!zettelkasten/_system/state/secrets.enc.json",
)

# The two rename opt-outs. A line carrying LINE_KEEP is written as it is on
# purpose; a file carrying FILE_KEEP is exempt whole. Both are therefore NOT
# residue, and a residue probe that counted them would train its reader to
# ignore it.
#
# Their home is the rename map, `scripts/migrations/_032_minder_memory_rebrand.py`
# (`LINE_KEEP` / `FILE_KEEP`). They are restated here rather than imported
# because this check is permanent and that module is a migration: when the
# chain floor moves past 032 the module is retired, and an import of it would
# take this check down with it — on a clone where nothing else was wrong.
# `test_check_update.py` asserts the two strings still equal the map's for as
# long as the map exists, so the copy cannot drift silently.
LINE_KEEP = "rebrand:keep"
FILE_KEEP = "minder-memory-rebrand: keep-legacy-tokens"

# Ownership is not restated here. `lib.ownership` is the one home of «is this
# name the engine's or the owner's» — folders and repositories in any alphabet,
# credential names a role declares or the store holds, harness entries the
# engine actually shipped, and which paths are the owner's to write. Every
# consumer imports it; seven walkthroughs' worth of defects were the same rule
# drawn differently in three files.

# What 1.0.0's map did before it learned the distinction: an owner's own
# repository or folder rewritten to a path that does not exist. Found by reading
# what the SAME file said before the rename migration ran — nothing in the tree
# afterwards betrays it, because the damaged line reads plausibly.
# `minder-minder-memory-<tail>` is the same damage in that release's doubled
# shape.
_RENAMED_OWN_NAME_RE = re.compile(
    r"(?<![\w-])(?:minder[-_.])?minder[-_.]memory[-_.][^\W_][\w-]*")

# The token a match sits in, so «is this a path?» can be asked of it.
_TOKEN_CHARS = re.compile(r"[^\s`'\"()\[\],;<>|]+")
# The ledger line whose first appearance dates the rename migration.
_LEDGER_MARK = "032-minder-memory"

MIGRATIONS_REQUIRED: tuple[str, ...] = (
    "031-minder-memory-harness-wiring.sh",
    "032-minder-memory-owner-surfaces.sh",
)

OK, FAIL, WARN, SKIP = "ok", "fail", "warn", "skip"
MANIFEST = ".engine-manifest.yml"


# --------------------------------------------------------------------------- #
# plumbing
# --------------------------------------------------------------------------- #

def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "core.quotepath=false", *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def _read(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8", "replace")
    except OSError:
        return ""


def _result(probe: str, status: str, evidence: str) -> dict:
    return {"probe": probe, "status": status, "evidence": evidence}


# --------------------------------------------------------------------------- #
# probes — the clone
# --------------------------------------------------------------------------- #

def _semver(text: str) -> tuple[int, ...] | None:
    try:
        return tuple(int(part) for part in text.strip().split("."))
    except ValueError:
        return None


def fetch_probe_ref(repo: Path, remote: str, branch: str) -> str | None:
    """Fetch `remote`'s `branch` into a ref only this run uses; None when the
    remote cannot be reached.

    Neither a custom fetch mapping nor anything else fetching meanwhile (which
    rewrites FETCH_HEAD) can change what the probes compare. One fetch serves
    every probe of a run; the caller removes the ref with `drop_probe_ref`
    whatever happens.
    """
    if not remote:
        return None
    probe_ref = f"refs/minder-check/{os.getpid()}-{time.time_ns()}"
    try:
        reached = subprocess.run(
            ["git", "-C", str(repo), "fetch", "--quiet", remote,
             f"+refs/heads/{branch}:{probe_ref}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}, timeout=60,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        reached = False
    if not reached:
        drop_probe_ref(repo, probe_ref)
        return None
    return probe_ref


def drop_probe_ref(repo: Path, probe_ref: str | None) -> None:
    if probe_ref:
        _git(repo, "update-ref", "-d", probe_ref)


_NOT_FETCHED = object()


def probe_version(repo: Path, remote: str, branch: str, fetched=_NOT_FETCHED) -> dict:
    """Did the update land what upstream ships?

    Asked of the remote itself: the remote-tracking ref is whatever the last
    fetch left, and a clone that has not fetched for weeks would compare against
    a release long gone. Only BEHIND is a failed update. AHEAD is the authoring
    clone carrying the next version before it is released — what the check
    cannot tell apart from a hand-edited VERSION, so it says which it saw.

    `fetched` is the run's probe ref (`fetch_probe_ref`), or None when the
    remote could not be reached; when omitted, the probe fetches and removes
    its own.
    """
    local = _read(repo / VERSION_FILE).strip()
    own = fetched is _NOT_FETCHED
    probe_ref = fetch_probe_ref(repo, remote, branch) if own else fetched
    reached = probe_ref is not None
    try:
        shown = _git(repo, "show", f"{probe_ref}:{VERSION_FILE}") if reached else \
            _git(repo, "show", f"{remote}/{branch}:{VERSION_FILE}")
    finally:
        if own:
            drop_probe_ref(repo, probe_ref)
    if not reached:
        last = (f"; the last fetched ref says {shown.stdout.strip()}, which proves nothing about now"
                if shown.returncode == 0 else "")
        return _result("version", SKIP,
                       f"could not reach {remote or 'upstream'} — cannot compare (local {local}){last}")
    if shown.returncode != 0:
        return _result("version", SKIP,
                       f"{remote}/{branch} cannot be read here — cannot compare (local {local})")
    upstream = shown.stdout.strip()
    stale = ""
    if local == upstream:
        return _result("version", OK, f"{VERSION_FILE} is {local}, matching {remote}/{branch}{stale}")
    mine, theirs = _semver(local), _semver(upstream)
    if mine is not None and theirs is not None and mine > theirs:
        return _result("version", OK,
                       f"{VERSION_FILE} is {local}, ahead of {remote}/{branch} ({upstream}) — "
                       f"an authoring clone or a change not yet released{stale}")
    return _result("version", FAIL,
                   f"{VERSION_FILE} is {local}, behind {remote}/{branch} ({upstream}) — "
                   f"the update did not land what upstream ships{stale}")


def probe_registry_spec(repo: Path, fetched: str | None, remote: str, branch: str) -> dict:
    """Do the spec sections of each spec-bearing live registry equal the engine's?

    A spec-bearing registry (`AUDIENCES.md`, `DOMAINS.md`: owner files whose
    template header declares `spec_sections:`) carries engine text that update
    never writes; its one writer is `scripts/lib/spec_sections.py`. This probe
    reports — it writes nothing. The engine's text is the template in the
    working tree where one exists (the authoring clone), else the live path at
    the ref this run fetched. A lagging file is `warn` with the command that
    reconciles it; an owner-edited spec section is `warn` with the writer's
    refusal remedy. It never fails: a clone without `.engine-manifest.yml`
    cannot say which of its files carry engine text, and a released clone
    without the shipped spec-section history cannot tell the engine's versions
    from the owner's text — each is `skip`, naming the file and the remedy.
    """
    if not (repo / MANIFEST).is_file():
        return _result("registry-spec", SKIP,
                       f"{MANIFEST} is missing — the clone cannot say which registries carry "
                       "engine spec; re-run the update to restore the engine files")
    try:
        try:
            pairs = spec_sections.find_pairs(repo)
            authoring = True
        except spec_sections.CannotRun:
            if fetched is None:
                return _result("registry-spec", SKIP,
                               f"could not reach {remote or 'upstream'} — the engine's registry "
                               "text cannot be read here, so the spec sections cannot be compared")
            pairs = spec_sections.find_pairs(repo, template_ref=fetched)
            authoring = False
        if not pairs:
            return _result("registry-spec", OK, "no spec-bearing registry declared")
        lines = []
        for pair in pairs:
            outcome = spec_sections.assess(repo, pair)
            if outcome.status == spec_sections.REFUSED:
                lines.append(outcome.reason)
            elif outcome.status == spec_sections.REWRITTEN:
                command = ("python3 scripts/lib/spec_sections.py --apply " + pair.live_rel
                           if authoring else
                           f"git fetch {remote} && python3 scripts/lib/spec_sections.py --apply "
                           f"--template-ref {remote}/{branch} {pair.live_rel}")
                lines.append(f"{pair.live_rel}: spec section(s) {', '.join(outcome.lagging)} lag "
                             "the engine's text — the next update reconciles it (now: "
                             f"`{command}`)")
    except (spec_sections.CannotRun, spec_sections.SpecSectionError) as exc:
        return _result("registry-spec", SKIP, f"the spec sections cannot be compared here: {exc}")
    if lines:
        return _result("registry-spec", WARN, "; ".join(lines))
    return _result("registry-spec", OK,
                   f"{len(pairs)} spec-bearing registr{'y' if len(pairs) == 1 else 'ies'} carry "
                   "the engine's spec text: " + ", ".join(p.live_rel for p in pairs))


def _dev_absent(repo: Path) -> str | None:
    """Why this clone has no `dev/` to ask about, or None when it has one."""
    root = repo / DEV_DIR
    if root.is_dir() and any(p.is_file() for p in root.rglob("*")):
        return None
    listed = (repo / MANIFEST).is_file() and \
        f"{DEV_DIR}/" in read_section_lite(repo / MANIFEST, "engine")
    shape = ("its manifest ships `dev/`, but the update route it came through did not land it"
             if listed else
             "its manifest predates `dev/`; the update route it came through kept the old one")
    return (f"this clone has no `{DEV_DIR}/` — {shape} (the declared gap `{DEV_GAP_CLASS}`: an "
            "old update text on a clone whose ledger already holds the migrations, an \"[m] "
            "migrations only\" run, or no sync remote); the next update that reads the upstream "
            "manifest lands it")


def _is_authoring(repo: Path) -> bool:
    return (repo / MANIFEST).is_file() and is_authoring_tree(
        repo, {name: read_section_lite(repo / MANIFEST, name) for name in ("template", "seed_skill")})


@lru_cache(maxsize=1)
def _plan(repo: Path, fetched: str | None, remote: str, branch: str) -> landing.Plan | None:
    """What an update would answer for each engine file here; None where it cannot be asked."""
    ref = fetched or f"refs/remotes/{remote}/{branch}"
    try:
        return landing.Plan(repo, landing.Git(repo).out(
            "rev-parse", "--verify", "--quiet", ref + "^{commit}").strip(), remote)
    except (landing.LandingError, OSError):
        return None


def _is_owners(plan: landing.Plan | None, path: str) -> bool:
    return plan is not None and (plan.answers.get(path) in (landing.OWNER, landing.COLLISION)
                                 or (landing.OPEN, path) in plan.notes)


def _waiting_documents(repo: Path) -> dict[str, str]:
    """Retired engine documents that still stand here because their new home does not, and why.
    The entry's old copy holds nothing of the canon; the installer answers for it."""
    found = {}
    for path in retired_docs.retired_documents(repo / MANIFEST):
        if path == ancestors.COPY_REL:
            continue
        kept = (repo / path).is_file() and retire_paths._without_home(repo, path)
        if kept:
            found[path] = kept.reason
    return found


def probe_dev_canon(repo: Path, fetched: str | None, remote: str, branch: str) -> dict:
    """Does the author canon this clone holds pass the rules shipped with it?

    Runs the clone's own `scripts/check_canon.py` — every active rule, each of
    which knows whether it applies in a released tree. Red is `fail`, naming the
    rule: the canon arrived broken. It is `warn` where every red rule names a file
    the owner changed or keeps at an engine path, or a retired document that still
    stands here, and while such documents wait for their new home. A rule that
    could not run is `skip` with its reason, never a pass.
    """
    waits = {} if _is_authoring(repo) else _waiting_documents(repo)
    if waits:
        return _result("dev-canon", WARN,
                       "retired document(s) still stand here until the text that replaces them "
                       "does: " + "; ".join(f"{p} ({why})" for p, why in waits.items()) +
                       f". The next `bash scripts/sync_engine.sh` brings `{DEV_DIR}/`; a file of "
                       "your own in its way has to move first")
    absent = _dev_absent(repo)
    if absent:
        return _result("dev-canon", SKIP, absent)
    script = repo / CANON_CHECK
    if not script.is_file():
        return _result("dev-canon", SKIP,
                       f"{CANON_CHECK} is missing — the canon rules cannot be run here; re-run "
                       "the update to restore the engine files")
    try:
        proc = subprocess.run(
            [sys.executable, str(script), "--root", str(repo)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"}, timeout=CANON_CHECK_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return _result("dev-canon", SKIP, f"{CANON_CHECK} could not run: {exc}")
    red = re.findall(r"^([a-z][a-z0-9-]*): RED — (.*)$", proc.stdout, re.M)
    if proc.returncode == 1 and red:
        named = "; ".join(f"{rule} — {reason}" for rule, reason in red)
        theirs = _owners_in_each_red_rule(repo, proc.stdout, fetched, remote, branch)
        if theirs:
            return _result("dev-canon", WARN,
                           f"canon rule(s) red over file(s) that are yours: {', '.join(theirs)} "
                           f"({named}). An update keeps them; nothing of the engine's is broken")
        return _result("dev-canon", FAIL,
                       f"canon rule(s) red: {named}; `python3 {CANON_CHECK}` lists each finding")
    if proc.returncode == 0:
        green = re.findall(r"^([a-z][a-z0-9-]*): ok$", proc.stdout, re.M)
        return _result("dev-canon", OK,
                       f"{len(green)} canon rule(s) green" + (f": {', '.join(green)}" if green else ""))
    reason = " ".join((proc.stderr or proc.stdout).split())[:400] or f"exit {proc.returncode}"
    return _result("dev-canon", SKIP, f"{CANON_CHECK} could not reach a verdict: {reason}")


def _owners_in_each_red_rule(repo: Path, said: str, fetched: str | None, remote: str,
                             branch: str) -> list[str]:
    """The owner's files the red rules name; empty when one of the rules names none."""
    if _is_authoring(repo):
        return []
    plan = _plan(repo, fetched, remote, branch)
    mine = [p for p in (plan.engine if plan else ()) if _is_owners(plan, p)]
    mine += [p for p in retired_docs.retired_documents(repo / MANIFEST) if (repo / p).is_file()]
    found: list[str] = []
    for rule in re.split(r"^(?=[a-z][a-z0-9-]*: (?:RED|ok|skip))", said, flags=re.M):
        if re.match(r"[a-z0-9-]+: RED", rule):
            named = [p for p in mine if p in rule]
            if not named:
                return []
            found += named
    return sorted(set(found))


_DIFF_KIND = {"A": "added", "D": "removed", "M": "modified", "T": "modified"}


def probe_dev_divergence(repo: Path, fetched: str | None, remote: str, branch: str) -> dict:
    """Is `dev/` what upstream ships?

    `dev/` is the engine's own canon; a user's rules belong in `AGENTS.local.md`.
    Every path that differs from the ref this run fetched — modified, added or
    removed, committed or not — is named, and whose the difference is: an edit of
    the owner's stays through every update, an older text of the engine's is
    followed by the next one. A `warn`, never a `fail`. Line endings alone are no
    difference (git normalises them, `.gitattributes`). Writes nothing.
    """
    absent = _dev_absent(repo)
    if absent:
        return _result("dev-divergence", SKIP, absent)
    if _is_authoring(repo):
        return _result("dev-divergence", SKIP,
                       "this is the authoring clone — `dev/` is written here, not received")
    if fetched is None:
        return _result("dev-divergence", SKIP,
                       f"could not reach {remote or 'upstream'} — `{DEV_DIR}/` cannot be compared "
                       "with what upstream ships")
    diff = _git(repo, "diff", "--name-status", "--no-renames", "-z", fetched, "--", f"{DEV_DIR}/")
    others = _git(repo, "ls-files", "--others", "--exclude-standard", "-z", "--", f"{DEV_DIR}/")
    if diff.returncode != 0 or others.returncode != 0:
        reason = " ".join((diff.stderr or others.stderr).split())
        return _result("dev-divergence", SKIP,
                       f"`{DEV_DIR}/` cannot be compared with {remote}/{branch}: {reason}")
    fields = diff.stdout.split("\0")
    changes: dict[str, str] = {}
    for code, path in zip(fields[0::2], fields[1::2]):
        if code and path:
            changes[path] = _DIFF_KIND.get(code[0], "changed")
    for path in others.stdout.split("\0"):
        if path:
            changes.setdefault(path, "added")
    if not changes:
        return _result("dev-divergence", OK,
                       f"`{DEV_DIR}/` is what {remote}/{branch} ships")
    plan = _plan(repo, fetched, remote, branch)
    behind = sorted(p for p in changes if plan and plan.answers.get(p) in landing.LANDS)
    said = [] if not behind else [
        f"older text(s) of the engine's, which the next update follows: {', '.join(behind)}"]
    yours = ", ".join(f"{kind} {path}" for path, kind in sorted(changes.items()) if path not in behind)
    if yours:
        said.append(f"{yours} — `{DEV_DIR}/` is the engine's own canon; an update keeps what you "
                    "changed there, and you no longer get its text of that file. Put your own "
                    "rules in `AGENTS.local.md`, and propose a change meant for every user "
                    "upstream (`CONTRIBUTING.md`)")
    return _result("dev-divergence", WARN,
                   f"`{DEV_DIR}/` differs from {remote}/{branch}: " + "; ".join(said))


def _retired_doc_patterns(repo: Path) -> list[tuple[str, re.Pattern]]:
    """(retired document, a pattern for every spelling a file may name it by):
    repository-relative, and base-relative for a document inside the base. A path in a
    runtime's home is another file."""
    out = []
    for entry in retired_docs.retired_documents(repo / MANIFEST):
        spellings = [entry]
        inside = retired_docs.base_relative(entry)
        if inside is not None:
            spellings.append(inside)
        alternatives = "|".join(re.escape(s) for s in spellings)
        before = r"(?<![\w./~-])" if entry.startswith(".") else r"(?<![\w.-])"
        out.append((entry, re.compile(rf"{before}(?:{alternatives})(?![\w-])")))
    return out


def probe_kept_local_retired_docs(repo: Path, fetched: str | None, remote: str,
                                  branch: str) -> dict:
    """Does an engine file the user kept local still send a session to a retired doc?

    The update's `[k] keep local` on a divergence (and `--yes`, which defaults to
    it) leaves an engine file as the user had it; nothing on disk records that
    choice. What the clone can prove is the result: an engine-classed path whose
    content differs from the ref this run fetched never received the release's
    rewrite, so it can still name a document the release retired. Each such file
    is named with the retired document and its homes from `dev/map.md → Retired
    engine documents`. A `warn`, never a `fail`: the file is the user's choice.
    The remedy leaves that file as it is — it holds the user's own work — and
    names the exact commit this run fetched, because the remote-tracking branch
    may still hold an older release and the probe's private ref is gone once the
    run ends. An engine file equal to upstream is not kept local whatever it names, and an
    owner file is not this probe's business. The manifest and the homes table
    name retired paths because recording them is their job. Writes nothing.
    """
    name = "kept-local-retired-docs"
    if fetched is None:
        return _result(name, SKIP,
                       f"could not reach {remote or 'upstream'} — a kept-local engine file "
                       "cannot be told apart from what upstream ships")
    if not (repo / MANIFEST).is_file():
        return _result(name, SKIP,
                       f"{MANIFEST} is missing — the clone cannot say which files are engine "
                       "files or which documents retired; re-run the update to restore it")
    patterns = _retired_doc_patterns(repo)
    if not patterns:
        return _result(name, OK, f"{MANIFEST} retires no document")
    resolved = _git(repo, "rev-parse", "--verify", "--quiet", f"{fetched}^{{commit}}")
    commit = resolved.stdout.strip()
    diff = _git(repo, "diff", "--name-only", "--no-renames", "--diff-filter=MT", "-z", fetched)
    if resolved.returncode != 0 or not commit or diff.returncode != 0:
        reason = " ".join((diff.stderr or resolved.stderr).split()) or "the fetched commit " \
            "cannot be read"
        return _result(name, SKIP,
                       f"the clone cannot be compared with {remote}/{branch}: {reason}")
    short = commit[:12]
    sections = {s: read_section_lite(repo / MANIFEST, s) for s in ("engine", "template", "exclude")}
    record_files = {MANIFEST, retired_docs.TABLE_FILE_REL}
    try:
        homes, unreadable = retired_docs.homes_by_document(repo), None
    except retired_docs.TableUnreadable as exc:
        homes, unreadable = {}, str(exc)
    differing = 0
    lines = []
    for rel in sorted(p for p in diff.stdout.split("\0") if p):
        if rel in record_files or Path(rel).suffix not in TEXT_SUFFIXES:
            continue
        try:
            found = classify(rel, sections)
        except ManifestTieError:
            continue
        if found is None or found[0] != "engine":
            continue
        differing += 1
        text = _read(repo / rel)
        for entry, pattern in patterns:
            if pattern.search(text):
                named = homes.get(entry) or []
                if unreadable:
                    where = f"its home cannot be named: {unreadable}"
                elif named:
                    where = "now " + "; ".join(f"`{h}`" for h in named)
                else:
                    where = f"no home recorded in {retired_docs.TABLE_FILE_REL}"
                lines.append(f"{rel} names {entry} ({where})")
    if lines:
        return _result(name, WARN,
                       "kept-local engine file(s) still name a retired document: "
                       + "; ".join(lines) + f" — each differs from upstream's {branch} at "
                       f"commit {short}, so it never received the release's rewrite. Your "
                       "file is left as it is: from the repository root, write upstream's "
                       f"copy beside it (`git show {short}:<file> > <file>.upstream`), carry "
                       "your own edit into that copy by hand, then replace your file with the "
                       "result and delete the copy — or point your file at the new home")
    return _result(name, OK,
                   f"no kept-local engine file names a retired document ({differing} engine "
                   f"file(s) differ from upstream's {branch} at commit {short})")


def probe_conflict_markers(repo: Path) -> dict:
    found = _git(repo, "grep", "-In", "-e", "^<<<<<<<", "-e", "^>>>>>>>", "--", ".")
    if found.returncode == 1:
        return _result("conflict-markers", OK, "no conflict marker in a tracked file")
    if found.returncode != 0:
        return _result("conflict-markers", SKIP, "git grep could not run")
    hits = [ln for ln in found.stdout.splitlines() if ln.strip()]
    return _result("conflict-markers", FAIL,
                   f"{len(hits)} conflict marker line(s): " + "; ".join(hits[:5]))


def probe_clone_residue(repo: Path) -> dict:
    """Files still carrying the former name outside the places it belongs.

    Matched line by line, not file by file, because the two rename opt-outs are
    what make a hit legitimate: a line carrying LINE_KEEP is written that way on
    purpose, and a file carrying FILE_KEEP is exempt whole. Counting either as
    residue would put a permanent failure in front of the reader, and a probe
    that always fails is a probe nobody reads.
    """
    found = _git(repo, "grep", "-Iin", "-e", LEGACY_TOKEN, "-e", "ЗТН", "--", ".",
                 *RESIDUE_EXCLUDE)
    if found.returncode == 1:
        return _result("clone-residue", OK,
                       "no file outside the allowed set still carries the former name")
    if found.returncode != 0:
        return _result("clone-residue", SKIP, "git grep could not run")
    hits: list[tuple[str, int]] = []
    own = 0
    for line in found.stdout.splitlines():
        parts = line.split(":", 2)
        if len(parts) < 3:
            continue
        path, lineno, text = parts
        if LINE_KEEP in text:
            continue
        # The owner's own names — a repository, a folder, a credential — are
        # kept BY DESIGN, so their spans come out of the line before what is
        # left is judged.
        found = ownership.own_name_spans(text, repo / BASE_DIR)
        stripped = text
        for span_start, span_end in reversed(found):
            stripped = stripped[:span_start] + stripped[span_end:]
        own += len(found)
        if not re.search(r"ztn|ЗТН", stripped, re.IGNORECASE):
            continue
        hits.append((path, int(lineno)))
    # A line written AFTER the rename names the former product on purpose — a
    # note about the rename, an alias explained — so nothing missed it. Only a
    # line already in the tree when the rename ran is residue.
    point = rename_point(repo)
    shallow = _git(repo, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"
    later = undated = 0
    if point is not None and not shallow:
        kept_hits = []
        for hit in hits:
            dated = _line_predates(repo, hit, point)
            if dated is False:
                later += 1
                continue
            undated += dated is None
            kept_hits.append(hit)
        hits = kept_hits
    files = sorted({p for p, _ in hits if FILE_KEEP not in _read(repo / p)})
    kept = (f"; {own} line{'' if own == 1 else 's'} name your own repository, folder or "
            "credential — kept" if own else "")
    if later:
        kept += (f"; {later} line{'' if later == 1 else 's'} written after the rename name the "
                 "former product on purpose — not residue")
    if shallow:
        kept += "; shallow history — lines cannot be dated, so every one counts"
    elif undated:
        kept += f"; {undated} line(s) could not be dated against the rename — counted"
    if not files:
        return _result("clone-residue", OK,
                       "nothing outside the allowed set still carries the former name" + kept)
    return _result("clone-residue", FAIL,
                   f"{len(files)} file(s) still carry the former name: "
                   + ", ".join(files[:8]) + kept)


def rename_point(repo: Path) -> str | None:
    """The commit at which the rename landed in this clone, or None when nothing dates it.

    A user's clone dates it by the ledger: the first commit carrying 032. The
    authoring clone ran the rename itself and has no ledger; there the commit
    that introduced the renamed dashboard dates it.
    """
    log = _git(repo, "log", "--reverse", "--format=%H", "-S", _LEDGER_MARK, "--", LEDGER)
    shas = [ln.strip() for ln in log.stdout.splitlines() if ln.strip()] if log.returncode == 0 else []
    if shas:
        return shas[0]
    added = _git(repo, "log", "--diff-filter=A", "--format=%H", "--", DASHBOARD)
    shas = [ln.strip() for ln in added.stdout.splitlines() if ln.strip()] if added.returncode == 0 else []
    return shas[-1] if shas else None


_BLAME_CACHE: dict[tuple[str, str], bool | None] = {}


def _line_predates(repo: Path, hit: tuple[str, int], point: str) -> bool | None:
    """Was this line already in the tree when the rename landed? None when history cannot tell.

    Uncommitted lines are being written now. A line whose last change is the
    rename commit or one of its ancestors was there for the rename to rewrite
    — the rename commit included, because what it left unrewritten it missed.
    """
    path, lineno = hit
    blame = _git(repo, "blame", "--porcelain", "-L", f"{lineno},{lineno}", "--", path)
    if blame.returncode != 0 or not blame.stdout:
        return None
    sha = blame.stdout.split(" ", 1)[0]
    if set(sha) == {"0"}:
        return False
    key = (sha, point)
    if key not in _BLAME_CACHE:
        rc = _git(repo, "merge-base", "--is-ancestor", sha, point).returncode
        _BLAME_CACHE[key] = True if rc == 0 else False if rc == 1 else None
    return _BLAME_CACHE[key]


def pre_032_commit(repo: Path) -> str | None:
    """The commit the clone stood at before the rename migration ran.

    Dated by the ledger rather than by a tag or a version file: the ledger line
    is written by the runner at the moment the migration is applied, so its
    first appearance is the update that ran it, whatever the clone did before
    or since. The answer is that commit's PARENT — the last state of the tree
    the migration had not yet touched.
    """
    log = _git(repo, "log", "--reverse", "--format=%H", "-S", _LEDGER_MARK,
               "--", LEDGER)
    if log.returncode != 0:
        return None
    shas = [ln.strip() for ln in log.stdout.splitlines() if ln.strip()]
    if not shas:
        return None
    parent = _git(repo, "rev-parse", "--verify", shas[0] + "^")
    if parent.returncode != 0:
        return None
    return parent.stdout.strip()


def _renamed_own_names(text: str, root: Path | None = None) -> list[tuple[int, str, str]]:
    """(line number, matched token, whole line) for every renamed own name in `text`.

    No introducer test. There was one — a name counted only when a path, a key,
    a quote or a wikilink introduced it, so that the product merely being TALKED
    ABOUT in prose was not read as a thing that must exist. That guard is the
    right one when nothing else can settle the question.

    Here something else can. Every caller of this function is comparing against
    the pre-rename text, and that text is the evidence: if the line before the
    rename carried a name `lib.ownership` claims for the owner, and the line
    after carries its renamed form, the name was theirs and the path is now
    dead — whatever punctuation happens to sit in front of it. Requiring an
    introducer as well threw away real damage written the way people actually
    write, «сделал копию в minder-ztn-иванов рядом с проектом», and the owner
    was told their clone was clean.
    """
    out: list[tuple[int, str, str]] = []
    for index, line in enumerate(text.splitlines(), start=1):
        for match in _RENAMED_OWN_NAME_RE.finditer(line):
            token = ""
            for candidate in _TOKEN_CHARS.finditer(line):
                if candidate.start() <= match.start() < candidate.end():
                    token = candidate.group(0)
                    break
            if ownership.is_engine_owned_name(token, root):
                continue
            out.append((index, match.group(0), line.rstrip()))
    return out


def _renames_by_map(repo: Path, ref: str) -> tuple[dict[str, str], str]:
    """`new -> old`, computed EXACTLY by inverting the rename's own path map.

    Similarity detection cannot be relied on here, and the reason is structural
    rather than a matter of tuning the threshold. An ordinary note carries the
    product's name in its title, its frontmatter slug, its tags and every
    command line it mentions; a product rename rewrites all of those at once,
    and what survives is only the owner's own prose. A real one measured 28 %
    against its predecessor — below any threshold that would not also pair
    unrelated files.

    The rename map, on the other hand, is a pure function: apply it to every
    path in the pre-rename tree and the one that lands on `rel` IS its
    predecessor. No heuristic, no threshold.

    The map lives in a migration, so the import is guarded: when the chain floor
    moves past it the module is gone, and the caller falls back to similarity
    with the reason attached rather than silently reporting fewer findings.
    """
    listed = _git(repo, "ls-tree", "-r", "--name-only", ref)
    if listed.returncode != 0:
        return {}, "the pre-rename tree could not be listed"
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent / "migrations"))
        from _032_minder_memory_rebrand import rebrand_path  # noqa: PLC0415
    except Exception:  # noqa: BLE001 — a retired migration is not an error here
        return {}, "the rename map has been retired, so predecessors are matched by similarity"
    out: dict[str, str] = {}
    for old in listed.stdout.splitlines():
        old = old.strip()
        if not old:
            continue
        try:
            new = rebrand_path(old)
        except Exception:  # noqa: BLE001
            continue
        if new != old:
            out[new] = old
    return out, ""


def _renames_since(repo: Path, ref: str) -> dict[str, str]:
    """`new -> old` for every file git sees renamed between `ref` and HEAD.

    The similarity answer. 30 %: a note whose body was rewritten by a product
    rename keeps well under half its lines, and git's default 50 % then reports
    the move as a delete plus an add.
    """
    diff = _git(repo, "diff", "--name-status", "-M30%", "--diff-filter=R", ref, "HEAD")
    if diff.returncode != 0:
        return {}
    out: dict[str, str] = {}
    for line in diff.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            out[parts[2]] = parts[1]
    return out


_TREE_CACHE: dict[tuple[str, str], frozenset[str]] = {}


def _tree_paths(repo: Path, ref: str) -> frozenset[str]:
    key = (str(repo), ref)
    if key not in _TREE_CACHE:
        listed = _git(repo, "ls-tree", "-r", "--name-only", ref)
        paths = frozenset(ln.strip() for ln in listed.stdout.splitlines() if ln.strip()) \
            if listed.returncode == 0 else frozenset()
        _TREE_CACHE[key] = paths
    return _TREE_CACHE[key]


def _own_name_predecessor(repo: Path, before: str, rel: str) -> str | None:
    """The path this file had before the rename, if the pre-rename tree had it.

    Exact and first, ahead of both the map inversion and similarity. The
    candidate spellings come from `lib.ownership.former_spellings` — the one
    home for «what could this have been called» — and the pre-rename TREE
    decides between them. No threshold, no inference: did it exist.
    """
    tree = _tree_paths(repo, before)
    for match in _RENAMED_OWN_NAME_RE.finditer(rel):
        for was in ownership.former_spellings(match.group(0)):
            candidate = rel[:match.start()] + was + rel[match.end():]
            if candidate != rel and candidate in tree:
                return candidate
    return None


def find_own_name_file_renames(repo: Path, before: str) -> list[dict]:
    """Files whose OWN NAME an earlier release renamed.

    The line-level finder answers «this path inside a file points nowhere». This
    one answers the same question one level up: the FILE is the thing that was
    named, and every `id:` and wikilink that pointed at it now names something
    the owner never chose. One finding per file, never a rewrite — whether to
    move it back or keep the new name is theirs, and both are fine as long as
    the file and its links agree.
    """
    listed = _git(repo, "ls-files", "-z", "--", ".", ":!zettelkasten/_sources", *RESIDUE_EXCLUDE)
    if listed.returncode != 0:
        return []
    out: list[dict] = []
    for rel in [p for p in listed.stdout.split("\0") if p.strip()]:
        if not ownership.in_owner_space(rel, repo):
            continue
        if not _RENAMED_OWN_NAME_RE.search(Path(rel).name):
            continue
        if ownership.is_engine_owned_name(rel, repo):
            continue
        predecessor = _own_name_predecessor(repo, before, rel)
        if not predecessor:
            continue
        # Was the FORMER name the owner's at all? `zettelkasten/minder-ztn.md`
        # is the dashboard — the engine renamed its own file, on purpose, and
        # reporting that as damage sends the owner to undo the update. The line
        # finder has asked this since 1.0.8; this one had not, and only a dot
        # tail made the gap visible.
        if not ownership.own_name_spans(Path(predecessor).name, repo / BASE_DIR):
            continue
        out.append({"path": rel, "line": 0, "text": rel, "before": predecessor,
                    "name": Path(predecessor).name, "kind": "file-name"})
    return out


def find_own_name_damage(repo: Path, before: str) -> list[dict]:
    """Names the rename turned into a path that does not exist.

    Owner space only. An engine file cannot hold an owner's directory name —
    everything in it was renamed by the engine, on purpose — and reading one as
    an owner's path is what made this fail on every clone.

    One home for the detection: the post-update check reports it, and migration
    `033` raises it with the owner. The migration imports THIS function rather
    than restating it — a migration may import a permanent script, never the
    other way round.
    """
    listed = _git(repo, "ls-files", "-z", "--", ".",
                  ":!zettelkasten/_sources", *RESIDUE_EXCLUDE)
    if listed.returncode != 0:
        return []
    # Two ways to find a file's predecessor, and they cover different cases, so
    # both are consulted per file rather than one replacing the other.
    #
    # Inverting the map is exact — but only for a name the map MOVES. A note
    # whose own file name is the owner's is left alone by today's map, so
    # inverting it yields nothing, even though an earlier release did move it.
    # That is precisely the file most likely to hold the damage, so similarity
    # is not just a fallback for a retired map: it is what answers the case the
    # exact method cannot see.
    renames, degraded = _renames_by_map(repo, before)
    similar = _renames_since(repo, before)
    findings: list[dict] = []
    for rel in [p for p in listed.stdout.split("\0") if p.strip()]:
        if not ownership.in_owner_space(rel, repo):
            continue
        current = _read(repo / rel)
        if not current:
            continue
        candidates = _renamed_own_names(current, repo)
        if not candidates:
            continue
        # The pre-rename text lives under the file's OLD path when the rename
        # moved the file too — which is exactly the case for a note whose own
        # name carried the product, and where an owner's path is most likely to
        # have been written down.
        shown = _git(repo, "show", f"{before}:{rel}")
        if shown.returncode != 0:
            for predecessor in (_own_name_predecessor(repo, before, rel),
                                renames.get(rel), similar.get(rel)):
                if not predecessor:
                    continue
                shown = _git(repo, "show", f"{before}:{predecessor}")
                if shown.returncode == 0:
                    break
        if shown.returncode != 0:
            continue  # the file did not exist before the migration — nothing to compare
        original = shown.stdout
        for lineno, matched, line in candidates:
            # What the name could have been is `lib.ownership`'s answer; which
            # of those it WAS is decided by the pre-rename text, the only
            # authority that cannot be wrong. Paired by proximity after that:
            # several lines may carry the owner's name, and quoting the first
            # one as «what it was» shows them a line that never moved.
            picked = None
            for was in ownership.former_spellings(matched):
                # Was the FORMER name the owner's at all? `~/minder-ztn-env` is
                # the engine's own slug, and the engine renaming its own name is
                # not damage. The same one home that decides the map may touch a
                # name decides whether its rename is worth reporting.
                if not ownership.own_name_spans(was, repo / BASE_DIR):
                    continue
                matcher = re.compile(re.escape(was) + r"(?![\w-])", re.IGNORECASE)
                matches = [(index, text.rstrip())
                           for index, text in enumerate(original.splitlines(), start=1)
                           if matcher.search(text)]
                if matches:
                    picked = (was, min(matches, key=lambda pair: abs(pair[0] - lineno))[1])
                    break
            if picked is None:
                continue
            was, before_line = picked
            findings.append({"path": rel, "line": lineno, "text": line,
                             "before": before_line, "name": was})
    return findings


def own_name_rows(findings: list[dict]) -> list[str]:
    """One row per damaged LINE, in the order found. The one home for both readers.

    Two damaged names on the same line are the same line, not two problems. The
    check and migration 033 render the same findings and drifted apart on this:
    033 deduped, the check did not, so its list filled with repeats and — being
    truncated to five — never reached the shapes that mattered. A count of
    findings is not a count of lines either, and the two disagree exactly when
    the duplicates are worst.
    """
    rows: list[str] = []
    seen: set = set()
    for f in findings:
        key = (f["path"], f["line"], f["text"].strip(), f["before"].strip())
        if key in seen:
            continue
        seen.add(key)
        if f.get("kind") == "file-name":
            rows.append(f"{f['path']} — your own note NAME was renamed; it was "
                        f"{f['before']}")
        else:
            rows.append(f"{f['path']}:{f['line']} now «{f['text'].strip()}», "
                        f"was «{f['before'].strip()}»")
    return rows


def probe_own_name_damage(repo: Path) -> dict:
    before = pre_032_commit(repo)
    if before is None:
        return _result("own-name-damage", SKIP,
                       "the ledger was never committed here — there is no before-state to read")
    findings = find_own_name_damage(repo, before)
    # A file whose own NAME was renamed is the same question one level up: the
    # note is still readable, but every `id:` and wikilink that named it now
    # names something the owner never chose.
    findings += find_own_name_file_renames(repo, before)
    findings.sort(key=lambda f: (f["path"], f["line"]))
    if not findings:
        return _result("own-name-damage", OK,
                       "no name of yours was renamed into a path that does not exist")
    rows = own_name_rows(findings)
    shown = "; ".join(rows[:5])
    more = (f" …and {len(rows) - 5} more — migration 033 files the full list as a "
            f"clarification in {CLARIFICATIONS}" if len(rows) > 5 else "")
    return _result("own-name-damage", FAIL,
                   f"{len(rows)} line(s) where your own name was renamed by an earlier "
                   f"release into a path that does not exist — restore by hand, nothing here "
                   f"rewrites them: {shown}{more}")


def probe_dashboard(repo: Path) -> dict:
    current = (repo / DASHBOARD).is_file()
    legacy = (repo / LEGACY_DASHBOARD).exists()
    if current and not legacy:
        return _result("dashboard", OK, f"{DASHBOARD} present, {LEGACY_DASHBOARD} gone")
    if not (repo / BASE_DIR).is_dir():
        return _result("dashboard", SKIP, "no base directory in this clone")
    missing = [] if current else [f"{DASHBOARD} is missing"]
    if legacy:
        missing.append(f"{LEGACY_DASHBOARD} still exists")
    return _result("dashboard", FAIL, "; ".join(missing))


def probe_sources(repo: Path) -> dict:
    if not (repo / SOURCES_ROOT).is_dir():
        return _result("sources-untouched", SKIP, "no _sources/ in this clone")
    status = _git(repo, "status", "--porcelain", "-uall", "--", SOURCES_ROOT)
    if status.returncode != 0:
        return _result("sources-untouched", SKIP, "git status could not run")
    stray = []
    for line in status.stdout.splitlines():
        # A recording that has just arrived is no commit's yet, and nobody changed it.
        if len(line) < 4 or line[:2] in ("??", "A "):
            continue
        path = line[3:].strip().strip('"')
        if not path.startswith(SOURCES_ENGINE_PREFIX):
            stray.append(path)
    if not stray:
        return _result("sources-untouched", OK,
                       "nothing changed under _sources/ but the engine-shipped template")
    return _result("sources-untouched", FAIL,
                   f"{len(stray)} path(s) changed under _sources/: " + ", ".join(stray[:8]))


def probe_ledger(repo: Path) -> dict:
    text = _read(repo / LEDGER)
    if not text.strip():
        return _result("migration-ledger", SKIP, f"no {LEDGER} in this clone")
    outcome: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        name = entry.get("name")
        if isinstance(name, str) and name:
            outcome[name] = str(entry.get("outcome"))
    unapplied = [n for n in MIGRATIONS_REQUIRED if outcome.get(n) != "applied"]
    if not unapplied:
        return _result("migration-ledger", OK, "031 and 032 are recorded applied")
    return _result("migration-ledger", FAIL,
                   "not recorded applied: "
                   + ", ".join(f"{n} ({outcome.get(n, 'absent')})" for n in unapplied))


def probe_roles(repo: Path, before: str | None) -> dict:
    runner = repo / ROLES_RUNNER
    if not runner.is_file():
        return _result("roles", SKIP, "no roles runner in this clone")
    ran = subprocess.run(
        [sys.executable, str(runner), "due", "--base", BASE_DIR, "--repo", "."],
        cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if ran.returncode != 0:
        return _result("roles", FAIL,
                       "roles_run.py due exited "
                       f"{ran.returncode}: {(ran.stderr or ran.stdout).strip()[:200]}")
    try:
        rows = json.loads(ran.stdout or "[]")
    except json.JSONDecodeError:
        rows = None
    if rows is None or not isinstance(rows, list):
        return _result("roles", FAIL, "roles_run.py due did not print a role list")
    nameless = [r for r in rows if not isinstance(r, dict) or not r.get("status")]
    if nameless:
        return _result("roles", FAIL, f"{len(nameless)} role(s) reported without a status")
    return _result("roles", OK, f"{len(rows)} role(s) listed with a status")


def _reserved_role_ids(engine_root: Path) -> frozenset:
    """`roles_config.RESERVED_ROLE_IDS`, read from the engine's own source — the
    one home of the reservation — without importing it (it needs PyYAML, this
    check needs nothing)."""
    source = engine_root / Path(ROLES_RUNNER).parent / "roles_config.py"
    try:
        module = ast.parse(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, SyntaxError) as exc:
        raise ValueError(f"{source} cannot be read: {exc}") from exc
    for node in module.body:
        if (isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "RESERVED_ROLE_IDS" for t in node.targets)
                and isinstance(node.value, ast.Call) and len(node.value.args) == 1):
            return frozenset(ast.literal_eval(node.value.args[0]))
    raise ValueError(f"{source} declares no RESERVED_ROLE_IDS = frozenset(<literal>)")


def probe_reserved_role_ids(repo: Path, engine_root: Path = _ENGINE_ROOT) -> dict:
    """Does a role carry an id the engine reserves? Such a role was created before
    the reservation existed: it still loads and runs, so this warns — with the
    rename — and never fails; a new role cannot take the id at all."""
    roles_dir = repo / ROLES_DIR
    if not roles_dir.is_dir():
        return _result("reserved-role-ids", SKIP, "no roles directory in this clone")
    try:
        reserved = _reserved_role_ids(engine_root)
    except ValueError as exc:
        return _result("reserved-role-ids", SKIP, f"the reserved ids cannot be read: {exc}")
    found = []
    for role_dir in sorted(p for p in roles_dir.iterdir() if p.is_dir()):
        declared = None
        role_file = role_dir / "role.md"
        if role_file.is_file():
            match = re.search(r"(?m)^id:\s*['\"]?([^'\"\s#]+)",
                              role_file.read_text(encoding="utf-8", errors="replace"))
            declared = match.group(1) if match else None
        hits = sorted({name for name in (role_dir.name, declared) if name in reserved})
        found += [(role_dir.name, name) for name in hits]
    if not found:
        return _result("reserved-role-ids", OK, "no role carries an id the engine reserves")
    return _result("reserved-role-ids", WARN, "; ".join(
        f"{ROLES_DIR}/{directory}: role id {name!r} is reserved — the tick telemetry records a "
        "role run whose id it cannot recover under that name, so this role's runs read as a "
        "lost attribution; it keeps running, and the fix is to rename the role (a new `id:` "
        "and its directory to match)" for directory, name in found))


def _store_identity_note(repo: Path, before: str | None) -> str:
    """Whether the store's bytes moved — evidence beside the answer, not the answer.

    A store that differs from the pre-rename tree is not by itself a fault: a
    clone that passed through the release which renamed BOTH the declaration
    and the store is perfectly consistent and needs no repair. So the byte
    comparison is reported and never decides the probe.
    """
    baseline = before or pre_032_commit(repo)
    if baseline is None:
        return "no pre-rename commit to compare its bytes against"
    if _git(repo, "cat-file", "-e", f"{baseline}:{SECRETS}").returncode != 0:
        return "it did not exist before the rename"
    moved = _git(repo, "diff", "--quiet", baseline, "--", SECRETS)
    if moved.returncode == 0:
        return "byte-identical to before the rename"
    if moved.returncode == 1:
        return "its bytes differ from before the rename, which is fine when both sides moved together"
    return "git could not compare its bytes"


def probe_credential_store(repo: Path, before: str | None) -> dict:
    """Does every credential every role declares actually resolve in the store?

    That is the question, and byte-identity is not it. A credential name is the
    OWNER's name for a service: the role declares it and the store holds it
    under that spelling, and what breaks a role is the two sides disagreeing —
    not either side having changed. A clone that took a release which renamed
    both is consistent and needs nothing; a clone where only one side moved
    fails at its next tick with «declared secret X is not in the credential
    store», naming a variable the owner never wrote.

    So the engine's own preflight answers it, and the byte comparison rides
    along as evidence.
    """
    runner = repo / ROLES_RUNNER
    if not runner.is_file():
        return _result("credential-store", SKIP,
                       "no roles runner in this clone, so no declaration to resolve")
    if not (repo / SECRETS).is_file():
        return _result("credential-store", SKIP, "no credential store in this clone")
    ran = subprocess.run(
        [sys.executable, str(runner), "validate", "--base", BASE_DIR, "--repo", "."],
        cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    try:
        report = json.loads(ran.stdout or "{}")
    except json.JSONDecodeError:
        return _result("credential-store", SKIP,
                       "the roles preflight did not return a report")
    findings = report.get("findings") or []
    # Only a finding that names a SECRET is about the pair under test. One
    # without it is about the environment doing the checking — no decryption
    # key here, which is normal and not the owner's problem to fix.
    unresolved = [f for f in findings
                  if f.get("secret") and "credential store" in str(f.get("issue", ""))]
    note = _store_identity_note(repo, before)
    if unresolved:
        named = "; ".join(f"{f.get('role')} declares {f.get('secret')}" for f in unresolved[:5])
        return _result("credential-store", FAIL,
                       f"{len(unresolved)} declared credential(s) do not resolve in the store — "
                       f"the role fails at its next tick with a lookup error: {named} ({note})")
    return _result("credential-store", OK,
                   f"every credential every role declares resolves in the store ({note})")


# --------------------------------------------------------------------------- #
# probes — the harness home
# --------------------------------------------------------------------------- #

def ask_installer(repo: Path) -> dict:
    """`install.sh check --json` of the clone under check; `{"broken": why}` when it cannot answer.

    A process of its own: a table the installer cannot read must fail the probes, not this check.
    """
    cli = repo / INSTALLER_CLI
    if not cli.is_file():
        return {"broken": f"this clone has no {INSTALLER_CLI} — run /minder:mem:update"}
    ran = subprocess.run([sys.executable, str(cli), "check", "--json", "--if-present"],
                         cwd=str(repo), capture_output=True, text=True, encoding="utf-8",
                         errors="replace")
    try:
        return json.loads(ran.stdout)
    except json.JSONDecodeError:
        last = (ran.stderr.strip().splitlines() or ["no output"])[-1]
        return {"broken": f"{INSTALL_COMMAND} check could not answer: {last}"}


def _wired(answer: dict, runtime: str = "claude-code") -> dict:
    """What the installer says of one program's home."""
    return answer.get("runtimes", {}).get(runtime, {})


def _rows(answer: dict) -> list[dict]:
    return _wired(answer).get("rows", [])


def _on_older_name(answer: dict) -> list[str]:
    """The entries whose link leads to the older name of the same skill, where its text can be
    read: the installer has not run since the commit that brought the new one. They load."""
    return [row["entry"] for row in _rows(answer) if row["status"] == "older"]


def _wiring_probe(probe: str, answer: dict, mine, extra: list[str], fine: str) -> dict:
    """One probe over the installer's answer: the rows `mine` picks, and `extra` findings."""
    if "broken" in answer:
        return _result(probe, FAIL, answer["broken"])
    here = _wired(answer)
    if here["status"] in ("skipped", "absent"):
        return _result(probe, SKIP, "; ".join(here["actions"] + here["notes"]))
    if here["status"] == "refused":
        return _result(probe, FAIL, "the installer refuses this home: " + "; ".join(here["actions"]))
    rows = [row for row in _rows(answer) if mine(row["entry"])]
    waiting = [f"{row['entry']} {row['detail']}" for row in rows if row["status"] == "waiting"]
    found = [f"{row['entry']}: {row['detail']}" for row in rows
             if row["status"] not in ("ok", "older", "waiting")] + extra
    if found:
        return _result(probe, FAIL, "; ".join(found) + f" — re-run {INSTALL_COMMAND}")
    if waiting:
        return _result(probe, WARN, "; ".join(waiting))
    return _result(probe, OK, f"{len(rows)} {fine}")


def probe_managed_block(home: Path, answer: dict) -> dict:
    former = _read(home / "CLAUDE.md").count(LEGACY_MARKER)
    extra = [f"{former} former marker(s) in {home / 'CLAUDE.md'}"] if former else []
    return _wiring_probe("managed-block", answer, lambda entry: entry == "CLAUDE.md", extra,
                         "current block, importing every global file")


def probe_harness_paths(answer: dict) -> dict:
    return _wiring_probe("harness-paths", answer,
                         lambda entry: entry.startswith((HOT_DIR + "/", "commands/", "agents/")), [],
                         "global files, commands and agents come from this clone")


def probe_codex_wiring(answer: dict) -> dict:
    """The Codex home: the core as text in its `AGENTS.md` and the skills it gets."""
    name = "codex-wiring"
    if "broken" in answer:
        return _result(name, FAIL, answer["broken"])
    codex = _wired(answer, "codex")
    status, rows = codex["status"], codex["rows"]
    notes = "".join(f"; {note}" for note in codex["notes"])
    if status in ("skipped", "absent", "declined", "unanswered"):
        return _result(name, SKIP, "; ".join(codex["actions"] + codex["notes"]))
    if status == "refused":
        return _result(name, FAIL, "the installer refuses this home: " + "; ".join(codex["actions"]))
    if status == "stale":
        return _result(name, FAIL, "; ".join(f"{row['entry']}: {row['detail']}" for row in rows
                                             if row["status"] not in ("ok", "waiting"))
                       + f" — re-run {INSTALL_COMMAND}" + notes)
    waiting = [f"{row['entry']} {row['detail']}" for row in rows if row["status"] == "waiting"]
    if waiting:
        return _result(name, WARN, "; ".join(waiting) + notes)
    return _result(name, OK, f"the core and {len(rows) - 1} skills stand in {codex['home']}" + notes)


def _managed_block(text: str) -> str | None:
    lines = text.replace("\r", "").splitlines()
    begin = next((n for n, ln in enumerate(lines) if CURRENT_MARKER in ln), None)
    if begin is None:
        return None
    end = next((n for n in range(begin + 1, len(lines)) if "MINDER-MEMORY END" in lines[n]), len(lines))
    return "\n".join(lines[begin + 1:end])


def probe_rules_dir_clean(home: Path, repo: Path) -> dict:
    """Nothing of the engine's may sit in `rules/`, and the block may not import from it.

    Claude Code loads `rules/` by itself, so a link of ours left there loads in
    every session beside the managed block — the doctrine included, which
    belongs to this repository only. What the installer removes is decided by
    the same function the installer asks (`lib.ownership`) — the engine's
    retired links into any clone, live or dangling — so a failure here always
    names something one re-run changes. An owner's own file under a retired
    name is reported with the file it now loads beside; anything else is
    somebody's.
    """
    if not home.is_dir():
        return _result("rules-dir-clean", SKIP, f"no harness home at {home}")
    problems: list[str] = []
    notes: list[str] = []
    claude_md = home / "CLAUDE.md"
    if claude_md.is_file():
        text = _read(claude_md)
        block = _managed_block(text)
        if block is not None and "~/.claude/rules/" in block:
            problems.append(f"the managed block in {claude_md} still imports from ~/.claude/rules/")
        # Older setup docs had users add some of these imports by hand,
        # outside the block. Nothing of theirs is rewritten; the check names
        # the line, which now imports a link that no longer exists.
        # A former-name block is the managed-block probe's finding, not this one's.
        outside = "" if LEGACY_MARKER in text else text.replace(block or "", "")
        for name in ownership.ENGINE_RETIRED_RULE_TARGETS:
            if f"@~/.claude/rules/{name}" in outside:
                problems.append(f"{claude_md} imports ~/.claude/rules/{name} outside the managed block — "
                                f"delete that line; the block imports the file from ~/.claude/{HOT_DIR}/")
    ours = set(ownership.removable_retired_rule_links(home, repo))
    rules = home / "rules"
    for entry in sorted(rules.iterdir()) if rules.is_dir() else []:
        retired = ownership.ENGINE_RETIRED_RULE_TARGETS.get(entry.name)
        if not entry.is_symlink():
            if retired is not None:
                notes.append(f"{entry} is a file of your own under a name the engine once used there; "
                             f"it loads beside {HOT_DIR}/{entry.name} if that exists — keep one")
            continue
        target = ownership.link_target(entry)
        if target is None:
            continue
        if entry in ours:
            state = "" if entry.exists() else ", dangling"
            problems.append(f"{entry} -> {target} (the engine's{state} — re-run "
                            "bash integrations/claude-code/install.sh; it removes these "
                            "wherever they point)")
        elif retired is None and ownership.path_within(target, repo):
            notes.append(f"{entry.name} links into this clone under a name of your own "
                         "and is yours, left alone")
    note = ("; " + "; ".join(notes)) if notes else ""
    if problems:
        return _result("rules-dir-clean", FAIL, "; ".join(problems) + note)
    return _result("rules-dir-clean", OK,
                   "no engine link in ~/.claude/rules/ and the block imports none from it" + note)


def shipped_skill_names(repo: Path) -> list[str] | None:
    """The engine skills this clone ships, by directory name; None without a skill source."""
    found = ownership.skill_sources(repo)
    return sorted(name for name in found if name.startswith(SKILL_PREFIX)) if found else None


def probe_skill_count(home: Path, repo: Path, answer: dict) -> dict:
    """The engine skills in the harness home are exactly the ones this clone ships, and are its own.

    Compared as sets: one link missing and one foreign link add up to the right
    number and are still two defects. An owner's own skill (any name outside
    the engine's prefix) is not the engine's to compare. A link to the older name of the
    same skill works and counts; `moved-paths` says that the installer has yet to run.
    """
    expected = shipped_skill_names(repo)
    if expected is None:
        return _result("skill-count", FAIL,
                       f"this clone holds no skill source at {SKILLS_SOURCE_REL}/, so no "
                       "skill can resolve — run /minder:mem:update (or `bash scripts/"
                       "sync_engine.sh`) to restore the engine files, then re-run this check")
    folder = home / "skills"
    present = [p.name for p in folder.iterdir()] if folder.is_dir() else []
    foreign = sorted(name for name in present
                     if name.startswith(SKILL_PREFIX) and name not in expected)
    extra = ["not shipped by this clone: " + ", ".join(foreign)] if foreign else []
    return _wiring_probe("skill-count", answer,
                         lambda entry: entry.startswith("skills/")
                         and entry[len("skills/"):] in expected, extra,
                         "skills — every skill this clone ships")


def _texts_below(path: Path) -> dict[str, bytes]:
    """What a skill folder or a prompt file holds, line endings aside; build artifacts are no text."""
    files = [path] if path.is_file() else \
        [p for p in path.rglob("*") if p.is_file() and not is_build_artifact(p.relative_to(path).as_posix())]
    return {p.relative_to(path).as_posix(): p.read_bytes().replace(b"\r\n", b"\n") for p in files}


def probe_moved_paths(home: Path, repo: Path, answer: dict) -> dict:
    """Does the copy at a published older name still hold the text the engine runs, and has
    this machine followed the move?

    An edit at an old name changes nothing that runs from the new one, and nothing else says
    so. `warn`, never `fail`: the edit is the owner's. In the source an old name is a link to
    the new place and always equal. Writes nothing.
    """
    name = "moved-paths"
    pairs = [(old, new) for old, new in ownership.MOVED.items()
             if (repo / old).exists() and (repo / new).exists()]
    if not pairs:
        return _result(name, SKIP, "this clone holds no path at both its older and its new name")
    found = []
    for old, new in pairs:
        if (repo / old).resolve() == (repo / new).resolve():
            continue
        try:
            if _texts_below(repo / old) == _texts_below(repo / new):
                continue
        except OSError as exc:
            found.append(f"{old}: could not be compared with {new}: {exc}")
            continue
        said = f"{old} differs from {new}, the one the engine runs"
        link = home / "skills" / Path(old).name
        if link.is_symlink() and link.resolve() == (repo / old).resolve():
            said += f"; {link} still leads to the older one"
        elif old.endswith(".md"):
            said += "; a loader line saved in your scheduler may still read the older one"
        found.append(said)
    said = ["; ".join(found) + ". Carry your change over to the new path, or take the release's "
            "text at the older one"] if found else []
    behind = _on_older_name(answer)
    if behind:
        said.append(f"{len(behind)} skill link(s) of this machine lead to the older name and work; "
                    f"the installer has not run since the move was committed — run {INSTALL_COMMAND}")
    if said:
        return _result(name, WARN, ". ".join(said))
    return _result(name, OK, f"{len(pairs)} older name(s) hold the text of the new place")


def probe_legacy_harness_entries(home: Path) -> dict:
    """Anything named after the former product under the harness home.

    A hit is not a link the migration overlooked — it is a stub of the old
    wiring sitting beside the new one, and a session that resolves it loads a
    rule or a skill that no longer exists.
    """
    if not home.is_dir():
        return _result("legacy-harness-entries", SKIP, f"no harness home at {home}")
    hits: list[str] = []
    theirs: list[str] = []
    for sub in HARNESS_SUBDIRS:
        d = home / sub
        if not d.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(d, followlinks=False):
            for name in list(dirnames) + list(filenames):
                if LEGACY_TOKEN not in name.lower():
                    continue
                if ownership.is_engine_legacy_harness_entry(name, sub):
                    hits.append(os.path.join(dirpath, name))
                else:
                    theirs.append(os.path.join(dirpath, name))
    mine = (f"; {len(theirs)} entr(y/ies) carrying that word are yours, not the "
            "engine's, and were left alone" if theirs else "")
    if not hits:
        return _result("legacy-harness-entries", OK,
                       "no harness entry the engine shipped under its former name remains" + mine)
    return _result("legacy-harness-entries", FAIL,
                   f"{len(hits)} leftover entr(y/ies): " + ", ".join(sorted(hits)[:8]) + mine)


def probe_foreign_dangling(home: Path, repo: Path) -> dict:
    """Dangling links that are not ours — reported, never touched.

    Always `ok`: somebody else's broken link is not this update's business, and
    a check that fails on it would teach its reader to ignore failures.
    """
    if not home.is_dir():
        return _result("foreign-dangling-links", SKIP, f"no harness home at {home}")
    repo = repo.resolve()
    foreign: list[str] = []
    for sub in HARNESS_SUBDIRS:
        d = home / sub
        if not d.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(d, followlinks=False):
            for name in list(dirnames) + list(filenames):
                entry = Path(dirpath) / name
                if not entry.is_symlink() or entry.exists():
                    continue
                try:
                    raw = os.readlink(entry)
                except OSError:
                    continue
                target = Path(raw) if os.path.isabs(raw) else entry.parent / raw
                target = Path(os.path.normpath(target))
                if target == repo or repo in target.parents:
                    continue
                foreign.append(f"{entry} -> {raw}")
    if not foreign:
        return _result("foreign-dangling-links", OK, "no foreign dangling link")
    return _result("foreign-dangling-links", OK,
                   f"{len(foreign)} dangling link(s) belonging to something else, left alone: "
                   + ", ".join(sorted(foreign)[:8]))


# --------------------------------------------------------------------------- #
# driver
# --------------------------------------------------------------------------- #

def run(repo: Path, home: Path, *, remote: str, branch: str, before: str | None) -> list[dict]:
    fetched = fetch_probe_ref(repo, remote, branch)
    try:
        return _run_probes(repo, home, fetched, remote=remote, branch=branch, before=before)
    finally:
        drop_probe_ref(repo, fetched)


def _run_probes(repo: Path, home: Path, fetched: str | None, *, remote: str, branch: str,
                before: str | None) -> list[dict]:
    wiring = ask_installer(repo)
    return [
        probe_version(repo, remote, branch, fetched),
        probe_registry_spec(repo, fetched, remote, branch),
        probe_dev_canon(repo, fetched, remote, branch),
        probe_dev_divergence(repo, fetched, remote, branch),
        probe_kept_local_retired_docs(repo, fetched, remote, branch),
        probe_conflict_markers(repo),
        probe_clone_residue(repo),
        probe_own_name_damage(repo),
        probe_dashboard(repo),
        probe_sources(repo),
        probe_ledger(repo),
        probe_roles(repo, before),
        probe_reserved_role_ids(repo),
        probe_credential_store(repo, before),
        probe_managed_block(home, wiring),
        probe_harness_paths(wiring),
        probe_codex_wiring(wiring),
        probe_rules_dir_clean(home, repo),
        probe_skill_count(home, repo, wiring),
        probe_moved_paths(home, repo, wiring),
        probe_legacy_harness_entries(home),
        probe_foreign_dangling(home, repo),
    ]


def render(results: list[dict], repo: Path, home: Path) -> str:
    lines = [f"post-update check — clone {repo}, harness home {home}", ""]
    for r in results:
        mark = {OK: "ok  ", FAIL: "FAIL", WARN: "warn", SKIP: "skip"}[r["status"]]
        lines.append(f"  [{mark}] {r['probe']}: {r['evidence']}")
    failed = [r["probe"] for r in results if r["status"] == FAIL]
    warned = [r["probe"] for r in results if r["status"] == WARN]
    skipped = [r["probe"] for r in results if r["status"] == SKIP]
    lines.append("")
    if failed:
        lines.append(f"{len(failed)} probe(s) failed: " + ", ".join(failed))
    elif warned:
        lines.append(f"no probe failed; {len(warned)} warning(s), each closed by the step it "
                     "names: " + ", ".join(warned)
                     + (f"; {len(skipped)} not applicable here" if skipped else ""))
    else:
        lines.append("every probe that could be asked came back right"
                     + (f"; {len(skipped)} not applicable here" if skipped else ""))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    configure_std_streams()
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo-root", default=".", help="the clone to check (default: cwd)")
    ap.add_argument("--remote", default=os.environ.get("ENGINE_SYNC_REMOTE") or "upstream")
    ap.add_argument("--branch", default=os.environ.get("ENGINE_SYNC_BRANCH") or "main")
    ap.add_argument("--before", default=None,
                    help="the commit the update started from, for before/after comparisons")
    ap.add_argument("--json", action="store_true", help="print the report as JSON")
    args = ap.parse_args(argv)

    repo = Path(args.repo_root).resolve()
    top = subprocess.run(["git", "-C", str(repo), "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if top.returncode != 0 or not top.stdout.strip():
        print(f"check_update: {repo} is not a git clone — nothing to check", file=sys.stderr)
        return 2
    repo = Path(top.stdout.strip()).resolve()
    if not (repo / VERSION_FILE).is_file():
        print(f"check_update: {repo} carries no {VERSION_FILE} — this is not an engine clone",
              file=sys.stderr)
        return 2

    home = ownership.claude_home()
    results = run(repo, home, remote=args.remote, branch=args.branch, before=args.before)
    if args.json:
        print(json.dumps({"repo": str(repo), "home": str(home), "probes": results},
                         ensure_ascii=False, sort_keys=True, indent=1))
    else:
        print(render(results, repo, home))
    return 1 if any(r["status"] == FAIL for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
