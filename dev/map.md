# Map

Owns: what is where; where a part lives; the part-kind table; the consumers of each kind; the tick list; programs with one job; machine wiring as built; paths whose names are historical; where each retired engine document went.

Not here → what moves with a change, per part kind: `dev/closure.md`.
Not here → recipes for adding one more of each part kind: `dev/extending.md`.
Not here → what this repository is: `dev/model.md`.
Not here → the runtime facts the canon cites: `docs/runtimes.md`.

The complete list of shipped paths is `.engine-manifest.yml`; this map groups them into kinds, says
where each kind lives and who reads it. Read it when a path's kind is unclear, before adding a new
kind of thing, and before moving anything.

review: none — a catalog of what is where; the rules it serves live in the files that point at it, and its tables are proven by `python3 scripts/check_canon.py` and `python3 scripts/check_composition.py`.

## The system at a glance

Three layers, each with one job, and nothing duplicated between them:

- **Capture** — something outside the engine (a recorder, a collector, a person dropping a file)
  puts raw material into `zettelkasten/_sources/inbox/<source>/`. The engine's contract with a
  producer is the inbox file's shape, declared per source in
  `zettelkasten/_system/registries/SOURCES.md`; how the file arrives is the owner's choice.
- **Storage** — the git repository of Markdown files is the single source of truth: records,
  knowledge notes, hubs, the constitution, registries and state. No second database mirrors it.
- **Processing** — skills and the scripts they call read the inbox and the base and write back into
  the base: interactively, or unattended in ticks.

Retrieval is outside the stack: an agent session, an MCP client
(`integrations/minder-memory-mcp/`), Obsidian (`integrations/obsidian/`) or `grep` reads the files
directly. Downstream consumers read the batch manifests (`zettelkasten/_system/docs/manifest-schema/`).

## Part kinds

A closed catalog of what exists. Every path the manifest ships under `engine:` or `template:` falls
under exactly one kind; every kind has a recipe in `dev/extending.md`, a row in `dev/closure.md`
and a router row in `dev/README.md`. A new kind of thing on disk is added here first, with its
recipe, closure row and router row in the same change. Globs match shipped file paths: `*` matches
within one path segment, `**` matches any depth. `doc` marks a kind whose files a reader navigates
to, so each is named by its path from the router, this map or a doc they reach — a directory or a
glob names no doc.

