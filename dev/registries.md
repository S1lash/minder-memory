# Registries

Owns: the registry header; closed and open registries; a row or a new registry; a row the engine ships; the spec sections of an owner registry; declaring a log's reader, kind and rate.

Not here → recipes for adding one more of each part kind: `dev/extending.md`.
Not here → the part-kind table: `dev/map.md`.
Not here → how a script or check is written: `dev/scripts.md`.

A registry is a file that holds a vocabulary or a table that other code and skills join on: the
manifest, the glossary, the source, domain, audience, tag and concept registries, the lens table.
Code and skills ask a registry; they never keep a copy of what it says.

## The registry header

Every registry opens with a `registry:` header stating, in the keys `scripts/check_registries.py`
requires: its `identity` (what one row is, and what joins on it), its `writers`, its `readers`, its
`completeness`, and what it is `checked_by`. The completeness check reads the header and never a
per-registry format, so a new registry costs a header, not new detector code.

- In a Markdown registry the header is YAML frontmatter under the one key `registry:`, beside any
  frontmatter the file already has; in a YAML file it is a top-level `registry:` mapping. A format
  that can hold neither (JSON) carries no header; its schema checks its shape.
- An engine registry carries the header in the file. A registry that is owner data in a live clone —
  seeded from a `template:` entry — carries it in the template; the checks read it there and apply it
  to the live file, so no header ever has to be written into an owner's file by hand.
- The checks find a registry through its row in `REQUIRED_REGISTRIES` of
  `scripts/check_registries.py`.

## Closed or open

- **Closed** (`kind: closed`) — every legal value is listed, and an unknown value fails a check.
  Choose closed when code branches on the value: an unlisted value would otherwise be handled by
  whatever branch it falls into.
- **Open** (`kind: open`, with its `buffer`) — new values arrive from the world, and an unknown one
  goes to the declared buffer for review instead of failing. Choose open when refusing a new value
  would lose real input.
- **Generated** (`kind: generated`, `by` its writer) — the rows are produced by a named writer, and a
  hand edit is overwritten on its next run.

## A row or a new registry

A new value of a vocabulary that exists is a row in its registry; the code that reads the registry
needs no change (`dev/principles.md`). A new registry is right only when no existing registry's
identity covers the key — two registries for one key are two answers that will diverge. A new
registry is a decision recorded in `dev/decisions.md`.

## A row the engine ships

A row every user should have reaches three places by three routes, and never by a hand edit of a
live registry, which is owner data:

1. **New installs** — the row goes into the registry's `template:` seed.
2. **Existing users** — a post-update step runs the skill that owns the registry's rows (for
   sources, `/minder:mem:source-add`), which is idempotent and leaves the owner's own rows alone.
3. **The owner's own base** — the same skill, run like any user's.

## The spec sections of an owner registry

Some owner registries hold engine text beside the owner's rows. Their template's header declares
`spec_sections:` and `owner_sections:`, classifying every heading exactly once. A spec section is
engine text: it changes in the template, and the live file's copy is written only by
`python3 scripts/lib/spec_sections.py --apply`, which refuses unless the live text equals a version
the engine shipped. `python3 scripts/lib/spec_sections.py --write-history` then records the new
version in `zettelkasten/_system/registries/spec-sections-history.json`, the provenance a user's
clone reads. Owner sections keep their own writers. The `template-live` and `spec-history`
invariants hold both sides.

A registry whose every section holds the owner's rows declares `prose_sections:` instead, with every
heading of the template in it (`PEOPLE.template.md`). The engine's text there is what stands between a
heading and its first table; the same writer keeps it current, section by section, and refuses and names
a text the owner edited. Tables, sections the template does not have, the order of the sections and the
`Last Updated` line are the owner's. The maintainer's live file is personal data, so its lagging text is
no finding here.

## Logs and other inflows

A new log, buffer or inbox source declares, where it is listed (its row in
`zettelkasten/_system/docs/write-territory.md → Files`, or its row in the source
registry):

- **its reader** — who acts on it, and on what signal. A log nobody reads is write-only, and its
  silence teaches nothing.
- **its kind** — a `measurement` (its own actor never reads it, so it cannot be gamed by the run it
  measures) or `state` (a later run reads it to decide).
- **its expected rate** when its producer is periodic, so that a check can notice silence; an
  irregular producer says `irregular` and gets no silence alarm, because an invented rate produces
  false alarms that train the reader to ignore real ones.

Every id a log carries resolves in exactly one registry
(`zettelkasten/_system/docs/write-territory.md → Telemetry ids`); a new emitter or id adds its row
there in the same change.

## What the contract's tables promise

review: none — a program compares them, in `python3 scripts/check_registries.py`.

`scripts/check_registries.py` holds the tables of the contract documents against the programs and
skills: a writer in the table of files writes that file (`write-territory`), a type of question
raised anywhere has its row (`registry-completeness`), a source's family has its branch
(`sources-routing`), an id the recorder writes is named (`telemetry-ids-guard`). A `note:` in the
output is what the program could not read off the code, or an owner's own row; look at it when the
line is yours, it refuses nothing.
