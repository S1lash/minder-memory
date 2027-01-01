# Contributing

Engine improvements — skills, scripts, system docs —
are welcome. Personal data layers are not.

## What is "engine"

`.engine-manifest.yml` at the repo root is the source of truth. The
`engine:` and `template:` sections list every path that ships from the
upstream skeleton to user clones. Inside your base (`zettelkasten/`),
anything those sections do not ship is your own data and stays in your
repo. Outside the base, what is yours is what the engine declares as
yours in `scripts/lib/ownership.py` — `upstream-notes/`, where your agent
drafts contribution notes — plus your own `AGENTS.local.md`; any other
path there is treated as the engine's.

What each kind of engine path is for: `dev/map.md → Part kinds`.

Notably **not** engine: `.github/` is owner-only CI (the
user's clone stays CI-free by design — engine quality is upstream's
concern), and the repo root `README.md` is the maintainer's own; the
public one ships from `README.template.md`.

Tell your agent once that this copy is a fork, or write it into `AGENTS.local.md`; `AGENTS.md` says
the rest.

## Workflow

1. Fork the upstream skeleton (the public `minder-memory` repo) and work
   in that fork — never in the clone that holds your base, where a file
   you change stops receiving the engine's updates. An agent that meets an engine
   defect in your base drafts a contribution note in `upstream-notes/`
   for you to forward, and edits nothing
   (`docs/upstream-sync.md → While an engine fix is pending`).
2. Branch off `main` (`feat/<short-slug>` or `fix/<short-slug>`).
3. Make engine changes only — never touch a path outside the manifest.
   A `template:` path is edited **only** for its spec portion (a
   canonical set, a format rule, an example value), never for the
   owner-mutable rows beside it; when a template has a live sibling in
   this repo, both move in the same change or neither does.
4. Run every check before you open the pull request:
   `python3 scripts/verify.py`. Your fork has no CI, so the checks run on your
   machine, and the maintainer runs them again before merging. `--list` names
   what each one guards. The one most likely to stop you is portability: it
   names the construct, why it breaks on another system, and what to write
   instead (`dev/scripts.md → Portability`).
5. Leave `integrations/VERSION` alone; the maintainer sets it at release. Write
   what a user will notice under `Unreleased` in `docs/CHANGELOG.md`. A change
   that needs more than new files on a user's machine brings a migration
   (`scripts/migrations/README.md`).
6. Open a pull request against `main`. Say what a user will see and how you
   proved it, and end the text with the lines of
   `dev/closure.md → The change description`.

## Style

- Engine docs follow `dev/writing.md` — describe current
  behaviour, no version refs / phase narratives / rename history.
- Engine prompts never hardcode a person's name. When personal
  attribution is needed, read `_system/SOUL.md` `## Identity` `Name:`
  at runtime.
- Tests live under `zettelkasten/_system/scripts/tests/` (pytest).

## What does NOT belong upstream

- Anyone's `_records/`, `_sources/`, PARA notes, constitution
  principles, SOUL/PEOPLE/PROJECTS/TAGS values.
- Examples that name a real person. Use `john-doe` / `ivan-petrov`
  placeholders.
- Personal `~/.claude/` rules or memory files.
- Your migration ledger (`.engine-migrations.jsonl`, and the older flat
  `.engine-migrations-applied` if your clone still carries one).

## How a change reaches users

The maintainer merges it into the source repository and publishes a release
(`dev/release.md`). Users receive it with their next update
(`docs/upstream-sync.md`).
