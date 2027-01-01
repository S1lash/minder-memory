# Skills

Owns: the shape of a skill; skill descriptions; unattended skills; what a person reads from a skill; skill discovery; skill reuse.

Not here → recipes for adding one more of each part kind: `dev/extending.md`.
Not here → how a script or check is written: `dev/scripts.md`.
Not here → how text an agent follows is written: `dev/writing.md`.

A skill owns one procedure. These rules hold for every skill the engine ships; what a single skill
does is in its own SKILL.md.

## Where a skill lives

The source of truth is SKILL.md in the skill's directory under `integrations/skills/`.
Everything else that holds a skill — the discovery entry under `.claude/skills/`, the user-level
link under `~/.claude/skills/`, the real-file copy in the skeleton — resolves to that source or is
built from it, so an edit anywhere else is either invisible or overwritten. Editing a skill or a
rule needs no rebuild: the user-level links land on the source. A machine that refuses links holds
copies, and there the installer is run again.

A skill's name (`minder:mem:<name>`) is what users type and what their tick prompts invoke: once
shipped it never changes.

## The shape of a skill

- **When to invoke** comes first, and **Do not invoke for → `<neighbour>`** follows whenever a
  neighbouring skill could be mistaken for this one. A skill with no such neighbour does not invent
  one.
- **Rails inline, data by pointer.** The reasoning a skill applies stays in the skill, written as
  reasons, so the agent can handle a case the text did not foresee. A list, a schema, a registry or a
  contract is read from its home by pointer (`file → heading`); a copy inside the skill becomes the
  older of the two the day the home changes.
- **A long skill says where to resume.** A skill whose run can outlast the session's context names
  the state it resumes from (a file it writes, a step it can detect as done), so a session that lost
  its context restarts at the right step instead of from the top.
- **Examples run.** Every command and example in a SKILL.md is executed as written before the
  change closes; a flag that does not exist or an argument that fails on the error path is found
  there, not by a user.
- **A contract change reaches every caller.** Changing what a skill reads, writes or returns means
  updating every skill, prompt and script that calls it in the same change (`dev/closure.md`).

## Descriptions

The `description` in the frontmatter says what the skill does and when to invoke it, in that order,
in the words a matching request would use. It stays short: a runtime matches requests against it and
lists it in every session, so its length is paid in every session, and a listing that runs out of
room is truncated without notice. Internal vocabulary belongs in the body, not in the description.

## Unattended skills

A skill that runs in a tick or a role run has nobody to ask. It therefore:

- **never waits on a person** — no prompt, no confirmation, no pause for input;
- **surfaces judgement instead of deciding it silently.** When a case is not settled by its rules,
  it consults, in order, the owner's `zettelkasten/_system/SOUL.md`, the constitution, and
  `/minder:mem:check-decision`;
  what remains open becomes a CLARIFICATION with a conservative default
  (`zettelkasten/_system/docs/clarifications.md → When to ask`), and the run goes on;
- **names a default it took** with nobody present in its run report, and never stores it as the
  owner's answer — the owner answers at the next interactive moment;
- **never silently changes owner-curated state** (`zettelkasten/_system/SOUL.md`, the people and
  project registries, hubs): it adds or surfaces, and leaves rewriting to the owner;
- **respects the locks** declared in `zettelkasten/_system/docs/locks.md → Who excludes whom`,
  and aborts rather than overlapping a run that holds one;
- **changes neither the engine nor the machine.** It edits no engine path, re-wires nothing outside
  the clone and runs no installer, in every clone role. A defect it meets is reported in a
  CLARIFICATION or the run's failure note, never fixed in place;
- **owes its steps and proves them.** Every mandatory step is in the ledger with a proof read from what
  the step left behind (`dev/map.md → The tick list`); a step put off is named, with its reason, and the
  run says it is partial;
- **leaves an audit trail** in its own log, so a run can be understood afterwards without being
  repeated.

## What a person reads

Anything a skill shows a person — a clarification round, a digest, a lens observation, an error —
opens with the point in one or two plain sentences, uses no internal terms (a person does not know
what a batch, a tick or a lens is unless the text tells them), and puts file references at the end.
It is written in that person's language; the SKILL.md itself is English (`dev/writing.md`).
Everything it states is true about this run: what was done, the exact command to run next, the old
and new path of anything moved.

A skill that writes outside the base — an export, a shared page, a message — honours the privacy
trio each entity carries (`origin`, `audience_tags`, `is_sensitive`, defined in
`zettelkasten/_system/docs/formats.md → Privacy Trio`): the most restrictive
value decides what may leave.

An interactive skill that sets something up for a person — a concierge — reaches every option the
engine supports, not a convenient subset, and is tried with simulated users of different shapes
(an empty base, a long-running one, a person who does not know the vocabulary) before it ships.

## Skill discovery

review: none — the wiring is a fact checked by the `skills-discovery`, `skills-agents` and `skill-set-source` invariants, not a judgement.

Claude Code finds a skill through two layers that reach the same source: the project entry under
`.claude/skills/` (the only one a cloud routine sees) and the user-level link the installer makes
(active from any folder). Both are described in `dev/map.md → Machine wiring as built`; what each
runtime discovers, and how that was proven, is `docs/runtimes.md`.

## Skill reuse

A procedure two skills need lives in a script or a contract doc that both call, never as a step of
one skill that the other restates. To use what another skill does, invoke that skill; copying its
logic produces two versions that diverge on the next fix. Before writing a new step, search the
existing skills and scripts for one that already does it (`dev/consistency.md`).
