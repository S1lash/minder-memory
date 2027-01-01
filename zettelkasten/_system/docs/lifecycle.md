# Lifecycle

What happens when something is archived, renamed, retired or forgotten, and before something new gets an id. How a person
is born: `people.md`. Who writes: `write-territory.md`.

## Archive Contract

Every archival carries a reason, and the reason lives with the entity itself, never in a separate log.

An archival takes something out of active use: a note moves to `4_archive/` or gets `status: archived`, a principle is
deprecated, a row moves to an archive section, a lens is switched off, a candidate or question is dismissed. The identifier
stays valid. When it ends, that is an identity change (→ Identity Contract).

Only what was archived on or after the day the contract began is checked (`ARCHIVE_CONTRACT_ADOPTED` in
`_system/scripts/lint_scans_notes.py`); nothing older is filled in.

### Form by entity shape

The form follows the shape of the entity, not the skill that archives it.

**Form A: a file.** A note, a hub, a profile gets a block at its end:

```markdown
## Archive Note

- date: YYYY-MM-DD
- reason: "<one sentence in the owner's words>"
- triggered_by: owner | /minder:mem:resolve-clarifications | <skill>
- superseded_by: [[wikilink]]   # required after a merge or a rename, otherwise left out
```

and in its frontmatter `status: archived` with `archived_at:`, the same day as in the block. `triggered_by` names who
acted: a skill that applies the owner's answer names itself, and the owner's reasoning goes into `reason`.

A principle is the exception: its `## Evidence Trail` gets the entry `deprecated — reason: {reason}; status: archived`
(`0_constitution/CONSTITUTION.md` §9), and that entry is the reason. No Archive Note, no `archived_at`.

**Form B: a row.** It moves out of the active table into the archive section, whose `Reason` cell is filled. Active tables
have no such column.

| Registry | Archive section |
|---|---|
| `3_resources/people/PEOPLE.md` | `## Stale People` |
| `1_projects/PROJECTS.md` | `## Archived Projects`: dropped before it was finished. A completed project is no archival and needs no reason |
| `1_projects/PROJECTS.md`, an identity that ended | `## Retired Identifiers`, with `Successor`; after a split all of them, separated by commas |
| `_system/registries/SOURCES.md` | `## Deprecated Sources` |
| `_system/registries/AGENT_LENSES.md` | `## Paused/Archived Lenses`, shipped lenses only. A lens the owner switches off has `reason` under `lenses:` in `insights-config.yaml` |
| `_system/TASKS.md` | `## Stale`: the line ends in the reason, `- [ ] Order a projector — [[20260114-offsite]] ^task-order-projector *(the room has one)*` |

**Form C: a field that exists already** becomes required.

| Where | Field | For |
|---|---|---|
| An answered question | `**Rationale:**` | `dismiss`, `dismiss-duplicate`, `archive-hub`, `close-thread`, `person-dismiss`, `merge-notes` (the note merged away), `pursue-or-close` with `close` |
| `people-resolutions.jsonl` | `reason` | every `dismiss` decision |
| A closed thread | `Resolution:` | every entry under `## Resolved`; `resolution_text` is the name in the answer's payload |

The weekly archive of `principle-candidates.jsonl` is a snapshot and needs no reason per line: why a candidate was turned
down stands in the answer that did it.

### Cross-cutting rules

- **One write.** The flag or the moved row and the reason land together.
- **Once.** An archive note is written once and never removed; the owner may reword it. Archiving again changes nothing.
- **Watched.** Lint scan G reports a missing reason: `archive-note-missing`, `archive-reason-missing`.

## Identity Contract

An identity change is one unit of work and leaves nothing behind.

An identity is anything with an identifier, a registry that declares it and places that refer to it. One procedure serves
them all. A registry joins it by declaring its surfaces (`RegistrySpec` in `identity_audit.py`), never by a special rule
inside the procedure.

| Kind | How it changes | What checks it |
|---|---|---|
| Project, trajectory, person | This contract, in full | `identity_audit.py`: it blocks process at its final gate and runs in lint A.8 every night |
| Concept | A rename through `aliases` in `CONCEPTS.md`, which lint applies; the list is generated anew | Applying the aliases |
| Source | `SOURCES.md → ## Deprecated Sources` | Nothing |
| Hub without a registered identity | Form A with `superseded_by`, which readers follow | Nothing |
| Lens | There is no procedure for retiring one | Nothing |

"Nothing" frees nobody: whoever makes the change by hand owes the same.

### Kinds of identity change

