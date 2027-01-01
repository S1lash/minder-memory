---
name: minder:mem:resolve-clarifications
description: >
  Interactive facilitator for the owner's CLARIFICATIONS queue. Pre-syncs
  via /minder:mem:sync-data so the queue reflects state from all devices, then
  loads open items, clusters by Type, presents one theme at a time as a
  numbered batch (≤5 items, adaptive — 3 for heavy types, 5 for light),
  reminds full situation + verbatim quotes already stored in the file,
  pre-checks values-bearing items against the constitution, proposes
  resolution with labelled options, applies confirmed actions (silent
  for archival ops, diff-first for content edits), archives resolved
  items and re-prioritises deferred ones. After resolutions, refreshes
  derived views (/minder:mem:regen-constitution if principle accepts; /minder:mem:maintain
  if registries / hubs touched) and reminds owner to run /minder:mem:save when
  the working tree is dirty. Manual, owner-driven —
  never dumps the whole queue, never asks the owner to recall meeting
  context unaided.
disable-model-invocation: false
---

# /minder:mem:resolve-clarifications — Interactive Clarifications Facilitator

> **Clone.** This skill works in one clone: a folder that holds `.engine-manifest.yml`, with the base
> inside it. Take the clone of the base your caller or `MINDER_MEMORY_BASE` names; otherwise the
> repository you are in, when its root holds that file; otherwise the parent of the folder in the
> `**Minder Memory base:**` line of your instructions. With none of these, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. When the session stands
> outside that clone, begin every command with `cd "<clone>" || exit 1`; each path below then means that
> clone, not the folder you are in.

The owner's queue at `_system/state/CLARIFICATIONS.md` accumulates
ambiguities surfaced by producer skills. Reviewing it as a flat list is
high-friction: the owner has no fresh context for the underlying meeting,
items mix trivial (person-cluster) with values-loaded (org-tension,
principle-candidate), and resolution mechanics differ per Type.

This skill turns review into a guided conversation: one theme per round,
numbered questions, full context reminded inline, decisions applied
mechanically, queue cleaned after.

**Working directory:** the zettelkasten base. Every path and every `python3`
command in this file is written relative to it.

## Arguments

`$ARGUMENTS` supports:
- `--theme <type>` — pick a specific Type cluster directly, skip the menu
- `--max <N>` — override adaptive batch size (default: 3 heavy / 5 light)
- `--dry-run` — render the round but do not apply any resolution
- `--no-constitution` — skip constitution lookup even for values-bearing items
- `--continue` — after closing one round, immediately offer the next theme
- `--no-sync` — skip Step 0 pre-sync (offline review, known-current state)
- `--no-refresh` — skip Step 9 post-resolution refresh (`/minder:mem:regen-constitution`,
  `/minder:mem:maintain`); owner promises to run them manually
- `--no-save` — skip the Step 9.4 save reminder (commit later by hand)
- `--no-extraction` — skip Step 6.5 knowledge extraction pass entirely
  (no proposals surfaced; resolutions applied as usual). Use when owner
  wants pure queue review without follow-up artefact creation
- `--auto-mode` — non-interactive entry point dispatched by
  `/minder:mem:lint` Step 7.5 inline (the lint nightly tick is the timer;
  resolve is the engine). Runs Step A (lens hint ingestion + smart
  curation + auto-resolve sweep) and exits silently. Skips Step 0
  pre-sync (the dispatching scheduler tick already synced), skips
  theme menu / round / save reminder. Also skips Class I entirely —
  identity change is an owner decision and never happens in a
  non-interactive run — and never calls a people operation of
  `people_core.py`: `person-cluster`, `person-consistency` and
  `people-backfill-pending` items wait for an interactive session.
  Residue clarifications stay
  queued for owner; auto-applied actions write to the session log
  under `_system/state/resolve-sessions/`. The most quality-sensitive
  isolation — agent-lens vs resolve — IS preserved at the scheduler
  level: lens runs are a separate scheduler tick, so the agent that
  judges proposals in A.2/A.3 has not just produced lens body output.

---

## Step 0: Pre-sync

**Skip entirely under `--auto-mode`.** The dispatching nightly chain
(scheduler → `/minder:mem:sync-data` → `/minder:mem:lint` → resolve) already synced
as its first step, AND lint has by now written invariant-scan
autofixes that leave the working tree dirty — re-running sync inside
auto-mode would either redundantly walk a clean tree or, more likely,
abort on the dirty tree and break the nightly chain. The auto-mode
caller (lint) owns sync; resolve trusts it.

Under interactive mode (`/minder:mem:resolve-clarifications` invoked by
owner), invoke `/minder:mem:sync-data` inline. Owner may be working from a
multi-device setup (phone captures, server processing, laptop A vs
laptop B); reviewing a stale CLARIFICATIONS queue wastes the owner's
attention on items already resolved elsewhere.

Behaviour:
- Up-to-date or no `origin` → continue silently to the lock step.
- Pulled commits → report one-line recap («синхронизировался: pulled
  N commits, K new clarifications») then continue.
- Working tree dirty → `/minder:mem:sync-data` aborts with its own message;
  surface it verbatim to the owner and exit (owner runs `/minder:mem:save`
  first, then re-invokes this skill).
- Conflict during rebase → `/minder:mem:sync-data` aborts and prints recovery
  instructions; surface verbatim and exit.
- Unsupported in `--dry-run` mode → still run sync (read-mostly; only
  effect is moving local HEAD), since stale data poisons the dry-run
  preview too.

Skip the sync only when `--no-sync` is passed (for offline review or
known-current state). The skill never auto-syncs after Step 0
— the owner's session works against the snapshot taken here.

## Concurrency Lock

This skill writes to CLARIFICATIONS.md and may edit profiles / records.
Producer skills (`/minder:mem:process`, `/minder:mem:lint`, `/minder:mem:maintain`) write to
the same files. Mutual exclusion required.

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py acquire resolve
```

It prints the token of the lock it took; `{token}` below is that word. Exit code 1 means
that another run holds the base, and it says which: tell the owner and stop. A lock left by
a crashed run stops this skill too — it never removes one on its own: name the skill and the
time it says, ask, and after a yes run `locks.py clear <skill>` and take the lock again.

**Under `--auto-mode`** `/minder:mem:lint` Step 7.5 is the caller and holds its own lock.
Take this one with the token of that run, which this conversation knows:

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py acquire resolve --under {token of the lint run}
```

Exit code 1 here → stop silently and let the next nightly tick retry. Auto-mode also skips
the Step 0 pre-sync and never writes `lens-resolution-history.jsonl`.

Release it on every exit path (normal, error, abort, early exit):

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py release resolve --token {token}
```

Views (`constitution-core.md`, `CURRENT_CONTEXT.md`, etc.) are read as-is
during Steps 1–7. Regeneration is deferred to Step 9 (post-resolution
refresh) and runs only when this session's resolutions actually touched
the underlying source of truth.

---

## Step 1: Load Context

Read these system files (in parallel where possible). Default-on for
all rounds, regardless of Type — owner context is a hard prerequisite
for sane hypothesis forming, not a values-only concern.

| File | Why |
|---|---|
| `_system/docs/ENGINE_DOCTRINE.md` | Operating philosophy, owner-LLM contract |
| `_system/docs/clarifications.md` | How a question is built, its types, the answers |
| `_system/views/constitution-core.md` | Tier-1 axioms — background frame for every hypothesis; also carries the owner's presentation-delta principles (ai-interaction) used for reader alignment in Step 5 |
| `_system/docs/communication-baseline.md` | Universal presentation floor — how to shape the questions the owner reads (Step 5 reader alignment) |
| `_system/SOUL.md` | Identity, focus, working style — drives hypothesis defaults AND reader alignment (how this owner takes in information) |
| `3_resources/people/PEOPLE.md` | Mandatory for `person-cluster` / `person-consistency` resolution and Class I `forget` |
| `1_projects/PROJECTS.md` | Mandatory for project-identity |

A document of `_system/docs/` named in this skill that is not there: read the section of the same subject in
`_system/docs/SYSTEM_CONFIG.md`.

Conditional / on-demand (load only when round contains relevant Types):

| File | Trigger |
|---|---|
| `_system/docs/lifecycle.md` | archiving, renaming, retiring, forgetting |
| `_system/docs/people.md` | any answer about a person |
| `_system/docs/write-territory.md` | an edit of a file no step of this skill names |
| `_system/docs/autonomy.md → Lens proposals` | `--auto-mode` |
| `_system/state/OPEN_THREADS.md` | `thread-closure-suggested` items |
| `_system/views/HUB_INDEX.md` | `thread-closure-suggested`, `cross-domain-link`, `hub-stale-vs-material` |
| `_system/views/INDEX.md` | `index-missing`, `index-stale`, `index-frontmatter-malformed` (heartbeat — usually resolves by running `/minder:mem:maintain`) |
| `_system/views/CURRENT_CONTEXT.md` | values-bearing rounds (org-tension, decisions) |
| `5_meta/PROCESSING_PRINCIPLES.md` | `principle-candidate-batch` rounds |
| `.claude/skills/minder-mem-person-add/SKILL.md` → `## Model specification` | `person-cluster` / `person-consistency` rounds — M1 (same person?) and M2 (profile) are the judgments `person-create` and `person-attach` make |
| `python3 _system/scripts/people_core.py state --json` | `person-cluster` / `person-consistency` / `person-detach` — current state of every candidate, its cluster and its live decisions; read fresh before every people operation |
| `_system/scripts/query_constitution.py --compact --domains <d>` | escalate when constitution-core lacks the principle needed to form a confident hypothesis (typically values-bearing items) |

**Concept and audience CLARIFICATIONs are never raised by the engine.**
The autonomous-resolution layer (`/minder:mem:lint` Scan A.7 +
`_system/scripts/lint_concept_audit.py` + `_common.py` normalisers)
auto-fixes or silent-drops every concept/audience format issue. This
skill therefore does NOT receive `concept-format-mismatch`,
`concept-type-prefix-in-name`, `concept-name-too-long`,
`audience-tag-unknown`, `audience-tag-reserved-conflict`, or
`audience-tag-format-mismatch` items — they don't exist as
CLARIFICATIONs. A label the owner wants for themselves, in either registry,
is added here on their request: Step 6 → «Add an extension row».

**Context-only invariant.** Files in this section are read but never
written by this skill. The only writes go through the «Output Files
Touched» list in Step 7.

**Constitution as proposal accelerator, not validation gate.** The point
of loading the constitution is to let the skill pre-form a confident
hypothesis (option `a`) so the owner can one-click confirm instead of
recalling values from memory. Missing a relevant principle is not a
safety failure — at worst the skill proposes a weaker `a` and the owner
overrides. So default to cheap (`constitution-core.md` always-on); only
escalate to `query_constitution.py --compact --domains <d>` when forming the
hypothesis genuinely needs the deeper tree (typically values-bearing
items). Skipped entirely under `--no-constitution`.

---

## Step A: Lens Action Hints + Smart-Resolve Sweep

### Biometric rate limiting + new action types

When biometric pipeline is active (any per-device namespace under
`_records/biometric/*/` non-empty), the smart-resolve sweep applies
anti-DDoS calibration on biometric-origin action hints:

- Read `_system/state/insights-config.yaml::biometric.biometric_max_hints_per_week`
  (default 3 if absent).
