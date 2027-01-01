# Closure

Owns: what moves with a change, per part kind; when a change is done; engine and owner data in separate commits; the change description.

Not here → where a part lives: `dev/map.md`.
Not here → recipes for adding one more of each part kind: `dev/extending.md`.
Not here → versioning and the release: `dev/release.md`.

A change lands whole or it is not done. A fact updated in one home with its echoes left stale is a hole
the next session inherits without knowing, and holes compound until two of them meet in a failure
nobody can trace. Parents: `dev/principles.md → One home per fact` and
`dev/principles.md → Do it hard now`.

## The closure list

Before calling a change done, enumerate every surface it touches and confirm each moved in the same
change. The list is open; these are the surfaces changes most often reach:

- the contract the behaviour belongs to, and the code that implements it;
- every SKILL the change touches, and every SKILL that restates or cites what changed;
- tick prompts, the role frame, templates and their live siblings;
- `dev/` itself — the router, the file whose rule the change follows or changes, the glossary when a name
  changes;
- `.engine-manifest.yml` — a new shipped path, and `retired:` for every shipped path the change deletes;
- a migration when users must receive more than the new files (`dev/users.md → Migration kinds and order`);
- tests, including the regression test of every defect the change fixes;
- `docs/` and the `docs/CHANGELOG.md` entry under `Unreleased`, written for users;
- the version, per `dev/release.md`.

## What moves, per part kind

The starting list for each kind in `dev/map.md → Part kinds`. A change to a part moves what its row
names, in the same change; the row is where to start, the closure list above is where to finish.

| kind | moves with it |
|---|---|
| Entry file | the `dev/` file each Authorship fact points at; `dev/README.md` when routing changes |
| Author canon | `dev/README.md` (router and kinds); the `Owns:` and Not here lines of every neighbour the change touches; the `dev/review.md` check that asks the changed section; `dev/decisions.md` when a file is added, merged or retired; the Authorship section of `AGENTS.md` when a pointer target moves |
| Contract doc | every SKILL that cites or restates the contract; every anchor pointing into the changed heading; the quick references in `zettelkasten/5_skills/` that summarise it; `docs/` that explain it to users; for the batch-manifest schema, its fixtures in `zettelkasten/_system/docs/manifest-schema/fixtures/`, which must keep validating |
| Global-core file | its row in `GLOBAL_FILES` in `scripts/install/tables.py` when a file is added or removed, from which the block, the links and the probes follow; the machine wiring of existing users (`dev/users.md → Migrations and machine wiring`); edited in a worktree, because the installed links point at the main checkout and an edit there is live on the machine at once |
| Skill | its discovery entry under `.claude/skills/`; the tick prompts that run it; its quick reference in `zettelkasten/5_skills/`; `docs/` that name it; every SKILL that restates its contract; the examples in its body, run as written; for a step a run must take, its row in `scripts/scheduler/run-steps.json` and its proof in `scripts/scheduler/step_checks*.py` — a renamed heading moves the row too |
| Role frame | `/minder:mem:roles` and the role skills that assemble the prompt; `zettelkasten/_system/scripts/roles_guard.py` when the allowed writes change |
| Hook | its registration in `.claude/settings.json`; the script that holds the same safety (`dev/principles.md → Hooks accelerate, scripts enforce`); `PROMPTS` in `.claude/hooks/tick_guard.py` when ticks change |
| Tick | `PROMPTS` in `.claude/hooks/tick_guard.py`; `integrations/scheduler/README.md`; `docs/scheduling.md`; users' saved routine prompts when a prompt path changes (`dev/users.md → Published interfaces and forwarders`) |
| Migration | its test suite (`scripts/check_migration_coverage.py`); `scripts/migrations/README.md` when it adds a helper or a kind of migration; the `docs/CHANGELOG.md` entry |
| Engine script | its tests; its row in `scripts/lib/invariants.py` when it is a gate; `retired:` when it is removed; the consumers its header names |
| Installer | `uninstall` and `check` in `scripts/install/`; `scripts/lib/ownership.py`; the probes in `scripts/check_update.py`, computed from `check`; the generated table in `docs/runtimes.md`; how existing machines receive the new wiring (`dev/users.md → Migrations and machine wiring`); `docs/onboarding.md` |
| Pipeline script | its tests in `zettelkasten/_system/scripts/tests/`; the SKILL steps that call it; the contract it implements |
| Registry | its template and live sibling (below); the readers its header names; `scripts/check_registries.py`; `zettelkasten/_system/registries/spec-sections-history.json` when a spec section changes |
| Lens | its row in `zettelkasten/_system/registries/AGENT_LENSES.md`; its entry in `SHIPPED_LENSES` of `scripts/lib/ownership.py`; the lens frame contract when the lens's output changes shape |
| Owner-data seed | its live sibling in the maintainer's base; the `template:` section and its seed contract (`scripts/check_seed_contract.py`); a post-update step for existing users when they need the new content (`dev/registries.md`) |
| Base scaffolding | `/minder:mem:bootstrap` and `/minder:mem:process`, which read it; the personal-data check over anything seeded into a new base |
| Quick reference | the skill or contract it summarises |
| User doc | `README.template.md` and `CONTRIBUTING.md` when they say the same thing; the vault's help copies, which `integrations/obsidian/seed.sh` regenerates from `docs/` |
| External integration | `integrations/obsidian/seed.sh` and the installer that calls it; `docs/obsidian.md`; the MCP instructions that name base paths |
| Repository meta | `integrations/VERSION` with its `docs/CHANGELOG.md` entry (`dev/release.md`); `.gitattributes` when an append-only file is added or removed |

