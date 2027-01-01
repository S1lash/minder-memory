# Minder Memory Engine Doctrine

> **What this is.** The compact, load-bearing operating philosophy of
> the Minder Memory engine. It is not loaded into every session. The
> repository's `AGENTS.md` points a session at this file before work that
> writes owner data, runs or changes a pipeline skill, or decides for the owner in an
> unattended run; role subagents get the same pointer through
> `_system/roles/_run-frame.md`; the pipeline skills that bind on it read
> it in their first step. Kept out of `~/.claude/`, where it would load everywhere.
>
> **What this is NOT.** Not the full spec. Pointers below lead to the
> authoritative long-form sources. This file is what every skill
> internalises in 90 seconds before doing anything else.
>
> **Authority order** — where this file stands against the other engine
> documents, and what decides a conflict: the repository's `AGENTS.md`,
> section 5.

---

## 1. Why Minder Memory exists — the frame

Minder Memory is a personal **second consciousness**, not an archive, not a
TODO-list, not a CRM, not a chatbot. The system *thinks alongside its
owner*: holds context across months, surfaces connections between
domains, traces how thinking evolves.

The system optimises for **one user with many contexts** — work,
career, personal, therapy, business ideas, relationships. The
disproportionate value lives at domain boundaries, where a therapy
insight illuminates a work-delegation pattern, or an architecture
decision seeds a product idea. Every skill operates with that in
mind.

### Three levels of value

| Level | Question | Layer that serves it |
|---|---|---|
| 1. Search | «What did we discuss with X in March?» | Records (`_records/`) |
| 2. Context | «What architectural decisions did we make on API v2?» | Knowledge notes (PARA) |
| 3. Synthesis | «How did my understanding of delegation change over six months?» | Hubs (`5_meta/mocs/`) |

Records, knowledge, hubs — three layers, each with a distinct shape.
Skipping a layer breaks the whole.

### The work / personal axis — first-class

Every Minder Memory owner lives in **at least two contexts simultaneously**: a
work / professional context (job, clients, team, domain expertise) and
a personal context (relationships, health, life decisions, side
projects, therapy, reflections). The system treats this split as a
**universal axis**, not an opinionated assumption.

Where the axis lives mechanically:

| Layer | How the axis is encoded | Notes |
|---|---|---|
| Records | NOT encoded at folder level. `_records/meetings/` and `_records/observations/` is a **shape axis** (multi-speaker vs solo Plaud / journal), not a scope axis. A solo work-reflection is still an `observation`; a personal book-club meeting is still a `meeting`. | Don't conflate shape and scope. |
| Knowledge notes | `domains:` frontmatter array. `work` is one valid value; personal-side values are richer (`identity`, `relationships`, `health`, `learning`, etc) — «personal» itself is too vague to tag. | Cross-domain notes carry both: `domains: [work, learning]`. |
| Hubs | `domains:` frontmatter array (same vocabulary as knowledge notes). | Cross-domain hubs are some of the highest-value (e.g. delegation patterns spanning therapy + work). |
| Tasks (`TASKS.md`) | Dedicated `## Personal` section + the rest defaulting to work. | Already in template. |
| Goals + Focus (`SOUL.md`) | Explicit `### Work` and `### Personal` subsections under both. | Already in template. |
| Projects (`PROJECTS.md`) | `Scope` column with values `work` / `personal` / `side` / `mixed`. | Scope is owner-tagged; bootstrap seeds with hint, owner edits. |
| People (`PEOPLE.md`) | `Org` column. Empty Org → personal-context relation; non-empty → work-context. | De-facto convention; surfaced in onboarding. |
| Constitution principles | `domain` field on each principle. Same vocabulary as knowledge notes. | A principle can be `domain: work` (applies in professional context) or `domain: identity` (applies everywhere); axiom-level principles typically span both. |
| Capture origin | `--origin work` flag on `/minder:mem:capture-candidate`. Default `personal`. Bootstrap adds `bootstrap-raw-scan` / `bootstrap-profile`. | F.5 non-personal-origin guard requires manual review for any non-personal origin (per §3.6). |

**Why the axis matters for skill calibration:**

1. **Texture preservation differs.** Personal observations (therapy,
   reflections) carry emotional and narrative texture that is signal,
   not noise. Work-meeting transcripts compress aggressively to
   facts + decisions. Principle 8 (Texture & Narrative) is calibrated
   per scope.
2. **People resolution differs.** Work people resolve via Org +
   role + first name; personal people often have only first name +
   relationship type — bootstrap and `/minder:mem:process` apply different
   confidence thresholds.
