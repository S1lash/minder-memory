# Diagnosis

Owns: finding the cause of a defect or a misbehaving run; incidents in the owner's base.

Not here → repairing what a defect left behind: `dev/users.md`.
Not here → how to prove a change works: `dev/verification.md`.

A reported defect or a run that did the wrong thing is answered with its cause, found from evidence, and
with a fix at the level where the cause lives. Parents: `dev/principles.md → Evidence, not claims` and
`dev/principles.md → Do it hard now`.

## Read what the run left before reading code

The engine's audit trail exists so that every decision a run made can be recovered without running it
again. Read it first; reasoning from code alone reconstructs what should have happened, and the trail
says what did. Where they exist:

- the run's own append-only log — which pipeline writes which log is
  `zettelkasten/_system/docs/ENGINE_DOCTRINE.md → 3.5 Logs and audit trail`; a role writes one line per
  executed run in its own log;
- the session transcript, where the runtime kept one;
- the tick's telemetry line, appended by `scripts/scheduler/record_tick_telemetry.py`, and when each
  pipeline last ran, answered by `zettelkasten/_system/scripts/pipeline_health.py`;
- what the run produced: its commit and diff, its batch manifest, the CLARIFICATIONS it raised;
- for an update: the migration ledger and the report of `python3 scripts/check_update.py`.

## Broken, or a symptom of something elsewhere

Before deciding the code is wrong, ask whether the run worked and something around it did not: a
configuration, a permission, the prompt a scheduler holds (the owner's saved routine prompt can differ
from the shipped one), machine wiring, a credential, a lock a crashed run left behind, a remote. When the
flow recovers, the work completes and the error is caught, the defect lives in what reported it —
monitoring, a configuration, a runbook — and a change to working code there is ceremony that implies the
problem is solved. Before changing a function, trace at least one caller up and name the invariant it
already guarantees: a fix that duplicates an upstream guard sits at the wrong level.

## Reproduce on a copy

Reproduce on a clone — of the engine, or of the owner's base when the defect depends on data — outside
the user's home, never on the live base and never in the working tree being repaired
(`dev/verification.md → Isolation`). A defect that would not reproduce is reported as such, with what was
tried; a fix for a defect nobody reproduced is a guess and is labelled one.

## Red first

The reproduction becomes a failing test before anything is fixed, and the test fails for the reason the
defect exists (`dev/verification.md → Red-green`). The test stays as the defect's regression test.

## Name the class, sweep the siblings

A defect is an instance of a class: an exit code nobody reads, a boundary drawn in one alphabet, a path
classified by its shape, a step nothing watches, a fix placed in one entry point. Name the class, list
every mechanism that could share it — sibling scans, the other entry point, every reader and writer of
the same artefact — and check each one. A fix made only where the defect was found leaves the same
defect waiting in its siblings. The change description names the mechanisms checked and what each
showed.

## Decide the propagation

The fixed code stops new damage; the owner's base and every user's clone may already hold what the
defect produced. How that output leaves is decided by
`dev/users.md → Repairing what a defect left behind`, for users and for the maintainer alike
(`dev/users.md → For me and for users`).

## Incidents in the owner's base

Data lost, a tick that stopped delivering, a tick that delivered a stale tree, work reverted:

- **Stop the spread first, by asking.** Pausing a scheduler routine or a role happens outside the clone
  and is the owner's act; say which one and why.
- **Preserve the evidence.** No reset, no checkout of a path, no stash drop, no history rewrite: the
  state as found is what the diagnosis reads, and uncommitted work in it may be the only copy.
- **Establish what is lost and what is intact** from history and logs, each statement with its command,
  before any repair is proposed.
- **Recover by proof.** A repair writes only what history proves and refuses the rest
  (`dev/users.md → Repairing what a defect left behind`). For a stale scheduler delivery the one home is
  `scripts/recover_reverted_ticks.py`: it detects, plans, and applies to the working tree without
  committing, so the owner reviews the result.
- **Report** what happened, what is known and what is not, what was recovered, what would show the
  diagnosis wrong, and what now watches for a recurrence. After the fix, the next scheduled run of each
  affected routine is checked from the evidence it leaves, not assumed.
