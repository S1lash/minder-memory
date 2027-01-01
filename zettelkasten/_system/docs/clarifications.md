# Clarifications

How a question to the owner is raised, kept and answered. What needs no question: `autonomy.md`. Questions about people:
`people.md`.

## When to ask

A skill that is not sure enough decides nothing in silence. It writes a question to `_system/state/CLARIFICATIONS.md`,
takes the careful way — nothing lost, nothing changed that cannot be changed back — and goes on. A run never waits for an
answer. The owner answers in `/minder:mem:resolve-clarifications`, which applies the answer in the same session.

How sure is sure enough stands in the skill, beside the decision. Typical cases:

| Skill | Asks when |
|---|---|
| `/minder:mem:process` | It is unclear who somebody is, how to split a text, whether a link to another domain holds, what a label means |
| `/minder:mem:maintain` | Two of the four signs say that a thread is over; a new thread is likely but not clear |
| `/minder:mem:lint` | Two notes look like one told twice; something is missing that only the owner can supply |
| `/minder:mem:bootstrap` | The owner's present focus can be read two ways |

## Types

One row for each meaning of a type. A program or skill that raises a type without a row here is an error of the engine
(`registry-completeness`). A case for which no type exists is raised as `spec-silent`. Types are never renamed: old
questions carry them.

A round of `/minder:mem:resolve-clarifications` holds five `light` questions (twenty for `person-cluster`), four `medium`
or three `heavy` ones. A type that is not here counts as `medium`.

Several types in one row share its text. "Program" in the last column: a standing question, which leaves by itself when its
condition is gone (→ Standing questions).

**People, projects, labels**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `person-cluster` | lint C.2 | Mentions that may be one person, undecided by any rule. One per probable person | light, 20 | `person-create`, `person-attach`, `person-dismiss`, `person-split` |
| `person-consistency` | lint C.1 | A disagreement `people_core.py check` cannot repair. One per class, with the places | medium | `person-detach`, `person-attach`, `person-dismiss`, `person-correct` |
| `people-backfill-pending` | lint A.16 | People history from before candidates is not converted | light | `/minder:mem:lint --people-backfill`, on a yes |
| `owner-identity-unresolved` | bootstrap | The base does not say who the owner is | medium | The name in `SOUL.md` |
| `owner-identity-mismatch` | bootstrap | `SOUL.md` and the people registry name different owners; nothing is rewritten | medium | The owner names the right one |
| `project-identity` | process | It is unclear whether a project is one of the registered ones, or a new one | medium | A row in the registry, an identity change, or `dismiss` |
| `project-candidate-suggested` | bootstrap | Something in the material looks like a project | medium | A row in the registry, or `dismiss` |
| `org-structure-tension` | process | Sources contradict each other about roles or who reports to whom | heavy | The owner's account; the notes stay |
| `domain-resolution` | process | A domain nobody knows. It was dropped, the others stay; the question names note and label | light | `add-extension`, or `dismiss` |
| `registry-unreadable` | lint A.7 | A registry of the owner's labels cannot be read whole; no label is touched until it can | medium | Program |

