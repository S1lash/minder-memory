# Decisions

Owns: why the engine is the way it is; the decision log; the ADR triggers.

Not here → the principles every engine rule descends from: `dev/principles.md`; how text an agent follows is written: `dev/writing.md`.

This is the decision log of the engine. It is the one engine document where the evolution is the
content: an entry records the moment of a choice together with its context, the alternatives that
were weighed and the consequences, so an entry is never rewritten to match today's state. An entry
brought up to today's truth loses exactly what it exists to keep.

What does not live here is the specification in force. Every rule that runs today has its own home —
the canon file, contract document, registry or skill the entry names. An entry holds the reasoning,
the home holds the rule; when the two diverge, the home is right and the entry is not.

## How an entry is written

review: none — the form `decision-entry` asks a new entry to take; numbers and status lines are checked by the `decisions` rule of `python3 scripts/check_canon.py`.

- **The number names one record.** A number is never reused, and never reassigned once its record
  holds it. A new entry takes the next free number.
- **`**Status:**`** — `live` (in force), `superseded by ADR-NNN` (replaced by that entry) or
  `refines ADR-NNN` (in force, narrowing or extending that entry). When a later entry replaces an
  earlier one, the earlier entry's status line becomes `superseded by` the later one; a refining entry
  says so on its own status line. An earlier entry's body stays as written.
- **`**Revisit when:**`** — the observation that would reopen the decision. A decision whose condition
  holds is taken up again as a new entry, not edited in place.
- **Context, decision, alternatives, consequence** — what forced the choice, what was chosen, what was
  rejected and why, what follows from it.
- **`Design record (maintainer-only):`** — where a decision has a design record in the source
  repository, its path, on a line of its own.

## When a change needs an entry

A change records an entry when it does any of these:

- adds a standing autonomy exception — the engine writing owner data, or deciding for the owner, in a
  way the list in `zettelkasten/_system/docs/autonomy.md → Standing exceptions` does not cover;
- adds a registry or a PARA root;
- changes a published interface — moves or renames a path, name or command something outside the
  clone holds;
- makes a major change to the batch manifest schema;
- adds a global-core file, loaded in every session on the machine;
- adds a kind of tick or a kind of role;
- changes the lock matrix;
- adds, merges or retires a `dev/` file;
- chooses between real alternatives that a later maintainer would otherwise weigh again, or removes
  from the canon the reasoning behind a rule — the reasoning and the rejected options are recorded
  here so nothing that was weighed is lost.

---

### ADR-001: Records are separate from knowledge

**Status:** live

**Revisit when:** records stop being read as operational lookups, or knowledge notes start being
generated from records without a significant insight.

**Context:** In v3, work meetings were stored as full knowledge notes in a work-meetings folder
under the areas. As the base grew (370+ notes), the noise of work meetings — status updates, small
tasks, logistics — began to clutter the knowledge graph.

**Decision:** Records become a separate layer of meeting records with a light format. Knowledge notes
are drawn from records only when there is a significant insight.

**Alternatives:**
- Keep everything in PARA → the noise in the knowledge graph grows linearly.
- Automatic clean-up → the context for search is lost.

**Consequence:** Two frontmatter formats. A record is simpler, a knowledge note richer.

### ADR-002: Hubs combine the evolving view and the structure

**Status:** live

**Revisit when:** hubs grow too long to read as one document, or readers consistently need only one
of the two parts.

**Context:** Two options were considered: (a) one file with both sections, (b) two files — an
evolving document and a chronological map.

**Decision:** One file. Context is not lost while reading. The chronological map explains *why* the
current understanding is what it is. The changelog shows the *evolution*.

**Alternatives:**
- Two files → context switching, harder to maintain.
- The evolving part only → history is lost.

### ADR-003: Full automation (no human in the loop)

**Status:** live

**Revisit when:** noise from over-capture costs more to sweep than the facts it keeps, or the volume
of sources falls to where review per item is cheap.

**Context:** Friction kills adoption. If each of roughly five transcripts a day needs manual review,
the system dies.

**Decision:** Full automation. Noise is accepted as the price of completeness. Noise is removed by
periodic sweep operations.

**Alternatives:**
- Manual review → friction → abandonment.
- Semi-automatic (review only edge cases) → detecting edge cases is itself unreliable.

**Consequence:** Inclusion bias in all eight principles. Better to over-capture.

### ADR-004: All decisions are made by the LLM

**Status:** live

**Revisit when:** a class of judgement turns out to have a single correct answer a pure function can
compute, or the model's judgements on a class prove less reliable than a rule.

**Context:** In v1–v2 there were deterministic rules (if more than two topics → split; if a project is
mentioned → tag). Rules are brittle and do not handle nuance.

**Decision:** The process (pipeline) is deterministic. Judgements (split, classify, link) are made by
the LLM. Opus-level models handle context-dependent decisions better than rules.

**Alternatives:**
- Rules-based → brittle, cannot handle nuance.
- Hybrid (rules with an LLM fallback) → complexity without benefit.
- Human judgement → see ADR-003.

### ADR-005: Inclusion-biased principles

**Status:** live

**Revisit when:** sweeps show that over-captured notes cost more attention than the missed facts
they would have cost.

**Context:** False negatives (a missed fact) are worse than false positives (an extra note). A missed
fact is a connection lost forever. An extra note is a minute during a sweep.

**Decision:** All eight principles lean towards inclusion: Capture First (principle 1), the 30%
cross-domain threshold (principle 4), the low threshold for people (principle 7).

**Alternatives:**
- Precision-biased → misses cross-domain insights.
- Balanced → in practice drifts towards precision (not capturing is easier).

### ADR-006: One system, not two

**Status:** live

**Revisit when:** keeping work and personal material in one base creates a privacy or sharing need
that audience tags and sensitivity flags cannot meet.

**Context:** An alternative was considered: one system for work and a separate one for personal life.
Simpler, with cleaner boundaries.

**Decision:** One system. Cross-domain insights (therapy → delegation → work) break at the boundary
between systems. The value of Minder Memory lies precisely in cross-domain connections.

**Alternatives:**
- Two systems → no cross-domain insights.
- Shared search over separate storage → complexity without the full benefit.

### ADR-007: PARA, records and hubs

**Status:** live

**Revisit when:** a retrieval pattern appears that none of the three layers serves.

**Context:** Each layer serves its own retrieval pattern:
- Records: "What did we discuss?" (operational lookup).
- Knowledge: "What did we decide or understand?" (conceptual retrieval).
- Hubs: "How did the understanding change?" (synthesis and evolution).

**Decision:** Three layers. PARA for knowledge, records for operational logs, hubs for synthesis.

**Alternatives:**
- PARA only → no clean separation of noise from signal.
- Flat notes only → no synthesis layer.
- Tags instead of layers → tagging does not change the retrieval experience.

### ADR-008: A published LLM Wiki model validates the design; Minder Memory extends it

**Status:** live

**Revisit when:** the published model gains a mechanism this design lacks, or this design drops one
of the extensions listed below.

**Context:** A published three-layer LLM Wiki model describes a raw feed → wiki articles → topic
pages. Conceptually it matches records → knowledge → hubs.

**Decision:** The architecture is validated. Minder Memory extends that model:
- the PARA structure (not a flat wiki);
- eight processing principles (an explicit inclusion bias);
- people tracking with profiles;
- cross-domain detection with a 30% threshold;
- a Values Profile for per-owner calibration;
- hubs with evolution tracking (a changelog).

That model describes *what*. Minder Memory describes *how*, and *by which principles*.

### ADR-009: A source link instead of `<details>`

**Status:** live

**Revisit when:** sources stop being kept in the base, so a link would no longer resolve.

**Context:** Early versions embedded the full transcript in the note inside a collapsible `<details>`
block. This bloated the files and duplicated the sources.

**Decision:** Records and knowledge notes carry a `## Source` section linking to the file in the
processed sources. Full-text search is a grep over the sources.

**Consequence:** Notes became more compact. One source of truth for each transcript.

### ADR-010: Adversarial source audit

**Status:** live

**Revisit when:** audits stop finding missed, distorted or hallucinated facts over a long run, or
their cost outweighs what they find.

**Context:** In automatic processing the LLM can miss facts, distort wording or add information that
is not in the source. Unchecked, these errors accumulate.

**Decision:** After all artefacts are created, the source is re-read independently. The LLM is given
*only* the source and the list of notes, and checks three categories: MISSED, DISTORTED,
HALLUCINATED. Problems found are fixed in the same pass.

**Alternatives:**
- No check → errors accumulate and undermine trust in the system.
- Check in a separate pass later → context is lost, and it costs more.

### ADR-011: Three-tier people resolution map

**Status:** superseded by ADR-031

**Revisit when:** ADR-031 is revisited.

**Context:** People are mentioned in transcripts in different ways: first name, surname, nickname,
job title, relationship. Plain string matching against PEOPLE.md misses most of them.