| Kind | What happens | Successor | Example |
|---|---|---|---|
| `merge` | It became part of another | one | Two rows are one person; two projects become one |
| `rename` | The same under another id | one | A misspelt surname |
| `split` | It became several | two or more | One row was two namesakes |
| `reclassify` | It lives on in another category | none | A project becomes a trajectory |
| `void` | It never existed | none, forbidden | A mishearing that named nobody |
| `forget` | A real person the owner does not keep; people only | none, forbidden | A one-off contact |

### Surfaces — roles, not paths

| Role | What it is |
|---|---|
| membership field | `projects:`, `people:` in the frontmatter |
| namespaced tag | `{namespace}/{id}` in `tags:` |
| wikilink | `[[id]]`, bare or with a label |
| node card | the identity's own `.md` file |
| node container | its own folder with a README |
| hub | the hub whose id is exactly `hub-{id}` |
| registry row | the row that declares it |
| tag-registry row | the count in `TAGS.md`: derived, corrected by generating it again |

A role that a registry does not declare does not exist for it. **Identifiers are compared whole**, never as part of a
longer one: a longer id that contains a retired one is another identity and is not touched.

**`hub_kind` of a hub** says the same category as the registry: `project`, `trajectory` or `domain`; missing means
`project`. Only a live `project` may stand in `projects:`. A trajectory is the tag `trajectory/{id}`, a domain goes into
`domains:`. When hub and registry disagree, or the value is a fourth one, that is reported against the hub and never
repaired in silence, for either repair moves every note of the hub. Changing the kind is a `reclassify`.

A hub whose id is not `hub-{id}` of a registered identity is an identity of its own.

### Surface classes

| Class | What is owed |
|---|---|
| LIVE | It moves: membership fields, tags, links, nodes, the row that declares the identity |
| DERIVED | It is generated again, never edited: indexes, gathered lists, views |
| IMMUTABLE | It is never touched and does not count |
| UNCLASSIFIED | A path no rule names. It counts as residue, for a scan that skips what it does not know proves nothing |

IMMUTABLE: `_sources/`, manifests, append-only logs, lens outputs, the archive of questions, and the prose of records.
Links (`[[id…]]`, `**@id**`) and candidate markers inside a record, and its frontmatter, are LIVE. A record whose
frontmatter names a retired identity is residue; one whose prose mentions it is history.

**Residue** is live references to a retired id, unclassified paths, malformed registry rows and orphan tags. A run for one
identity (`--identity`) counts only the first.

**An orphan tag** is `{namespace}/{id}` with a namespace a registry claims and an id it never declared. Registering it,
changing the tag and dropping the tag are three different decisions, and only the owner knows which: it is never settled
automatically. Those a base already had stand in `_system/state/identity-orphan-baseline.txt`, a list that only shrinks.

### Obligations

1. **In one go.** Every live surface moves together with the decision.
2. **Nothing left.** A scan proves it; the writer's word does not.
3. **A sound row.** A row that breaks the successor rule of its kind is a defect of the row and stops every automatic
   rewrite for that identity.
4. **Proven for this identity.** The scan runs for the one identity, through `identity_gate.py`, and the JSON line it prints
   is copied into the answer as `gate`. What another identity left behind neither fails this change nor is repaired by it.

### Successor integrity

A successor stands in the same registry and is live when the row is written. It may be retired itself later, so a reader
follows the chain to the last live one and writes that. A chain that does not end there — a circle, a void identity, another
registry, an id nobody holds — has no target: the rows are reported, and nothing is guessed.

### Canonical node

The place that speaks for an identity is its hub, else its card, else the README of its folder. The others say that they
are derived. A retired identity is found at its last live successor.

### References with no single target

- **void** — references stay as they are and do not count.
- **split** — the owner decides each reference among the successors, one place at a time, until none is left.
- **forget** — links become their label or the name from the registry, the id leaves every live surface, nothing is frozen.
  `people_core.py forget` does all of it, writes the summary decision and proves it with the same scan; its `gate` is copied
  into the answer. The row under `## Removed` keeps the id from being given again.

### Enforcement

`/minder:mem:resolve-clarifications` Class I writes the retirement sections of both registries. It refuses a row that breaks
its successor rule and is done only with a clean scan. Lint A.8 counts residue again every night and names whatever a write
let through.

## Birth of an identity

A person is born only from a candidate: `people.md → Invariants`. For everything else, before a new id is written: make the
id (`formats.md → Naming`) and search the registry.

- **The same id or name is there:** use it.
- **A similar one is there:** that is no match. Ask.
- **Nothing is there:** only the writer of that registry creates a row. `/minder:mem:process` never invents a project: an
  unknown one stays a tag or a link.
