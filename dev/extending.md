# Extending

Owns: recipes for adding one more of each part kind; adding one more of a kind; recipe for a new part; moving or renaming a shipped path; adding an inbox source; adding a runtime.

Not here → what moves with a change, per part kind: `dev/closure.md`.
Not here → the part-kind table: `dev/map.md`.
Not here → the sibling study: `dev/consistency.md`.
Not here → the principles every engine rule descends from: `dev/principles.md`.

Each recipe holds only the design steps specific to its kind. What has to move with the change, and
when it is done, is the kind's row in `dev/closure.md`; how to prove it is `dev/verification.md`.

## Before any recipe

- **Know whose change it is.** A request that does not say whether it is for every user, for the
  owner alone, or a separate project is a question before it is a recipe (`dev/model.md`). A recipe
  followed for the wrong home builds the right thing in the wrong place.
- **Study the siblings.** Find the existing parts of the same kind and match their shape, or say
  why not (`dev/consistency.md`). Most new parts have a sibling that already solved half the design.
- **Add by declaration.** One more of a kind is a row, a folder or a table entry that the machinery
  already reads. If the recipe below needs an edit of the machinery itself, the kind is missing an
  extension point — build that first, as its own reviewed step.
- **A new kind of thing** — nothing in `dev/map.md → Part kinds` fits — is added to that table
  first, with its recipe here, its row in `dev/closure.md` and its router row in `dev/README.md`, in
  the same change. `scripts/check_canon.py` turns red on a shipped path that matches no kind.

## Recipes for each part kind

### Entry file

`AGENTS.md` is the one entry for every agent; the `one-entry` invariant turns red where something
ships or names another. A line entering the Authorship section passes the hot admission in
`dev/writing.md`, and a hard rule ends with the pointer to its home. The Codex project chain stays
within 32 768 bytes (the `codex-chain` invariant), because Codex silently drops what lies past it.

### Author canon

A new, merged or retired `dev/` file is a decision recorded in `dev/decisions.md`, and the change
follows `dev/README.md → How this canon changes`. The file answers one question, opens with its
`Owns:` and `Not here →` lines, gets a router row in `dev/README.md`, and each of its rule sections
is asked by a check in `dev/review.md` or says why not.

### Contract doc

A contract doc answers one question about how the base or a pipeline behaves, and skills point at
it by `file → heading` rather than restating it. Before adding one, check that no existing contract
doc owns the question; a second home for one contract is the drift every check here exists to
catch. A renamed heading breaks every anchor into it, which `scripts/check_canon.py` reports.

### Global-core file

Add one row to `GLOBAL_FILES` in `scripts/install/tables.py`; the link, the managed-block import and
the post-update check all follow from that row. A rule under `integrations/claude-code/rules/` without
a row is loaded by nothing, and the `global-table` invariant is red on it.

- A global file is paid for in every session on every wired machine, unrelated work included: keep
  it short, state its scope, and say that a host rule on the same question wins.
- Edit it in a worktree. The links point at the checkout that installed, so an edit there is live in
  every session on the machine the moment it is saved.
- Decide universal floor or owner calibration first (`dev/writing.md`): only what holds for every
  user belongs in the shipped floor.
- Behaviour-bearing wording is measured by scenarios before it ships
  (`dev/verification.md → Which proof a change needs`).
- An existing user's machine receives a new link only when its installer runs again; that needs a
  migration (see the migration recipe).

### Skill

1. Create the source directory under `integrations/skills/`, named `minder-mem-` plus
   the skill's name, holding a SKILL.md with `name: minder:mem:<name>`. Paths inside it are
   relative to the repository root; skills carry no placeholder and are never rendered.
2. Commit the discovery entry: a relative symlink `.claude/skills/minder-mem-<name>` →
   `../../integrations/skills/minder-mem-<name>`. Cloud routines see a skill only
   through this entry; the release turns it into real files. `.agents/skills/`, one link to that
   folder, needs nothing.
   Add the line `.claude/skills/minder-mem-<name>/` under `engine:` in `.engine-manifest.yml`, beside
   its siblings; `python3 scripts/check_composition.py --only skills-discovery` prints it when it is
   missing. The folder itself is never listed: owners keep their own skills there, and the updater of
   a published release empties a listed folder.
