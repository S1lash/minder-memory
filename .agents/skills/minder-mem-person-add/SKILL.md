---
name: minder:mem:person:add
description: >
  The owner adds a person to the base from what the base already heard about
  them. Finds the candidates — the fragments where the name was mentioned but
  not recognised — shows them with date, note and quote, and asks which of them
  are this person. Drafts the profile only from those quotes, takes the owner's
  corrections, creates the person through the people core, then offers the
  other open fragments that may be the same person and links the ones the owner
  confirms. A person is never added from nothing: no fragments, no person.
  Also the single home of the model specification M1–M5 that
  `/minder:mem:process`, `/minder:mem:lint` and `/minder:mem:resolve-clarifications`
  apply to people.
disable-model-invocation: false
---

# /minder:mem:person:add — add a person from their mentions

> **Clone.** This skill works in one clone: a folder that holds `.engine-manifest.yml`, with the base
> inside it. Take the clone of the base your caller or `MINDER_MEMORY_BASE` names; otherwise the
> repository you are in, when its root holds that file; otherwise the parent of the folder in the
> `**Minder Memory base:**` line of your instructions. With none of these, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. When the session stands
> outside that clone, begin every command with `cd "<clone>" || exit 1`; each path below then means that
> clone, not the folder you are in.

A person in the base is a row in `3_resources/people/PEOPLE.md` plus a profile
`3_resources/people/{id}.md`, and both are born one way only: the people core
turns candidates into a person (`_system/docs/people.md → Invariants`;
that file is not there: the section People Lifecycle of `_system/docs/SYSTEM_CONFIG.md`). This skill is the owner's door to that path. The owner
names someone; the skill finds where the base already met them and makes the
person from those fragments, so every fact in the profile has a source and
every link is a recorded, reversible decision.

Speak the owner's language throughout. The owner never sees a candidate id, a
decision, a lock or a flag — they see fragments, a draft profile and questions.

**A bare name is never recognised on its own.** One first name covers dozens of
people, so after a person is made, the next mention that carries no surname is a
question again rather than a link — with the owner's last answer about that name
in the item, so it is one line to answer. Say so when it comes up; discovered on
the third week it reads as the base forgetting, and it is the opposite.

## When to invoke

- «Добавь Сашу-прораба», «заведи человека Ивана Петрова» — someone the owner
  talks about who is not a person in the base yet.
- A `/minder:mem:resolve-clarifications` session reaches `person-create` and the
  owner wants the person made now.
- Someone the base heard about once, whom no question has offered yet: under
  `people: historical: recurring` a one-off mention waits for a second one, and
  this skill is how the owner adds that person without waiting.

Do **not** invoke for: attaching a fragment to a person who already exists, or
dismissing one — that is a `person-cluster` item in
`/minder:mem:resolve-clarifications`; removing a person — Class I `forget` there;
changing a role or organisation of an existing person — `people-update` there.

## Arguments

`$ARGUMENTS` — the name as the owner says it, or one or more candidate ids
(`cand-…`) copied from an item. Either is optional; ask for the name when both
are missing.

## Paths and running the core

The working directory is the base — the directory that holds `_system/`. Every
path below is relative to it. Every core call prints one JSON object on stdout;
set `PYTHONIOENCODING=utf-8` in the same call so names print intact on Windows.

```bash
PYTHONIOENCODING=utf-8 python3 _system/scripts/people_core.py <operation> …
```

Exit codes: 0 success, 2 bad arguments, 3 lock not held, 4 state changed
underneath, 6 refusal `{"error": "E_…", "message": …}`. The flags of each
operation are in `python3 _system/scripts/people_core.py <operation> --help`.

---

## Flow

### Step 1 — Is the base free