**Decision:** Three-tier resolution:
- **RESOLVED** — an unambiguous match in PEOPLE.md (name, alias). Binding: every file uses this ID.
- **NEW** — no match, but enough context to create a profile. A canonical ID is assigned.
- **AMBIGUOUS** — could match several people, or the identity is unclear. Deferred to Step 3.3 (the
  full context of the transcript).

The people resolution map is live and mutable: new people found during processing are added at once,
so that later files stay consistent.

**Consequence:** PEOPLE.md gains an `aliases` field for each person.

### ADR-012: No batch strategy — always sequential

**Status:** superseded by ADR-051

**Revisit when:** ADR-051 is revisited.

**Context:** Batch processing was considered: grouping transcripts by topic before processing (all
meetings about one API processed together).

**Decision:** Always sequential. Each transcript goes through the full pipeline on its own. The
results of the previous one (records created, hubs updated) are available to the next through a
context handoff.

**Alternatives:**
- Topic grouping → needs pre-classification; grouping errors cascade.
- Parallel → context is lost between related transcripts.

**Consequence:** The pipeline is simpler, more predictable, debuggable.

### ADR-013: Enhanced decision tracking

**Status:** live

**Revisit when:** decision notes stop carrying their alternatives and scope in practice, or the
freshness check stops finding stale decisions.

**Context:** Decisions are one of the most valuable note types, but in v4.0 they were recorded
without context: what was considered, who decided, whether the decision was final.

**Decision:** Extended capture: alternatives considered, who decided, scope (final or tentative),
`supersedes:` for revised decisions. Detection of implicit consensus for unstated decisions.

**Consequence:** A decision freshness check in sweep operations.

### ADR-014: CLARIFICATIONS — a non-blocking human in the loop

**Status:** refines ADR-003

**Revisit when:** the CLARIFICATIONS queue grows faster than the owner resolves it, or a class of
items is always resolved the same way.

**Context:** Full automation (ADR-003) means the LLM sometimes makes decisions with low confidence.
Stopping the pipeline is not an option (friction).

**Decision:** The LLM writes the uncertain points to the CLARIFICATIONS queue and continues with its
best hypothesis. The owner answers asynchronously; the LLM applies the corrections to the existing
notes.

**Alternatives:**
- A blocking human in the loop → friction → abandonment (ADR-003).
- Ignoring uncertainty → silent errors accumulate.
- Marking it in the notes → scattered, hard to review.

### ADR-015: `disable-model-invocation: false`

**Status:** live

**Revisit when:** a skill must not be invoked by the model on its own.

**Context:** In v4.0 the SKILL.md frontmatter carried `disable-model-invocation: true`, which blocked
invoking the skill through `/minder:mem:process`.

**Decision:** Set `disable-model-invocation: false` so the skill is invoked normally.

### ADR-016: An LLM noise gate

**Status:** live

**Revisit when:** the gate lets through a class of empty recordings, or drops recordings that held
signal.

**Context:** Not every transcript holds a signal worth processing: accidental recording starts,
silence, empty small talk. Filtering used to be by line count — a brittle heuristic.

**Decision:** The LLM judges the semantic content of the transcript. Inclusion-biased: in doubt,
process. Noise-gated files are NOT written to PROCESSED.md (ADR-022) — they stay "new" to be judged
again.

**Alternatives:**
- A line-count threshold → skips short but valuable recordings.
- Keyword matching → brittle, language-dependent.

### ADR-017: Leverage the knowledge already in the base

**Status:** live

**Revisit when:** the relevant notes no longer fit the context window, or loading them stops
preventing duplicates.

**Context:** While processing a new transcript the LLM did not see what the system already held on
the topic. The result: duplicates, contradictions, missed evolution.

**Decision:** The Load Context step loads the relevant existing knowledge notes and hubs. The LLM uses
them to:
- decide whether an insight is new or a repetition;
- track the evolution of thinking precisely;
- avoid duplication;
- enrich the connections.

**Alternatives:**
- Do not load → duplicates, no awareness of evolution.
- Load everything → context window overflow at 500+ notes.

### ADR-018: Document architecture clean-up — an ownership matrix

**Status:** live

**Revisit when:** one of the documents named below retires or splits — then the matrix is redrawn
around its new homes.

**Context:** Five documents held overlapping content with no clear ownership. Principles were in
CONCEPT.md and PROCESSING_PRINCIPLES.md. Formats were in CONCEPT.md and SYSTEM_CONFIG.md. The
pipeline was described differently in three files.

**Decision:** An ownership matrix:
- CONCEPT.md = documentation for people (philosophy, architecture, decisions). NOT loaded by a
  SKILL.md.
- SYSTEM_CONFIG.md = the runtime configuration (formats, routing, types). Loaded by a SKILL.md.
- PROCESSING_PRINCIPLES.md = the guide for LLM judgements. Loaded by a SKILL.md.
- SKILL.md = the executable pipeline. It refers to files by path and does not inline them.

**Rule:** One source of truth per concept. Duplicates are replaced by pointers.

### ADR-019: The `contains:` block is optional

**Status:** live

**Revisit when:** a reader or a check needs the per-note counts the block carried.

**Context:** The `contains:` block in a knowledge note's frontmatter (tasks: N, meetings: N, ideas: N,
reflections: N) was boilerplate in 80%+ of cases. A reflection note with reflections: 1 and every
other count 0 adds no information.

**Decision:** `contains:` is optional. It is included only when the note holds tasks, ideas or
meetings.

### ADR-020: POSTS.md as post-pipeline enrichment

**Status:** superseded by ADR-027

**Revisit when:** ADR-027 is revisited.

**Context:** A POSTS.md scan existed in SKILL.md but was missing from the pipeline in CONCEPT.md. An
undocumented step.

**Decision:** POSTS.md is post-pipeline enrichment in post-processing, not a core pipeline step. It
does not affect note creation — it is a secondary scan for content ideas.

### ADR-021: Hub threshold — three or more knowledge notes

**Status:** live

**Revisit when:** hubs appear that nobody reads, or topics with enough material stay without a hub.

**Context:** The hub creation threshold "3+ mentions" was vague. Three or more of what?

**Decision:** Three or more knowledge notes touching the topic. Records do not count — they are
operational logs, not crystallised knowledge. A topic discussed at ten stand-ups (ten records) that
produced no knowledge note does not create a hub.

### ADR-022: The noise gate does NOT write to PROCESSED.md

**Status:** refines ADR-016

**Revisit when:** re-judging the same noise-gated files on every run costs noticeably.

**Context:** SDD-v4.2 wrote skipped files to PROCESSED.md marked `skipped: noise`. That means
a file skipped by mistake is excluded forever.

**Decision:** Noise-gated files are NOT written to PROCESSED.md. They stay "new" and are judged again
on every run. The noise gate is deterministic enough for truly noisy files (low cost). If the owner
adds content to a folder that was empty before, it is picked up.

### ADR-023: SDD files are deleted after implementation

**Status:** superseded by ADR-041

**Revisit when:** ADR-041 is revisited.

**Context:** SDD files (v4.0, v4.2, v4.3) are implementation guides, not operational documents. After
implementation they carry no runtime value.

**Decision:** SDD files are deleted after a successful implementation. Decisions live in
CONCEPT.md, the pipeline in SKILL.md, the configuration in SYSTEM_CONFIG.md. An SDD is a
temporary planning artefact.

### ADR-024: Content potential fields (updated by ADR-027)

**Status:** live

**Revisit when:** the content pipeline stops reading these fields, or a field's values stop
separating notes worth drafting from the rest.

**Context:** The system creates notes well but does not help the owner publish content. Of 319 notes,
many hold insights with public potential, but there was no mechanism to surface them.

**Decision:** Three optional fields in a knowledge note's frontmatter:
- `content_potential: high|medium` — the level of publishing potential;
- `content_type: expert|reflection|story|insight|observation` — the dominant type of the note
  (single);
- `content_angle: string | [array]` — one or more angles or hooks for potential posts.

The pipeline assesses every knowledge stream at the fourteenth classification question (Q14). The
assessment is inclusion-biased: in doubt, `medium`. Filtering is the job of `/minder:mem:content`.

**Alternatives:**
- A separate content/candidate tag → less expressive (no high/medium gradation).
- A separate file type for content candidates → over-engineering, creates duplication.

### ADR-025: POSTS.md — an archive of published posts only (updated by ADR-027)

**Status:** refines ADR-027

**Revisit when:** ADR-027 is revisited.

~~**Earlier decision:** Split into POSTS.md and CONTENT_PIPELINE.md.~~

**Context:** CONTENT_PIPELINE.md duplicated information from note frontmatter. The two files (POSTS.md
and CONTENT_PIPELINE.md) drifted out of sync.

**Decision (ADR-027):** Remove CONTENT_PIPELINE.md. Candidates live in note frontmatter.
`/minder:mem:content` discovers them dynamically through grep. POSTS.md holds only published posts
and the content strategy.

### ADR-026: Ideas as living documents