3. Re-run `bash integrations/claude-code/install.sh` so the user-level link exists on this machine.
4. A skill a tick calls is named in the tick's prompt and its row of
   `integrations/scheduler/README.md → Files`.
5. Shape, description and what a person reads from it: `dev/skills.md`. A procedure another skill
   already performs is invoked, never copied.

A step an unattended run must take is a row of `scripts/scheduler/run-steps.json` with a check in
`scripts/scheduler/step_checks*.py` that reads the step's trace — a file, a log line, a program's
answer, never the run's own word. What a program can decide goes into the program; what needs a reader
is a finite list of questions with a portion per run and a memory of the answers
(`zettelkasten/_system/scripts/lint_scans.py` is the worked example).

The `skills-discovery`, `skills-agents`, `skill-set-source` and `ticks-skills` invariants hold the source, the
discovery entries and the tick prompts in agreement.

### Role frame

`zettelkasten/_system/roles/_run-frame.md` says how a run works and
`zettelkasten/_system/roles/_minder.md` how a role uses the base; `.claude/agents/minder-mem-role.md`
is the one agent definition the engine ships. A change reaches every role on its next run, so walk
one role run on a disposable copy of a base before it ships. The boundary of a role run is the
post-run check in `zettelkasten/_system/scripts/roles_guard.py`; a role's allowed paths never
include an engine path. A second engine agent gets its own manifest line, never a directory entry:
`.claude/agents/` is also where an owner keeps their own agents.

### Hook

The engine adds no hooks. A hook runs only in the one runtime that honours it, so a safety it gives
must already exist in the script it guards; a hook only makes that safety faster
(`dev/principles.md`). A change to one of the two existing hooks keeps it failing open, keeps its
registration in `.claude/settings.json` unchanged in event and matcher, and is proven in a cloud
run, which is where the hooks exist to act.

### Tick

1. The prompt file under `integrations/scheduler/` holds only the prompt — a
   routine loads the whole file as its instructions (`dev/writing.md`).
2. Its last step is `bash scripts/scheduler/close-tick.sh scheduler/<tag>`, and the tag joins
   `PROMPTS` in `.claude/hooks/tick_guard.py`; the `telemetry-ids` invariant holds the two equal.
3. Its row goes into `integrations/scheduler/README.md → Files`, which the
   `ticks-skills` invariant parses, and its cadence and set-up into `docs/scheduling.md`.
4. Its locks are declared in `zettelkasten/_system/docs/locks.md → Who excludes whom`.
5. Scripts it calls under `scripts/scheduler/` use the standard library only: the scheduler sandbox
   does not guarantee any installed package.
6. A user's routine is created on the user's scheduler, outside the clone; the release
   announcement says what to create (`dev/release.md`).

### Migration

How a migration is written — file name, idempotence, the declared kind (`structural` or `heal`),
the ledger, the conditions under which one may touch owner data, helpers beside it — is
`scripts/migrations/README.md → Convention`; when one is needed at all is that file's `When to author one`
and `When NOT to author one`. It ships with a test that executes it, or a dated row in
`scripts/migration-coverage-allowlist.txt` (the `migration-coverage` invariant). Whether its effect
reaches every clone that needs it, including one updating from an old release, is
`dev/users.md`.

### Engine script

Anything placed under `scripts/` ships to every user's clone: a one-off or machine-specific helper
belongs outside it, or under `exclude:` in the manifest. How the script is written is
`dev/scripts.md`. A new gate is a row in `scripts/lib/invariants.py` with a test that plants the
defect and proves the row turns red (`zettelkasten/_system/scripts/tests/test_verify_red.py`); no
other list of gates exists to update. A primitive moves into `scripts/lib/` when a second caller
needs it.

### Installer

