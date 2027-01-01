# Writing text an agent will follow

Owns: how text an agent follows is written; the present-tense defect list; language per class; universal floor or owner calibration; no personal names or owner utterances.

Not here → what each thing in this engine is called, and which words must not stand in for it: `dev/glossary.md`.
Not here → the shape of a skill: `dev/skills.md`.
Not here → how a rule enters, moves within and leaves this canon: `dev/README.md`.

Every engine file is read cold: by a model with no session history, by a user's agent months after the
change, by a scheduled tick with nobody watching. The text is the instruction it receives. These rules
keep that text one that gets followed and stays true. Parent: `dev/principles.md → Rails, not frames`.

## Rules that get followed

- **A rule carries the failure it prevents.** The reason is load-bearing: it lets a reader decide a case
  the author did not foresee, and it tells a later maintainer when the rule may go. A rule nobody can
  give a reason for is deleted, not kept to be safe.
- **Condition, not instance.** Write the class the rule governs and the question that recognises a
  member of it. An incident is evidence for a rule, never its wording: a rule worded as one case is
  followed for that case and missed for every sibling.
- **A rule names its parent** in `dev/principles.md`. The parent is how a reader extends the rule to a
  case it does not name, and how a reviewer sees two rules pulling against each other.
- **Compliance must cost less than the bypass, or leave a trace.** A rule that is expensive to follow and
  invisible when skipped is skipped. Lower it to what will be done, or give it a carrier: a check that
  `python3 scripts/verify.py` runs, or a question in `dev/review.md`.
- **One emphasised line per section at most.** Emphasis everywhere is emphasis nowhere; the reader
  stops seeing it, including on the line that needed it.
- **Open lists, illustrative examples.** A list is open unless it is a catalog of what exists; an
  example shows the idea and is never a template to fill in. A table that maps a case to an answer
  invites lookup where the reader should be thinking.

## Hot text

Hot text is what a runtime loads into every session: the entry `AGENTS.md` for every session in this
repository, and the global core under `integrations/claude-code/rules/` for every session on the
machine. Each of its lines is paid for in every session, including the ones it does not concern.

- A line enters hot text only when a session would go wrong before it opens any file. Everything else
  lives in its home and is reached by a pointer.
- A hot line is one sentence ending in an arrow pointer to its home file in `dev/`. It never states a rule
  its home also states: two statements of one rule drift apart, and the reader trusts the nearer one.
- The guard: the canon checks in `python3 scripts/verify.py` require every Authorship fact to end with a
  resolving pointer and keep the Codex project chain within its byte limit; the same run prints the size
  of each entry point, the Authorship section and the global core against the merge base. Growth is
  printed, not capped: the reviewer judges whether a new line earns what it costs.

## What enters canon, and where the reasoning goes

A rule enters canon when the next engine session, with this canon, the code and the same access, would
get something wrong or waste work without it; anything else stays out, because every extra line dilutes
the ones that matter. This exclusion bias governs rules only. The reasoning behind a choice and the
options that were rejected go to `dev/decisions.md`, so nothing that was weighed is lost — it is filed
where a reader asks "why", not where they ask "what".

## The present-tense defect list

An engine file states what is and what is required now; git carries how it got there. Each of these is a
defect in any engine file outside the history-bearing artefacts below:

1. **A version reference** that describes a component ("since vN", a `Version:` header). A component
   describes itself by name. A spec whose version is its content keeps its own version log —
   `zettelkasten/_system/docs/batch-format.md` and
   `zettelkasten/_system/docs/manifest-schema/README.md` — and nothing else cites those versions.
2. **A phase or plan reference** used as a status or a justification. Refer to the contract by its name
   and heading.
3. **Rename or migration history** ("formerly X", "moved from Y"). A file is called what it is called.
4. **Release-note narrative** — who added what, when, after which review. A load-bearing decision is
   restated as an invariant; its reasoning goes to `dev/decisions.md`.
5. **A draft, supersedes or delta marker** on a document that is authoritative.
6. **A stage-of-evolution qualifier** ("the new", "pre-", "post-") on something that simply is.
7. **Scar tissue.** A reason restated at every point of use, or a rule explained through the bug that
   produced it. Name the rule briefly where it applies, give the reason once in its home, and point. A
   rule that needs loud defence everywhere is a design to fix, not a document to thicken.
8. **A tombstone** — a pointer left where a fact used to live. The old spot is deleted whole;
   findability comes from the home and the router.
9. **An appended correction** — a "now" or "update" line beside the line it contradicts. Rewrite the
   section to what is true.