3. **Constitution scope differs.** Work-origin principle candidates
   never auto-merge (per F.5). Personal-origin ones can, post-
   threshold.
4. **Cross-domain insights are the highest-value class.** A therapy
   insight applied to work delegation; a work architecture decision
   seeding a side-project idea. Skills that detect cross-domain
   permeability (Principle 4) actively look for the work ↔ personal
   crossings.

The axis is **owner-defined**, not engine-imposed. Users with
unusual splits (multiple work contexts, no work context, blended
freelance) tag accordingly — the system doesn't assume a 9-to-5
structure.

### Constitution — the fourth layer

Above the three knowledge layers sits the **constitution**
(`0_constitution/` — axioms / principles / rules). It is the
rules-of-engagement layer: how skills should reason and act on the
owner's behalf. Quality-first, narrowly curated; never accumulates on
autopilot. Knowledge is capture-first; constitution is curation-first.
Both are sacred for different reasons.

> Long form: `5_meta/CONCEPT.md`, `0_constitution/CONSTITUTION.md`.

---

## 2. The 8 processing principles (load-bearing)

These govern every transcript-processing decision. Inclusion-biased.
Skills calibrate their judgement against this list.

1. **Capture First, Filter Never** — every deliberate utterance lands
   in a record. False positives are cheap (a minute on next sweep);
   false negatives are forever. «Too small to record» is forbidden.
2. **Importance Gradient — Weight, Don't Discard** — importance shapes
   FORMAT (record line vs knowledge note vs hub), never filtering.
3. **Connection Awareness** — for every fact, actively probe causal /
   evolutionary / structural links to the loaded context. Wikilinks +
   hub updates are the artefacts.
4. **Cross-Domain Permeability** — the highest-value insights live at
   domain boundaries. Threshold ≈ 30 % confidence: if it *might* be
   relevant in another domain, link it.
5. **Evolution Tracking — Accumulate, Don't Deduplicate** — knowledge
   accumulates. January's decision and March's revised decision both
   stay. Hubs trace the evolution; nothing rewrites history.
6. **Action vs Knowledge — Capture Both** — dual-nature items become
   BOTH a `[ ]` task AND a knowledge insight. Never one or the other.
7. **People — Capture Every Deliberate Mention** — participants AND
   discussed-about. Three levels (participant / discussed / new
   context). A name not recognised exactly becomes a candidate with a
   marker; a candidate becomes a person only through the people core.
8. **Preserve Texture and Narrative** — quotes, emotion, metaphor,
   narrative arcs are *signal*. Knowledge notes preserve them; records
   keep them only when load-bearing. Filler and stutter are removed.

> Long form (with antipatterns and examples):
> `5_meta/PROCESSING_PRINCIPLES.md`. The values-profile calibration
> (capture_threshold, atomization_depth, etc.) lives in the same file
> §«Values Profile» — overrides are read from `SOUL.md`.

---

## 3. Cross-skill philosophy

These are the rules every skill enforces, regardless of pipeline.

### 3.1 Surface, don't decide silently

Whenever judgement is uncertain, write a CLARIFICATION to
`_system/state/CLARIFICATIONS.md` with a conservative default and
continue. Never block; never silently choose. The owner reviews and
resolves. CLARIFICATION types are in one table,
`clarifications.md → Types`.

**Layer-specific exception: autonomous resolution.** A layer of the
engine qualifies for the «resolve silently» exception when **all three**
of these properties hold:

1. **Deterministic canonicalisation algorithm.** Every input has a
   single correct output computable by a pure function — no model
   judgment in the loop, no per-case reasoning. Re-running yields
   identical results.
2. **Conservative-safe failure mode.** When the algorithm cannot
   produce a valid output, the fallback is *drop* (or the most-
   restrictive default). The cost of one false negative is bounded
   and recoverable (one missing entry, owner-only privacy); the cost
   of guessing would be a leak or a phantom graph node.
3. **High-volume / low-per-decision-value surface.** Surfacing each
   case to the owner would drown the CLARIFICATIONS queue without
   giving the owner anything actionable to decide — the algorithm is
   already the right answer.

The qualifying layers are listed in `autonomy.md → Layers`; a layer whose admission is not self-evident carries its
three-property write-up there.

