# Formats

What a record, a note, a task, an event or a field looks like, and when a note is good enough to save. Who writes a file:
`write-territory.md`. How a person's id is made: `people.md`. What happens to an id later: `lifecycle.md`.

## Naming

- **A note file** — `YYYYMMDD-short-semantic-name.md`: the date first, a short English name, small letters, hyphens
  (`20260125-meeting-ivan-petrov-restructuring.md`). The `id` equals the file name without `.md`.
- **A tag** — `category/specific-tag`: small letters, hyphens inside a word, levels with `/` (`type/meeting`,
  `person/ivan-petrov`, `project/learning-goal`).
- **A folder** — small letters and hyphens, no spaces.
- **An id** — small letters and hyphens, no spaces; a name in another script is transliterated. A person:
  `people.md → Person id`. A project: a short name (`acme-payments`).

## Records

What was said or happened, light and close to the source. Templates: `5_meta/templates/record-template.md`,
`5_meta/templates/observation-record-template.md`.

| | `kind: meeting` | `kind: observation` |
|---|---|---|
| What it is | Several people speak | One person speaks alone |
| `kind` | May be missing: missing means meeting | Required |
| `id` | `YYYYMMDD-meeting-{person}-{topic}` | `YYYYMMDD-observation-{topic-slug}` |
| Default privacy | `origin: work`, `audience_tags: []`, `is_sensitive: false` | `origin: personal`, `audience_tags: []`, `is_sensitive: false`; `true` for therapy, health, family, money |
| Own fields | — | `recorded_at` (ISO), `speaker`: the owner's id from SOUL, `unknown` when unclear |
| Tags | `record/meeting`, `person/{id}`, `project/{id}` | `record/observation`, `person/{speaker}`, `topic/{topic}` |
| Sections | `## Summary`, `## Ключевые пункты`, `## Решения`, `## Action Items`, `## Упоминания людей`, `## Source` | `## Summary`, `## Ключевые пункты`, optional `## Контекст / настроение` and `## Упоминания людей`, `## Source`. Never decisions or action items: these live in notes with `extracted_from:` |

```yaml
---
id: YYYYMMDD-meeting-{person}-{topic}
title: "Встреча: {topic}"          # an observation: "Наблюдение: {topic}"
created: YYYY-MM-DD
source: _sources/processed/{source}/{timestamp}/transcript*.md
layer: record
kind: meeting
people: [person-id]                # only who was recognised exactly
people_pending: [cand-YYYYMMDD-xxxxxxxx-name-1]
projects: [project-id]
concepts: [concept_name_1]
origin: work
audience_tags: []
is_sensitive: false
tags: [record/meeting, person/{id}, project/{id}]
---
```

`people_pending:` holds the candidate ids of names not recognised exactly (`people.md → Invariants`) and stands only where
there are any, here and in every other format.

## Metric-day records

One day of one device. `process_metric_day.py` makes the record without a model, one file a day; nobody edits it by hand.
Processing the same day again: `autonomy.md → Layers`. Privacy is always `audience_tags: []`, `is_sensitive: true`,
`origin: personal`, with no exception for a single record.

| | `kind: biometric` | `kind: activity` |
|---|---|---|
| Source | a wearable (`garmin`, `oura`) | computer use (`activitywatch`) |
| Folder | `_records/biometric/{source}/` | `_records/activity/{source}/`, never under `biometric/` |
| `domains` | `[health]` | `[time, work]` |
| `device_estimate` | `true`: the numbers are the device's estimates | absent: they are measured |
| `concepts` | streaks and events (`low_hrv_streak`) | streaks (`late_night_work_streak`) |
| Sensitive because | health | window titles and addresses stand in it word for word |
| `## Key Numbers` | `sleep_h`, `hrv_ms`, `rhr`, `bb_end`, `stress_avg`, `readiness`, `steps`, … | the scores, `sustained_focus_h`, `human_switches`, `late_night_ratio`, `meeting_h`, `top_category`, … |
| `## Categorical Events` | changes of a status | absent |