The installer is `scripts/install/`; what it guarantees is stated in the headers of its `cli.py` and
`machine.py`. A step it gains keeps three properties: everything that can refuse does so before the
first write; the new thing is ready before the old one goes; and the same command, run again after a
stop at any point, finishes the work. Every entry it writes outside the clone is one of its planned
entries, so `apply`, `check`, `uninstall` and the probes of `scripts/check_update.py` see the same list,
and its name is declared in `scripts/lib/ownership.py`. A machine that is already wired receives the change only when a
migration re-runs the installer; a re-run is a `heal` migration, because a failed run leaves the
earlier wiring working. The fresh-versus-upgraded comparison proves that a new install and an
updated one end in the same state.

### Pipeline script

A pipeline script is called by skills and ticks; its contract is the doc the skill names, and its
tests live in `zettelkasten/_system/scripts/tests/` and run under pytest. A dependency it adds
follows the tiers in `dev/scripts.md`; a script a tick or migration runs uses the standard library
only.

### Registry

A new registry is a decision (`dev/decisions.md`) and opens with its header; a new row, and which of
the two is right, is `dev/registries.md`. A registry the checks must find carries its row in
`REQUIRED_REGISTRIES` of `scripts/check_registries.py`.

### Lens

1. The lens is a folder under `zettelkasten/_system/registries/lenses/` named by its id, holding
   a prompt.md whose frontmatter fields are defined in
   `zettelkasten/_system/registries/AGENT_LENSES.md`, a row in that registry, and an entry in `SHIPPED_LENSES` of `scripts/lib/ownership.py`: without
   the entry the lens counts as the owner's own and no release carries it. The `lenses` invariant
   holds the table, the folders, the frontmatter and the list together.
2. Bring it to `active` in this order: a dry run, a deep run over a real base's history, a critique
   of what it produced, a fix, and only then a schedule. A lens is judged on its output, and an
   unattended lens that produces noise trains its reader to ignore it.
3. A lens that needs source data a user may not have ships as `draft`: its entry in
   `SHIPPED_LENSES` says so.
4. What it writes for a person follows `dev/skills.md → What a person reads`.

Users create their own lenses through `/minder:mem:agent-lens-add`; this recipe is for a lens every
user receives.

### Owner-data seed

The seed contract — strip-seed, skill-seed, layered — is the header comment above `template:` in
`.engine-manifest.yml`, enforced by `scripts/check_seed_contract.py`. A seed is copied once and
then belongs to the owner, so an existing user never receives a later change to it except through
the owning writer. A file whose name is load-bearing ships under `engine:`, because `template:`
strips the `.template` segment. So does a skill-seed, which `seed_skill:` names too: a skill copies it,
only the copy is the owner's, and an update has to refresh the source. A spec-bearing template declares `spec_sections:` and
`owner_sections:`, or `prose_sections:` when every section holds rows; the live file's spec sections are written only by
`python3 scripts/lib/spec_sections.py --apply`, followed by `--write-history` (`dev/registries.md`).

### Base scaffolding

These are engine files inside owner space, so each is listed in the manifest by its own path: the
folder around it belongs to the owner. A shipped starter file meets the promise its own README
makes; assert that on the released tree, not on the authoring one, because what ships is what users
hold.

### Quick reference

A card in `zettelkasten/5_skills/` summarises a skill for a person reading the base; the skill is the
source, and a card changes in the same change as the skill it describes.

### User doc

User docs are English and written for a reader with no engine vocabulary (`dev/writing.md`). A new
doc gets its own manifest line (the `docs/` entries are listed one by one) and is reachable from
`dev/README.md` or `dev/map.md`. The vault's help copies regenerate from `docs/`; they are never
edited.

### External integration

The MCP prompts depend only on the base's on-disk conventions, never on engine internals.
`integrations/obsidian/seed.sh` copies the vault defaults only where a file is missing and never
overwrites a user's live vault configuration. The folder `.obsidian/` appears whole or not at all, and
only `--refresh-help`, which the update runs, rewrites the help copies.

### Repository meta

