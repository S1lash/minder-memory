# Users and their machines

Owns: the update contract; migrations vs machine wiring; the crossing update; published interfaces and forwarders; repairing what a defect left behind; migration and its test; the host-harness lens; what a run needs from outside the repository.

Not here → how to prove a change works: `dev/verification.md`.
Not here → versioning and the release: `dev/release.md`.
Not here → what is where: `dev/map.md`.

Every engine change reaches clones the maintainer never sees: on Windows, macOS and Linux, on several
devices of one user, in cloud ticks that start from a fresh clone, inside harnesses the engine did not
build. This file is how a change gets there safely. Parent: `dev/principles.md → Users first`.

## The update contract

A user updates by running `/minder:mem:update` (or, without an agent, `scripts/sync_engine.sh`). After
that the agent does all of it: the user does nothing by hand, and nothing the change needs is left
behind for them to discover. A change whose delivery includes "the user should then run …" is not
finished until the agent runs it as part of the update — a step left to a person is a step most clones
never take.

What the update does, in order, is the contract every change relies on. It fetches and pins one commit;
`scripts/lib/landing.py` compares every engine file, and a file of the owner's in the way or an
uncommitted engine edit stops the update before anything is written. `scripts/` lands first, then the
rest; `scripts/retire_paths.py` removes what the manifest lists under `retired:`, a document only where its
recorded home (`dev/map.md → Retired engine documents`) stands in the clone; the vault's help pages
are refreshed; `scripts/run_migrations.py` runs the pending migrations; `scripts/lib/spec_sections.py`
brings the engine text inside the owner's registries up to date; the installer refreshes the home, only
where this clone is the one wired there; `scripts/check_update.py` proves the result — the skill runs it,
the sync script ends by naming it; the commit holds exactly the files
the update wrote. The two entry points
share this order and these programs. Every step does nothing when there is nothing to do, and none is
skipped because the versions are equal, so a second run finishes what an interrupted one left.

An engine file the owner changed and committed is kept, and named: by the skill as a question, by the
script with the command that takes the release's version. Whose text a file holds is read from the
releases' own history, so it holds for a clone made from a template, which shares no commit with them.
A skill's file and its copies in `.claude/skills/` and `.agents/skills/` get one answer. A file git ignores
and does not track is this machine's own: the update neither removes it nor commits it.

What the update wrote is recorded while it writes, in the clone's git folder, from the first landed file
until the commit succeeds: `landing.py land` records its files before it touches them, and every other
step runs through `landing.py step`, which compares the clone right before and right after that one
command; it reads only files whose size or time moved, and one it cannot read stays the owner's. A new
step of the update runs through it too, in both entry points.

The owner may save a note while a step runs, or edit a file after a crash and before the retry. So a file
that moved is the update's only when its whole text is accounted for, and any other is named, left out of
the commit and, where it is an engine file, stops the retry. `Explained` in `landing.py` accounts for the
release's text, the vault's copies of engine pages, the ledger, the product's rename (migration 032) and
the engine's sections in a registry, by making the text again. **Every program that writes into the
owner's files names what it writes**, or its work stays out of the commit that records it as done: through
`landing.Work` in Python, `landing.py wrote` in a shell script; how is
`scripts/migrations/README.md → Convention`. In a run that is no update both do nothing.

An older program runs the migrations with no such record, and its commit may never come. The runner then
keeps what they name, and the next `landing.py begin` takes in the committed files they changed, so the
ledger and the conversions it speaks of go into one commit.

`scripts/retire_paths.py` keeps a retired path below a linked folder and names it: what stands there is
outside the clone. A preview writes nothing, so `--dry-run` refuses `--self-heal`.

## Migrations and machine wiring

Two different things change on a user's side, and they travel differently.

- **Content of the clone** — a file moved, a state file reshaped, owner data repaired. A migration in
  `scripts/migrations/` does it once per clone, and the ledger the update commits with the clone records
  that it ran. Because the ledger travels with the clone, a second device that pulls the updated clone
  finds the migration recorded and does not run it.
- **Wiring of a machine** — the block, links and discovery entries the installer writes into a runtime's
  user home. They live on each machine, outside the clone, and change only when
  `integrations/claude-code/install.sh` runs on that machine; it is idempotent, so running it again is
  safe. `install.sh check` says how a machine stands without writing.

A migration that runs the installer starts `scripts/install/run.sh apply --if-present`, never the wrapper: an
update that carries out migrations alone has landed `scripts/` and not the wrapper beside it. It treats exit 3 —
another live clone, a worktree, a home never wired or unwired by its owner — as nothing to do here, says so and
succeeds; 1 and 2 are failures.

So a change to machine wiring states how it reaches every machine that already holds the old wiring —
the device that ran the update and every device that only pulls. Wiring delivered by a migration alone
reaches only the machine that ran it.

## Migration kinds and order

