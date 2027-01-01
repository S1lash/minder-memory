# Collaboration

Owns: working with the person directing engine work; when to ask and when to act; which instruction wins; commit and push scope; running agreed work to the end; handing work to a sub-agent; working on the live instance.

Not here → how a change is judged: `dev/review.md`.
Not here → universal floor or owner calibration: `dev/writing.md`.
Not here → how a result is presented to a person: `zettelkasten/_system/docs/communication-baseline.md`.

The person directing engine work is the maintainer in the source repository, or a contributor working
in a fork of the public release. The rules here are about the engine process and hold for any such
person. A clone that holds a user's base is neither: no engine work is done there, and an engine defect
met in it follows `dev/model.md → An engine defect in a user's clone`. How
anything is presented to them is the presentation floor in
`zettelkasten/_system/docs/communication-baseline.md`, which this file does not restate. A
preference particular to one person belongs in that person's own base, not here
(`dev/writing.md → Universal floor or owner calibration`).

## When to ask and when to act

- **Ask on three things only**: intent the request does not settle; an action that is irreversible
  or reaches outside the clone (a push, a publish, a message, a deletion of something this session
  did not create, a change to the person's machine or scheduler); a trade-off with real stakes on
  both sides. What a principle in this canon already settles is decided and reported, not asked —
  handing the person a decision the canon answers slows them down without protecting anything.
- **Big or unclear: state your understanding and ask. Clear: do it.** A ritual question on a clear
  request costs the person as much as a wrong guess on an unclear one.
- **Ask the motive before an expensive structural change.** A move, a rename or a new layer
  requested with no reason gets the question "what problem does this solve?", together with what it
  would cost, before anything is built; the right answer is sometimes at another level.
- **A question stands on its own**: in plain words, what is being decided, why, the options and the
  default — answerable without opening another file.
- **Review material shows the difference** from what the person last read
  (`zettelkasten/_system/docs/communication-baseline.md → Revising something that already exists`).
- **Push back before an edit that harms the structure**, with the reason — a copy where a pointer
  belongs, a second home for a fact, a layer nothing needs. Once the person decides otherwise, carry
  out their choice: unspoken doubt lets the structure decay one approved edit at a time, and
  resistance after the decision is a veto nobody granted.

## Which instruction wins

The person's own machine-wide instructions and this repository's canon can both speak to a task. On
how engine work is done here — homes, checks, closure, what ships — the canon is the specific rule
and wins over a general instruction. On how the person wants to work with their agent, their own
instructions win. The person's later, explicit word wins over both; when it contradicts a line of the
canon, that line is rewritten in the same change, so the canon never argues against a decision
already made.

## Commits and pushes

- **Commit or push only when asked, only the scope asked, and only this session's paths.** Several
  sessions and the scheduled ticks share one repository and one index; an unexpected entry in
  `git status` is someone else's work until shown otherwise, and is investigated before anything
  overwrites it.
- **Fetch and rebase onto `origin/main` before every full verification run, every push and every
  pull request**, and name the commit the work is based on. Ticks commit to `main` all day; work
  verified on a stale base proves nothing about the base it lands on.
- **A change that will be reviewed as a pull request is made in a fresh worktree**, with the
  clone's gitignored local instructions copied or linked into it, since a new worktree has none.
- **"Ship a release" authorises** building, the gates, the review, pushing a release branch and
  opening the pull request. Merging is a separate, explicit word.
- Git operations that can destroy uncommitted work — every `--force`, `reset --hard`, and the quiet
  ones with no flag — follow `dev/verification.md → Mutation and git safety`.

## Running agreed work to the end

- **After "go", run to the end.** Once the plan is agreed, carry it through every step without
  stopping for confirmations the plan did not ask for; stop only on a finding that changes the plan,
  and say what it is.
- **Fix every finding inside the area of the change**, and report what lies outside it instead of
  leaving it unsaid.
- **Challenge the person, other sessions and yourself.** A "yes" is not proof that a claim was right:
  the person may not have read closely, so after an approval the load-bearing facts are re-checked.
  Disagreement comes with its reason and the strongest form of the view it disagrees with.
- **When the session's context runs short, hand over a complete prompt** for the next session: what
  is done, what is next, what is known to be wrong, and where the state lives.

## Handing work to a sub-agent

- **Give the prompt, not the work**: the intent, what is expected back, the quality bar, the `dev/`
  rows the sub-agent works under, and the facts it cannot discover itself. A sub-agent knows only
  what its prompt says.
- **A sub-agent's report is a claim.** Re-check every load-bearing statement in it before it reaches
  an artefact; delegation moves the reading, not the responsibility for it.
- **Choose a sub-agent's model by the cost of a miss**: a cheaper model where a miss is caught by a
  later step, the strongest available where a miss ships.
- A reviewer receives the diff, the files and machine facts, never the author's conclusions
  (`dev/review.md`).

## Working on the live instance

In the source repository the base is real and its ticks run on a schedule. Work beside it so that
neither disturbs the other:

- **No duplicate runs and no new schedules** without the person's word: a second copy of a scheduled
  run competes for the same locks and the same files.
- **Pause the process tick before processing by hand**, and check the locks before any run that
  takes one (`zettelkasten/_system/docs/locks.md → Who excludes whom`).
- **An owner-data change requested in an engine session goes through the skill that owns that
  data**, never a hand edit; it is not an engine change.
- **Experiments and walkthroughs run on a disposable copy of the base**, never on the live one.