| kind | globs | home | consumers | doc |
|---|---|---|---|---|
| Entry file | `AGENTS.md` | `AGENTS.md` | every agent session in a clone; `scripts/install/ancestors.py`, which keeps a copy on a machine where Claude Code cannot read it; `scripts/check_canon.py` | — |
| Author canon | `dev/*.md` | `dev/` | an agent changing the engine; `scripts/check_canon.py`; `scripts/check_update.py` in every user's clone | yes |
| Contract doc | `zettelkasten/_system/docs/SYSTEM_CONFIG.md`, `zettelkasten/_system/docs/write-territory.md`, `zettelkasten/_system/docs/formats.md`, `zettelkasten/_system/docs/people.md`, `zettelkasten/_system/docs/clarifications.md`, `zettelkasten/_system/docs/lifecycle.md`, `zettelkasten/_system/docs/autonomy.md`, `zettelkasten/_system/docs/locks.md`, `zettelkasten/_system/docs/ENGINE_DOCTRINE.md`, `zettelkasten/_system/docs/batch-format.md`, `zettelkasten/_system/docs/biometric-lens-protocol.md`, `zettelkasten/_system/docs/manifest-schema/**`, `zettelkasten/_system/state/batches/README.md`, `zettelkasten/0_constitution/CONSTITUTION.md`, `zettelkasten/5_meta/CONCEPT.md`, `zettelkasten/5_meta/PROCESSING_PRINCIPLES.md`, `scripts/migrations/README.md` | the file itself; the batch-manifest schema and its fixtures under `zettelkasten/_system/docs/manifest-schema/` | skills at run time (their first step and their contract lists), ticks, role runs, `scripts/check_canon.py` (anchors into these files), downstream consumers of batch manifests | yes |
| Global-core file | `integrations/claude-code/rules/*.md`, `zettelkasten/_system/docs/communication-baseline.md`, `zettelkasten/_system/docs/advisory-baseline.md`, `zettelkasten/_system/docs/constitution-capture.md` | the sources listed; the `GLOBAL_FILES` table in `scripts/install/tables.py` | every Claude Code session on a wired machine, through the managed block in `~/.claude/CLAUDE.md`; every Codex session there, as text in the block of `~/.codex/AGENTS.md`; a host harness that reads or checks that block | — |
| Skill | `integrations/skills/**`, `.claude/skills/**`, `.agents/skills/**`, `integrations/claude-code/skills/**` | `integrations/skills/<name>/`; `.claude/skills/<name>` is its discovery entry, and `.agents/skills/` shows the same entries to other runtimes; the last glob holds published older names only | interactive sessions; tick prompts; cloud routines (project discovery); the user-level links the installer makes; `scripts/check_update.py`'s expected skill set; `scripts/scheduler/ensure-skills.sh` | — |
| Role frame | `.claude/agents/minder-mem-role.md`, `zettelkasten/_system/roles/_*.md` | the agent definition and the two engine files every role's prompt is assembled from | `/minder:mem:roles`, which spawns the agent per due role; the user-level agent link | — |
| Hook | `.claude/hooks/*.py`, `.claude/settings.json` | `.claude/hooks/`; registered in `.claude/settings.json` | Claude Code in every clone, cloud runs included | — |
| Tick | `integrations/scheduler/*`, `scripts/scheduler/*`, `integrations/claude-code/scheduler-prompts/*` | the prompt files and the scripts their steps call; the third glob holds published older names only | users' scheduler routines, whose loader line names a prompt path; `PROMPTS` in `.claude/hooks/tick_guard.py`; `docs/scheduling.md` | — |
| Migration | `scripts/migrations/*.sh`, `scripts/migrations/_*.py` | `scripts/migrations/` | `scripts/run_migrations.py`, called by `/minder:mem:update` and `scripts/sync_engine.sh` on every user's clone | — |
| Engine script | `scripts/*`, `scripts/lib/**` | `scripts/`; shared primitives in `scripts/lib/` | `scripts/verify.py`, the release, the update and sync, the installer, the ticks, migrations | — |
| Installer | `scripts/install/*`, `integrations/claude-code/install.sh`, `integrations/claude-code/uninstall.sh` | `scripts/install/` | users (onboarding, the seeded README); migrations that re-wire a machine; the allow-list in `.claude/settings.json`; `scripts/lib/ownership.py` | — |
| Pipeline script | `zettelkasten/_system/scripts/**` | `zettelkasten/_system/scripts/`, tests in `zettelkasten/_system/scripts/tests/` | the skills that call them, ticks, `scripts/verify.py` (pytest) | — |
| Registry | `.engine-manifest.yml`, `zettelkasten/_system/registries/*.md`, `zettelkasten/_system/registries/*.json` | the registry file, or its `template:` seed when the live file is owner data | the skills and scripts its header names as readers; `scripts/check_registries.py` | — |
| Lens | `zettelkasten/_system/registries/lenses/**` | `zettelkasten/_system/registries/lenses/<id>/`; the frame contract in `zettelkasten/_system/registries/lenses/_frame.md` | `/minder:mem:agent-lens`, the agent-lens tick, `zettelkasten/_system/registries/AGENT_LENSES.md` | — |
| Owner-data seed | `zettelkasten/_system/*.template.md`, `zettelkasten/_system/state/*.template.*`, `zettelkasten/_system/state/*.yaml.template`, `zettelkasten/_system/views/*.template.md`, `zettelkasten/1_projects/PROJECTS.template.md`, `zettelkasten/3_resources/people/PEOPLE.template.md`, `zettelkasten/5_meta/mocs/*.template.md` | the `template:` section of the manifest; the seed contract in its header | release (strips the suffix or ships it verbatim); the owning skill that materialises a skill-seed; a new user's first run | — |
| Base scaffolding | `zettelkasten/1_projects/README.md`, `zettelkasten/2_areas/README.md`, `zettelkasten/3_resources/README.md`, `zettelkasten/_records/README.md`, `zettelkasten/5_meta/templates/**`, `zettelkasten/5_meta/starter-pack/**`, `zettelkasten/_sources/inbox/describe-me/PROFILE.template.md` | the base's own folders; engine files inside owner space | users browsing their base; `/minder:mem:process` (note templates); `/minder:mem:bootstrap` (starter pack, profile) | — |
| Quick reference | `zettelkasten/5_skills/*.md` | `zettelkasten/5_skills/` | users reading their base, in an editor or Obsidian | yes |
| User doc | `docs/*.md`, `CONTRIBUTING.md`, `README.template.md`, `integrations/claude-code/SETUP_PROMPT.md` | `docs/`; the public README ships from `README.template.md` | users; the vault's help copies, regenerated from `docs/` by `integrations/obsidian/seed.sh` | yes |
| External integration | `integrations/minder-memory-mcp/**`, `integrations/obsidian/**` | `integrations/minder-memory-mcp/`, `integrations/obsidian/` | MCP clients; the owner's Obsidian vault, seeded by `integrations/obsidian/seed.sh`, which the installer and the sync call | — |
| Repository meta | `.gitignore`, `.gitattributes`, `LICENSE`, `integrations/VERSION`, `personal-data-blacklist.example.txt` | the repository root and `integrations/VERSION` | git (line endings, ignores); the update (version comparison); `scripts/check_no_personal_data.py` (the example's format) | — |

Not engine, though they sit beside engine paths: the maintainer's CI configuration (a user's clone
stays CI-free) and the repository-root README, which is the maintainer's own; the public one ships
from `README.template.md`. Never edited by hand: anything under `~/.claude/skills/` (links back into
a clone).