**Status:** live

**Revisit when:** idea notes grow update sections faster than they are read, or matches below the
threshold keep producing duplicates.

**Context:** About 100 idea files, many duplicating one topic. Each mention of an idea created a new
file instead of enriching the existing one.

**Decision:** Idea notes are living documents. When an idea is found in a transcript:
1. Search for an existing idea (three signals: tags 40%, keywords 35%, subfolder 25%).
2. A match of 80% or more — append `## Update YYYY-MM-DD` to the existing note.
3. 50–79% — create a new note and log it in the CLARIFICATIONS queue.
4. Below 50% — create a new note as before.

The field `mentions: N` counts how many times the idea has surfaced.

**Difference from a hub:** a hub is a synthesis across a cross-domain TOPIC. An idea is a specific
CONCEPT with its own evolution.

### ADR-027: Content pipeline simplification

**Status:** live

**Revisit when:** the content pipeline needs a candidate state that note frontmatter cannot carry, or
the content map stops being regenerated after a batch.

The references "updated by ADR-027" in ADR-024 and ADR-025 mean this entry.

**Context:** Three artefacts (CONTENT_PIPELINE.md, POSTS.md with candidates, frontmatter) held the
same data, drifted out of sync and caused confusion.

**Decision:**
1. Frontmatter is the one source of truth for candidates (three fields: potential, type, angle).
2. `content_type` is a single value (the dominant type of the note); `content_angle` is a string or an
   array (one note can give rise to posts with different framings).
3. CONTENT_PIPELINE.md is deleted.
4. CONTENT_MAP.md is an auto-generated read-only view over the hubs (not a source of truth). Its
   canonical writer is `/minder:mem:maintain` (Step 7.8); it is regenerated after every batch. One
   compact line per note plus ripeness; the interface for the `content-synthesis` lens.
5. POSTS.md holds only the published archive and the content strategy.
6. `/minder:mem:process` does not update external registries — it only sets fields on notes.
7. A multi-angle note lands in each of its topics and hubs (the note links the hubs in its body);
   ripeness rises in every topic the note belongs to.

**Alternatives for `content_angle`:**
- Both fields (type and angle) as arrays → the problem of pairing type with angle.
- Paired objects `{type, angle}` → heavy YAML, complicates the pipeline.
- Chosen: a single type plus an angle array — the type describes the note, the angles describe the
  framing.

**Alternatives for the overview:**
- No overview → the bird's-eye view is lost; the owner does not see the landscape.
- A hand-kept registry → drift (the old problem).
- Chosen: an auto-generated read-only view — the best of both.

### ADR-028: What the roles subsystem lost when it was rebuilt

**Status:** live

**Revisit when:** a role is given the right to write or call outside the repository — the guarantees
below then matter, and each is decided again before that right is granted.

**Context:** The first roles subsystem asked a standing task to fit a fixed vocabulary — a closed set
of memory kinds, a closed set of action forms, a read path that could not POST and so acted on a board
it could not read. It was removed whole and rebuilt on a shape in which the engine constrains only
**where** a role writes and **what** it can reach. That decision is right, and it is recorded.

What was not recorded is something else: together with the vocabulary went five guarantees that were
enforced by **code**, and that in the new shape rest on the text of a prompt or on nothing. The gap is
not that they were removed — it is that they were removed silently, and the next person, reading
"simplification", would not learn what it cost.

**What applied before, and what it became:**

1. **An allowlist of external targets.** There was a registry of permitted targets; a role could not
   address anything outside it. Now there is no registry — a role receives a shell and a decrypted
   file of keys, so anything an ordinary network call can reach is reachable.
2. **An audit of every external call.** There was one line per call (a hash, a summary) plus a flag
   "the input holds external data" — a marker for defence against instruction injection. Now one line
   is written per **run**, not per call.
3. **A budget for outgoing writes.** There was a cumulative limit per period; the module itself called
   it a prerequisite, not a later addition. Now the only limit is execution time.
4. **A trigger gate computed outside the role's body.** The decision "nothing to do today" was made by
   the runner before the body ran, and recorded; the body could not declare it itself, because such a
   self-description cannot be checked. Now the body reports this about itself.
5. **Filtering of sensitive data at read time.** The query dropped other people's sensitive entities
   before they reached the context. Now this is a sentence in the preamble.

**Consequence:** Guarantees 1–3 and 5 concern external actions and privacy, and their absence matters
exactly at the moment a role gains the right to write outward. Guarantee 4 concerns the honesty of
the report, and in form it is already broken. Nothing needs restoring now: the new shape writes
mostly into the repository, where the post-run diff check holds the boundaries. The entry exists so
that a decision to extend roles outward is made with open eyes, not as "let's just turn on one more
tool".

**Alternative rejected:** restore the vocabulary. It was the reason for the removal — the task did
not fit the vocabulary, rather than the vocabulary not fitting the task.

### ADR-029: The product is called Minder Memory; the skill namespace is `minder:mem:*`

**Status:** live

**Revisit when:** another product of the ecosystem needs a namespace segment that collides with
`mem`, or a runtime stops accepting a colon in a skill name.

The body of this entry was committed with the rename map already applied to it (commit `c59cd0cb4`),
which turned the former name into the new one in the passages where the former name is the subject.
It reads here with the meaning restored.

**Context:** Minder is becoming an ecosystem of products (Minder Memory, Minder Harness, Minder
Listen …). The second memory needed a name of its own within it; ZTN was the name of the method the
product grew from (Zettelkasten), not the name of the product. The rename touched the engine, owner
data, the public skeleton, the installer, neighbouring repositories and users' harnesses — delivery
had to go through the ordinary `update` with a migration.

**Decision:**
- The product is **Minder Memory**, short form **Minder Mem**, slug `minder-memory`. The skill
  namespace is `/minder:mem:<name>` (two levels: the ecosystem as a full word, the product as a
  sanctioned short alias; it leaves `/minder:harness:*` and `/minder:listen:*` free). Skill
  directories are `minder-mem-<name>` (NTFS does not allow `:`), frontmatter
  `name: minder:mem:<name>`; commands move into the nested command directory minder/mem.
- The data folder keeps its name: it is the name of the method, not of the product, and the root
  of every path in users' clones.
- The former name stays **forever as a spoken alias** ("find it in ZTN", "ZTN"), together with the
  speech-to-text distortions of the new name — in the hot rule.
- Environment variables `MINDER_MEMORY_BASE` / `MINDER_MEMORY_ROLES_KEY` — with no fallback to the
  former names: two variables for one fact are a defect, not compatibility. The agent renames them in
  the scheduler's environment from the upgrade checklist (`docs/upgrade-1.0.0.md`, step 7.2 of
  `/minder:mem:update`).
- The manifest contract: `processor: minder:mem:<pipeline>`, one spelling; batches and buffers on
  disk are rewritten by the migration (append-only files keep their order and every line — only the
  name changes).
- Delivery: migration 031 (`structural`) rewires the harness home and rewrites `upstream` only after
  the new address has answered; migration 032 (`heal`) applies the rename map to the whole clone —
  the one rewrite of owner data the engine performs without asking (doctrine §3.6): deterministic,
  idempotent, reversible through git; it does not touch the sources. Renaming the dashboard is a chain
  in `integrations/obsidian/seed.sh`.