Fields of both: `date`, `kind`, `domains`, `people: []`, the privacy trio, `device`, `concepts`, `source`
(`{source}/{date}.md`), `created`, `source_hash`; `metric_failures` only when the source had some.

Sections, each only when it has something to say: `# Biometric — {date}` or `# Activity — {date}`; `## Summary`, word for
word from the source; `## Key Numbers`; `## Baseline Deviations` (light, medium, strong); `## Categorical Events`;
`## Active Streaks`; `## Streak Transitions`; `## Source`.

A sparse metric such as `early_morning_h` is kept and never flagged. A day with under half an active hour gets a record, no
scores, and no place in the baseline.

## Knowledge note

What stays useful after the day is over, arranged by its subject. Template: `5_meta/templates/note-template.md`.

```yaml
---
id: YYYYMMDD-{type}-{topic}
title: "{Title}"
created: YYYY-MM-DD
modified: YYYY-MM-DD
source: _sources/processed/{source}/{timestamp}/transcript*.md
layer: knowledge
types: [decision]                  # → Types
domains: [work]                    # _system/registries/DOMAINS.md
projects: [project-id]
people: [person-id]
status: reference                  # → Statuses
priority: normal                   # high | normal | low
concepts: [concept_name_1]
origin: personal                   # → Privacy Trio
audience_tags: []
is_sensitive: false
tags: [type/decision, domain/work, person/{id}, project/{id}]
---
```

| Optional field | When |
|---|---|
| `extracted_from: {record-id}` | the note was taken out of a record |
| `related_to: {note-id}` | one of a group, not its main note |
| `supersedes: {note-id}` | it revises an earlier decision; the earlier note stays |
| `people_pending:` | as in a record |
| `contains:` (`tasks: N`, `ideas: N`) | the note has tasks or ideas; its absence is never a defect |
| `archived_at` | required with `status: archived`: `lifecycle.md → Archive Contract` |
| `content_potential`, `content_type`, `content_angle` | → Content Potential |
| `mentions: N` | an idea: how often it has come up |

`projects:` holds only live projects of `1_projects/PROJECTS.md`. Any other project is a tag or a link, never an invented
id (why: `lifecycle.md → Identity Contract`).

`## Evidence Trail` at the end of a note says, line by line, what changed it, when and from which source. Lines are only
added.

## Hub

The synthesis of a topic and how it changed. Template: `5_meta/templates/hub-template.md`.

```yaml
---
id: hub-{topic-slug}
title: "Hub: {Topic Name}"
aliases: []
created: YYYY-MM-DD
modified: YYYY-MM-DD
hub_created: YYYY-MM-DD
layer: hub
hub_kind: project                  # project | trajectory | domain; missing means project
domains: [work]
projects: []
people: []
chronological_map_mode: curated    # curated | derived; missing means curated
excluded_from_map: []
excluded_from_map_reasons: []
origin: work
audience_tags: []
is_sensitive: false
_engine_derived: [origin, audience_tags, is_sensitive]
related_notes: N
first_mention: YYYY-MM-DD
last_mention: YYYY-MM-DD
cadence: weekly                    # daily | weekly | sporadic
status: active                     # active | dormant | resolved | archived
priority: normal
tags: [hub, domain/{domain}, topic/{topic}]
---
```

- `hub_kind` decides which identities may stand in `projects:` — `lifecycle.md → Surfaces — roles, not paths`.
- `derived`: `render_hub_maps.py` writes the chronological map between its AUTO-GENERATED markers, which have to be there.
  `curated`: it is written by hand. `excluded_from_map` names records the derived map leaves out; the list of reasons has
  the same length.
- A hub has no `concepts:`. Those of its notes are gathered for the manifest only.

Sections: `## Текущее понимание` with `### Ключевые выводы`, `### Открытые вопросы`, `### Активные риски`;
`## Хронологическая карта`; `## Связанные знания` with `### Решения`, `### Инсайты`, `### Cross-Domain связи`;
`## Changelog`. In older hubs the first three also stand on the `##` level: read both, write the form above.