Inside a `/minder:mem:resolve-clarifications` session go straight to Step 2: that session
holds the base, and Step 4 works under its lock. Otherwise:

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py check --for person-add
```

Exit 0: go on. Exit 1: tell the owner, in plain
words, what is running now (processing notes, the nightly check, a role…) and stop;
nothing is written. When it says that the lock is a leftover of a crashed run, name it,
ask, and only after a yes run `locks.py clear <skill>`.

### Step 2 — Which fragments are this person

1. **Find the candidates.**
   - Candidate ids from the owner → use them.
   - A name → `match --name-display "{name}"`. Each returned cluster is one
     probable person: its `candidates` are the fragments already linked
     together.
2. **Show the fragments.** For every candidate read its occurrence line(s) from
   `_system/state/people-candidates.jsonl` (read-only) and show, per fragment:
   `record_date`, the note (the first path in `files`, as a wikilink to its
   file name), and `quote`. Group fragments by cluster, so the owner sees
   «these three are already thought to be one person».
3. **Ask which of them are this person.** The owner may take a whole cluster,
   several clusters, or single fragments.
4. **No candidates** (`match` returned no clusters, or the owner took none) →
   say that a person is added only from mentions in the base: once a note that
   mentions them is processed, the mention becomes a fragment and they can be
   added then. Stop.

Candidates must be open. A candidate id from the owner that is already attached
or dismissed is refused by the core (`E_NOT_OPEN`); say what happened to it in
plain words (`state --candidate X --json`) and drop it from the set.

A fragment the owner leaves out of a cluster they otherwise took stays open and
keeps its link; it is not split here. Say that it will come back as a question.

### Step 3 — Draft the profile (M2)

Apply **M2** (below) to every occurrence of the chosen candidates. Derive the
`id` by the person-id rule in `_system/docs/people.md → Person id`: the first name as the owner says it plus
the surname, through `identity_slug`:

```bash
PYTHONIOENCODING=utf-8 python3 -c 'import sys; sys.path.insert(0, "_system/scripts"); import _common; print(_common.identity_slug(sys.argv[1], max_len=None, fallback=False))' "{name}"
```

An empty result, or no surname in any fragment, → ask the owner for the id; an
id without a surname is the owner's decision only.

Show the owner the draft: `id`, `name`, `role`, `org`, and the `## Контекст`
text with its source links. Take corrections. Facts the owner adds that no
quote carries go to `## Мои наблюдения` by the owner's own hand later, not into
`## Контекст` — say so if they offer one.

### Step 4 — Create, then offer the rest

Take the lock — inside a resolve session with `--under {token of that session}`:

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py acquire person-add
```

It prints the token, `{token}` below; exit 1 is the refusal of Step 1. The core knows this lock
by its file, `.resolve.lock`, which this skill shares with resolve: hence `--lock resolve` below. From here to the end of this step, release it in a `finally` — on success, on a core
refusal, on the owner stopping, on any error. A lock this skill leaves behind
stops every pipeline.

1. Write the `## Контекст` text to a temporary file outside the base
   (`python3 -c 'import tempfile; print(tempfile.mkdtemp())'`), and remove that
   directory in the same `finally`.
2. **Create.**

   ```bash
   PYTHONIOENCODING=utf-8 python3 _system/scripts/people_core.py create --lock resolve --lock-token {token} \
     --candidate {X} [--candidate {Y} …] --id {id} --name "{name}" [--role {role}] [--org {org}] \
     --origin {origin} --is-sensitive {true|false} --context-file {path} \
     --basis owner --by person-add
   ```

   - `E_CONFLICT` → a person in the registry shares or nearly shares this
     surname. Show the owner who (the `conflicts` list, by name and role) and
     ask: a relative or a namesake → repeat with `--accept-conflicts`; the same
     person → stop, and say that the fragments belong to that existing person
     (a `person-cluster` item in resolve attaches them).
   - `E_ID_TAKEN` → the id belongs to a person, the owner, a retired id or an
     earlier creation. Ask for another id (a namesake takes a role suffix,
     `ivan-petrov-dev`) and repeat.
   - `{"noop": true}` → these fragments already made this person; say so.
   - Any other refusal → tell the owner what it means in plain words and stop.
