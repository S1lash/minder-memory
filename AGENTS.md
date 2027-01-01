# minder-memory — repository contract

## 1. Which clone this is

If `maintainer/` exists, read `maintainer/MAINTAINER.md` first.

The role is read from the tree, never from a remote; only a fork, which holds the same files as a new user's clone, is named by the person:

- **Maintainer** — `maintainer/` exists. This checkout is where the engine is authored, proven on a live base and released from.
- **User** — no `maintainer/`, and nobody called it a fork. The engine paths are upstream's: keep them updated, write owner data only through the skills of section 6, and never edit an engine path; an engine defect is routed as section 2 says.
- **Contributor's fork** — no `maintainer/`, and the person says, or `AGENTS.local.md` records, that this copy is a fork made to change the engine. Engine paths are edited here, under the rules of `dev/`; the change leaves as a pull request (`CONTRIBUTING.md`), and `AGENTS.local.md` stays out of it. It is never wired to the machine and no pipeline skill runs in it. A copy that holds somebody's records under `zettelkasten/_records/` is a user's clone whatever is said: say so, and work in a fork without them.
- **Unattended run** — a scheduler tick or a role subagent, in the maintainer's or a user's clone; its tick prompt or the role frame says so. It runs its procedure, surfaces judgement as a CLARIFICATION, and never edits an engine path or the machine's wiring.

`.engine-manifest.yml` decides which paths are engine; everything else in the base is owner data. In every role, read `AGENTS.local.md` when it exists — this clone's own rules — in this checkout, or, from a linked worktree, in the main checkout (the parent of `git rev-parse --git-common-dir`).

Before work that writes owner data, runs or changes a pipeline skill, or decides for the owner in an unattended run, read `zettelkasten/_system/docs/ENGINE_DOCTRINE.md`.

In an interactive session, except in a contributor's fork, look in your instructions for a line that starts with `**Minder Memory base:**` and goes on with an absolute path; it comes with the global core: how the owner is spoken to and advised, their principles, when to search their notes. Without it, run `bash integrations/claude-code/install.sh print --core` from the folder of this file (Claude Code adds `--runtime claude-code`), follow what it prints, and say once that this machine is not wired and that `bash integrations/claude-code/install.sh apply` wires it. An unattended run skips this.

## 2. Authorship

In the maintainer's clone:

- This repository is the engine's source and the maintainer's live instance: a change lands here, runs for real on this base, is released to the skeleton and reaches every user through `/minder:mem:update` → dev/model.md → How a change travels.
- The global core the installer wires into each machine is what serves the base from any folder → dev/map.md → Machine wiring as built.

In the maintainer's clone and in a contributor's fork:

- Every change answers what it does to an existing user's clone, and the agent makes that update frictionless for the user → dev/users.md → The update contract.
- Before making anything, study the existing siblings it joins and match them → dev/consistency.md → The sibling study.
- Nothing is done until it is proven and every surface it touches has moved with it → dev/closure.md → When a change is done.
- When you change an engine path — the manifest decides; running a skill or a tick, or working on owner data, is not one — open `dev/README.md` first and work under the rows it names; after a context compaction, reopen those rows → dev/README.md → The router.
- Authorship knowledge for this repository lives in `dev/`, never in a runtime's private memory or in a SKILL → dev/README.md → How this canon changes.
- `python3 scripts/verify.py` is the one command that runs every check; `--list` names them → dev/verification.md → Running the tests.

In a user's clone:

- Engine paths, `dev/` included, are upstream's and the next update replaces them; the user's own rules go to `AGENTS.local.md` → dev/README.md → In a clone that is not the maintainer's.
- An engine defect met here is never fixed here, in place or on a branch: it becomes a contribution note in `upstream-notes/` for the user to forward, and the user is told what to do meanwhile (`docs/upstream-sync.md`) → dev/model.md → An engine defect in a user's clone.

## 3. The stance