A change needs a migration when users must do anything other than receive the new files: a path moves, a
state file changes shape, wiring changes. An additive change — a new skill, a new doc, a new script — needs
none (`scripts/migrations/README.md → When to author one`).

Every migration declares its kind, by one question: after it fails, is continuing the update dangerous?
`structural` aborts the update and stays unrecorded so the next update resumes there; `heal` is recorded
`partial`, the update continues, and it is retried next time. A repair of old data or a notice is a
`heal`: it must never be able to block a future update. A migration recorded as applied never runs again,
so improving it later reaches only clones that have not run it yet. The full convention and the chain's
floor are `scripts/migrations/README.md → Convention` and `scripts/migrations/README.md → The floor`.

## The old text runs the crossing update

The update a user runs is the text already on their machine — the update skill of the release they hold,
possibly months old, the sync script of that release, their saved scheduler prompts. Design every change
so that this old text carries it across:

- `scripts/` lands before anything else is read (the update skill's first step; `--self-heal` for the
  sync script), so a migration may rely on `scripts/` and on itself — nothing else is guaranteed to have
  arrived when it runs.
- `scripts/lib/landing.py` reads the manifest of the fetched release, so a path newly added to `engine:`
  lands on the same update. An update skill that walks the clone's own manifest misses it; the next
  update lands it, though the two versions are equal by then.
- A path upstream no longer ships is left in place by the copy step and removed only through `retired:`.
- A file under `scripts/` that 1.7.0 shipped stays while 1.7.0 is a supported start, with a line in it that
  says so: that release's own `sync_engine.sh` runs the first half of the update and stops on a deletion
  there. `scripts/check_retirements.py` refuses its `retired:` row.
- What an old text overwrites before any new code runs, only the page a user reads first can save:
  `docs/upstream-sync.md → Routine sync (script — CI / power users)` and the release's CHANGELOG entry ask
  for a commit of `scripts/` before the update.
- The `sync_engine.sh` of 1.0.0 to 1.8.0 reads the new manifest and empties `.claude/skills/` when that
  very folder is listed, so the manifest names each skill's folder there and the owner's own stay. The
  one of 0.69.0 reads the clone's own manifest, and nothing in a new release reaches it.
- An owner may throw an uncommitted update away, and the untracked ledger stays. Each line of it names the
  release it ran for; a migration recorded for another release than the committed one runs again, unless
  the record of the running update holds the ledger (`undone` in `scripts/lib/migrations.py`).
- A protection against an old update's behaviour goes into the first code the new tree executes, and is
  tested from the old version, never only from the new one. `scripts/lib/kept.py` is one: an older text
  may empty `.claude/skills/`, so the inventory it asks for first copies what git does not hold there into
  the clone's git folder, and migration 039 writes back what a commit of the owner's held.
- What an old text cannot bring, a `heal` migration asks for in a form that text carries out: a command
  to run after the commit, in the same session (`scripts/migrations/039-finish-the-move.sh`).

## Published interfaces and forwarders

A path something outside the clone holds is a published interface: a scheduler's saved prompt, a link in
a runtime's user home, a host harness's check, a file the user's README names. Moving one follows
`dev/principles.md → Published interfaces move only behind forwarders`: one release, heal migrations the
agent runs, a forwarder at the old path for as long as a supported release can reference it, a
reconciliation step for every store outside the clone, a CHANGELOG line, and a decision entry. Skill
names, the block markers, the base line, the inbox entry points and the connector name never
move. Before moving anything, list every consumer outside the code — `dev/map.md` names them per part
kind — and ask what problem the move solves; the procedure is `dev/extending.md → Moving or renaming a shipped path`.

`MOVED` in `scripts/lib/ownership.py` is the one table of old names and their new places. An old name
holds the full current text, not a pointer, so it needs no model step and an unattended run opens it as
before: in the source it is a link, in a release a real file. A program that prints, opens or copies such
a path asks `ownership.resolve`, because a clone whose first update was run by an older text may hold the
old names only.

The promise is one of three: **never moves** — nothing can forward it; **answers at its old name** — the
content may move, the old name stays; **stays at its path**. Adding a row is free, and
`scripts/check_composition.py` checks each path and each skill name in it.

