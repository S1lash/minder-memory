---
name: minder:mem:bootstrap
description: >
  One-shot populator for Minder Memory system files on an existing Zettelkasten base.
  Scans all records and knowledge notes, registers the owner in PEOPLE.md `## Owner`,
  extracts active and resolved threads from the last 4-8 weeks, drafts SOUL.md from
  the describe-me profile + recent focus signals, generates CURRENT_CONTEXT snapshot.
  Disposable — after first run incremental updates are handled by /minder:mem:maintain and
  /minder:mem:lint. Keep for onboarding a new user, disaster recovery, or major refactor.
  NOT in cross-skill lock matrix — user ensures system idle before running.
disable-model-invocation: false
---

# /minder:mem:bootstrap — One-Shot Populator

> **Clone.** This skill works in one clone: a folder that holds `.engine-manifest.yml`, with the base
> inside it. Take the clone of the base your caller or `MINDER_MEMORY_BASE` names; otherwise the
> repository you are in, when its root holds that file; otherwise the parent of the folder in the
> `**Minder Memory base:**` line of your instructions. With none of these, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. When the session stands
> outside that clone, begin every command with `cd "<clone>" || exit 1`; each path below then means that
> clone, not the folder you are in.

Disposable one-shot populator for Minder Memory system files on an existing base.

**Cross-skill:** bootstrap is NOT in the `process/maintain/lint` lock matrix. User
ensures no other skill is running before invocation. Bootstrap writes `log_maintenance.md`;
operationally this runs once at system init (or disaster recovery / user onboarding),
so race with concurrent skills is not an operational concern.

**Philosophy:** Never decide silently. At any confidence gap — log a question to
`_system/state/CLARIFICATIONS.md` (`_system/docs/clarifications.md → When to ask`) and use a conservative default.

**Disposable:** after the first run, incremental upkeep is `/minder:mem:maintain` (after each batch)
and `/minder:mem:lint` (nightly). Keep this skill for:
- Onboarding a user (their Minder Memory with imported records)
- Disaster recovery if system files are corrupted
- Major refactor (structure changes → recompute from scratch)

---

## Arguments

`$ARGUMENTS` supports:
- `--dry-run` — report what would be done, write nothing
- `--skip-people` — skip Step 3 (owner registry row, owner profile, occurrences from the «People who matter» table)
- `--skip-threads` — skip OPEN_THREADS detection
- `--skip-soul` — do not regenerate SOUL.md draft (assume user filled it)
- `--skip-raw-scan` — skip raw transcript scan of `_sources/inbox/` + `_sources/processed/` (see Step 1.5). Disables ALL three signal classes.
- `--skip-projects` — skip Step 3.5 PROJECTS.md seeding (hubs / principle candidates still run)
- `--skip-hub-candidates` — skip Step 4.5 hub-candidate clustering
- `--skip-principles` — skip Step 1.5 signal 3 (do not append to principle-candidates.jsonl)
- `--raw-scan-only` — force a raw-only scan even when structured signal exists (user onboarding, disaster recovery)
- `--threads-window <N>` — weeks to scan for active threads (default: 6)
- `--with-starter-axioms` — opt-in: copy generic starter axioms from
  `5_meta/starter-pack/axioms/` into `0_constitution/axiom/{domain}/`
  as drafts. Default OFF — the user's constitution should grow from
  their own captured candidates, not from inherited principles. See
  Step 2.5 below

---

## Operating Modes

Bootstrap auto-detects its mode based on current Minder Memory state. No mode flag needed
unless user forces via `--raw-scan-only` or `--skip-raw-scan`.

| Mode | Trigger | Primary signal | Raw scan role |
|---|---|---|---|
| **Established** | `_records/` + PARA have files with rich frontmatter | Structured frontmatter (authoritative) | Catch-up: flag projects, hub clusters and principles in inbox/processed not yet in their registries (CLARIFICATIONS / jsonl) |
| **Fresh onboarding** | No records, no knowledge notes, only transcripts in `_sources/inbox/` | Raw transcript text (LLM extraction) | Primary — everything comes from raw scan + user's profile file if any |
| **Mixed** | Both structured notes AND pending inbox transcripts | Structured (primary) + raw (secondary) | Incremental: surface raw-scan signals from inbox before first `/minder:mem:process` |

**Fresh-clone onboarding use case (explicit):** new user clones the
skeleton, optionally drops transcripts into `_sources/inbox/`, then runs
`/minder:mem:bootstrap` BEFORE any `/minder:mem:process`. Skill conducts the SOUL
interview (Step 2 primary path), seeds OPEN_THREADS drafts from
raw content (if any). User reviews CLARIFICATIONS, then runs
`/minder:mem:process` for first real batch.

---

## Preconditions

Before running, verify:

1. `_system/docs/batch-format.md` exists → если нет, abort — базовая структура Minder Memory не инициализирована
2. `_system/SOUL.md`, `OPEN_THREADS.md`, `CURRENT_CONTEXT.md`, `log_maintenance.md`, `BATCH_LOG.md`, `batches/` existence
3. `_system/state/CLARIFICATIONS.md` exists и writable
4. `3_resources/people/PEOPLE.md` существует — skilll модифицирует его, не создаёт

---

## Step 0: Pre-flight checks (fresh-clone orchestration)

This skill is the **canonical orchestrator** for first-time onboarding
on a fresh skeleton clone. The user did `install.sh` + invoked
`/minder:mem:bootstrap` — everything else is on the skill. Before any work,
detect missing inputs and ask the user inline how to proceed. Do NOT
silently start scanning when key inputs look absent — the user almost
certainly meant to provide them.

Run these checks in order. Each check that fails → ask the user once,
record the answer, continue. Multiple failures → batch them into ONE
question with numbered options when possible.

### 0.1 Mode detection

Run mode detection from Step 1 first. The pre-flight prompts below
adapt based on whether mode is `established`, `mixed`, or
`fresh-onboarding`. On `established` mode skip 0.2–0.4 (the user is
not in first-time onboarding).

### 0.2 Transcript backlog check (fresh / mixed only)

Glob `_sources/inbox/**/*.md` and `_sources/processed/**/*.md`. If
total transcript count < 5 AND mode is `fresh-onboarding`:

> **Found {N} transcripts in your sources.** Bootstrap's signal
> extraction (projects, hubs, principles) needs raw material —
> below ~10 transcripts the registries will be near-empty. Choose:
>
> 1. **Pause now.** Drop your backlog (voice-recorder transcripts,
>    journal exports, past notes) into the matching `_sources/inbox/{id}/`
>    folder for each active source declared in `_system/registries/SOURCES.md`,
>    then re-invoke `/minder:mem:bootstrap`. If you need a source that does not
>    exist yet, run `/minder:mem:source-add` first.
> 2. **Proceed anyway** — identity-only path. Useful if you genuinely
>    have no backlog and want to start fresh from `/minder:mem:capture-candidate`
>    + future `/minder:mem:process` runs.
> 3. **Cancel.**