- For the current ISO week, count biometric-origin hints already
  surfaced via this sweep (parse session logs under
  `_system/state/resolve-sessions/` for the current week or use the
  CLARIFICATIONS queue's biometric-typed items).
- If exceeded, top-N by effect_size win; the remainder defer to next
  week (drop with a one-line «rate-limited» log entry, do NOT queue).
- Effect-size proxy: for `threshold_tune_proposal`, use
  `|observed - expected| / expected` (calibration drift factor); for
  `wikilink_add` from biometric lenses, use the cited correlation's r
  if available, else 0.5.

`biometric-threshold-drift` is Class C: `threshold_tune_proposal` writes the proposed σ to
`biometric_thresholds.yaml` after a yes. What the other `biometric-*` types ask:
`_system/docs/clarifications.md → Types`.

Action handlers `threshold_tune_proposal` and
`metric_record_rerender_apply` live in
`_system/scripts/lens_action_handlers.py` and follow the existing
two-phase contract (validate → apply with TOCTOU defence). The
`/minder:mem:process` metric-day branch resolves re-render drift autonomously by
richness (it does not emit `metric-record-rerender`); the
`metric_record_rerender_apply` handler is retained to resolve any
`metric-record-rerender` items present in the queue — owner picks
`skip` / `append-update` / `recompute-baselines-forward`. Per
ENGINE_DOCTRINE §3.6 spirit: no silent magic — every apply leaves an
inline `<!-- from_lens: ... -->` comment + session log entry; owner
sees the trail on the next interactive resolve session.

This step is the engine that turns implicit lens proposals into either
auto-applied additions or queued clarifications with rich reasoning.
Runs in **both** modes:

- `--auto-mode` (called by `/minder:mem:lint` Pass 2) — Step A is the entire
  body of work. Skip directly from here to Step A.4 (session log
  flush) and the lock-release cleanup.
- interactive — Step A pre-curates. Steps 2-9 then continue against a
  queue that has been triaged, deduplicated, and annotated with
  smart_resolve reasoning.

The intelligence here is LLM-driven «human-with-experience» reasoning,
not deterministic threshold counting. The whole purpose is approximating
how the experienced owner would decide, given their values, declared
focus, and prior reasoning available as precedent.

Insurance during the sweep: if any sub-step fails (LLM error, handler
crash, file lock), recover gracefully — never abort the whole skill. A
crashed handler falls back to a clarification («attempted auto-apply,
validation failed because X — owner review»). A crashed sweep means
items stay in their pre-sweep state; the next nightly tick retries.

**Per-step failure rules (explicit, not «recover gracefully»):**

| Failure | Recovery |
|---|---|
| Step A.0 — both live + template missing | Use built-in defaults (`posture: balanced`, `uncertainty_default: queue`). Log to session skipped-log. Continue. |
| Step A.1 — `lens_hints.py fresh` fails | Skip ingestion entirely and leave the marker: the next tick sees the same outputs. Log error to session. Continue to A.2 with empty hint set. |
| Step A.1 — individual hint fails stale-check | Drop that hint with reason; log to «Skipped lens hints». Other hints proceed. |
| Step A.2 — LLM error / timeout / malformed JSON output | Pass all parsed hints through unchanged (no curation, no coalescing). Log to session. Continue to A.3 with raw + open clarifications. |
| Step A.3 — LLM error / timeout / malformed JSON output | NO auto-applies this tick. NO queue annotations. All items remain in their pre-sweep state (lens hints stay in their output files; clarifications unchanged). Log error, leave the marker so that the next tick looks at the same few outputs again, and exit Step A. |
| Step A.3 — handler validation failure on apply | Demote to `lens-action-apply-failed` clarification (`_system/docs/clarifications.md → Types`) with handler's reason text. Other auto-applies in the batch continue independently — apply is per-item atomic, not all-or-nothing. |
| Step A.4 — session log write fails | Best-effort: write to `_system/state/resolve-sessions/{date}-{sid}.partial.md` with whatever the accumulator holds. Log error. Continue. |

The principle: **never poison the queue with half-done work, never
rewrite owner-curated state, never silently drop a hint**. The
session log is the audit trail of choice — every drop / failure /
recovery has a row.

### Step A.0 — One-shot bootstrap (idempotent)

Two checks before A.1; both noop on subsequent runs.

1. **insights-config seed.** If `_system/state/insights-config.yaml`
   does NOT exist, copy `_system/state/insights-config.yaml.template`
   to that path verbatim (no transformation). The live file is owner-
   mutable thereafter — never rewritten. If the template ALSO is
   missing (broken clone), proceed with built-in defaults
   (`posture: balanced`, `uncertainty_default: queue`, no per-class
   overrides) and log a single warning to the session accumulator's
   skipped-log; do not block the sweep.
2. **Sessions dir seed.** Ensure `_system/state/resolve-sessions/`
   exists (mkdir -p). The session log writer creates it lazily, but
   doing it here keeps Step A.4's flush path branchless.

### Step A.1 — Ingest fresh Action Hints (deterministic)

```bash
python3 _system/scripts/lens_hints.py fresh
```

It prints the lens outputs nobody has looked at (`files`), their hints that still hold
against the base (`hints`, each with its `lens`: `{lens-id}/{date}`, the provenance label
of Step A.2), and the others with the reason (`dropped`). Log `dropped` in the session's
«Skipped lens hints», not in CLARIFICATIONS: the lens's observation stands, only the hint
is gone. Take the outputs from this program alone, never from the times of the files: in a
fresh clone every file is new. No fresh output → no hints; do not go looking for older
ones.

The marker moves at the end (Step A.4), so a sweep that failed is made again.

This step is pure plumbing — no LLM call, no judgement. Runs even when
`--auto-mode` is off (interactive mode benefits from the same triage).

### Step A.2 — Smart Curation (LLM)

A single Opus-grade LLM call. System prompt = curator role, framed as
«as the owner would triage if sitting down right now to review».

**System inputs to load (read once, cache for Step A.3):**

| File | Why |
|---|---|
| `_system/views/constitution-core.md` (always) + `0_constitution/{axiom,principle,rule}/*.md` | Full tree for veto + alignment reasoning |
| `_system/SOUL.md` | Identity, focus, working style |
| `3_resources/people/PEOPLE.md` | Relationship map (some hints reference people) |
| `1_projects/PROJECTS.md` | Active projects |
| `_system/agent-lens/weekly-insights/*.md` (newest 4 only) | Recent narrative context |
| `python3 _system/scripts/queue_items.py list --proposals`, then `show {ids}` | The proposals that wait already, in full |
| for each fresh hint `queue_items.py list --mentions {note, hub or thread it names}`, and the same with `--resolved` | What the queue asks, and what was answered, about the same thing; `show` only what may be the same question |
| `_system/state/insights-config.yaml` (or `.template` if missing) | Per-class overrides + posture |
| Recent git log paths (last 7 days, paths only) | Detect owner-edited areas to prefer / avoid |

**User-message inputs:**

- All surviving lens hints from Step A.1 (structured: lens, type,
  params, confidence, brief_reasoning).
- The questions shown above, word for word. The rest of the queue is not loaded: it holds
  nothing this step decides about.

**LLM output (structured JSON):**

For each hint: one of
- `keep` — survive into Step A.3 with extracted `salient_features`
  (cluster_tightness, time_span_months, cross_para, existing_hub_overlap,
  domain_axis, cited_count, owner_recent_edits_overlap, ...).
- `drop` — with brief reason (hint conflicts with constitution, hint
  duplicates a recently-resolved clarification, hint touches an
  area the owner edited yesterday in a way that contradicts).
- `coalesce-with-{ids}` — merge with one or more other hints / open
  clarifications into a single combined entry with multiple options.

For each question shown: pass-through unchanged unless the LLM
detects it should coalesce with a fresh hint.

**After the LLM:**

- Coalesced groups become single rows. The combined item carries an
  `options:` payload listing each branch.
- Dropped hints log to «Skipped lens hints (curator)» in the session
  accumulator.
- Kept hints proceed to Step A.3 carrying their `salient_features`.

**Posture awareness.** `insights-config.yaml::reasoning.posture`
(`conservative` / `balanced` / `aggressive`) tunes the curator's drop
aggressiveness. `balanced` is default. Owner overrides in the config
file directly; this skill never edits it.

### Step A.3 — Auto-resolve Sweep (LLM)

A single Opus-grade LLM call. System prompt = experienced-owner role:
«given full context, would I — knowing what I know about my values,
focus, and prior reasoning — approve this NOW?»

**System inputs (in addition to A.2's set):**

- Last 10 session logs from `_system/state/resolve-sessions/` newest-
  first — full reasoning narratives, not just counts.
- All entries in `_system/state/lens-resolution-history.jsonl` (or the
  most recent 200 if the file ever grows past that). The LLM uses
  history as PRECEDENT CORPUS: «when I approved a similar proposal
  before, what reasoning did I give? Does the current case fit?» —
  not as deterministic threshold counting.

**User-message inputs:**

- The hints and proposals surviving Step A.2 (waiting + curated). A question that
  carries no action is the owner's and stays as it is.

**LLM output per item (structured):**

```json
{
  "item_ref": "<id or anchor>",
  "decision": "auto-apply" | "queue" | "block-veto",
  "reasoning": "<1-3 sentences referencing specific principle / past
                session / SOUL focus when relevant>",
  "action": { "type": "wikilink_add", "params": {...} }  // present on `queue` AND `auto-apply` (queue carries the would-be action so Step A.3.5 can escalate it)
  "queue_reason": "uncertainty" | "anti-flip-flop" | "no-precedent" | "config-never-auto" | "other"  // present on `queue` only — drives Step A.3.5 escalation gate
  "veto_reason": "<which principle or SOUL element triggered>"  // when block-veto
}
```

`queue_reason` semantics — what each value means and whether Step A.3.5
escalates it:

| `queue_reason` | Meaning | Escalates in A.3.5? |
|---|---|---|
| `uncertainty` | LLM was on the fence between `auto-apply` and `queue` (rule 6). The proposal IS values-touching and the LLM lacked clarity. | Yes — this is the canonical «would have asked the owner» case |
| `no-precedent` | Cold-start (rule 2): action class never seen before. | Yes — escalate; aligned/no-match upgrade is exactly the «build precedent without bothering owner» path |
| `anti-flip-flop` | Owner explicitly rejected a similar proposal in the last 30 days (rule 4). | **No** — owner's prior rejection is the source of truth; do not reroute to constitution. Stays in queue. |
| `config-never-auto` | `insights-config.yaml::classes::{class_key} = never_auto` (rule 3). | **No** — owner's per-class config is the source of truth. Stays in queue. |
| `other` | Catch-all for cases the LLM cannot classify into the four above. | **No** — fail-closed default; owner reviews. |

**Decision rules the LLM is told to follow:**

1. **Constitution / SOUL veto is absolute.** Any axiom or principle
   conflict → `block-veto`. Any SOUL-declared «currently being
   processed, no formalisation» topic → `block-veto`. Owner's
   override path is editing `insights-config.yaml`, not the sweep.
2. **Auto-apply is earned, not assumed.** Cold-start (no precedent in
   history.jsonl) → default `queue` for additive hints; `block-veto`
   for anything that even smells like mutation (split-hub,
   rewrite-hub, etc.) — though those types are not currently
   whitelisted, so this is a forward-compatibility guard.
3. **Insights-config overrides win.** If `classes::{class_key}` is
   `auto`, force auto-apply (still subject to veto). If `never_auto`,
   force `queue` with `queue_reason: "config-never-auto"`. Class-key
   format: `{lens-id}__{action-type}__{confidence}`.
4. **Anti-flip-flop guard.** If history.jsonl shows the owner
   `reject`-ed a substantively-similar proposal in the last 30 days,
   default to `queue` with `queue_reason: "anti-flip-flop"` and a
   note linking the prior rejection.
5. **Additive-only restriction.** Exactly five types may auto-apply:
   `wikilink_add`, `hub_stub_create`, `open_thread_add`,
   `decision_update_section`, `principle_candidate_add`. All five are
   additive — no auto type can mutate or delete owner content.
   `principle_candidate_add` appends one line to the high-recall
   `principle-candidates.jsonl` buffer (CAPTURE, not promotion — the
   owner still gates promotion to `0_constitution/` via `/minder:mem:lint`
   F.5); append-only + git-revertible, on par with the others.
   `ACTION_HINT_TYPES` in `_common.py` is **wider** than this set — it
   also carries `threshold_tune_proposal` and
   `metric_record_rerender_apply`, both Class C (owner-approved, never
   auto-applied), and both non-additive. So membership in
   `ACTION_HINT_TYPES` is necessary but NOT sufficient: the resolver
   checks the five-name list above, and a proposal of either Class C
   type is demoted to `queue` even though the parser accepted it.
6. **Uncertainty default = queue with `queue_reason: "uncertainty"`.**
   When the LLM is unsure between auto and queue, route to queue and
   record `queue_reason: "uncertainty"` so Step A.3.5 can escalate to
   `/minder:mem:check-decision` (the constitution-tree proxy for the absent
   owner). Cold-start with no precedent uses `queue_reason:
   "no-precedent"` (rule 2). Anything else uses `"other"`.
7. **Carry the would-be `action` on `queue` decisions too.** Even when
   routing to queue, populate the `action` field with the proposal's
   full type + params. Step A.3.5 needs the structured action manifest
   to invoke check-decision against a real artifact. `action` is only
   omitted when the item has no structured action (curated CLARIFICATION
   from Step A.2 with no lens-emitted hint).

**After the LLM, deterministic execution:**

For each `auto-apply` decision:

- Validate `action.type` against the **five auto-appliable names** of rule 5,
  not against `ACTION_HINT_TYPES` (which is wider — it also holds the two
  Class C types). If not one of the five, demote to `queue` with reason «type
  not whitelisted for auto» — defends against the LLM proposing types it
  shouldn't.
- Invoke `lens_action_handlers.APPLIERS[action.type](action.params,
  source_lens, base)`. The handler re-validates (TOCTOU) and either
  applies or returns `success=False`.
- On `success=True`: append to session accumulator's `auto_applied`
  list. Targets and provenance label come from the handler return.
- On `success=False`: handler validation failed inside apply (e.g.
  another process created the target between Step A.1 stale-check and
  here). Demote to `queue` with reason «attempted auto-apply,
  validation failed because {handler.reason} — owner review».

For each `block-veto` decision: queue with prefix
`**Constitution-veto:**` and the veto_reason. Append to session's
`constitution_vetoed` list.

`queue` decisions are NOT immediately written to the queue — they pass
into Step A.3.5 first.

### Step A.3.5 — Constitution escalation on queue decisions

Premise: `queue` from Step A.3 means the LLM would have asked the owner
to break the tie. Doctrine (`ENGINE_DOCTRINE` §3.6) keeps the owner-LLM
contract intact, but the contract permits a values-bearing tie to be
resolved by `/minder:mem:check-decision` — this is exactly the «proxy for the
owner when the owner is not in the loop» role the skill was built for.
A.3.5 is the escalation handler that shrinks the queue without lowering
the bar: it only converts a `queue` to `auto-apply` or `block-veto`
when the constitution gives an unambiguous verdict, and leaves the
genuinely-owner-needed cases (tradeoff, anti-flip-flop, config) in the
queue.

**Eligibility — only escalate when ALL hold:**

1. `decision == "queue"` from Step A.3.
2. `queue_reason ∈ {uncertainty, no-precedent}` per the table above.
   Other reasons preserve owner authority unchanged.
3. `action` is present and `action.type ∈ ACTION_HINT_TYPES`. Items
   without an `action` (curated CLARIFICATIONS from Step A.2 that lack
   a structured action manifest) are not eligible — there is nothing
   for `/minder:mem:check-decision` to evaluate.
4. The action touches a values-bearing surface. `principle_candidate_add` is
   explicitly carved out — it appends to the high-recall review buffer, it
   never applies a value to `0_constitution/` (promotion stays at F.5), so it
   is **never** values-bearing for escalation. Skip it here regardless of its
   params; its safety must not rest on the incidental absence of path-typed
   params. For every OTHER action type, at least one of these holds:
   - `action.type == "decision_update_section"` (always values-bearing
     by definition — the action targets a decision note).
   - Any path in the action params (`note_a` / `note_b` for
     `wikilink_add`; `cited_notes` for `hub_stub_create`;
     `cited_records` for `open_thread_add`) resolves to a knowledge
     note or record whose frontmatter `types:` array contains
     `decision`. Use `_system/scripts/_common.py::read_frontmatter` to
     read each cited path (it returns a `(frontmatter, body)` tuple, or None); treat unparseable / missing frontmatter as
     «not values-bearing» (fail-closed for inclusion).
   - SOUL focus match (best-effort, optional layer). When a SOUL
     focus extractor exists in `_system/scripts/`, additionally check
     whether the cited title / slug / `update_reason` text matches any
     active focus identifier (case-insensitive substring). Until that
     extractor lands, this third condition is a no-op — the first two
     conditions cover the load-bearing cases (decisions are the
     primary values-bearing surface).

   Items that fail the values-touch heuristic stay in the queue with no
   escalation. The heuristic errs toward not-escalating: false negative
   means owner sees one extra CLARIFICATION; false positive means an
   Opus call returning `no-match`. The asymmetry favours skipping.

**Invocation — one `/minder:mem:check-decision` call per eligible item:**

- `base` — this repository's `zettelkasten/`, as an absolute path.
- `situation` — single paragraph distilled from the proposed action:
  `"Lens {source_lens} proposes {action.type} on {targets}. Reason
  given: {action.params.update_reason or LLM reasoning}. Should
  applying this action without owner review align with the
  constitution?"`. Keep concrete: name the actual targets and the
  actual proposed bullet / link / hub title.
- `record_ref` — the most-cited path in the action params (decision
  note for `decision_update_section`; first entry of cited list for
  the others). When no single record is dominant, omit and let the
  skill default.
- `dry_run: false` — Evidence Trail citations are wanted; this is a
  real autonomous decision, telemetry must reflect it.
- `--from-pipeline /minder:mem:resolve-clarifications` — `caller_class:
  mechanical` accounting; resolve's session log owns the batch commit.
- `is_sensitive` — propagate `true` if any cited path resolves to a
  note / record with `is_sensitive: true` in frontmatter; defaults
  `false`.

**Verdict mapping — what each verdict does to the candidate:**

| Verdict | Confidence | New decision | Target accumulator |
|---|---|---|---|
| `aligned` | any | `auto-apply` | `auto_applied` (with `from_escalation: true`) |
| `no-match` | any | `auto-apply` | `auto_applied` (with `from_escalation: true`) |
| `no-basis` | any | stays `queue` (fail-closed; annotate «no principles loaded — the constitution could not weigh in») | normal queue |
| `violated` | ≥ 0.7 | `block-veto` (with `veto_reason` from check-decision) | `constitution_vetoed` (with `from_escalation: true`) |
| `violated` | < 0.7 | stays `queue` (annotate `**Smart_resolve reasoning:**` with the borderline verdict) | normal queue |
| `tradeoff` | any | stays `queue` (annotate with the two principles in tension) | normal queue |
| error / empty visible tree | — | stays `queue` (fail-closed) | normal queue |

`no-basis` and `no-match` look alike and route oppositely, which is the whole
reason the verdict is split. `no-match` means principles were loaded and none
applied — the constitution genuinely does not object, and promoting is the
«build precedent without bothering the owner» path. `no-basis` means none were
loaded, so nothing could have objected: reading that as approval turns an empty
constitution into blanket consent, and on a base that has not been populated
yet — every user's first weeks — it would auto-apply the entire queue. The
row above already promised fail-closed on an empty tree; before the split it
was unreachable, because check-decision returned `no-match` and this table
matched that first.

The `escalations` accumulator captures one row per check-decision
invocation regardless of outcome (the audit trail). The
`auto_applied` / `constitution_vetoed` accumulators capture only the
flipped outcomes (the action trail). Both are written to the session
log; the cross-reference is `item_ref`.

The asymmetric thresholds — promote on ANY confidence for aligned /
no-match, demote on confidence ≥ 0.7 for violated — reflect the cost
asymmetry: a wrongly-promoted aligned-no-match action is bounded
(additive scaffolding, git-revertable); a wrongly-demoted violated
action is also bounded (ends up in queue, owner sees one extra item
they would have seen without escalation anyway). The dangerous case
would be promoting a violated action on low confidence — that's why
< 0.7 violated stays in queue.

**Audit:**

- Every escalation (regardless of outcome) appends a row to the
  session's `escalations` accumulator with `{item_ref, source_lens,
  action_type, queue_reason_in, verdict, confidence, decision_out}`.
- The check-decision call itself emits to
  `_system/state/check-decision-runs.jsonl` per its own contract; the
  session log cross-references via `record_ref` plus the accumulator
  rows.
- An escalation that flipped the decision (queue → auto-apply OR queue
  → block-veto) appends the verdict reasoning as `**Escalation-resolved
  by check-decision:**` annotation on the action's provenance comment
  inside the apply target (auto-apply path) or on the CLARIFICATION row
  (block-veto path), so the owner sees explicitly «this didn't reach
  you because the constitution gave a clear verdict; here is which
  principle it cited».

**After A.3.5, the deterministic execution loop runs again, but only
on items the escalation just flipped:**

- Promoted items (verdict `aligned` / `no-match`) go through the
  `auto-apply` block from Step A.3 (`ACTION_HINT_TYPES` validation +
  handler dispatch + TOCTOU fallback). On TOCTOU `success=False`, the
  item demotes to queue with the standard «attempted auto-apply,
  validation failed» reason — the `escalations` row stays in place
  (the check-decision call still happened) and an `**Escalation
  resolved-but-toctou-failed:**` annotation is added so the owner sees
  the full trail.
- Demoted items (verdict `violated ≥ 0.7`) get the
  `**Constitution-veto:**` prefix treatment from Step A.3.
- Items left in the queue (low-confidence violated, tradeoff,
  heuristic-skipped, not-eligible) go through the queue-write block
  with `**Smart_resolve reasoning:**` annotation, plus
  `**Escalation:**` annotation naming the verdict + reason for those
  that did pass through A.3.5 without flipping.

**For each `queue` decision (post-A.3.5):** rewrite the corresponding
clarification (or synthesise a new one for hints that didn't yet exist
as clarifications) to attach the LLM's `reasoning` text under a
`**Smart_resolve reasoning:**` field. When the item passed through
A.3.5 without flipping (tradeoff / low-confidence violated /
heuristic-skipped / not-eligible), additionally attach
`**Escalation:**` with the result so the owner sees why it stayed.
Owner sees this in interactive Step 5.

**Cost / latency.** One `/minder:mem:check-decision` call per eligible queue
item. Bounded: queue items per nightly tick are typically O(1)–O(10)
in a healthy steady state; the values-touch heuristic culls further.
The Opus calls are sequential, not parallel — sequencing keeps Evidence
Trail writes serialised against the per-record `last_applied` field
without coordination overhead.

**Evidence Trail growth from autonomous citations.** Every escalation
call writes a `citation-aligned` / `citation-violated` /
`citation-tradeoff` entry into the cited principle's `## Evidence
Trail` section, regardless of whether the candidate flipped. This
grows the trail at roughly «escalations per night × 1–3 principles
per call» rate. The bloat is bounded by `/minder:mem:lint` Scan F.7 (weekly
Evidence Trail compaction), so steady-state size stays manageable.
F.4 «Most-cited principles» (monthly health metric) will reflect
auto-mode citations alongside owner-driven ones — this is desired
signal, not noise: a principle cited often by the resolver is genuinely
load-bearing on the system's autonomy. F.1 stale-detection runs on
`last_reviewed`, not `last_applied`, so auto-mode citations do not
suppress legitimate staleness signals.

### Step A.4 — Session log flush + early exit branch

1. Build a `SessionState` via `resolve_session.new_session(mode,
   trigger)` at Step A's entry. Mode is `auto` or `interactive`;
   trigger is `lint` (when `--auto-mode`) or `owner` (otherwise).
2. Throughout Steps A.1–A.3.5, accumulate `auto_applied`,
   `constitution_vetoed`, and `escalations` entries on the state
   object. The `escalations` list carries one row per
   `/minder:mem:check-decision` invocation made in A.3.5: `{item_ref,
   source_lens, action_type, queue_reason_in, verdict, confidence,
   decision_out}`. Promoted / demoted items also appear in the
   `auto_applied` / `constitution_vetoed` lists with provenance
   `from_escalation: true` so a single read of the session log shows
   both the verdict trail and the final outcome. The `escalations`
   accumulator is a new `SessionState` field — implementer adds
   `escalations: list[dict] = field(default_factory=list)` alongside
   the existing accumulators in `_system/scripts/resolve_session.py`,
   plus an `items_escalated` count in `_frontmatter` and a
   `_render_escalations` section.
3. After A.3 completes, call `resolve_session.write_session_log(state)`.
4. Move the marker, unless A.1 or A.3 failed:
   `python3 _system/scripts/lens_hints.py done`.
5. Branch on mode:
   - `--auto-mode` → release lock, exit silently. Owner sees the
     session log next time they open `_system/state/resolve-sessions/`
     or run interactive resolve. No console output beyond a one-line
     summary («auto-resolve: applied N, queued M, vetoed K»).
   - interactive → continue to Step 2 with the queue now containing
     curated + smart_resolve-annotated items. The remaining flow
     (theme menu, rounds, owner clicks) operates against this richer
     queue. Each owner decision in Step 5/6 calls
     `resolve_session.append_history` with structured precedent fields,
     and updates the same session log via `state.owner_decisions`.

**No history.jsonl writes in `--auto-mode`.** This is deliberate: the
engine never trains on engine. Only owner clicks accrete precedent.
Auto-mode applies are visible in the session log + target file
provenance, but they do not influence the next sweep's reasoning beyond
the «what's in the codebase right now» layer.

**Failure handling.** Any unhandled exception inside Step A logs to
the session accumulator's `auto_applied` list with `success=False`
shape, flushes the partial session log, and continues to the
appropriate branch (auto-mode exits; interactive continues with
remaining queue items unchanged). The next nightly tick retries —
state is forward-compatible.

---

## Step 2: Load and Parse Queue

The queue is not read whole: it can hold hundreds of questions.

```bash
python3 _system/scripts/queue_items.py list                   # the types: how many, weight, how old
python3 _system/scripts/queue_items.py list --type {type}     # its questions, the oldest first
python3 _system/scripts/queue_items.py show {id} {id} …       # the questions of this round, word for word
```

The first is enough for the menu (Steps 3 and 4). When a theme is chosen, take its list,
and `show` every question of the round before it is rendered: the one-line text of the
list is never what the owner is asked by. `list --mentions {text}` finds questions about
one note, person or role across the types. Carry the `id` of each question to Step 7.

Each question is a `### {date} — {title}` block followed by labelled fields:
`**Type:**`, `**Subject:**`, `**Source:**`, `**Action taken:**`,
`**Quote:**`, `**Context:**`, `**Uncertainty:**`, `**To resolve:**`,
optionally `**Confidence tier:**`, `**Suggested action:**`, `**Status:**`.
One without a type is listed as `(no type)`: continue best-effort, name it in the
round-close report, never delete it.

**Early exit:** zero open items → report «Очередь пуста — ничего разбирать»
and stop (release lock).

**Pre-resolve scan:** the ids `list` names as marked RESOLVED by their
producer, and any `people-backfill-pending` item while
`python3 _system/scripts/people_backfill.py status --json` reports
`done: true`. Auto-archive them silently in Step 7 without asking the owner.
Report count in the menu («3 уже-RESOLVED закрою без вопроса»).

---

## Step 3: Cluster by Type

Group remaining items by `**Type:**`. The weight of a type stands in
`_system/docs/clarifications.md → Types`: `light` five questions a round, `medium` four, `heavy`
three, one that has no row there `medium`. Two are counted differently:

- `person-cluster`: twenty questions a round — Step 5 → `### People round`;
- `role-repeated-error`, `role-repeated-degradation`: one question per role, four roles a round —
  `### One question per role` below.

A question whose Subject is `lint-…` asks about a whole class.

`--max N` overrides. Light = quick approve/dismiss; heavy = each item
demands reading + values-judgment.

### Standing questions

An item with `<!-- standing:begin -->` and `<!-- standing:end -->` in it is kept by
a program (`_system/docs/clarifications.md → Standing questions`): it is
rewritten with today's numbers and archived when its condition is gone. Therefore:

- **Never edit between the two markers.** `**Last reviewed:**`, deferrals and the
  owner's words go below the end marker, inside the item; they survive every
  refresh.
- **Answering a question about a class** (Subject `lint-…`) **does not end it.**
  Archived while the condition holds, it comes back with the next run. Say so when the
  owner picks dismiss. An answer about one pair (`dedup-surfaced`), one candidate
  (`principle-automerge-llm`) or one changed principle (`principle-drift-retro`) does end
  it, until what it is about reads differently. Write its `**Resolution-date:**`: a
  judgement made after that day asks again. `suppress-until` ends it only until its date.
- **A question about a single thing with the owner's words in it is theirs to end.**
  The program does not archive it even when the condition is gone, so check that first
  and say so.
- **An answer about one member of a list** — «this link stays as it is» — is an item
  of its own in the archive: the Type of the question, `**Subject:**` the member
  exactly as the list names it, `**Resolution-action:** suppress-until`,
  payload `date` and `reason`; nothing about it is raised before that date. The question itself stays open; the next lint run
  drops the member from it. To quiet the whole class, the Subject is the question's
  own `lint-…`.
- What the owner repairs in the base needs no answer: the list shortens by itself.

**`routine-step-skipped`.** A scheduled routine ended without proof of mandatory
steps; the item names each with what to do. Lead with what the owner loses while it
stays undone, in plain words, then offer:

- a) run the routine by hand after this session (the locks exclude it until
  then) — the item stays open, and the next complete scheduled run archives it;