- The migration chain starts at 031; the executed migrations 002–030 are removed from the engine. A
  clone older than 0.69.0 updates to 0.69.0 first
  (`bash scripts/sync_engine.sh --self-heal --branch release/0.69.0` — a branch of the skeleton;
  self-heal first installs that release's update machinery), then to the current one; a direct jump
  through the sync script is refused.
- The naming style is one rule: `mem` only in the command namespace and what derives from it;
  everywhere else the full `memory`. Its home is the Minder Memory row of `dev/glossary.md`.
- Engine version 1.0.0.

**Alternatives:**
- `/memory:*`, `/mm:*`, `/mnd:mem:*` — rejected: the first two have no ecosystem prefix, the third
  abbreviates a name the product abbreviates nowhere else.
- Alias skills `/ztn:*` for one release — rejected by the owner: a clean cut; the spoken alias covers
  recall.
- Renaming the data folder to memory — rejected: a second rebrand with a different radius (vaults,
  MCP configurations, users' routines).
- Keeping a fallback to the former variable names and the old `processor` spelling valid "just in
  case" — rejected: a leftover read by two places is two names for one fact; the agent renames the
  variable in a user's environment, not a silent second code path.
- Asking the owner before renaming their files (a CLARIFICATION with an opt-in) — rejected: the
  product's name is a fact about the product, not about the owner; half the base under the old name
  is exactly the drift doctrine §3.6 guards against.

**Consequence:** One rename map (`scripts/migrations/_032_minder_memory_rebrand.py`) is the one home of
the tokens, the protected spans and the code-safe subset; `scripts/sync_engine.sh` reads the list of
engine paths from the manifest it is about to apply (a latent defect the rename exposed: a path that
existed only in the new manifest did not arrive with the same update); identifiers in the code of
neighbouring repositories (collector configuration keys, plugin module names, live hostnames) keep the
former names until a separate stage.

Design record (maintainer-only): `platform/minder-memory-rebrand/`

### ADR-030: A migration may repair owner data — a narrow class

**Status:** live

**Revisit when:** a repair is needed that fails one of the five conditions, or a needs-review verdict
turns out, on review, to have been a decidable case.

**Context:** The tick's closing script (`scripts/scheduler/finalize-tick.sh`) folded the tick's commits
with `git reset --soft origin/main` after a fetch. If the tip moved during the tick, the index holding
the old tree was committed on top of the new one and rolled back everything that had arrived between
start and finish; the push was an ordinary fast-forward, so git had no reason to refuse it. Six
deliveries between 4 and 11 September each erased a day of intake, and because the state files
describing the work were rolled back in the same commit, no content scan could see it: what goes
missing is an event, not a file. On users' clones the routines keep running, so their bases are
being damaged right now.

At the same time the rule in `scripts/migrations/README.md` forbade migrations to touch owner data,
and the only precedent the other way was ADR-029 (the product rename, migration 032).

**Decision:** A migration may write to owner data when **all five** conditions hold: (1) the state it
repairs was caused by a defect of the engine itself; (2) the content comes from the history of the
same clone — nothing is invented; (3) the operation is deterministic and idempotent; (4) whatever a
rule cannot decide is not guessed but handed to the update agent or the owner; (5) git undoes it in
one step — so it never writes to a file holding the owner's uncommitted work. The repair is automatic,
by the owner's direct decision: waiting for a user to read a clarification means leaving their base
broken.

What permits a write is **not a sign but a proof**: the `[scheduled]` provenance, plus a tree that
equals its ancestor everywhere the commit wrote nothing, plus the run's own work on top (which an
intended revert never has), plus **someone else's work inside the rolled-back interval**. The fourth
condition was added after a review finding and separates the defect from a scheduled run that rolls
back its own previous result on purpose: such a run satisfies the first three, because it appends its
own line to the log along the way. Over the whole history (2765 commits, 47 matches of the sign) this
names exactly the six incidents and rejects both intended reverts with zero divergence, the rebrand
waves, the clean-ups and the recovery commit of 8 September itself.

The proof is honestly not all-powerful: two racing ticks **with the same tag** cannot be told apart in
history from an intended self-revert. Such a commit is neither written nor discarded — it gets the
verdict `needs_review` and is put to the owner, because silence here is exactly the path by which a
real loss reports itself as a clean base. Provenance taken from a commit's subject is not identity; for
future commits this is cured by recording a run id in the commit itself (a follow-up in the design
record), for past ones it is not.

**Alternatives:**
- Detection plus a clarification only — rejected by the owner: a user lacks the context that an agent
  standing in their base with the canon loaded has; the base stays broken until someone sorts it out
  by hand.
- Guessing by the nearest rule — rejected: a guess writes into the owner's notes, and its error is
  invisible, because a returned note looks like one that was never lost.
- A one-off script for the maintainer's own base and a separate migration for users — rejected: two
  implementations diverge, and the one that diverges is the one nobody runs.
- Keeping the ban in the README and bypassing it silently — rejected: a rule silently broken by the
  engine that wrote it is worse than no rule.

**Consequence:** `scripts/recover_reverted_ticks.py` is the one home of detection, proof and repair;
three callers use it: the recovery of the maintainer's own base, migration 035 and `/minder:mem:lint`
A.15 (the CLARIFICATION type `scheduler-tick-reverted-content` is registered in
`zettelkasten/_system/docs/SYSTEM_CONFIG.md`). The migrations README carries the five conditions and
names 032 and 035 as qualifying. The negative fixtures are real commits, not invented ones. The
opt-out is `MINDER_MEMORY_NO_AUTO_RECOVER=1`.

Design record (maintainer-only): `platform/scheduler-delivery-recovery/`

### ADR-031: People are born only from candidates

**Status:** live

**Revisit when:** the owner's answers show the automatic rule wrong more than once in twenty, or a
measured context signature separates namesakes at useful coverage.

**Context:** The three-tier resolution map (ADR-011) let process assign a canonical ID to a new person
while processing, and lint, resolve and maintain added registry rows by ways of their own. Several
places gave birth to people, the registry had a `Tier` field with arbitrary thresholds, the `Mentions`
count was written by hand, and every bare first name became a question of its own. Measured on the
owner's own decisions, the rule "the only person with this name" is right in fewer than half of the
cases, and the best context rule in three out of five. Different people with one first name were merged,
one person was asked about many times, and a decision could not be undone exactly.

**Decision:**
- **P1. Two recognitions of different strength.** An exact one (first name with surname, or a learned
  alias → exactly one person of the registry) links at once. Recognition by context gives a proposal
  with its evidence; it becomes a link by the owner's policy `attach_context` (`journal` in the
  template). Whatever is not recognised exactly is a candidate, with a `<!--cand:ID-->` marker in the
  text and its number in `people_pending:`.
- **P2. Lint links candidates; the owner separates them.** Process gives no numbers shared between
  records: its parallel subagents do not see the whole picture, and a shared number would need a lock on
  the buffer. A link does not change the text and is taken back by `unlink`.
- **P3. A precedent is tied to a person, not to a context:** a learned alias (the owner attached a
  spelling that has a surname) and a refusal keyed by the full name.
- **P4. In the history conversion only the core writes owner data, under lint's lock.** Migration `038`
  touches no data: it checks whether the conversion is finished and asks the agent to run it.
- **P5. The `Tier` column goes.** Its consumers only raised items or displayed the value; the thresholds
  were arbitrary.
- **P6. A profile is always created together with the registry row.**
- **P7. `forget` deletes the profile:** an archived profile beside a living row is a defect.
- **P8. Link markup and markers in the body of a record are a live surface; the prose does not change.**
- **P9. Write-ahead.** An operation computes its edits, checks that they apply, appends the decision to
  `people-resolutions.jsonl`, and only then applies the edits; an interrupted application is completed by
  lint (`apply-pending`).

The one way of birth is `people_core.py create` from a candidate (the `## Owner` row aside). Lint creates
a person on its own only by rules R1–R8 with `SURNAME_DISTANCE_MAX = 3` (on the measurement, 39 right
creations to 1 wrong, 97.4 %); everything else is one `person-cluster` question to the owner per probable
person. Going around this way is not technically forbidden, but it is found by the
`registry-row-without-provenance` check in process's final gate, in the nightly lint and at the end of
resolve.

**Alternatives:**
- A context signature as a precedent (the owner's decision about one mention applied to mentions with the
  same context) — rejected: on the measurement no deterministic signature avoided merging different people
  with one first name at useful coverage.
- A provisional person (process creates at once; lint or the owner confirms or removes) — rejected: the
  row and the profile would exist before the decision and be read by their consumers, and a removal would
  mean rolling back links already spread instead of deciding about a candidate.
- Tiers (a `Tier` field with thresholds by number of mentions) — rejected: the thresholds were never
  measured, and the behaviour that hung on them came down to raising items; the number of mentions stays
  as the `Mentions` column that `recount` computes.
- A numeric threshold for linking by context — rejected: on a sample of a few dozen of the owner's
  decisions any threshold is arbitrary; the automation is turned on by the owner's policy, after the
  journal.

**Consequence:** `people_lib.py` and `people_core.py` are the one home of writing about people;
`people_backfill.py` brings the history to this shape (migration `038`, `/minder:mem:lint
--people-backfill`, A.16). The owner's skill `/minder:mem:person:add` appears. The CLARIFICATION types
`person-cluster`, `person-consistency` and `people-backfill-pending` replace `people-bare-name`,
`person-identity` and `tier-promote-suggested`. The policy is the `people:` section of
`insights-config.yaml`; the rule is `zettelkasten/_system/docs/people.md → Policy`.

Design record (maintainer-only): `platform/people-lifecycle/`

### ADR-032: A mandatory step is proven by its trace, not by words

**Status:** live

**Revisit when:** a night is found where a check was recorded as done and its trace was not of that
night, or the portions of a check stay behind for a month.

**Context:** The steps of the routines lived only as text in the skills. Four full nightly runs on copies
of one base showed that on the same data one model did 39–41 checks of lint and another 25–36, and both
wrote a similar report. The skill allowed it: "postponed" needed no reason, and nobody compared what was
done with what was owed. Some steps could not be done at their size (every open thread, every decision of
a month, for each batch) and so were always skipped.

**Decision:**
- **S1. One registry of steps** — `scripts/scheduler/run-steps.json`; a test compares it with the skills'
  headings in both directions.
- **S2. What is owed is frozen before the work** (`run_steps.py begin`, `owe`); what is done is read from
  the trace: a file, a log line, a program's answer. There is no "mark as done" command.
