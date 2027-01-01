---
last_updated: 2026-10-12
registry:
  identity: the concept-type code a concept entry carries in `type`
  writers:
    - maintainer
  readers:
    - zettelkasten/_system/scripts/_common.py
    - zettelkasten/_system/scripts/emit_batch_manifest.py
    - zettelkasten/_system/scripts/build_concept_registry.py
  completeness:
    kind: closed
  checked_by: check_registries
---

# Concept Types Registry

The engine's concept-type vocabulary. Names the **kind** of a concept
node — what the node represents in the knowledge graph — independent of
its life-area context (`domains:`) or audience scope (`audience_tags:`).

Concept type is the third closed axis on a concept entry; the other
two are documented in `CONCEPT_NAMING.md` (open name graph) and
`DOMAINS.md` (closed life-area axis).

---

## One home for the vocabulary

This file is the vocabulary's only home. The type tables below are read,
never restated:

- `_system/scripts/_common.py` parses them on first use and derives
  `CONCEPT_TYPES_ALL` (every row), `CONCEPT_TYPE_DESCRIPTIONS` (the
  Description column), `EMITTED_CONCEPT_TYPES` (rows whose `Emitted` cell is
  `yes`) and `RESERVED_TYPE_WORDS` (every row — a bare type word is not a
  concept name, `CONCEPT_NAMING.md` rule 8). A row added here reaches every
  one of them with no code edit.
- `emit_batch_manifest.py` validates `concepts.upserts[].type` against the
  emitted set; its legacy alias map lands only on emitted types.
- The manifest schema (`_system/docs/manifest-schema/v2.json`) cannot read a
  file, so its `concept_type_enum` is pinned equal to the emitted set by
  `scripts/check_registries.py --rule concept-types`.

The concept-matcher subagent (`/minder:mem:process` Step 3.4.5, inbox and
`--reprocess-corpus` modes) assigns one emitted type to every concept it
coins; the descriptions give it the context to disambiguate cases the
prompt alone cannot resolve (`IDEA` vs `THEME`, `GOAL` vs `VALUE`).

A downstream consumer that maps these codes onto its own enum is a reader:
it may lag behind this file, and it maps a code it does not know to its own
fallback, but it never invents a code this file lacks. The Java consumer's
parity test (`test_common.py::TestConceptTypeRegistry::test_java_codes_are_in_the_registry`)
asserts exactly that where its source is checked out beside this repository.

---

## Emitted vs not emitted

`person` and `project` are in the vocabulary but are never emitted on the
concept channel: they are first-class entities with dedicated registries
(`PEOPLE.md`, `PROJECTS.md`). See `_system/docs/batch-format.md`
§"Concept scope". If a subagent ever returns `type=person` or
`type=project`, the gate drops the entry as `concept-type-drop-autofix`.

---

## The types

Values are lowercase codes. Groups are presentational; the vocabulary is
the flat union of every table's rows.

### Entities — things that exist in the world

| Code | Description | Emitted | Notes |
|---|---|---|---|
| `person` | People and contacts | no | People are first-class entities (`PEOPLE.md`); the code exists for downstream graph completeness. |
| `organization` | Companies, teams, communities | yes | A company, team, project group, community. Distinct from `project` (initiatives) and `person` (individuals). |
| `project` | Projects and initiatives | no | Projects are first-class entities (`PROJECTS.md`); the code exists for downstream graph completeness. |
| `idea` | Ideas and concepts | yes | A specific idea or proposal. Distinct from `theme` (broad topic) by being a concrete, articulable proposition. |
| `tool` | Technologies and instruments | yes | Software, frameworks, hardware, methodologies-as-tools. Distinct from `skill` by being external; `skill` is a competency. |
| `skill` | Skills and competencies | yes | A capability someone has or is acquiring. Distinct from `tool` (the thing) and `learning` (the act of acquiring). |
| `location` | Places and locations | yes | Physical or virtual places. Cities, offices, online communities-as-places. |
| `technical` | Architecture, systems, protocols, data and integration | yes | How a system is built or connected: an architecture, a protocol, a data model, an integration pattern. Distinct from `tool` (a named product someone uses). |

### Events and states — temporal or episodic

| Code | Description | Emitted | Notes |
|---|---|---|---|
| `event` | Events and meetings | yes | A specific occurrence. Conferences, meetings, releases, incidents. |
| `emotion` | Emotional states | yes | Named affective states the owner experiences or observes. |
| `theme` | Topics and themes | yes | A broad recurring topic. Distinct from `idea` (a specific proposition) by breadth. |

