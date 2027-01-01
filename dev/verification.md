# Verification

Owns: how to prove a change works; the lenses; which proof a change needs; mutation and git safety in a test loop; acceptance on user shapes; the test runner.

Not here → how a change is judged: `dev/review.md`.
Not here → finding the cause of a defect or a misbehaving run: `dev/diagnosis.md`.
Not here → migration and its test: `dev/users.md`.

A change is done when it is proven, not when it is written. Proof here means evidence another session
could reproduce, gathered in the environments the change will meet. Parents:
`dev/principles.md → Evidence, not claims` and `dev/principles.md → Silence is a failure`.

## Evidence

- Every number and every "X never happens", "Y is identical", "Z has no other caller" carries the command
  that produced it and the population it was taken over. A sample is not a population: a property seen in
  one file, one incident or one clone is stated for that one.
- A claim carried in — from earlier in the session, from a sub-agent, from a reviewer, from a previous
  record — is re-derived before it reaches an artefact. A convenient probe result gets the same
  re-derivation as an inconvenient one.
- Keep an assumption register while working: each assumption marked proven, inference or unproven, with
  the step that will close it. An inference stays labelled until it is proven on the real target.
- "All N" in a report is verified by listing the N and checking each; scope a claim to what was
  checked.
- Record the test count and the list of gates before the change, and report the result against them: a
  green run cannot show that tests were lost unless the baseline was written down.

## Red-green

- A new test fails before the fix, for the reason it exists, on the code it protects. A test written
  after the code is reported as such; it is not presented as red-green.
- A test executes the path it protects. Asserting that a file contains a branch, calling a stub, or
  grepping for a string does not test the branch; build the fixture so the interesting case can occur.
- One regression test per defect, named for the defect, kept forever.
- The test checks the result by a method independent of the code under test: computing the expected value
  with the same function proves only that the function agrees with itself.

## Mutation and git safety

Uncommitted work is destroyed quietly, and a test loop is where it happens. `git checkout -- <path>`,
`git restore <path>` and `git stash drop` carry no warning flag, git never refuses them, and they erase
uncommitted work as irreversibly as a forced reset — with no moment at which anyone notices.

- Break a check on purpose only after committing; then discard the break by resetting to that commit.
  Reverting a deliberate break with one of the three commands above takes every other uncommitted change
  in that file with it.
- Better: mutate a throwaway copy. `zettelkasten/_system/scripts/tests/_throwaway_tree.py` copies the
  tracked tree into the system temp directory, plants a defect there and restores it, so the real work
  tree is never touched.
- The three quiet commands need the same explicit approval as a forced git operation, or a commit first.
- Never decide that a check passed from a truncated view of its output. Read the exit code beside the full
  output; a tail can be green while the run is red.

## Running the tests

- `python3 scripts/verify.py` runs every active invariant of the engine and then the growth prints;
  `--fast` skips the slow rows; `--only <id>` runs one row; `--list` shows every row, its scope and the
  change that activates it. Exit `1` means a row is red and `2` that a row could not run; neither is
  green.
- Proof is gathered in proportion to the change and at the moment it is needed. While working:
  `python3 scripts/verify.py --fast`, its output read whole and its exit code beside it, plus the tests
  the change adds and the test files of every file it touches, their callers' included. `--fast` keeps
  the maintainer suite's tests where the tree holds them: they read the entry and other text no
  touched test leads to. The full `python3 scripts/verify.py` — its `pytest` row is the slow one — is
  the closure evidence of a hand-off: run it once, before the change is presented for review,
  committed, pushed or opened as a pull request. A full run the session's own time limit cut cannot
  finish inside that session, and relaunching it only spends what is left waiting: report it "not
  run", with what ran instead, and leave it to the hand-off.
- The pipeline suite is pytest over `zettelkasten/_system/scripts/tests/`; `verify` runs it as its
  `pytest` row. Never `unittest discover`: it skips pytest-style tests without saying so, and the run
  reports green over suites that never executed.
- Read the output whole and capture the exit code next to it: a pipe into `head` or `tail` cuts the
  output, and a pipeline's status is its last command's. Run gates by absolute path, pass a directory
  rather than an unquoted file list, and never inside a chained `cd` that can move the shell. A run
  that printed nothing, or "file not found", is not a pass.
- A reviewer's or sandbox's environment that cannot run the tests produces "not run", never "passed".

## Isolation

- A test that runs the migration chain or the installer gets a throwaway home for the runtime; a test
  that can reach the developer's real home will one day rewrite it.
- A reviewer or a probe gets a clone, never a copy of a worktree: a copied worktree shares the original's
  git directory, so its commits land on the real branch.
- One suite runs against a tree at a time; background runs are stopped before the tree changes under
  them.
- A walkthrough of a skill runs on a disposable clone of the owner's base, outside the user's home,
  never on the live base.

## Fixtures

- A fixture resembles the real thing: the real layout (the placeholder files that keep empty folders,
  ignore files, a clone with history, the files a user really has), built from one constant rather than a hand-kept list.