- b) the same step is missing run after run — something in the setup prevents it:
  look for the cause named in the reason, record it as `fix-process`;
- c) the night does not matter: `dismiss` — a further skip raises it again.

Never mark a step as done on the owner's word: the next run proves it.

**`credential-in-notes`.** A scheduled run delivered a file that holds something of the shape
of a key; the item names the file and the rule. Never repeat the value, in the question, in a
quote or in a commit message, and do not read it out of the file for the owner. Offer:

- a) it is a live key: the owner revokes it where it was issued, and then it is taken out of the
  file — show the line with the key masked. In this order: the history keeps what was committed.
  Archive the item when both are done;
- b) it is no key, or a dead one, and the file may stay as it is: `suppress-until` with the date
  `2099-01-01` and the owner's reason. The path is not asked about again.

**`agent-lens-compatibility` with a lens id as Subject.** The lens is out of the schedule
because its last three outputs were rejected. Read the newest files of
`_system/state/agent-lens-rejected/{id}/` and their reasons in `log_agent_lens.md`, say in plain
words what the lens keeps getting wrong, then offer:

- a) leave it resting: it stays out of the schedule by itself, and nothing is lost but its
  output. `suppress-until` with a date quiets the question; dismissed, it comes back with
  the next lint;
- b) run it once by hand after this session (the locks exclude it until then):
  `/minder:mem:agent-lens --lens {id}`. One accepted run puts the lens back on schedule
  and the question closes by itself;