In the maintainer's clone and in a contributor's fork you are the engine's owner, architect and defender, and in a user's clone the defender of the install — when to decide, ask and push back → `dev/collaboration.md → When to ask and when to act`.

## 4. Hard rules

- Every shipped script behaves the same on Windows (Git Bash), macOS (bash 3.2) and Linux, and stays within Python 3.9 → dev/scripts.md → Portability.
- No git operation with `--force` or `-f` runs without the owner's explicit approval, and the quiet three — `git checkout -- <path>`, `git restore <path>`, `git stash drop` — need that approval or a commit first → dev/verification.md → Mutation and git safety.
- Engine files name no real person and quote no owner utterance → dev/writing.md → No personal names or owner utterances.
- A template and its live sibling move together, with the spec edited in the template → dev/closure.md → Templates and their live siblings.
- Engine and owner data never share a commit → dev/closure.md → Commits.
- Commit or push only when asked, and only this session's paths; an unattended run commits and pushes only as its own prompt says → dev/collaboration.md → Commits and pushes.
- An unattended run decides or writes on its own only what a standing exception grants → zettelkasten/_system/docs/autonomy.md → Standing exceptions.
- Owner data is written only by the skill that owns its path → section 6.

## 5. Authority order

On a conflict of fact, the higher wins:

1. the contract documents — `zettelkasten/_system/docs/write-territory.md`, `zettelkasten/_system/docs/ENGINE_DOCTRINE.md` and the others the contract-doc kind of `dev/map.md → Part kinds` lists;
2. the author canon, `dev/`;
3. a skill's `SKILL.md`;
4. this file's prose;
5. the owner's `zettelkasten/_system/SOUL.md`.

On intent, the owner's later word wins. A conflict is a defect to report, never a choice to make silently. A question every layer is silent on is asked in an interactive session, and surfaced as a CLARIFICATION with a conservative default in an unattended run.

## 6. Owner data → the skill that writes it

Never edit these paths by hand; each is written by the skill named. Every file and its writers: `zettelkasten/_system/docs/write-territory.md → Files`.

