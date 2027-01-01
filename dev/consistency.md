# Consistency

Owns: the sibling study; matching an existing part's shape; extracting what two parts now share.

Not here → skill reuse: `dev/skills.md`.
Not here → recipes for adding one more of each part kind: `dev/extending.md`.

A new part joins parts that already exist, and a reader who knows one of them should know the new one on
sight. Parents: `dev/principles.md → One home per fact` and `dev/principles.md → Extension by declaration`.

## The sibling study

Before making any new part — a skill, a script, a check, a registry, a migration, a doc, a lens — find
its closest existing siblings and read them whole. `dev/map.md` lists every part kind and where its
members live. Write down the shape they share: structure and section order, naming, how they take input
and report output, how they refuse and fail, what they log, how they are tested, where their
documentation lives.

The study is what replaces being told the house style. A part built without it invents a second
convention, the next reader has to learn both, and the next author copies whichever they happened to
open. The study is also where reuse is found: a sibling that already does half the job is the first
candidate to extend.

## Match, or say why not

The new part takes the shape its siblings share. Where it departs, the change description says why. If
the reason holds for the siblings as well, the siblings change too — in the same change, or as named
work — and two shapes never sit side by side without a stated reason.

## Extract what two parts now share

When the new part needs logic an existing part already holds, the logic moves to a shared home in the
same change and both parts call it; it is never copied. The homes:

- code shared by scripts → a module under `scripts/lib/`; the bar for landing there is more than one call
  site;
- a procedure two skills follow → a script or a contract document both point at, never a step inside one
  of the skills (`dev/skills.md`);
- a vocabulary or a set of allowed values → a registry (`dev/registries.md`).

A permanent check lives in a permanent script; a migration may import it, never the other way round, so
that retiring the migration cannot take the check down with it
(`scripts/migrations/README.md → Helpers beside a migration`).

## The pair is the unit

When two artefacts must agree — a declaration and the store it describes, a managed block and the
links it names, a template and its live sibling — they are protected, changed and tested as one
unit, and where possible one source generates both. The failure is a change that moves one side: a
declaration renamed while its store keeps the old name fails the next run on a name the owner never
wrote.

## One core for every entry point

A behaviour reachable through several entry points — the interactive skill and the shell script, a tick
and a manual run, the update on one device and the sync on another — lives once, at the point every path
crosses, and each entry point calls it. A fix placed in one entry point leaves the others carrying the
defect. `/minder:mem:update` and `scripts/sync_engine.sh` both call `scripts/lib/landing.py`,
`scripts/retire_paths.py` and `scripts/run_migrations.py` rather than each doing the work its own way; the post-update probes live in
`scripts/check_update.py`, not in the skill's prose.