## Source section

A record or note never repeats its transcript. It ends with a pointer to it:

```markdown
## Source

**Transcript:** `_sources/processed/{source}/{timestamp}/transcript_with_summary.md`
**Recorded:** YYYY-MM-DDTHH:MM:SSZ
```

## Types

A type says what a note is. It does not decide the folder: `_system/registries/FOLDERS.md → Routing Rules`.

| Type | What it is |
|---|---|
| `decision` | A choice that was made |
| `insight` | A connection, conclusion or pattern that is not obvious |
| `reflection` | Thinking about oneself or about what happened |
| `idea` | An idea |
| `planning` | A plan |
| `technical` | Technical knowledge |
| `reference` | Something to look up |
| `log` | A diary entry, a report |
| `task` | A task; seldom a note of its own |
| `person` | Profile of a person |
| `project` | Description of a project |
| `record` | A record of what was said or happened |
| `hub` | A hub |
| `meeting` | Read in old notes, never written: a meeting is a record |

## Statuses

Of a knowledge note; a hub has its own four.

| Status | Meaning |
|---|---|
| `actionable` | Something has to be done |
| `waiting` | Waits for something |
| `someday` | Perhaps later |
| `reference` | To know |
| `archived` | In the archive |
| `merged-into` | Its content moved to another note; written by lint only |

## Threads

An open thread in `_system/state/OPEN_THREADS.md` is an umbrella topic over several related tasks somebody waits for. A
single waiting task is a line in TASKS, not a thread; the tasks are never copied one by one into threads.

- `- Related Tasks:` names the tasks of the thread. No such line means that no tasks are known.
- `hub: [[hub-id]]` names its hub. A thread that is new or has changed looks for one. It is linked only when the topic fits
  (`topic_relevance ≥ 1`); shared people alone never link.
- A linked thread is a bullet under the hub's `### Открытые вопросы`. When it is closed, the bullet goes and the result
  joins `### Ключевые выводы`.
- No run closes a thread. When all its tasks are done, that is one of four signs; two signs raise
  `thread-closure-suggested`, and the owner says yes. A closed thread carries `Resolution:`.
- Lint checks every night that the hub of a thread exists and that both say the same.

## Tasks

In a note, where a task lives:

```markdown
- [ ] What to do → [[link]] ^task-short-description
- [x] What was done ✅ YYYY-MM-DD ^task-short-description
```

The id is unique in its file.

`_system/TASKS.md` gathers them in six sections:

| Section | What belongs there | Line |
|---|---|---|
| **Action** | The owner does it | `- [ ] What — [[note]] ^task-id` |
| **Waiting** | The owner cannot go on until somebody delivers | `- [ ] **@person-id** what — deadline — [[note]] ^task-id` |
| **Delegate** | Somebody works on it and the owner follows; the result serves the team, not the owner alone | the same |
| **Someday** | Low priority, ideas | as Action |
| **Personal** | Not work | as Action |
| **Stale** | The owner put it aside | unchanged |

- **Which section.** The owner speaks of doing it themselves, or is named as the one who does (first name from
  `SOUL.md → Identity`): Action. Another person owes the owner an answer, a document, data: Waiting. The owner gave out or
  escalated the work and keeps track: Delegate. Not clear who does it: Action.
- **Streams.** Inside a section tasks are grouped under `### {stream}`: topics, projects, areas that grow out of the
  content. No list is given in advance.
- **Who does it** stands right after the checkbox. A bold `**@…**` further on is somebody the task mentions. Someone the
  registry knows is written by id. A plain name, `**@Name**`, stays while nobody knows who that is; once every note with
  this `^task-id` names the same person, one the line links to among them, and the name can be theirs,
  `reconcile_tasks.py --apply` puts the id there. A line with no link goes by a note that tells the task in the same words.