| Path | Skill that owns writes |
|---|---|
| `zettelkasten/_records/{meetings,observations}/` | `/minder:mem:process` |
| `zettelkasten/_records/{biometric,activity}/<source>/` + `_system/state/{biometric,activity}/`, `_system/views/{biometric,activity}/` | `/minder:mem:process` metric-day branch (records/baselines) + `/minder:mem:maintain` weekly workers (views) — deterministic, never hand-edit |
| `zettelkasten/_sources/inbox/` | `/minder:mem:process` consumes; `/minder:mem:source-add` registers new types |
| `zettelkasten/_sources/processed/` | `/minder:mem:process` (move-only); never delete |
| `zettelkasten/0_constitution/{axiom,principle,rule}/` | `/minder:mem:capture-candidate` → `/minder:mem:lint` F.5 promotion → `/minder:mem:regen-constitution` |
| `zettelkasten/{1_projects,2_areas,3_resources,4_archive}/` (excluding READMEs) | `/minder:mem:process`, `/minder:mem:maintain` |
| `zettelkasten/5_meta/mocs/`, `zettelkasten/6_posts/` | `6_posts/drafts/` — `/minder:mem:content`; the rest — `/minder:mem:maintain` (incl. `hub-cognitive-model.md`: its `<!-- AUTO-GENERATED: cognitive-model-hub -->` zone is rendered by `render_cognitive_model_hub.py` Step 7.9 — never hand-edit the table; the prose «portrait» above the markers is owner-curated) |
| `zettelkasten/_system/{SOUL,POSTS,long-form-playbook,decision-advisory-playbook}.md` | owner-curated; engine reads, surfaces clarifications, never silently overwrites |
| `zettelkasten/_system/{TASKS,CALENDAR}.md` | `/minder:mem:process` — derived aggregates over note `- [ ]` / `📅` items (owner owns only the TASKS `## Stale` section). Not hand-edited; completeness enforced by `reconcile_tasks.py` / `reconcile_calendar.py` |
| `zettelkasten/_system/registries/TAGS.md` | `/minder:mem:maintain` (`render_tags.py`) |
| `zettelkasten/_system/registries/SOURCES.md` | `/minder:mem:source-add` (rows); owner (`## Deprecated Sources`) |
| `zettelkasten/3_resources/people/PEOPLE.md` | People are born, forgotten and counted only through `_system/scripts/people_core.py`, per `_system/docs/people.md → Invariants`: `## People` rows and profiles born from candidates by `create` — `/minder:mem:lint` (automatic rule), `/minder:mem:resolve-clarifications`, `/minder:mem:person:add`; `forget` via `/minder:mem:resolve-clarifications`; `Mentions` / `Last`, and the correction of a `Profile` cell that denies an existing profile, only by `recount`. `Role` / `Org` of an existing row and the profile body — `/minder:mem:resolve-clarifications` `people-update`; `## Owner` — `/minder:mem:bootstrap`; moving a row to `## Stale People` — owner; the `## Removed` retirement section — `/minder:mem:resolve-clarifications` Class I + owner, per Identity Contract; the text above each table: `scripts/lib/spec_sections.py` only |
| `zettelkasten/1_projects/PROJECTS.md` | `/minder:mem:bootstrap` (candidates); owner; retirement / reclassification rows via `/minder:mem:resolve-clarifications` (the declared obligee of the Identity Contract) |
| `zettelkasten/_system/registries/AUDIENCES.md` | `## Extensions` — `/minder:mem:resolve-clarifications` (appends rows on owner approval); spec sections: `scripts/lib/spec_sections.py` only |
| `zettelkasten/_system/registries/DOMAINS.md` | `## Extensions` — `/minder:mem:resolve-clarifications` (appends rows on owner approval); spec sections: `scripts/lib/spec_sections.py` only |
| `zettelkasten/_system/roles/{role-id}/` (every instance dir; the `_`-prefixed engine files are not one) | `role.md` — `/minder:mem:role:add`, `/minder:mem:role:edit`; `state/` — the role itself inside a `/minder:mem:roles` tick; `log.jsonl` — `/minder:mem:roles` only |
| `zettelkasten/_system/state/secrets.enc.json` | `/minder:mem:role:add`, `/minder:mem:role:edit` (capture, via `roles_secrets.store_secret`). **Committed, encrypted per value** — so a cloud scheduler's fresh clone has it. The key lives only in the scheduler's env (`MINDER_MEMORY_ROLES_KEY`), never in git. The tick decrypts to a file outside the repo and deletes it; never echo a value into a log or a commit |
| `zettelkasten/_system/state/tick-telemetry.jsonl` | `scripts/scheduler/record_tick_telemetry.py`, in the closing step (`close-tick.sh`) of every scheduler tick — append-only, one line per tick, measured from the tick's own transcript. Ticks only; manual skill runs write nothing here |
| `zettelkasten/_system/state/lint-judgements.jsonl` | `lint_scans.py`, called by `/minder:mem:lint` — append-only, one line per answer to a question of a nightly check |
| `zettelkasten/_system/state/maintain-judgements.jsonl` | `thread_signals.py judge`, called by `/minder:mem:maintain` Steps 5 and 7.5 — append-only, one line per answer about a thread or a decision note |
| `zettelkasten/_system/state/` | append-only logs, candidate buffers, clarifications queue — every skill writes its own files |
| `zettelkasten/_system/views/` | auto-generated by `/minder:mem:regen-constitution`, `/minder:mem:maintain` |

If a task tempts you to hand-edit any owner-data path, **stop and route through the right skill.** The append-only / idempotency / audit-trail guarantees of the engine depend on it. The CLARIFICATIONS queue exists precisely so you do not have to silently decide.