3. **Other fragments that may be them.** `match --person {id}` returns open
   clusters with the same first-name key or a learned alias. Drop the clusters
   the owner already took. For each remaining one apply **M1** between its
   occurrences and the new profile (role, org, `## Контекст`; `circle` and
   `domain_counts` from `index --json --out {tmp}/people-index.json`).
   - Show every cluster with its fragments and the M1 verdict with evidence —
     `same` first, then `unknown`, then `different`, marked as such. A cluster
     whose occurrences name `{id}` in `exclude_ids` is shown as excluded and not
     offered.
   - Ask which are this person.
4. **Attach the confirmed ones.**

   ```bash
   PYTHONIOENCODING=utf-8 python3 _system/scripts/people_core.py attach --lock resolve --lock-token {token} \
     --candidate {X} [--candidate {Y} …] --person {id} --basis owner --by person-add
   ```

   The core learns aliases itself on `basis: owner`: a fragment whose full name
   differs from the person's keys adds that name to `aliases:` of the profile. A
   bare first name never becomes an alias.
5. Release the lock (the `finally`): `python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py release person-add --token {token}`.

### Step 5 — One line

`Создан {id}, привязано {N} фрагментов.` — in the owner's language, where N is
every fragment now attached to the person (created from plus attached). Nothing
is committed; `/minder:mem:save` does that with the rest.

---

## Model specification

The only specification of the model judgments about people.
`/minder:mem:process`, `/minder:mem:lint` and
`/minder:mem:resolve-clarifications` apply these sections by their headings.
Code does everything else: normalising names, keys, exact recognition,
`stt_suspect`, candidate ids, markers, frontmatter, the profile from its
template, the registry row, the auto-create rule, the rendering of items.

### M1. Same person?

**Input:** an occurrence (`quote`, `role_hint`, `org_hint`, `domain`,
`related_people`) and a profile (`## Контекст`, `role`, `org`, `circle`,
`domain_counts`).
**Output:** `same` | `different` | `unknown`, evidence, `exclude_ids`, flags.

- `same` — only on positive evidence from the text that tells this person apart
  from **every** other person in `compatible`: a role, a place, a relationship,
  an event of the profile, named in the text.
- Not evidence on its own: the same name, a shared organisation, a shared
  project, a shared participant of a meeting.
- `different` — the text contradicts the profile: another role; another domain
  (the personal circle in a work context, or the reverse); a surname was heard
  and does not match.
- `namesake_suspect` — the first name and surname match exactly, but the role,
  organisation or domain contradicts the profile.
- `external_party` — a person on the side of a counterparty or client.
- `not_person_suspect` — may not be a person: an animal, a product, a joke, a
  speech-recognition artefact.
- `exclude_ids` — people the text explicitly rules out.
- In doubt → `unknown`.

### M2. Profile

**Input:** every occurrence of the candidates.
**Output:**

- `name` — how the owner calls the person in the text.
- `role`, `org` — the value of a `role/…` / `org/…` tag the census in
  `_system/registries/TAGS.md` (its `Role` and `Org` sections) already holds, when one
  fits; otherwise a new kebab-case id; unknown → empty.
- `origin` — from the record of the first occurrence.
- `is_sensitive` — health, law, personal risk → `true`.
- `## Контекст` — only facts from the quotes, each with a `[[note_id]]` link to
  its source. A comparison, a ranking, a number or a cause is written only when the
  quote states it, between the same two things; in doubt, quote.

Invent nothing.

### M3. Link candidates

Link two open candidates when M1 between their occurrences gives `same`. One surname
spelled out on both sides is not a judgment: `people_core.py link-mechanical` links
those.

Do not link:

- candidates of one record with a different `ORDINAL`;
- when two surnames are more than `SURNAME_DISTANCE_MAX` edits apart by
  `levenshtein(surname_stem)`;
- when one is in the other's `exclude_ids`.

`role_conflict: true` when the linked occurrences carry contradicting roles —
the link is allowed, automatic creation is not. `unlink` when a new occurrence
shows the cluster holds two people.

### M4. Legacy span