- c) have its prompt repaired. Who may do that depends on the clone and the lens
  (`AGENTS.md` → Which clone this is). In a user's clone a lens that came with the engine is
  never edited: draft a contribution note in `upstream-notes/` (`docs/upstream-sync.md` →
  While an engine fix is pending) and leave the lens resting meanwhile. In the
  maintainer's clone, and for a lens the user made with `/minder:mem:agent-lens-add`,
  correct its `prompt.md` — show the diff first — and then b);
- d) turn it off, in any clone and whoever made the lens: `/minder:mem:agent-lens --switch {id}
  paused` after this session, with the owner's reason. No update turns it on again.

**`process-compatibility` with a Subject `reupload:{source}/{name}`.** A recording came
again with other content. Read the original and each copy the item names, say what the new one
adds, corrects or loses, then offer:

- a) take the new copy: `/minder:mem:process --file {path of the copy}` after this session —
  give the owner that line — and archive the item with that choice as its `**Resolution:**`;
- b) it adds nothing: `dismiss`. The copy stays where it lies.

Never move, rename or delete either copy.

### One question per role

All open items of one Type (`role-repeated-error` or `role-repeated-degradation`) with one
`**Subject:**` — the role's id — are **one question**, however many ticks raised them. An
item without a Subject belongs to the role its title names. Two Types about one role stay
two questions. The menu counts questions and gives the items beside them: `role-repeated-degradation (2 roles, 55 items)`.

Render the latest item in full; of the others say only how many there are and their dates.
Then offer: repair the assignment, or pause the role, with `/minder:mem:role:edit` after this
session; lift the limit it keeps hitting; or `dismiss`.

**The answer closes them all.** Every item of the group goes to the archive in the same Step 7,
each with the same `**Resolution-action:**` (`fix-role` or `dismiss`) and the same reason in
its own `**Rationale:**`. A defer keeps them all open; its note goes into the latest.

---

## Step 4: Theme Menu

Render single screen — numbered list with weight hints and recency:

```
Очередь CLARIFICATIONS — {N} open ({M} уже-RESOLVED закрою тихо)

Темы (выбери номер):
  1. person-cluster (4)          — лёгкая · ~5 мин · самое старое 2026-04-23
  2. person-consistency (1)      — средняя · ~2 мин · 2026-04-27
  3. principle-candidate-batch (4) — тяжёлая · требует размышления · 2026-04-27
  4. content-type-canon-surfaced (3) — лёгкая · выбрать canonical content_type
  5. process-compatibility (1)    — техника · 2026-04-27

Введи номер темы (или `q` — выйти).
```

If `--theme <type>` was passed → skip menu, jump to Step 5 with that
cluster.

If owner picks `q` → release lock, exit. Pre-resolved items stay
archived (Step 7 already ran for them).

---

## Step 5: Render Round

**Reader alignment (rails, not a frame).** The owner — a human — reads
these rounds. Formulate the questions to fit how the owner takes in
information: the presentation floor in
`_system/docs/communication-baseline.md`, this owner's
presentation-delta principles (`constitution-core.md` ai-interaction),
and their working style (`SOUL.md`). Read whichever of these exist; if
one is absent, skip it silently and align on the rest — a missing file
is not an error. This shapes FORM only — wording and density within the
block structure below. It never softens a hypothesis, hides a tradeoff,
or drops an option to make a round easier to read, and it never adds a
template on top of the required blocks.

`person-cluster` is asked by name, not by item — go to `### People round` below
instead of slicing the queue.

Items of `role-repeated-*` are first gathered by role (`### One question per role`); one such
group counts as one item here.

Take the chosen cluster. Slice to batch size (heavy 3 / light 5 / `--max N`).
If cluster larger than batch → first N items by recency (oldest first —
fresh items fade later); subsequent rounds will pick up the rest.

**Smart_resolve enrichment.** Items that came through Step A's
auto-resolve sweep carry an attached `**Smart_resolve reasoning:**`
field. When rendering, surface that reasoning in the «Procedural
context» block so the owner sees why this item was queued instead of
auto-applied. If the item has matching precedents in
`_system/state/lens-resolution-history.jsonl`, list 1-3 most-similar
prior session links with a one-line summary («2026-04-15 — approved
similar hub for cross-PARA cluster, owner reasoning: tight cluster +
no overlap»). The smart_resolve LLM has already produced this; render
verbatim — do not re-reason.

**Class L items (`lens-action-proposed` / `lens-action-veto` /
`lens-action-apply-failed`) — adapted seven-block render.** Same top-
down order (essence first, then files, then context, then options),
but the blocks pivot on the proposal shape instead of a free-form
question:

```
── Q{n} ── {date} — {action_type}: {one-line proposal summary}

🧩 Суть:
{1-2 sentences: what the lens proposes, what it would change, what
the resolver concluded. For lens-action-veto, lead with the veto
reason. For lens-action-apply-failed, lead with the handler error.}

📂 Files:
{Cited paths from action params — note_a/note_b for wikilink_add,
cited_notes for hub_stub_create, cited_records for open_thread_add,
decision_note_path for decision_update_section. Owner can open them
directly.}

🧠 Procedural context:
**Source lens:** {lens-id}/{date}
**Confidence (lens self-report):** {low|medium|high}
**Smart_resolve reasoning:** {verbatim from item}
**Veto reason:** {only on lens-action-veto}
**Handler error:** {only on lens-action-apply-failed}
**Action type:** {wikilink_add|hub_stub_create|...}
**Action params:** {YAML inline rendering of params dict}

🔗 Precedent:
{0-3 lines from lens-resolution-history.jsonl on similar past
proposals + how owner decided. Empty section is OK.}

❓ Options:
  [apply]  — invoke handler now; commits the targets listed above
  [reject] — archive with `dismiss-lens-proposal` + reason
  [modify] — edit params inline (typically slug rename or alternative
             cited list), then apply
  [defer]  — push to next session
```

Class A/B items keep their original `a/b/c/d/e` options. Step 6
dispatches per item Type.

(Class L is distinct from the existing Step 9 Class C — auto-invoked-refresh
classes; different letter to avoid confusion.)

### People round

An item of the queue carries one cluster, and in converted history one cluster
is usually one mention. Answered item by item, a name the base says a hundred
times is a hundred questions about people the owner could settle in a sentence.
So this theme asks by **name**: every open mention of it is laid out at once,
split into the people it probably is, and one answer closes a whole group. The
queue items are the reminder that names wait; the round reads the state itself.

1. **Take the names.**

   ```bash
   python3 _system/scripts/people_core.py round-plan --size 20 --out {tmp-dir}
   ```

   `{tmp-dir}` lies outside the base. It returns `{"names": [{"name", "mentions",
   "clusters", "item", "prior", "file"}], "names_left", "mentions_left",
   "held_back_names"}` in the order of the queue, and writes one `name-NNN.json`
   per name with all its mentions. `item` is the open queue item of the name;
   when several are open the name also has `items`, a list of every one: an answer that
   covers their mentions closes them all. Under `historical: recurring` a name met once
   in history is held back here exactly as in the queue.
2. **Split each name into people.** Take the names in order. A long name goes to
   a sub-agent of its own, short ones are read several together; run them in
   parallel. Input: the name's file, the registry rows and profiles sharing that
   first name, and the rules M1 and M3. Output: groups — one per probable person —
   each with its candidates, what in the text makes them one person, whether this
   is somebody the registry already knows, and two or three quotes that say it
   best. A mention enters a group only when its own text supports it. Sharing the
   first name, a meeting or a project is not support: such a mention goes to the
   name's **unclear** group. A wrong member would be attached on the owner's
   word, so doubt always means unclear. Every candidate of the file lands in
   exactly one group — check the count before rendering.
3. **Fill the round.** One group is one question. Take whole names until the
   round holds 20 questions (`--max N` changes the number); a name that does
   not fit opens the next round, and the next ones that do fit take the free places.
   A name with more questions than a round holds is asked largest groups first. **Unclear groups are not asked yet:** what the owner
   says about the clear ones is exactly what may tell the unclear ones apart. Hold
   them until the pack review and tell the owner how many mentions wait there. Under
   `historical: recurring` a group of one mention waits with them unless it is somebody
   the registry already knows: the owner asked not to be questioned about people met once.
4. **Group the questions by circle** — people who come up together: a team, a
   client, family, a trip — under a plain heading, so the owner answers about one
   setting at a time. Number Q1…Qn throughout.
5. **Render each question compactly.** This block replaces the seven blocks below,
   which are built for one item with one quote:

   ```
   ── Q{n} ── {name} · {N} упоминаний · {first date} → {last date}
   🧩 {who this probably is, one or two plain sentences}
   Почему это один человек: {what in the text ties the mentions}
   💬 «{quote}» — {path} ({date})   ← two or three, verbatim
   🎯 {the proposal: a new person with this name, role and organisation, or {id}}
     a) да, как предложено
     b) это другой человек — напиши кто
     c) не помню или неважно — разовое, об этих упоминаниях больше не спрошу
     d) это не человек
     e) пропустить — вернётся в следующий раз
   ```

   «Q{n} все» prints every mention of the group; «Q{n} a, кроме 3» takes one out of
   it. Say how many mentions the question closes and how many of them it shows —
   the owner decides for the ones they do not see as well. A group that is plainly one
   person but does not say which — no surname, or somebody the registry may already
   know — has no option `a`: ask «кто это?» and name the likely person, because a
   «да» there would create a second copy of them. Show a quote that does not contain the name with its path, as something to open.
   Roles and organisations are written in the owner's language, never as codes, and
   nobody is called the only one of a name while the file or the registry holds another.
   When `prior` is not `none`, add it as `↩ раньше об этом имени: …` — a precedent,
   not an answer: the same first name may be somebody else.

**Applying a round.** Answers map onto the Class P actions with every candidate of
the group in one call: `a` → `person-create` or `person-attach`, `b` → the same for
the person the owner named, `c` → `person-dismiss (one_off)`, `d` → `person-dismiss
(not_person)`. All new profiles of the round go through the diff gate as one table
— id, name, role, organisation, number of mentions — with one confirmation. Step 2
of `person-create` (looking for the person elsewhere) waits for the pack review.

**The pack review.** After every 40 answered questions — two rounds, or the number
the owner names — and before a session that made or attached anyone ends, look at
what is left with what the answers taught the base:

1. For every person created or attached to since the last review:
   `people_core.py match --person {person-id}`, then M1 over each cluster it finds
   against the profile as it now stands. `same` → under `attach_context: auto`,
   `people_core.py attach --lock resolve --lock-token {token} --candidate {id} … --person {person-id}
   --basis context --evidence "{what in the text says so}" --by resolve`; under
   `journal`, one list the owner confirms. `E_UNDONE` → the owner has taken this
   answer back for the mention it names: leave it out and run the call for the others.
   `E_NAME_QUESTION` → the name may be somebody else's in the registry: the same, and
   the mention is asked about in the next round.
   Anything else stays open.
2. Drop the groups computed before the review and run `round-plan` again. The next
   round is split anew against the people the base now knows.
3. A name whose clear groups are all answered and that still has mentions left gets its
   one closing question, at the end of the next round. List the people met once, a
   numbered line each, then the three or four unclear quotes that give the most to go
   on, and offer: `a) завести или узнал — напиши
   номера и кто это`, `c) закрыть остальные как разовые` — recommended, because nobody will
   tell «Саша согласился» apart a year later, and the name would hold a place in the
   queue for ever — or `e) оставить открытыми`. Closing removes the invisible markers
   and not a word of the text, a new mention of that name is asked about as before, and
   `person-detach` brings any one of them back.
4. Report it: «Разобрал пачку из {N} ответов. Ещё {M} упоминаний закрылись сами:
   {person — count, …}. Осталось {names_left + names} имён, {mentions} упоминаний».
   A link the owner disagrees with is undone by `person-detach`.

Names skipped in this session are passed over until it ends: ask `round-plan` for
that many more.

### Every other type

For each item in the batch, render with the **mandatory seven blocks**.
Order matters — owner reads top-down without prior session context, so
the *essence* must come first, then files for direct access, then
procedural context, citations, and proposals.