`.gitattributes` keeps shell and Python files LF in every checkout, Windows included.
`integrations/VERSION` changes per `dev/release.md`. A new root file gets a manifest line or an
`exclude:` line; `scripts/check_registries.py` reports a tracked path the manifest does not classify.

## Recipes that cross kinds

### An inbox source

Decide the family first — the `Family` column of
`zettelkasten/_system/registries/SOURCES.template.md` — because it decides which branch of
`/minder:mem:process` consumes the files.

- **`transcript`** — a row and the paired inbox and processed folders. In a base,
  `/minder:mem:source-add` writes both. For a source every user receives, the row goes into
  `zettelkasten/_system/registries/SOURCES.template.md` for new installs, and existing users
  get it through a post-update step that runs `/minder:mem:source-add`, never a hand edit of their live registry
  (`dev/registries.md → A row the engine ships`).
- **`metric-day`** — additionally a profile in
  `zettelkasten/_system/scripts/metric_day_profiles.py` (extractor, record kind and namespace,
  tracked metrics, privacy defaults), the extractor's field mapping, a thresholds seed as a layered
  `*.template.yaml` with its baseline mirror, the lens family that reads it, and baselines. Privacy
  defaults start at the most restrictive. Converting a device's raw export into daily files stays
  with the external producer (`dev/map.md → Consumers outside the code`).

The `sources` invariant holds the families, the routing table and the metric-day profiles equal.

### A runtime

Decide first whether the runtime is **documented** — the canon states what it loads and how a user
wires it, and nothing is installed — or **installed**, with an installer adapter; `dev/decisions.md`
records which runtimes are which and when that changes. A documented runtime is a row
of `RUNTIMES` (`python3 scripts/check_runtimes.py --write` puts it into the page) and rows in
`docs/runtimes.md`, each stamped with how it was proven. An installed one additionally:

- writes only on a machine where the runtime is present, and reports `n/a` where it is absent;
- is a row of `RUNTIMES` in `scripts/install/tables.py` with status `installed`, and declares every home
  it writes in `scripts/lib/ownership.py`;
- is removed by uninstall, probed by `scripts/check_update.py`, and covered by the
  fresh-versus-upgraded comparison;
- lists in `docs/runtimes.md` the capabilities that exist only in another runtime (scheduler, roles,
  hooks).

A claim about a runtime that cannot be run here is stamped as such, with its falsifier
(`dev/verification.md`).

### Moving or renaming a shipped path

Ask what the move is for before costing it (`dev/collaboration.md`). Then:

1. **Classify every path that moves.** An engine path lands at its new place by checkout and the old
   one is declared under `retired:` once nothing can still reference it. Generated owner data is
   regenerated at the new path by its own writer, and the old copy removed under a rule the change
   states. Curated owner data moves only under the conditions of
   `scripts/migrations/README.md → Convention`.
2. **List every reader**, including those outside the code (`dev/map.md → Consumers outside the code`).
   A path something outside the clone holds is a published interface: it gets a row in `MOVED` in
   `scripts/lib/ownership.py`, its old name keeps answering with the full text, and the move happens in
   one release through `heal` migrations. Every program that opens, prints or copies the path asks
   `ownership.resolve`, since a clone may hold the old name only. Command names, skill names, the
   managed-block markers and the base line never move: nothing can forward them.
3. **The five parts of the change:** for a path nobody outside holds, the `retired:` row (an update
   copies what upstream has and cannot express what it no longer has); emptied directories removed (`scripts/check_retirements.py`
   checks the disk, not the index); the `template:` strip checked (a name that must survive ships
   under `engine:`); every count or list that names the path derived rather than restated; a test
   that asks the manifest rather than a released clone's filesystem.
4. A moved file that carries the former product name by design keeps its exclusion in
   `RESIDUE_EXCLUDE` of `scripts/check_update.py` at its new path, in the same change.
5. Search for the old name in every form it takes afterwards: zero remaining is the closure
   (`dev/closure.md`).

### The host-harness axis

A change that writes or links outside the clone, adds text to every session on a machine, or
changes a name something outside the engine stores or matches answers the host-harness lens in
`dev/users.md` before it is built.
