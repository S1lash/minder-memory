# Write territory

Which file is it, who may write it, who reads it. What a file looks like inside: `formats.md`. Whether a path is the
engine's or the owner's: `scripts/lib/ownership.py`. How two runs keep out of each other's way: `locks.md`.

Each way of writing a file has exactly one owner. A file may have several: `OPEN_THREADS.md` is opened by one skill and
closed by another. Writing in a way that is not yours is a violation, also when the result would be right. A file with no
row here is not written by a skill: raise a question.

## Who writes what

Operations that touch more than one file.

| Operation | Who | Rule |
|---|---|---|
| Create a record, a note, a task, an event | `/minder:mem:process` | Knowledge from a role or from a resolve session reaches it through the inbox |
| Move an item from the inbox to `processed/` | `/minder:mem:process`; a repeated upload by `repeated_uploads.py`; `/minder:mem:bootstrap` for `describe-me` | Nothing in `_sources/` is deleted or overwritten. A taken name gets `{name}__again-{digest}` |
| Change the text of an existing record or note | `/minder:mem:process`; `/minder:mem:resolve-clarifications` after a yes; `/minder:mem:lint` for its closed list | Lint's list: merging duplicates, lines in `## Evidence Trail`, repair of the frontmatter fence, markers through `people_core.py`, links that led to a merged note |
| Merge two duplicate notes | `/minder:mem:lint` D.1; `/minder:mem:resolve-clarifications` after a yes | Lint alone holds the thresholds. The second note's text and links go into the first. Then `archive_duplicate.py` moves the second to `4_archive/` with an Archive Note; at lint's tier `reviewed` it stays where it is, with `status: merged-into`. Neither is deleted |
| Write `threads:` into a record or note | `/minder:mem:maintain`; `/minder:mem:resolve-clarifications` after a yes | Frontmatter only |
| Open a thread | `/minder:mem:maintain`; `/minder:mem:bootstrap`; `/minder:mem:resolve-clarifications` from a lens proposal or the owner's word | Bootstrap may write a topic that is already closed straight under `## Resolved`; it never moves an active thread. `/minder:mem:process` only reads threads |
| Close a thread | `/minder:mem:resolve-clarifications` after a yes | No run closes one by itself, however strong the signs |
| Link a thread and a hub | `/minder:mem:maintain`; `/minder:mem:lint` B.2 | Both sides together, and only when the topic fits: `formats.md → Threads` |
| Create a hub | `/minder:mem:process` from three notes on; `/minder:mem:resolve-clarifications` a stub from a lens proposal, with `from_lens:`; the owner | — |
| Change a hub's `## Текущее понимание` | `/minder:mem:process` adds; `/minder:mem:resolve-clarifications` rewrites after a yes; the owner | One batch sees one part of the topic, so process never rewrites the synthesis. Lint D.4 says when it has fallen behind |
| Change a hub's chronological map | `render_hub_maps.py` for `chronological_map_mode: derived`; `/minder:mem:process` and the owner for `curated` | — |
| Create, link, correct, detach or forget a person | `people_core.py` | `people.md → Invariants` |
| Write the marker of a person candidate and the ids recognised exactly into a new note | the agent of `/minder:mem:process` that creates the note | Every later change of a marker, of `people:`, `people_pending:` or a person tag is `people_core.py`'s |
| Retire, rename or reclassify a project or another identity | `/minder:mem:resolve-clarifications` Class I | `lifecycle.md → Identity Contract` |
| Add a principle, or change one | `/minder:mem:resolve-clarifications` after a yes; the owner; `/minder:mem:lint` F.5 merges a candidate of personal origin | `autonomy.md → Layers` |

`/minder:mem:maintain` creates no knowledge: it writes back-references, threads and generated files.

## Files

One row per file or class of files. Paths are relative to the base; `(root)` marks one at the top of the repository.
"The owner" means by hand. Any skill may read any file here; "Read by" names whoever depends on it. Kinds: `state` is
truth that nothing else can restore, `measurement` records what happened, `view` is generated and can be generated again.