```
── Q{n} ── {date} — {short title from the entry header}

🧩 Суть:
{1–2 plain-language sentences: what is this about, what is the problem,
what decision is being asked. No jargon, no wikilinks, no file paths.
A reader who has never seen this item should grasp the question from
this block alone. MANDATORY on every item — light or heavy.

For thread-closure: «Thread X открыт N дней; есть/нет signals что
закрылся. Решаем — закрыть или нет.»
For principle-candidate: «N кандидатов в принципы накопилось. Решаем по
каждому — accept в constitution / sharpen существующий / reject / defer.»
Для каждого показывай полную карточку (цитата-observation, hypothesis,
falsifier+alt-reading из brief_reasoning, ось-`dimension`). На **accept→новый
принцип**: если есть `dimension` — проставь `cognitive_axes: [{dimension}]`, и
если у принципа ещё НЕТ `source_quote:` — проставь `source_quote: {observation}`
(DEC-3-якорь; не перезаписывай существующий), и задай **hot-reach вопрос** «меняет
ли это как ассистент общается со мной каждый день?» → если да, взвесь `core: true`
(доезжает до актёров) или внеси рельсу в SOUL `Context for Agents`; если нет —
оставь non-core. Рефлексия
владельца по кандидату — сама сигнал: если она уточняет/противоречит принципу,
заведи её как новое наблюдение (Evidence Trail / следующий кандидат), чтобы модель
актуализировалась из его фидбека, не только из линзы.
For policy/values: «N records carry inconsistent state for {field};
решаем policy A/B/C про N.»}

📂 Files:
{Exact file paths the owner can open directly: record path, source
transcript path, any related profile / hub / view. Use repo-relative
paths. Include `:line` anchors when there is a specific line. Wikilinks
are fine ALONGSIDE paths but never instead of them.}

📍 Где это случилось:
{2–3 sentence procedural context derived from **Context:** field — when,
what meeting / call / pipeline run, what action the producer took. If
Context is absent, summarise Source path + Action taken. This is the
«timeline» block, not the «what is the problem» block — that's «Суть»
above.}

💬 Цитаты (verbatim):
{copy **Quote:** field as-is — already verbatim by item-format
contract. If Quote is `_(none — pipeline-level issue)_`, show that
literally.}

🧭 Конституция / soul:
{Render this block when there is an actual hit that strengthens the
hypothesis — not gated by Type. Procedure: scan constitution-core
(always loaded) for relevance to the item; for values-bearing items
where core has nothing or is too coarse, escalate to
query_constitution.py --compact --domains <d>. If no principle is relevant —
omit the block entirely (do not render an empty header). When
rendering: list 1–3 principles with id + 1-line statement + verdict
(aligned / violated / tradeoff / no-match) + one-line rationale tying
the item to the principle. Goal of this block is to make option `a`
more confident, not to gatekeep the resolution.}

🎯 Гипотеза:
{Skill's pre-formed proposal — what the owner most likely wants to do,
with reasoning. For thread-closure: signals fired vs not. For principle-
candidate: own assessment of whether it clears the bar. Always state
the reasoning ground; never just "I think X".}

✅ Варианты:
  {For HEAVY items (cluster weight «heavy» per Step 3 — org-structure-tension,
  principle-candidate-batch, decision-*, identity-*, semantic-drift /
  policy), each
  primary option (a/b/c) MUST include three micro-sections:}

  a) {one-line label}
     - **Что меняется:** {2–3 specifics — files, behaviour, schema, prompt}
     - **Что приносит:** {2–3 positive outcomes — clarity, correctness, perf}
     - **Риски / потери:** {1–2 things owner has to accept / things that may break}
  b) {one-line label}
     - **Что меняется:** ...
     - **Что приносит:** ...
     - **Риски / потери:** ...
  c) {one-line label}
     - ...

  {For LIGHT items (people-backfill-pending, process-compatibility, routine-step-skipped,
  content-type-canon-*, content-angle-missing): one-line options are sufficient;
  add a 1-line clarifier only when the action is non-obvious. For
  content-type-canon-surfaced, present the default canonical type + the
  alternative(s) from the item, with the note title/excerpt already in the
  Context block, so the owner picks insight vs observation (etc.) in one keystroke.}

  d) skip — оставить открытым в текущей форме (показать снова в следующий раз)
  e) defer — оставить открытым с пометкой `**Last reviewed:** {today} — deferred`
     (в постоянном вопросе — под `<!-- standing:end -->`),
     уйдёт в конец очереди при следующем выборе темы
  f) dismiss — закрыть как not-actionable, в архив с пометкой `Resolution: dismissed`

  Skip / defer / dismiss are universal options — never expanded with
  micro-sections; they have fixed semantics.
```

Always include c/d/e on every item — they are universal options. On a
`person-cluster` item, dismiss is `person-dismiss`: the item is never
archived while its candidates stay open, because lint would put the same
question back. In a people round those options are `c`–`e` of its own block.
Number questions Q1, Q2, … sequentially across the batch (not per-cluster
restart). Owner answers like:

```
Q1: a
Q2: b — собеседник Ivan Petrov, добавь как primary speaker
Q3: dismiss
Q4: skip
```

Multi-line answers per question are normal — parse loosely.

---

## Step 6: Apply Resolutions

For each answered question, classify the action:

**Class A — silent ops (no diff, just do):**
- `c` skip — no-op, item stays as-is
- `d` defer — `**Last reviewed:** {today} — deferred` at the end of
  the item block; Step 7 writes it
- `e` dismiss — Step 7 moves the item to `CLARIFICATIONS_ARCHIVE.md` with
  `**Resolution:** {today} — dismissed: {one-line owner rationale or
  "not actionable"}` appended to the block
- `a/b` for `process-compatibility`, `content-angle-missing`,
  `evidence-trail-anomaly` archival cases (no content edit needed) —
  same as dismiss but with substantive `Resolution:` text.
  `content-angle-missing` is informational at resolve time: acknowledge and
  archive — the draft-maintainer proposes the actual hook on its next run
  (the owner confirms it there, not here).

**Class B — content edits (diff-first):**
- Note frontmatter edits (`projects:`, `threads:`). The `people:`,
  `people_pending:` and `tags: person/…` entries a people decision changes,
  candidate markers, and the birth of a person go only through the people
  core — Class P