- **S3. Only the skill's own gate may send the work back**, under its lock and once. The closing step
  does not: it records the outcome in the telemetry, the commit (`Tick-Incomplete`) and the final status.
  Delivery does not depend on the check.
- **S4. A program does what is mechanical** (`lint_scans.py`, `thread_signals.py`); judgement stays with
  the model as a finite list of questions, each with an answer.
- **S5. The list can be done:** a portion per run, answers remembered by the hash of their subject
  (`lint-judgements.jsonl`, `maintain-judgements.jsonl`), a likeness threshold for pairs.
- **S6. A class of findings is one standing question** (`standing_items.py`), brought up to date in place
  and leaving the queue by itself.

What it gives up: a subject put off with `suppress-until` comes back from no program before its date;
until then a finding that repeated was raised again.

**Alternatives:**
- Return to the previous model — rejected: it costs more, and it missed duplicates too.
- Strengthen the text of the skill — rejected: the text already demanded every check.
- Stop the delivery on a skipped step — rejected: losing a night's work costs more than a missed check.
- Send back from the closing step — rejected: the skill's lock is already released, and prompts pasted
  into a scheduler earlier do not know the new code.

**Consequence:** A new mandatory step of a skill is a row of the registry and a function in
`step_checks*.py`. A run that never started is not visible to this mechanism; A.12, A.13 and
`pipeline_health.py` look for it. The rule is
`zettelkasten/_system/docs/ENGINE_DOCTRINE.md → 3.10 A contract has one home, and silence has a detector`.

Design record (maintainer-only): `platform/canon-rework/lint/`

### ADR-033: A tick stages only owner data inside the base

**Status:** refines ADR-054

**Revisit when:** a tick has to write something outside the base.

**Context:** The tick's staging step classified paths by a hand-kept list of prefixes. Every new
top-level directory had to be remembered there, or a tick could stage it.

**Decision:** A tick writes only owner data, and owner data lives only in the base. A path is
stageable when it is under the base directory, the ownership check calls it the owner's (by the
manifest's precedence rule), and its basename is not template-shaped; everything else is engine and
is never staged by a tick. The base's name is resolved, never assumed. The classifier is
`scripts/scheduler/_classify_paths.py`.

**Alternatives:**
- Keep the prefix list and add each new top-level directory to it — every future directory has to be
  remembered, and a forgotten one is staged.

Design record (maintainer-only): `platform/canon-rework/pr1/PRE-FLIGHT.md`

### ADR-034: One verification registry; green, red or could not run

**Status:** live

**Revisit when:** a check needs an outcome the three cannot express, or the full run grows so long
that closure evidence stops being run by default.

**Context:** The gates were separate scripts named in hand-kept lists — in the release, in CI, in
documents. A gate's exit 1 meant both "a violation" and "could not look" (for example, shallow
history), and some checks existed only in CI.

**Decision:** One data registry of invariants and prints, `scripts/lib/invariants.py`, read by
`scripts/verify.py`, the release, the composition check and CI. Each row has a scope — the authoring
tree, a released tree, or both — a test that plants its defect, and a release phase. Every gate
answers on one protocol: green (exit 0), red (exit 1), could not run with the reason (exit 2).
`python3 scripts/verify.py` exits 1 if any applicable row is red, otherwise 2 if any could not run,
otherwise 0: not being able to look is never success. Prints never change the exit code. No check
exists only in CI.

**Alternatives:**
- A script that calls each gate from a hand-kept list — the list drifts from what exists.
- pytest as the runner — it cannot express scope, pending rows or prints, and it mixes the engine's
  own tests with gates over the tree.

Design record (maintainer-only): `platform/canon-rework/pr1/PRE-FLIGHT.md`

### ADR-035: The close-circle audience tag keeps its name; its word is banned as a synonym for users

**Status:** live

**Revisit when:** the AUDIENCES registry changes its canonical values, or a new kind of site needs to
hold the tag value.

**Context:** One word served two purposes: a synonym for the people who run the engine, and a
canonical value of the AUDIENCES registry that owner data stores in every note's `audience_tags`.

**Decision:** "User" is the term for a person who runs their own clone; the other word is banned as
its synonym. The audience-tag value keeps its name: renaming it is an owner-data migration with no
benefit to users. The exemption is structural, never syntactic: the value may appear only where a
parser reads it as the value — an `audience_tags` field, the AUDIENCES registry, the canonical set in
code, a parser test's fixture. Prose, comments and docstrings stay banned, backticks included. The
terms are defined in `dev/glossary.md`; `scripts/check_canon.py` enforces them.

**Alternatives:**
- Rename the tag value — an owner-data migration for a word, with no benefit to users.
- Exempt the word wherever it is in backticks — prose that means people passes the check.

Design record (maintainer-only): `platform/canon-rework/pr1/PRE-FLIGHT.md`

### ADR-036: The spec sections of a live registry have one writer

**Status:** live

**Revisit when:** a spec change must reach users whose live files the writer refuses, or ADR-030's
conditions change.

**Context:** A spec-bearing registry (AUDIENCES, DOMAINS) is an owner file that carries engine
specification sections. The update never writes it, so its spec sections lag the engine's. A heal
migration was considered and fails ADR-030's first two conditions: a lagging spec is the documented
seed contract, not damage, and the bytes would come from a fetched upstream, not from the clone's own
history.

**Decision:** The spec sections a template declares are written only by `scripts/lib/spec_sections.py`;
every owner section keeps its existing writer. This is a statement of who writes which part of a file,
not an ADR-030 exception: no migration invokes the writer. It replaces exactly the declared spec
sections with the template's text, in the live file's own newline convention; refuses a file that
mixes newline conventions; asserts that the frontmatter and every owner section are byte-identical
afterwards; and rewrites only when the live spec text is a version the engine wrote — otherwise it
refuses and writes nothing, naming the section and the remedy. The post-update check's
`registry-spec` probe reports a lagging file as a warning with the command that reconciles it.

**Alternatives:**
- A heal migration — fails ADR-030's conditions.
- A hand backport into each live file — the engine has no hand in a user's clone.

Design record (maintainer-only): `platform/canon-rework/pr1/PRE-FLIGHT.md`

### ADR-037: The spec history ships with the engine

**Status:** refines ADR-036

**Revisit when:** a spec section must be accepted that the engine never shipped.

**Context:** The writer has to tell text the engine wrote from text the owner edited. In a user's
clone the template path does not exist and updates skip the live path, so the clone's history holds
the seed and the owner's own commits, not the versions the engine shipped.

**Decision:** The engine ships `zettelkasten/_system/registries/spec-sections-history.json` — a hash
of every version of every spec section it ever shipped, per template and section. It is generated in
the source repository by `python3 scripts/lib/spec_sections.py --write-history`, only ever grows, and
a `verify` invariant keeps it complete. In a released clone a live section is accepted when it equals
the current template's or its hash is listed; no git blob is provenance; a missing or unreadable file
makes the writer unable to run, never permissive.

**Alternatives:**
- The clone's own git history — it does not hold the shipped versions, and an owner's commit cannot be
  told from the engine's.

Design record (maintainer-only): `platform/canon-rework/pr1/PRE-FLIGHT.md`

### ADR-038: `AGENTS.md` is the entry; `.claude/CLAUDE.md` is generated from it

**Status:** superseded by ADR-059

**Revisit when:** ADR-059 is revisited.

**Context:** Claude Code reads `.claude/CLAUDE.md`; Codex reads `AGENTS.md`. Two entry files kept by
hand drift apart.

**Decision:** `AGENTS.md` is the one source. `.claude/CLAUDE.md` is generated by
`scripts/render_entry.py` — a block-level comment naming the source and the generator, then the
`AGENTS.md` body byte for byte, with LF line endings — and stays tracked. `python3 scripts/render_entry.py --check`
is an invariant; an edit to `AGENTS.md` is followed by
`python3 scripts/render_entry.py --write`.

**Alternatives:**
- Retire the tracked copy and let Claude read `AGENTS.md` — a CLAUDE-family file above the clone
  blocks that, and a device that only pulls would carry no repository canon from its pull until its
  next install: only an installer can write a per-device copy, and the pull arrives first.
- A tracked `.claude/CLAUDE.md` that imports `AGENTS.md` — sessions in a subfolder lose the entry
  without the external-include approval.
- A machine-wide setting to read both — changes the user's harness in every folder on the machine.

Design record (maintainer-only): `platform/canon-rework/pr2/PRE-FLIGHT.md`

### ADR-039: The doctrine is read on demand, not imported

**Status:** live

**Revisit when:** a behavioural-suite scenario does worse with the pointer than with the import, and
no Step-1 read in its skill or frame restores it.

**Context:** The doctrine was imported into every repository session through the Claude entry — 35,785
bytes as imported (`wc -c`), an estimated nine thousand tokens at about four bytes a token, not a
tokenizer count, in every session, tick and role — while the import never reached Codex, sessions in a
subfolder without the external-include approval, or role subagents.

