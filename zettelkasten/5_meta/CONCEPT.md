# Minder Memory: the idea

Why the system exists, what its layers are for, where it comes from and where it stops scaling. It
binds nobody: the rules stand in the documents named here, each in one place.

| Looking for | Read |
|---|---|
| The operating philosophy every skill runs by | `_system/docs/ENGINE_DOCTRINE.md` |
| How a transcript is judged | `5_meta/PROCESSING_PRINCIPLES.md`; the steps: the process skill |
| What a record, a note, a hub looks like | `_system/docs/formats.md`; templates: `5_meta/templates/` |
| How a concept is named, and its types | `_system/registries/CONCEPT_NAMING.md`, `_system/registries/CONCEPT_TYPES.md` |
| Where a note goes | `_system/registries/FOLDERS.md` |
| The constitution | `0_constitution/CONSTITUTION.md` |
| Why a choice was made (`ADR-NNN`) | `dev/decisions.md` in the repository root |

## Philosophy

Minder Memory is a personal second consciousness: not an archive, not a task list, not a CRM. It
thinks alongside its owner: keeps the context, sees links between domains, follows how a thought
changes.

**Better to capture too much than to lose a fact.** A missed insight is a link lost for good; a
superfluous note costs a minute at the next sweep.

It is built for one person with many contexts: work, career, growth, therapy, business ideas,
relationships. The value appears where they meet: an insight from therapy explains how the owner
delegates at work, a decision at work starts an idea for a product.

Processing is automatic because friction kills adoption: a system that asks for approval of every
transcript is dead in its second week. Noise is the price of completeness. Sweeps remove it later,
and what a run cannot decide becomes a question the owner answers when it suits them.

The order of the steps is fixed; the judgements inside them are a model's. "More than two topics:
split" fails when the topics are interwoven, and "a project is mentioned: tag it" fails when the
mention is only context. What a rule can decide completely, a program decides.

## Three levels of value

| Level | Question | Layer | Holds |
|---|---|---|---|
| Search | "What did we discuss with Ivan in March?" | Records, `_records/` | What happened, one per transcript: a searchable log, not knowledge |
| Context | "What did we decide about API v2?" | Knowledge, PARA folders | One thought, one decision, one idea per note, worth reading without its source |
| Synthesis | "How has my view of delegation changed in half a year?" | Hubs, `5_meta/mocs/` | What is understood now, every step that led there, and links across domains |

A knowledge note points at the record it came from, never at the transcript: the record is the
anchor. Everything on one topic lives in one hub file and not in two (one for the state, one for the
history), because a reader who has to switch between files loses the context.

Above them stands the constitution: how agents act on the owner's behalf. The other layers capture
first, because what is not written down is lost. The constitution is curated first, because noise in
the rules makes an agent behave like somebody else.

## Three examples

**A status meeting.** Half an hour with Ivan about the API: tests are written, small problems on the
test stand. The result is one record with a summary, four tasks and two people, and one line in the
hub's map. A knowledge note appears only if something was decided: a structure for the payload that
was chosen over another one is a decision; "the tests are done" is not.

**A therapy session.** An hour, four topics: delegation, boundaries, energy, burnout. The result is an
observation as the anchor and four knowledge notes, one per insight, linked to each other. The first,
"delegation is an act of trust, not of weakness", also changes how the owner sees work: they do not
hand Ivan the technical lead, and the reason is their own trust and not Ivan's readiness. So the note
is linked with the hub of the work project. This crossing is what the system is for.

**A mixed meeting.** Oleg talks about the budget and a project, and then about Ivan's career. The
result is one record for the meeting and one knowledge note about the career conversation, extracted
from it. A passing remark about clients in another region becomes one line of the record. Half a year
later that line may be the first trace of a localisation project.

## A question that gives something back

An answer that joins several notes can itself become a note or a hub. It is worth keeping when it
draws on three or more notes, says something none of them says, and concerns a topic that will go on.
A lookup ("when do I meet Ivan?") or a plain list is not.

## Using less of it

The layers can be adopted one at a time. Records alone answer "what did we discuss?" and suit somebody
who mostly sits in meetings. Records and knowledge answer "what did I decide, and why?". Hubs add
synthesis, evolution and links between domains, and are worth their upkeep for a person with many
contexts. How eagerly each principle is applied is a personal setting:
`PROCESSING_PRINCIPLES.md → Values Profile`.

## Origins

| From | Taken | Different here |
|---|---|---|
| Niklas Luhmann, Zettelkasten | Literature notes and permanent notes; one card, one thought; links matter more than hierarchy | Permanent notes are extracted automatically; a third layer for synthesis |
| Tiago Forte, PARA | Projects, areas, resources, archive; order by how actionable something is | Records stand beside PARA and hubs above it; PARA does not say how a note is made |
| Nick Milo, Maps of Content | A map gathers the notes of a topic once it has mass | A hub also says what is understood now and how that changed; it is created by itself |
| Andy Matuschak, Evergreen notes | Notes about concepts, not sources; complete in themselves | Matuschak argues for thinking by hand; extraction by a model is the price paid for the system being used at all |
| Andrej Karpathy, LLM wiki | Raw feed, articles, topic pages; the model does the work, continuously | People, links across domains, evolution, sweeps, a personal profile |

## Where it stops scaling

| From about | What gives | What to change |
|---|---|---|
| 200 names and aliases | The index of people is rebuilt on every run | Build it incrementally |
| 50 hubs | Whole hubs are loaded while processing | Load what is understood now, the rest on demand |
| 500 notes | The lists of tasks and events | Append instead of rewriting; archive what is closed |
| 1000 notes | Links made by hand and by judgement | Add search by meaning |

Curated links answer what one knows to ask for: "find my note about X". They are weak at "what else
belongs to X that I have not thought of?". The way in today is the catalog `_system/views/INDEX.md`,
one line per note, principle and hub, and then text search. Search by meaning would add to the links
and not replace them: a link is a deliberate statement, a similarity is a guess worth looking at.
