# People

How a person is born, counted and compared. What forgetting, merging or renaming one has to move: `lifecycle.md`. Who
writes which file: `write-territory.md`.

People enter the base one way, and the owner answers only the questions that need what the owner knows. The executable home is the people core: `_system/scripts/people_lib.py` (names, markers, the journal and its fold, edits, `check`) and `_system/scripts/people_core.py` (every write). History from before this lifecycle is converted by `_system/scripts/people_backfill.py`, run as `/minder:mem:lint --people-backfill`.

## Mention counting

Counted by `people_lib.count_mentions`, written by `people_core.py recount`.

- `Mentions` — the number of `*.md` files under `_records/`, `1_projects/`, `2_areas/`, `3_resources/` and `4_archive/` (except `3_resources/people/`) whose `people:` names the id. One file is one mention, however often the person is named in it
- `Last` — the latest `created` among those files
- `recount` writes both columns for every row of `## People` and `## Stale People` and orders `## People` by `Mentions` descending, then by id; in the same rows it corrects a `Profile` cell that denies an existing profile. The people core calls it after every operation that changes `people:` or the registry; `/minder:mem:process` calls it when its notes are written, `/minder:mem:lint` when the counts are behind. The two columns are never written by hand

## Profile template

The one person profile template is `5_meta/templates/person-template.md` (its first ```` ```markdown ```` block). `people_core.py create` writes a profile from it and from nothing else; `created` and `modified` are the UTC day of the decision. A registry row whose profile is missing gets one from the same template, holding only the row's name, role and organisation: `people_core.py attach` makes it together with the first link, and the conversion of the history for every such row. When the profile lies in the archive, `/minder:mem:resolve-clarifications` moves it back by hand after a yes.

## Invariants

1. **One way to be born.** A row in `## People` and its profile appear only through `people_core.py create`, from a candidate. The one exception is the `## Owner` row, written by `/minder:mem:bootstrap`. Checked by `people_core.py check` (`registry-row-without-provenance`) at the `/minder:mem:process` final gate (the gate fails), in the nightly `/minder:mem:lint` (an item) and at the end of `/minder:mem:resolve-clarifications`. Before a base has converted its history the check stays quiet, since every row there predates the lifecycle; that «before» is the recorded completion of the registry stage (`_system/state/people-backfill.json`), never a guess from the registry — a row nobody can explain would otherwise switch off the check that exists to name it.
2. **Everything not recognised exactly is a candidate with a marker.** A mention not recognised exactly gets a candidate id, a marker `<!--cand:ID-->` in every allowed place of every file where the name means this person, and the id in `people_pending:` of that file's frontmatter. When the mention is linked, a file gets the person where the mention has a marker, or where the text names them; the record the mention was heard in gets them in any case. The person's profile gets a line under `## Упоминания`; a profile without that section is given it at the end, and taking the answer back removes it again when nothing else stands there. A file that only carried the pending id and never names the person loses the id and gains nobody (`dropped` in the decision). A link counts as a place of the mention: when no file an attached mention is recorded in links its person, `check` says so. A place where the same first name means somebody else — another surname follows it, or the text says so — carries no marker of this candidate, because one answer signs every marked place. Neither does an ordinary word that looks like a form of the name: the conversion of history skips a match written with a small letter unless the mention itself, or its quote, writes the name only so («мама»). A block id (`^task-…`) is never a place: a marker inside it or right after it cuts the id short, and `check` names it `marker-misplaced`; a marked or linked place followed by the surname of another registry person is `marker-on-namesake`, and `correct` settles it.
3. **Every decision is addressed by a candidate id and is exactly reversible.** A decision in `_system/state/people-resolutions.jsonl` carries its edits; undoing it is a `detach` decision whose own edits return the files to their state before the undone decision: the line, the field and the key go back to the place and the form they had. An id another mention or a later link still needs stays. **An undone answer stays undone:** no run gives it to that mention again — not by a learned alias, a repeated dismissal, the context, automatic creation or the conversion of the history (`E_UNDONE`), also after the person was merged or renamed. The owner may answer anything, the same answer included. **A single place is corrected without undoing the answer:** `people_core.py correct` takes places away from a mention, or gives them to the person they name. For a mention still open it is one `correct` decision; under a standing link it is a `detach` and the same answer for the places that are left. A link the owner took out of a note by hand is not put back: `check` reports the decision as `decision-drift`, and `person-detach` records what the owner did.
4. **Exact recognition is the model's judgement, not a recorded decision.** When `/minder:mem:process` recognises a name as a person the registry already knows, it writes the link and the id into `people:` itself: no candidate, no occurrence, no line in `people-resolutions.jsonl`. Nothing afterwards can tell that reading apart from a mistake — the mention line it writes is what `Mentions` then counts. That is deliberate: a base where every named mention became a question would ask about nothing else. It is named here because an invariant list that passes over it would imply every person-link in the base is backed by a decision, and the ones from exact recognition are not. Everything NOT recognised exactly falls under invariant 2 and is a candidate with a marker, decided and reversible.
5. **Automation is only what was measured.** Names are compared in one place (→ Comparing names), and what it calls a question is a question on every path. Applied on its own: exact recognition, a learned alias, a repeated dismissal of the same full name the owner dismissed as not naming a person, automatic creation under the rule below. Linking a candidate by context is automatic only under `attach_context: auto`.
6. **One question, once.** One probable person is one `person-cluster` item, updated in place. A decided candidate is never asked again. A candidate settled by a learned alias or a dismissal key is decided without a question — and only «this is not a person» becomes such a key, because a mention dismissed as a one-off says nothing about the name coming back. A new mention of a bare name is a new question carrying the past answer for that name in `Prior answer`.
7. **Inconsistency is visible.** `people_core.py check` finds the consistency classes deterministically, in the same places as invariant 1.
8. **History is converted whole** — on every base, by a run that does not depend on the schedule and continues after an interruption (`people_backfill.py`).

## Person id

`firstname-lastname`, lower case, hyphens, no spaces: the first name as the owner says it plus the surname. Two people
of one name: the later id gets the role as a suffix (`ivan-petrov-dev`). An id without a surname only by the owner's
decision. The program builds the id (`people_lib.identity_slug`); automatic creation needs a non-empty one (R8).

## Comparing names

`people_lib.compare_names` is the one comparison of a written name with a person; recognition, learned aliases, the owner's name, the conversion of history and the creation rule all use it. They compare the name as it was written, every word of it; only the surname's stem and its distance are read from the last word. The name data is `_system/scripts/name_variants.yaml` with the owner's `name_variants.local.yaml`.

- A first name has one stored key and may have several: a short name that serves several full names (`shared:`) may be any of them. Two first names may be one when they share a key.
- **Same** — the first names share a key and the surnames have one stem; or an alias equals the written name as a whole, which is the owner's own answer and outweighs the next line. An alias in another spelling answers only when the person's own first name agrees with the written one; when they share no key, the answer is only «possible».
- **Ask** — it would be the same, but the names are of two different people: two full first names («Александр» and «Александра», `distinct:`), or a short name of both beside a surname of the other sex («Саша Примерова» and «Александр Примеров»). Only the owner settles it: recognition returns the people under `ask` and leaves `exact` empty, and the core refuses to link the mention to anybody without the owner, whoever of the registry the question is about (`E_NAME_QUESTION`).
- **Possible** — the first names share a key and nothing else decides. A bare first name is never more than this.

A profile that exists and cannot be read stops the comparison (`E_PROFILE_UNREADABLE`): without its aliases the person would look like somebody else. A missing profile only means no aliases.

## Automatic creation

`/minder:mem:lint` turns a cluster of candidates into a person on its own (`people_core.py create --basis rule`, under `create: auto`) only when **all** of these hold:

- **R1.** At least one occurrence of the cluster was captured by `/minder:mem:process` from a transcript or a note, and its quote contains the first name and the surname.
- **R2.** That occurrence has a role hint and an organisation hint.
- R3–R5 are checked for **every** surname heard in the cluster's occurrences.
- **R3.** No person in the registry has the same surname stem, or an alias that is this name.
- **R4.** No person in the registry has a first name that may be the same and a surname stem within `SURNAME_DISTANCE_MAX` edits.
- **R5.** No `Old ID` in `## Removed` equals the proposed id or starts with the proposed id followed by `-`, and none has a first name that may be the same with the surname stem of the candidate.
- **R6.** No `link` decision of the cluster carries `role_conflict: true`.
- **R7.** No occurrence of the cluster is flagged `namesake_suspect`, `stt_suspect` or `not_person_suspect`, no two of them carry names of two different people, and no name is a question about anybody in the registry (→ Comparing names).
- **R8.** `identity_slug` of the first name and surname is not empty.

`SURNAME_DISTANCE_MAX = 3`, measured against observed distortions of surnames in a real registry: at distance 3 the rule made 39 correct creations to 1 wrong one (97.4 %), where distance 4 kept the error count and doubled the false blocks. A missed creation — a distorted surname with no namesake — is corrected by a `rename`; a false block — a relative, a namesake, a short stem — reaches the owner as an item.

## Policy

`_system/state/insights-config.yaml → people:`, seeded in `insights-config.yaml.template`. A missing file, section or key means the default; an unknown value means the default and the `policy-value-invalid` class.

| Key | Values | Default | Effect |
|---|---|---|---|
| `create` | `auto` \| `journal` | `auto` | `auto` — lint creates a person when the rule above holds; `journal` — it only proposes, as `person-create` in the item |
| `attach_context` | `auto` \| `journal` | `journal` | `auto` — a candidate identified from context, not from an exact name, is linked automatically (`attach basis context`); `journal` — it is proposed and asked |
| `historical` | `all` \| `recurring` | `recurring` | Which clusters from the history reach the queue: every one of them (`all`), or only those mentioned more than once (`recurring`). A cluster held back stays an open candidate, reaches the queue when the person is mentioned again, and `/minder:mem:person:add` finds it at any time |
| `queue_open_max` | a positive integer | `50` | How many unresolved `person-cluster` items the queue may hold. While the number is reached, the scan renders nothing new: the owner answers in rounds, so a night that renders hundreds renders them for nobody |

**The machine sorts, the model judges.** Nightly resolution reads two answers of the core and nothing else: `people_core.py scan-plan` (the clusters the creation rule accepts and at most 40 questions «is this that person?») and `queue-plan` (the items to write, with their fragments). `link-mechanical` links the mentions that carry one surname spelled out on both sides; `judge` writes the verdicts and applies `attach_context`. A verdict stands until the mentions or the person change, so an `unknown` is not judged again every night; an `unlink` stands until the owner links the two again.

**The portion, not the backlog.** `people_core.py queue-plan` decides which clusters are rendered now and in which order — most mentions first, then the freshest, then the ones carrying a surname; the mechanically thin ones (a single mention with no surname, no quote at all, a description written where a name belongs) go last but are never dropped. `render-queue` renders only what the plan returned; `/minder:mem:lint` Scan C.2 reports how many were rendered, how many the queue holds and how many wait their turn.

**Nobody at the keyboard, nobody decided.** `/minder:mem:resolve-clarifications --auto-mode` never calls the people operations of the core.

**The round, not the item.** An item carries one cluster, and in converted history a cluster is usually one mention. `/minder:mem:resolve-clarifications` therefore asks by name: `people_core.py round-plan` lays out every open mention of a name, the model splits them into probable people, and one answer closes a whole group. After every 40 answers the rest is looked at again with what the answers taught the base.

## Where each step lives

- **Capture** — `/minder:mem:process`: the index of people, recognition of each mention, candidates, context links, `recount`, the final gate.
- **Resolution** — `/minder:mem:lint` (consistency, clusters of candidates, the conversion of history); `/minder:mem:resolve-clarifications` (`person-cluster`, `person-consistency`, `people-backfill-pending`, `forget`); `/minder:mem:person:add` (the owner adds a person from candidates).
- **Model judgments** M1 (same person?), M2 (profile), M3 (link candidates), M4 (legacy span), M5 (item text) — one specification: `integrations/skills/minder-mem-person-add/SKILL.md` → `## Model specification`.
- **Operations, journals, markers and consistency classes** — `people_core.py --help` and the docstrings of `people_lib.py`.
