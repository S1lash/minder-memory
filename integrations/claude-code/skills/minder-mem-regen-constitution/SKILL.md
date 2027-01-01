---
name: minder:mem:regen-constitution
description: >
  Regenerate the derived views — CONSTITUTION_INDEX.md,
  constitution-core.md (harness view), INDEX.md, the TAGS.md managed
  zone, and the SOUL.md Values auto-zone. Thin wrapper over
  _system/scripts/regen_all.py. Deterministic, no LLM, idempotent.
  Call after any edit under 0_constitution/ and as the first step of
  every Minder Memory pipeline that reads a derived view.
disable-model-invocation: false
---

# /minder:mem:regen-constitution — Regenerate Derived Views

> **Clone.** This skill works in one clone: a folder that holds `.engine-manifest.yml`, with the base
> inside it. Take the clone of the base your caller or `MINDER_MEMORY_BASE` names; otherwise the
> repository you are in, when its root holds that file; otherwise the parent of the folder in the
> `**Minder Memory base:**` line of your instructions. With none of these, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. When the session stands
> outside that clone, begin every command with `cd "<clone>" || exit 1`; each path below then means that
> clone, not the folder you are in.

Orchestrates the Python generators that produce the base's derived
views. Deterministic, runs in ~100 ms on a small tree, and is safe
to invoke from any environment (local Claude Code, scheduler task, the user's
clone after pip install).

## When to call

Call this skill **as the first step of any pipeline that reads a derived
view**, and **after any manual edit under `0_constitution/`**.

Callers by design:

- `/minder:mem:process` — invokes before Step 1 Context Load (SOUL.md includes the
  auto-rendered Values zone)
- `/minder:mem:maintain` — invokes before thread detection (same reason)
- `/minder:mem:lint` — invokes as pre-scan warm-up
- Owner manually — after editing a principle file, before `git commit`
- Scheduler tasks — as an explicit step in the pipeline

The single rule: **consumers regenerate before reading, every time**.
Cost is negligible (< 200 ms), benefit is that no derived view is ever
stale relative to its source.

## What it does

Runs five generators in order, fail-fast:

1. `gen_constitution_index.py` → `_system/views/CONSTITUTION_INDEX.md` (registry
   table + stats for human browse)
2. `gen_constitution_core.py` → `_system/views/constitution-core.md` (harness
   view; all scopes visible, filtered by `applies_to: claude-code` and
   `status != placeholder`). `install.sh` links
   `~/.claude/minder-memory/constitution-core.md` to this file and imports it
   from the managed block, so every session carries the regenerated view.
3. `render_index.py` → `_system/views/INDEX.md` (surface catalog of the
   knowledge, archive, constitution and hub layers)
4. `render_tags.py` → the `AUTO-GENERATED: tag-registry` managed zone of
   `_system/registries/TAGS.md` (census of the `tags:` axis)
5. `render_soul_values.py` → `_system/SOUL.md` auto-zone between markers
   (the Values section loaded into pipeline system prompts)

If any step fails, subsequent steps are not run. Failure exits non-zero
with the specific script's error on stderr.

If `_system/SOUL.md` does not yet contain the auto-zone markers, step 5 is
**skipped with an info log and exit 0** (not treated as failure). This keeps
the skill usable on a fresh repo before SOUL integration lands. A caller that
genuinely requires the SOUL step asks for a failure with `--strict-soul`.

## Invocation

The skill has no arguments in its default form. For overrides, invoke the
underlying script directly:

Run from the zettelkasten base.

```bash
# Default — auto-detect SOUL marker presence
python3 _system/scripts/regen_all.py

# Strict — fail if SOUL markers are missing (for post-integration sanity)
python3 _system/scripts/regen_all.py --strict-soul

# Dry-run — print what would be written to every derived view
python3 _system/scripts/regen_all.py --dry-run

# Write a drift CLARIFICATION if SOUL auto-zone was hand-edited
python3 _system/scripts/regen_all.py --write-soul-clarification
```

## After it — what Codex still holds (only with a person present)

Claude Code reads the regenerated view through its link; where the system refuses links
its home holds a copy, which the check below finds stale too. Codex holds the text
itself, as it was at the last install, and sends it to its provider in every
session. So when a person is in the session — not in a scheduler tick, not under
`--dry-run`, not as the first step of a pipeline that has changed no principle —
look, from the repository root:

```bash
bash integrations/claude-code/install.sh check --if-present
```

It writes nothing. Exit 0 or 3: say nothing. When it says that **Codex still gets
the core as it was**, tell the owner so in plain words: a principle they have just
withdrawn or reworded still reaches Codex as it was. Offer
`bash integrations/claude-code/install.sh --if-present`, and run it only on their
yes. Any other finding: one line, with the action it names.

An unattended run skips this and writes nothing in a home; the next interactive
`/minder:mem:sync-data` or update says it.

## Multi-environment notes

- All outputs live inside the repo — the skill never writes to `$HOME`, except by the
  installer, on the owner's yes, in the step above.
- `MINDER_MEMORY_BASE` env var can override repo location if running from outside
  the repo's working directory.
- PyYAML is the single external dependency
  (`_system/scripts/requirements.txt`).
- Clone-safe: works identically on any machine that has Python ≥ 3.9 and
  PyYAML installed.

## Invariants preserved

- Python + PyYAML only, no LLM. Mechanical transformations are
  deterministic by design (CONSTITUTION.md §13 invariant #14).
- Atomic writes (temp file + rename) on every destination — never leaves a
  partial file on interrupt.
- Placeholder-status notes are excluded from every derived view
  (CONSTITUTION.md §13 invariant #18).
- SOUL.md hand-written zones outside the auto-markers are never touched —
  `render_soul_values.py` rewrites only the text between the markers.

## Failure modes

| Exit code | Meaning |
|---|---|
| 0 | Every applicable step succeeded — including a base whose SOUL.md has no auto-zone markers yet, where the SOUL step is skipped |
| 1 | A generator raised a schema / parse / IO error; earlier steps may have succeeded (their outputs are valid) |
| 2 | `--strict-soul` was set and SOUL markers are missing |

On non-zero exit, read stderr for the specific script name and line.

## Recovering from an accidental regen

Derived views contain dynamic timestamps. A regen run that produced no
semantic change will still show a small diff on the timestamp lines:

```
_system/views/CONSTITUTION_INDEX.md    | 2 +-  _Generated: line
_system/views/constitution-core.md     | 2 +-  <!-- Generated: ... -->
_system/SOUL.md                        | 2 +-  <!-- Last regenerated: ... -->
```

This is expected, not drift, and needs no undoing: the next save takes it along. Never
return these files to the last commit with `git checkout` or `git restore`. `SOUL.md` and
`TAGS.md` also hold the owner's own text, and whatever of it is not committed yet would be
gone without a word. A view that came out wrong is repaired at its source and generated
again.

Source files under `0_constitution/` are never modified by regen, so
their state on disk is authoritative; you never need to reset them.