A path that moves also gets its row in `MOVED` in `scripts/lib/ownership.py` when something outside the
clone holds the old name, and the older name stays (`dev/extending.md → Moving or renaming a shipped path`).

## Templates and their live siblings

A template that seeds owner data, and the live file seeded from it in the maintainer's base, move
together or not at all. The spec portion — canonical sets, format rules, heuristics, example values — is
edited in the template, because a user's clone only ever receives the template; the owner-mutable rows
beside it diverge by design. For a registry that declares its spec sections in its template's header,
`scripts/lib/spec_sections.py` is the only writer of the live file's spec sections: after editing the
template, run `python3 scripts/lib/spec_sections.py --apply`, then `--write-history`, which regenerates the
provenance a user's clone reads. `python3 scripts/verify.py` compares template and live where the spec is
declared.

## Grep of an old name

A rename or a move is closed when a search for the old name returns zero outside the places that keep it
on purpose. Search every form the name takes — path and slug spellings, brace forms, case, the short and
long forms, other languages — and every positional reference ("the table above", "§N") that the move made
false. When content merges or moves, compare the union of what left with what arrived: an item dropped in
a merge is invisible to every other check. Rewrite each referrer to the exact new home in the same change;
a tombstone at the old spot is a defect (`dev/writing.md → The present-tense defect list`).

## Every caller of a changed contract

A changed contract — a script's arguments, a file's shape, a skill's output — is closed when every caller
is updated. Search for every caller, update each, and run the examples in each SKILL that calls it as
written: an example with a flag that no longer exists is a defect a user will hit first.

## Temporary and acceptance artefacts

Temporary files, probe outputs, extra worktrees, stashes and backups the change created are removed
before it is called done. Evidence the change is accepted on — a walkthrough's output, a run's transcript,
a measured comparison — is kept in a durable place the change description names, never in a temporary
directory the machine clears.

## Commits

Engine changes and owner-data changes go in separate commits, split by the engine's own classifier
(`scripts/lib/manifest.py`, or `scripts/scheduler/_classify_paths.py` for a list of paths), never by a
filename pattern. Owner data is committed through `/minder:mem:save`. A mixed commit blurs the boundary
the release extracts the engine on, and a pattern drawn by hand is the boundary one notch off.

## The change description

Every engine change carries three lines in the message of the commit that puts it on `main`, and in its
pull-request body when it has one:

- `Engine canon: <canon file and heading — evidence> | parked: <case> | nothing — <why>` — what the next
  engine session must not rediscover, filed where it belongs (`dev/README.md → How this canon changes`);
- `dev rows: <rows worked under>` — the router rows of `dev/README.md` the change followed;
- `Proof: <scenarios | walk | fleet | replay> — <result file or run link, verdict> | tests only — <why nobody else meets it>`
  — how the change was proven where it is first met (`dev/verification.md → Which proof a change needs`);
  two proofs are parted by a semicolon.

`python3 scripts/verify.py --pr-draft` maps the changed paths to their kinds and router rows, prints the
three lines pre-filled with the proofs those kinds suggest, and lists the co-movers of those kinds; the review reports a missing line as "not run".
The description also says what the change does to an existing user's clone, how it was verified, and what
it leaves out.

## When a change is done

When every item above holds for it: the closure list enumerated and each surface moved; the kind rows
walked; the old names gone; callers updated; temporary artefacts removed and acceptance evidence kept;
commits split; the description written; and the proof of `dev/verification.md` gathered. What done
means for the change's journey to every user is `dev/model.md → What done means`.
