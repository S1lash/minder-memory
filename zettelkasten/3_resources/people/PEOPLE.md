# People Registry

**Last Updated:** REPLACE_WITH_DATE

All people mentioned in the system. A person is added only from a candidate — see
SYSTEM_CONFIG → People Lifecycle (`_system/docs/SYSTEM_CONFIG.md`).

**Schema:**
- `Mentions` — 1-per-file count across `_records/` and PARA. Written only by `people_core.py recount` (SYSTEM_CONFIG → Mention counting)
- `Last` — latest `created` date among the files that name the person in `people:`. Written only by `people_core.py recount`
- A row moved to `## Stale People` carries a `Reason` per Archive Contract Form B (`_system/docs/SYSTEM_CONFIG.md`).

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

Identifiers that left circulation per Identity Contract (`_system/docs/SYSTEM_CONFIG.md`). `Kind` is one of `merge`, `rename`, `split`, `void`, `forget`; `Successor` names the successor for `merge` and `rename`, the successors for `split`, and is empty for `void` and `forget`.

| Old ID | Kind | Successor | Date | Reason |
|---|---|---|---|---|
| _(empty)_ | | | | |