10. **A reported absence** ("X is not covered", "no mechanism exists for Y"). It turns false with nothing
    to notice, and it puts the absent thing into the reader's context as if it were present. State what
    is; file what must become true as work. A boundary someone would otherwise cross ("this command does
    not touch owner data") is a contract, not an absence, and stays.
11. **A future state written as present.** A document written to the shape a later change will produce
    misleads for as long as that change is pending. Write it when the shape is real.

The single test behind all eleven: is this sentence true and useful to a reader who never saw the
change that produced it? `python3 scripts/verify.py` prints the count of version, phase and history
wording in SKILLs and engine docs against the merge base; a reviewer reads each new hit, because the
patterns also match legitimate text.

## History-bearing artefacts

Where the record of what happened is the content, the defect list does not apply:

- append-only logs, run telemetry and the CLARIFICATIONS archive — operational facts about past runs;
- the owner's records and knowledge notes;
- `docs/CHANGELOG.md`, whose entries describe each release;
- `dev/decisions.md`, where the evolution of a decision is the content: an entry holds the reasoning and
  its status, the rule it produced lives in the home the entry names, and when the two diverge the home
  wins;
- git history.

## References

- Refer to a skill by its command (`/minder:mem:lint`) and to a contract by its path and heading
  (`zettelkasten/_system/docs/lifecycle.md → Archive Contract`); never by a section number, a phase
  or a line number, all of which rot.
- Copy a heading from the opened target; never write one from memory. `python3 scripts/check_canon.py`
  resolves every path, heading pointer and command named in `dev/`, and every anchor into a contract
  document.
- A pointer says where, and nothing else. A hint beside it ("including the special case", "just in
  case") biases the reader as if the case were special.
- A positional reference ("the table above") breaks the first time content moves; name the heading.

## Document types

Each kind of text has a reader and a way it is loaded, and is written for both:

| Type | Where | Reader | Loaded |
|---|---|---|---|
| Entry | `AGENTS.md` | every agent session in this repository | hot, by the runtime |
| Global core | `integrations/claude-code/rules/` | every session on the machine, in any folder | hot, through the block the installer manages in the runtime's user home |
| Author canon | `dev/` | an agent changing the engine | on demand, from `dev/README.md` |
| Contract document | `zettelkasten/_system/docs/` | skills and scripts at run time; authors | by pointer |
| Skill body | `integrations/skills/` | the agent running the skill, often with nobody present | when the skill is invoked |
| Tick prompt | `integrations/scheduler/` | a scheduled agent, nobody present | pasted into a scheduler |
| Role frame | `zettelkasten/_system/roles/_run-frame.md`, `zettelkasten/_system/roles/_minder.md` | a role subagent | assembled into each role's prompt |
| User doc | `docs/`, `CONTRIBUTING.md`, `README.template.md` | a person | read on purpose |
| Script header | the top of each file under `scripts/` and `zettelkasten/_system/scripts/` | the next author | when the file is opened |

review: none — a catalog of what exists; the rules it serves are asked under Hot text and Language per class.

## Owns and Not here

Every file in `dev/` opens with an `Owns:` line naming the questions it answers and a Not here line
naming, for each neighbouring question, the file that answers it. The two lines are a border: a file
does not answer a question another file owns, and every file a Not here line names claims the question
back with a phrase of its own `Owns:` line. Write each Not here clause as the exact phrase from the target's `Owns:` line, so the
border is one string on both sides. `python3 scripts/check_canon.py` checks both directions.

## Stamps

A fact about something the engine does not own — a runtime's loading rules, a tool's flag, a
platform's behaviour — can change while the engine stays the same. It carries its status beside it:

- `LIVE <runtime> <version>, <date>, <probe>` — observed by running the probe on that version;
- `DOCS <date>` — read in the vendor's documentation, not observed;
- `INFERENCE <basis>` — reasoned from what is named, with the observation that would refute it.

A change that relies on a stamped fact re-runs its probe and restamps it. Two observations that conflict
are both kept, with the probe that tells them apart. A claim about a platform nobody here can run stays
`DOCS` or `INFERENCE` with its falsifier (`dev/verification.md → Probes`). The runtime facts the canon
cites live in `docs/runtimes.md`.

## Language per class

- The canon — `dev/`, the entry, contract documents, the global core, script headers and comments — is
  English.
- A SKILL body is English; what the skill says to a person is in that person's language.
- Shared documents for people — `docs/`, `docs/CHANGELOG.md`, `CONTRIBUTING.md`, the public README — are
  English: one text serves every user.
- What the engine shows one person — the update's digest, the human part of a release announcement, a
  clarification round — is in that person's language.
- Commit messages, identifiers and log fields are English.

An engine heuristic never depends on the owner's language or on the words they happen to use. A detector
keyed on one language's phrasing works for one owner and fails every other one without a sound; match
structure, not wording.

## No personal names or owner utterances

Engine text names no real person. Examples use placeholders; a skill that needs the owner's name reads it
at run time from the Identity section of the owner's SOUL. A worked example is written, never quoted out
of a record: a sentence with no name in it still identifies whoever said it.
`python3 scripts/check_no_personal_data.py` blocks the names it derives from the owner's registries and
any delimited span that matches a record or a source exactly. It misses a paraphrase and an undelimited
quotation, so the rule binds the author; the linter only catches the careless half.

## Universal floor or owner calibration

The engine ships to every user, so its text holds only what is true for any owner. A preference
particular to the person directing the work — how they like results presented, a review habit, a
favourite tool or model, a format they read best — is calibration. It goes to that person's own base
through `/minder:mem:capture-candidate`, where it reaches their sessions and nobody else's. The
presentation floor every owner shares is `zettelkasten/_system/docs/communication-baseline.md`, the
reasoning floor `zettelkasten/_system/docs/advisory-baseline.md`; engine text points at them and does not
restate them. When it is unclear whether a wording is floor or calibration, ask.

## What the engine tells a user is true about this run

Every message, digest, refusal and CHANGELOG line states what this run did, on this clone. Name the exact
command to run, not a verb ("commit it" invites the wrong command); write a moved file as "old → new";
make a refusal name the cause the reader can act on; never characterise what earlier runs did when this
run cannot see it; give each message one meaning. A sentence that promises a check, a diff or a safety
the run did not produce is a defect with the weight of wrong code.

## A prompt a person pastes holds only the paste

A file meant to be copied into a scheduler or another tool contains exactly what gets pasted. Its
explanation lives in the folder's README, as `integrations/scheduler/README.md` does
for the tick prompts: commentary inside the paste becomes instructions to the agent that receives it.