**Identities and links**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `identity-field-retired`, `identity-tag-retired`, `identity-wikilink-retired`, `identity-wikilink-repoint`, `identity-mention-retired`, `projects-array-consolidated` | lint A.8 | A live place still names a retired identity and has no clear successor | heavy | The place is moved |
| `identity-field-non-member`, `identity-tag-namespace`, `projects-array-non-project`, `projects-array-non-project-hub` | lint A.8 | An identity stands in a field that is not for its kind | heavy | The entry moves to the right field |
| `projects-array-orphan-hub`, `projects-array-unknown-id` | lint A.8 | `projects:` names what no registry knows | heavy | A row, a tag, or the entry goes |
| `projects-array-2-without-boundary-marker`, `projects-array-overcount` | lint A.8 | Two projects without a word why, or three and more | heavy | One main project; the others become tags |
| `identity-node-relocate` | lint A.8 | A card, folder or hub lies where its kind does not belong | heavy | It is moved |
| `identity-hub-kind-mismatch` | lint A.8 | Hub and registry disagree about the kind | heavy | `entity-reclassify`, or the wrong side corrected |
| `identity-split-undecided` | lint A.8 | A place names an identity that was split | heavy | The owner names the part |
| `identity-successor-undeclared`, `identity-successor-forbidden`, `identity-successor-unresolvable`, `identity-kind-unknown` | lint A.8 | A retirement row breaks its own rule and stops every repair for that identity | heavy | The row is corrected |
| `identity-registry-row-duplicate`, `identity-registry-row-unreadable`, `identity-registry-section-unknown` | lint A.8 | A registry cannot be read at that place | heavy | The row or heading is corrected |
| `identity-surface-unclassified` | lint A.8 | A path no rule names, so nobody can call it clean | heavy | A rule for it |
| `identity-derived-stale` | lint A.8 | A generated view still names a retired identity | heavy | Its program runs again |
| `identity-orphan` | process, lint A.8 | A tag names an identity never declared. One per tag and note | heavy | Register, change the tag or drop it; then its row leaves the baseline file |
| `identity-gate-unproven` | lint A.8 | An identity change was archived without a passing scan | heavy | The scan runs and is recorded |
| `link-broken-unresolvable`, `link-broken-2plus-candidates` | lint A.1 | Links lead nowhere, or could mean more than one note | medium | Program |
| `link-to-retired-engine-doc` | lint A.1 | Notes link an engine document that is gone; the question names where its content is now. Notes are not rewritten | medium | Program |
| `cross-domain-link` | process | A link between two areas of life that may not hold | medium | The link, or `dismiss` |

**Notes, hubs, content**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `dedup-surfaced` | lint D.1 | Two notes may be one told twice; nothing was merged. One per pair | medium | `merge-notes`, `dismiss-duplicate`, or program |
| `dedup-reviewed` | lint D.1 | Two notes were merged; the second file is kept until the owner has looked | medium | A yes, or the merge is undone |
| `evidence-trail-backfill-surfaced` | lint D.2 | An old note has no trail, and how it came about is uncertain | medium | The owner's account, or `dismiss` |
| `evidence-trail-anomaly` | process | A note has more than one Evidence Trail; the first was used | medium | The sections become one |
| `idea-ambiguous-match` | process | An idea may be one already noted, or a new one | medium | The owner says which |
| `decision-evolution-unclear` | process | It is unclear whether a decision revises an earlier one or stands beside it | heavy | The owner says; both notes stay |
| `source-transcription-ambiguity` | process | The recording can be heard two ways, and it matters | medium | The owner says what was meant |
| `summary-transcript-mismatch` | process | Summary and transcript say different things; the transcript was used | medium | The owner says which is right |
| `orphan-file`, `orphan-note` | lint A.5, D.3 | Nothing refers to them | medium | Program |
| `frontmatter-unfixable-schema` | lint A.2 | Frontmatter does not parse, or lacks `id` or `created` with nothing to take them from | medium | Program |
| `frontmatter-fence-misplaced` | process, lint A.2 | A heading stands inside the frontmatter, and where the fence belongs is unclear | medium | Program |
| `concept-drift-on-reprocess` | process | On reprocessing, over half of a note's concepts changed; the new ones are written | medium | `dismiss`, or the old ones back |
| `hub-candidate-suggested`, `hub-creation-suggested` | bootstrap, process | A topic has enough notes for a hub; no file was made | medium | A hub, or `dismiss` |
| `hub-stale-vs-material` | lint D.4 | A hub does not say what its newer notes add | medium | `update-hub-synthesis`, `split-hub`, `archive-hub`, or program |
| `hub-kind-unknown`, `hub-chronological-map-mode-unknown`, `hub-derived-map-markers-missing`, `hub-excluded-arrays-length-mismatch`, `hub-excluded-id-unresolvable`, `hub-trajectory-derived-policy` | lint A.9 | The frontmatter or the map of a hub contradicts its form | medium | Program |
| `content-type-canon-reviewed` | lint A.11 | A content type was mapped to its usual one; right? | light | `canonicalize-content-type`, or a yes |
| `content-type-canon-surfaced`, `content-type-unknown` | lint A.11 | A content type fits two of the five, or none. Nothing was written | light | The owner picks one |
| `content-type-missing` | lint A.11 | Notes with a potential and no type | medium | Program |
| `content-angle-missing` | lint A.11 | Notes with a potential and no angle; content proposes one | light | Program |
| `archive-note-missing`, `archive-reason-missing` | lint G.1–G.4 | Something archived says no reason. Lint never makes one up | medium | Program |

