# Autonomy

What a run may decide without the owner. Everything else is a question: `clarifications.md`. What no run ever does by
itself: `ENGINE_DOCTRINE.md → 3.6 The owner-LLM contract — what skills NEVER do silently`. What the people core does by
itself: `people.md → Policy`.

## Standing exceptions

An unattended run writes or decides on its own only where one of these grants it. Each names the home that grants and
bounds it; a new one is a decision recorded in `dev/decisions.md`.

- Ticks commit and push owner data — bounded by `scripts/scheduler/_delivery_check.py`, `/minder:mem:lint` Scan A.13 and A.15, and `.claude/hooks/tick_guard.py`.
- `/minder:mem:check-decision` commits its own telemetry file and nothing else, without a push — `zettelkasten/_system/scripts/record_decision_run.py`. The next tick or `/minder:mem:save` delivers that commit; `scripts/lib/tick_identity.py decision-lines` tells it from the owner's own by its content.
- Roles write inside their declared paths — `zettelkasten/_system/scripts/roles_guard.py`.
- A role publishes its own page without a prompt — `.claude/hooks/approve_role_artifact.py`.
- Lens proposals apply on their own only when additive, with provenance — `autonomy.md → Lens proposals`.
- Deterministic layers resolve without asking — `autonomy.md → Layers`.
- Constitution merges within the L1/L2 write limits — `/minder:mem:lint` F.5 and the writeability matrix of `zettelkasten/0_constitution/CONSTITUTION.md`.
- Lint merges duplicate notes — `/minder:mem:lint` Scan D.
- A migration repairs owner data only under the conditions of `scripts/migrations/README.md` (ADR-030).
- The product rename rewrites owner data once per clone, through migration 032 (ADR-029).

## Layers

These decide without a word, because each passes the three tests of `ENGINE_DOCTRINE.md → 3.1 Surface, don't decide silently`: it is
deterministic, it fails on the safe side, and asking would leave the owner nothing to decide. A new one is admitted by the
same tests.

| Layer | What it does | When it does not |
|---|---|---|
| Concept names (`_common.normalize_concept_name`) | Repairs the format, drops a name that cannot be repaired | Never a question |
| Audience tags, domains (`_common.normalize_audience_tag`, `normalize_domain`) | Repairs the spelling; an audience tag that is not in the registry is dropped | A domain nobody knows: `domain-resolution`. The registry cannot be read: every note keeps its labels |
| Privacy trio (`_common.recompute_hub_trio`, `lint_concept_audit.py`) | Fills missing fields; works out those a hub leaves to the engine: `formats.md → Privacy Trio` | The owner took the field over |
| File names (`_common.normalize_portable_name`) | Makes a name legal on every system: process and save for the inbox, lint A.10 behind them | The portable name is taken: `portable-name-collision` |
| Split names (`repair_split_names.py`) | Joins an inbox item that a `/` in its title cut into two folders | The parent has not exactly one child, or that child is no complete item: `source-layout-split-name` |
| Frontmatter fence (`check_frontmatter_fence.py`) | Moves a heading that stands inside the frontmatter below it: process and agent-lens when they write, lint A.2 behind them | More than one place would fit: `frontmatter-fence-misplaced` |
| Metric days (`process_metric_day.py`) | The same file again changes nothing. A day collected again replaces the record when it holds at least as many metrics, and later baselines are worked out again; a poorer one is ignored | — |
| Counts of people (`people_core.py recount`) | Corrects `Mentions`, `Last`, the order, and a `Profile` cell that denies a profile the person has. A cell that names the profile in the owner's words stays | A profile that cannot be read |
| Recorded people decisions (`people_core.py`) | Applies one whose edits did not land, exactly as recorded | An edit no longer fits: reported, never forced |

Not among them, for each needs judgement: opening and closing threads, which notes are duplicates, whether a text has
changed its meaning, promoting a principle, who a person is, what kind of content a note is. A candidate for a principle
that the owner said in person may be merged into the principle it repeats (lint F.5); one of any other origin waits.

## Lens proposals

A lens may propose a change at the end of its output. `/minder:mem:resolve-clarifications --auto-mode`, started by lint at
night, applies five kinds without a question. They only add; nothing of the owner's is changed or removed, and the worst
case is a line too many that git takes back.

| Kind | Where it lands |
|---|---|
| `wikilink_add` | `## Связи (auto)` of a note, apart from the owner's own `## Связи` |
| `hub_stub_create` | A new hub with `from_lens:` |
| `open_thread_add` | `OPEN_THREADS.md → ## Active` |
| `decision_update_section` | An empty `## Update {today}` in a decision; the owner fills it |
| `principle_candidate_add` | A line in the buffer of candidates. That is noting it down, not promoting it |

`threshold_tune_proposal` and `metric_record_rerender_apply` change something that exists: they always wait for the owner.
So does any kind not named here, also when the parser knows it.

1. **A principle or SOUL in the way stops it, always.** The question names which (`lens-action-veto`). The owner's way
   around is `classes:` in `insights-config.yaml`; a run never takes it.
2. **It has to be earned.** What counts as precedent is only what the owner answered in person
   (`lens-resolution-history.jsonl`): a run does not learn from itself. Without a precedent, or in doubt, the proposal goes
   to `/minder:mem:check-decision`: aligned, or principles exist and none speaks to it, applies it; a violation from 0.7 up
   vetoes it; everything else waits. The table of verdicts stands in that step of the skill.
3. **`no-basis` is never a yes.** A constitution with no principles cannot object, so its silence says nothing.
4. **What the owner has settled is not asked elsewhere.** A class pinned to `never_auto`, or a like proposal turned down in
   the last thirty days, waits for the owner.
5. **A proposal that touches no decision or value** waits for the owner without that check.
6. **Everything is checked again at the moment of writing.** Has something moved, it becomes a question
   (`lens-action-apply-failed`).
7. **It leaves its trace:** a `<!-- from_lens: … -->` comment at the line, a second comment when check-decision decided, and
   a line in the session's log.