**Decision:** No import anywhere. A conditional pointer — before work that writes owner data, runs or
changes a pipeline skill, or decides for the owner in an unattended run, read
`zettelkasten/_system/docs/ENGINE_DOCTRINE.md` — sits in the entry and in
`zettelkasten/_system/roles/_run-frame.md`. The pipeline skills keep their Step-1 read. The change is
measured as one variable in the behavioural suite (import against pointer); a scenario that does worse
with the pointer gets a named Step-1 doctrine read in the skill or frame it runs.

**Alternatives:**
- Keep the import — its cost lands in every session, and its reach is uneven across runtimes and
  folders.
- A short digest of the doctrine in the entry — a second copy of the doctrine's rules.

Design record (maintainer-only): `platform/canon-rework/pr2/PRE-FLIGHT.md`

### ADR-040: The author canon lives in `dev/`

**Status:** live

**Revisit when:** a `dev/` file's question stops being one question, or a reader repeatedly cannot
find a rule by the question it answers.

**Context:** The rules for changing the engine were spread over a conventions document written in
Russian, an engine map, an architecture document, a harness-setup document, a decision log inside
the base, and two hand-kept entry files. The same fact lived in several of them and drifted.

**Decision:** One author canon, in English, at `dev/` in the repository root, shipped read-only to
users. Each file answers one question and opens with what it owns and where the neighbouring questions
live; `dev/README.md` routes to them. The entry holds only the facts a session needs before it opens
any file, each ending with a pointer into `dev/`. The conventions document, the engine map, the
architecture document and the harness-setup document retire through `retired:`; their content moves
to the `dev/` file that owns it or to this log; the decision log moves here.

Design record (maintainer-only): `platform/canon-rework/pr2/PRE-FLIGHT.md`

### ADR-041: Design records stay in the source repository and never ship

**Status:** live

**Revisit when:** a design record holds something users need to read — that part then belongs in the
canon.

**Context:** ADR-023 deleted design documents after implementation and kept decisions in one engine
document. Later changes needed the design, the pre-flight and the implementation notes behind a shape
long after it shipped, and a reader of the engine could not tell why a part looks as it does.

**Decision:** Design records stay in the platform/ directory of the source repository, indexed
by its README. The manifest classes that directory `exclude:`, so no release ships it. A design record says how the
thinking changed, names the people involved and carries dates; superseded thinking is marked in place
or archived, never deleted. The reasoning a later maintainer needs is recorded in this log, and an
entry names its design record on a maintainer-only line.

**Alternatives:**
- Delete design documents after implementation (ADR-023) — the reason behind a shape that looks
  arbitrary is lost.
- Ship them — every user's clone would carry names, dates and superseded thinking.

Design record (maintainer-only): `platform/README.md`

### ADR-042: Rules and commands are rendered; skills are not

**Status:** live

**Revisit when:** a skill has to resolve a path outside the repository, or a rule or command no longer
names the data root.

**Context:** The harness home needs the engine's rules, commands and skills from any working
directory, on every machine, including cloud routines.

**Decision:** Rules and commands keep machine-portable absolute paths, because they name the data
root (`{{MINDER_MEMORY_BASE}}`), which the user-level layer must resolve from any working directory;
the installer renders them into a gitignored, machine-local output directory and links to it. Skills
use repository-relative paths, because the same source must be discovered by cloud routines through
the committed `.claude/skills/` links at the repository root, and every pipeline skill runs inside the
repository, where relative paths always resolve; they need no render step, and user-level links land
directly on the source.

### ADR-043: The harness home links into the clone

**Status:** live

**Revisit when:** a runtime the engine installs into cannot follow a link, or a user's machine cannot
create one.

**Context:** What the harness home loads could live as files under the home itself.

**Decision:** The engine's files stay in the repository; the installer links them into the harness
home and renders what must be machine-specific. This keeps three properties: version control, a
stable local path, and machine-portable paths.

**Alternatives:**
- Files under the harness home — a path outside the repository cannot be tracked in git, a fresh
  machine or a scheduler container does not have it, and another person cloning the project would not
  get it.

### ADR-044: Git is the single source of truth

**Status:** live

**Revisit when:** more writers touch one clone than git's merge and lock behaviour can absorb, so that
push races or conflicts lose work despite the lock matrix and the sync step.

**Context:** The knowledge base, its processing and its readers need one place where the data lives.

**Decision:** The whole base lives as Markdown files in a git repository. There is no separate
database that mirrors or duplicates it. Git provides versioning, collaboration and auditability;
everything else is a lens over these files. Capture produces raw transcripts and does no processing;
storage holds all data and does no computation; processing enriches the data and writes it back to
storage, storing nothing on its own.

**Consequence:** Git is also the sync and trigger mechanism — an unconventional message bus. Merge
conflicts, push races and git lock files are real risks whenever more than one writer touches the same
repository: the scheduled ticks each commit and push, and the owner commits from more than one device.
`/minder:mem:sync-data` and the cross-skill lock matrix narrow the window; they do not close it.

### ADR-045: Knowledge stays in git; no second database

**Status:** refines ADR-044

**Revisit when:** a need arises that the files and a reader over them cannot meet, such as retrieval
over a base too large to read directly.

**Context:** Several systems that store knowledge in a database were considered as the store or as a
layer over it: a cognitive backend holding the knowledge in its own relational, graph, vector, cache
and object stores; a Postgres-native knowledge system that ingests pages into a vector database, with
search, entity extraction and timeline tracking; a Python assistant with a web interface that ingests
files into its own storage.

**Decision:** Git and Markdown are the knowledge store. Every alternative shares one property, and it
is what the design rejects: it keeps the knowledge in its own database, which makes it a second source
of truth beside git — every change in the files has to be ingested again and kept in sync, and the
alternative replaces the git model rather than adding to it. A downstream consumer may keep whatever
store serves its own purpose, fed by the batch manifest (ADR-047); the base never depends on it and
never reads back from it. What such systems did well is adopted as Markdown structures in the base:
entity extraction in the processing skill; tasks and events in system files and the batch log; an
identity and state file; the compiled-truth-plus-timeline model; an open-threads file; tiered entity
enrichment.

**Alternatives:**
- A backend with its own databases — data duplication, ingestion on every change, the operational
  weight of several databases, and a second processing pipeline beside the one the skills run.
- A database-native knowledge system — a second source of truth; using it means replacing the git
  model, not extending it.
- An assistant that ingests into its own storage — the same duplication, a further stack to operate,
  and heavier resource needs than reading Markdown directly.

### ADR-046: Enrichment runs as skills on a paid model

**Status:** refines ADR-004

**Revisit when:** the cost of the scheduled runs becomes a reason owners stop running them, or a
cheaper model holds the processing principles as well.

**Context:** Enriching the base needs judgement: classification, atomisation, linking.

**Decision:** Enrichment is the processing skill, run by a capable model under the eight processing
principles, rather than a separate signal detector or custom agents.

**Alternatives:**
- A signal detector from a database-native knowledge system — tied to that system's store
  (ADR-045).
- Custom agents — a second pipeline beside the skills.

**Consequence:** Every owner pays for the model. The processing, lint, lens and roles skills all run
on a paid model on every scheduled tick; frequent recordings times several daily ticks is a
non-trivial spend. Each owner pays for their own instance, and the cadence of the ticks is the lever
when it gets expensive.

### ADR-047: Consumers read the batch manifest

**Status:** live

**Revisit when:** a consumer needs something an append-only manifest per batch cannot carry.

**Context:** Systems outside the base want to know what each run changed.

**Decision:** Every pipeline skill that changes persistent state emits a batch manifest (JSON beside
the Markdown summary) — one append-only contract, independent of any consumer. Its schema lives in
`zettelkasten/_system/docs/manifest-schema/`.

**Alternatives:**
- Direct access to the files or a database — every consumer couples to the base's internal shape.
- A custom API per consumer — one contract per consumer to keep.

### ADR-048: Markdown first

**Status:** live

**Revisit when:** a format is read only by code, never by a person or a model.

**Context:** The engine's formats are read by skills, diffed in git and reviewed by people.

**Decision:** Every format is Markdown with YAML frontmatter. JSON is used only where the contract is
machine-readable by purpose (the batch manifest). Markdown suits skills that run on a model, git diffs
and review by people.

### ADR-049: A new instance starts from a minimal skeleton

**Status:** live

**Revisit when:** new owners do not feel the system work in their first week.

**Context:** A fresh clone has no notes.

**Decision:** The constitution starter pack (`zettelkasten/5_meta/starter-pack/`) and the system files
`/minder:mem:bootstrap` seeds are the answer: a minimal skeleton that grows organically. Whether that
is enough for a new owner to feel the system work in the first week is unproven.

### ADR-050: A runtime gets an installed adapter only when users run it

**Status:** live

**Revisit when:** a user runs the engine on a runtime that has only a documented adapter.

**Context:** The engine's global core and its entry have to reach every runtime a user works in, and
each runtime loads instructions from its own files.