**Threads, tasks, focus**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `thread-closure-suggested` | maintain, bootstrap | Two of four signs say it is over. It stays open | medium | `close-thread`, `close-partial`, `keep-thread-open` |
| `thread-detection-ambiguous` | maintain | Perhaps a new thread, under 90 % sure. It was not opened | medium | `open-thread`, or `dismiss` |
| `thread-hub-ambiguous` | maintain | Two or more hubs fit one thread. No link was written | medium | The owner names the hub |
| `thread-dangling-task-ref` | maintain | A thread names a task that is nowhere | medium | The entry is corrected or goes |
| `thread-stale-warn`, `thread-stale-escalate` | lint B.1 | Threads silent for long; for very long | medium | `close-thread`, `pursue-or-close`, or program |
| `thread-hub-linkage-backfill` | lint B.2 | Threads without a hub, though one seems to fit | medium | Program |
| `task-aggregation-orphans`, `calendar-aggregation-orphans` | lint A.6 | Open tasks or coming events of notes are not in the list. Lint only counts | medium | `/minder:mem:process --reconcile-tasks` or `--reconcile-calendar`; program |
| `focus-ambiguous` | bootstrap | The material points to more than one present focus | medium | `review-soul` |
| `soul-focus-drift` | lint E.1 | The focus in `SOUL.md` and the last two weeks have come apart | medium | `review-soul`, or program |
| `soul-update-advice` | lint E.2 | The monthly look at `SOUL.md`: what may be out of date | medium | `review-soul` |
| `profile-gap` | bootstrap | A section of the profile still holds its placeholder | medium | The owner fills it, or `dismiss` |
| `profile-merge-conflict` | bootstrap | Two profile files disagree about one section | medium | The owner says which |

**Constitution**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `principle-drift` | process | A decision of this batch goes against a principle, at 0.8 or surer. Only the trail was written | medium | The owner: an exception, a new wording, or the decision changes |
| `principle-drift-retro` | lint F.2 | A principle reads differently now, and older decisions no longer agree. One per principle | medium | The same, or program |
| `principle-tradeoff` | process | A decision puts one principle before another | medium | A yes, with the reason in the note |
| `principle-candidate-batch` | lint F.3 | Candidates wait in the buffer at the weekly look | heavy | Accept, `dismiss` or `defer`, for each |
| `principle-automerge-exact`, `principle-extended-llm` | lint F.5 | A candidate was merged into the principle it repeats, or added as an edge case | medium | Seen, or undone |
| `principle-automerge-llm` (merged) | lint F.5 | A candidate the owner said in person was merged by judgement | medium | Seen, or undone |
| `principle-automerge-llm` (withheld) | lint F.5 | It repeats a principle, but was not said in person, is of another type or scope, or is not clear. Nothing was merged | medium | The owner decides, or program |
| `principle-automerge-scope-mismatch` | lint F.5 | Candidate and principle mean the same for different circles | medium | The owner names the scope |
| `principle-stale` | lint F.1 | Principles not reread for over half a year | medium | Program |
| `core-bloat` | lint F.6 | More than ten principles are marked core | medium | Program |
| `evidence-trail-compact` | lint F.7 | The trail of a principle has over fifty entries | medium | Compact, keep or select; program |
| `lint-archive-failure` | lint F.3 | The buffer of candidates could not be archived and was not emptied | medium | The next archive goes through |
| `cognitive-axes-malformed`, `cognitive-axes-unknown-slug`, `cognitive-axes-duplicate`, `cognitive-hub-sensitivity-mismatch` | lint F.8 | The axes of a principle, or the privacy of the hub of them, are wrong | medium | Program |
| `soul-manual-edit-to-auto-zone` | `render_soul_values.py` | The generated part of `SOUL.md` was edited by hand | medium | The principle is edited instead |

