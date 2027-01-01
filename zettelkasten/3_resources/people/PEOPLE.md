---
registry:
  identity: the person id (`firstname-lastname`) a `people:` or `speaker:` field carries
  writers:
    - zettelkasten/_system/scripts/people_core.py   # rows of `## People` and `## Removed`; the counts
    - scripts/lib/spec_sections.py   # the text above each table, and nothing else
    - /minder:mem:bootstrap   # the row of `## Owner`
    - /minder:mem:resolve-clarifications   # `Role` / `Org` of a row, on the owner's word
  readers:
    - zettelkasten/_system/scripts/_common.py
    - zettelkasten/_system/scripts/people_lib.py
    - zettelkasten/_system/scripts/identity_audit.py
  completeness:
    kind: closed
  checked_by: identity_audit
  # The text between each of these headings and its table is the engine's and
  # follows it; the rows, and any section of the owner's, are the owner's.
  prose_sections:
    - "_preamble"
    - "## Owner"
    - "## People"
    - "## Stale People"
    - "## Removed"
---

# People Registry

**Last Updated:** REPLACE_WITH_DATE

All people mentioned in the system. A person is added only from a candidate — see
`_system/docs/people.md → Invariants`.

**Schema:**
- `Mentions` — 1-per-file count across `_records/` and PARA. Written only by `people_core.py recount` (`_system/docs/people.md → Mention counting`)
- `Last` — latest `created` date among the files that name the person in `people:`. Written only by `people_core.py recount`
- A row moved to `## Stale People` carries a `Reason` per Archive Contract Form B (`_system/docs/lifecycle.md → Form by entity shape`).

---

## Owner

The person this base belongs to. Kept in its own section, separate from the general table, because mention counting does not apply to them: they are present in nearly everything, so a count carries no signal.

- **Identifier** — derived from `_system/SOUL.md → ## Identity → Name:` by the same `firstname-lastname` rule as every other row. It is the id used in `speaker:` on observation records.
- **Always a valid identity.** Identity checks treat the owner identifier as registered by definition — it is never reported as an identifier missing from the registry.
- **Registered, never auto-populated.** The owner is NOT added to the `people:` array of records and notes automatically. They are present by default almost everywhere; auto-population would inflate every count and carry no signal. Their *absence* from a record is what is significant.
- **Profile** — `3_resources/people/{id}.md`, same shape as any other profile (`5_meta/templates/person-template.md`), assembled by `/minder:mem:bootstrap` from SOUL, the active constitution and the registry.

| ID | Name | Role | Profile |
|---|---|---|---|
| _(seeded by `/minder:mem:bootstrap`)_ | | | |

---

## People

Ordered by `Mentions` descending, then by ID — the order is written by `people_core.py recount`.

| ID | Name | Role | Org | Profile | Mentions | Last |
|---|---|---|---|---|---|---|
| _(empty)_ | | | | | | |

---

## Stale People

People the owner moved out of `## People` as archival. Per Archive Contract Form B, every row here carries a `Reason` cell — free-form one-sentence rationale. `recount` keeps counting these rows.

| ID | Name | Role | Org | Profile | Mentions | Last | Reason |
|---|---|---|---|---|---|---|---|
| _(empty)_ | | | | | | | |

---

## Removed

Identifiers that left circulation per Identity Contract (`_system/docs/lifecycle.md → Identity Contract`). `Kind` is one of `merge`, `rename`, `split`, `void`, `forget`; `Successor` names the successor for `merge` and `rename`, the successors for `split`, and is empty for `void` and `forget`.

| Old ID | Kind | Successor | Date | Reason |
|---|---|---|---|---|
| _(empty)_ | | | | |