**Decision:** The installer's global table (`HOT_FILES` in `integrations/claude-code/install.sh`)
drives what is installed. A runtime that users run gets an installed adapter; any other runtime gets a
documented adapter in `docs/runtimes.md` and no installer step. Every harness entry the installer
writes is declared in `scripts/lib/ownership.py` and reached through `scripts/lib/harness_entries.py`.

**Alternatives:**
- Inline the global core into each runtime's instruction file — the core, the repository entry and a
  host's other blocks together exceed a runtime's instruction-size limit.
- Install adapters for every runtime now — writes into the homes of runtimes nobody runs.

Design record (maintainer-only): `platform/canon-rework/DESIGN.md`

### ADR-051: Transcripts are processed in chronological batches, up to three at once

**Status:** live

**Revisit when:** related transcripts in different batches lose a connection that one batch would
have kept, or a backlog no longer fits a tick's time limit.

**Context:** Processing every transcript one after another (ADR-012) strained one context with the
whole backlog and stretched a tick's wall-clock time.

**Decision:** The orchestrator partitions the chronologically sorted transcripts into batches — order
is never changed, within or across batches — closed by an input-size threshold or a transcript cap,
and dispatches one full-pipeline subagent per batch, at most three at once. Inside a batch the
transcripts are processed in order, sharing context. The steps that need every result — constitution
alignment, people profiles, system updates, source integrity — stay in the orchestrator and run after
all batches. Each transcript gets dedicated attention without saturating the orchestrator, and
transcripts in the same batch see each other in full, not as summaries.

**Alternatives:**
- Topic grouping (rejected in ADR-012) — needs pre-classification, and grouping errors cascade.
- One transcript at a time — the wall-clock time of a large backlog runs into a tick's time limit.

### ADR-052: Proof scales with the change; the full run belongs to the hand-off

**Status:** refines ADR-034

**Revisit when:** a defect that `--fast` and the touched tests would have caught first shows up at a
hand-off's full run, or the full run becomes short enough to run on every edit.

**Context:** ADR-034 made `python3 scripts/verify.py` the one command that proves a change, and it
named this decision's trigger: closure evidence that stops being run by default. Its `pytest` row grew
to most of an hour. The canon called `--fast` "not closure evidence" and said nothing about how much
proof a change of a given size needs or when the full run belongs, so a session that added one
read-only skill spent about fifty of its fifty-nine minutes on two full runs — the second relaunched
after its own time limit had killed the first — and never finished either. A canon edit, in turn,
broke the maintainer suite's tests while `--fast` stayed green, because `--fast` skipped them and no
"tests of the files you touched" rule leads from an entry file to them.

**Decision:** Proof is gathered in proportion and at the moment it is needed. While working,
`verify --fast` — which keeps the maintainer suite's tests, minutes long, and skips only the engine's
full pytest and the regen smoke — plus the tests the change adds and the test files of what it
touches. The full run is the closure evidence of a hand-off — presenting the change for review, a
commit, a push or a pull request — and runs once there. A full run the session's own time limit cut is
reported "not run" with what ran instead, never relaunched to wait it out: it cannot finish inside
that session. The `--fast` banner points at the rule's home, `dev/verification.md → Running the tests`.

**Alternatives:**
- Keep the full run as the only proof of every change — rejected: sessions spend most of their time
  waiting on runs they cannot finish, and a run that never finishes proves nothing.
- Leave the full run to CI alone — rejected: a contributor's fork has no CI, and the maintainer reviews
  an uncommitted diff before any push, so CI would come after the review it should inform.
- Make `--fast` the closure evidence and drop the full run — rejected: the engine's own pytest is the
  only row that exercises every pipeline script, and a release still requires it (`dev/release.md`).

**Consequence:** The maintainer's review of an uncommitted diff is a hand-off, so the full run comes
before it, not after. A change that ends in a session without a full run says so in its description.
The maintainer suite's tests run on every edit loop in the source repository and are not applicable in
a tree without the maintainer layer.

Design record (maintainer-only): `platform/canon-rework/pr2/measurement/DIAGNOSIS-S11-S13.md`

### ADR-053: Skill namespace `ztn:*`

**Status:** superseded by ADR-029

**Revisit when:** ADR-029 is revisited.

Recorded as the second ADR-027 before the log moved to `dev/decisions.md`; renumbered so that a
number names one record.

**Context:** The skills were named inconsistently: `/process-notes`, `/ztn-recap`, `/ztn-search`.
There was no single namespace for autocomplete and grouping.

**Decision:** All skills move to the `ztn:*` namespace:
- `/ztn:process` — transcript processing (formerly `/process-notes`);
- `/ztn:recap` — session recap;
- `/ztn:search` — search over the base;
- `/ztn:content` — review of the content pipeline (new).

Every command and skill (`ztn:recap`, `ztn:search`, `ztn:process`, `ztn:content`, `ztn:lint`,
`ztn:maintain`, `ztn:bootstrap`, `ztn:capture-candidate`, `ztn:check-decision`,
`ztn:regen-constitution`) is available globally from any working directory —
`integrations/claude-code/install.sh` links them into the harness home's commands and skills.

### ADR-054: Manifest precedence — the most specific entry wins

**Status:** live

**Revisit when:** two sections must legitimately claim the same path at equal specificity, or a
pattern beyond a one-segment `*` is needed.

**Context:** The manifest classes paths under `engine:`, `template:` and `exclude:`, and entries
nest: published templates and READMEs sit under directories classed `exclude:`. The file reader let
exclusion always win, so two gates did not scan files the release ships, and each classifier carried
its own approximation of the rule.

**Decision:** One rule, one function. `classify` in `scripts/lib/manifest.py` takes every entry that
covers a path; the most specific wins — an exact file entry over a directory, then more path
segments, then more literal (non-`*`) segments. Two entries of different sections at equal
specificity are a manifest defect, raised naming the path and each entry. `retired:` classifies
nothing. Every classifier uses it: the scan of shipped files, the release copy, the ownership check
(with the owner-data prefixes as an `owner` class), retirement coverage and the tick classifier.
`exclude:` may name absent paths: it declares what never ships when present.

**Alternatives:**
- Forbid nesting and move the nested entries out — moves published paths with no benefit to users.
- Exclusion always wins — hides shipped files from the gates.

**Consequence:** The gates scan exactly what ships; an accidental nesting becomes a red tie instead
of a silent gap.

Design record (maintainer-only): `platform/canon-rework/pr1/PRE-FLIGHT.md`

### ADR-055: The installer converges instead of rolling back

**Status:** refines ADR-043

**Revisit when:** a run that stopped half-way leaves a machine that the same command cannot finish, or
two clones of one user need to be wired into one home at once.

**Context:** The installer writes into a home it shares with the user, with other tools and with other
clones of the engine. It could stop between two steps, remove a link before the new one stood, take the
machine from another clone without asking, and uninstall could not tell what it had put there from what
it had found. A system that refuses links could not be wired at all.

**Decision:**
- *Convergence.* Everything that can refuse does so before the first write. Each file, link or folder is
  prepared beside its place and put there in one step; nothing old goes before the new is ready. A run
  that stops reports failure, and the same command finishes it.
- *The record.* `.wiring.json` in the wiring folder is written first as `applying` and last as `ok`. It
  names the clone, the mode, each entry with the digest of what was written, and every file of the user's
  that was moved aside. Uninstall acts on the record; without one it removes only what it can prove is
  the engine's.
- *Ownership moves on request.* An installer that finds another live clone in charge changes nothing,
  names it and exits 3; `--take-over` moves the machine. A clone whose folder is gone is replaced
  without asking.
- *Copies where links are refused*, recognised later by the recorded digest.

**Alternatives:**
- A transaction with rollback — rejected: the entries of one clone point at the same places before and
  after, so a half-done run is not a broken machine, while the rollback is one more thing that can stop
  half-way, with an undo folder to own and clean.
- Reading ownership from the links alone — rejected: links say who wired a machine, not which files were
  moved aside, whether the installer created `CLAUDE.md`, or that a run never finished.
- The last installer to run wins — rejected: an update in a second clone silently changed what every
  session on the machine reads.
- Asking for developer mode on Windows — rejected: many users cannot grant it on their machine.

**Consequence:** Copies do not follow a `git pull`; the installer runs after an update, and
`install.sh check` says when a copy is behind. A migration that meets exit 3 has nothing to do there.

Design record (maintainer-only): `platform/canon-rework/pr3/SPEC.md`

### ADR-056: One decision per file, and an update that is finished by running it again

**Status:** live

**Revisit when:** a clone reaches a state that `sync_engine.sh` neither finishes nor names, or a user loses
an edit to an update.

**Context:** The update skill and `sync_engine.sh` each decided what to do with a file, in their own words and
with their own git commands. A folder with one edited file was kept whole and stopped receiving fixes; a user's
skill beside the engine's could be removed; an interrupted run at equal versions said "already current"; the
commit took notes the user had open.