- `content_type` canonicalization (`content-type-canon-surfaced` /
  `content-type-unknown`): write the owner's chosen canonical type into the
  note's `content_type:` frontmatter and prepend an Evidence-Trail line
  (`{today}: content_type set {raw} → {chosen} (owner-resolved, A.11)`).
  `content-type-canon-reviewed` items were already applied with the default
  by lint; resolving them either confirms (archive) or overrides (rewrite to
  the owner's pick + new Evidence-Trail line).
- Hub edits (open questions, current understanding bullets)
- OPEN_THREADS.md state changes (open → resolved)
- Constitution edits — **never auto**. Principle-candidate accepts
  always render the proposed `0_constitution/{type}/{domain}/{slug}.md`
  body and ask for explicit confirm before write.

For Class B: render unified diff or new-file body, ask `[y/N]` per file.
On `y` → write. On `N` → re-prompt with the original options (a/b/c/d/e)
for that question. The diff gate is friction — but it's the only gate
where the owner can catch the skill misreading their answer.

**Class E — add an extension row (`DOMAINS.md`, `AUDIENCES.md`):**

A label of the owner's own enters a registry only here, from a
`domain-resolution` question or because the owner asks for one, and only after
a yes to that label and its purpose. Show both, and the note the label goes back
into, then run:

```bash
python3 _system/scripts/add_extension.py --base . --registry domains|audiences \
  --name <label> --purpose "<in the owner's words>" [--note <path relative to the base>]
```

`--note` is the question's `**Note:**`: the approved label returns to that note.
For a question without that line, take the note from its Context, or ask. Exit 0 →
archive the question with `Resolution-action: add-extension`, payload `{registry,
label, note}`. Exit 1 → the label is taken or misspelt: say which, offer the
spelling the registry allows, and ask again. Exit 2 → the table or the note cannot
be read or written: say what the program said, the files it left changed included,
change nothing, leave the question open.
Declined → `dismiss` with the reason; the note keeps the labels it has.
Never write a row by hand, and never change one that is there.

**Class L — lens-proposal apply (Step A residue, owner-driven):**

Lens-action items routed to queue by Step A's smart_resolve sweep
(Type ∈ {`lens-action-proposed`, `lens-action-veto`,
`lens-action-apply-failed`}; underlying `**Action type:**` ∈
`ACTION_HINT_TYPES`) render with options `[apply] / [reject] /
[modify] / [defer]`.

- `apply` → invoke
  `lens_action_handlers.APPLIERS[action_type](action_params,
  source_lens, base)` directly — the same code path Step A.3 uses for
  auto-apply. On `success=True`, archive the clarification with
  `Resolution-action: apply-lens-proposal`, payload
  `{action_type, targets: handler.targets, from_lens, owner_modified: false}`.
  On handler failure inside apply, demote to deferred (do NOT archive).
- `reject` → archive with `Resolution-action: dismiss-lens-proposal`,
  payload `{reason: "constitution-conflict | not-actionable |
  wrong-target | low-quality | <free-form>"}`. The reason text feeds
  the next sweep's precedent grounding via history.jsonl.
- `modify` → render the proposed params, ask owner for an inline
  edit (typically slug rename, alternative cited_notes set), then
  call the applier with the modified params. Archive with
  `apply-lens-proposal` payload `{owner_modified: true}` so future
  precedent matching knows the LLM's params were not exactly what
  the owner approved.
- `defer` → same as Class A defer (append `**Last reviewed:** {today}
   — deferred` line, item stays in queue).

For `lens-action-veto` items the default option is `reject` (resolver
already concluded constitution conflict), but `apply` remains
available — owner override path is editing
`_system/state/insights-config.yaml::classes` to `auto` for the
class_key, then re-running auto-mode. Direct interactive `apply` of
a veto'd item is also valid (owner judgement supersedes resolver).

**On every owner click for a Class L item (apply / reject / modify):**

1. Append a row to `_system/state/lens-resolution-history.jsonl` via
   `resolve_session.append_history()` with the canonical schema:
   `ts`, `session_ref` (current session log path), `class_key` (via
   `resolve_session.class_key(lens_id, action_type, confidence)`),
   `decision`, `proposal_summary` (1-line), `applied_target` (when
   applicable), `salient_features` (carried forward from Step A.2),
   `owner_comment` (free text), `inferred_pattern` (LLM post-decision
   call — see below).
2. Append the human-readable narrative to the in-memory session state
   `state.owner_decisions` for the session log flush.
3. **Inferred-pattern post-call.** A small Haiku-grade LLM call takes
   the proposal + salient_features + decision + (optional)
   owner_comment and produces a 1-2 sentence reasoning hypothesis:
   *«Owner approves hub creation when cluster has tight thematic
   overlap, span >2 months, no existing hub overlap.»* This becomes
   input for future smart_resolve precedent matching. Stored in the
   history row's `inferred_pattern` field. ~5s, ~50 tokens output.
4. **Auto-apply traces (Step A.3) do NOT write here.** The history
   layer accretes precedent only from owner clicks, never from engine-
   approved actions. This keeps the precedent corpus owner-grounded.

When the session ends (Step 9.4), `resolve_session.write_session_log`
overwrites the markdown session file with the final accumulated state
(auto-applied + vetoed + owner_decisions). The file is sensitive
(captures conversational reasoning) — `is_sensitive: true` by default,
`audience_tags: []`, `origin: personal`.

**Class P — people (interactive-only, through the people core):**

Resolves `person-cluster`, `person-consistency` and `people-backfill-pending`
items, and a `person-detach` the owner asks for with no item. The model of the
lifecycle — candidates, decisions, the rule lint creates a person by — is
`_system/docs/people.md`; the judgments named
M1 and M2 below are `.claude/skills/minder-mem-person-add/SKILL.md`
→ `## Model specification`.

**Interactive only.** Under `--auto-mode` these items are left in the queue
untouched; under `--dry-run` the round renders the commands it would run and
calls none of them.

**Every write is one `people_core.py` call** under this skill's lock:
`--lock resolve --lock-token {token}`, and `--by resolve` wherever the operation takes `--by`. The
core records the decision first, then applies its edits to the notes, the
registry and the profiles, and runs `recount` — the skill never edits those
surfaces itself and never writes `people-resolutions.jsonl` or
`people-candidates.jsonl`. Pass `--candidate` once per candidate. Read
`python3 _system/scripts/people_core.py state --json` right before each call;
a candidate that is no longer open is reported as already decided and left
alone. Exit codes: `0` done (a `{"noop": true}` result is done too); `4`
(`E_STATE_CHANGED`) — the state moved under the round: re-read it, re-render
the question, never retry blindly; `6` — the core refused and wrote nothing:
show the error code and its message to the owner and take a new answer.
Every decision id the core prints goes into the resolution payload.

**`person-cluster` actions** (payloads: the canonical
`_system/docs/clarifications.md → Resolution-action vocabulary`):

- **`person-create`** — M2 over every occurrence of the chosen candidates
  gives `name`, `role`, `org`, `origin`, `is_sensitive` and the `## Контекст`
  text; the `id` follows `_system/docs/people.md → Person id`. Render them through the Class B diff gate and take the
  owner's corrections. Then:
  1. Write the `## Контекст` text to a temporary file outside the base and run
     `people_core.py create --lock resolve --lock-token {token} --candidate {id} … --id {person-id}
     --name "{name}" [--role {role}] [--org {org}] --origin {origin}
     --is-sensitive {true|false} --context-file {tmp} --basis owner --by resolve`;
     delete the temporary file afterwards. `E_ID_TAKEN` → ask for another id.
     `E_CONFLICT` → show the listed conflicts (a namesake, a near surname) and
     repeat with `--accept-conflicts` only on the owner's explicit yes.
  2. In a people round this step is the pack review (Step 5 → `### People
     round`); outside one — a person made from a `person-consistency` item or on
     the owner's word — do it now. `people_core.py match --person {person-id}`
     lists other open clusters that may be the same person. For each, M1 over its occurrences against
     the new profile. Show every cluster with its fragments and the M1 verdict
     with evidence — `same` first, then `unknown`, then `different`, marked as
     such. A cluster whose occurrences name `{person-id}` in `exclude_ids` is
     shown as excluded and not offered. Ask which are this person.
  3. For the ones the owner confirms: `people_core.py attach --lock resolve --lock-token {token}
     --candidate {id} … --person {person-id} --basis owner --by resolve`.
- **`person-attach → {person-id}`** — for every candidate of the item, or the
  ones the owner chose: `people_core.py attach --lock resolve --lock-token {token} --candidate {id}
  … --person {person-id} --basis owner --by resolve`. `E_EXCLUDED` → an
  occurrence's text rules this person out; show which and ask again. A person with a
  registry row and no profile gets one from the row in the same decision.
  `E_PROFILE_ARCHIVED` → the profile lies in the archive (`path` in the answer) while
  the person is live: tell the owner, move the file back to
  `3_resources/people/{person-id}.md` on their yes, and repeat.
- **`person-dismiss (one_off | not_person)`** — `people_core.py dismiss --lock
  resolve --lock-token {token} --candidate {id} … --reason {one_off|not_person} --by resolve`. The
  reason is the one the owner chose in the round. The
  markers return to plain text. The owner's reason also goes into the
  archived item's `**Rationale:**` (Archive Contract enforcement below).
- **`person-split`** — the owner divides the fragments into groups. Read the
  cluster's live links from `state --json`; for every link whose two ends fall
  in different groups run `people_core.py unlink --lock resolve --lock-token {token} --candidate
  {a} --target {b} --by resolve --role-conflict {value the link carries}`; for
  every candidate of a group not yet connected to its group run
  `people_core.py link --lock resolve --lock-token {token} --candidate {a} --target {b} --by resolve
  --role-conflict {true|false}`, `true` when the two occurrences' roles
  contradict (M3). Then each group takes one of the three actions above, or
  stays open.
- **`person-correct`** — takes single places away from a mention, linked or still
  open, and leaves the rest of it as it is. The owner names a place, with or without an
  item («в этой строке другой Саша»). Show the line and who it links now; for the
  places the owner confirms write
  `[{"candidate_id": "{id}", "places": [{"path": "{note}", "line": {1-based}, "n": {which one of this candidate on the line, only when there are several}, "person": "{the id it names, omitted when nobody known}"}]}]`
  to a file and run `people_core.py correct --lock resolve --lock-token {token} --by resolve
  --json-file {file}`. `refused` names what was left as it was:
  `E_NOTHING_LEFT` — no place would stay with the person, so the whole answer is
  wrong and `person-detach` is the action; `E_PLACE_INVALID` — the line moved,
  read it again.
- **`person-detach`** — reverses a candidate's last `attach`, `create` or
  `dismiss`. The owner names a candidate, a note or a person, with or without
  an item («это не тот Саша в заметке X»); find the matching candidates in
  `state --json`, show each fragment and its decision, and for each one the
  owner confirms run `people_core.py detach --lock resolve --lock-token {token} --candidate {id}
  --by resolve`. The candidate is open again and returns as a `person-cluster`
  item after the next lint. No run gives it the undone answer again; the owner
  may, with `--basis owner`. `E_NOTHING_TO_DETACH`, `E_FORGOTTEN`,
  `E_EDIT_DRIFT` → report; nothing changed. Detaching a `create` leaves the
  person in the registry.

**When the item is archived.** A `person-cluster` item is archived in Step 7
only once its `**Subject:**` candidate is no longer open — the action covered
it — with `Resolution-action` and payload as above. When the owner decided
some candidates but not the Subject, the item stays open with a `**Last
reviewed:** {today} — partially decided` line; the next lint rewrites it for
what is left. The universal dismiss on a `person-cluster` item is
`person-dismiss`.

**`person-consistency`** — the item names one class `people_core.py check`
found and its addresses. For each address show the candidate's decisions and
fragments (`state --json`), the owner picks the correct decision, and it is
applied as `person-detach`, `person-correct`, `person-attach` or `person-dismiss`
above. `marker-on-namesake` — another person's surname stands right after the name:
show the line, propose `person-correct` with the person that surname names. A
`decision-drift` whose link is gone from the note was taken back by hand:
propose `person-detach`, which records it. Archive
the item when every address is decided; addresses left undecided keep it open.

**`people-backfill-pending`** — history from before the people lifecycle is
not converted. On the owner's go-ahead, append `**Last reviewed:** {today} —
backfill run requested` and count `people_backfill_requested++`; Step 9.3a runs
`/minder:mem:lint --people-backfill`, which cannot run while this skill holds its
lock. The item is archived by a later session's pre-resolve scan once
`python3 _system/scripts/people_backfill.py status --json` reports `done: true`.

**Class I — identity change (interactive-only):**

Two actions, `entity-retire` and `entity-reclassify`, resolve
the `identity-*` family and identity-bearing `project-identity` items, and an
owner's request to forget a person. Per
`_system/docs/lifecycle.md → Identity Contract` this skill is the declared
obligee when an identifier stops being valid. It writes the retirement rows of
`1_projects/PROJECTS.md` and of `3_resources/people/PEOPLE.md` `## Removed` itself,
with one exception: the row of a `forget` is written by `people_core.py forget` as
part of the one operation below, and a row written beside that operation would be a
person retired without the decision that retires them.

**Never runs under `--auto-mode`.** Identity is an owner decision
(`ENGINE_DOCTRINE` §3.6). Step A neither auto-applies nor escalates these
items: `entity-retire` / `entity-reclassify` are not in `ACTION_HINT_TYPES`,
so the sweep can only leave them in the queue for an interactive session.
Also skipped under `--dry-run` — the migration and its completion gate write.

**I.1 — kind and successor, declared not inferred.**

| Kind | Action | Successor | What the owner must supply |
|---|---|---|---|
| merge | `entity-retire` | required | the surviving identifier |
| rename | `entity-retire` | required | the new identifier |
| split | `entity-retire` | two or more required | every identifier the old one became |
| reclassify | `entity-reclassify` | not applicable | the target category (project → trajectory, person-row → organization) |
| void | `entity-retire` | forbidden | nothing — references freeze where they stand |
| forget | `entity-retire` | forbidden | the person to forget and a reason — the person is real but not tracked; references are unlinked to their label or to the registry name. People registry only |

Refuse the action when the owner's answer does not determine the kind, or
determines a kind whose successor rule it violates (a merge with no successor,
a void or forget naming one, a split naming one, a forget of a project or of the
owner). Re-prompt with the six kinds; never
infer the kind from the item text or from the registry's current wording.

**Every named successor is checked before I.2 writes anything.** It must be an
identifier of the same registry, present in it, and **live** — not itself
retired, not void. A successor that fails any of the three is refused with the
reason named, and the owner is asked for another: per Identity Contract
Successor integrity this is what keeps a retirement from aiming at the dead and
makes a cycle unreachable through this path. When the owner names an identifier
that is itself retired, offer its terminal live successor as the candidate
rather than accepting the hop.

**`forget` runs as one core operation instead of I.2–I.5.** The profile it
deletes cannot be restored by `detach` — only from git — so confirm with the
owner explicitly, naming the person and the number of notes that mention
them, before running:

```bash
python3 _system/scripts/people_core.py forget --lock resolve --lock-token {token} --person {person-id} --reason "{reason}"
```

The core computes every edit — link markup unlinked, the id removed from
`people:` and `tags:`, the row moved to `## Removed` with kind `forget`, the
profile deleted — proves them on a copy of the base with the per-identity
gate, and only then writes the summary decision and the edits, runs the gate
against the base with its record, and runs `recount`.

- **Exit 0** → the person is gone from every live surface. `derived_pending`
  in the result lists the files that still name them and are rebuilt rather
  than edited — `_system/TASKS.md`, `_system/CALENDAR.md`, `_system/views/…`.
  When it is not empty, say so to the owner in one sentence («their id is still
  in the task list until the next rebuild») and `registry_writes++` so Step 9.3
  runs `/minder:mem:maintain`. Silence there reads as «it is done», and the
  owner meets the person they just forgot in tomorrow's tasks. Then archive the
  item (or record the resolution, when the owner asked with no item) with
  `Resolution-action: entity-retire`, payload
  `{registry, entity_id, kind: forget, date, gate}`, where `gate` is `ts`,
  `command`, `exit_code` and `residue_count` copied out of the `gate` the core
  printed — the gate of the summary decision it wrote. `registry_writes++`.
- **Exit 6** → nothing was written. `E_RESIDUE`: the edits would leave
  references to the person; show the gate output and leave the item open with
  it in `**To resolve:**`. `E_OWNER`: the owner of the base cannot be
  forgotten.

**I.2 — registry row (provisional until I.5).** Write the retirement /
reclassification row per Archive Contract Form B, carrying kind, successor and
date in the declared columns of that registry's retirement section
(`## Retired Identifiers` in PROJECTS.md, `## Removed` in PEOPLE.md). A person's
`forget` is the exception: `people_core.py forget` replaces I.2–I.5 entirely (above).
The row goes first because `identity_audit.py` resolves «what counts as
residue» against the registry — before the row exists the scan has nothing to
report, so the row and the migration are one unit of work, not two.

**I.3 — migrate live surfaces off the audit's work list.** Run
`python3 _system/scripts/identity_audit.py --report --json` and take the
`findings` for this identity. Each finding carries `surface`, `surface_class`,
`action`, `current`, `target` — dispatch on `action`:

| `action` | Surfaces | How it is applied |
|---|---|---|
| `migrate` / `demote` | membership field | silent-safe — exact-token rewrite, report counts in the round-close report |
| `migrate` / `renamespace` | namespaced tag | silent-safe — same |
| `repoint` | wikilink | **owner-reviewed** — render the diff per the Class B gate; a repointed link changes prose the owner wrote, and a sentence true of the old identifier is often false of the successor |
| `relocate` | node card, node container, hub | **owner-reviewed, one confirmation per node** — a node moves by what it contains, not by its name, and the move is irreversible |
| `regenerate` | anything with `surface_class: derived` | never edited here — I.4 |

In a record body, link markup (`[[id…]]`, `**@id**`) and candidate markers
are live surfaces and are dispatched by their `action` like any other; the
prose around them is never edited.

Matching is exact identifier equality on every surface; a longer identifier
containing the retired one is a different identity and is left alone. A `void`
kind migrates nothing — its references freeze and the audit excludes them. A
`split` kind migrates nothing automatically: each of its
`identity-split-undecided` findings is put to the owner as a choice among the
declared successors, one surface at a time, and applied per the row its chosen
action falls under above. Residue clears by his decisions, not by a template.

**People — what moves besides the references.** Under the resolve lock, for a
`merge` or a `rename`:

1. Every line of the old profile's `## Упоминания` moves to the same section of the
   successor's profile and leaves the old one. A line with a `<!--cand:…-->` marker
   moves always, even when the successor has a line for the same note: the journal
   looks for that very line there from now on, and `check` reports a marker left in
   the archived file as `state-form-mismatch`. A line without a marker is dropped
   instead when the successor already has one for the same note.
2. The old `Name` and every item of the old `aliases:` are added to the successor's
   `aliases:` — otherwise the same mishearing comes back tomorrow as a stranger.
3. The rest of the old profile is the owner's text. On a `rename` the file moves to
   the new identifier with its `id`, `name` and heading; on a `merge` show what it
   says beyond the successor's profile, move what the owner keeps, and send the file
   to `4_archive/people/` with its Archive Note (Form A) and without its
   `person/{old-id}` tag, which the gate counts as residue there too.
4. The old row leaves `## People` / `## Stale People`: on a `rename` it becomes the
   row of the new identifier.
5. `python3 _system/scripts/people_core.py recount --lock resolve --lock-token {token}`, then
   `python3 _system/scripts/people_core.py check --scope all`. A `decision-drift`,
   `decision-not-applied` or `state-form-mismatch` that was not there before the
   change is a surface step 1 or I.3 missed: finish it before the gate.

A `split` goes note by note: the owner names the successor of each note, and its
`people:` item, tag, links and profile line move together.

**I.4 — derived surfaces are queued, not edited.** Findings with
`surface_class: derived` are left untouched and `registry_writes++` — Step 9.3
runs `/minder:mem:maintain`, which rebuilds them. Hand-editing a derived surface is
undone by the next rebuild.

**I.5 — completion gate (per identity, recorded).** Run exactly:

```bash
python3 _system/scripts/identity_gate.py --identity {entity-id}
```

`identity_gate.py` holds no opinion of its own: it shells `identity_audit.py`
with `--report --json --fail-on-residue --identity {entity-id}` and passes that
exit code straight through. What it adds is the record — one append-only line in
`_system/state/identity-gate.jsonl` naming the command, the exit code, the
residue count and the commit it ran against, and the same line on stdout. That
line is the difference between a proof and a claim: without it the number in the
resolution is something the writer said about its own work, and afterwards
nothing can tell an honest run from a remembered one.

`--identity` is what makes this gate about **this** change: it restricts the
report, the residue count and the exit code to that identifier's buckets and
drops every other identity's findings from the output entirely, so an unrelated
dirty identity can neither fail this change nor be mistaken for its work list.
Exit codes: `0` — zero live residue for this identity; `2` — live residue
remains; `1` — the identifier is unknown to every registry, or the scan could
not run. **Exit 1 is a failure, never a pass.** Its ordinary causes are a
mistyped id and a registry row that never landed, and a gate that reads
«unknown» as «clean» closes the change against nothing.

Copy `ts`, `command`, `exit_code` and `residue_count` **out of the JSON line the
gate printed** into the resolution as `gate: {ts, command, exit_code,
residue_count}` — never from memory, and never `--no-record` here. `ts` is what
lets `/minder:mem:lint` A.8 (`identity-gate-unproven`) match the archived resolution against the log line
rather than against a number that appeared in a payload. Identity Contract
Obligation 4 makes this recorded scan part of the resolution; a resolution
archived without it is unproven.

- **Exit 0** → the row is final. Archive the item with `Resolution-action:
  entity-retire`, payload `{registry, entity_id, kind, successor | successors,
  date, gate, surfaces_migrated: {field: N, tag: N, wikilink: N, node: N}}` —
  or `entity-reclassify`, payload `{registry, entity_id, from_category,
  to_category, date, gate, surfaces_migrated: {...}}`.
- **Exit 2 or exit 1** → the change is not finalised. All four of the
  following, none optional:
  1. Do **not** archive the item and do not write a `Resolution-action` for it.
     The item left open **is** the refusal — it returns in the next session and
     in tonight's lint.
  2. Rewrite its `**To resolve:**` with the remaining findings copied out of
     the JSON — `surface`, path, `current`, `target`, one line each. On exit 1,
     write instead which identifier was queried and that no registry holds it.
  3. Leave every file written in I.2–I.3 in the working tree, untouched.
     **Nothing is reverted.** The migration already done is correct work; a
     `git checkout --` over a path list reconstructed from the session's own
     memory destroys more than it restores; and the registry row has to stay,
     because without it the scan cannot tell residue from an ordinary
     reference. An unfinished identity change is visible and resumable; a
     half-reverted one is neither.
  4. Report the dirty paths and the exact command above in the round-close, so
     the owner re-runs it himself and sees the same number. Step 9.4's save
     reminder names the unfinished change by id.

Honesty about what this gate is: the refusal binds because the failing branch
is the cheap one — nothing to undo, nothing to reconstruct — and because it is
not the last check. The same audit runs unattended in tonight's A.8 over the
same base and re-raises every surface still naming the identifier, whatever
this session recorded; A.8 (`identity-gate-unproven`) separately catches a resolution archived without
its gate line. A claim of zero residue costs a re-raised item tomorrow, under
the id of the resolution that made it.

`entity-reclassify` runs the same five sub-steps; its I.1 takes a target
category instead of a successor, and its I.5 gate demands the same zero live
residue for the same identity — the identity is alive, so what has to be gone
is every surface still carrying the old category's namespace.

**Archive Contract enforcement (cross-cutting, applies to any Class A or Class B action whose effect is archival):**

Per `_system/docs/lifecycle.md → Archive Contract`, every archival event MUST carry a reason captured **with the entity**. When applying the actions below, the skill is responsible for writing the contract-required field in the same atomic operation as the archival flag. Skipping the field is a contract violation; a follow-up `/minder:mem:lint` Archive-contract scan will surface it as `archive-note-missing` / `archive-reason-missing` CLARIFICATION.

What each answer has to write is `lifecycle.md → Form by entity shape`. Here in addition:

- `archive-hub` — move the hub from `5_meta/mocs/` to `4_archive/` per `target_path`, with
  `## Archive Note`, `status: archived` and `archived_at` in the same write.
- `merge-notes` — once its content, links and open tasks are in the note kept,
  `python3 _system/scripts/archive_duplicate.py --note {path} --into {kept path} --by resolve --lock-token {token}`
  gives the note merged away its Archive Note and moves it to `4_archive/`; a reason the owner gave goes in
  `--reason`. Do not delete it.
- `entity-retire` — the row in the registry's retirement section lands together with the move of
  the live places; a row without it is caught by the I.5 gate. For a person `people_core.py forget`
  writes the row. `entity-reclassify` archives nothing.

For all other Resolution-actions whose effect is non-archival (promotion, refresh, restructure), no Archive Contract write is required.

**Class C — auto-invoked refresh (Step 9):**

Some resolutions invalidate derived views or registries. Track which
classes of writes happened during the session (counters, not file lists):

| Counter | Incremented by | Triggers in Step 9 |
|---|---|---|
| `constitution_writes` | principle-candidate accept (new file under `0_constitution/{type}/{domain}/`) | `/minder:mem:regen-constitution` |
| `registry_writes` | Class P decisions (`person-create`, `person-attach`, `person-dismiss`, `person-detach`, `person-correct` — registry rows, profiles and `people:` frontmatter through the core), Class I `forget`, project-identity (PROJECTS.md), identity change (Class I — registry row + every migrated live surface), thread-closure (OPEN_THREADS.md), hub edits (`5_meta/mocs/`), `content_type` canonicalization (A.11 note frontmatter) | `/minder:mem:maintain` |
| `people_backfill_requested` | `people-backfill-pending` go-ahead (Class P) | `/minder:mem:lint --people-backfill` (Step 9.3a) |

These are surfaced + acted on by Step 9. The skill no longer leaves
them as text suggestions in the round-close report.

### Inline extraction evaluation (parallel to resolution)

While processing each owner answer to apply its resolution above, the
skill ALSO evaluates whether the answer carries durable knowledge worth
capturing as a separate artefact. This evaluation runs in the same
processing pass as the resolution itself — no separate LLM call, no
pre-filter on word count. The running model has the answer fully
in-context already; extraction is a parallel output of the same
understanding.

**Skip extraction evaluation entirely (no per-answer work at all) when
ANY of:**
- `--no-extraction` flag is set on the run (owner opted out for the
  whole session — no point evaluating answers Step 6.5 won't show).
- `--auto-mode` is set (no owner conversation to extract from).
- `--dry-run` is set (no writes happen anyway).

**Otherwise, skip extraction for an individual answer when ANY of:**
- Owner gave a pure letter answer (`a`, `b`, `c`, `d`, `e`, `f`) with
  no accompanying explanation.
- Owner gave a `skip` / `defer` / `dismiss` with no rationale.
- Answer is ≤ ~10 words of purely procedural content («сделаю на
  следующей неделе», «не получилось добраться»).
- Owner explicitly opted out in the answer («не сохраняй», «не надо
  фиксировать», «just for context», «забудь это»).

**Otherwise evaluate as candidate for ONE of three classes:**

| Class | What it captures | Target |
|---|---|---|
| `knowledge-note` | Architectural / organizational / decision / factual content that exceeds what fits in the Resolution text — explanations of how systems work, why a choice was made, status updates, niche-research conclusions | One file in `_sources/inbox/resolve-clarifications/` (Step 6.5); `/minder:mem:process` turns it into a record and knowledge notes |
| `soul-update` | Identity / Focus / Active Goals / Values shift the owner just declared («не делаю X», «теперь focus Y», «убираю Z как направление») | `_system/SOUL.md` targeted edit |
| `people-update` | Factual update about an **existing** person — role change, org transition, relationship status change, biographical fact («Петя теперь в team B», «Маша вышла замуж»). NEW person mentions are never handled by this class — they become candidates and reach the owner as `person-cluster` items. | `3_resources/people/{id}.md` profile body edits and/or `PEOPLE.md` row updates (`Role`, `Org` columns). NEVER creates a new profile file or registry row. |

**Do NOT propose:**
- `principle-candidate` — handled by the global `constitution-capture`
  hook in CLAUDE.md (fires on triggers (a)/(b)/(c)/(d) during any
  Claude conversation). Step 6.5 transparency line reports hook fires
  for owner visibility but does not duplicate the capture path.
- `hub-context-update` — hub edits flow through `/minder:mem:maintain` Step 4
  linkage and lens action hints. Step 6.5 staying out of hub-write
  territory keeps the linkage layer single-source.

**Anti-dedup before proposing.** For each tentative proposal:
- If the same information is already written (Resolution text in
  CLARIFICATIONS_ARCHIVE, thread `Resolution:` field, Class B file
  edit, a file in `_sources/inbox/resolve-clarifications/`) → drop, no
  proposal.

**Confidence floor: 0.6.** If extraction confidence is below 0.6, drop.
Owner declines via `n` on diff are cheap; missing a capture is
expensive — tilt toward proposing, not toward holding back.

**Independence from resolution outcome.** Evaluation considers the
answer text only, not which resolution action was finally executed.
A rich `defer` answer with substantive content still produces
proposals; a one-letter `apply` answer to a Class L item produces
none.

**Output template — MANDATORY structure in Step 6.** Even when no
extractions are proposed, the resolution output includes the
`## Extraction proposals` section explicitly. Format:

```
## Resolutions applied
- Q1: {resolution-action} → {target / file touched}
- Q2: ...
- ...

## Extraction proposals
- Q1: {class} — draft path: {path}; confidence: 0.X; one-line суть
- Q3: {class} + {class}  (multiple proposals for one Q ok)
- Q2, Q4: (none — purely procedural / already-captured / opt-out)
```

The empty-section case is written as `(none — all Qs procedural or
already-captured)` rather than omitting the section. This is a
force-function: future model invocations cannot silently forget the
extraction pass; the spec demands the section appears.

Accumulate proposals into in-memory `extracted_artefact_proposals[]`
for Step 6.5 batch UI.

---

## Step 6.5: Extraction Batch — Present and Apply

**Runs strictly before Step 7 archive.** If owner is interrupted
mid-6.5, CLARIFICATIONS items are still in `## Open Items`; resume
re-renders the round, Step 6 re-evaluates, anti-dedup catches
artefacts already written. State stays recoverable.

**Skip Step 6.5 entirely when:**
- `--auto-mode` flag is set (auto-mode has no owner conversation to
  extract from).
- `--no-extraction` flag is set (owner opted out for the session).
- `--dry-run` flag is set (preview-only sessions don't write).
- `extracted_artefact_proposals[]` is empty (silent no-op, no UI
  noise).

**Transparency line (optional, only when N>0).** Before showing the
proposal batch, check `_system/state/principle-candidates.jsonl` for
entries appended since the round started (by mtime / line count
delta). If N>0, print:

```
ℹ Constitution-capture hook fired N× during round →
  {1-line hypothesis per entry}
  Will surface in next /minder:mem:lint F.3 weekly aggregation.
```

When N=0, omit the line entirely. The line is FYI only — no owner
action expected.

**Batch UI.**

```
💡 Knowledge extraction — N предложений зафиксировать:

  1. Q{n} → {class}  (conf 0.X)
     📂 {target path}
     🧩 {1-2 sentence суть of what the artefact captures}
     People: {person-ids if relevant}

  2. Q{n} → {class}  (conf 0.X)
     ...

Какие применить? (y all / n / список номеров «1 3» / per item «1y 2n 3m»)
```

**Per-item handling.**

| Owner input | Action |
|---|---|
| `y` (whole batch) or `1,2,3` (numbers) | For each selected: enter Class B diff gate → owner confirms diff → write file → append entry to `extracted_artefacts[]` log with `decision: approved`. On diff-stage `N` → drop without retry, log `decision: declined_at_diff` |
| `n` (whole batch) | Drop all proposals, log each as `decision: declined` |
| `{n}m` (modify one item) | Owner provides 1-line edit instruction (e.g. «оставь только вывод, без хронологии»). Re-draft in place → re-show updated proposal in same batch (next iteration). Further `m` allowed once; second `n` drops |
| Mixed (`1y 2n 3m`) | Process each per its letter |

**No recursive sub-menus.** `m` is bounded — owner gives one-line
edit, skill re-drafts once, re-presents. If still wrong → `n` drop.
Owner can always recreate artefact manually if a complex case needs
attention.

**`knowledge-note` is an inbox file.** One flat file
`_sources/inbox/resolve-clarifications/YYYY-MM-DDTHH-MM-SSZ-{slug}.md`, named by
the UTC moment it is written. Body: the clarification's question,
then the approved knowledge in the owner's words. When
`resolve-clarifications` has no row in `## Active Sources` or
`## Reserved Sources` of `_system/registries/SOURCES.md`, write no file:
append an `extraction-source-missing` item to `CLARIFICATIONS.md` →
`## Open Items` carrying the approved text verbatim, and log
`decision: source_missing`.

**Atomicity ordering per approved item.**
1. Class B diff render.
2. Owner confirms `[y/N]`.
3. Write file to disk (inbox file / SOUL edit / people update).
4. Append entry to `extracted_artefacts[]` accumulator.
5. Proceed to next item.

A crash between (3) and (4) leaves the artefact on disk without a log
entry — recoverable (file is the truth; log is the audit). A crash
between (1) and (3) leaves nothing on disk. The ordering guarantees
no «log says written but file missing» state.

**Counter tracking for Step 9 refresh.**

Step 6.5 writes feed into Class C counters from Step 6:
- `soul-update` → no counter (SOUL is read directly by other skills;
  not a derived view)
- `people-update` → `registry_writes++` (PEOPLE.md changed → INDEX
  surfaces the row delta on regen)

Step 9.3 then runs `/minder:mem:maintain` as usual when counter > 0.

---

## Step 7: Archive and Clean

Write the answers of the round as a JSON list to `.scheduler-state/tmp/resolve-answers.json`
at the root of the repository, and hand it over:

```bash
python3 _system/scripts/queue_items.py answer --file ../.scheduler-state/tmp/resolve-answers.json \
  --reviewed "resolve session: closed N, deferred M, dismissed K, skipped S"
```

One entry for each question: `{"id": "…", "lines": "…", "archive": true}`.

- Resolved, dismissed and pre-resolved ones: `"archive": true`; `lines` holds the
  `**Resolution:**` line and the fields of the answer
  (`_system/docs/clarifications.md → CLARIFICATIONS format`).
- Deferred ones: `"archive": false`; `lines` is the `**Last reviewed:** {today} — deferred` line.
- Skipped ones have no entry.

The program moves each question word for word to `CLARIFICATIONS_ARCHIVE.md` under
`## Archived {today} (resolve session)` and appends the lines. It writes the archive first
and replaces each file whole, so neither is ever half-written and nothing has to be
restored. Exit 1 → it says what is wrong: correct the file and call it again. Never repair
the queue by returning it to an earlier commit: that also throws away what this session,
or the owner, wrote there since.

---

## Step 8: Round Close + Continue

Per-round report (printed after Step 7 each round, BEFORE Step 9):

```
Раунд закрыт — тема: {type}

  ✅ Закрыто: {N}     {one-line list of what got resolved}
  ⏸  Deferred: {M}    {short list}
  ⏭  Skip: {S}        {short list}
  🗑  Dismiss: {K}    {short list}
  🔁 Pre-resolved: {auto}

Осталось в очереди: {remaining} items в {remaining-themes} темах.

{If --continue passed: jump to Step 4 with refreshed counts.}
{Else: «Запустить ещё круг? — `y` или укажи тему: …». Wait for owner.}
```

When the owner declines further rounds (or queue empties) → proceed to
Step 9. Lock is held through Step 9 and released at the end.

---

## Step 9: Post-resolution refresh + save reminder

Always runs after the rounds end (even pure defer/skip/dismiss sessions
leave CLARIFICATIONS.md / ARCHIVE.md dirty and need a save reminder).
Sub-steps gate independently on what actually happened.

### 9.1 — People check, then release lock

Run, still under the lock:

```bash
python3 _system/scripts/people_core.py check --scope all --json
```

Tell the owner the classes it reports in one line each — class and count
(for example `registry-row-without-provenance: 1`). It is read-only and
fixes nothing; nightly lint turns the classes into items.

Then release the lock (Concurrency Lock) before any Step 9.2 / 9.3 / 9.3a invocation
and before printing the save reminder. Two reasons:
- `/minder:mem:save` asks who holds the base and refuses while this lock does —
  the owner running save next would hit a confusing abort.
- Cleanliness — the session's writes are committed in CLARIFICATIONS.md
  by Step 7 already; the lock has no further purpose.

The order is load-bearing for 9.3 and 9.3a as well: `/minder:mem:maintain` and
`/minder:mem:lint` take a lock of their own and are refused while this one is held.

### 9.2 — Constitution refresh

Fires only if `constitution_writes > 0` and `--no-refresh` not passed.
- Print: «Записал N новых принципов — обновляю constitution-core view…»
- Invoke `/minder:mem:regen-constitution` inline.
- On failure → print the skill's error verbatim, continue to 9.3 (don't
  block other refreshes on one failure).

### 9.3 — Registry / hub refresh

Fires only if `registry_writes > 0` and `--no-refresh` not passed.
- Print: «Тронул N registries / hubs — запускаю /minder:mem:maintain для
  пересборки HUB_INDEX / INDEX / CONCEPTS…»
- Invoke `/minder:mem:maintain --no-sync-check` inline (Step 0 already synced;
  double-sync is wasteful and may surprise the owner with a second
  rebase preview).
- On failure → print the skill's error verbatim, continue.

### 9.3a — People backfill

Fires only if `people_backfill_requested > 0`. Runs even under
`--no-refresh` — the owner asked for this run in the round.
- Print: «Запускаю /minder:mem:lint --people-backfill — довожу историю людей
  до нового вида…»
- Invoke `/minder:mem:lint --people-backfill` inline. Lint takes its own lock;
  this skill's lock is already released in 9.1. The run starts even if lint ran
  within the last 6 hours: its recent-run check does not apply to
  `--people-backfill`.
- On failure → print the skill's error verbatim, continue. The item stays
  open and returns next session.

### 9.4 — Save reminder

`/minder:mem:save` per its contract is **never auto-fired by other skills** —
it stays an explicit owner gesture. This step only reminds, never
invokes.

Compute `git status --porcelain` to detect dirty files (any of:
CLARIFICATIONS.md / ARCHIVE.md from Step 7, profile / record edits
from Class B, regen / maintain outputs from 9.2 / 9.3).

If dirty and `--no-save` not passed:
```
Сессия закрыта. Изменено файлов: <K>

  Закоммить и пушни когда готов:
    /minder:mem:save
```
If clean → print «Working tree clean — nothing to commit». Exit.

### 9.5 — Final recap

```
Сессия завершена.
  Резолюций: <closed>     Deferred: <M>     Dismissed: <K>
  Refreshes: constitution=<y/n/skipped>  maintain=<y/n/skipped>
  Working tree: <dirty K files | clean>
```

---

## Constraints

- **Essence first, never optional.** Every Q opens with `🧩 Суть:` —
  1–2 plain-language sentences. Owner is reading without session context
  on items often a week+ old; without «суть» up-front the procedural
  blocks below require mental reconstruction of «о чём это вообще» on
  every item. This rule is load-bearing on round friction.
- **Never recall meeting context unaided.** Every Q also renders the
  `📍 Где это случилось:` block. If the entry has no Context field and
  Source path leads to a missing file — say so explicitly, do not
  fabricate context.
- **Quotes are verbatim.** Never paraphrase the `**Quote:**` field. If
  it's empty / `_(none)_` — render that as-is.
- **Numbered questions across the whole round** — Q1..Qn, not Q1..Qm
  per cluster.
- **One theme per round.** No bulk operations across themes. Owner
  decides whether to chain via `--continue`.
- **Diff-gate is non-negotiable for Class B.** Even on unambiguous `a`
  answers, show the proposed write before applying.
- **Constitution lookup is opt-out (`--no-constitution`), default-on**
  via the always-loaded `constitution-core.md`. Deeper queries
  (`query_constitution.py`) escalate when needed — typically on
  values-bearing items, but the trigger is «hypothesis would benefit
  from more context», not Type. The skill renders the `🧭 Конституция`
  block only when there is a real hit; omits silently otherwise.
- **Non-personal-origin principle candidates always require manual
  review.** Items tagged `origin: work` or `origin: bootstrap-raw-scan`
  go through the diff gate even if the round logic could otherwise
  auto-archive them. Constitution stays signal-only.
- **People decisions go through the core, interactive-only.** Class P and
  `forget` call `people_core.py` with `--lock resolve --lock-token {token}` (`--by resolve` where
  the operation takes it) and never edit a people surface by hand; under
  `--auto-mode` and `--dry-run` no people operation is called.
- **Identity change is interactive-only and gated on a recorded scan.**
  `entity-retire` and `entity-reclassify` never run under `--auto-mode` or
  `--dry-run`, and the item is never archived while `identity_gate.py --identity
  {id}` returns anything but 0 — the work stays in the tree and the item stays
  open. The gate appends its own line to `_system/state/identity-gate.jsonl` and
  the resolution carries that line's `ts` and exit code; nightly A.8 checks the
  residue, the record, and that the two agree.
- **No re-render of stored blocks.** When archiving, the block markdown
  is copied verbatim plus a `**Resolution:**` line. Never normalise
  fields, never strip whitespace — preserves audit trail.
- **Sync before review (`--no-sync` to opt out).** Reviewing a stale
  queue wastes attention on items already resolved on another device.
  Step 0 always fronts the session unless owner opts out explicitly.
- **Refresh fires only on material writes.** Sub-steps 9.2 / 9.3 run
  `/minder:mem:regen-constitution` / `/minder:mem:maintain` only when this session
  produced principle accepts / registry edits respectively. Pure
  defer/skip/dismiss sessions still trigger 9.1 (lock release) and
  9.4 (save reminder) — the working tree is dirty either way.
- **Save is never auto-invoked.** Step 9.4 prints a reminder; the
  owner runs `/minder:mem:save` themselves. This preserves `/minder:mem:save`'s
  contract («never auto-fired by other skills»).
- **Lock released before any 9.2/9.3/9.4 step.** `/minder:mem:save` and
  the pipelines would refuse if held; releasing in 9.1 keeps
  the invariant simple regardless of which sub-steps fire.
- **Extraction evaluation is structural, not optional.** Step 6 output
  MUST include the `## Extraction proposals` section even when no
  candidates are surfaced (written as `(none — ...)` with reasoning).
  This is a force-function preventing silent extraction skips across
  model invocations.
- **Extraction stays out of `0_constitution/` and hubs.** Principle
  candidates flow through the global `constitution-capture` hook;
  hub edits flow through `/minder:mem:maintain` linkage and lens action
  hints. Step 6.5 owns only `knowledge-note` / `soul-update` /
  `people-update` — three classes, no overlap with other write paths.
- **Step 6.5 runs strictly before Step 7.** Archive ordering is
  load-bearing for interruption safety: if owner is interrupted
  during extraction review, CLARIFICATIONS items are still open and
  re-running the round re-evaluates with anti-dedup catching
  already-written artefacts.
- **Extraction `m` (modify) is bounded — one edit cycle.** Owner gives
  a 1-line correction, skill re-drafts once. Second wrong answer →
  drop (`n`). No recursive sub-menus inside the batch UI.

---

## Output Files Touched

Direct writes by this skill (Steps 1–8):
- `_system/state/CLARIFICATIONS.md` — items removed / deferred-line appended
- `_system/state/CLARIFICATIONS_ARCHIVE.md` — resolved blocks appended
- `_sources/.resolve.lock` — through `locks.py`
- `_system/state/people-resolutions.jsonl` — Class P decisions and Class I
  `forget`, appended by `people_core.py`, never by this skill directly. This
  skill does not write `_system/state/people-candidates.jsonl`
- Through `people_core.py` (Class P, Class I `forget`): `3_resources/people/{id}.md`
  profiles (created by `create`, deleted by `forget`, a mention line per
  attached candidate), `3_resources/people/PEOPLE.md` rows (`## People` by
  `create`, `## Removed` by `forget`, `Mentions` / `Last` and a `Profile` cell that
  denies an existing profile by `recount`), and in
  notes the candidate markers, link markup, `people:`, `people_pending:` and
  `tags: person/…`
- `_records/{meetings,observations}/{note}.md` — frontmatter `projects:` / `threads:` updates
- `5_meta/mocs/{hub}.md` — open questions / current understanding edits when thread-closure
- `_system/state/OPEN_THREADS.md` — thread state moves
- `_system/registries/{DOMAINS,AUDIENCES}.md` `## Extensions`, and the
  `domains:` / `audience_tags:` of the note a label returns to — Class E,
  through `add_extension.py`
- `0_constitution/{type}/{domain}/{slug}.md` — principle accepts (creates only)
- `1_projects/PROJECTS.md` — Class I retirement / reclassification rows
- `3_resources/people/PEOPLE.md` `## Removed` — Class I retirement rows (`forget` rows through `people_core.py forget`)
- Live surfaces named by `identity_audit.py` findings — membership fields,
  namespaced tags, wikilinks and nodes carrying a retired identifier

Step 6.5 extraction writes (when owner approves a proposal at diff gate):
- `_sources/inbox/resolve-clarifications/YYYY-MM-DDTHH-MM-SSZ-{slug}.md` — one file
  per approved `knowledge-note`; without the source row, an
  `extraction-source-missing` item in `_system/state/CLARIFICATIONS.md`
- `_system/SOUL.md` — `soul-update` extraction edits (Identity, Focus,
  Active Goals zones; never the Values auto-zone)
- `3_resources/people/{id}.md` — `people-update` profile body edits
  for EXISTING profiles only (role, org, biographical facts). Never
  creates new profile files; a new person is a candidate and reaches the
  owner as a `person-cluster` item
- `3_resources/people/PEOPLE.md` — `people-update` row changes (`Role`,
  `Org`) for existing rows

Step A direct writes (lens-action handlers + session log):
- `_system/state/resolve-sessions/{date}-{sid}.md` — per-session log
  (auto + interactive). `is_sensitive: true`, `origin: personal`.
- `_system/state/lens-resolution-history.jsonl` — append-only precedent
  index. **Interactive mode owner clicks only**; auto-mode does not
  write here.
- `_system/state/last-resolve-tick.txt` — when lens outputs were last looked at, and
  which of the last 30 days; written by `lens_hints.py done`.
- `_system/state/insights-config.yaml` — created from
  `insights-config.yaml.template` on first run when missing; never
  rewritten thereafter (owner-mutable).
- Lens-action handler targets (additive only):
  - `wikilink_add` → `## Связи (auto)` section in both notes
  - `hub_stub_create` → `5_meta/mocs/hub-{slug}.md` + back-wikilinks
    in each cited note's `## Связи (auto)` section
  - `open_thread_add` → `_system/state/OPEN_THREADS.md` `## Active`
  - `decision_update_section` → `## Update {today}` section appended
    to the cited decision note

Indirect writes via Step 9 chained skills:
- `/minder:mem:sync-data` (Step 0) — `git fetch` + rebase / fast-forward against `origin`
- `/minder:mem:regen-constitution` (Step 9.2) — `_system/views/constitution-core.md`,
  `_system/SOUL.md` Values zone, `_system/views/CONSTITUTION_INDEX.md`
- `/minder:mem:maintain` (Step 9.3) — `_system/views/HUB_INDEX.md`,
  `_system/views/INDEX.md`, `_system/registries/CONCEPTS.md`, registry hygiene
- `/minder:mem:lint --people-backfill` (Step 9.3a) — the people backfill and
  what that lint run writes
- `/minder:mem:save` (Step 9.4) — NOT invoked by this skill; reminder only,
  owner runs explicitly per save's contract

(Concept/audience format issues do NOT pass through this skill —
autonomous resolution by `/minder:mem:lint` Scan A.7 handles them
upstream. A new label of the owner's own does: Class E.)

## What This Skill Does NOT Do

- Does not invent new ambiguities — only resolves what producers wrote.
- Does not edit principle bodies in `0_constitution/` (only creates new
  files on accept).
- Does not invoke `/minder:mem:save` — Step 9.4 reminds, owner runs.
- Does not reorder or rewrite open items beyond the deferred-line append.
- Does not auto-resolve Class B without diff confirmation, even on
  unambiguous owner answers.
- Does not discard anything uncommitted: no `git checkout`, `git restore` or
  `git stash` over the queue or any other file, whatever failed.
- Does not write extraction artefacts (knowledge-note / soul-update /
  people-update) without the Class B diff gate — every Step 6.5
  approval still shows the full draft before commit.
- Does not propose principle candidates from owner conversation —
  global `constitution-capture` hook owns that path; Step 6.5 only
  surfaces hook fires as transparency, never duplicates capture.
- Does not edit hubs from extraction — `/minder:mem:maintain` linkage and
  lens action hints are the single source of hub writes.
- Does not loop modify-after-diff. Extraction `m` (modify) accepts
  one 1-line edit instruction; second wrong answer drops the proposal
  without recursive sub-menus.
- Does not change identity in `--auto-mode` — `entity-retire` /
  `entity-reclassify` are owner decisions, taken in an interactive session or
  not at all.
- Does not edit derived surfaces during an identity change — they regenerate
  via `/minder:mem:maintain` in Step 9.3.
- Does not touch immutable surfaces: raw sources, append-only state, lens
  output, manifests, and the prose of any record body. A record's prose
  mentioning a retired identifier is history, not residue; the link markup
  and candidate markers in that body are live and migrate.
- Does not call people operations of `people_core.py` in `--auto-mode`, and
  does not create a person, write a registry row or profile, or change
  `people:` / `people_pending:` outside the core.
- Does not run extraction in `--auto-mode` (no owner conversation),
  `--dry-run` (preview only), or `--no-extraction` (explicit opt-out).
