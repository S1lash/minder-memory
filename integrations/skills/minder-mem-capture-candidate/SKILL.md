---
name: minder:mem:capture-candidate
description: >
  Append a principle candidate to _system/state/principle-candidates.jsonl —
  single, narrow, append-only capture for observations that look like a
  behavioural principle, a conscious trade-off, a non-obvious judgment,
  or an implicit pattern. Tags the entry with a session origin (personal /
  work / external), defaulting to personal. No reasoning, no decisions —
  the buffer feeds /minder:mem:lint Scan F.3 weekly aggregation for the owner's
  batch review.
disable-model-invocation: false
---

# /minder:mem:capture-candidate — Append Principle Candidate to Buffer

> **Base.** Work on the base your caller or `MINDER_MEMORY_BASE` names; otherwise on the folder in the
> `**Minder Memory base:**` line of your instructions; otherwise, for reading only, on `zettelkasten/` of
> the repository you are in, and say so. A base is a folder whose parent holds `.engine-manifest.yml`.
> With no such base, or nothing but the last case and something to write, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. Paths below are relative
> to the base.

Append-only write to the principle-candidates buffer. **No reasoning,
no review, no decisions** — that is `/minder:mem:lint` Scan F.3 and the owner's job.
The skill exists so that observations do not get lost between sessions.

## When to invoke — and when not

The triggers and the exclusions have one home: the constitution-capture rule,
`_system/docs/constitution-capture.md`. A session on a wired machine already
carries it — it is what sent you here. Apply it as
written, including its two carve-outs: how the owner wants information
presented, and how the owner decides when someone else has a stake in the
outcome. Both are captured even as a bare instruction. If the rule is not in
your context, read it before appending.

## Well-formed candidate — structural rules

These are **rules about form, not templates to mimic**. Do not echo their
phrasing, themes, or language style; the owner's principles must derive
from the owner's own corpus, not from this skill's prompt.

- `situation` — 1-2 sentences, concrete (one event, one decision), not
  a session summary.
- `observation` — verbatim if the owner spoke; otherwise empty string.
  Never paraphrase into the observation field; paraphrase belongs in
  `hypothesis`.
- `hypothesis` — at most one short sentence naming the rule the owner
  appears to be following. **Required to contain a reason or trade-off**,
  not just a preference — for a carve-out instruction given without a
  reason, name the reason it implies. Empty/null only when (a) trigger
  fired and the owner stated the rule explicitly.
- `suggested_type` and `suggested_domain` — pick `unknown` over a forced
  guess. The owner re-classifies on review.
- `applies_in_concepts` — optional list of canonical concept names the
  principle plausibly applies to, captured **only** when the observation
  context names ≥1 concept clearly (e.g. the trade-off was about
  `delegation_pattern` or `code_review_quality`). When uncertain, leave
  the list empty `[]`. Format target: `_system/registries/CONCEPT_NAMING.md`
  — snake_case ASCII, English-only (translate non-English source terms),
  ≤64 chars, no type prefix in the name. The capture helper auto-normalises
  silently per the autonomous-pipeline policy: case / kebab→snake,
  diacritic-fold, length truncate. Names are kept verbatim — type prefixes
  are not stripped. Entries that cannot be normalised (non-ASCII residue,
  bare reserved type-word) are dropped silently. **The helper never rejects
  the append for concept format issues**; the engine resolves heuristically
  without owner
  action.
- No proper nouns of real people in any field except `record_ref`.
  Names belong to `/minder:mem:process` → PEOPLE.md.

## Boundary cases — what to reject

| Looks like | Why it's NOT a candidate |
|---|---|
| "The owner prefers tabs over spaces." | Stylistic preference. No reasoning, no trade-off. → ignore |
| "The owner picked option B because the meeting was running long." | Task-execution decision driven by external pressure, not internal logic. → ignore |
| "The owner said they like clean code." | Sentiment without specificity. No rule, no boundary. → ignore |
| "The owner used `RIGHT JOIN` instead of `LEFT JOIN`." | Technical convention. → ignore |
| "The owner declined a profitable deal because the counterparty had lied earlier, and explained why trust outranks revenue here." | Trade-off + reasoning + non-obvious judgment. → capture (type: principle, domain: ethics or work) |

## Execution plan

1. **No regeneration needed.** This skill does not read the constitution
   — it only writes to the buffer.

2. **Build the arguments** from the observation:
   - `situation` — 1-2 sentences of what was happening (required).
   - `observation` — verbatim quote if the owner said something; empty
     string otherwise.
   - `hypothesis` — one-line hypothesis of the principle; `null` if
     the owner stated it explicitly.
   - `suggested_type` — one of `axiom`, `principle`, `rule`, `unknown`.
     Prefer `unknown` over guessing wrong.
   - `suggested_domain` — one of the enum domains or `unknown`. Same
     principle: `unknown` beats a forced guess.
   - `record_ref` — link to a record or session if one exists.