**Decision:**
- *One place decides.* `scripts/lib/landing.py` compares each engine file of one pinned commit with the clone and
  answers: lands, current, the owner's change, a collision. Both ways of updating ask it. It decides by content: a
  text some release shipped is the engine's, and so is one our own rename wrote; anything else is the owner's.
- *Forward only.* A run that stops leaves a clone the same command finishes. Equal versions are no reason to leave.
- *The commit holds what the update wrote.* Each step runs through a recorder kept in the git folder; an open note
  stays out, and a file git cannot read is left alone.
- *What the owner changed stays and is named*, also when the engine no longer ships that file.

**Alternatives:**
- A three-way merge of edited prompts — rejected: a merge without conflicts can still change what a skill does.
- Undoing a failed update — rejected: the old state had the defect the update brings the fix for, and undoing is a
  second mechanism that can stop half-way.
- Removing a retired file whatever stands in it — rejected: the clone cannot tell the owner afterwards.

**Consequence:** A file the owner edited receives no fixes until they take the release's text; every update names it.
A path under `scripts/` that 1.7.0 shipped cannot be deleted while that release is a supported start.

Design record (maintainer-only): `platform/canon-rework/pr3/SPEC.md`

### ADR-057: A moved path keeps answering with its full text

**Status:** live

**Revisit when:** a supported release, a scheduler or a machine can no longer be shown to read an old name, or a
kind of path must move that a copy cannot stand in for.

**Context:** The skills and the tick prompts are read by every runtime and lived under the folder of one of them.
Their paths are held outside the clone: by links in users' homes and by loader lines saved in schedulers, where no
update reaches. An update is also carried out by the text of the release before, which checks out the folders its own
manifest names, so a new folder is absent after the first run.

**Decision:**
- *The full text at every old name.* The source holds a link per entry, a release a file made from it. The closed
  table is `MOVED` in `scripts/lib/ownership.py`; a skill or prompt added later gets no old name.
- *Programs ask where a path stands.* `ownership.resolve` answers with the new place when the clone has it, else the
  old one, so a clone between the two runs works.
- *One more run finishes it.* Migration 039 asks `scripts/lib/landing.py` whether landing the installed release would
  still change a file here, and while it would asks for `sync_engine.sh`. Presence alone does not answer it: the older
  text leaves a folder whole when one file in it was edited, with stale files beside the edited one.
- *A document leaves only beside its home*, compared with the release that stands in the clone.
- *The owner's skills in `.claude/skills/` survive the older text.* Every text on the disk that is not the committed
  one is copied into the git folder first, under the commit it stood beside; a committed skill is written back as it
  stood on the disk; one whose name the release brings is named. When the update is committed already, the commit
  before the one that changed `integrations/VERSION` says what stood there, and a later commit on the path is the
  owner's word on it.
- *A link on a machine needs a commit.* A skill the last commit holds nowhere is linked by the run after the commit,
  unless that commit holds no skill of this release: then there is nothing to go back to. A link to the older name
  works, and the same run moves it.
- *The engine's rename of itself is no edit.* Migration 032 leaves the installed release's own texts alone, and a
  shipped text it did rewrite counts as the engine's.
- *An edit at an old name is named at every update*, because it no longer changes what runs.

**Alternatives:**
- A pointer at the old path («read the file there») — rejected: it needs a model step, and an unattended run that
  skips it does nothing and reports nothing.
- Listing the old folders under `retired:` — rejected: it deletes what saved loaders and links read.
- A migration that checks the new folders out itself — rejected: a second place that decides what lands, beside
  `scripts/lib/landing.py`.
- Moving the global documents out of the base as well — rejected: the lens runner reads inside the base only, and a
  vault must stand alone.

**Consequence:** A release carries each moved text twice, and the source is worked on only where git makes links. The
gates compare the two names in both trees.

Design record (maintainer-only): `platform/canon-rework/pr4/SPEC.md`

### ADR-058: One program answers, and one document holds each rule

**Status:** live

**Revisit when:** a tick is recorded as skipped while no other run was at work, a run regularly takes three hours,
or a rule is found in two contract documents again.

**Context:** Skills looked at lock files and then wrote their own; each caller had its own idea of whether a lens is
on; a table that could not be parsed read as an empty one and stripped the owner's labels from their notes. The rules
themselves stood in one contract of 170 KB that every run loaded whole. Lists had been copied out of it into skills
and had drifted: two places gave different answers to who may change a note.

**Decision:**
- *One program per question.* Locks, lens states, the owner's labels and the shapes of credentials each have one
  program that answers, and every skill asks it.
- *A lock never stops a delivery.* Only a base another run provably holds makes a tick step back.
- *A key in a note is reported, not held back.*
- *One document per question a reader has.* The contract is split by reader into seven documents; `SYSTEM_CONFIG.md`
  stays at its path as an index with every former heading, because prompts, notes and saved routines point at it.
- *Tables are compared with programs.* `scripts/check_registries.py` holds writers, question types, source families
  and telemetry ids against the code.
- *A role gets what its runner hands it.* It loads no instruction file of the session, so it behaves alike on the
  owner's computer and in the cloud.

**Alternatives:**
- A lock with a heartbeat — rejected: skills are run by a model that cannot promise to keep one.
- Holding back a file with a key in it — rejected: the file may be a recording nobody has twice, the repository is the
  owner's private one, and revoking is the only remedy anyway.
- Starting a device lens when its data appears — rejected: it would start what the owner had left off.
- One shorter contract document — rejected: each run would still load the rules of every other one.
- Generating the tables from the code — rejected: what a question means and what ends it is written by a person.

**Consequence:** A run longer than three hours can be replaced; it then ends as skipped, its files travel with the
other run's delivery and its proof of steps is lost. A new writer, question type or source family needs its row in the
same change.

Design record (maintainer-only): `platform/canon-rework/pr6/SPEC.md`

### ADR-059: The entry stands once; a device that cannot read it keeps its own copy

**Status:** refines ADR-042

**Revisit when:** Claude Code reads `AGENTS.md` beside a CLAUDE-family file in a folder above the clone, or an
owner reports a device that lost the entry after a pull and was not told how to get it back.

**Context:** Claude Code reads `AGENTS.md` itself. A tracked copy of it, a CLAUDE.md in `.claude/`, made it
read that copy instead, in every clone, and each change of the entry had to be made twice. Some
devices still do not read `AGENTS.md`: a CLAUDE-family file stands in a folder above the clone, the
program is older than the first version that reads it, or the owner's setting says so. The rule that named
the data root was rendered for each machine, and two commands with it, so a device that only pulled went
on with the old text.

**Decision:**
- *One file.* `AGENTS.md` is the entry for every agent, and nothing in the release stands beside it.
- *The exception belongs to the device.* Where Claude Code cannot read `AGENTS.md`, the installer
  writes that copy. It tells git to ignore the path in `info/exclude` first, so
  no commit takes the copy to a device that does not need it, and removes both when the reason goes.
- *The owner's text wins.* A tracked file at that path, or one the installer did not write, is named
  and left alone.
- *Nothing is rendered.* The managed block names the data root, the rule is linked as it is, and the two
  commands are skills. Skills stay as ADR-042 has them.

**Alternatives:**
- Keep the tracked copy — every device would read it instead of the entry, for the sake of a few.
- Write the copy on every device — then each edit of `AGENTS.md` works only after the next run of
  the installer.
- Put the ignore line into `.gitignore` — it would travel with the owner's commits and hide a file of theirs.

**Consequence:** A device that needs the copy and receives the update by a pull is without the
repository's entry until its next update or interactive sync there; the machine-wide core and the
skills go on working.

### ADR-060: Sensitive keeps a principle from other people, not from the owner's agents

**Status:** live

**Revisit when:** the base serves another person: a shared clone, an access token given out, an export.

**Context:** Codex sends the core it loads to a provider other than Claude Code's. A selection of its own
left out every principle with `scope: sensitive` that did not name `codex`, so one owner's two agents
worked by different rules, and nothing told the owner which rule was missing.

**Decision:**
- *The mark speaks of other people.* `scope: sensitive` limits giving a principle to them, publishing
  and exporting it. No agent of the owner is limited by it, whatever model it runs on.
- *One selection.* Codex gets the principles Claude Code gets; `claude-code` in `applies_to` stands for
  both.
- *The choice is the owner's, and whole.* The installer, `docs/privacy.md` and the release notes say that Codex
  sends the text to OpenAI in every session, and nothing is written for Codex before the owner says yes. One
  rule holds for a first install, an update and a run by hand, because the text an older release runs during
  an update cannot ask for itself.

**Alternatives:**
- Keep the selection — the owner's rules would silently differ between agents.
- Ask about each principle — many questions where one answer decides.
- Connect, and say how to leave — the text has reached the provider before the owner can refuse.

**Consequence:** An owner who does not want a sensitive principle at OpenAI leaves Codex out altogether. One who
passes over the question has a Codex without the rules until they answer.