## Consumers outside the code

A path is read by more than the code a search finds. Before changing a name or moving a path, list
its readers in every place below; each is a reason the change needs more than a search-and-replace.

- **The global core** names base paths (the global rule names `zettelkasten/_system/views/INDEX.md` and the
  registries it resolves entities through).
- **The installer's tables** — `GLOBAL_FILES` in `scripts/install/tables.py` and the harness
  entries `scripts/lib/ownership.py` declares — name every file linked into a user's home.
- **Users' scheduler routines** hold a one-line loader naming a tick prompt's path; the routine
  lives outside the clone, on the user's scheduler.
- **Links on every device** the installer wired point into the clone that installed last.
- **The MCP prompts** in `integrations/minder-memory-mcp/` and **the Obsidian config** in
  `integrations/obsidian/` name base paths.
- **A host harness** may check the managed-block markers or read the global files.
- **The seeded README** and `docs/` tell users which commands and paths to use.
- **Downstream consumers** of batch manifests depend on the schema and its paths.

**Producers outside the repository** — collectors that turn a device's export into daily files —
are separate projects. The engine's contract with them is the inbox file shape of their source;
converting a raw export into that shape stays with the producer.

## The tick list

Every unattended run is a tick: a scheduler routine loads one prompt from
`integrations/scheduler/`, the prompt's steps run skills, and
`scripts/scheduler/close-tick.sh scheduler/<tag>` closes it. The table of ticks, their steps and
recommended cadence is `integrations/scheduler/README.md → Files`; the tag →
prompt map that the closing guard reads is `PROMPTS` in `.claude/hooks/tick_guard.py`.
`/minder:mem:maintain` runs only inside the process tick; `/minder:mem:sync-data` opens every tick.
Ticks take the cross-skill locks of `zettelkasten/_system/docs/locks.md → Who excludes whom`
 and leave their audit trail in the logs that file's sacred-state index names.

What a tick owes is a ledger, not prose. `scripts/scheduler/run-steps.json` names every mandatory step
of the five routines, the check that proves it and the skill heading it belongs to;
`scripts/scheduler/run_steps.py` freezes what a run owes before the work (`begin`, `owe`) and compares it
with what the run left behind (`verify`). The proofs are functions, one per check:
`scripts/scheduler/step_checks.py` with `step_checks_process.py` and `step_checks_routines.py`. A step
without proof makes the run `partial`; it never stops the delivery.

## Programs with one job

A fact these programs hold, or a file they write, is asked of them and written through them, never read
or written beside them.