3. **Invoke the helper:**

   ```bash
   MINDER_MEMORY_BASE="<base>" python3 "<base>/_system/scripts/append_candidate.py" \
       --situation "$SITUATION" \
       --observation "$OBSERVATION" \
       ${HYPOTHESIS:+--hypothesis "$HYPOTHESIS"} \
       --suggested-type "$SUGGESTED_TYPE" \
       --suggested-domain "$SUGGESTED_DOMAIN" \
       ${ORIGIN:+--origin "$ORIGIN"} \
       ${RECORD_REF:+--record-ref "$RECORD_REF"} \
       ${APPLIES_IN_CONCEPTS:+--applies-in-concepts "$APPLIES_IN_CONCEPTS"}
   ```

   `<base>` is the absolute path of the base named above.

   `--applies-in-concepts` is optional and accepts a comma-separated
   list of concept names (e.g. `delegation_pattern,code_review_quality`).
   The helper auto-normalises each entry per CONCEPT_NAMING.md
   (case / kebab→snake / diacritic-fold / length truncate; type prefixes
   kept verbatim, not stripped) and dedupes the result. Entries that
   cannot be normalised are dropped. The helper does NOT reject the append
   for concept format — autonomous resolution is the contract.

   `origin` defaults to `personal`. There is no environment-based
   detection — when the session is not the owner's personal context, pass
   `--origin work` or `--origin external` explicitly. This is load-bearing:
   only `origin: personal` candidates are eligible for lint F.5 L2
   auto-merge, so a work observation left at the default can reach the
   constitution without the owner's review.

   `session_id` is generated automatically from UTC timestamp if not
   provided.

4. **Do not ask permission.** The buffer is append-only and cheap to
   review. Silently appending is the correct behaviour.

5. **Do not attempt dedup.** That is Scan F.5's job (LLM-judge merge
   with the active tree). Your role is to ensure the observation is
   captured.

## Buffer entry schema (what lands in `_system/state/principle-candidates.jsonl`)

Each line is one JSON object:

```json
{
  "date": "2026-04-20",
  "situation": "The owner extended the migration window from 2h to 6h...",
  "observation": "«лучше 6 часов ночью чем 2 часа в прайм-тайм»",
  "hypothesis": "prefer-higher-quality-path",
  "suggested_type": "principle",
  "suggested_domain": "work",
  "applies_in_concepts": ["migration_strategy", "production_risk"],
  "origin": "personal",
  "session_id": "session-2026-04-20-154233-UTC",
  "record_ref": null,
  "captured_by": "minder:mem:capture-candidate"
}
```

`applies_in_concepts` is `[]` when not captured. Concept-name format
per `_system/registries/CONCEPT_NAMING.md` enforced by the helper.

## Invariants

- Single-line JSONL writes only. The file is append-only; never rewrite.
- Unicode preserved (Russian quotes round-trip cleanly).
- Work-origin candidates carry `"origin": "work"` and never qualify for
  L2 auto-merge in lint F.5 — they always require manual review.
- No dependency on the constitution tree state (empty tree is fine).

## Failure modes

| Condition | Skill behaviour |
|---|---|
| Empty `situation` | Helper fails, skill reports to user "capture needs a 1-2-sentence situation" |
| Bogus `suggested_type` or `suggested_domain` | Helper fails with a listing of allowed values; skill fixes and retries, or falls back to `unknown` |
| The base is refused | Helper names the folder that is not a base and writes nothing; say so and stop, never try another folder |
| Buffer file write fails (permissions, disk full) | Helper errors; skill surfaces stderr — do not silently drop the observation |

## Multi-environment notes

- Origin tagging is an explicit `--origin` argument; omitted → `personal`.
- The buffer lives inside the repo (`_system/state/principle-candidates.jsonl`)
  so scheduler tasks accumulate directly into the shared file.

## Relationship to `/minder:mem:recap`

Different concerns, no overlap:

| Skill | Target | When |
|---|---|---|
| `/minder:mem:recap` | `_sources/inbox/claude-sessions/...` — session-as-knowledge | End of a significant session |
| `/minder:mem:capture-candidate` | `_system/state/principle-candidates.jsonl` — one observation as candidate | At the moment of observation, by narrow trigger |

Both can fire independently in the same session. A recap summarises the
session for later processing into knowledge notes. A capture stores
one atomic observation that looks like a principle for lint F.3 review.
