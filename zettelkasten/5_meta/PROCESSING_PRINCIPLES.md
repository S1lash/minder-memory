# Processing principles

Sections 1–8 are the **eight processing principles**. They govern every decision made while a
transcript is processed, and they lean towards inclusion: better to capture too much than to lose a
fact. They are not routing rules but the values a model judges by. The sections after them are
mechanical specifications (the `projects:` axis, the attributes of a decision, the values profile)
that apply together with the principles.

A pipeline that reads or judges transcripts loads this file when it loads its context, and it holds
for every step after that.

---

## 1. Capture First, Filter Never

Everything said with intent (not a slip, not a repetition) is captured. No fact is too small: small
facts are what links between domains are made of.

**In practice:**
- A passing mention becomes a line in the record; it is not dropped.
- "By the way, the clients in the other region have trouble with this API too" is one line in Key
  Points, and half a year later it may be the link to a localisation project.
- Not sure whether to include it? Include it. A false positive is cheap (a minute at a sweep); a false
  negative is expensive (a link lost for good).

**Antipattern:** "This is a trifle, I will not write it down" is FORBIDDEN.

---

## 2. Importance Gradient — Weight, Don't Discard

Not everything captured matters equally. The weight is given by STRUCTURE, not by filtering:

| Importance | Format |
|-----------------|--------|
| A decision (a choice between alternatives) | A knowledge note of its own |
| A key thought or insight | The section of key thoughts, and possibly a knowledge note |
| A fact, context | A line in the record's Key Points |
| A passing mention | A line in the record's Key Points (not in knowledge) |

The gradient decides the FORMAT and never filters. A passing mention still lands in the record; it
only does not become a knowledge note.

**Antipattern:** deciding that something is "not important enough" and leaving it out altogether.

---

## 3. Connection Awareness

While processing each transcript, look actively for three kinds of links:

- **Causal:** this was decided BECAUSE that happened
- **Evolutionary:** this thought DEVELOPS or CONTRADICTS an earlier one
- **Structural:** this belongs to the SAME domain, project or topic

Links are written as:
- `[[wikilinks]]` in the links section (`## Связи`) of a knowledge note
- hub updates (the chronological map and the current understanding)
- `extracted_from` in the frontmatter (record → knowledge note)

**In practice:** read the transcript with the loaded context in mind. Ask of every new fact: "Does it
confirm, develop or contradict something I already know?"

---

## 4. Cross-Domain Permeability

The most valuable insights live WHERE DOMAINS MEET. For EVERY transcript ask: does anything here
change the understanding in ANOTHER domain?

**Threshold: about 30% confidence.** If a thought MAY matter to another domain, record the link. False
positives are cheap, false negatives are not.

**Examples:**
- An insight about delegation from therapy → work (handing over a project, leading a team)
- An architecture decision at work → an idea for a personal project
- A reflection on career → the way the team works

**Result:** more `[[wikilinks]]` and hub updates in places that are not obvious.

---

## 5. Evolution Tracking — Accumulate, Don't Deduplicate

Knowledge ACCUMULATES; it is not DEDUPLICATED. If X was decided in January and changed to Y in March,
both notes stay.

A hub follows the evolution:
- `## Текущее понимание` holds the LATEST state
- `## Changelog` shows HOW we got here (append-only)
- `## Хронологическая карта` shows EVERY point on the timeline

**Antipattern:** "January's note says this already, I will not repeat it" is WRONG. The new mention may
carry a new context, a feeling or a nuance. Record it; the hub shows the evolution.

---

## 6. Action vs Knowledge

Tasks and knowledge often live in one sentence: "The API has to be redone, because the present nesting
does not scale."

**An item of both kinds is recorded TWICE:**
- Action → `- [ ] Redo API v2: the nesting of payment_details` (a task in the record or note)
- Knowledge → "The present nesting does not scale when payment methods are added" (an insight → a
  knowledge note or an entry in a hub)

Do not choose one. Record both.

---

## 7. People — Capture Every Deliberate Mention

Every DELIBERATE mention of a person is captured: those who took part, and those who were TALKED
ABOUT.

**Three levels** (for a person in the registry):
1. **Participant** → a backlink in the profile and an entry among the people mentioned in the record
2. **Discussed** → a backlink in the profile and the context of the discussion
3. **New context** (role, skill, relation) → the profile is updated

**A recognised person:** first name with surname, or a learned alias, matches exactly one person of the
registry:
- the id goes into the note's `people:`, and a link to the person into the text
- the tag `person/{id}` goes into the note's `tags:`. Nothing is added to
  `_system/registries/TAGS.md` by hand: it is a census of use, rendered by
  `_system/scripts/render_tags.py`, and a new tag appears there by itself

**A person not known yet** becomes a candidate with a marker; lint or the owner makes a person of it.
- Everything not recognised exactly is a candidate: the marker `<!--cand:ID-->` in the text, the
  candidate's number in `people_pending:` of the frontmatter, an occurrence in
  `_system/state/people-candidates.jsonl`
- No profile and no row of `3_resources/people/PEOPLE.md` is created while processing. A person is born
  only from a candidate: through `/minder:mem:lint` by its measured rule, or by the owner's decision
  (`_system/docs/people.md → Invariants`)

**Antipattern:** "This person was only mentioned in passing, I will not record them" is FORBIDDEN (when
the mention is deliberate and not a slip).

---

## 8. Preserve Texture and Narrative

Transcripts have TEXTURE: feelings, exact wording, metaphors, narrative arcs. That is not noise; it is
the context that keeps a note ALIVE.