### Behavioural — drivers, constraints, choices

| Code | Description | Emitted | Notes |
|---|---|---|---|
| `goal` | User goals and objectives | yes | What the owner is trying to achieve. Distinct from `value` (what they care about) by being a target outcome. |
| `value` | Personal values and principles | yes | What the owner cares about. Distinct from `goal` (target) by being orienting/standing rather than achieved. |
| `preference` | User preferences | yes | Stated or revealed leaning between options. Lighter than `value`; can change without identity shift. |
| `constraint` | User constraints and rules | yes | Hard or soft boundary on action. Time, money, ethics, capacity. |
| `algorithm` | Generalized decision patterns and reasoning sequences | yes | A reusable how-to for a class of decisions. Distinct from `decision` (one specific choice). |
| `decision` | Explicit choices with reasoning and alternatives | yes | One specific choice between alternatives, with rationale. Distinct from `algorithm` (the pattern). |

### Meta — fallback / uncategorised

| Code | Description | Emitted | Notes |
|---|---|---|---|
| `fact` | Individual facts and notes | yes | Single-fact concepts that fit no other type. Last resort before `other`. |
| `other` | Other concepts | yes | Genuine catch-all. The subagent uses `other` only when no other type applies AND `fact` is also wrong. |

---

## On violation — autonomous resolution

The concept-type layer is autonomous on the deterministic substrate.
No CLARIFICATIONs raised on type validation; unknown values are
silently dropped at emit/lint boundary.

| Condition | Engine action | Fix-id |
|---|---|---|
| Code is an emitted type | Pass-through. | — |
| Code is a type whose `Emitted` cell is `no` | **Silent drop** — entry is rerouted as a structural concern (see Emitted vs not emitted above). | `concept-type-drop-autofix` (reason: `first-class-entity-not-concept`) |
| Code well-formed but not in this registry | **Silent drop**. | `concept-type-drop-autofix` (reason: `not-in-mirror`) |
| Uppercase / mixed case | **Silent autofix** to lowercase via `normalize_concept_type`; then revalidate. | `concept-type-normalise-autofix` |
| Empty / null / non-string | **Silent drop**. | `concept-type-drop-autofix` (reason: `empty-or-malformed`) |

**Why fail-closed via drop.** A misclassified type pollutes
downstream consumer routing. The safest failure is "no type"
(a downstream reader maps it to its own fallback), never "guessed". The
engine never coins a type outside this file.

---

## Heuristics for novel cases (subagent guidance)

When the concept-matcher subagent assigns a type to a newly coined
concept, it follows these heuristics in order:

1. **Is it a known-named entity (org/place/tool)?** → `organization`,
   `location`, `tool`. Stop.
2. **Is it how a system is built or connected (architecture, protocol,
   data model, integration)?** → `technical`.
3. **Is it a competency someone has?** → `skill`.
4. **Is it a specific dated occurrence?** → `event`.
5. **Is it an affective state?** → `emotion`.
6. **Is it a broad recurring topic?** → `theme`. (If concrete
   proposition, prefer `idea`.)
7. **Is it a concrete proposition or articulable plan?** → `idea`.
8. **Is it an aspiration or target?** → `goal`.
9. **Is it an orienting principle or "what I care about"?** → `value`.
10. **Is it a stated leaning between options?** → `preference`.
11. **Is it a boundary on action?** → `constraint`.
12. **Is it a reusable how-to / decision pattern?** → `algorithm`.
13. **Is it a specific choice with alternatives + reasoning?** → `decision`.
14. **Is it a single fact?** → `fact`.
15. **None of the above?** → `other`.

**NEVER assign `person` or `project`.** Those flow as first-class
entities through PEOPLE.md / PROJECTS.md; the subagent's prompt
explicitly excludes them from the assignable set.

---

## Changing the vocabulary

A new type is one row in the right table above, with its `Emitted` cell.
Then, in the same change:

1. `v2.json`'s `concept_type_enum` gains the code when it is emitted (a
   MINOR schema change, recorded in the schema README's SemVer log);
   `check_registries.py --rule concept-types` is red until it does.
2. VERSION bumps with a release note naming the new type.

A downstream reader adds the code on its own schedule; until then it maps
the code to its fallback.

---

Sibling axes: `domains:` → `DOMAINS.md`, `audience_tags:` →
`AUDIENCES.md`, concept names → `CONCEPT_NAMING.md`, `tags:` →
`TAGS.md`.