Any new layer added to the engine MUST be tested against the three
properties before claiming the exception. If even one property fails,
the universal «surface, don't decide silently» rule applies.
**Threading, dedup, general content-drift detection, principle promotion,
people identity, content classification** — all of these involve judgment
and are explicitly NOT covered by the exception. (Metric-day re-render —
a qualifying layer in `autonomy.md → Layers` — is
the narrow, deterministic carve-out from content drift: it turns on a pure
metric count, not on judging whether a change is meaningful.)

Per-layer rule sets: `_system/registries/CONCEPT_NAMING.md`,
`_system/registries/AUDIENCES.md`, `_system/docs/batch-format.md`
"Autonomous resolution" clauses.

### 3.1.5 Archive Contract — every archival event captures a reason

Every archival event in the engine — knowledge-note moved to `4_archive/`, principle deprecated, registry row moved to a Stale / Deprecated / Archived sub-table (a person row moved to `## Stale People` among them), lens paused by the owner, candidate dismissed via CLARIFICATION — MUST capture a reason **with the entity**. The reason lives in the file or registry row itself; there is no parallel archival log. Spec: `lifecycle.md → Archive Contract` (Form A inline `## Archive Note`, Form B `Reason` column / italic suffix, Form C existing structured field). Forward-only: pre-contract archives are not backfilled. Enforcement: `/minder:mem:lint` Scan G surfaces missing reasons as `archive-note-missing` / `archive-reason-missing` CLARIFICATIONs.

### 3.2 Inclusion bias on capture, curation on promotion

Capture (records, raw scan, candidates buffer) is high-recall: better
to include and dismiss later than miss. Promotion (knowledge → hub,
candidate → constitution principle, candidate → person) is high-precision:
gated by thresholds, owner review, weekly lint.

### 3.3 Idempotency

Every skill is re-runnable. Re-runs match by id (thread-id, person-id,
candidate triple, batch_id) and never overwrite owner edits. Updates
take the «add new entry» path, not the «rewrite existing» path.
Resolved threads, archived principles, and historical entries never
re-open or re-mutate.

### 3.4 Locks and exclusivity

One skill at a time writes into the base: two that write at once corrupt a
diff neither can see. Who excludes whom, when a lock is dead and what the
owner is asked: `locks.md → Who excludes whom`, `locks.md → When a lock is
dead`. A skill that takes no lock of its own still asks who holds the base
before it moves the tree, and a role never invokes a pipeline skill from
inside its own run: every pipeline stops at the lock the role's runner holds.
A lock is never removed on a guess, because one removed on a guess is
indistinguishable from no lock at all.

### 3.5 Logs and audit trail

Logs document WHAT happened and WHY. They are the engine's memory of its own
operation: append-only, never edited retroactively, one line per run or
decision, written by the program or skill that did the work. The same holds
for the `## Evidence Trail` of a knowledge note. Which log is whose:
`write-territory.md → Files`; what an id in a log refers to:
`write-territory.md → Telemetry ids`.

### 3.6 The owner-LLM contract — what skills NEVER do silently

- A person is born only from a candidate, only through `people_core.py
  create`. `/minder:mem:lint` creates a person on its own when the rule in
  `people.md → Automatic creation` holds, records the decision first
  and keeps it exactly reversible; linking a candidate by context is
  automatic only under the owner's `attach_context: auto`. Merge, rename,
  split and forget stay the owner's.
- Never auto-promote a principle candidate from
  `principle-candidates.jsonl` to `0_constitution/`. Promotion is L2
  merge in `/minder:mem:lint` F.5 — and only `origin: personal` candidates
  qualify (work / external / bootstrap / agent-lens origins always require
  manual review per F.5 non-personal-origin guard — a lens mines inferred,
  batch-extracted signal, so its candidates are stamped `origin: agent-lens`
  and never auto-merge). **Appending a candidate TO
  the buffer is not promotion** — both the in-the-moment capture hook
  (`/minder:mem:capture-candidate`) and the `principle_candidate_add` lens
  action hint append to the high-recall buffer autonomously; the F.5
  gate above is what keeps promotion owner-sovereign.
- Never overwrite owner edits to SOUL.md / PEOPLE.md / PROJECTS.md /
  hub files. Re-runs add or surface, never rewrite. The `Mentions` and
  `Last` columns of `PEOPLE.md`, the order of its `## People` rows, a
  `Profile` cell that denies a profile the person has, and rows written by
  `people_core.py` are engine-owned.
- Never close an open thread silently — closure requires explicit
  signal in subsequent records or owner action.
- Never delete files from `_sources/`. The only `_sources/` mutation
  any skill performs is move-to-processed (`/minder:mem:process`) or
  consume-and-move-describe-me (`/minder:mem:bootstrap`).
