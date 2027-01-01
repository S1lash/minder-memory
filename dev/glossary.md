---
registry:
  identity: term — the first column of the Terms table
  writers: an engine PR that changes the canon's vocabulary; the review reads the whole row
  readers: [scripts/check_canon.py]
  completeness:
    kind: closed
  checked_by: scripts/check_canon.py — rule glossary
glossary:
  # Immutable history: text written before a term was banned. A detector cannot tell a new
  # quotation from history, so nothing else is exempt. Adding a location is a reviewed edit here.
  exempt_history:
    - path: docs/CHANGELOG.md
      release_entries_through: "1.6.2"
---

# Glossary

Owns: what each thing in this engine is called, and which words must not stand in for it.

Not here → how text an agent follows is written: `dev/writing.md`.

One name per thing, used the same way in every engine file: a reader who meets two names assumes two
things. A banned synonym is checked across every engine file by `python3 scripts/check_canon.py`; a
word is banned only together with the sweep that removes it everywhere, in the same change. The rows
of the table below are the one place a banned word may appear, because there it is defined, not used.

review: none — the vocabulary table; the `glossary` rule of `python3 scripts/check_canon.py` checks every engine file against it.

| Term | Means | Banned synonyms | Exempt sites |
|---|---|---|---|
| user | a person who runs their own clone of the engine; the owner of that clone | friend, friends, end user | — |
| `friends` | an audience-tag value — one of the canonical values of the AUDIENCES registry; content the owner would share with their chosen close circle | — | `audience-field`, `audience-registry`, `audience-vocabulary-code`, `audience-parser-test` (each defined and parsed by `scripts/check_canon.py`) |
| owner | the person whose base a clone holds and whose data the engine works for; in the source repository the owner is also the maintainer | — | — |
| maintainer | the person who authors the engine in the source repository and releases it to the skeleton; a role a checkout holds, never a person's name | — | — |
| instance | one owner's running Minder Memory: a clone, the machines wired to it, and the scheduled routines that run against it | — | — |
| clone | a git checkout of a repository that holds the engine — the source repository, the skeleton clone a release is published from, or a user's clone; a worktree is a further checkout of a clone | — | — |
| skeleton | the public repository users clone and update from; the release assembles it from the source's engine and template paths, and it holds no owner data | public template, upstream template | — |
| engine | every path `.engine-manifest.yml` classes under `engine:` or `template:` — the code, skills, docs and seeds that ship to every user | — | — |
| contribution note | a file under `upstream-notes/` in a user's clone: an engine defect described for the user to forward upstream, drafted by their agent instead of an engine edit | — | — |
| base | the knowledge base inside a clone: the `zettelkasten/` directory, whose name is the owner's choice | — | — |
| owner data | everything in a base the engine does not ship — records, knowledge notes, hubs, constitution principles, live registries, state and logs; `scripts/lib/ownership.py` decides which paths are the owner's | — | — |
| record | a note in `zettelkasten/_records/` that `/minder:mem:process` writes from one source item — a meeting, an observation, a metric day — as the account of that event | — | — |
| knowledge note | an atomic note in the PARA folders of the base (projects, areas, resources, archive) holding one idea, decision or insight drawn from records and linked to them | — | — |
| hub | a synthesis note in `zettelkasten/5_meta/mocs/` that traces one topic across records and knowledge notes over time | — | — |
| lens | an outside-view prompt in its folder under `zettelkasten/_system/registries/lenses/`, described in `zettelkasten/_system/registries/AGENT_LENSES.md` and run on its cadence by `/minder:mem:agent-lens`; its output is an observation and proposals for the owner | — | — |
| role | a standing agent the owner defines in its folder under `zettelkasten/_system/roles/`, run on its cadence as a subagent of `/minder:mem:roles` | — | — |
| tick | one scheduled, unattended run: a scheduler routine loads a prompt from `integrations/scheduler/`, the prompt runs its skills, and `scripts/scheduler/close-tick.sh` closes it | cron job | — |
| batch | the changes one run of a pipeline skill made, described by its batch manifest and a Markdown summary in `zettelkasten/_system/state/batches/` | — | — |
| manifest | on its own, `.engine-manifest.yml`, which declares what ships, what never ships and what is retired; the per-batch JSON file is always called the batch manifest | — | — |
| seed | a file shipped to start a user's owner data, listed under `template:`, or under `engine:` when a skill makes the copy; the copy is made once and is the owner's; its kind — strip-seed, skill-seed or layered — is declared in the manifest's header | — | — |
| template | a path under the manifest's `template:` section, named with a `.template` segment; a note template is a file in `zettelkasten/5_meta/templates/`, and is called a note template | — | — |
| CLARIFICATION | an entry in `zettelkasten/_system/state/CLARIFICATIONS.md` through which a skill surfaces a judgement it will not make alone, with a conservative default, for the owner to resolve | — | — |
| migration | a script in `scripts/migrations/` that `scripts/run_migrations.py` runs once per clone, in order, during an update; its kind is `structural` or `heal` | — | — |
| retirement | declaring an engine path under `retired:` so that every update deletes it from users' clones, through `scripts/retire_paths.py` | — | — |
| published interface | a name or path something outside the clone holds: a scheduler routine's loader line, a link on a device, a host harness's check, the seeded README, a skill name | — | — |
| forwarder | a file kept at a published interface's old path that sends its reader to the new one, for as long as any supported release can reference the old path | — | — |
| host harness | the user's own agent setup on the same machine — global instruction files, skill directories, other managed blocks — beside which Minder Memory installs | — | — |
| concierge | an interactive skill that turns a plain-language request into a configured owner artefact through conversation, such as the role and lens creation skills | — | — |
| Minder Memory | the product's name in prose. The short form Minder Mem appears only where a text speaks of the short form. Slugs, paths, file names and URLs use `minder-memory`; environment variables and constants `MINDER_MEMORY_`; Python identifiers `minder_memory`. `mem` appears only in the command namespace `/minder:mem:<name>` and what derives from it: skill directories `minder-mem-<name>`, the agent `minder-mem-role`, the roles temporary prefix `minder-mem-roles-`, and `processor` and `captured_by` values `minder:mem:<pipeline>`. The MCP connector's tools are `memory_<verb>`. The product's former name is barred from new text; the places it may remain are `RESIDUE_EXCLUDE` in `scripts/check_update.py`, enforced by the post-update residue probe | — | — |