**Lenses and wearables**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `agent-lens-compatibility` (cannot run) | agent-lens | A lens or its registry cannot be read or contradicts itself. It does not run | medium | The definition is corrected |
| `agent-lens-compatibility` (turned down) | lint G.5 | The last three outputs of a lens were rejected, so it rests. Subject: the lens | medium | An accepted run, or the lens is switched off; program |
| `lens-switch-unusable` | lint G.4 | A line under `lenses:` in `insights-config.yaml` cannot be followed | medium | Program |
| `lens-action-proposed` | resolve, auto mode | A lens proposes a change that waits for the owner | heavy | `apply-lens-proposal`, `dismiss-lens-proposal` |
| `lens-action-veto` | resolve, auto mode | A proposal goes against a principle or `SOUL.md`; the question names it | heavy | `dismiss-lens-proposal`, or the owner's own rule in `insights-config.yaml` |
| `lens-action-apply-failed` | resolve, auto mode | The base changed between looking and writing | medium | As `lens-action-proposed` |
| `resolve-dispatch-failed` | lint | The nightly answering of proposals could not start | medium | `dismiss`, once it runs |
| `biometric-baseline-cold-start` | process | The first file of a device: empty baselines were made. Expected, once per device | medium | `dismiss` |
| `biometric-threshold-drift` | maintain | A threshold fired at the wrong rate three weeks running. It was not changed | medium | `apply-lens-proposal` with the new value, or `dismiss` |
| `biometric-affect-lexicon-empty` | maintain | The word list found nothing in 56 days | medium | Words in `affect_lexicon.local.yaml` |

**Batches, sources, manifests**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `batch-not-integrated` | lint A.12 | A batch older than 26 hours was never taken in by maintain. Lint does not start it | medium | `/minder:mem:maintain`; program |
| `batch-malformed-frontmatter`, `batch-version-unknown`, `batch-missing-section`, `batch-counts-inconsistent`, `batch-counts-anomaly`, `batch-dangling-reference` | maintain | A batch is not as it should be; what could be read was taken | medium | `fix-process`, or `dismiss` |
| `process-compatibility` (manifest) | whoever writes manifests | A deviation would break the manifest for its readers. That section is left out until answered | light | `fix-process` |
| `process-compatibility` (`reupload:…`) | process | A recording came again with other content. Both are kept, nothing is taken from the copy | light | `/minder:mem:process --file` on the copy, or `dismiss` |
| `process-compatibility` (selector) | lint A.14 | A step of the constitution check selects by a field its layer does not have | light | Program |
| `source-format-anomaly` | lint A.10a, process | An inbox item is not in the form of its source. A folder with several files and none named as the transcript is read by no run | medium | `transcript.md` for the one to read, or a folder for each; program. Otherwise the producer or the row in `SOURCES.md` is corrected |
| `source-layout-split-name` | process, lint A.10 | A `/` in a title made two folders of one name; which belong together is unclear | medium | The owner joins them |
| `portable-name-collision` | process, save, lint A.10 | The portable form of a file name is taken. The item is left out; no ending is invented | medium | A name from the owner |
| `portable-name-escape` | lint A.10 | A path Windows cannot hold, outside the inbox | medium | Renamed together with what names it |
| `extraction-source-missing` | resolve | An approved note has no source row to go to; its text stands in the question | medium | The row in `SOURCES.md` |
| `manifest-schema-violation`, `manifest-schema-unknown-version` | lint H | A manifest fails its schema, or there is no schema for its version. It is never rewritten | medium | The producer or the schema is corrected |
| `validator-internal-error`, `validator-helper-failed` | lint H | The check of manifests crashed on one, or could not run | medium | It runs again |
| `index-missing`, `index-stale`, `index-frontmatter-malformed`, `hub-index-incomplete` | lint A.6 | A generated list is missing, behind or incomplete | medium | `/minder:mem:maintain`; program |