- **Merged tasks** keep all their ids on one line.
- **Stale is the owner's.** A task there goes back there on every regeneration, also while its note still says `- [ ]`.

The head of the file:

```markdown
**Last Updated:** YYYY-MM-DD
**Open:** N action / N waiting / N delegated / N someday / N personal
**Stale candidates:** N
**Total unique:** N
```

## Events

In a note: `- 📅 **YYYY-MM-DD HH:MM** — What happens ^meeting-id`

`_system/CALENDAR.md` gathers them in four sections:

| Section | What belongs there | Line |
|---|---|---|
| **Recurring** | Comes back regularly | `- 🔄 **Weekday HH:MM** (local time) — what — [[note]]` |
| **Upcoming** | One date of the owner | `- 📅 **YYYY-MM-DD** — what — [[note]]` |
| **Deadlines** | What others owe by a date | `- ⏰ **YYYY-MM-DD** — **@person-id**: what — [[note]]` |
| **Past** | The last two weeks; older ones go | as Upcoming |

## Concepts

`concepts:` names what a text is about, in English snake_case, translated and never transliterated. Name format and what is
done with a bad one: `_system/registries/CONCEPT_NAMING.md`. Never a question to the owner.

It stands on records, knowledge notes and project profiles; not on hubs, and not on people, who have ids. The type of a
concept is not part of its name: it stands in the manifest (`concepts.upserts[].type`), from the types
`_system/registries/CONCEPT_TYPES.md` marks as emitted.

## Privacy Trio

Three fields of every entity: records, notes, hubs, profiles of people and projects, principles, and each object in a
manifest.

| Field | Values | Missing means |
|---|---|---|
| `origin` | `personal`, `work`, `external` | From the path: `_records/meetings/` and `2_areas/work/` are `work`, everything else `personal` |
| `audience_tags` | Active tags of `_system/registries/AUDIENCES.md` | `[]`: the owner alone |
| `is_sensitive` | `true`, `false` | `false` |

`origin` says where something comes from and does not decide who may see it. `is_sensitive` is a separate brake before
sharing. The engine never widens an audience by itself.

**A hub** takes its trio from its notes: the most frequent origin, the audiences all of them share, sensitive when one of
them is. The fields named in `_engine_derived` are worked out again at every touch; whatever fills a missing field of a
hub names it there. The owner takes a field over by
removing its name there; from then on it stays as it is.

## Content Potential

Three optional fields, set together when others could use what the note says. A note that is purely operational, private or
bound to its context has none of them.

| `content_potential` | When |
|---|---|
| `high` | A personal experience that shows a professional principle; a specific technical insight or decision; an opinion on the industry; a reflection on career or leading; an own angle on business or product; a useful way of working; a personal reflection many will recognise |
| `medium` | An interesting kernel not yet developed; a public topic in a private context; a piece that could join others |

| `content_type` | What it is |
|---|---|
| `expert` | Professional or technical knowledge, architecture |
| `reflection` | Looking inward: psychology, self-analysis |
| `story` | An arc: a career, an experience, an event |
| `insight` | A connection that is not obvious, against intuition, a pattern |
| `observation` | A light first thought, noticed in passing |

One of these five. Another value is mapped by lint A.11; the mapping stands in `lint_content_markup.py` (`CANON_MAP`).

`content_angle` is always a list, also with one entry. Each entry is one sentence in the owner's language: why would
somebody read this?

```yaml
content_angle:
  - "Why delegation is hard for tech leads: it is not about trust"
```

## Language

Tags, types, ids, folders and field names are English. The title and text of a note keep the language of their source.

## Quality Checklist

Before a note is saved:

- the `id` equals the file name, tags have their form (→ Naming);
- every id in `people:` was recognised exactly and is in the registry; every other name is a marked candidate in
  `people_pending:`;
- every id in `projects:` is live in the registry;
- `## Source` names the raw file in `_sources/processed/`;
- links are `[[wikilinks]]`;
- each task has its own `^task-id`.