Record the choice in log_maintenance.md.

### 0.3 Profile check (fresh / mixed only)

Read `_sources/inbox/describe-me/*.md` (recursive) and
`_sources/processed/describe-me/*.md`. Apply the
template-default detection from Step 2.1. If no non-template profile
file found:

> **No describe-me profile found.** Bootstrap can either:
>
> 1. **Pause** so you can copy
>    `_sources/inbox/describe-me/PROFILE.template.md` to `PROFILE.md`
>    (same folder) and fill the copy (or paste an AI-generated draft
>    per the template's prompt). Re-invoke when ready. This is the
>    highest-quality path — the profile is the primary source for
>    SOUL.md.
> 2. **Run a short interview now** — I'll ask 3–5 questions to seed
>    SOUL.md Identity / Values / Working Style. Faster but lower
>    fidelity than a written profile.
> 3. **Skip identity** — proceed with a minimal `Name: <unset>` SOUL
>    and let it accrete over time via `/minder:mem:lint` and manual edits.

Record the choice. If (1), abort the skill cleanly; do NOT partially
run.

### 0.4 Install sanity (any mode)

Run `bash integrations/claude-code/install.sh check`. It writes nothing; exit 0
means this machine's home is wired to THIS repo. When it reports another clone,
surface a warning:

> **Install path mismatch.** This machine is wired to `{path}` but
> this repo is at `{repo}`. If you have multiple Minder Memory instances, this
> may cause writes to land in the wrong tree. To move the machine here, run
> `bash integrations/claude-code/install.sh --take-over`, then re-
> invoke. Continue anyway? (y/n)

Any other finding: name it with the action `check` prints beside it, and go on.

This catches the common «cloned a new instance, forgot to re-install»
mistake.

### 0.5 Skill collision (any mode)

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py check --for bootstrap
```

Bootstrap takes no lock for the length of its run, but a held base means that another
skill is writing, or that one crashed mid-flight. Exit 1 → say which skill and since
when; a run still going → stop until it ends; a leftover → ask, and after a yes
`locks.py clear <skill>`.

### 0.6 Pre-flight summary + doctrine transmission

After all checks pass / are answered, surface a one-screen frame +
plan to the owner. The frame block is the **doctrine transmission** —
the only moment where the owner explicitly sees what their system
operates by. Skip ONLY in `established` mode (owner already runs
this — re-stating the frame is noise).

For `fresh-onboarding` and `mixed` modes:

> **The frame your system runs by**
>
> Minder Memory is your second consciousness — not an archive, not a TODO list.
> Three layers store knowledge: records (what happened), knowledge
> notes (what it means), hubs (how understanding evolves). A fourth
> layer — your constitution — governs how skills reason on your behalf.
>
> Eight processing principles guide every judgement: capture first
> (filter never), weight by structure (don't discard), look for
> connections (causal / evolutionary / structural), cross domain
> boundaries (where the highest-value insights live), accumulate
> (don't deduplicate), capture both action and knowledge, capture
> every deliberate person mention, preserve texture and narrative.
>
> Three rules every skill enforces: **surface, don't decide silently**
> (CLARIFICATIONS over guesses); **inclusion bias on capture, curation
> on promotion** (cheap to add, expensive to canonise); **idempotency**
> (re-runs add or surface, never overwrite your edits).
>
> Long-form: `_system/docs/ENGINE_DOCTRINE.md` (the repository's entry file
> points every session at it before work that writes your base, and the
> pipeline skills read it in their first step). The frame
> persists from this point — every future `/minder:mem:process`, `/minder:mem:lint`,
> `/minder:mem:maintain` operates against it.
>
> ---
>
> **Bootstrap plan**
>
> - Mode: {fresh-onboarding | mixed | established}
> - Transcripts to scan: {N} (chunked into ~{C} parallel waves)
> - Profile source: {describe-me/PROFILE.md | interview | skip}
> - Starter axioms: {yes via --with-starter-axioms | no}
> - Estimated wall-clock: {~10–20 minutes for fresh-onboarding with
>   100 transcripts on Opus}
>
> Proceeding. CLARIFICATIONS will be written to
> `_system/state/CLARIFICATIONS.md` for your review at the end. No
> further prompts during the scan — review at the exit summary.

---

## Pipeline

### Step 1: Load Context

Read for context (read-only). Doctrine sources first — these calibrate
every judgement made later in the pipeline.

**Doctrine (load FIRST, before any data):**

- `zettelkasten/_system/docs/ENGINE_DOCTRINE.md` — engine
  operating philosophy. **Authority is binding** — every Step in this
  skill operates against this frame. If a Step's behaviour appears to
  conflict with doctrine, raise a `process-compatibility` CLARIFICATION
  rather than diverging.
- `zettelkasten/5_meta/PROCESSING_PRINCIPLES.md` — 8 principles
  + values-profile calibration. Bootstrap is the FIRST run on a fresh
  instance; read full principles even though SOUL.md may not yet
  override the defaults.
- `zettelkasten/_system/docs/formats.md` — what each file looks like.
- `zettelkasten/_system/docs/write-territory.md` — which file this skill
  may write.
- `zettelkasten/0_constitution/CONSTITUTION.md` — constitution
  protocol (used by Step 1.5 signal 3 + Step 2.5 starter axioms +
  principle-candidates schema).

A document of `_system/docs/` named in this skill that is not there: read the section of the same subject in
`_system/docs/SYSTEM_CONFIG.md`.

**Owner state:**

- Owner profile sources (see Step 2 priority order): describe-me
  PROFILE.md is primary; bootstrap interview is fallback;
  `_sources/inbox/` profile files are secondary; `~/.claude/CLAUDE.md`
  is advisory only (may belong to a different instance).
- `3_resources/people/PEOPLE.md` — existing people registry (may be
  empty or template-only on fresh onboarding)
- `_system/TASKS.md`, `_system/CALENDAR.md` — current active
  tasks/events (optional)
- `3_resources/people/*.md` — existing profiles

Glob for structured signal:
- `_records/meetings/*.md` + `_records/observations/*.md` — record files (both kinds)
- PARA trees (`1_projects/`, `2_areas/`, `3_resources/`, `4_archive/`) — knowledge notes

Glob for raw signal (used in Step 1.5):
- `_sources/inbox/**/*.md` — unprocessed sources (every active source declared in `_system/registries/SOURCES.md`)
- `_sources/processed/**/*.md` — already processed sources (for catch-up scan)

Bootstrap is source-agnostic: it does not name individual source IDs. Whatever
rows are present in SOURCES.md determine the scan surface. The only path
bootstrap treats specially is the one declared as `Skip Subdirs` on the
`crafted` row (or any row that uses the same mechanism for reference content),
which is read in Step 2 as the SOUL profile source and is moved from inbox
to processed mirror after consumption.

**Mode detection:**

```
if count(structured notes) == 0 AND count(transcripts) > 0:
    mode = "fresh-onboarding"
elif count(structured notes) > 0 AND count(unprocessed inbox files) > 0:
    mode = "mixed"
else:
    mode = "established"
```

Record mode in log_maintenance.md entry for auditability.

### Step 1.5: Raw transcript scan (inbox + processed) — multi-signal

Skip if `--skip-raw-scan`. Force-only if `--raw-scan-only` (then skip structured glob above).

The raw scan extracts THREE signal classes from the corpus. People are not
one of them: bootstrap does not create people; people are born from candidates
(`_system/docs/people.md → Invariants`), and the only
occurrences bootstrap writes come from the owner's own «People who matter»
table (Step 3).
On a fresh skeleton clone with 50–500 dropped transcripts this is the
high-leverage step — every signal seeded here saves friction during the
first `/minder:mem:process` batch.

#### Scaling — partition + parallel subagents

A single LLM pass over 100+ transcripts produces low-quality extraction
(attention drift, missed entities, hallucinated clusters) regardless of
context-window size. Partition the raw corpus before dispatching:

- **Chunk algorithm.** Sort transcripts chronologically (oldest first).
  Pack into chunks until either:
  - cumulative input tokens ≥ **200 000** (orchestrator briefing
    overhead headroom on top), OR
  - chunk size ≥ **15 transcripts**
  whichever fires first. Under-filled chunks acceptable. Single-file
  oversize → solo chunk.
- **Dispatch.** One subagent per chunk via parallel `Task` blocks (in Codex:
  `docs/runtimes.md → Sub-agents`),
  **max 3 concurrent** (matches `/minder:mem:process` Step 3.0.2). Queue the
  rest FIFO. Each subagent extracts all 3 signal classes from its
  chunk and returns a structured signal report.
- **Aggregation (orchestrator).** After all subagents return:
  - **Projects** — union by candidate id; sum mention counts; collect
    supporting transcript paths.
  - **Hub candidates** — global topic-cluster pass over all returned
    cluster candidates: clusters appearing in ≥ 2 subagent reports
    merge by slug; clusters from a single subagent stay if their
    support already crosses the 3-transcripts / 14-days threshold.
    Cap final list at top-15 by support.
  - **Principle candidates** — append all returned candidates to
    `principle-candidates.jsonl`; dedup against last 30 days of buffer
    by `(situation, observation, hypothesis)` triple.

**Why not single-pass even with 1M-context Opus.** Context-window size
is not a quality guarantee. LLM extraction quality on a corpus of 100+
heterogeneous transcripts drops sharply when held in one attention
span — we trade fewer LLM calls for measurably worse signal. Subagent
partitioning is the standard Minder Memory pattern (`/minder:mem:process` Step 3.0.2)
for the same reason.

**Time / cost note.** A 100-transcript onboarding scan on Opus typically
runs in ~7 chunks × ~3 minutes wall-clock = 10–15 minutes if 3-wave
parallelism holds, plus aggregation. The user should expect this and not
abort early. Bootstrap surface a progress line per dispatched wave.

For each transcript in the raw globs above:

1. **Project candidates (signal 1).**
   - Extract recurring named initiatives / codenames / product names
     across transcripts: capitalised noun phrases, project codenames
     repeated across ≥ 2 distinct transcripts, explicit phrases like
     «проект X», «инициатива Y».
   - Normalize to kebab-case candidate id.
   - **Cross-check with PROJECTS.md / `_sources/inbox/describe-me/`
     PROFILE.md projects table** — if the user pre-declared a project, raw
     scan matches and increments mention count rather than creating a
     duplicate candidate.
   - Output: list of `(candidate-id, name-form, mention-count, first-seen, last-seen)`
     for Step 3.5.

2. **Hub candidates (signal 2).**
   - Cluster transcripts by topic using LLM topic extraction. A topic
     becomes a hub-candidate when it appears in **≥ 3 distinct transcripts**
     across **≥ 14 days** (matching the `/minder:mem:process` Step 3.5 hub
     creation threshold; raw scan does NOT create hub files — that
     remains `/minder:mem:process` territory once knowledge notes exist).
   - Output: list of `(candidate-slug, supporting-transcripts, span,
     1-line-rationale)` for Step 4.5.
   - **Cap at top-15 by support** to keep the review queue manageable.

3. **Principle candidates (signal 3).**
   - Detect explicit principle moments per
     `_system/docs/constitution-capture.md` triggers (a–d): explicit
     behavioural principle stated with reason; conscious trade-off; non-obvious
     ethical / interpersonal judgement; clear implicit pattern with
     hypothesis. Conservative — better to miss 30% than ingest 300% noise.
   - **Derivation invariant.** Every candidate must derive from a specific
     transcript moment. Do not synthesize candidates from prior knowledge
     of how mature constitutions look or from `/minder:mem:capture-candidate`'s
     calibration examples — those examples illustrate form, not content.
     If a transcript chunk yields zero qualifying moments, the correct
     output is zero candidates, not "plausible defaults".
   - Apply the same well-formedness rules and boundary cases listed in
     `/minder:mem:capture-candidate` SKILL — the field constraints
     (concrete `situation`, verbatim-or-empty `observation`, hypothesis
     with reasoning, `unknown` over forced guess, no proper nouns) hold
     identically here.
   - For each match append a single record to
     `_system/state/principle-candidates.jsonl` with fields per
     `/minder:mem:capture-candidate` schema PLUS `origin: bootstrap-raw-scan`
     and `session_id: bootstrap-{YYYY-MM-DD}`. Buffer is append-only —
     `/minder:mem:lint` F.3 weekly review picks them up. Bootstrap-origin
     candidates never qualify for F.5 LLM auto-merge (mirrors
     `origin: work` guard in lint F.5).

#### Scope tagging (work / personal axis)

Minder Memory handles the work / personal axis as a first-class universal
property of every owner — see `ENGINE_DOCTRINE.md` «The work /
personal axis — first-class». Every
extracted signal gets a **scope hint** during raw scan, so downstream
seeding (PROJECTS.md Scope column, principle
domain tagging) honours the split without owner having to retag
afterwards.

For each transcript determine a **source-scope bias** before extraction.
The bias comes from two declarative inputs — never from hardcoded source
IDs in this SKILL:

1. **Layer signal** (from path):
   - `_records/meetings/` (and its processed mirror) → bias `work`
   - `_records/observations/` (and its processed mirror) → bias `personal`
2. **Source signal** (from `Default Domain` column on the matching
   row of `_system/registries/SOURCES.md`):
   - `personal` / `work` → use directly as the bias
   - `mixed` → infer per-transcript content (LLM scope classification:
     «is the dominant topic about employer / clients / professional
     team OR life / relationships / health / personal projects?»)
   - `auto` → same as `mixed` — let the LLM decide per-file

If a row carries `Skip Subdirs`, those subdirectories are out of scope
entirely (they are reference material, consumed via a different contract
in Step 2).

Apply the bias to each extracted signal:

- **Project candidate** — emit a `scope_hint` field ∈ {`work`,
  `personal`, `side`, `mixed`} based on transcript bias + content.
  Step 3.5 writes this to PROJECTS.md `Scope` column.
- **Hub candidate** — emit a `domains` array (work / personal-richer
  tags like `identity`, `relationships`, `learning`); Step 4.5
  surfaces this in CLARIFICATIONS so future `/minder:mem:process` Step 3.5
  hub creation inherits.
- **Principle candidate** — set `suggested_domain` from the
  constitution vocabulary (`identity` / `ethics` / `work` / `tech` /
  `relationships` / `health` / `money` / `time` / `learning` /
  `ai-interaction` / `meta`) — the closed enum in
  `0_constitution/CONSTITUTION.md` «Domains», which is a different axis
  from the note-level `domains:` whitelist in
  `_system/registries/DOMAINS.md` and does NOT contain `personal`.
  For personal-bias transcripts,
  prefer `identity` / `ethics` / `relationships` / `learning` based
  on principle content.

Cross-domain signals (work delegation through a therapy lens; career
decision affecting personal life) produce signals in BOTH scopes —
Principle 4 (Cross-Domain Permeability) at the bootstrap level.

**Dual-source reconciliation for established/mixed modes:**

- Authoritative source = structured frontmatter
- Raw count is advisory — used only to surface gaps (a project, hub cluster or principle in transcripts but not in its registry)
- Raw count never overrides structured; instead it triggers CLARIFICATIONS

**Fresh-onboarding mode:**

- Raw count becomes the primary mention count for all three signal classes
- Bootstrap does not create people; the only occurrences it writes come from the owner's «People who matter» table (Step 3)
- Project candidates seed PROJECTS.md as `status: candidate` rows with `Scope` filled from `scope_hint` (Step 3.5)
- Hub and principle candidates surface as CLARIFICATIONS / jsonl appends only — no file creation

### Step 2: SOUL.md draft

Source priority for Identity / Values / Working Style / Active Goals.
SOUL.md is the canonical owner-profile source; the user's global
`~/.claude/CLAUDE.md` is advisory only.

1. **Owner profile in `_sources/inbox/describe-me/`** (primary
   when present and non-template).

   **File discovery.** Read every `*.md` in the directory (recursive).
   Multiple files are allowed — owner's instance has examples like
   `1 - personal_profile-claude.md`, `2 - personal_profile-gpt.md`. When
   multiple non-template files are found, **merge** by section: for each
   SOUL.md section, prefer the longer non-placeholder body across files
   and surface a CLARIFICATION listing the alternates so the owner can
   pick a different version. Do not concatenate sections silently.

   **Template-default detection** (per file). Count placeholder markers
   matching the regex `\{[A-Z][^{}]{4,}\}` (curly-brace placeholders
   shipped in `PROFILE.template.md`). If ≥ 60% of the file's bracketed
   spans are still unchanged, treat the file as template and skip it
   (write CLARIFICATION «Profile draft detected but mostly placeholders
   — consider editing or deleting»). This handles three failure modes:
   (a) the user opens the template, edits nothing, runs bootstrap — caught;
   (b) the user edits one or two fields and forgets — surfaced not
   silently consumed; (c) the user deletes some placeholders but leaves
   the rest as TODO markers — counts edited fraction, partial profiles
   still flow through.

   **Section parsing.** Pull section-by-section into SOUL.md draft.
   Sections whose body is still a placeholder span surface as items in
   CLARIFICATIONS `### Profile gaps` instead of triggering interview
   questions (placeholders are an explicit «I'll fill this later»
   signal — interview only fires when the section is *missing*, not
   *unfilled*).

   **Auxiliary tables in profile** feed downstream steps:
   - `### Projects you care about` table → Step 3.5 PROJECTS.md
     (same placeholder-row drop)
   - `### Principles you live by` bullets → Step 1.5 signal 3
     (each bullet becomes a `principle-candidates.jsonl` entry with
     `origin: bootstrap-profile` and `session_id: bootstrap-{date}`)

   **After read:** move the consumed (non-template) files from
   `_sources/inbox/describe-me/` to `_sources/processed/describe-me/`,
   marking them consumed — `/minder:mem:process` scans `describe-me` as a
   regular source and must not re-ingest the SOUL-consumed profile as
   knowledge notes. Keep the folder itself and `PROFILE.template.md`
   in place: the folder is a registered source row in SOURCES.md, and
   the template is excluded from processing engine-wide (`*.template.md`
   rule). If `_sources/processed/describe-me/` already has files
   (re-run, or owner's pre-existing reference set), merge — never
   overwrite existing files; collisions surface as CLARIFICATIONS.

   Give every moved file its row in `_system/state/PROCESSED.md` (Source / Main
   Note / Date): `_sources/processed/describe-me/{file}`, the note column
   `consumed by bootstrap → SOUL.md`, today. A file in `processed/` without a row
   reads as a source nobody took in. A row that is there already stays as it is.

2. **Bootstrap interview** (primary fallback when (1) is absent or
   template-default, or to fill gaps left by (1)). Ask 3-5 short
   questions targeting only the *missing* SOUL sections: name (used
   as `## Identity` `Name:`), role, current focus, values, working
   style. Write answers directly into SOUL.md.

3. **Other profile files in `_sources/`** (secondary) — any file in
   `_sources/inbox/` or `_sources/processed/` (outside `describe-me/`)
   whose filename contains `bio`, `profile`, `about-me`, `describe-me`
   (case-insensitive). Pull verbatim into a CLARIFICATION asking user
   whether to merge into SOUL.md (not auto-merged — too risky, format
   unknown).

4. **`~/.claude/CLAUDE.md`** (advisory only) — may belong to a
   different instance (work vs personal) or to no instance yet. Use
   only when (1)–(3) yield nothing AND the file clearly identifies
   the same person. Never silently authoritative — always confirm
   with user before copying values into SOUL.md.

5. **Fallback** — if all four are empty / inconclusive: draft minimal
   Identity (`Name: <unset>`) + CLARIFICATION asking user to fill the
   profile manually.

Focus signals:

- **Established/mixed:** derive Primary/Secondary/Personal from top streams in TASKS.md +
  density of last 30-50 records
- **Fresh onboarding:** derive from transcripts in `_sources/` (inbox + processed) — if the
  user dumped 10 transcripts all about "finding new job", that's a signal

Field confidence:

- **Identity** (high) — directly from profile
- **Values** (high) — from profile Values section if present, else CLARIFICATION
- **Current Focus** (medium) — from streams/transcripts. If ≥ 5 distinct themes active — CLARIFICATION
- **Active Goals** (low) — pull explicit deadlines/commitments. Leave empty if unclear
- **Working Style, Context for Agents** — always `<!-- TODO -->` markers (never derivable automatically)

Skip regeneration if `--skip-soul` — append note to log_maintenance.md and leave file untouched.

### Step 2.5: Constitution starter pack (opt-in)

Skipped unless `--with-starter-axioms` is set. Off by default — fresh
clones should grow their constitution from `/minder:mem:capture-candidate`
observations, not from inherited principles.

When the flag is on:

1. Read every `*.md` under `5_meta/starter-pack/axioms/`.
2. For each file, derive destination path
   `0_constitution/axiom/{domain}/{filename}` from the file's `domain:`
   frontmatter field (e.g. `ethics`, `identity`, `work`).
3. **Skip if destination already exists** — never overwrite an axiom
   the user has already authored or edited.
4. Copy verbatim. Files keep `confidence: starter` and `status: draft`,
   so they appear in the constitution but do NOT auto-load into
   `constitution-core` (that view filters on `confidence: proven`
   `status: active`).
5. Append a single CLARIFICATION grouping copied filenames with the
   action: "Review each starter axiom — keep, edit, or delete; mark
   as `confidence: proven` `status: active` to promote into core."

The flag does nothing on second/third runs (idempotent — destinations
already exist after first run, all are skipped).

### Step 3: People registry

Bootstrap writes three people artefacts: the `## Owner` row of
`3_resources/people/PEOPLE.md`, the owner's profile, and one occurrence per row
of the «People who matter» table in the owner's describe-me profile. It does not
create people and does not count mentions — a person is born only from a
candidate, and `Mentions` / `Last` are written by `people_core.py recount` on
the first `/minder:mem:lint` (`_system/docs/people.md → Invariants`).

The owner is a first-class identity: identity checks treat their identifier as
registered by definition, and every record they took part in resolves through
it. Skipped under `--skip-people` (writes to PEOPLE.md) and under `--dry-run`
(reports only).

**1. Resolve the identifier.** Read `_system/SOUL.md → ## Identity → Name:`
(written by Step 2) and derive `firstname-lastname` by the registry's own ID
rule. Name still `<unset>` / empty / a placeholder span → write CLARIFICATION
`owner-identity-unresolved` and stop this step. Nothing is guessed from the OS
user, the git config, or a transcript.

**2. Registry row.** Write the row into the `## Owner` section of
`3_resources/people/PEOPLE.md` — `ID | Name | Role | Profile`, `Role` from
SOUL `## Identity`. Never into the `## People` table: a row there is born only
from a candidate. A row already present with the *same* id is left as it stands;
a row present with a *different* id surfaces CLARIFICATION
`owner-identity-mismatch` (SOUL and the registry disagree — owner decides) and
nothing is rewritten.

**3. Profile.** Create `3_resources/people/{owner-id}.md` from
`5_meta/templates/person-template.md` — the same shape as any other person
profile, no second shape. **Assembled, not stubbed:** a file carrying only a
name answers none of the questions a profile exists for.

Each part comes from a named source, in this order:

| Part of the profile | Source |
|---|---|
| `name`, `role`, `**Role:**` line | `_system/SOUL.md → ## Identity` |
| `origin: personal`, `audience_tags: []`, `is_sensitive: false`, `tags: [person/{id}]` | fixed by the privacy trio defaults in the person template |
| `## Контекст` — who they are, how they work, what they are on now | `_system/SOUL.md` → `## Identity` (role, location), `## Working Style`, `## Context for Agents`, `## Current Focus` |
| `## Контекст`, closing line — the people around them | `3_resources/people/PEOPLE.md` → `## People` rows by `Mentions`, descending, as `[[id]]` wikilinks with role / org |
| any of the above, where the owner wrote it themselves | `_sources/inbox/describe-me/` (and `_sources/processed/describe-me/` after Step 2 moved the consumed files) — the owner's own words win over a derived sentence |
| `## Упоминания` | left as the template placeholder — the ordinary backlink machinery fills it; the owner appears in nearly every note, so a list here would carry no signal |

**Assembly is deterministic from the sources named above, never invented.**
What the sources do not say, the profile does not claim: a SOUL with no
`## Working Style` yields no sentence about working style. No plausible text
fills a gap — a gap worth closing is a CLARIFICATION, not a paragraph.

**4. No auto-population.** The owner is registered, NOT added to the `people:`
array of any record or note, and not counted in anyone's mention totals. They
are present by default almost everywhere; auto-population would inflate every
count and carry no signal. Their absence from a record is what is significant.

**Idempotency.** Re-run adds only what is missing and overwrites nothing the
owner touched: an existing frontmatter field keeps its value, an existing
section with a non-placeholder body is left alone, and a section that is
missing or still the template placeholder is (re)assembled from the sources
above.

**5. People who matter.** The rows of the `## People who matter` table in the
consumed describe-me profile (`_sources/processed/describe-me/` after Step 2)
become occurrences; the core assembles them, so nothing here is written by hand.

1. **The lock.** `python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py
   acquire process` prints a token, `{token}` below. Exit 1 → stop this step and
   report who holds the base; nothing is written.
2. **Assemble and append**, inside a `try`:

   ```bash
   python3 _system/scripts/people_core.py profile-occurrences \
     --profile {consumed profile path} --date {today}
   ```

   It returns `{"occurrences": [...]}` — one per filled row, skipping rows still
   carrying the template's `{…}` placeholders and rows an earlier bootstrap
   already captured, so a re-run adds nothing. Each is the occurrence of
   `_system/docs/people.md → Invariants` with `captured_by: bootstrap`,
   `record_id: null`, `files: []`, `source: describe-me`, the row verbatim as a
   `note` quote, `Role` and `Relationship` in `role_hint`, `Org` in `org_hint`
   (and `domain: work` when it is filled, `personal` when not). The canonical id
   column is not carried: a person's id is decided when they are created.
   Write each object to a temporary file outside the base and run

   ```bash
   python3 _system/scripts/people_core.py append-occurrence --lock process --lock-token {token} --json-file {tmp}.json
   ```

3. **Release** it in the `finally`, whether the step succeeded or not:
   `locks.py release process --token {token}`, called as above.

The automatic rule never creates a person from these occurrences (R1 counts
`process` occurrences only), so each becomes a `person-cluster` item on the first
`/minder:mem:lint`, with `person-create` offered — the owner confirms who they
are, or attaches them to a person the base already knows.

### Step 3.5: PROJECTS.md seeding (raw scan only)

Skip if `--skip-raw-scan` or no project candidates found in Step 1.5
signal 1. Skipped silently in `established` mode unless the raw scan
discovered a project not yet in PROJECTS.md (then surface as
CLARIFICATION, do not auto-add).

**Fresh-onboarding mode (PROJECTS.md is template-default):**

1. Take project candidates from Step 1.5 signal 1 (deduped against the
   `### Projects you care about` profile table if present — when
   profile pre-declared a project with explicit `Scope`, use that;
   otherwise use raw-scan `scope_hint`).
2. For each candidate write a row to PROJECTS.md `Active Projects`
   table with columns: `ID | Name | Description | Folder | Scope |
   Status`. `Scope` ∈ {`work`, `personal`, `side`, `mixed`} from
   profile / scope_hint. `Status: candidate`. Do NOT pick
   `### Completed Projects` automatically — staleness goes through
   CLARIFICATIONS.
3. Append a CLARIFICATIONS subsection `### Suggested projects from raw
   scan` listing each row (with Scope) + supporting transcripts +
   suggested action (`promote-active` | `merge-with-existing` |
   `correct-scope` | `dismiss`).

**Idempotency:** re-running matches by candidate id. Existing rows are
never overwritten — bootstrap only ADDS new candidate rows the first
time it sees them, then surfaces them as CLARIFICATIONS.

### Step 4: OPEN_THREADS.md detection

Source depends on mode:

- **Established / mixed:** scan `_records/meetings/*.md` + `_records/observations/*.md` + TASKS.md Waiting section from last `--threads-window` weeks (default 6). TASKS.md Waiting items cluster into strategic threads (grain: one thread covers multiple child tasks). Observation records can carry open threads too (planning sessions, therapy follow-ups).
- **Fresh onboarding:** scan raw transcripts in `_sources/inbox/` + `_sources/processed/` from last `--threads-window` weeks (or all, if less). Grain stays the same — strategic threads, not per-utterance.

Signal extraction (all modes):

1. Unresolved action items without `deadline` or phrasing like "ждём / жду от / нужно решить / нужно дождаться / уточнить у / неясно"
2. Open questions (`## Открытые вопросы`, `## Нерешённое`) in structured records
3. For raw transcripts: LLM extraction of "what's the owner waiting on, from whom, since when"

For each candidate:

1. Grep subsequent records/transcripts for closure signals: resolution, follow-up, decision
2. **If clear closure** — write the topic straight under Resolved with resolution + source. This is for
   a topic that is not in the file yet: an entry already under Active is never moved here
3. **If still open** — add to Active with status (waiting-for-response / needs-decision / needs-research / blocked), source, people involved, 1-2 line context
4. **If unclear** — CLARIFICATION: "Thread <slug> — still open? last signal <date>"

Thread ID: `thread-YYYYMMDD-{semantic-slug}` where YYYYMMDD = origin date.

**Grain rule (strategic, not operational):**
One OPEN_THREADS entry should cover an umbrella topic (e.g. "Restructuring & Career") with
multiple cross-referenced TASKS.md Waiting items underneath. Do NOT create 1 thread per Waiting
task — that would duplicate TASKS.md at another grain. When in doubt — CLARIFICATION asking
user to confirm grain level.

Idempotency: re-running matches by thread-id. An existing Active thread is never moved or closed: a closure signal for one becomes a CLARIFICATION, and `/minder:mem:resolve-clarifications` closes it on the owner's word. Resolved entries never re-open.

### Step 4.5: Hub candidates from raw scan

Skip if `--skip-raw-scan` or no hub candidates from Step 1.5 signal 2.

Bootstrap does **NOT** create hub files. Hub files require ≥ 3 atomic
knowledge notes per `/minder:mem:process` Step 3.5 — those notes don't exist
yet on a fresh clone. Instead:

1. For each hub candidate (capped at top-15 by support), append a
   CLARIFICATION under `### Suggested hubs from raw scan` with:
   - candidate slug
   - 1-line rationale (what the cluster is about)
   - supporting transcripts (≤ 5 paths, sorted by date)
   - suggested action: `seed-hub-after-first-process` (default) or
     `dismiss` (false-positive cluster)
2. After the user's first `/minder:mem:process` batch produces knowledge
   notes that hit the threshold, `/minder:mem:process` Step 3.5 will create
   the corresponding hub naturally. The CLARIFICATION serves as a
   review log — the user can compare bootstrap's expectation vs reality
   and dismiss noise early.

**Why not lower the hub-creation threshold for fresh onboarding.** A
hub created with 0 supporting knowledge notes is a stub; the «3+ notes»
threshold encodes a real signal-to-noise floor. Pre-seeding the
candidate list captures bootstrap's macro view without weakening the
floor.

### Step 4.7: Principle-candidate harvest

Already executed inline as part of Step 1.5 signal 3. Step 4.7 only
counts and reports for log_maintenance.md (number appended to jsonl,
breakdown by `suggested_type`, breakdown by `suggested_domain`).

### Step 5: CURRENT_CONTEXT.md generation

Compose snapshot from updated SOUL + OPEN_THREADS + TASKS + CALENDAR:

- **Focus** — copy SOUL.md Primary focus
- **Tasks Due Today/Tomorrow** — filter TASKS.md by deadline
- **Meetings Today** — filter CALENDAR.md Upcoming by date = today
- **Open Threads** — count + top 3 by recency from OPEN_THREADS.md
- **Last Activity** — `(no batches yet)` since bootstrap predates any `/minder:mem:process` run

Frontmatter: `generated_by: minder:mem:bootstrap`, `batch_id: bootstrap`, `generated: {now ISO 8601}`.

### Step 5.5: Derived registries + views generation

Generate the two derived files that downstream skills assume exist:
the concept registry (`_system/registries/CONCEPTS.md`) and the wiki
index (`_system/views/INDEX.md`). Both scripts are pure, deterministic,
idempotent; bootstrap and `/minder:mem:maintain` MUST produce byte-identical
output on the same base.

#### 5.5.a CONCEPTS.md

```bash
python3 _system/scripts/build_concept_registry.py
```

Same script invoked by `/minder:mem:maintain` Step 4.5. On a fresh-onboarding
clone the corpus is empty, so the script writes a registry with zero
rows and the placeholder body `_(none — registry is empty)_`. This
matters because `/minder:mem:process` Step 3.4.5 reads `CONCEPTS.md` verbatim
into the matcher subagent prompt — without this step the file would not
exist on first `/minder:mem:process` and the matcher prompt would silently
inject a read error.

Owner-edit preservation contract (aliases column) is documented in
`/minder:mem:maintain` Step 4.5; it is a no-op on fresh setup but the same
code path runs here.

Failure mode: non-zero exit → surface
`CONCEPTS.md: regen-failed ({error})` in the log entry (Step 6) and
continue the rest of bootstrap. `/minder:mem:maintain` will retry on next run.

#### 5.5.b INDEX.md

```bash
python3 _system/scripts/render_index.py
```

Same script invoked by `/minder:mem:maintain` Step 7.6. Atomic write via
`.tmp` + rename. The script handles both states uniformly:
- Empty knowledge layer (fresh setup) → all sections render as
  `_(empty)_`, frontmatter counts at zero.
- Populated base → full catalog: knowledge (`1_projects` / `2_areas` /
  `3_resources`), archive (`4_archive`), constitution
  (`0_constitution/{axiom,principle,rule}`), hubs (`5_meta/mocs`).
  Records and posts intentionally out of scope.

The script writes `generator: render_index.py` in the frontmatter —
Minder Memory-wide single source of truth, regardless of which skill triggered
the call.

Failure mode: non-zero exit → surface
`INDEX.md: regen-failed ({error})` in the log entry (Step 6) and
continue the rest of bootstrap. INDEX is a derived view; `/minder:mem:maintain`
will retry on next run.

### Step 6: log_maintenance.md entry

Append to `_system/state/log_maintenance.md` (newest first, below the `<!-- Entries append BELOW -->` marker):

```markdown
## {ISO 8601 UTC} | bootstrap | by: minder:mem:bootstrap | batch: —

### Updates
- SOUL.md drafted (Identity + Values high confidence, Focus medium, Working Style + Context for Agents — TODO markers)
- PEOPLE.md: owner {registered as `{owner-id}` | unchanged | unresolved → CLARIFICATION}
- OPEN_THREADS.md: {N} active, {M} resolved
- CURRENT_CONTEXT.md: generated
- CONCEPTS.md: generated (total_concepts: {T}, total_mentions: {U})
- INDEX.md: generated (note_count: {N}, archive_count: {A}, constitution_count: {C}, hub_count: {M}, domain_count: {D})

### Auto-Fixes
- {anything auto-corrected — normally empty for bootstrap}

### Suggestions → CLARIFICATIONS
- {count} questions raised (see _system/state/CLARIFICATIONS.md under header 'bootstrap YYYY-MM-DD')

### Errors / Warnings
- {none | warning text}
```

### Step 7: CLARIFICATIONS grouping

Все вопросы от bootstrap — inline в `_system/state/CLARIFICATIONS.md` под заголовком
`## bootstrap YYYY-MM-DD`. Один файл, унифицированный подход для всех скиллов.

Внутри секции группировка по типу для читаемости:
- `### Thread closures`
- `### Focus / SOUL ambiguities`
- `### Suggested projects from raw scan` (fresh/mixed — candidate project rows added to PROJECTS.md)
- `### Suggested hubs from raw scan` (fresh — topic clusters; no hub files created until first /minder:mem:process meets 3-note threshold)
- `### Profile gaps` (sections in describe-me/PROFILE.md still on placeholder defaults)

Volume не ограничиваем. Если реально будет 100+ — revisit дизайн, но до этого
единый файл лучше чем два (consistency > size optimization).

### Step 8: Report

Output to user:

```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 Minder Memory BOOTSTRAP COMPLETE ✓
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Mode:           {established | fresh-onboarding | mixed}
Profile seed:   {used: describe-me/PROFILE.md | used: bootstrap interview | none}
Raw scan:       {N} transcripts in inbox + {M} in processed
Structured:     {R} records + {K} knowledge notes scanned

SOUL.md           drafted — review Working Style + Context for Agents sections
Owner             {registered as `{owner-id}`, profile {created | gaps filled | unchanged} | unresolved → CLARIFICATION}
PROJECTS.md       {N_proj} candidate rows added → CLARIFICATIONS
Hub candidates    {N_hub} clusters surfaced → CLARIFICATIONS (no files created)
Principle cand.   {N_princ} appended to principle-candidates.jsonl (review via /minder:mem:lint F.3)
OPEN_THREADS      {N} active | {M} resolved
CURRENT_CONTEXT   generated ({no batches yet | last batch: X})
log_maintenance.md bootstrap entry appended

Next steps (in order — do not skip):

1. **Run `/minder:mem:resolve-clarifications`** — {K} questions accumulated,
   grouped by subsection (projects / hubs / threads / focus
   / profile gaps). The skill walks them by theme one round at a time
   with full context inline, applies confirmed resolutions, and
   archives closed items. 5–30 minutes depending on corpus size.

2. **Finalise `_system/SOUL.md`** — fill any Working Style / Context
   for Agents gaps the profile or interview left as TODO markers. The
   profile's "How you like information presented" answers go here (general
   tuning) and into `_system/long-form-playbook.md` (the long-form recipe);
   how they want a decision with someone else's interest in it worked through
   goes into `_system/decision-advisory-playbook.md`;
   firm presentation rules you wrote under "Principles you live by" are already
   queued as `ai-interaction` principle-candidates for F.3 review.

3. **Run `/minder:mem:process`** — backfill the inbox into records, knowledge
   notes, and hubs.
   - Process partitions automatically: N=6 transcripts or 250 000
     tokens per batch, max 3 parallel subagents per wave.
   - `/minder:mem:maintain` runs as after-batch integrator inside the same
     flow — DO NOT invoke it manually between batches.
   - For 50–200 transcripts expect 30 min – 2 h wall-clock, 8–35
     batches across 3–12 waves.
   - Hubs that bootstrap surfaced as candidates materialise as actual
     hub files when knowledge-note threshold (3+) is met mid-backfill.

4. **DO NOT run `/minder:mem:lint` between batches.** Lint is the nightly
   slop-catcher; on a fresh backfill the same items re-surface batch
   after batch and resolve themselves as later batches land. Run lint
   ONCE after the entire `/minder:mem:process` flow completes — or just wait
   for the first weekly Monday-UTC tick which fires F.3 automatically.
   First lint promotes/dismisses the {N_princ} bootstrap-origin
   principle candidates and starts populating
   `_system/views/constitution-core.md`.

5. **From here on**: drop new transcripts into `_sources/inbox/` as
   they accrue, run `/minder:mem:process` (manual or scheduled), invoke
   `/minder:mem:capture-candidate` in-the-moment when you state a personal
   principle. Weekly `/minder:mem:lint` keeps hygiene.

**Doctrine transmission — confirmed.** The engine's operating
philosophy is now anchored in three independent paths so it survives
any single point of failure:

- `_system/docs/ENGINE_DOCTRINE.md`, which the repository's entry file
  (`AGENTS.md`) points every session at
  before work that writes your base, runs a pipeline skill or decides for
  you in an unattended run — cloud routines included
- `_system/views/CURRENT_CONTEXT.md` frontmatter `engine_doctrine`,
  `processing_principles`, `constitution_core` keys (any skill
  loading just CURRENT_CONTEXT inherits the pointers)
- Explicit Step 1 / Contracts loads inside `/minder:mem:process`,
  `/minder:mem:maintain`, `/minder:mem:lint`, `/minder:mem:bootstrap` SKILL.md (the four
  pipeline skills that make the most judgements)

Future processing inherits the frame. If you ever feel a future
`/minder:mem:process` batch is operating against a different philosophy,
the doctrine likely drifted in one of those three paths — check
them in order.
```

---

## CLARIFICATIONS examples

Write to `_system/state/CLARIFICATIONS.md` under `## bootstrap YYYY-MM-DD` header.

**Mandatory fields (applied к all bootstrap items):**
- `**Type:**` — `thread-closure-suggested`, `focus-ambiguous`, `project-candidate-suggested`,
  `hub-candidate-suggested`, `profile-gap`, `profile-merge-conflict` or `process-compatibility`; what
  each means: `_system/docs/clarifications.md → Types`
- `**Subject:**` — primary entity id
- `**Source:**` — `bootstrap-{YYYY-MM-DD}` or specific file path
- `**Suggested action:**` — canonical verb from the Resolution-action vocabulary (`_system/docs/clarifications.md → Resolution-action vocabulary`) or descriptive (reminder items)
- `**Confidence tier:**` — surfaced (bootstrap always surfaces — never auto-applies)
- `**Quote:**` — verbatim fragment when source = транскрипт
- `**Context:**` — 2-4 sentence paragraph (self-contained для LLM review session)
- `**To resolve:**` — imperative unblock instruction

```markdown
## bootstrap 2026-04-17

### 2026-04-17 — thread-closure-suggested: thread-20260310-strategy-proposal

**Type:** thread-closure-suggested
**Subject:** thread-20260310-strategy-proposal
**Source:** bootstrap-2026-04-17
**Confidence tier:** surfaced
**Suggested action:** pursue-or-close

**Context:** Thread «Strategy proposal от Ивана» last signal 2026-03-18 meeting с комментарием «ждём к концу месяца». В April records — 0 mentions этой темы. Либо closed silently (декабрьские events не документировались), либо stalled. Related: [[ivan-petrov]] primary stakeholder.

**To resolve:** Либо закрой с `Resolution-action: close-thread` + resolution_text, либо `keep-thread-open` если реально ждём.

---

### 2026-04-17 — focus-ambiguous: current-focus-split

**Type:** focus-ambiguous
**Subject:** _system/SOUL.md Focus
**Source:** bootstrap-2026-04-17
**Confidence tier:** surfaced
**Suggested action:** review-soul

**Context:** Current Focus split across 4 streams с density: Project Alpha (8 records), Project Beta (6), Tooling (5), Reliability (4). Bootstrap применил conservative default (Primary = Project Alpha, Secondary = Project Beta, Tertiary = Tooling). Corresponds к a recent focus shift. Reliability — operational, возможно не Focus-level.

**To resolve:** Подтверди или edit SOUL.md Focus section. Если Tertiary должен быть Reliability вместо Tooling — манual edit.
```

---

## What this skill does NOT do

- Не модифицирует существующие knowledge notes (Evidence Trail backfill — ответственность `/minder:mem:lint`)
- Не создаёт новые knowledge notes (ответственность `/minder:mem:process`)
- Не создаёт hub-файлы — даже когда raw scan находит сильные кластеры. Hubs требуют ≥ 3
  knowledge notes per `/minder:mem:process` Step 3.5; bootstrap surfaces только candidates → CLARIFICATIONS
- Не трогает `_records/` (они уже корректны)
- Не создаёт людей и профили в `3_resources/people/` — человек рождается только из
  кандидата (`_system/docs/people.md → Invariants`).
  **Исключение — строка `## Owner` и профиль владельца** (Step 3). Вхождения пишет только
  по строкам таблицы «People who matter» (Step 3, п. 5)
- Не запускает `/minder:mem:process`
- **Не перемещает транскрипты из inbox в processed** — это ответственность `/minder:mem:process`.
  Raw scan читает транскрипты read-only.
- **Исключение:** консумированные (non-template) файлы из `_sources/inbox/describe-me/`
  ПЕРЕМЕЩАЮТСЯ в `_sources/processed/describe-me/` после Step 2 — отметка «consumed»,
  чтобы `/minder:mem:process` (для которого `describe-me` — обычный source) не заинжестил
  профиль повторно. Сам каталог и `PROFILE.template.md` остаются на месте
- **Не парсит транскрипт на structured records/notes** — bootstrap извлекает signal classes
  (projects, hub-candidates, principle-candidates, threads, focus), а не полный content.
  Для onboarding друга: он запускает bootstrap для seed registries → потом `/minder:mem:process` для
  полной обработки inbox

---

## Idempotency

Повторный запуск:

- **Threads** — match by `thread-id`. Existing Active are never moved. Resolved never re-open
- **CLARIFICATIONS** — previous answers preserved. New questions под новой `## bootstrap YYYY-MM-DD` header; не перезаписывают предыдущие
- **SOUL.md** — если `--skip-soul` или пользователь вручную редактировал → не перезаписывается. Иначе перезапись с сохранением Working Style + Context for Agents секций при наличии текста
- **Owner row + profile** — row added once into PEOPLE.md `## Owner`; a row with a different id surfaces a CLARIFICATION instead of being rewritten. Profile assembled per section: owner-written bodies stay, missing or still-placeholder sections are re-assembled from SOUL / constitution / registry, so a constitution that filled up after the first run reaches the profile on the next one
- **PROJECTS.md** — candidate rows added by id; existing rows never overwritten. If a candidate id matches an existing row, increment mention count surfaced via CLARIFICATION rather than rewrite the row
- **principle-candidates.jsonl** — append-only buffer. Re-running bootstrap appends new candidates only when their `(situation, observation, hypothesis)` triple is not already present in the buffer (dedup against last 30 days of entries)
- **describe-me/ move** — per file, happens once. On re-run, consumed files are already in `_sources/processed/describe-me/`; bootstrap re-reads from there with no further move. New inbox-side files added since the previous run are consumed (and moved) the same way

---

## Output files summary

| File | Action | Notes |
|---|---|---|
| `_system/SOUL.md` | rewrite (draft) | Sections present in profile/interview filled; gaps marked TODO |
| `_system/state/OPEN_THREADS.md` | populate | Active + Resolved sections |
| `_system/views/CURRENT_CONTEXT.md` | rewrite | `generated_by: minder:mem:bootstrap`, `batch_id: bootstrap` |
| `_system/registries/CONCEPTS.md` | rewrite (via `build_concept_registry.py`) | Same script as `/minder:mem:maintain` Step 4.5; on fresh setup writes an empty registry so `/minder:mem:process` Step 3.4.5 matcher prompt has a file to read |
| `_system/views/INDEX.md` | rewrite (via `render_index.py`) | `generator: render_index.py`; surface catalog of knowledge + archive + constitution + hubs (records / posts excluded by design); empty placeholders on fresh setup |
| `_system/state/log_maintenance.md` | append | One bootstrap entry |
| `_system/state/CLARIFICATIONS.md` | append | Under `## bootstrap YYYY-MM-DD` header, grouped by subsection |
| `_system/state/principle-candidates.jsonl` | append | One record per harvested principle; `origin: bootstrap-raw-scan` |
| `3_resources/people/PEOPLE.md` | add owner row | `## Owner` row only (Step 3) |
| `3_resources/people/{owner-id}.md` | create / fill gaps | Owner profile assembled from SOUL + active constitution + registry (Step 3) |
| `1_projects/PROJECTS.md` | append rows | Candidate rows added in fresh-onboarding mode (`Status: candidate`) |
| `_sources/inbox/describe-me/` | move consumed files to processed | After consumption, non-template files relocate to `_sources/processed/describe-me/`; folder + `PROFILE.template.md` stay in place (registered source row) |
| `_system/state/PROCESSED.md` | append rows | One per describe-me file moved to `processed/` |
