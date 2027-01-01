# Principles

Owns: the principles every engine rule descends from.

Not here → where to start for a change: `dev/README.md`.

These are the parents of every rule in `dev/`. Each rule elsewhere names the principle it applies; a
reader who meets a case no rule covers decides by the principles below and records the decision in
`dev/decisions.md`. This file holds no procedure — a procedure lives in the file whose question it
answers, and `dev/README.md` routes to it.

## Building a part

### Do it hard now

Build the whole, correct thing at the root; never a patch on a symptom. A shortcut is allowed only as a
named trade-off the maintainer accepted. What is built is the reference result for what is known now,
not the smallest edit on the last version: a shape kept only because replacing it would enlarge the diff
is debt the diff conceals, and ten such increments produce a part nobody designed. Migrations, retirement
declarations and the seed contract exist so a part can be replaced instead of patched forever. What is
reported is the difference from what the reader already holds
(`zettelkasten/_system/docs/communication-baseline.md → Revising something that already exists`); a large
diff is never a reason to build less.

### Design forward, never speculate

Every axis that will grow gets its extension point and its recipe now — when real coming instances name
the axis, not when it might come in handy. A number, a limit or a guard states its source: a
measurement, or a reasoned default with what breaks if it is wrong. It lives in one home. "What if" is
not a source; an invented limit blocks legitimate growth and looks authoritative while doing it.

### One home per fact

