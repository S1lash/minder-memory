---
name: minder:mem:search
description: Search the owner's Minder Memory (Zettelkasten) knowledge base from any session. Finds notes by topic, person, project or keyword, and answers a question from several notes.
---

# /minder:mem:search — Search Minder Memory

> **Base.** Work on the base your caller or `MINDER_MEMORY_BASE` names; otherwise on the folder in the
> `**Minder Memory base:**` line of your instructions; otherwise, for reading only, on `zettelkasten/` of
> the repository you are in, and say so. A base is a folder whose parent holds `.engine-manifest.yml`.
> With no such base, or nothing but the last case and something to write, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. Paths below are relative
> to the base.

Finds what the base holds on a question and returns it, with an answer when a question was asked. It
reads and writes nothing.

## What was asked

A query in natural language. Take from it:

- **Keywords** — the main search terms
- **People, projects, concepts** — resolve each to its id (Step 1)
- **Time range** — "last week", "in January"
- **Type** — "meetings", "ideas", "tasks"

## Execution

A registry or a view this base does not hold yet is skipped.

### 1. Resolve names to ids

| Look in | For |
|---|---|
| `3_resources/people/PEOPLE.md` | a person's name → id (`firstname-lastname`, transliterated, lowercase) |
| `1_projects/PROJECTS.md` | a project's name → id |
| `_system/registries/TAGS.md` | the tags in use |
| `_system/registries/CONCEPTS.md` | the concepts in use, an axis apart from tags |
| `_system/registries/CONCEPT_NAMING.md` | how a concept is named: snake_case ASCII, English only |
| `_system/registries/DOMAINS.md` | the values of `domains:` |
| `_system/registries/AUDIENCES.md` | the values of `audience_tags:` |

### 2. Search

Start with the catalog, then run the rest in parallel:

- **Catalog** — `_system/views/INDEX.md`: one line per knowledge, archive, constitution and hub entry, the
  fastest way to a topic
- **Hubs** — `5_meta/mocs/`, with `_system/views/HUB_INDEX.md` as the overview of topics
- **Knowledge** — `1_projects/`, `2_areas/`, `3_resources/`, `4_archive/`
- **Records** — `_records/meetings/`, `_records/observations/`
- **Tasks and events** — `_system/TASKS.md`, `_system/CALENDAR.md`
- **Sources** — `_sources/`: the raw transcripts, in full text, when the notes lack the detail

Search the text for the keywords, and the frontmatter for the ids: `people:`, `projects:`, `tags:`,
`domains:`, `types:`, `concepts:`, `audience_tags:`, `is_sensitive:`, `origin:`.

### 3. Filter and rank

- A time range filters by `created:`, a type by `types:` or by the layer it names
- An exact keyword match outranks a tag match, and a tag match outranks a mention
- Keep the 5–10 most relevant notes

### 4. Return the result

For each note: its path in the base, title and date, the passage that matches, its tags.

When a question was asked, answer it first, from the notes together; the list of notes supports the
answer. When nothing was found, say so and name where you looked.

## Examples

```
/minder:mem:search meetings with my team about strategy
/minder:mem:search learning goal decisions
/minder:mem:search what did I think about AI agents in January
/minder:mem:search tasks related to acme-payments
/minder:mem:search ideas about content publishing
```