**Scheduled runs and roles**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `routine-step-skipped` | the final check of any routine | It ended without proof of a step it must do. One per routine | light | A later run that did every step; program |
| `credential-in-notes` | any routine, roles | A delivered file holds something like a key; the question names the rule, never the value | medium | The owner revokes it, or `suppress-until` when it is none |
| `telemetry-missing` | lint A.13 | A scheduled run left no measurement. It is never made up afterwards | medium | `dismiss`, once runs are measured |
| `telemetry-layout-drift` | lint A.13 | Fewer transcripts were found than agents started | medium | The recorder learns the new place |
| `scheduler-tick-reverted-content` | lint A.15 | A scheduled commit put older content over newer. The question names commits and paths | medium | `scripts/recover_reverted_ticks.py apply`, and the owner looks |
| `scheduler-tick-identity-missing` | lint A.15 | A scheduled commit does not say on what it was built | medium | The way it was delivered is corrected |
| `role-repeated-error`, `role-repeated-degradation` | roles | The last two runs of a role failed, or did only part. It stays active. One question per role | medium | `fix-role`, or `dismiss` |
| `role-secret-leak` | roles | A key appeared in what a role made. The file stays out of the commit | medium | `rotate-credential` |
| `role-head-moved` | roles | A role made a commit. Nothing was reverted | medium | `review-commit` |
| `role-unrestorable-write` | roles | A role wrote outside its zone where unsaved work already lay. Nothing was reverted | medium | `review-and-save` |
| `role-guard-evaded` | roles | A run changed git's own configuration, or files after its end. No further role was started | medium | `inspect-git-state` |
| `role-ignore-changed` | roles | The ignore rules changed during a run; the hidden paths are named | medium | `acknowledge` |
| `role-secrets-unavailable` | roles | The store of keys could not be opened. Roles that need one were left out | medium | `restore-secrets-key` |

**The queue itself**

| Type | Raised by | Meaning | Weight and round | What ends it |
|---|---|---|---|---|
| `orphan-clarification-escalate` | lint B.3 | Questions open for over three weeks | medium | Program |
| `applied-pending` | lint B.3 | Questions answered and never applied | medium | Program |
| `spec-silent` | any skill | The rules do not cover a case | medium | The owner decides; `fix-process` for the engine |

## CLARIFICATIONS format

`## Open Items` holds open questions. An answered one moves to `_system/state/CLARIFICATIONS_ARCHIVE.md`; a
`## Resolved Items` section in the queue is read for older answers.

```markdown
### YYYY-MM-DD — {what it is about}

**Type:** {type}
**Subject:** {id or path}
**Source:** {skill and step, or the file}
**Suggested action:** {verb, or free words}
**Confidence tier:** surfaced
**Context:** {two to four sentences that need nothing else to be understood}
**Quote:** "{word for word}"
```

Required: `Type`, `Subject`, `Source`, `Context`; `Suggested action` and `Confidence tier` where the writer has them;
`Quote` whenever the source is a transcript. The owner talks the question through and does not open the file, so the
context names people, day and matter, no ids alone.

A proposal of a lens also has `**Action type:**` and `**Action params:**` (`lens-action-proposed`), `**Veto reason:**` with
the principle (`lens-action-veto`), `**Smart_resolve reasoning:**` in one to three sentences — a later sweep adds a line and
rewrites none — and, where there is one, `**Precedent:**` with links to earlier sessions.

An answered question also has `**Applied:** no|yes`, `**Resolution-date:**`, `**Resolution-action:**` with its payload, and
`**Rationale:**`. `_system/scripts/queue_items.py` lists the queue, shows chosen questions word for word, and moves the
answered ones to the archive: the archive first, each file replaced whole.

## Standing questions

A condition that lasts is one open question for each Type and Subject, with today's numbers, not one a night.
`_system/scripts/standing_items.py` alone writes them, between `<!-- standing:begin -->` and `<!-- standing:end -->`.

- **Everything outside the two markers is the owner's.** It survives every refresh and goes to the archive with the
  question. Nobody edits between them: notes and deferrals go below the end marker.
