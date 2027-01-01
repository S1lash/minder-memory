---
id: claude-zettelkasten
title: 'Claude Code: Zettelkasten Quick Reference'
created: 2025-01-01
tags:
- type/reference
- topic/zettelkasten
- topic/claude-code
modified: '2026-12-29'
---

# Claude Code: Zettelkasten Quick Reference

The map for a person or a session that opens the base for the first time. Every rule stands in the
document named beside it; where this card and that document differ, the document holds.

---

## Three layers

| Layer | Path | What it is |
|------|------|--------|
| Records | `_records/{meetings,observations}/` | One per transcript: summary and key points; a meeting also has decisions and tasks |
| Knowledge | `1_projects/` … `4_archive/` | One thought, decision or idea per note, with full frontmatter |
| Hubs | `5_meta/mocs/` | A living document per topic: what is understood now, and the map of how it came about |

---

## What `/minder:mem:process` does

What it reads first is the list in Step 1 of its `SKILL.md`.

```
0. Pre-scan: the index of people, signals for hubs
1. Load context
2. Find new files in _sources/inbox/, move them to _sources/processed/
3. Each file: read → is there speech at all → classify by 16 questions → records, notes, hubs, ideas
   → check the structure → self-review against the source → people → system files
4. Tasks, calendar, hub index, checks over the batch
5. Completion gate, then the batch report and its manifest
6. Report
```

---

## Rules worth knowing before anything else

1. **All** new files are processed, without asking.
2. The content keeps the language of the original; tags, ids and concept names are English.
3. Check the registry before creating an entity, and update it after. A person is the exception: only
   `people_core.py` writes a row of `PEOPLE.md`.
4. A note links to its source under `_sources/processed/` and never copies the transcript.
5. Work meetings go to `_records/meetings/`, solo recordings to `_records/observations/`.
6. Every transcript gets its self-review; whether the source is intact is checked separately.
7. An idea is a living document: look for the existing one before creating another.
8. New context about a known person goes into their profile.
9. Not sure? No silent decision: a question in `_system/state/CLARIFICATIONS.md`, a careful default,
   and the work goes on. A few layers that a program decides completely never ask:
   `_system/docs/autonomy.md → Layers`.
10. Every record, note, hub and profile carries `origin`, `audience_tags` and `is_sensitive`; a hub gets
    them from its members, and what the owner set stays.

---

## Names

- **Files:** `YYYYMMDD-short-semantic-name.md`
- **Tags:** `category/specific-tag`, with dashes; an axis of its own beside `concepts:`
- **Concepts:** `snake_case_ascii`, English, translated and never transliterated:
  `_system/registries/CONCEPT_NAMING.md`
- **People:** `firstname-lastname`, transliterated, lowercase, with a dash. Only an exactly recognised
  person gets the id into `people:`; everybody else is a candidate with a marker:
  `_system/docs/people.md → Invariants`
- **Projects:** `short-descriptive-name`
- **Folders:** `_system/registries/FOLDERS.md → Routing Rules`

---

## Skills

| Skill | Purpose |
|-------|---------|
| `/minder:mem:process` | Transcripts → records, notes, hubs and a batch report |
| `/minder:mem:maintain` | After a batch: threads, links with hubs, `CURRENT_CONTEXT` |
| `/minder:mem:lint` | Nightly: consistency, duplicates, profiles, the Lint Context Store |
| `/minder:mem:bootstrap` | Fills the system files once: an established base, a fresh one, or a mixed one |
| `/minder:mem:recap` | Saves a session to `_sources/inbox/claude-sessions/`; a text worth keeping word for word to `_sources/inbox/crafted/` (`--crafted`, `--crafted-only`), linked both ways |
| `/minder:mem:search` | Searches the base |
| `/minder:mem:agent-lens` | Runs the lenses that are due → `_system/agent-lens/{id}/{date}.md` |
| `/minder:mem:agent-lens-add` | A conversation in plain language → a finished lens (folder and registry row) |
| `/minder:mem:capture-candidate` | Appends one candidate for a principle to `_system/state/principle-candidates.jsonl`; takes no lock |
| `/minder:mem:check-decision` | Checks a decision against the active constitution: a verdict with citations, recorded in the Evidence Trail |
| `/minder:mem:regen-constitution` | Regenerates the derived views (constitution index and core, INDEX, the TAGS zone, the values in SOUL) |
| `/minder:mem:source-add` | Registers a type of source: a row in `SOURCES.md` and its inbox and processed folders |
| `/minder:mem:content` | The state of the content map; `--draft <topic>`; `--maintain` keeps the drafts in `6_posts/drafts/` alive |
| `/minder:mem:resolve-clarifications` | Goes through the open questions with the owner, theme by theme, and archives the answered ones |
| `/minder:mem:save` | Commits by category and pushes to `origin`; no other skill calls it |
| `/minder:mem:sync-data` | Pulls the owner's data from `origin` with a rebase; a conflict in prose goes to the owner |
| `/minder:mem:update` | Brings engine updates from `upstream`, asks about files changed here, runs migrations; never touches the owner's data on its own |
| `/minder:mem:roles` | The scheduled run: every due role in turn, its changes compared with its `writes:`, one line in `_system/roles/{id}/log.jsonl` |
| `/minder:mem:role:add` | Develops a wish into a role, tries it on real notes, writes `role.md`, tests it before it is switched on |
| `/minder:mem:role:edit` | Changes what a role does, when or where; pauses and resumes it; validates before writing |
| `/minder:mem:role:list` | Which roles exist, what they watch, when they last ran; reads only |
| `/minder:mem:role:ask` | Asks a role; answers from its state and log without running it |
| `/minder:mem:person:add` | Adds a person from what the base has already heard: shows the fragments, drafts the profile from their quotes only; no fragments, no person |

---

## Where the rules are

- `_system/docs/SYSTEM_CONFIG.md`: the index of the contract documents, by question
- `_system/docs/ENGINE_DOCTRINE.md`: the philosophy every skill runs by
- `_system/docs/batch-format.md`: what a batch leaves behind
- `5_meta/PROCESSING_PRINCIPLES.md`: the eight principles and the `projects:` axis
- `5_meta/CONCEPT.md`: the idea, its origins, its limits
- `integrations/skills/<name>/SKILL.md` in the repository root: how each skill works
- `dev/README.md` in the repository root: where to start when the engine itself is changed; how its
  documents are written: `dev/writing.md`