| File | Purpose | Written by | Read by | Kind |
|---|---|---|---|---|
| `0_constitution/{axiom,principle,rule}/` | Principles | `/minder:mem:resolve-clarifications` after a yes, the owner; the trail and `last_applied`: `/minder:mem:check-decision`, `/minder:mem:lint` | `/minder:mem:check-decision`, the views of the constitution | state |
| `_records/meetings/`, `_records/observations/` | Records of recordings | `/minder:mem:process`; `threads:` by `/minder:mem:maintain` | hubs, search | state |
| `_records/{biometric,activity}/{source}/{date}.md` | One day of one device | `process_metric_day.py` | the weekly workers, device lenses | measurement |
| `1_projects/`, `2_areas/`, `3_resources/`, `4_archive/` | Knowledge notes | `/minder:mem:process`; later changes: the operations above | hubs, search | state |
| `1_projects/PROJECTS.md` | Projects, and the ids that are retired | `/minder:mem:resolve-clarifications`, `/minder:mem:bootstrap` (candidates), the owner | `/minder:mem:process`, `identity_audit.py` | state |
| `3_resources/people/PEOPLE.md` | One row per person | rows, `Mentions`, `Last`, order and a `Profile` cell that denies a profile: `people_core.py`; `Role`, `Org`: `/minder:mem:resolve-clarifications`; `## Owner`: `/minder:mem:bootstrap`; `## Stale People`: the owner; `## Removed`: `/minder:mem:resolve-clarifications`, the owner; text above the tables: `spec_sections.py` | everybody who meets a name | state |
| `3_resources/people/{person-id}.md` | Profile of a person | created by `people_core.py`; its text: `/minder:mem:resolve-clarifications`, the owner | `people_lib.py` (aliases) | state |
| `5_meta/mocs/hub-*.md` | Hubs | the hub operations above; `/minder:mem:maintain` adds back-references | search, threads | state |
| `5_meta/mocs/hub-cognitive-model.md` | Principles by axis of thinking | between its markers `render_cognitive_model_hub.py`; the portrait above them: the owner | the owner | view |
| `6_posts/drafts/` | Drafts | `/minder:mem:content`, the owner | the owner | state |
| `_sources/inbox/roles/` | Notes of roles, the only way from a role into the base | a role with `inbox` in its `writes:` | `/minder:mem:process` | state |
| `_sources/inbox/resolve-clarifications/` | Knowledge the owner approved in a session, the only way from there into notes | `/minder:mem:resolve-clarifications` | `/minder:mem:process` | state |
| `_system/SOUL.md` | Who the owner is, focus, way of working | the owner; first draft `/minder:mem:bootstrap`; `soul-update` after a yes `/minder:mem:resolve-clarifications`; Values between the markers `render_soul_values.py` | every skill that weighs or writes for the owner | state |
| `_system/TASKS.md`, `_system/CALENDAR.md` | Tasks and events gathered from the notes | `/minder:mem:process`; `## Stale` of the tasks: the owner | the owner, `/minder:mem:maintain`, `/minder:mem:lint` | view |
| `_system/POSTS.md` | Published posts | the owner | `/minder:mem:content`, `render_content_map.py` | state |
| `_system/long-form-playbook.md`, `_system/decision-advisory-playbook.md` | How to write at length and to advise for this owner | the owner; first copy `/minder:mem:bootstrap` | sessions that write or advise | state |
| `_system/agent-lens/{lens}/{date}.md` | What a lens saw | `/minder:mem:agent-lens` | `/minder:mem:resolve-clarifications`, `/minder:mem:content` | measurement |
| `_system/roles/{id}/role.md` | A role | `/minder:mem:role:add`, `/minder:mem:role:edit` | `/minder:mem:roles` | state |
| `_system/roles/{id}/state/` | A role's memory; the engine never reads into it | the role itself | the role | state |
| `_system/roles/{id}/log.jsonl` | One line per executed run | `/minder:mem:roles`, never the role | `/minder:mem:roles`, `/minder:mem:role:ask` | measurement |
| `_system/registries/TAGS.md` | Tags in use | between its markers `render_tags.py`; the text around them: the owner | `/minder:mem:process` | view |
| `_system/registries/SOURCES.md` | Inbox sources | rows `/minder:mem:source-add`; the deprecated table: the owner | `/minder:mem:process` | state |
| `_system/registries/AUDIENCES.md`, `_system/registries/DOMAINS.md` | Audience tags, domains | the engine's sections `spec_sections.py`, only over text the engine wrote; `## Extensions`: `add_extension.py` after a yes, the owner | `/minder:mem:process`, `/minder:mem:lint`, `emit_batch_manifest.py` | state |
| `_system/registries/CONCEPTS.md` | Concepts in use | `build_concept_registry.py` | `/minder:mem:process` | view |
| `_system/registries/lenses/{id}/` | A lens of the owner | `/minder:mem:agent-lens-add`, the owner | `/minder:mem:agent-lens` | state |
| `_system/scripts/name_variants.local.yaml` | The owner's variants of first names | the owner | `people_lib.py` | state |
| `_system/state/OPEN_THREADS.md` | Open and resolved threads | the thread operations above | `/minder:mem:process`, `/minder:mem:lint` | state |
| `_system/state/CLARIFICATIONS.md` | Open questions | every skill; a standing question only `standing_items.py` | the owner through `/minder:mem:resolve-clarifications` | state |
| `_system/state/CLARIFICATIONS_ARCHIVE.md` | Answered questions | `queue_items.py` for `/minder:mem:resolve-clarifications`, `people_core.py`, `standing_items.py` | `/minder:mem:lint`, `standing_items.py` | state |
| `_system/state/principle-candidates.jsonl` | Candidates for principles | appended by `append_candidate.py` and `lens_action_handlers.py`; archived by `archive_buffer.py` | `/minder:mem:lint` F.3, F.5 | state |
| `_system/state/people-candidates.jsonl` | Where a name not recognised was heard; appended only | `people_core.py`, `people_backfill.py` | `people_lib.py` | state |
| `_system/state/people-resolutions.jsonl` | Decisions about candidates; a line is never changed, only undone by a later one | `people_core.py`, `people_backfill.py` | `people_lib.py` | state |
| `_system/state/people-backfill.json` | Two dates: when the registry and when the history was converted | `people_backfill.py` | `people_core.py` | state |
| `_system/state/insights-config.yaml` | What a run may do by itself | the owner; created once from its template; `lenses:` by `lens_due.py` on the owner's word | `/minder:mem:resolve-clarifications`, `people_lib.py`, `lens_due.py` | state |
| `_system/state/secrets.enc.json` | The roles' credentials, each encrypted | `/minder:mem:role:add`, `/minder:mem:role:edit` | `/minder:mem:roles` | state |
| `_system/state/content-pipeline-state.json` | State of each draft; cannot be generated again | `/minder:mem:content` | `/minder:mem:content` | state |
| `_system/state/identity-orphan-baseline.txt` | Tags without an identity that are known | shrinks when `/minder:mem:resolve-clarifications` settles one; the owner | `identity_audit.py` | state |
| `_system/state/last-resolve-tick.txt` | When lens outputs were last looked at, and which of the last 30 days | `lens_hints.py`, for `/minder:mem:resolve-clarifications` | `lens_hints.py`, `/minder:mem:lint` | state |
| `_system/state/{biometric,activity}/{source}/` | Baselines and streaks per day; weekly numbers, calibration and the week last done | per day `process_metric_day.py`; per week `biometric_weekly_worker.py`, `activity_weekly_worker.py`, at most once a week and source | `render_health_snapshot.py`, device lenses | view |
| `_system/state/PROCESSED.md` | Every consumed source: the key against reading it twice; appended only | `/minder:mem:process`, `/minder:mem:bootstrap`, each for what it moves | `repeated_uploads.py`, `source_items.py` | state |
| `_system/state/BATCH_LOG.md` | Counts of each batch; appended only | `/minder:mem:process` | `/minder:mem:maintain`, `/minder:mem:lint` | measurement |
| `_system/state/batches/{batch-id}-{skill}.md`, `.json` | Report and manifest of a run | each skill its own pair; the manifest through `emit_batch_manifest.py`, never rewritten | `/minder:mem:maintain`, consumers outside | measurement |
| `_system/state/log_process.md` | What process did | `/minder:mem:process` | people who look for a cause | measurement |
| `_system/state/log_maintenance.md` | What maintain and bootstrap did | `/minder:mem:maintain`, `/minder:mem:bootstrap` | `/minder:mem:lint` A.12 | measurement |
| `_system/state/log_lint.md` | What lint did | `/minder:mem:lint` | `/minder:mem:lint` | measurement |
| `_system/state/log_agent_lens.md` | What the lens runner did | `/minder:mem:agent-lens` | people who look for a cause | measurement |
| `_system/state/lint-context/` | Summaries of the nights: `daily/` for 30 days, `monthly/` for good | `/minder:mem:lint` | `/minder:mem:lint` | measurement |
| `_system/state/agent-lens-runs.jsonl` | One line per run of a lens | `/minder:mem:agent-lens` | `lens_due.py` (cadence, pause) | measurement |
| `_system/state/agent-lens-rejected/{lens}/`, `_system/state/agent-lens-raw/{lens}/` | Texts that failed the check; each thinker's own words. Kept for good, left out of search | `/minder:mem:agent-lens` | whoever compares thinkers | measurement |
| `_system/state/check-decision-runs.jsonl` | Decision checks and what followed; never compacted. A sensitive one leaves its text out | `record_decision_run.py`, from `/minder:mem:check-decision`; `.check-decision-runs.lock` orders parallel writers | the `decision-review` lens | measurement |
| `_system/state/lint-judgements.jsonl` | Answers to the nightly questions; the last line of a subject counts | `lint_scans.py` | `lint_scans.py` | measurement |
| `_system/state/maintain-judgements.jsonl` | Answers about threads and decision notes; the last line of an id counts | `thread_signals.py` | `thread_signals.py` | measurement |
| `_system/state/identity-gate.jsonl` | Proof that the scan before an identity was retired ran. Missing until the first one | `identity_gate.py`, never a skill by hand: a line written by hand is a claim, not a proof | `/minder:mem:lint` A.8 | measurement |
| `_system/state/lens-resolution-history.jsonl` | The owner's own answers to lens proposals, never those of a run | `/minder:mem:resolve-clarifications` | `/minder:mem:resolve-clarifications` | measurement |
| `_system/state/resolve-sessions/{date}-{sid}.md` | Story of a session, marked sensitive | `/minder:mem:resolve-clarifications` | the owner, later sessions | measurement |
| `_system/state/tick-telemetry.jsonl` | Tokens of each scheduled tick, measured from its transcript. A manual run writes none | `record_tick_telemetry.py` | `/minder:mem:lint` A.13 | measurement |
| `_system/views/CURRENT_CONTEXT.md` | The present in one page | `/minder:mem:bootstrap`, `/minder:mem:maintain`; `## Health Snapshot`, at most 15 lines: `render_health_snapshot.py` | every skill that needs the present | view |
| `_system/views/INDEX.md` | Catalogue of notes, archive, principles, hubs; without records and posts | `render_index.py` | search, `/minder:mem:maintain` | view |
| `_system/views/HUB_INDEX.md` | Catalogue of hubs | `render_hub_index.py`; `/minder:mem:process` adds a new hub | `/minder:mem:process` | view |
| `_system/views/constitution-core.md`, `_system/views/CONSTITUTION_INDEX.md` | The core principles; the list of all | `gen_constitution_core.py`, `gen_constitution_index.py` | every session; `/minder:mem:process` | view |
| `_system/views/CONTENT_MAP.md` | Themes ready to write about | `render_content_map.py` | `/minder:mem:content` | view |
| `_system/views/{biometric,activity}/{source}/weekly-{week}.md` | A week of a device | `biometric_weekly_worker.py`, `activity_weekly_worker.py` | device lenses | view |
| `.engine-migrations.jsonl` (root) | One line per attempt of a migration; committed, so that a second computer agrees | `run_migrations.py` | `/minder:mem:update` | state |
| `.scheduler-state/staged-paths` (root) | What a tick may deliver; not in git | `stage.sh`; `/minder:mem:roles` for its own commits. A step that stages records it before it commits | `finalize-tick.sh`: what is missing here is not delivered (`docs/scheduling.md`, «The delivery surface») | state |