| interface | promise | held by |
|---|---|---|
| the skill names `/minder:mem:…` with their arguments | never moves | the owner's habits, notes, routines and a host's own rules |
| `/minder:mem:search` | never moves | the same |
| `/minder:mem:recap` | never moves | the same |
| the `MINDER-MEMORY BEGIN` and `MINDER-MEMORY END` block markers | never moves | the instruction file of every wired home; other tools that edit it |
| the `**Minder Memory base:**` line of the managed block | never moves | tools that find the base by it |
| `~/.claude/minder-memory/<file>`, the names in the managed folder | never moves | the managed block; a host harness's check |
| `_sources/inbox/<source>/`, where material enters the base | never moves | collectors, phones, other tools |
| the MCP connector name `minder-memory` | never moves | the runtime's connector settings |
| the old names in `MOVED` | answers at its old name | links in wired homes; loader lines saved in a scheduler |
| `integrations/skills/` | stays at its path | links in wired homes |
| `.agents/skills/` | stays at its path | links in wired Codex homes; agents that look for a project's skills there |
| `integrations/scheduler/` | stays at its path | loader lines saved in a scheduler |
| `integrations/claude-code/install.sh` | stays at its path | the seeded README; a host's setup script |
| the JSON of `install.sh check --json` | never moves: keys are only added | programs that manage a machine |
| `integrations/claude-code/uninstall.sh` | stays at its path | the seeded README; a host's setup script |
| `integrations/claude-code/SETUP_PROMPT.md` | stays at its path | whoever kept a link to it to set up a machine by an agent |
| `docs/upgrade-1.0.0.md` | stays at its path while the floor is below 1.0.0 | the update text of every release since |
| `scripts/sync_engine.sh` | stays at its path | update texts already on users' machines; what a migration asks an agent to run |

## Compatibility follows deployed instances

Effort on compatibility goes where clones exist: every release from the floor up updates to the current
one in a single update, and a clone below the floor takes the two steps the floor prescribes. A new file never breaks an existing one; a new
frontmatter field is optional for the files that predate it; a reader tolerates the shape every
supported release wrote.

## Repairing what a defect left behind

Fixing the producer stops new damage; the output it already wrote is still in the owner's base and in
every user's. Decide how it leaves, in this order:

1. **The producer's next run reconciles its own output.** Preferred wherever the artefact can be
   derived again from data the clone still holds: the consumer rebuilds it instead of trusting a file
   written once.
2. **A post-update command the agent runs**, through the owning skill, that resumes if interrupted. A
   migration may ask for it; the update captures the request and runs it after its commit.
3. **A migration that writes owner data**, only under all five conditions of
   `scripts/migrations/README.md → Convention`. Anything they do not settle is reported and asked.

Whatever the rung, a repair never writes reconstructed state over what the owner holds now: plan it
against the real base, read the planned diffs before applying, write only what is absent and untouched,
regenerate what is derived, report the rest. It moves before it deletes, refuses a symlinked or dirty
target, and names what it kept and why. A repair that guesses is a second data-loss event.

## New features reach every user

A new feature is on for new and existing users alike unless it ships as a draft, and a draft says what
it needs before it can be switched on. Existing users receive it through the update with nothing to do;
a feature that needs a row in the owner's own registry gets it through the owning skill as a post-update
step (`dev/registries.md`).

## For me and for users

Every fix answers two questions. Users: how does the repair reach each of their clones and machines?
The maintainer: the maintainer's clone is upstream and does not update from itself, so a migration it
ships does not run there — what brings the maintainer's own base and machine to the same state? A fix
that answers only one of them leaves the other broken.

## Migration and its test

A migration ships with a suite that executes it, on fixtures shaped like the clones it will meet —
`scripts/check_migration_coverage.py` refuses one without, and reads coverage from the test's syntax, not
from a name. The test runs the migration from the starting states that exist: the floor, the release
before, a clone that already ran it (the second run is a no-op), a clone where its input is absent. A
`heal` that could not look, could not finish or left work uncommitted exits non-zero, so it is recorded
`partial` and retried; "applied" is written only after the state it produced is durable. A migration that
asks the agent to run a command must not turn a failed detector into an "all clear". How the whole update
is exercised end to end: `dev/verification.md → Lenses`.

## What a run needs from outside the repository

A run may depend on things the engine does not own: the owner's scheduler and its routine prompts,
credentials, routine names and cron slots, a remote. Name each one the change touches and carry it
forward. Never key them by a name the engine invented; never overwrite one without first comparing it
with what the owner put there; a credential found in an unexpected place is carried forward intact before
anything else is decided. An automated change that silently drops one of these breaks a system the
engine cannot see.

## The host-harness lens

The engine installs into machines that have their own harness. Every change that writes outside the
clone, or that adds text loaded on the whole machine, answers:

- Does it write or link outside the clone, and is that home declared in `scripts/lib/ownership.py`?
- Does it change a name or path something outside the engine stores or searches for — the block
  markers, reserved names, entry points, the base line, inbox paths, scheduler prompt paths, the
  connector name, the remote? Then it is a published interface (above).
- Does it add text to every session on the machine? Who pays for it, and does it say which instruction
  wins when a host rule answers the same question?
- Does it survive a hostile layout — an instruction file in a directory above the clone, a host block
  in the same file, a symlinked shared directory, another tool managing a skills directory, several
  clones on one machine?
- Does it work for a user who runs only one of the supported runtimes?
- Can the user tell "not installed" from "replaced on purpose" from "another clone owns it"?
- Does uninstalling leave the host as it was, byte for byte?