| program | its one job |
|---|---|
| `scripts/lib/locks.py` | who holds the base: the only reader and writer of the pipeline locks, their age, and whether a tick is another run's (`zettelkasten/_system/docs/locks.md → Who excludes whom`) |
| `scripts/lib/secret_rules.py` | what a credential looks like, for the gate `scripts/check_secrets.py` and for the files a tick delivers; `scripts/scheduler/report_credentials.py` is what a tick says about a hit |
| `zettelkasten/_system/scripts/lint_scans.py` (`lint_scans_*.py`) | the mechanical checks of `/minder:mem:lint`; the only writer of `lint-judgements.jsonl`. `lint_scans_base.py` is the shared reader of notes and state, and the one home of which batches wait for maintain |
| `zettelkasten/_system/scripts/thread_signals.py` | the questions `/minder:mem:maintain` answers about threads and decision notes; the only writer of `maintain-judgements.jsonl` |
| `zettelkasten/_system/scripts/standing_items.py` | one open question per lasting condition in `CLARIFICATIONS.md`, brought up to date and closed by the program that found it (`zettelkasten/_system/docs/clarifications.md → Standing questions`) |
| `zettelkasten/_system/scripts/queue_items.py` | the list of open questions, chosen questions in full, and an answer: the archive first, then the queue, each replaced whole |
| `zettelkasten/_system/scripts/source_items.py` | what lies in `_sources/`: the items of the registered sources, their names, and which of them a finished run answers for |
| `zettelkasten/_system/scripts/repeated_uploads.py` | a recording that arrives again: which delivery is a repeat, and its move, its `PROCESSED.md` row and its question |
| `zettelkasten/_system/scripts/archive_duplicate.py` | a note merged into another: its Archive Note and its move to `4_archive/` |
| `zettelkasten/_system/scripts/lens_due.py` | whether a lens is on (`lens_state`, the one answer for every caller), which lenses run tonight, and which their own rejected runs have paused |
| `zettelkasten/_system/scripts/lens_hints.py` | which lens outputs the resolver has not read yet, whether their hints are valid, and how far it got |
| `zettelkasten/_system/scripts/add_extension.py` | the one writer of a user's own label in `DOMAINS.md` / `AUDIENCES.md`; `_common.read_extensions` is the one reader (`zettelkasten/_system/registries/DOMAINS.md → On violation — autonomous resolution`) |
| `zettelkasten/_system/scripts/people_core.py` (`people_lib.py`, `people_backfill.py`) | the only writer of people: candidates, decisions, markers, registry rows, counts (`zettelkasten/_system/docs/people.md → Invariants`) |

## Machine wiring as built

What a machine holds outside the clone, and why:

- **The installer** is `scripts/install/`, run as `integrations/claude-code/install.sh` (idempotent;
  reads the clone's path itself). `run.sh` finds a Python and takes the lock of each home, `cli.py`
  holds the verbs and exit codes, `machine.py` what every home has in common, `claude_code.py` and
  `codex.py` what each is given, `homes.py` the state of both together. For Claude Code it links each global-core file into `~/.claude/minder-memory/`, a directory Claude Code
  does not load on its own, and writes a managed block into `~/.claude/CLAUDE.md` that imports each
  of them — so the block is the complete list of what the engine adds to every session on the
  machine. The block and the links come from one table, `GLOBAL_FILES` in `scripts/install/tables.py`;
  neither is written by hand.
- **Nothing is rendered.** The block names the base on the line `**Minder Memory base:**`, and rules
  and skills are linked as they are. A skill is linked at the
  new place once the clone's last commit holds it, at the older name before that, so that an update
  thrown away leaves no dead link.
- **User-level entries**: one link per skill under `~/.claude/skills/`, and the role agent under
  `~/.claude/agents/`.
  Nothing of the engine's goes into `~/.claude/rules/`, which Claude Code loads on its own.
- **Ownership of what it removes.** The installer removes a harness entry only by the names
  `scripts/lib/ownership.py` declares as the engine's, and only when the entry points at the engine's own file; an entry of the user's own is never
  touched. `scripts/check_update.py` reports any that remain.
- **The home** is `CLAUDE_HOME`, else `CLAUDE_CONFIG_DIR`, else `~/.claude` — `claude_home` in
  `scripts/lib/ownership.py`, asked by the installer, the migrations and the post-update check.
- **One clone owns the wiring.** Two clones on one machine share one home, and every session reads the
  one that owns it. Another live clone's `install.sh` changes nothing and exits 3, naming the owner;
  `--take-over` moves the machine. A linked git worktree, and the clone releases are
  published from (known by the file `RELEASE_CLONE_MARKER` names in its git folder), are skipped the
  same way unless `--force-clone` says otherwise.
- **The record**, `.wiring.json` beside the global files, holds what was written with its digest, which
  files of the user's were moved aside and to where, and whether the installer created `CLAUDE.md`. It
  is written as `applying` before the first change and as `ok` after the last, so a run that stopped
  half-way is finished by the same command. Uninstall puts back what it names; the backups it does not
  name are listed for the user. A copy without a record is ours when our block is in
  `CLAUDE.md` and the clone's history holds its text; where the record names a copy, its digest decides.
- **`--if-present`**, the update's way in, refreshes a machine this clone is wired into, asks there about a Codex
  home without an answer, and exits 3 on any other, so an update never undoes an uninstall. On a machine with
  Codex alone it always asks: no other home says whether somebody installed. A home counts as
  wired when its record names a clone or our block stands in it, an older release's included.
- **Copies instead of links.** Where the system refuses links — Windows without developer mode — the
  installer writes copies; a copy edited by hand is moved to the backup before it is refreshed.
- **`check`** (`install.sh check`, `--json` for a program) compares content and targets and writes
  nothing. The harness probes of `scripts/check_update.py` are computed from it.
- **A machine where Claude Code does not read `AGENTS.md`.** A CLAUDE-family file above the clone stops it
  (`docs/runtimes.md`, row F1), and so do a version from before it could and an owner's setting. The installer
  says which, and keeps a copy of the entry in the clone's `.claude/` for that machine alone
  (`scripts/install/ancestors.py`): before it writes the copy, a line in the clone's `info/exclude` makes git
  ignore it; both leave when the reason does. A committed file at that place is the owner's to remove: the
  installer never writes there, and `check` says what to do. To an update an ignored file that git does not
  track is not there (`hidden` in `scripts/lib/landing.py`), so no commit takes the copy to another machine.
- **Backup and lock.** The installer backs up `~/.claude/CLAUDE.md` only when it changes it, and
  never removes a backup holding a file it moved aside. Install and uninstall take one lock per
  home, Claude Code's or Codex's (`scripts/lib/install_lock.sh`), so a manual run and an update never interleave.
  Clones that share a home and hold different versions of that lock do not see each other's: keep the
  engine current in each, and run installs one after another while they differ. A lock whose recorded
  owner is dead is reclaimed by itself; one left without an owner, or a takeover left half done, is
  removed by hand once no install is running — `.minder-memory-install.lock` and
  `.minder-memory-install.lock.takeover` in that home.
- **The engine doctrine is not installed.** `AGENTS.md` points sessions at
  `zettelkasten/_system/docs/ENGINE_DOCTRINE.md` under the condition it states, and the pipeline
  skills read it in their first step.
- **Codex.** Nothing is written in a Codex home (`codex_home` in `scripts/lib/ownership.py`; never created) before the
  owner's yes: `--with codex`, or the `--yes` they gave an update. Without an answer `standing` is `unanswered`, a
  success that prints the question. A home whose `AGENTS.md` holds our block counts as connected; the folder alone,
  or a link of ours in it, does not. Connected, its `AGENTS.md` holds the core as text, and `skills/` links to every skill once
  the last commit holds `.agents/skills/`. The principles are selected from their sources on every run.
  A linked or git-tracked `AGENTS.md` is refused. The user's file is copied before the first block, and
  that copy is never removed as superseded. A yes is kept in the record as `agreed` and a no as `declined`: in the Codex home's, or in Claude Code's as
  `let_in` and `left_out` while there is no Codex home. A no outlives an uninstall, a yes does not; `--with codex`
  replaces a no, `--yes` never does. An `AGENTS.md` that
  is the same file as Claude Code's `CLAUDE.md` belongs to Claude Code: leaving Codex out keeps the block.
  What each runtime loads, and how that was proven, is `docs/runtimes.md`.

**Skill discovery.** Two independent layers reach the same source. Project level:
`.claude/skills/<name>` at the repository root — symlinks in the authoring tree, real files in the
skeleton because a git symlink does not survive a Windows clone (the release dereferences them). The
source itself is worked on where git makes links: with `core.symlinks` off, the release and the
`moved-forwarders` row refuse, naming the setting.
This is the only layer a cloud routine sees, since it clones the repository fresh. `.agents/skills/`
holds the same for the runtimes that read that folder, Codex among them: one link to `.claude/skills` in
the authoring tree, real files in the skeleton, never a maintainer-only skill. User level: the
installer's links under `~/.claude/skills/`, active from any folder. Inside the clone both layers
name each skill: entries that resolve to the same source load once, and where a user-level entry and
a project entry of one name differ, the user-level one runs (`docs/runtimes.md`, rows F9d and F9n).
`scripts/scheduler/ensure-skills.sh` checks, and with `--repair` restores, the project layer: from the
index, else the last commit, else the fetched release; never over a file of the user's or through a
link, and what is not the engine's at a skill's name stays and is named.

**The update.** `/minder:mem:update` and `scripts/sync_engine.sh` are two ways into one order of steps
(`dev/users.md → The update contract`). `scripts/lib/landing.py` decides what happens to each engine
file, lands exactly the chosen ones and commits exactly what the update wrote; its header lists the answers.

**Why hooks ship.** A cloud run clones the repository fresh, so its workspace is never trusted and a
project's `permissions.allow` is not applied — while hooks the repository registers are. A hook is
the one repository mechanism that settles a decision for every clone rather than for one machine,
which is why `.claude/hooks/` is engine.

**Headless and cloud runs.** A cloud routine needs nothing installed: the clone carries the entry
file, the discovery entries and the hooks. A fresh container that runs the full pipeline installs
the declared dependencies (`zettelkasten/_system/scripts/requirements.txt`) and may run the
installer; the steps for users are `docs/scheduling.md` and `docs/onboarding.md`.

## Paths whose names are historical

Names that no longer describe all of their content, kept because something outside the clone holds
them:

- `zettelkasten/` — the base directory, named after the method the product grew from. Its name is
  the owner's choice in a clone (`base_dir_name` in `scripts/lib/ownership.py`); engine paths are
  written against the canonical form.
- `integrations/claude-code/skills/` and `integrations/claude-code/scheduler-prompts/` — published older
  names of `integrations/skills/` and `integrations/scheduler/`, held by links in users' homes and by
  loader lines saved in schedulers. In the source each entry is a link, in a release a copy; edit the new
  place only. The closed table is `MOVED` in `scripts/lib/ownership.py`; what is promised about them,
  `dev/users.md → Published interfaces and forwarders`.
- The managed-block markers name the installer script by its file name; they stay byte-stable because host harnesses and
  every wired machine match them literally.

## Retired engine documents

Where the content of each engine document the manifest retires lives now: one row per `retired:`
entry that is an engine document, as `is_engine_document` in `scripts/lib/retired_docs.py` — the one
reader of this table — decides. The retired path stands as plain text, since the file no longer
exists; each home is a code span, a path or `path → heading`. Lint names these homes to an owner whose
notes still link a retired document, and the post-update check names them for an engine file kept
local that still reads one; `python3 scripts/check_composition.py --only retired-doc-homes` proves
every row and home.

| retired path | home(s) |
|---|---|
| .claude/CLAUDE.md | `AGENTS.md` |
| zettelkasten/5_meta/DECISION_LOG.md | `dev/decisions.md` |
| zettelkasten/_system/docs/CONVENTIONS.md | `dev/writing.md` |
| zettelkasten/_system/docs/ENGINE_MAP.md | `dev/map.md`; `dev/closure.md → What moves, per part kind` |
| zettelkasten/_system/docs/ARCHITECTURE.md | `dev/map.md`; `dev/decisions.md` |
| zettelkasten/_system/docs/harness-setup.md | `dev/map.md → Machine wiring as built`; `dev/extending.md → Recipes for each part kind`; `dev/decisions.md`; `docs/onboarding.md` |
| zettelkasten/_system/docs/derived-chronological-map-spec.md | `integrations/skills/minder-mem-maintain/SKILL.md → Step 7.7: Derived Chronological-Map Render (project hubs)`; `integrations/skills/minder-mem-lint/SKILL.md → Scan A — Consistency & Structural`; `zettelkasten/5_meta/PROCESSING_PRINCIPLES.md`; `zettelkasten/_system/docs/formats.md → Hub` |