Before writing a fact, find its home; anywhere else, write a pointer with its condition ("before
editing a SKILL, read …"). A copy becomes the older of two the moment the original moves, nothing
reports the divergence, and the reader trusts the copy because it looks authoritative. A test that holds
two copies equal makes drift detectable, not impossible — the wrong guarantee for a fact that decides
what the engine may rewrite or delete; derive the second from the first. A generated copy is allowed
only with a check that it equals its source. Where a mechanism cannot import a contract, it gets a
pointer and a refusal clause ("if this cannot be read, do nothing"), never a duplicate. The class is the
same fact stated twice, in prose as much as in code.

### One responsibility per part

A document answers one question and says which neighbour answers the next. A script does one job. A
skill owns one procedure. A part with two jobs changes for two reasons, and each change risks the other.

### Extension by declaration

Adding one more of something is a row, a folder or a table entry — never an edit of the machinery that
reads it. Machinery edited once per instance accumulates special cases that nobody can later remove.

### Depend on contracts, not copies

Code and skills ask the contract: the manifest through `scripts/lib/manifest.py`, ownership through
`scripts/lib/ownership.py`, a registry through its reader. They never restate what the contract says,
because a restated contract is a second home (One home per fact).

## Answering to users and owners

### Users first

Every change answers what happens on an existing user's clone, on a new user's clone, on a second device,
on a pull-only device, on Windows, in a cloud tick, and inside the user's own harness — and the agent
makes the answer "nothing to do" for the user. A change that is right on the maintainer's clone and
wrong on one of these is wrong. The procedures are in `dev/users.md`.

### Published interfaces move only behind forwarders

A path that something outside the clone holds — a scheduler's saved prompt, a link on any of the user's
devices, a host harness's check, the user's seeded README — is a published interface. It may move when a
clearer layout pays for itself: in one release, through heal migrations the agent runs, with a
forwarder at the old path for as long as any supported release can reference it, and with nothing
reachable deleted by the release that moves it. A forwarder relies only on what is present whenever it
is, and keeps every published element of the file it replaces. Skill names, block markers
and the base line never move: no forwarder can carry them.

### The old text runs the crossing update

An update is executed by the instructions already on the user's machine: the update skill of whatever
release they hold, possibly months old; the sync-data skill on their other devices; their saved
scheduler prompts. An update that needs the new release's text to arrive safely fails on exactly the
clones that are furthest behind. The crossing rests only on what lands first (`scripts/`) and on
forwarders, and it is tested with the literal old text.

### Owner data is the owner's

The engine writes owner data only through its skills; a migration repairs it only under the conditions in
`scripts/migrations/README.md → Convention`. Ownership is decided by provenance — what the engine's own
history, ledger or exact name proves it shipped — never by shape, suffix or tracked state. When a name
could be either, it is the owner's: renaming something of theirs produces a path that does not exist,
silently, in the one place they would look for their own files, while leaving one of ours alone produces a
stale word. The second is cheap; the first is not.

### Unattended runs change neither the engine nor the machine

A scheduled tick or a role subagent runs its procedure, surfaces judgement to CLARIFICATIONS, and never
edits an engine path, re-wires a machine or waits on a human — in every clone, the maintainer's
included. Nobody is present to review such an edit, the next update stops on it or keeps the file out of every later fix, and a
run that waits is a run that never finishes. What a run may write or decide on its own is listed in
`zettelkasten/_system/docs/autonomy.md → Standing exceptions`; whatever that list does not grant is a question.

## Proving and watching

### Silence is a failure

"Could not look" is not "clean". Every check, probe, parser and helper has three outcomes — ok, failed,
could not ask — and the third never reads as the first: an empty result from an unreadable source, a
failed fetch, a timeout or a wrong root is an error, not "nothing found". One return value or exit code
carries one meaning; `python3 scripts/verify.py` exits 1 when a row is red and 2 when a row could not
run, and neither is green. A step nothing detects is a step that will stop happening: every behaviour
fails loudly or has a check that notices its absence. A content scan cannot see this class, because what
is missing is an event, not a file — only a check that asks "did the thing that should have happened,
happen?" can.

### Evidence, not claims

Every number has the command that produced it beside it, and proof that the command measures what it
names. A test is red before it is green. A sub-agent's report, a reviewer's finding and a claim from an
earlier session are claims until re-derived. Proof happens in the real environment the change will meet.
The procedures are in `dev/verification.md`.

### Checks live in the change

An invariant blocks the change that breaks it; growth is printed against the merge base; quality is
judged in review. Nothing runs on a schedule to check the canon: a check that runs with the change stops
the defect before it lands, while one that runs later reports it to whoever happens to be around.

### Hooks accelerate, scripts enforce

A safety a hook provides also exists in the script it guards, because a hook is absent in some runtimes
and can be switched off. The engine ships two hooks (`.claude/hooks/tick_guard.py`,
`.claude/hooks/approve_role_artifact.py`); a new safety is built into the script.

## Where judgement lives

### Mechanics are deterministic; judgement belongs to the model

Decide it per layer. What a pure function can compute — a path, a count, a canonical form, an ownership
answer — is code: it runs the same every time and a test can pin it. What needs meaning — classifying
content, reading a person's intent, weighing a trade-off — is the model's, guided by rails and surfaced
to the owner when uncertain. A model doing mechanics drifts between runs; code doing judgement hard-codes
one case and fails the next. A layer may resolve without asking only under the three properties of
`zettelkasten/_system/docs/ENGINE_DOCTRINE.md → 3.1 Surface, don't decide silently`.

### Enforce structurally where a miss is irreversible

Where a miss loses data, leaks it, or breaks every user's clone, the rule is enforced in code — a check,
a guard, a refusal. Where a miss is cheap and visible, prose and a review question are enough. A reason
the code acts on is a field it reads, not a word in a sentence.

### Detect by signature, write only on proof

A heuristic may nominate candidates; only proof authorises a write. Every candidate gets a verdict —
proven, needs review, rejected — and the ambiguous middle is reported, never dropped and never guessed.
`scripts/recover_reverted_ticks.py` is the worked example: its detection is a signature, its repair
requires proof.

## Rails, not frames

A rule carries its reason; a list is open unless it is a catalog of what exists; an example illustrates
and is never a template. Before writing any constraint, write the failure it prevents. A frame breeds
lookup — the reader picks a row instead of thinking about the case in front of them — and a frame built
for one case buries the system under special cases. How rules are worded so they get followed:
`dev/writing.md`.