**Input:** a file, a historical occurrence, the matches of `name_pattern` where
the form already labels a link to another person.
**Output per match:** `this` | `other` | `unknown`. Only `this` is marked.

### M5. Item text

- `Evidence` — one line per fact from the quotes.
- `Competitors` — every compatible person, and everybody of `same_record`, by
  surname when there is one: what fits, what does not.
- `Context` — 2–4 sentences in plain language: who this probably is, why it was
  not decided automatically, what is needed from the owner.
- The reason is the one in `why`, said in words, and no other: `no_surname` — no surname was
  heard; `several_people` — more than one known person carries this full name;
  `different_full_name` — two full names that are different people;
  `surname_differs` — close to a known surname, but not it; `role_conflict` — the
  mentions name roles that contradict; `flagged` — the capture doubted the name;
  `relative` — somebody else has this surname; `forgotten_person` — like a person the
  owner removed; `not_enough_known` — no quote with the full name, role and
  organisation; `policy` — nothing stands in the way, the owner asked to decide.
- Roles and organisations in the owner's language, never as codes
  (`role/…`, `org/…`, a kebab-case id).
- Nobody is called the only one of a name while `same_record` or `compatible` holds
  anybody.
- Nothing that no quote says.
- `dismiss_reason` — `one_off` or `not_person`, carried by a `person-dismiss`
  item and by no other. The reason is a field, never a word inside `Proposal`:
  the owner reads that line in their own language, and a rule that greps an
  English token out of it either forbids a legitimate dismissal or forces engine
  jargon into human text.
- `person-dismiss` is proposed only when the text itself argues against the
  person — a one-off mention that leads nowhere, something that is not a person,
  a name that turns out to be a transcription artefact. **An unverifiable
  fragment is not such an argument:** when the only problem is that the saved
  fragment does not carry the name, propose opening the record instead. The
  queue asks a plausible question, and an owner who answers «yes» to it erases a
  real person with no way back. The core refuses a one-off dismissal whose
  cluster carries the name in no quote at all (`E_DISMISS_UNVERIFIABLE`); the
  name in any one of the cluster's quotes is enough, and «not a person» passes
  always — it judges the name, not the fragment.

No engine terms.

---

## What this skill does NOT do

- **Never creates a person without fragments.** A person is born only from
  candidates (`## People Lifecycle`, invariant 1).
- **Never writes the registry, a profile, a journal or a marker by hand.** Every
  write is `people_core.py`.
- **Never splits, dismisses or detaches.** Those are items in
  `/minder:mem:resolve-clarifications`.
- **Never commits.** `/minder:mem:save` does.

## Failure modes

| Symptom | Cause | What to do |
|---|---|---|
| The base is held at Step 1 | A pipeline or a resolve session is running | Say which and stop; run again when it finishes |
| `match` returns nothing | The name was never heard in a processed note, or under another first name | Ask whether they appear under another name; otherwise stop at Step 2 |
| `E_NOT_OPEN` | The fragment was attached or dismissed since the item was written | Show its state, drop it, continue with the rest |
| `E_CONFLICT` | A registry person shares or nearly shares the surname | Owner decides: namesake → `--accept-conflicts`; same person → stop |
| `E_ID_TAKEN` | The id is used, retired or was created earlier | Another id; a namesake takes a role suffix |
| `E_NAME_QUESTION` on attach | The name is a question about somebody in the registry, whoever was proposed | Only the owner's word links it: ask, then `--basis owner` |
| `E_PROFILE_UNREADABLE` | A profile exists and cannot be read, so its aliases are unknown | Name the file to the owner; nothing was written. Repeat once it is repaired |
| `E_EXCLUDED` on attach | An occurrence rules this person out | Leave that fragment; it stays a question |
| Exit 3 `E_LOCK_NOT_HELD` | The lock of Step 4 was not taken, or is another run's by now | Take it again and repeat the call; the core wrote nothing |
| Exit 4 `E_STATE_CHANGED` | Another writer changed the people state underneath | Re-read the fragments and repeat from Step 2 |