What the report about credentials (`credential-in-notes`) does not see: a file staged by hand with other content than on
disk, the outcome of a conflict, the local fallback commit of a failure note, a binary file, and what `/minder:mem:save`
commits.

## Telemetry ids

Every id a log carries resolves in exactly one registry. Whether each id a program can write exists there is checked by
`scripts/check_registries.py --rule telemetry-ids`; what is already written, by lint. A routine that never started leaves no
batch, no commit and no line, so no check sees it: lint A.12 and A.13 and the proofs of steps all begin at something that
ran. `pipeline_health.py` shows the last run of each log to whoever looks.

| Log | Id field | Emitters | Resolves in | Registry side |
|---|---|---|---|---|
| `_system/state/tick-telemetry.jsonl` | `tick` | `record_tick_telemetry.py`, from `close-tick.sh <tag>` | the `close-tick.sh scheduler/<tag>` lines of the tick prompts; `unknown` for a malformed tag | the tags of the prompts equal `tick_guard.PROMPTS` (`telemetry-ids`) |
| `_system/state/tick-telemetry.jsonl` | `by_agent[].agent` | `record_tick_telemetry.label_for_subagent` | `role:<id>` → `_system/roles/<id>/`; besides that `main`, `agent:<type>`, `role:unattributed` | the id group of `ROLE_PROMPT_RE` equals `roles_config._ID_RE` (`telemetry-ids`); `unattributed` is reserved |
| `_system/state/agent-lens-runs.jsonl` | `lens_id` | `/minder:mem:agent-lens` | the lens folder; a shipped lens also its row in `AGENT_LENSES.md` | table, folders and prompts agree (`check_composition.py --only lenses`) |
| `_system/state/PROCESSED.md` | source id, the `<id>` in `_sources/processed/<id>/` | `/minder:mem:process`, `/minder:mem:bootstrap` | `_system/registries/SOURCES.md` | each source of `SOURCES.template.md` has its shipped folders (`telemetry-ids`) |
| `_system/state/batches/*-process.json` | `sources_processed[].source_type` | `emit_batch_manifest.py` | the clone's `SOURCES.md`, retired rows included; else `unknown` | the emitter's outputs are registry ids or `unknown` (`test_emit_batch_manifest.py`) |
| `_system/state/BATCH_LOG.md` | none, counts only | — | — | — |