- Non-ASCII names, a path with spaces, a dot tail, CRLF files and a symlinked dotfile belong in the first
  fixture, not the last. A boundary drawn in ASCII letters and digits breaks on the first user who names
  things in another alphabet.
- When a result surprises, suspect the harness before the code: a fixture slip produces a plausible wrong
  answer more often than the code does.
- Model "this release does not do X" by neutralising the call, not by editing the text of its body.

## Probes

- A permanent probe is green on every healthy state of the engine — the authoring clone, a clone ahead
  of upstream, a base that discusses the very thing the probe looks for. A probe that fails on a correct
  state teaches everyone to ignore it: change the question it asks, never only its threshold.
- Probe a capability by using it and reading the result, never by comparing a version string; a test that
  builds a git topology creates and asserts the branch it needs, because another machine's git guesses
  differently.
- A claim about a platform nobody here can run — Windows, a runtime version not installed, a cloud
  sandbox — stays stamped `DOCS` or `INFERENCE` (`dev/writing.md → Stamps`), with its falsifier and the
  first observation that would show it wrong. Old wiring is not retired on a platform where the new
  mechanism is unproven.

## Lenses

Each lens is a situation the change will meet. Walk the ones the change can reach, and name the ones
ruled out in one line each with the reason — "examined and ruled out" is cheap and shows what was
considered. The open set:

- the user upgrading from the release they actually hold, including the oldest supported one and a clone
  below the floor;
- a fresh clone, an empty base, a cold cloud tick, a user's first day — no baseline, no history, nothing
  in the registries;
- a second device, and a device that only pulls;
- Windows Git Bash, macOS with bash 3.2, Linux; the oldest Python the engine supports; non-ASCII paths;
- a crash mid-way through every step, and the next run after it;
- a concurrent tick, and any second actor on shared state — a working tree, `FETCH_HEAD`, a lock, a
  snapshot, the remote's main branch: name the second actor and run the two-actor scenario, because unit tests of one
  actor never find these;
- failure output that must not disclose a secret, a record's content or a person's name;
- the maintainer six months out, reading this change cold.

## Acceptance on user shapes

The owner's own base is one clone among many and an unusual one. Acceptance runs on synthetic user
shapes too — a fresh install, a clone at each supported starting release, a clone with local edits, a
clone with foreign files in the folders the engine writes to — and asserts the state the update should
produce, then runs the update again and asserts nothing changed. An update is exercised end to end with
the runtime's home isolated. Tests run inside the assembled skeleton, not only in the authoring tree.
After every gate is green, inspect the built artefact for what the change meant to add or remove — a
plain search of the assembled tree has found what every gate passed.

## Refusals have an accepting sibling

Every test that proves a check refuses something has a sibling proving the check accepts an unusual but
legitimate shape. A gate with no such sibling eventually blocks a user whose data happens to look like
the thing it refuses, and nobody finds out until that user does.

## Which proof a change needs

Tests prove a program. For everything else ask who meets this change first, and prove it there, the
day it lands.

| who meets it | proof | kinds |
|---|---|---|
| any session, before it does anything: the entry file, a global document, a rule of this canon that steers how an agent acts | `scenarios`: the behavioural scenarios that touch the changed text, before and after | Entry file, Global-core file, Author canon |
| a run nobody watches: a routine's prompt, a skill, frame or contract it loads, its step list, its model | `walk`: one run of that routine on a copy, to its final status, on data where the changed step is due | Tick, Skill, Role frame, Hook, Lens, Contract doc |
| an existing clone, during or after an update: a migration, the installer, a moved or retired path, the update's own text | `fleet`: clones of the releases users hold, updated and compared with a fresh install | Migration, Installer, Registry, Owner-data seed |
| the owner's existing notes, through a program that decides over them | `replay`: that program over a copy of the base, counting what it refused as well as what it did | Pipeline script |

- **The kinds suggest, the question decides.** Two answers mean two proofs. No answer means the tests
  are enough, and one line says why: "tests only, because …" is a complete answer. Wording that changes
  no meaning shows its diff.
- **A skill a person starts** is walked too: run once on a copy, as that person would
  start it. So is one the user wrote for themselves, before a schedule runs it.
- **A model change counts as a change.** A routine is walked on the new model before it moves there,
  though no engine file changed.
- **A walk is one run** and shows that the end can be reached, not that it is reached every night. A
  step that is not due writes nothing, so its silence proves nothing: run enough ticks to cross its
  cadence. An earlier walk counts while nothing it ran on has changed.
- **What only the real environment can show** — a cloud delivery, a connector, a sign-in — is proven by
  a real run named in the line, or called `unproven` there, with the observation that would show it wrong.

The answer is the `Proof:` line of the change description (`dev/closure.md → The change description`).
The instruments for scenarios, walks and the fleet live in the maintainer's clone, whose maintainer guide
names their commands; a clone without them writes "not available here" in the line, never a result.
