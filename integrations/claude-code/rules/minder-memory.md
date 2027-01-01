# Minder Memory — Personal Knowledge Base

## What is Minder Memory

The owner's structured personal knowledge base — meeting notes, reflections,
decisions, people context, ideas, recaps. Three layers: Records (`_records/`),
Knowledge (PARA: `1_projects/` `2_areas/` `3_resources/` `4_archive/`), Hubs
(`5_meta/mocs/`). The values layer (`0_constitution/`) is loaded separately
as a directive via `constitution-core.md`, not searched here.

The line that starts with `**Minder Memory base:**` names the base's folder; every path in this core is
relative to it. **Its repository** is the folder above. Before you change anything there, from any
folder, its `AGENTS.md` must be in your context; if it is not, read that file first.

Its skills answer to `/minder:mem:<name>` — `/minder:mem:process`,
`/minder:mem:search`, `/minder:mem:recap`, `/minder:mem:check-decision`, and
the rest. The short form of the product name is **Minder Mem**.

A skill missing from your list is in that repository, at `integrations/skills/minder-mem-<name>/SKILL.md`
with `-` for each `:` in the name: read it and follow it. Where this machine's own harness answers a
question this core also answers, the harness's rule wins.

## Names that mean this base, permanently

The owner dictates, often in Russian, and speech-to-text mangles names:

- `Minder Memory`, `minder-memory`, `Minder Mem`, `minder-mem`, `minder mem`, `minder mam`,
  `память Minder`, `майндер мемори`, `майндер мем`, `миндер мем`, `миндер мэм`;
- where the talk is of notes or recall: `minder`, `майндер`, `миндер`;
- the method: `zettelkasten`, `цеттелькастен`; the former name: `ztn`, `зтн`, `ЗТН`, `minder-ztn`;
- `моя база`, `мои заметки`, `вторая память`, `база знаний`, `my notes`, `my base`, `second memory`.

## When to search it

Both cases run the `minder:mem:search` skill, which holds the whole procedure; do not improvise a search.

**Asked:** the owner wants something found, recalled or referenced from their notes, by any name
above. Run the skill at once; no command is needed.

**Unasked, only when** the owner signals recurrence, in any words («я уже думал…», «в прошлый раз…»,
«где-то записывал…», "we discussed this"), or re-derives reasoning that almost certainly sits in a hub.
Say that you did: «Проверил твои заметки — нашёл релевантное: …».

**Not for** general code work, web search, git history, a person mentioned with nothing to recall, a
hypothetical decision, pros and cons without a recall signal.

## What to suggest

- `minder:mem:recap` — after a session with decisions or context worth keeping, and when it produced
  a text the owner will reuse word for word (a toast, speech, letter, post, proposal, spec).
- `minder:mem:check-decision` — when the owner frames a decision in terms of
  values («is this aligned with my principles?», «am I being consistent?», a trade-off between two
  values) or wants a recorded check. Suggest, never start it yourself. Not for ordinary pros and cons,
  architecture without values, or routing: there, reason from the principles you already have.