- **When the condition is gone,** the program archives the question with `**Closed-by:** program`, which tells it from an
  answer. One about a single thing (a pair, a principle, a candidate, the focus) in which the owner has written is left for
  them to end.
- **`suppress-until`** quiets the Subject for every program until its date.
- **A question of the same Type and Subject without markers** counts as open and is not touched.

## Resolution-action vocabulary

| Action | Target | Payload |
|---|---|---|
| `open-thread` | thread | `title, related_tasks: [ids], hub` |
| `close-thread` | thread | `resolution_text: "…"` |
| `keep-thread-open` | thread | — |
| `close-partial` | thread | `remaining_tasks: [ids], new_status` |
| `pursue-or-close` | thread | `choice: pursue \| close \| keep-watching, note` |
| `merge-notes` | the note kept | `deleted: [ids], merge_strategy`. `deleted` names the notes merged away: each moves to `4_archive/` with an Archive Note |
| `dismiss-duplicate` | note | — |
| `entity-retire` | identity | `kind: merge \| rename \| split \| void \| forget, successor \| successors: [ids], registry, gate: {ts, command, exit_code, residue_count}`. Never in auto mode. Who has a successor, and where `gate` comes from: `lifecycle.md → Identity Contract` |
| `entity-reclassify` | identity | `from_category, to_category, registry, gate`. Never in auto mode |
| `person-create` | `person-cluster` | `candidates: [ids], id, name, role, org, decisions: [ids]` |
| `person-attach` | `person-cluster` | `candidates: [ids], person, decisions: [ids]` |
| `person-dismiss` | `person-cluster` | `candidates: [ids], reason: one_off \| not_person, decisions: [ids]` |
| `person-split` | `person-cluster` | `groups: [{candidates: [ids], action: person-create \| person-attach \| person-dismiss \| keep-open}]` |
| `person-correct` | candidate; needs no question | `places: [{path, line, n, person}], decisions: [ids]` |
| `person-detach` | candidate; needs no question | `reverses: {decision}, decisions: [ids]` |
| `add-extension` | label | `registry: domains \| audiences, note` |
| `canonicalize-content-type` | note | `raw, chosen, applied`; read in old answers only |
| `update-hub-synthesis` | hub | `sections_updated: […], notes_integrated: [ids]` |
| `split-hub` | hub | `new_hub_ids: [ids], theme_separation` |
| `archive-hub` | hub | `target_path, reason` |
| `review-soul` | section of `SOUL.md` | `edits_applied, rationale` |
| `apply-lens-proposal` | lens proposal | `action_type, targets: [paths], from_lens, owner_modified`; `action_type` is any kind of `autonomy.md → Lens proposals` |
| `dismiss-lens-proposal` | lens proposal | `reason: constitution-conflict \| not-actionable \| wrong-target \| low-quality`; counts as precedent |
| `rotate-credential` | name of the key | `role, rotated`. The value counts as known: replaced at the service, stored again with `/minder:mem:role:edit`, and what wrote it is repaired |
| `review-commit` | role | `before, after, kept` |
| `review-and-save` | role | `paths: [{path, held_by: owner \| earlier-role}]` |
| `inspect-git-state` | role | `field, before, after`, or `paths`. By hand: the engine never writes inside `.git/`. Any key the role could reach counts as known |
| `restore-secrets-key` | time of the tick | `resolved, cause: key-missing \| key-wrong \| package-missing`. Never the key |
| `fix-role` | role | `action: edited \| paused, note` |
| `acknowledge` | role | `note`. Seen, nothing follows |
| `fix-process` | free | `suggestion` |
| `dismiss` | subject | `reason: noise \| not-actionable \| wontfix \| stt-artifact` |
| `defer` | subject | `until: YYYY-MM-DD` |
| `suppress-until` | subject | `date: YYYY-MM-DD, reason` |
| `backfill-evidence-trail`, `validate-applied-fixes`, `decide-policy` | — | Read in old answers only |

## Vocabulary governance

- A verb is added in this table first. One is never renamed or taken out without converting the answers that carry it.
- Where a row of `Types` names a verb, the question suggests that verb. Everywhere else free words will do.