**Kept in knowledge notes:**
- Direct quotes, where the wording says more than a retelling (as `> "quote"`)
- The emotional context ("was irritated", "felt sure for the first time")
- The author's metaphors and analogies
- The narrative arc (how it was → what happened → what was understood → what was decided)

**Not kept:**
- Filler words, repetitions, stutter (artifacts of transcription)
- The logistics of a meeting ("let's move it to 15:00", unless it carries context)

**In records** texture matters less: records are facts, decisions and tasks. A quote is fine where the
key wording itself matters.

---

## 9. Project Tagging — Primary-Topic Only

`projects:` frontmatter array carries **one semantic only** — primary topic
of the record/note. The field does NOT carry umbrella context, peripheral
relevance, or graph-style backlinks; those signals already live in
`tags:` (`project/foo`), `concepts:`, `[[wikilinks]]` in body, and hub
`related_notes`.

### Definition of «primary»

A project is `primary` for a record if removing all references to that
project would make the record lose its core meaning. The test:

> "Take every mention of this project out of the record: does it lose its meaning?"

"Concerns", "touches", "mentions" are not primary. Only "is *about*" is.

### Cardinality

- **Strict default:** exactly 1 element.
- **Boundary exception:** 2 elements ONLY when the record is a genuine
  cross-project decision/meeting (e.g., a joint roadmap review spanning
  project A and project B). Must be annotated in body with explicit
  «boundary case» language.
- **Never:** 3+ elements. The frontmatter `projects:` array is NEVER
  used as an «umbrella tag cloud».

`/minder:mem:lint` Scan A.8 warns on any `projects.length > 2`
(`projects-array-overcount`), and on `projects.length == 2` without a
`boundary` annotation in body (`projects-array-2-without-boundary-marker`).

### What goes elsewhere (not in `projects:`)

| Signal | Goes to |
|---|---|
| «record touches some-project peripherally» | `tags: [project/some-project]` |
| «record discusses an abstract concept relevant to a project» | `concepts: [...]` |
| «specific reference / dependency on another note about a project» | `[[wikilink]]` in body |
| «cross-hub connection between two distinct project topics» | hub frontmatter `related_notes` or hub body «Cross-Domain связи» |

The `project/{id}` tag is therefore **an independent axis, not a projection of
`projects:`** — nothing in the engine derives one from the other. The note's
producer writes both, each carrying its own meaning: `projects:` says «this note
is *about* the project», the tag says «this note *touches* it». A note can carry
the tag without the membership, and retiring an identifier migrates the two
surfaces separately.

**Eligibility** — whether a given identifier may occupy the `projects:` axis at
all is decided by the Identity Contract (`_system/docs/lifecycle.md → Surfaces — roles, not paths`); this
section owns only what requires judgment at extraction time.

### Why this matters

- Hub `## Хронологическая карта` is a **derived view**: every record where
  this hub's project is `primary` belongs in the map. With strict
  semantics, hub-completeness becomes an invariant, not a metric.
- Lint scan can detect drift at write-time, not via post-factum audits.
- Cross-project search still works through `tags:` axis (umbrella) without
  polluting primary-classifier semantics.

### Migration & enforcement

- `/minder:mem:process` projects-extraction prompt enforces primary-only at write.
- `/minder:mem:lint` Scan A.8 catches drift in existing records.
- `/minder:mem:process --reprocess-corpus` re-derives `projects:` arrays for the
  corpus when the prompt strict-semantic changes (rare).

> **See also:** `1_projects/PROJECTS.md` — the registry that lists which
> identifiers are projects and which are trajectories.

---

## Enhanced Decision Tracking

Decisions are among the most valuable knowledge notes. A decision is recorded with:

- **Alternatives considered:** which options there were and why they were rejected
- **Who decided:** who took the decision (and who influenced it)
- **Scope:** `final`, or `tentative` (it may still change)
- **`supersedes:`** a link to the note it replaces, when it revises an earlier decision

**Implicit consensus.** Not every decision comes with the words "we decided". Recognise the silent ones
too: the participants discuss options and move on to the next topic, having settled on one without
saying so. Such a decision carries `decision_style: implicit_consensus`.

**Decision markers to scan for** (in the language of the transcript; Russian given as the example):
- Explicit: «решили», «договорились», «будем делать», «выбрали», «утвердили», «отложили», «пока так»,
  «по итогу»
- Implicit: repeated agreement, lack of objection, «ну давай так и сделаем», default acceptance

---

## Values Profile

The principles are universal; how STRONGLY each applies is personal. Every instance of Minder Memory
states its own profile in `_system/SOUL.md` (`## Working Style`, `## Values`). Where it says nothing,
the defaults below hold.

### Parameters

```yaml
capture_threshold: low | medium | high          # how strong a signal must be to be captured
atomization_depth: fine | coarse                # whether insights are split into atoms
cross_domain_sensitivity: low | medium | high   # how readily domains are linked
texture_preservation: rich | minimal            # quotes, feelings, narrative, or plain facts
hub_creation_threshold: low | high              # how many notes on a topic make a hub
action_bias: knowledge-first | task-first
```

### Defaults

```yaml
capture_threshold: low          # Capture First, Filter Never
atomization_depth: fine         # one insight = one note
cross_domain_sensitivity: high  # 30% threshold
texture_preservation: rich      # quotes, feelings, narrative
hub_creation_threshold: low     # three knowledge notes on a topic → a hub
action_bias: knowledge-first    # knowledge matters more than tasks
```

The defaults favour ACCUMULATION and LINKS over task management. Tasks are captured, but they are not
the main value.