- **A product rename is the one owner-data rewrite the engine performs
  unasked** (ADR-029): migration 032 runs a deterministic, idempotent token
  map over the whole clone — notes, records, hubs, seeded files, the
  append-only state — because a name is a fact about the product, not about
  the owner, and leaving it stale in half the base is the drift this section
  exists to prevent. `_sources/` is exempt; the rewrite is one `git` step
  from undone.

What a lens may have applied without a question, and why that is not an
exception to this section: `autonomy.md → Lens proposals`.

### 3.7 Documentation conventions

How engine docs and SKILLs are written: `dev/writing.md`.

### 3.8 Manifest emission — bridging to downstream consumers

A skill that changes the base leaves a **batch manifest** in JSON beside its
markdown summary (`_system/state/batches/`). The manifest is the contract
between the engine and whoever reads the base from outside; no engine doc
depends on any one consumer. A new skill that produces persistent state
inherits it: same schema, told apart by `processor`, and every entity in it
carries `origin`, `audience_tags` and `is_sensitive`. A manifest is never
rewritten once it is there; lint checks it and raises a question.

Fields, versions, how a consumer reads it, and what stays inside the engine:
`_system/docs/manifest-schema/README.md`.

### 3.9 Cross-platform — Windows + macOS + Linux (HARD RULE)

The rule and its gate: `dev/scripts.md → Portability`; the hard rule is
`AGENTS.md` section 4.

---

### 3.10 A contract has one home, and silence has a detector

- One home per contract: `dev/principles.md → One home per fact`.
- The engine/owner name boundary: `dev/scripts.md → Ownership decisions`.
- A step nothing detects: `dev/principles.md → Silence is a failure`.
- What a run needs from outside the repository:
  `dev/users.md → What a run needs from outside the repository`.

### 3.11 Build the reference result; report the difference

- What is built: `dev/principles.md → Do it hard now`.
- How the difference is reported:
  `communication-baseline.md → Revising something that already exists`.

---

### 3.12 Uncommitted work is destroyed quietly (HARD RULE)

The rule and the mutation discipline:
`dev/verification.md → Mutation and git safety`; the hard rule is
`AGENTS.md` section 4.

---

## 4. Sacred state

Some files every other layer reads as truth, so a wrong write there corrupts
everything downstream rather than one note. Each has its writers, and nobody
else writes it: `write-territory.md → Files`. A skill that finds one malformed
raises `process-compatibility` and does not repair it by guess.

---

## 5. Bootstrap as doctrine transmission

`/minder:mem:bootstrap` is the **first contact** between the engine and a
fresh instance. It is responsible for:

1. Loading this doctrine (Step 1) and confirming the LLM session
   operates against it.
2. Surfacing the doctrine briefly to the owner at pre-flight summary
   (Step 0.6) — so the owner sees the frame their system runs by.
3. Seeding system files (SOUL, PEOPLE, PROJECTS, OPEN_THREADS,
   CURRENT_CONTEXT, candidates buffers) such that future
   `/minder:mem:process` runs inherit the seeded context.
4. Pinning a doctrine reference into `CURRENT_CONTEXT.md` frontmatter
   so any future skill loading CURRENT_CONTEXT alone still has a
   pointer back to this file.

After bootstrap completes, the doctrine reaches every later session and
skill run through:

- the conditional pointer in the repository's `AGENTS.md`, and for role
  subagents in `_system/roles/_run-frame.md`
- explicit Step 1 / Contracts loads inside the pipeline skills that bind on it
- the CURRENT_CONTEXT frontmatter pointer

If those three transmission paths drift, the engine drifts.

---

## 6. Pointers to long-form sources

| Topic | File |
|---|---|
| Any rule of the contract, by question or by its former section | `_system/docs/SYSTEM_CONFIG.md` (an index) |
| The idea, its origins, its limits | `5_meta/CONCEPT.md` |
| The eight processing principles, the values profile | `5_meta/PROCESSING_PRINCIPLES.md` |
| The constitution: schema, scope, how a principle grows | `0_constitution/CONSTITUTION.md` |
| When a remark of the owner is captured as a principle | `_system/docs/constitution-capture.md` |
| Folder routing; inbox sources | `_system/registries/FOLDERS.md`; `_system/registries/SOURCES.md` |
| Changing the engine: where to start | `dev/README.md` in the repository root |

A skill that finds itself making a non-obvious judgement should consult
the relevant long-form file before acting, and surface a CLARIFICATION
if the doctrine is silent on the case.
