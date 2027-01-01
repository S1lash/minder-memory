---
name: minder:mem:lint
description: >
  Nightly slop catcher for Minder Memory. Reads the whole base, autonomously fixes
  the obvious, surfaces the non-obvious as CLARIFICATIONS with rich Context
  paragraphs (self-contained для LLM review session), generates Lint Context
  Store (30-day rolling daily + forever monthly summaries = system memory beyond
  lint). Confidence tier routing (silent/noted/reviewed/surfaced/hidden) via
  rule-floor × LLM-verdict. Dedup = content-merging (not destructive).
  Cross-skill lock awareness symmetric. Best-effort, idempotent, rollback via git.
disable-model-invocation: false
---

# /minder:mem:lint — Nightly Slop Catcher

> **Clone.** This skill works in one clone: a folder that holds `.engine-manifest.yml`, with the base
> inside it. Take the clone of the base your caller or `MINDER_MEMORY_BASE` names; otherwise the
> repository you are in, when its root holds that file; otherwise the parent of the folder in the
> `**Minder Memory base:**` line of your instructions. With none of these, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. When the session stands
> outside that clone, begin every command with `cd "<clone>" || exit 1`; each path below then means that
> clone, not the folder you are in.

Autonomous ночной ревизор базы.

**Philosophy:**
- Autonomy-first with audit — lint действует как owner сам бы рефакторил базу
  ночью, но каждое действие логируется с fix-id + rollback via git
- Unified format non-negotiable — все profiles + CLARIFICATIONS в canonical schema
- Dedup = content-merging, not destructive — worst-case wrong merge = related-topic
  content landed в primary, reversible via git revert
- CLARIFICATIONS self-contained — mandatory `**Context:**` paragraph
- Lint Context Store = system memory beyond lint (owner, future agents)
- Best-effort over hard fail — never abort run due to single file anomaly

**Contracts:** `_system/docs/ENGINE_DOCTRINE.md` (operating philosophy
— load first; binding cross-skill rules — F.5 non-personal-origin
guard implements §3.6 owner-LLM contract; lint as «curation-on-promotion»
gate per §3.2),
`_system/docs/write-territory.md` (which file this skill may write), `5_meta/PROCESSING_PRINCIPLES.md` (8 principles — slop
detection calibrated against principle 1 Capture First, principle 5
Evolution Tracking, principle 8 Texture). A document of `_system/docs/` named in this skill that is not there: read the section of the same subject in
`_system/docs/SYSTEM_CONFIG.md`.

**Working directory:** the zettelkasten base. Every path in this file — every
`python3 _system/scripts/…` invocation, every `_system/` / `5_meta/` / PARA
reference — is relative to it. The two engine paths that live above the base
(`scripts/lib/`, `scripts/scheduler/`) are reached through
`git rev-parse --show-toplevel`, never through a `../` guess.

## The order of a run

A program looks, you judge, the program checks that everything was looked at.
Every lettered check of Step 3 is run by `_system/scripts/lint_scans.py`; the
list of what a run owes, and the proof that it was done, is
`scripts/scheduler/run_steps.py`. A check whose question nobody answered counts
as not done, and so does a phase nobody opened.

1. Data freshness, which may ask the owner, then **Open the run** — the lock, then `run_steps.py begin lint`, before anything that can end it early.
2. Step 0 (recent run), Step 0.3 (derived views), Step 2 (context).
3. `run_steps.py owe lint scans`, then `lint_scans.py run --fix` (Step 3).
4. Judge the questions — `lint_scans.py judge --file …`.
5. Repairs and items that are yours, Step 4, with the checks you complete by hand: C.2, F.2, F.3, F.4, F.5.
6. `lint_scans.py publish` — in every run that checked something, `--dry-run` aside.
7. Step 5 and Step 6, the context store.
8. `run_steps.py owe lint end`, then Step 7 (log entry) and Step 7.5 (resolver).
9. `run_steps.py verify lint` → do what it names → `verify lint` again.
10. Step 7.6, the manifest, then `run_steps.py verify lint --phase manifest`.
11. Step 8, release the lock; Step 9, the report.

**What an earlier run covered never proves today's coverage.** A log entry, a
manifest or a memory that says a check ran is about the run that wrote it. A
check is done in this run when this run's ledger has its result; «the base has
not changed since», «it was clean yesterday» and «it is expensive» are not
results.

---

## Pre-flight: data freshness (non-blocking)

Multi-device safeguard. If `origin` has commits not yet pulled, lint
on a stale snapshot may produce CLARIFICATIONS that another device
already resolved. Courtesy check, not a gate.

Skip with `--no-sync-check`.
An unattended run, a scheduler tick above all, passes `--no-sync-check`, and goes that way
also when its prompt forgot: nobody is there to answer.

The question comes before the lock: an answer may take a day, and the base would be held
for as long.

```bash
remote_ahead=0
if git remote get-url origin >/dev/null 2>&1; then
  git fetch origin --quiet 2>/dev/null || true
  # `git_current_branch` (scripts/lib/git.sh) — NOT `rev-parse --abbrev-ref`,
  # which exits 0 and prints the literal string `HEAD` when HEAD is detached,
  # making the comparison ref `origin/HEAD` and the count meaningless.
  # Sourced by repo-root path: the run's cwd is the zettelkasten base, one
  # level below, so a bare `scripts/lib/git.sh` silently resolves to nothing
  # and leaves the whole check inert.
  . "$(git rev-parse --show-toplevel)/scripts/lib/git.sh" 2>/dev/null || true
  branch=$(git_current_branch 2>/dev/null || true)
  if [ -n "$branch" ]; then
    remote_ahead=$(git rev-list --count "HEAD..origin/${branch}" 2>/dev/null || echo 0)
  fi
fi
```

Detached HEAD leaves `branch` empty and `remote_ahead` at 0 — there is no
remote-tracking counterpart to compare against, so the check silently
proceeds like any other unavailable-signal case.

- `origin` absent, fetch failed, or `remote_ahead == 0` → silently proceed.
- `remote_ahead > 0` → prompt:
  ```
  ⓘ origin/<branch> ahead by <N> commit(s). Lint on stale data may
    re-surface already-resolved items.

    [s] run /minder:mem:sync-data first  (recommended)
    [c] continue with current local state
    [d] show pending commits
  ```
- `s` → exit 0 with «owner: run `/minder:mem:sync-data`, then re-run `/minder:mem:lint`».
- `c` → proceed; `d` → show log, re-prompt.

---

## Open the run

**The first actions after the freshness question**, before every early exit:

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py acquire lint
python3 "$(git rev-parse --show-toplevel)"/scripts/scheduler/run_steps.py begin lint --token {token}
```

`acquire` prints the token of the lock it took: carry it through the run, for every
`{token}` below is that word. Exit code 1 means that another run holds the base, and it
says which: report that line and stop, with nothing opened. Exit code 3 of `begin` means
the same, found a moment later: release the lock and stop, and verify nothing, for the
ledger is the other run's.

**Every way out of the run from here on releases the lock** — the normal end, an early
exit, an error:

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py release lint --token {token}
```

The rules of the locks, a leftover one included: `_system/docs/locks.md`.

Each argument of this run that narrows or widens what it does is passed as a
mode, without its dashes, one `--mode` each: `--mode dry-run`,
`--mode scope=fast`, `--mode weekly`, `--mode rescan-drift`, `--mode days=N`,
`--mode people-backfill`. `lint_scans.py` and the final check read the modes from
there; do not repeat them. Until the final check (`verify lint`) calling `begin`
again in the same run changes nothing; after it, do not call it.

A run that stops at an early exit stays open and unproven, and a scheduler tick
then closes as `partial`. That is the honest state of a night without checks: do
not hide it.

---

## Arguments

`$ARGUMENTS` supports:
- `--dry-run` — look at everything and report what would be done, write nothing into the base: `lint_scans.py run` goes without `--fix`; Steps 0.3, 5, 6, 7, 7.5 and 7.6 are skipped; C.2, F.2–F.5, F.7 and A.15 do not apply
- `--dry-run --verbose` — full diff for every would-be action (auto-fixes + CLARIFICATIONS items + Lint Context Store generation)
- `--scope fast` — skip D.1 (dedup) and D.2 (Evidence Trail backfill); use for ad-hoc day-time runs. Default = full
- `--verbose` — include reasoning traces in stdout report (doesn't change scan scope)
- `--force` — bypass «lint ran recently (<6h)» warning
- `--weekly` — open the weekly and monthly checks (F.3, F.4, F.7) on any day
- `--no-sync-check` — skip the data-freshness pre-flight (see below)
- `--rescan-drift [--days N]` — owner-driven historical drift re-scan (Scan F.2 manual path, default `N=30`). The `f2_last_ran_at` marker moves only when a principle has changed since it: the same run then covers both
- `--people-backfill` — convert people history to the people lifecycle: `python3 _system/scripts/people_backfill.py run --stage all --lock lint` (stages in the order the script defines), then the normal run: `lint_scans.py run --fix` looks at A.16, C.1 and C.2 and records every other check as not applicable. The lock is taken as on any run; the Step 0.2 recent-run check does not apply. Re-running continues where an interrupted run stopped; A.16 raises the item while the conversion is not done.

  **Before the first item is rendered, ask the owner once** how completely to go through the history. Take the numbers from their own base, never from an example:

  ```
  python3 _system/scripts/people_backfill.py estimate
  ```

  Ask in their language, in one screen: how many people the history holds, how many of them are mentioned a single time — numbers only: name nobody and describe nobody, since nothing has been read about them yet — and what each answer costs — every one of them becomes a question (`all`), or only those mentioned more than once (`recurring`), and the rest stay as candidates that `/minder:mem:person:add` finds at any time and a second mention brings back. Write the answer through the core, which never overwrites an answer already given:

  ```
  python3 _system/scripts/people_backfill.py set-historical --value {all|recurring} --lock lint
  ```

  With nobody to ask — a scheduled, non-interactive run — take `recurring`, write **no** key (a silent night must not answer for the owner), and say so in the run summary; the next interactive run asks.

  **After the conversion, report in one page, in their language, with no engine words:** what was found (people, mentions, old questions), what was done without asking, how many old questions named nobody (`unnamed` of stage B4 — their text is in the archive), which notes hold a person nobody could date (`undated` of stage B5 — left as written), how many questions the queue holds now and how many wait their turn, what they do next (run `/minder:mem:resolve-clarifications` when they have ten minutes), and — under `recurring` — that a person mentioned once is not lost and how to reach them.

---

## Step 0 — Early Exit Check

No context load, no work until passed.

### 0.2 Recent-run check

Skipped under `--people-backfill`: that run is a conversion the owner asked for, not a scan pass.

Read `_system/state/log_lint.md` — last entry timestamp. If < 6 hours ago, report:
```
Lint ran {N} hours ago (last entry: {timestamp}). Pass --force to proceed anyway.
```
Exit unless `--force`.

---

## Step 0.3 — Regenerate Constitution Derived Views

Invoke `/minder:mem:regen-constitution` (or run `python3 _system/scripts/regen_all.py`).
Runs after the recent-run check so skipped runs do not regenerate, and under the
lock: it writes files that another run may be reading.

Scan F reads the active constitution tree plus the candidate buffer;
Step 2 Context Load reads SOUL.md (which contains the auto-rendered Values
zone). Both require derived views to be fresh relative to `0_constitution/`.

Platform consistency: every pipeline that reads a derived view regenerates
first. Failure is fatal — free the base, report the underlying script error and
abort the run:

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py release lint --token {token}
```

---

## Step 2 — Context Load

`lint_scans.py` reads the notes, the registries and the logs itself; do not read
them again to look for defects. Load what judging and writing need:

**Core live state:**
- `_system/SOUL.md` (Focus + Values + Working Style — E.1, the monthly SOUL advice)
- `_system/docs/write-territory.md` (which file this skill may write)
- `_system/state/OPEN_THREADS.md`, `_system/TASKS.md`, `_system/CALENDAR.md` (next 7 + past 7 days) — B.1 and B.2
- `_system/state/CLARIFICATIONS.md` → `## Open Items` — what is already asked

**Logs (read-only):**
- `_system/state/log_lint.md` (previous runs), `_system/state/log_maintenance.md`, `_system/state/log_process.md`, `_system/state/BATCH_LOG.md` — recent entries, for Steps 5 and 6

**Lint Context Store:**
- `_system/state/lint-context/daily/*.md` — last 30 if exist (empty on first run post-bootstrap)
- `_system/state/lint-context/monthly/*.md` — last 3 if exist

**On demand:** the notes and hubs a question names in `refs`, and only those.

---

## Step 3 — Scan Pipeline (Scans A–H)

```bash
python3 "$(git rev-parse --show-toplevel)/scripts/scheduler/run_steps.py" owe lint scans
python3 _system/scripts/lint_scans.py run --fix
```

**Give it ten minutes**: on a large base it takes several, longer than a command is
allowed by default. Set the timeout of the call to 600000 ms, or start it in the
background and wait until it has ended. Do nothing in the base meanwhile, and do not
start it a second time: a run that was cut off has recorded nothing.

`run` makes the repairs that have exactly one right answer, lists each with an id
for the log, and prints one line per check, then the findings by class and the
questions. A long list is cut at twenty: `lint_scans.py show <class | check id>`
prints the whole of it. `--only A.1,D.1` repeats single checks, `--json` gives the
same as data. Under `--dry-run` leave `--fix` out.

| Result of a check | Meaning |
|---|---|
| `done` / `nothing` | looked, everything about it is settled / there was nothing to look at or to say |
| `degraded` | looked with less than it needs; the detail says what was missing |
| `failed` | not done: a question waits for you, work of yours is missing, or the check broke — the detail says which |
| `not-applicable` | not owed in this run: a mode or a calendar, and the detail names it |

A check that broke does not stop the others. Read its detail, repeat it with
`--only`, and if it breaks again put the detail into `### Errors / Warnings` of the
log: the final check reports it as missing, which is what it is.

**A finding** has a class, a subject, a floor (`strong` — the rule decides it
outright; `weak` — it does not) and, where a repair is offered, the repair.
**A question** has an id, what is asked, and `refs` — ids to open and read. Notes
are never quoted in either; the one thing quoted is the changed wording of a
principle, in F.2.

### Answering the questions

Read what `refs` names, decide, and write one JSON list outside the base:

```json
[{"id": "D.1:…", "verdict": "different", "evidence": "one sentence: what in the notes shows it"}]
```

```bash
python3 _system/scripts/lint_scans.py judge --file PATH
```

- Verdicts: D.1 `same | different | unknown`; B.1 `stale | active | unknown`;
  every other check `raise | clear | unknown`. What each means stands in the
  question.
- `unknown` is an answer — the owner will be asked. No answer is not one: the
  check stays `failed`. Never answer from the title alone, and never give a batch
  of questions one sentence.
- One bad answer refuses the whole file and records nothing; the message names
  every bad one. Several files in turn are fine.

### What is asked again and what is not

The program leaves out what an open item already asks and what the owner answered
with `suppress-until`, in the queue or in its archive, until that date
(`_system/docs/clarifications.md → Standing questions`). The same applies to the items you write yourself:
look for an open or suppressed item of that type and subject first.

Your own answers are kept in `_system/state/lint-judgements.jsonl`, written by
`judge`: the check, the subject, a hash of what you judged, the verdict, the moment.
B.1, B.2, D.1, D.4 and F.5 read it before they ask:

| The last answer | What the next runs do |
|---|---|
| raised nothing (`active`, `clear`, `different`) | not asked again while the subject reads the same, for thirty days; a pair of D.1 without that limit |
| raised something, or `unknown` | stands without being asked again while the subject reads the same: a thread or a hub keeps its line in the shared question, a pair or a candidate its item. One that no run published is published by the next |
| any, and the subject reads differently | asked again |

The subject is the thread's entry (and, in B.1, the threshold it has passed), both
notes of a pair, the text of the hub, the candidate with the principles of its domain.
After the owner has dismissed the shared question, its members are asked about anew;
a pair or a candidate they answered does not come back until it reads differently; a
hub they answered stays quiet for thirty days unless two more notes arrive.

A night asks at most 25 questions of B.1, B.2, D.1 and F.5 each and 10 of D.4: first
what nobody has ever answered, then the longest unanswered. The rest is counted in the
result (`remaining`) and waits for the next run; the portion once answered, the check
is done and offers no more in this run. E.1 is one question, asked every night.

### Scan A — Consistency & Structural

**A.1 Broken wikilinks.** Links of records, notes, hubs and profiles that lead to
no file, thread, project or note id. When exactly one file bears the name but for
case or spaces, the name in the link is put right; its folder, extension, anchor and
label stay as written. A link that names a folder means the file in that folder.
Several possible targets → `link-broken-2plus-candidates`; none →
`link-broken-unresolvable`.

A link to an engine document the engine has given up is not a broken link of the
owner's: such links are one finding per document, `link-to-retired-engine-doc`,
naming where they stand and where the content lives now. The notes are never
rewritten. When the clone cannot say where the content went and a link leads nowhere, the check is
`degraded` with the reason, and those links are reported as any other broken one.

**A.2 Frontmatter schema normalization.** Repaired: a missing `modified:` (taken
from `created:`), `layer:` (from the folder), `tags:` (empty list), `tags:` as a
string (becomes a list), and a closing fence that slid below the first `## ` of
the body. The last is `frontmatter-fence-repair-autofix`; where the place of the
fence is ambiguous nothing is written → `frontmatter-fence-misplaced`. A
frontmatter that does not parse, or lacks `id:` or `created:` →
`frontmatter-unfixable-schema`. A person profile without `created:` gets the UTC day
of the decision that wrote it (`people-resolutions.jsonl`), else the day of the
first commit of its file when the clone's history reaches that far; the check does not deepen the clone
for it. With neither source the profile is reported under the same class and its date is not
guessed.

**A.3 Duplicate hub bullets.** Repeated questions under «Открытые вопросы» of a hub;
the first stays. A question is its bullet with everything indented under it, and goes
only when the whole of it repeats; one that holds a code block is never touched.

**A.4 Duplicate back-refs in frontmatter `threads:` lists.** Repeated ids; the
first stays.

**A.5 Orphan files.** Notes and records no hub, thread or note refers to and
`PROCESSED.md` does not list → `orphan-file`. Drafts in `6_posts/` and metric days
are not expected to be linked.

**A.6 INDEX heartbeat.** `_system/views/INDEX.md` is missing (`index-missing`), was
not written by its program (`index-frontmatter-malformed`), or is more than seven
days behind the newest knowledge note, archive entry, principle or hub
(`index-stale`). Records and posts are not in the catalogue and do not count. The
remedy is `/minder:mem:maintain`; lint does not render it.

**A.6.1 Task aggregation reconciliation.** Open `^task-id` items of the notes that
`TASKS.md` lacks → `task-aggregation-orphans`. The remedy is `/minder:mem:process
--reconcile-tasks`: choosing the section is its work. The detail of the check says how many
active lines are dangling — no note holds their task open — and how many call by a plain name
an executor the notes name by id. Processing puts that id there; a line whose name is not that
person's is named, and stays until somebody looks. These are counts, not findings.

**A.6.2 Hub index completeness.** Hub files that `HUB_INDEX.md` does not list →
`hub-index-incomplete`. The remedy is `/minder:mem:maintain`.

**A.6.3 Calendar aggregation reconciliation.** Notes with a future `📅` line whose
link `CALENDAR.md` lacks → `calendar-aggregation-orphans`; the remedy is
`/minder:mem:process --reconcile-calendar`. Best effort: an event told only in
prose, or with a date that does not parse, is out of its reach.

**A.7 Concept and audience-tag format autofix.** Deterministic and silent, never a
question: `concepts:`, `audience_tags:`, `domains:` and the privacy trio are put
into their canonical form by `lint_concept_audit.py`, and what has no canonical
form is dropped. The engine coins no concept, domain or audience: the accepted
sets are `CONCEPT_NAMING.md`, `CONCEPTS.md` (its `Aliases`), `DOMAINS.md` and
`AUDIENCES.md`. When one of the last two cannot be read, or has a row nobody can
use, no label is dropped for not being in it: the notes stay as they are and one
standing question, `registry-unreadable`, names the registry and the line. A note
without the trio gets the safe defaults (`personal`, `[]`,
`false`); a hub gets them too, named in `_engine_derived`, so that the next touch
works them out from its notes. Not touched: registries, generated views, `_sources/processed/`, logs,
and SOUL / TASKS / CALENDAR / POSTS. The fix-ids are listed under
«Question types and fix-ids». Manifests need no such repair: `/minder:mem:process`
and `/minder:mem:maintain` normalise before they write them.

**A.8 Identity consistency — every surface of every registry identity.**

The nightly enforcement of the Identity Contract
(`_system/docs/lifecycle.md → Identity Contract`), which owns the surface roles, the three
surface classes, the six kinds of identity change, the successor-integrity
rule and the exact-match rule.
The project registry (`1_projects/PROJECTS.md`) is the sole existence
authority for the identities in scope; a hub vouches for nothing and is read
only to refine the diagnostic for an identifier the registry does not know.
**Matching is exact identifier equality, never substring** — a longer
identifier that contains a retired one is a different identity and is never
reported as a surface of it.

`identity_audit.py` gives the findings. Live surfaces are migration work; a
derived surface belongs to the program that renders it and is never edited as
text; immutable surfaces are not walked. A **void** identity has no successor, so
its references stay as they are. The target of a retired identifier is always the
last living successor of its chain.

| Code | What it is | Whose move |
|---|---|---|
| `projects-array-2-without-boundary-marker` | two projects and no word in the body that the note sits on a boundary (`boundary case`, `cross-project`, `joint review`, or a `boundary:` field) | owner |
| `projects-array-overcount` | three or more projects: one primary stays, the rest become `project/{slug}` tags (`5_meta/PROCESSING_PRINCIPLES.md` §9) | owner |
| `projects-array-non-project` | an entry of `projects:` is a trajectory: it belongs in `tags: [trajectory/{slug}]` | repair on a record, owner on a note |
| `projects-array-consolidated`, `identity-field-retired` | a membership field names a retired identifier | repair when a successor is declared |
| `projects-array-orphan-hub`, `projects-array-non-project-hub`, `projects-array-unknown-id` | the registry does not know the entry; the hub, if any, only sharpens the wording | owner |
| `identity-field-non-member` | a membership field names an identity its category may not occupy | owner |
| `identity-tag-namespace` | a tag's namespace contradicts the registry's category | repair |
| `identity-tag-retired` | a tag names a retired identifier | repair when a successor is declared |
| `identity-wikilink-retired`, `identity-wikilink-repoint` | a link names a retired identifier, or a node that has to move | owner |
| `identity-node-relocate` | a card, container or hub stands where its category does not belong | owner |
| `identity-successor-undeclared`, `identity-successor-forbidden`, `identity-successor-unresolvable`, `identity-kind-unknown` | the registry row itself is incomplete or contradicts its kind; it blocks every repair for that identity | owner |
| `identity-registry-row-duplicate`, `identity-registry-row-unreadable`, `identity-registry-section-unknown` | the registry cannot be read as a registry at that place | owner |
| `identity-surface-unclassified` | a path no rule claims, so nobody can say it is clean | owner |
| `identity-derived-stale` | a rendered view still names a retired identifier: run the program that renders it | the renderer |
| `identity-hub-kind-mismatch` | `hub_kind` and the registry's category disagree; either side can be wrong and the answer changes what the identity is | owner |
| `identity-split-undecided` | the reference names an identifier that was split; which part it means stands in the reference, not in the registry | owner |
| `identity-orphan` | a tag names an identity no registry declares; registering it, retagging the note and dropping the tag are different decisions | owner |
| `identity-gate-unproven` | a retirement or reclassification in the archive has no passing gate behind it, or claims one that `_system/state/identity-gate.jsonl` does not confirm | owner |

Orphan tags the base already carried stand in
`_system/state/identity-orphan-baseline.txt` and are not reported; removing a row
there is how a resolved one leaves the list. An empty or missing PROJECTS.md
switches identity resolution off, so a base in setup is not flooded; the length
checks still run.

CLARIFICATION format:

```markdown
### YYYY-MM-DD — {reason-code}: {identity} in {note-id}

**Type:** {reason-code}
**Subject:** {identity}
**Source:** {note-path}
**File path:** {absolute path}
**Surface:** {surface} ({surface_class}) — proposed action: {action}
**Action taken:** none — surfaced for owner review
**Quote:** _(none — frontmatter-level issue)_ | {line excerpt for a body surface}
**Current:** {current}
**Target:** {target or «none declared»}
**Reason:** {the finding's own reason string}
**To resolve:** {specific suggestion for this surface}
```

**Autofix eligibility.** `lint_scans.py` prints a repair only for the findings
that qualify under the doctrine's three-property rule
(`_system/docs/ENGINE_DOCTRINE.md` §3.1); it has no program of its own, so **you
write it**, exactly as printed, and log it with the fix-id:

| Finding | Floor | Fix-id |
|---|---|---|
| `projects-array-non-project`, registry-confirmed trajectory, **note is a record** | `medium` | `projects-array-trajectory-demote` |
| `identity-field-retired`, successor declared | `strong` | `identity-field-migrate-autofix` |
| `identity-tag-namespace` | `strong` | `identity-tag-renamespace-autofix` |
| `identity-tag-retired`, successor declared | `strong` | `identity-tag-migrate-autofix` |

Each is a metadata rewrite the registry determines exactly and one git operation
undoes. The restriction of the first row to records carries weight: dropping an
identifier from the membership axis **removes** the note from a derived view,
while renaming a tag only **moves** it, so on a knowledge note the owner decides.

Everything else is a CLARIFICATION:

- **wikilink repointing** rewrites prose and the graph — a link inside a
  sentence can be right as a target and false as a claim once repointed;
- **node relocation** depends on what the node *contains*, which no registry
  declares, and is irreversible in the sense that matters;
- **hub-kind changes** reclassify what a hub is;
- **an undeclared successor** leaves no deterministic target at all;
- **unregistered identifiers** and the length checks are judgments the registry
  cannot settle.

After the repairs run `python3 _system/scripts/lint_scans.py run --only A.8`
once: no repaired identifier may come back on a surface you wrote.

**A.9 Hub frontmatter integrity.** `hub_kind` outside `project | trajectory |
domain` (`hub-kind-unknown`); `chronological_map_mode` outside `derived | curated`
(`hub-chronological-map-mode-unknown`); a derived map without its markers
(`hub-derived-map-markers-missing`); `excluded_from_map` and its reasons of
different length (`hub-excluded-arrays-length-mismatch`) or naming a record that is
not there (`hub-excluded-id-unresolvable`); a trajectory or domain hub with a
derived map (`hub-trajectory-derived-policy` — such a hub spans several primary
topics, so its map is curated unless the owner wants otherwise). Questions only:
every repair here either regenerates a body that `/minder:mem:maintain` owns or
changes what a hub is.

**A.10 Portable filename backstop.** Names Windows cannot hold. An inbox entry is
renamed: nothing refers to it yet. When the clean name is taken or empty →
`portable-name-collision`. A processed source that `PROCESSED.md` or a note's
`source:` points at keeps its name, because a rename would break the pointer. Any
other tracked path → `portable-name-escape`: the owner renames it together with
its references.

**A.10a Split-name backstop.** An inbox item whose title held a `/`, which made two
nested folders of one name. The unambiguous case is rejoined (`split-name-autofix`);
every other shape stays in place → `source-layout-split-name`. An inbox folder with
several `*.md` files and none named as the transcript is taken by no run of
`/minder:mem:process` → `source-format-anomaly`, until the owner says which to read.

**A.11 Content markup canonicalization.** Notes with a `content_potential`. A
synonym of a canonical `content_type` is rewritten with a line in the Evidence
Trail, a bare string in `content_angle` becomes a list. The mapping lives in
`CANON_MAP` of `lint_content_markup.py` and nowhere else. Yours are the rows it
does not decide: `content-type-canon-surfaced` could mean several types. Read the
note against the canonical definitions (`_system/docs/formats.md → Content Potential`) and take
it through Step 4: sure → set the default type and raise `content-type-canon-reviewed`;
otherwise raise `content-type-canon-surfaced` with the default, the alternative and
an excerpt. A value the table does not know → `content-type-unknown` with your
suggestion; extending the table is one edit in one place.
`content-angle-missing` is only counted: the hook is proposed per note by
`/minder:mem:content --maintain` and never invented here.

The next five checks look for an **event that did not happen**. Every file can be
well-formed while a step has stopped running, so none of them is repaired here: a
pipeline that quietly does another one's work hides that the work was left out.

**A.12 Un-integrated batch backstop.** A batch of `BATCH_LOG.md` older than 26 hours
that no entry of `log_maintenance.md` integrated → `batch-not-integrated`. Younger
ones are normal. The remedy is `/minder:mem:maintain`.

**A.13 Tick telemetry backstop.** `telemetry-missing`: a `[scheduled]` commit of the
last 26 hours left no line in `tick-telemetry.jsonl`, or left one that says
`unmeasured` with a reason. Checkpoints and ticks from before the recorder existed
are skipped. The likeliest cause of a missing line is a routine that runs a pasted
copy of its prompt instead of the one-line loader. `telemetry-layout-drift`: a tick
dispatched more sub-agents than it found transcripts of, so the parser no longer
looks in the right place and undercounts. An absent measurement is gone: never
write a line after the fact. Runs the owner starts by hand leave no telemetry and
are not reported; a tick that never fired is A.12's and `pipeline_health.py`'s
subject.

`publish` settles `routine-step-skipped` on the same evidence: it archives the
question of a routine whose later run did every mandatory step, and raises it when
the tick could not write it itself.

**A.14 Dead-selector backstop.** Over the last fourteen days the constitution check
of `/minder:mem:process` considered no artefact at all
(`constitution.alignment.candidates_considered` in the manifests), while the same
batches made artefacts of the layer it selects from → `process-compatibility`. Zero
*eligible* artefacts is normal; zero *considered* is a selector that names a field
the layer does not have.

**A.15 Reverted-delivery backstop.** A delivery that put back a stale tree over work
that had arrived meanwhile (`scripts/recover_reverted_ticks.py` decides which) →
one `scheduler-tick-reverted-content`, naming the commits. A commit marked as
needing the owner's verdict goes into the same item, as that and not as a proven
loss, with the reason it carries: silence there is how a real loss would be
reported as a clean base. `scheduler-tick-identity-missing`: scheduled commits that
do not declare the base they were built on, most often from a routine with a pasted
prompt. Never repaired here: `scripts/recover_reverted_ticks.py apply` writes into
the working tree for the owner to review, and restoring the content and the state
files that describe it is one decision. A shallow clone is deepened first; when that
is not possible the check is `failed`, not clean.

**A.16 People backfill backstop.** The history from before the people lifecycle is
not converted yet → `people-backfill-pending`. The item is written, refreshed and
archived by `people_backfill.py`; do not write one. A nightly run does not start
the conversion: the owner runs `--people-backfill`, or `/minder:mem:update` runs it
after its commit when a migration asks.

### Scan B — Thread Lifecycle

**B.1 Stale thread detection per-status.** Silence is counted from the last sign of
life: the thread's own dates, a daily summary that names it, the newest note or
record whose `threads:` names it.

| Status | Ask after | A decision is due after |
|---|---|---|
| `waiting-for-response` | 2 weeks | 5 weeks |
| `needs-decision` | 3 weeks | 6 weeks |
| `needs-research` | 4 weeks | 8 weeks |
| `blocked` | 6 weeks | 10 weeks |

Each thread past the first threshold is a question. The program does not see
activity without a link, so look for it: a related task closed or cancelled since,
a bullet of the thread's hub that changed, a record of the last seven days on its
topic or with its people. Any of these → `active`, naming what you found. `stale`
and `unknown` go into `thread-stale-warn` or `thread-stale-escalate`. **A thread is
never closed here**, however strong the signs.

**B.2 Thread-hub linkage backfill.** For an open thread without `hub:` the program
proposes up to three hubs that share people or topic. One hub clearly holds it by
both people and topic → write the link, raise it as `reviewed` (Step 4), answer
`raise`: `publish` asks nothing about a thread that has its hub. A plausible but
weaker match → answer `raise`, naming the hub, and write nothing: it goes into
`thread-hub-linkage-backfill`, one question for all such threads. None fits → `clear`.

**B.3 Orphan CLARIFICATIONS escalation.** Open items older than three weeks
(`orphan-clarification-escalate`) and answered ones still `Applied: no` after two
(`applied-pending`), as one question each with the count by age. Standing items do
not count: their program refreshes them.

### Scan C — People Lifecycle

The rules this scan applies live in `_system/docs/people.md`: the invariants, the automatic-creation rule R1–R8 with
`SURNAME_DISTANCE_MAX`, and the `people:` policy (`create`, `attach_context`,
read from `_system/state/insights-config.yaml`). The model judgments M1–M5 are
specified once, in `.claude/skills/minder-mem-person-add/SKILL.md`
→ `## Model specification`. Neither is restated here.

Scan C writes nothing by hand. Every write is a call to
`python3 _system/scripts/people_core.py` with `--lock lint --lock-token {token}`; the operations, their
preconditions and exit codes are in `people_core.py <operation> --help`. The scan
does not go through the Step 4 confidence-tier table: what is applied on its own
is fixed by the rule and the policy, and everything else becomes a
`person-cluster` or `person-consistency` item.

**C.1 Consistency.** `people_core.py check`. `decision-not-applied` and
`mentions-stale` are repaired through `apply-pending` and `recount`: the decision is
already recorded, applying it is deterministic and reversible (ENGINE_DOCTRINE
§3.1). `people-backfill-pending` is carried by A.16. Every other class comes as
`person-consistency` → one CLARIFICATION per class, listing the addresses.

**C.2 Candidate resolution.** Yours to carry out. `run` only looks whether it is
finished: it is when the core offers nobody to create, nothing of tonight's portion
is left to judge and every planned item is written. What waits for the next night
or for room in the queue is counted, not missing. After the work:
`python3 _system/scripts/lint_scans.py run --only C.2`.

A converted base holds thousands of open mentions. The core sorts them; the model
reads only what the commands below return. Do not read the full `state --json`, the
buffer or the journal here, and do not walk the clusters one by one. Send the output
of `scan-plan` and `queue-plan` to a file in a temporary directory outside the base
and read it from there, in full.

1. `python3 _system/scripts/people_core.py link-mechanical --lock lint --by lint --lock-token {token}` —
   links the mentions one spelled-out surname settles. It never touches bare names and
   never rejoins what an `unlink` told apart. Nothing to judge.
2. `python3 _system/scripts/people_core.py apply-known --lock lint --by lint --lock-token {token}` — learned
   aliases, repeated dismissals and, under `attach_context: auto`, the mentions M1 has
   already called `same`. `skipped` names mentions whose note would not take the
   answer; they stay open — put them in the run summary.
3. `python3 _system/scripts/people_core.py scan-plan --json` — all the model has to
   decide, from one read: `create`, the clusters the automatic-creation rule accepts;
   `judge`, this run's questions «is this that person?», each with its `mentions` and
   the `circle` of the person among the people of those notes; `people`, the facts of
   every person named there. `judge_left` questions wait for the next run, `judged`
   have an answer on the same data, `open_clusters` is the size of the backlog.
4. For each entry of `create`:
   - `create: auto` → M2 → `python3 _system/scripts/people_core.py create --lock lint --lock-token {token}
     --candidate … --id … --name … [--role …] [--org …] --origin … --is-sensitive …
     --context-file PATH --basis rule --by lint`, with the entry's `candidates`.
     `E_UNDONE` → the owner has taken this creation back: leave the mention open.
   - `create: journal` → no decision is written; the cluster's item (step 7, `eligible`
     in the plan) gets `Suggested action: person-create`, whose `Proposal` takes
     `name` / `role` / `org` from M2's output.
   - At least one person created → run `scan-plan` once more and take `judge` and
     `people` from the new output: it now asks about the open mentions of that name.
5. For each entry of `judge` → M1 between its `mentions` and `people[person]`, against
   every person of `compatible` → one line of a JSON file: `[{"anchor", "person",
   "verdict": "same" | "different" | "unknown", "evidence"}]`. M1's
   `exclude_ids` and flags belong to capture: here `evidence` says it in words. Then
   one call:
   `python3 _system/scripts/people_core.py judge --lock lint --by lint --lock-token {token} --json-file PATH`.
   - The core applies the policy: `same` is attached under `attach_context: auto` and
     proposed under `journal`; `different` drops the proposal; `unknown` keeps it for
     the owner's item. A verdict stands until the mentions or the person change.
   - `different`, and M1 gives `same` for another person of `compatible` → add a second
     line for that person.
   - When the mentions of one entry are plainly two people → `people_core.py unlink
     --lock lint --lock-token {token} --candidate … --target … --by lint --role-conflict false --evidence …`
     and no verdict: the next run asks about each.
   - One list per run. Do not run `scan-plan` again to get the next portion:
     `judge_left` is for the next night. A `refused` result is reported, not retried.
6. Historical clusters go through steps 1–5 exactly as new ones. Which of them reach
   the queue is the `historical` policy: under `all` every open cluster; under
   `recurring` only those whose NAME — the family of step 6a, not the single cluster —
   comes up more than once. After the backfill every historical mention is a cluster
   of its own, so counting per cluster would hold back even a name the base says
   ninety-three times. A family held back stays open, enters the set as soon as
   `/minder:mem:process` gives it a second mention (where the rule above may then
   create it), and `/minder:mem:person:add` finds it at any time — the owner can add
   that person without waiting and without changing the key.
6a. The portion and its order:

   ```bash
   python3 _system/scripts/people_core.py queue-plan --json
   ```

   It returns `{"render": [anchors], "open_items": N, "waiting_families": M,
   "held_back_families": H, "rewrite": [anchors], "clusters": […], "people": …,
   "policy": {…}}`. `render` is the set from step 6, ordered by the
   mentions of the name family (descending), then by the date of the last mention
   (descending), then by carrying a surname, and cut so that the unresolved
   `person-cluster` items already in `## Open Items` plus the new ones do not exceed
   `queue_open_max`. A **name family** is the clusters sharing a first name as the
   owner reads it; a surname does not split one. It is a unit of counting and pace
   only — never «one person»: `create` and `attach` are decided per cluster. **One
   open item per family:** the next question about that name appears only once the
   previous one is answered, and the item goes to the cluster carrying a surname, on
   a tie to the one with more mentions. Clusters with the mechanical marks of
   thinness — a name met once and never with a surname (judged per family), no quote
   at all, a `name_display` longer than three words — go last; the mark never drops a
   cluster, the owner is asked about everyone. An item that is already open is
   rewritten outside the threshold: a rewrite is not a new item — `rewrite` names the
   items whose `Candidates`, `Prior answer` or `Mentions` changed.

   `clusters` holds, for `render` and `rewrite`, what the texts are written from:
   `mentions`, `proposal` with `proposal_evidence`, `prior`, `eligible`, the
   `compatible` people (their facts are in `people`); `why` — the reasons nobody but
   the owner settles it; `same_record` — everybody else of that first name in the same
   record, with the surname and the registry id when known.
6b. **M3, only here.** A new item may carry `near`: at most three clusters of the same
   name with something else in common. Where M3 says one of them is the same person →
   `people_core.py link --lock lint --lock-token {token} --candidate {anchor} --target {near anchor} --by lint
   --role-conflict {true|false} --evidence …`. `E_UNDONE` → the owner told them apart:
   leave it. After any link run `queue-plan` once more and write the texts from it.
7. For the anchors of `render` and `rewrite`, and for an open item whose proposal step 5
   changed, the model writes the M5 texts into a JSON file — `{"date": "YYYY-MM-DD", "run_id": "…", "items":
   {"{anchor}": {"suggested_action", "proposal", "evidence": [], "competitors": [],
   "context", "dismiss_reason"}}}`, where `dismiss_reason` (`one_off` | `not_person`)
   is carried only by a `person-dismiss` item — and runs `people_core.py render-queue --lock lint --lock-token {token} --texts-file PATH`.
   The core owns the item shape, its place in this run's `## lint {date} {run-id}`
   group, the in-place rewrite and the archiving of decided clusters.
   `E_TEXTS_MISSING` names the anchors still without texts: write them and rerun.
   `E_TEXT_NAMESAKE` names people of `same_record` (`namesakes`) the text leaves out:
   say in it who they are, by surname, and rerun; nothing was written.
   `E_NOT_PLANNED` names an anchor outside this run's portion: drop it — its turn
   comes when the queue has room.
8. A historical occurrence and a file from its `files` holding an unmarked
   `name_pattern` match whose form already signs a link to another person, with the
   candidate id neither in a marker nor in that file's `people_pending`
   (`check` class `legacy-ambiguous-span`) → M4 →
   `people_core.py place-markers --lock lint --lock-token {token} --json-file PATH`. Markers are placed for
   `this`; `people_pending` is added whatever the verdict.

**What the step reports.** Into the run summary and `log_lint.md`: linked, attached,
created; judged `same` / `different` / `unknown`, and `judge_left` as «N mentions wait
for the next night» whenever it is not zero; rendered N, open in the queue K, waiting
their turn M. Under `historical: recurring` the same line says how
many clusters are held back as one-off mentions and what brings them back — a second
mention of that person. When the policy is the default because there was nobody to ask
(`--people-backfill` below), the line says that too.

Every decision is written by the call that makes it, so an interrupted run resumes from
the journal state.

### Scan D — Note Lifecycle

**D.1 Dedup scan (content-merging, not destructive).** The program offers the
likeliest pairs first. A pair is a candidate when the notes share a layer, a type and two tags and
are alike by half or more, by title or by text — two notes of one source by file name
too, for a recording worked through twice: the threshold and how likeness is
measured are in `lint_scans_pairs.py`. Two records of different days are compared by
text alone — a meeting that repeats keeps its title. Read both notes. `same`: one
could be merged into the other with nothing lost.
`different`: each says something of its own, be it the same topic or the same day.

`judge` never merges. For a pair judged `same`:

1. **Similarity scoring:**
   - Title similarity (normalized Levenshtein) × 20%
   - Body semantic similarity (your judgment 0–100) × 40%
   - Frontmatter overlap (tags, people, projects: shared / total) × 40%
2. Combined score ≥ 90% → strong floor; 75–90% → weak floor; < 75% → no merge
3. The tier table of Step 4 gives the tier. `surfaced` and no merge → change nothing:
   `publish` raises `dedup-surfaced` for the pair. Otherwise merge before
   `publish`, which then leaves the pair out:
   - **Primary selection** — completeness score:
     - Frontmatter fields filled: +1 each (id, created, modified, tags, people, projects)
     - Evidence Trail present: +3
     - Hub linkage: +2
     - Content length: +1 per 100 words capped at 5
     - Age (oldest): +1
     - Tie-breaker: oldest `created:` → alphabetical id ascending
   - **Unique content extraction** — LLM reads secondary body, identifies content NOT in primary
   - **Merge:**
     - Frontmatter union (tags/people/projects)
     - `modified: {today}`
     - Body: append unique bullets в matching primary sections; add new sections если secondary имеет не-existing
     - `## Evidence Trail`: prepend entry `{today}: merged content from deduplicated note [[secondary-id]]`
     - **Open tasks** — one task is one open line in the base, and it stands in the
       primary. A `- [ ]` line only the secondary has moves there with its `^task-id`,
       so the task list already knows it. One the primary has too, in whatever words,
       is not copied: its `^task-id` is added to the primary's line, after the one that
       is there — when that line is open. When it is done (`- [x]`), the secondary's open
       line is copied as a line of its own with its id: a done line holds no task open. No id disappears, so no line of `TASKS.md`, which is not yours to edit,
       is left without its task
   - **Secondary treatment:**
     - `silent` / `noted`: the backlink redirect below, `PROCESSED.md` source pointers → primary, then
       `python3 _system/scripts/archive_duplicate.py --note {secondary path} --into {primary path} --by lint --lock-token {token}`:
       the secondary moves whole to `4_archive/` with its Archive Note. It is never deleted. The program refuses while an
       open task of the secondary is missing from the primary (move that task first), and when the secondary
       changed meanwhile: then read it again
     - `reviewed`: keep secondary, frontmatter `status: merged-into, merged_into: {primary-id}, modified: today`, CLARIFICATION `dedup-reviewed`. Its own `- [ ]` lines become plain text, without the box and without the `^task-id` — `- {text} (open in [[{primary-id}]])`: the task list is gathered from the open lines of every note, whatever its `status:`

4. **Backlink redirect (mandatory for a silent or noted merge):**
   - Grep all `.md` files for `[[{secondary-id}]]` content wikilinks
   - Skip audit files: `_system/state/log_lint.md`, `_system/state/CLARIFICATIONS.md ## Resolved Items`, `_system/state/CLARIFICATIONS_ARCHIVE.md`, primary note's `## Evidence Trail`
   - Rewrite elsewhere `[[{secondary-id}]]` → `[[{primary-id}]]`, silent tier per-fix
   - Also grep tags `person/{secondary-id}` (rare — applies only if dedup target was profile)
   - Log each as fix-id с qualifier `dedup-backlink-redirect`
   - **Completion Gate check:** post-merge grep `[[{secondary-id}]]` in non-audit files → must return 0

**D.2 Evidence Trail backfill.** A knowledge note whose `source:` leads to an
existing file and which has no `## Evidence Trail` gets one with a single line that
names the source. That is schema completion from known data, so it is silent.

An opt-in run the owner asks for may go further: read the source and the note and
reconstruct which insight came from where. That is reasoning, so its floor is
`weak`, its tier at least `reviewed`, and a source that is not there or an uncertain
reading becomes `evidence-trail-backfill-surfaced`.

**D.3 Orphan notes.** Knowledge notes outside the archive that no hub, record,
thread or other note links to → `orphan-note`: link it from a hub or archive it.

**D.4 Stale hub vs fresh material.** A hub whose linked notes went on without it: the
newest is more than 60 days younger than the hub's last edit, and at least two are
newer. Linked means a wikilink in either direction; a shared `domains:` value is too
coarse to count. Read «Текущее понимание» against the notes in `refs`. `raise`: the
synthesis does not say what they add; `clear`: it already does. Always the owner's
move, whatever your confidence: a hub carries the owner's interpretation, not a
summary that could be derived. Actions: `update-hub-synthesis` / `split-hub` /
`archive-hub` / `dismiss`.

### Scan E — Focus

**E.1 SOUL focus drift.** One question a run. Compare Focus (Work and Personal) with
the last two weeks — the daily summaries in `refs`, or the records when there are
few: themes in the activity that Focus lacks, Focus items nothing happened on,
something new taking shape. `raise` with three to five sentences of evidence that
name them; they become `soul-focus-drift`. SOUL is never edited.

---

### Scan F — Constitution Alignment

The health of `0_constitution/`. Scan F never edits the body of a principle (L1
write limit — see `0_constitution/CONSTITUTION.md` §8): it appends to the Evidence
Trail, and on a merge of F.5 fills the fields named there. When F.2, F.3, F.4 and
F.7 are due is decided in one place, `lint_scans_rules.py`, which the ledger asks
too.

#### F.1 — Stale principles (daily)

`last_reviewed` older than 180 days → `principle-stale`: confirm, rephrase or
deprecate.

#### F.2 — Historical drift re-scan (when a principle reads differently)

Due when a principle in use reads differently than at `f2_last_ran_at` of
`log_lint.md`'s frontmatter. What every check of a decision writes into a principle
— `last_applied`, `last_reviewed`, `modified`, the Evidence Trail — does not count,
nor do `CONSTITUTION.md` and principles that are gone, out of use or only renamed:
citing a principle is not changing it. The past is read from git, so the program first
brings the whole history of a short clone here; when it cannot, the check is `failed`
with git's reason. The owner can ask for a look back at any time with
`--rescan-drift --days N` (default 30).

**One question per changed principle.** It gives the wording before and after and
lists in `refs` the decisions and observations of the window, which reaches back to
the change, at least 30 days and at most 90; `--days` widens it and never narrows it.
A change with nothing decided or observed in its window asks nothing.

1. Read the list and name those the change bears on. That is a reading of titles and,
   where a title is not enough, of the notes — not a run of the check on each.
2. Send only those through the per-artefact logic of `/minder:mem:process` Step 3.7.5,
   both eligibility paths included, with `/minder:mem:check-decision
   --from-pipeline /minder:mem:lint` (`caller_class: mechanical`: no commit per record)
   and this repository's `zettelkasten/`, as an absolute path, for its `base`.
3. Answer. One or more that Step 3.7.5 would raise → `raise`, naming each by id with
   the reason. None → `clear`, saying how many you looked at and how many you checked.

The item is `principle-drift-retro` about the principle, so the owner can tell a look
back from a live `principle-drift`. It leaves the queue when the principle is looked at
again and agrees, or goes out of use.

Under `--rescan-drift` with no changed principle each decision of the window is a
question of its own, and its observations are one: the owner asked for that and is there.

- An artefact whose batch manifest (`_system/state/batches/{batch_id}.json`) shows
  three or more fixes, or a removed invention, is not checked; say so in the
  evidence. A manifest that cannot be read excludes nothing.
- When `/minder:mem:check-decision` fails, leave the question unanswered, note it in
  the log and go on. The marker then stays, and the next run asks again.
- Never edit a principle's body.

**The marker.** When every question is answered, write `f2_last_ran_at: <started_at
of this run>` into the frontmatter of `log_lint.md`; the detail of the check names
the value. Then `python3 _system/scripts/lint_scans.py run --only F.2`.
A base without the marker is not re-scanned — its earlier changes are ones the owner already lives with: write the marker, that
is all. A `--rescan-drift` run with no changed principle leaves the marker as it is.

#### F.3 — Candidate aggregation (weekly)

Due until this week's archive exists, whatever the day, and under `--weekly`. An
empty buffer is `nothing`.

Pipeline:
1. Render ONE CLARIFICATION `principle-candidate-batch` with **all
   candidates inline** (not by reference to the jsonl — entries must stay
   readable if the file rotates). Per candidate render EVERY field that helps
   the owner judge without re-reading the source: situation, observation (the
   verbatim quote), hypothesis, `brief_reasoning` (falsifier + alternative
   reading + record count, when present), suggested_type, suggested_domain,
   `dimension` (cognitive-model axis slug, if present), origin, session_id,
   record_ref, date captured.

   **Promotion outcomes — the owner's review must land somewhere (this is the
   help, so nothing he decides is lost):** for each candidate the owner's
   verdict routes to one of —
   - **Promote → new principle:** author it; if it carries a `dimension`, set
     `cognitive_axes: [{dimension}]` AND `source_quote: {observation}` (the
     DEC-3 anchor); then make the **hot-reach decision** — does this change how
     an assistant should engage the owner day-to-day? If yes, weigh `core: true`
     (it reaches actors via `constitution_core_view`; budget is 5–8) or fold the
     rail into SOUL `Context for Agents`; if it only matters to the owner's own
     pipelines, leave non-core.
   - **Sharpen existing principle:** the candidate makes a vague principle
     specific/conditional → refine that principle's statement; carry
     `cognitive_axes`/`source_quote` if missing.
   - **Reject / not-a-principle:** record the owner's reason inline (his
     reflection IS the audit), candidate stays in the archived jsonl.
   - **Defer:** keep for a later batch.
   The owner's free-text reflection on a candidate is itself signal — when it
   sharpens or contradicts an existing principle, treat it as a new observation
   (it can seed the next candidate or an Evidence-Trail entry), so the model
   actualizes from his feedback, not only from the lens.
2. **Archive + verify + clear** — invoke:
   ```bash
   python3 _system/scripts/archive_buffer.py --week {YYYY}-W{WW}
   ```
   with the week the check names. The script adds the buffer to
   `_system/state/lint-context/weekly/{YYYY}-W{WW}-principle-candidates-archived.jsonl`,
   re-reads the archive, verifies the line count, then clears the
   buffer. An archive that is already there keeps its lines: a second batch of
   the week (`--weekly`) joins it, and has a `principle-candidate-batch` item of its own. Exit code 2 = verify failed → raise CLARIFICATION
   `lint-archive-failure` with stderr message as body; **buffer is not
   cleared** on failure so candidates persist for next week's retry.
3. The aggregate CLARIFICATION references the archive path
   (`_system/state/lint-context/weekly/{YYYY}-W{WW}-principle-candidates-archived.jsonl`)
   so the user can trace each candidate from the CLARIFICATION back to
   the raw buffer entry.

Never silent-delete a candidate. If owner rejects one on review, he writes
the rejection outcome inline in the resolved CLARIFICATION — the
archived jsonl stays forever as audit trail.

Afterwards: `python3 _system/scripts/lint_scans.py run --only F.3`.

#### F.4 — Health metrics (monthly)

Due until the month's file has its block, whatever the day, and under `--weekly`.

Append a block to `_system/state/lint-context/monthly/{YYYY-MM}.md` under a
dedicated `## Constitution` section:

```
## Constitution ({YYYY-MM})
- Active principles: {N}
  - axioms: {N} · principles: {N} · rules: {N}
- Core (core=true, non-placeholder): {N} (watch: surfaces F.6 if > 10)
- Archived this month: {N}
- Stale surfaced this month (F.1): {N}
- Candidates surfaced: {N_total} → accepted {N_accepted} / rejected {N_rejected} / deferred {N_deferred}
- Auto-merges performed (F.5): {exact: N, llm: N}
- Cognitive-model axes: {P} promoted / {B} blank{ — blank: {blank list} if B>0}
- Evidence Trail compactions (F.7 approved): {N}
- Most-cited principles (top 3 by Evidence Trail length): {id1}, {id2}, {id3}
- Most-contradicted (top 3 by citation-violated count, if any): ...
```

Numbers come from this month's log_lint.md entries + a tree walk at
write time. The cognitive-model axes line comes from
`python3 _system/scripts/render_cognitive_model_hub.py --stats` (reads
constitution state, prints `{status_counts, blank_axes}`, never touches the
hub file). This is information for owner's review, not a trigger for
automation — a long-blank axis is a coverage gap to fill, not an error. It is
also the low-noise reconciliation surface for the owner-gated promotion step:
if a cognitive-model candidate was promoted but its principle was never tagged
with `cognitive_axes`, the affected axis simply shows here as still blank (or
under-linked), surfaced monthly without per-candidate nagging.

The file may not exist yet; Step 6 adds its summary to the same one later.
Afterwards: `python3 _system/scripts/lint_scans.py run --only F.4`.

#### F.5 — LLM-judge merge (daily, L2 write)

The program compares every candidate of `principle-candidates.jsonl` with the
principles in use. A candidate of `origin: personal` that says the same word for word
as one principle of its type and scope is listed as `principle-automerge-exact`
(`0_constitution/CONSTITUTION.md` §8.1 says what counts as the same). The same words
under another origin, type or scope, or in two principles, go to the owner as `principle-automerge-llm`, by itself and without a
question to you. Each other candidate, unless already marked as likely noise, is a
question that names the principles of its domain.

**Level 1 — exact match (no LLM).** For each one the program lists: append an
Evidence Trail entry to the active principle (`automerge-exact` event type, today's date, reference the candidate record),
**propagate the candidate's `applies_in_concepts[]` to the principle
frontmatter** (set-union with existing, then
`_common.py::normalize_concept_list()` to dedupe/sanitise; write back),
**and propagate the candidate's `dimension` (if present) into the
principle's `cognitive_axes:`** (set-union with existing, default `[]`;
write back — this keeps `hub-cognitive-model` promoting the right axis when
a cognitive-model candidate merges into an existing principle).
**If the target principle has no `source_quote:` yet, set it from the
candidate's `observation`** (the verbatim grounding quote — the DEC-3 anchor;
never overwrite an existing one).
Then remove the candidate from the buffer, raise CLARIFICATION
`principle-automerge-exact` (info-only). When the `cognitive_axes` set-union
or `source_quote` actually changed the principle, name it in the CLARIFICATION
«Action taken» line (`cognitive_axes: {old} → {new}`; `source_quote: set`) so
the field change is directly auditable, not only inferable from the candidate.

Then `python3 _system/scripts/lint_scans.py run --only F.5`: it looks for today's
`automerge-exact` entry in each of these principles.

**Level 2 — Opus LLM-judge (for everything not resolved by Level 1).**
Judge it by this prompt:

> Candidate: `{content}`
> Active principles in overlapping domains: `{list}`
> Is the candidate:
>   (a) a semantic duplicate of one of the principles (same meaning,
>       different wording)?
>   (b) an edge-case / extension of one principle (adds context without
>       contradicting)?
>   (c) a new independent principle?
>   (d) noise / non-principle (stylistic / emotional reaction without
>       rule-content)?
> Return JSON `{verdict, target_principle_id, confidence, reasoning}`.

- `(a) confidence > 0.8` → automerge as in Level 1, CLARIFICATION
  `principle-automerge-llm` (info, with LLM reasoning preserved).
  **Propagate `applies_in_concepts[]` from the candidate buffer entry
  to the target principle's frontmatter:** read existing
  `applies_in_concepts:` (default `[]`), set-union with the candidate's
  `applies_in_concepts[]`, run the result through
  `_common.py::normalize_concept_list()` to dedupe and sanitise, write
  back. Never raises — autonomous propagation under the same concept-
  layer policy as A.7. **Also set-union the candidate's `dimension` (if
  present) into the target's `cognitive_axes:`, and — if the target has no
  `source_quote:` yet — set it from the candidate's `observation`** (the
  DEC-3 anchor; never overwrite an existing one), same write boundary, so
  the cognitive-model hub promotes the merged axis.
- `(b) confidence > 0.8` → add candidate to the target principle's
  `## Related` section as an edge-case reference. CLARIFICATION
  `principle-extended-llm` (info, owner may override). Same
  `applies_in_concepts[]`, `dimension → cognitive_axes`, and
  `source_quote` (set-if-missing) propagation rules as (a).
- `(c)` or low-confidence → candidate stays in buffer for F.3 weekly
  aggregate.
- `(d) confidence > 0.9` → tag candidate as suggested-noise in the
  buffer (add `"suggested_noise": true` to the jsonl entry); F.3 surfaces
  these in a distinct section for explicit owner confirmation. Never
  silent-discard.

**Type and scope guard.** Level 2 merges only within one `type`: a candidate whose
`suggested_type` is another, or `unknown`, is raised instead. If a candidate and a
matching active principle differ in `scope` (e.g. candidate is `personal`, principle
is `shared`; a candidate that names no scope is `personal`), do not automerge. Raise CLARIFICATION `principle-automerge-scope-mismatch`
so owner resolves the scope before merge.

**Non-personal-origin guard.** Candidates whose `origin` is anything
other than `personal` (e.g. `work`, `external`, `bootstrap-raw-scan`,
`bootstrap-profile`, `agent-lens`) or not stated never qualify for an automatic merge
of either level — always surface as CLARIFICATION (info tier) and let owner confirm
whether the pattern belongs in the personal tree. Rationale: these
origins represent inferred / batch-extracted / cross-context signals
where high recall is expected at the cost of precision; auto-merge
would erode constitution signal density. Only `origin: personal`
(in-the-moment owner-attended capture) is precise enough to qualify.

**`dimension → cognitive_axes` closure (read with the guard above).** The
`cognitive-model` lens stamps its candidates `origin: agent-lens`, so they are
blocked from automatic Level 2 merge — the L2 `dimension → cognitive_axes`
propagation above therefore does NOT fire for them automatically. For
cognitive-model candidates the path is: the `dimension` is carried to the F.3
weekly batch (which renders it per candidate), and the owner sets
`cognitive_axes` on the principle when promoting (whether merging into an
existing principle or authoring a new one — see CONSTITUTION.md §3). The Level 1
exact-match path and the L2 propagation fire automatically only for a future
`origin: personal` candidate that carries a `dimension`. So the hub's `promoted`
status for an axis is, by design, owner-gated — consistent with constitution
sovereignty; the lens contributes the `evidenced` status (live candidate), the
owner confirms the `promoted` status.

**The answer to the question.** Merged under (a) or (b), left for the weekly batch
under (c), or marked under (d) → `clear`, saying which. A duplicate or an edge case
you may not merge — a guard above stopped it — → `raise`, naming the principle in the evidence: `publish` asks the owner
with `principle-automerge-llm`, and says there that nothing has been merged. The item
leaves the queue when the candidate has left the buffer. On a
scope mismatch write `principle-automerge-scope-mismatch` yourself and answer
`clear`.

#### F.6 — Core bloat watch (daily)

Principles with `core: true` that are not placeholders. Up to 8 is silent; 9 or 10
is a line for the monthly summary, given in the detail; more than 10 →
`core-bloat`: which of them follow from another core entry?

#### F.7 — Evidence Trail compaction (weekly)

The first run of the week, and under `--weekly`. A trail of more than 50 entries →
`evidence-trail-compact`, one question per principle. The owner chooses:

1. **LLM-compact.** Entries older than the protected window become one
   `[compacted]` line of the form
   `{YYYY-MM}..{YYYY-MM} — cited N times across M decisions; pattern:
   {one-line synthesis}`; the owner approves, edits or rejects it.
2. **Keep as-is.** The history is worth its length.
3. **Selective.** The owner lists dates or refs to remove.

On 1 or 3: `python3 _system/scripts/compact_evidence_trail.py --file {path}
--cutoff {YYYY-MM-DD} --summary "{approved text}"`. The script protects the last
365 days.

#### F.8 — Cognitive-axes integrity (daily)

The optional `cognitive_axes` of principles, which feeds
`5_meta/mocs/hub-cognitive-model.md`, against the axis list in
`_system/registries/lenses/cognitive-model/prompt.md`: a value that is not a list
of slugs (`cognitive-axes-malformed`), a slug the list does not have
(`cognitive-axes-unknown-slug`; the hub drops it without a word), a slug twice
(`cognitive-axes-duplicate`), a `scope: sensitive` principle in a hub that is not
owner-only (`cognitive-hub-sensitivity-mismatch`). A missing field is never a
finding. When the axis list itself cannot be read the check is `failed`: without it
nothing can be called clean. The constitution is not repaired here.

`soul-manual-edit-to-auto-zone` is raised by `render_soul_values.py`, not by a check
of this scan.

### Scan G — Archive Contract enforcement, and what has stopped by itself

G.1–G.4: archived entries without the reason that
`_system/docs/lifecycle.md → Archive Contract` asks for. Only what was archived on or after the day the contract names is
looked at; earlier entries, and entries without a date, are not reported.

#### G.1 — File-based entities: missing `## Archive Note`

Knowledge notes with `status: archived` and hubs in `4_archive/`, with an
`archived_at` and no `## Archive Note` → `archive-note-missing`. Principles are not
covered: their reason is the `deprecated` entry of the Evidence Trail.

#### G.2 — Registry-row entities: empty `Reason` cell

`## Deprecated Sources` (SOURCES.md), `## Stale People` (PEOPLE.md), `## Archived
Projects` and `## Retired Identifiers` (PROJECTS.md), `## Paused/Archived Lenses`
(AGENT_LENSES.md) → `archive-reason-missing`. A table without a date column cannot
show which rows are new; the detail says how many rows that leaves out.

#### G.3 — Bullet-list variant (TASKS Stale)

A task that came into `## Stale` of TASKS.md since the previous commit without an
italic `*(reason)*` at its end → `archive-reason-missing`.

#### G.4 — Queue-based archival: missing required field

Queue items closed by an archiving action (`dismiss`, `dismiss-duplicate`,
`person-dismiss`, `archive-hub`, `close-thread`, `merge-notes`, `pursue-or-close` with `choice:
close`) without a `**Rationale:**`, and resolved threads without a
`**Resolution:**` → `archive-reason-missing`. A lens switched to `paused` or `draft` in
`_system/state/insights-config.yaml` without a `reason` is asked for in the same way.
A switch without a usable status, given twice, or for an id no lens has, is the one standing question
`lens-switch-unusable`, with the line and the nearest id.

A missing reason is always the owner's to fill in: never write one.

#### G.5 — Lenses their runs have paused

Not an archive: an active lens the schedule passes over, because its last three
verdicts are all `rejected` (`python3 _system/scripts/lens_due.py --paused --base .`; the rule is
`_system/registries/AGENT_LENSES.md → Cadence semantics`). One standing question
per lens, `agent-lens-compatibility` with the lens id as its subject, asked every
night, also when no lens is due. It closes by itself when a run ends
`ok` or `empty`, or when the lens is no longer on (`lens_due.py --list`). A lens, a registry, a
switch or a history of runs that cannot be read closes nothing. Neither the prompt nor the registry
is edited here.

### Scan H — Manifest schema validation

The producers normalise every manifest before writing it. This scan reads what is on
disk against the published schema, so a producer's bug, a hand edit or a schema
that moved without its producer is seen. **A manifest is never corrected here**:
downstream consumers rely on the contract, and the owner finds the cause.

#### H.1 — Validate recent batches against schema

`lint_manifest_schema.py` on the manifests of the last 26 hours, none older than
`_system/state/batches/.validator-baseline`, which the first run writes.

| Finding | Meaning |
|---|---|
| `manifest-schema-violation` | the manifest breaks the schema; the detail has the first errors and their number |
| `manifest-schema-unknown-version` | no schema for its `format_version`: ship `v{N}.json`, or roll the producer back |
| `validator-internal-error` | the validator itself failed on this manifest |

Manifests in quarantine (`section_extras.quarantine`) are counted and not raised: no
deterministic repair reaches conformance, and inventing the missing data is not one.
A violation of an older batch is usually repairable:
`python3 _system/scripts/rewrite_manifest_violations.py --batches-dir
_system/state/batches --base . --apply --quarantine`.

#### When the validator cannot do its work

**Do not install anything for this scan.** Without `jsonschema` the outline of each
manifest is checked instead and the result is `degraded`; say so in the log entry.
When the helper does not run at all, the check is `failed` with its last line: raise
one `validator-helper-failed` with that text and go on.

---

## Step 4 — Apply Worklist

What is left for you after `run --fix` and the questions, in this order:

1. The repairs `run` could only offer: A.8.
2. The rows and pairs you decide: A.11, B.2, D.1.
3. The checks you carry out: C.2, F.2, F.3, F.4, F.5.
4. The items `publish` does not write: `content-type-canon-*`, `content-type-unknown`,
   the `identity-*` and `projects-array-*` codes, `telemetry-*`,
   `scheduler-tick-*`, `person-consistency`, `manifest-schema-*`, `validator-*`.
   Write each in the format below, one item per class for A.13, A.15 and C.1 and
   one per subject for the rest. When an open item of that type and subject exists,
   add no second one; when it is about another event, add a dated line to its
   Context. `publish` prints this list again under «left to the skill's own
   routing», with the counts.

### Confidence tier routing

Every repair and merge of yours goes through this table. An item has:
- Rule-based floor: `strong` | `weak` — printed with the finding
- LLM verdict (4-point rubric с explicit evidence): `high` | `confident` | `probable` | `unsure` | `skip`

LLM verdict prompt (template):
```
Proposed fix: {operation} on {target}.
Context: {SOUL + PEOPLE + Lint Context Store relevant + related notes/hub}.

Answer each (y/n + one-sentence evidence):
1. Is structural match sufficient to apply without further review?
2. Does surrounding context corroborate?
3. Is there an analogous resolved case in CLARIFICATIONS archive?
4. Is there clean counter-evidence suggesting this fix is wrong?

Provide verdict: high | confident | probable | unsure | skip
Provide 2-sentence reasoning.
```

Positives − Negatives → verdict:
- 3–4 pos, 0 neg → `high`
- 2–3 pos, 0 neg → `confident`
- 1–2 pos OR 1 neg → `probable`
- 0 pos OR 2+ neg → `unsure`
- Clean counter-evidence present → `skip`

### Tier combined table → action

| Floor | LLM verdict | Tier | Action |
|---|---|---|---|
| strong | high | `silent` | Apply, log_lint.md Auto-Fixes entry (no CLARIFICATION) |
| strong | confident | `noted` | Apply, log_lint.md Auto-Fixes entry with confidence note (no CLARIFICATION) |
| strong | probable | `reviewed` | Apply + CLARIFICATION «validate» (cross-referenced by fix-id) + log_lint.md Auto-Fixes entry |
| weak | high | `reviewed` | Apply + CLARIFICATION (semantic-only match — always validate) + log_lint.md Auto-Fixes entry |
| weak | confident | `surfaced` | No apply, CLARIFICATION only |
| strong | unsure | `surfaced` | No apply, CLARIFICATION only |
| any | unsure (2+ neg) OR skip | `hidden` | No apply, no CLARIFICATION, log_lint.md Hidden subsection only |

**NO inline markers** in target files regardless of tier — see §«No inline markers в target files» below. `log_lint.md` is the single source of truth for audit trail; notes остаются clean reading state.

### HARD RULES override (non-negotiable)

Regardless of tier routing:
- Thread closure (move OPEN_THREADS Active → Resolved + hub coordination) → NEVER apply, max tier `surfaced`
- SOUL.md edits → NEVER apply
- The body of a record or note → NEVER, except: a merge of duplicates with the links that follow it (D.1), a line in an Evidence Trail, a misplaced frontmatter fence (A.2), and **the people markers of Scan C** (below)
- PEOPLE.md `Mentions` / `Last` written other than by `people_core.py recount` → NEVER

**People** (Scan C) — never routed through this table: registry rows, profiles, people decisions **and the markers in record bodies** are written only by `people_core.py`, under the rule and policy in `_system/docs/people.md` (`Automatic creation`, `Policy`). You never write them yourself, and the two rules above do not forbid them: a `<!--cand:…-->` marker is not an audit trail of a fix — it is which mention the base is talking about, and the body edit that places it is the lifecycle's own, planned and recorded as a decision in `people-resolutions.jsonl`. Step 8 of C.2 runs `people_core.py place-markers`; that is the whole of the exception.

### Conflict handling (same file, multiple ops)

Sequential mutation — each op re-reads target file immediately before write (catches earlier mutations). All auto-fix ops idempotent (check-before-apply) → re-reads safe.

### No inline markers в target files

Scope: **markers about a fix**. The people markers of Scan C are a different
thing — see the People line above — and are placed by `people_core.py`, never by
this skill.

**`log_lint.md` = single source of truth** для all fix audit trail. NO HTML-comment markers inserted в target notes. Rationale:
- Notes остаются clean для reading/reference use — not polluted debug info
- No marker accumulation across multiple lint runs (avoid N markers per file after N runs)
- Centralized history in one file simplifies grep + audit + rollback
- git commit + fix-id combination уникально locates any change

**Forensic workflow:**
- Странное изменение в файле X → `grep "target:{X}" _system/state/log_lint.md` → full fix record (fix-id + operation + before/after + reasoning + rollback hint)
- «Find all dedup operations» → `grep "operation:dedup" _system/state/log_lint.md`
- «Find all Evidence Trail backfills» → `grep "operation:evidence-trail" _system/state/log_lint.md`
- Rollback → `git log` + fix-id lookup → `git revert` or manual

### fix-id format (mandatory extended)

**Normal run:**
```
lint-{YYYYMMDD}-{run-seq}-{operation-qualifier}-{op-seq}
```

**`--force` run:**
```
lint-{YYYYMMDD}-{run-seq}-p{PID}-{operation-qualifier}-{op-seq}
```

Components:
- `YYYYMMDD` — UTC date of lint run start (no dashes)
- `run-seq` — 3-digit counter per day (`001`, `002`, ...)
- `p{PID}` — **only when `--force` flag active** — OS process ID, so that a run repeated within hours is told apart from the one before it
- `operation-qualifier` — **mandatory** — operation class identifier (kebab-case). Examples: `scan-a`, `scan-b`, `scan-c`, `scan-d-trail`, `dedup`, `dedup-backlink-redirect`, `people-apply-pending`, `people-recount`
- `op-seq` — sequential counter per qualifier within run

Examples:
- `lint-20260420-001-evidence-trail-42` — 42nd Evidence Trail backfill в run 001 on 2026-04-20 (normal)
- `lint-20260420-001-dedup-1` — 1st dedup merge (normal)
- `lint-20260420-001-people-recount-1` — 1st people `recount` autofix (normal)
- `lint-20260420-002-p54321-scan-a-7` — Scan A fix #7 in `--force` run (PID 54321)

**Qualifier обязателен** — enables greppable operation-level analysis directly в `log_lint.md` без lookup tables.

`--force` skips the recent-run check and nothing else: it never passes a lock.

### Applied CLARIFICATION format (mandatory Context field)

```markdown
### {YYYY-MM-DD} — {reason-code}: {subject-short-title}

**Type:** {reason-code}
**Subject:** {entity-id}
**Source:** lint-{run-id}
**Suggested action:** {canonical Resolution-action verb — see `_system/docs/clarifications.md → Resolution-action vocabulary`}
**Confidence tier:** {silent|noted|reviewed|surfaced}
**Applied:** {no — if surfaced, yes/fix-{id} — if reviewed}
**Fix-id:** lint-{run-id}-{seq} (cross-reference to log_lint.md Auto-Fixes entry, если applied)

**Quote:** > «{verbatim fragment, 1-3 sentences, when applicable (transcript source)}»

**Context:** {2-4 sentence paragraph — what ambiguity is about, why uncertain, related entities inline with wikilinks, relevant facts from Lint Context Store / SOUL / related hub, 1-2 candidate resolutions with pros/cons}

**Recent contexts:**
- [[{note-id-1}]] — {1-line hint, date}
- [[{note-id-2}]] — {...}

**To resolve:** {imperative — what unblocks system}

**Uncertainty:** {LLM doubt — edge cases, counter-signals}
```

## Publish — the findings become questions

```bash
python3 _system/scripts/lint_scans.py publish
```

A class of defects is **one standing question**: it lists the newest twenty members,
counts the rest, is rewritten in place every night, and leaves the queue by itself
when a run finds none. That is how A.1, A.2, A.5, A.6 (all of it), A.9–A.12, A.14,
B.1–B.3, D.3, D.4, F.1, F.6, F.8 and Scan G reach the owner. What the owner answers
one by one — D.1, E.1, F.2, F.5, F.7 — is an item each, and leaves in the same way when
its reason is gone: answered `clear` or `different` on a second look, a note of the
pair merged, archived or gone, a trail back within its limit. One the owner has
written in stays: it is theirs to end. A class whose check did not finish is left as it
stood: half a look can neither close a question nor shorten it.

Never write into the part between `<!-- standing:begin -->` and
`<!-- standing:end -->`, and never raise by hand what `publish` raises.

Every run that checked something publishes, also one that found nothing and one under
`--people-backfill`: that is how a settled question leaves the queue. After any later
answer or repeated check, publish again — the gate compares what was published with
what the run holds; the same findings twice change nothing. A dry run leaves the queue
as it is.

---

## Step 5 — Lint Context Store — Daily Generation (gap-aware catch-up)

Generate all missing daily summaries between `latest_daily_file.date + 1` and yesterday (inclusive).

### Bootstrap mode

If `_system/state/lint-context/daily/` empty → generate last 30 days only (not all-time; cost без value for ancient days). Older days remain un-generated; monthly catch-up uses whatever dailies available.

### Per-day generation

For each target date:
1. Skip if `_system/state/lint-context/daily/{date}.md` already exists.
2. Collect source data:
   - `BATCH_LOG.md` entries dated this day
   - `PROCESSED.md` entries with `created:=this day`
   - `log_maintenance.md` entries dated this day
   - `log_process.md` entries dated this day
   - OPEN_THREADS.md, TASKS.md state diffs (если snapshot possible vs previous day)
3. **Quiet day detection:** if all source data empty → quiet day template with thread-state snapshot + weekday context + pattern from last 7 days.

### Daily format

```markdown
---
id: lint-daily-{YYYY-MM-DD}
layer: system
generated_by: minder:mem:lint
generated: {ISO UTC timestamp}
covers: {YYYY-MM-DD}
quiet_day: {true|false}
---

# Daily Summary — {date}

## Activity
- Batches processed: {N} ({ids}) | Records: {N} | Notes: {N} | Tasks added: {N} / done: {M}
- Threads: opened {N}, closed {M}, merged {K}
- People: {N} mention events across {M} persons
- Hubs touched: {ids with bullet/content counts}

## Hotspots
- Most-mentioned people (top 3): {ids + counts}
- Most-active threads: {ids}
- Hub of the day (if notable): {id + activity}

## Auto-Fixes (lint previous run)
- {brief summary if lint ran this day — per-tier count}
- (none) — on quiet day or if lint didn't run

## CLARIFICATIONS
- Raised: {count + reason codes breakdown}
- Resolved: {count}

## Notable (LLM-synthesized, 2-4 sentences)
{prose observations — what mattered, why, what drifted; quiet day — contextual commentary from recent patterns + weekday}
```

### Retention purge

After all daily writes, scan `_system/state/lint-context/daily/`, delete files с `{date}.md` date < today − 30 days.

Delete with a plain filesystem removal (`rm`, `Path.unlink`) — never `git rm`. Staging belongs to the caller: a scheduler tick stages through `scripts/scheduler/stage.sh`, which reads the working tree, and the owner through `/minder:mem:save`. A deletion already pushed into the index bypasses that step.

---

## Step 6 — Lint Context Store — Monthly Generation (gap-aware catch-up)

Check for missing monthlies:
1. Read `_system/state/lint-context/monthly/` — find latest sealed month.
2. For each month between `latest_monthly + 1` and `current_month - 1` (inclusive) — generate missing monthly.
3. **A month's file is not yet its summary.** On the first day of a month F.4 may have created the file with nothing but `## Constitution`. A month is summarised when its file has the `# Monthly Summary` heading. Where the file exists without it, add the frontmatter and the summary above and keep the `## Constitution` block, unchanged, at the end.

### Per-month generation

1. Load daily files from target month (whatever present — gap tolerance).
2. Load live-state snapshots (OPEN_THREADS, PEOPLE, CLARIFICATIONS Resolved archive, content pipeline):
   - For immediately previous month: use current state as snapshot (fresh).
   - For deeper backfill: snapshot `_system/` current state, mark в frontmatter `snapshot_at: {current-date}` (honest limitation).
3. LLM prompt generates summary per template below.
4. **SOUL advice trigger:** if generating monthly AND this month is immediately previous (not deep backfill) → raise `soul-update-advice` CLARIFICATION. Deeper backfill skips SOUL advice (stale recommendations = noise).
5. Write `_system/state/lint-context/monthly/{YYYY-MM}.md`, keeping a `## Constitution` block that is already there.

### Monthly format («нормальный документ» per Owner)

```markdown
---
id: lint-monthly-{YYYY-MM}
layer: system
generated_by: minder:mem:lint
generated: {ISO UTC timestamp}
covers: {YYYY-MM-01}..{YYYY-MM-LAST}
daily_coverage: {N}/{days_in_month}
snapshot_at: {generated_date | "fresh" if immediately previous month}
---

# Monthly Summary — {Month Name YYYY}

## TL;DR

{IF `daily_coverage / days_in_month < 0.5` → prepend one-line banner:
 `> ⚠ Reconstructed retroactively on {snapshot_at} from {N} dailies + git history + static file scan. Confidence: medium. Treat as imperfect recall.`
ELSE omit banner.}

- {3-5 bullets — executive summary}

## Structured activity roll-up
- Batches: {N} | Records: {N} | Notes: {N} | Tasks added: {N} / closed: {M} / stale: {K}
- Threads: opened {N}, closed {M}, carried-over {K} → current {total}
- People: new people {N}
- Hubs: active {N}, new {M}, top-growing {id}

## Narrative highlights
{1-2 paragraphs — LLM prose. «What mattered this month» with substantive detail for recall}

## Patterns & trends
{1-2 paragraphs — LLM observations: recurring themes, focus drift vs SOUL, emerging topics, counter-patterns}

## Decisions made this month
- {extracted from decision-type notes + resolved threads}

## People focus
- **Top 10 mentioned:** {ids + counts}
- **New people:** {ids}
- **Relationship-density shifts:** {notable jumps}

## Content pipeline
- High-potential notes accumulated: {N}
- Content types breakdown: expert {N} / reflection {M} / story {K} / insight / observation

## Carrying into {next month}
- **Unresolved threads:** {count + top 3 titles}
- **Pending CLARIFICATIONS:** {count per reason code}
- **Forward-looking from SOUL Focus:** {carry-over priorities}

## Analysis
{1 paragraph — LLM honest reflection. «This month felt X». Soft artifact — owner may edit manually}
```

### soul-update-advice CLARIFICATION (when applicable)

LLM prompt inputs:
- Current SOUL.md content
- 30 daily summaries from generated month
- Resolved threads during month
- Decisions extracted
- People dynamics (new people)

LLM rubric:
1. Which Focus items received meaningful activity?
2. Which Focus items received 0 activity?
3. Which themes were present in activity but absent from Focus?
4. Has priority shifted observably?
5. Have Values shown strain / reinforcement?
6. Any new emerging patterns warranting Focus addition?

Output CLARIFICATION:

```markdown
### {YYYY-MM-01} — soul-update-advice (monthly)

**Type:** soul-update-advice
**Subject:** _system/SOUL.md
**Source:** lint-monthly-{YYYY-MM}
**Confidence tier:** surfaced (SOUL never auto-edit)
**Suggested action:** review-soul

**Context:** {3-5 sentence LLM summary — how past month's activity aligns/diverges with SOUL Focus. Highlight: (a) themes present but absent from Focus, (b) Focus items receiving 0 activity, (c) emerging patterns}

**Specific recommendations:**

*Focus Work:*
- {Add: theme X — evidence}
- {Revise: Focus item Y — reason}
- {Remove: Focus item Z — 0 activity}

*Focus Personal:*
- {same structure}

*Values reassessment (only if strong signal):*
- {if applicable}

*Working Style (only if strong signal):*
- {if applicable}

**To resolve:** Read recommendations → manually edit `_system/SOUL.md` если aligned → mark resolved with `Resolution-action: review-soul` + payload summarizing edits. `Resolution-action: dismiss` if no change warranted.

**Uncertainty:** {any recommendation feeling uncertain}
```

---

## Step 7 — Write log_lint.md Entry

```bash
python3 "$(git rev-parse --show-toplevel)/scripts/scheduler/run_steps.py" owe lint end
```

Then append ONE entry к `_system/state/log_lint.md` (aggregate across all scans). The
counts come from `run`, `publish` and your own work; every check that is `failed`,
`degraded` or `not-applicable` is named with its reason.

```markdown
## {ISO UTC timestamp} | lint | by: minder:mem:lint | batch: lint-{YYYYMMDD}-{NNN} | manifest: {YYYYMMDD-HHmmss}

### Scans Executed
- Scan A (consistency): {K auto-fixes, M findings, N questions judged; not done: ids with reasons}
- Scan B (threads): {...}
- Scan C (people): {...}
- Scan D (notes): {...}
- Scan E (focus): {...}
- Scan F (constitution): {...}
- Scan G (archive contract): {...}
- Scan H (manifest schema): {... incl. `degraded: true` when the deep validator was unavailable}

### Auto-Fixes
- Silent tier: {N} applied — {breakdown by operation}
- Noted tier: {N} applied — {breakdown}
- Reviewed tier: {N} applied (cross-linked to CLARIFICATIONS by fix-id) — {breakdown}

#### fix-{run-id}-{seq} | tier:{t} | target:{path}
- **Operation:** {op} {the id `run` printed for a repair of the program; many of one kind may share an entry that lists their paths}
- **Before:** `{1-line state}` (or «see git diff» for multi-line)
- **After:** `{1-line state}`
- **Reasoning:** {LLM 1-2 sentences}
- **Reversible:** yes
- **Rollback hint:** `git diff HEAD~1 {path}` or manual revert

{... per-fix entries ...}

### Suggestions → CLARIFICATIONS
- {total items} raised or refreshed:
  - Surfaced: {N} ({breakdown by reason code})
  - Reviewed (apply + validate): {N} ({breakdown})

### Hidden (verbose audit)
- {N} items hidden (LLM verdict = skip / 2+ counter-evidence). Listed below для audit — NOT surfaced к CLARIFICATIONS.
  - {reason-code}: {subject} — {one-line LLM reasoning}

### Lint Context Store
- Daily: {created {dates} | skipped (exists)}
- Monthly: {created {YYYY-MM}.md | skipped (month not turned)}
- Retention purge: {N daily files deleted}

### Errors / Warnings
- {malformed files encountered с workarounds; empty list if clean run}
```

---

## Step 7.5 — Dispatch /minder:mem:resolve-clarifications --auto-mode

After invariant scans + log entry land, dispatch the smart-resolve
sweep inline. Lint's role re: Action Hints is ZERO plumbing — resolve
handles ingestion, curation, auto-resolve, history-aware reasoning
end-to-end. Lint is the timer; resolve is the engine.

Pre-flight short-circuit (deterministic, cheap):

1. `python3 _system/scripts/lens_hints.py fresh` prints the lens outputs
   nobody has looked at. If `files` is empty AND CLARIFICATIONS.md has no items
   carrying `**Smart_resolve reasoning:**` (i.e. nothing left for
   smart_resolve to retry stale-checks on) → skip resolve dispatch.
   Saves the LLM cost on idle nights.
2. Otherwise → invoke `/minder:mem:resolve-clarifications --auto-mode` inline
   in the same scheduler-agent context.

Failure handling:

- Resolve failure surfaces as a CLARIFICATION (`type:
  resolve-dispatch-failed`, severity weak) but does NOT fail lint —
  invariant scans + log entry already landed. Owner sees the
  CLARIFICATION next interactive resolve session.
- Resolve writes its own session log under
  `_system/state/resolve-sessions/`; lint does not need to mirror it
  in `log_lint.md`. Cross-reference: include a one-line entry in
  log_lint's «### Auto-Fixes» section if resolve ran («auto-resolve:
  applied N, queued M, vetoed K» — taken from resolve's session log
  frontmatter).

Lock interaction:

- Lint holds its lock throughout. Resolve, when invoked with
  `--auto-mode`, takes its own under the token of this run
  (`locks.py acquire resolve --under {token}`) for the duration of
  Step A and releases it on exit. Both locks coexist
  for the ~30-90 s of the sweep.
- If resolve cannot acquire `.resolve.lock` (an owner-driven
  interactive session somehow started meanwhile) → resolve exits silently without doing work. Lint surfaces
  this as a CLARIFICATION, continues normally.

**Quality trade-off (acknowledged).** The dispatched resolve
A.2/A.3 LLM judgements run in the same scheduler-agent context that
lint just used for invariant scans + log writing. Some accumulated
reasoning bleeds across — lint's «pattern-match invariant violations»
chain stays visible to resolve's «would the experienced owner
approve this NOW» judgement. The bleed is real but small (different
reasoning shapes, ortogonal input concerns). Operational simplicity
of one tick wins over a stricter context isolation. The most
quality-sensitive split — agent-lens vs resolve — IS preserved (lens
runs are a separate scheduler tick, so resolve never judges its own
agent's lens body output).

---

## The gate — what is missing

```bash
python3 "$(git rev-parse --show-toplevel)/scripts/scheduler/run_steps.py" verify lint
```

It compares this run's ledger with the list of what the run owed and with what is on
disk. Exit 0: complete. Exit 1: one line per missing step with the reason and what to
do — **do it**, then call `verify lint` once more. A check of Step 3 is done with
`run --fix --only <id>`, its questions answered, then `publish` again. A second
call that still finds something records the run as incomplete, raises `routine-step-skipped` and lets it go on: do not loop, do not
argue with it, and name what is missing in the report. Exit 2: the verification
itself broke; note it in `### Errors / Warnings` and go on.

There is no command that marks a step as done, and no reason to look for one.

---

## Step 7.6 — Emit the batch manifest

Every engine skill that changes persistent state emits a manifest
(ENGINE_DOCTRINE §3.8). Lint's is the record that a nightly tick ran and what
it did — the audit trail a downstream consumer reads without parsing prose.

`batch_id` is `{YYYYMMDD-HHmmss}` of this run's lock acquisition. The manifest
schema requires that shape (`^YYYYMMDD-HHMMSS(-N)?$`), which is NOT the
`lint-{YYYYMMDD}-{NNN}` run-id the `log_lint.md` header carries — so the Step 7
entry names the manifest's `batch_id` alongside its own run-id, and the two
artefacts stay cross-referable rather than merely adjacent. Lint mints its own
id (unlike `/minder:mem:maintain`, which carries across the process batch's) because a
lint run integrates nothing: it is its own event.

**`stats` shape** — the only required section for `minder:mem:lint`:

```json
{
  "scans_executed": ["A.1", "A.2", "..."],
  "scans_deferred": ["D.1", "..."],
  "scans_deferred_reasons": {"D.1": "failed: 3 question(s) wait for a judgement"},
  "events_total": N,
  "autofixes_applied": N,
  "autofixes_by_fix_id": {"{fix-id-prefix}": N},
  "files_modified": N,
  "clarifications_raised": N,
  "clarifications_pending_in_queue": N,
  "idempotency_verified": true
}
```

The three `scans_*` keys are copied from
`python3 _system/scripts/lint_scans.py manifest-stats`, which reads them from this
run's ledger. Never write them from memory. `idempotency_verified` is `true`
only when `run --fix --only` with the checks that had repaired something was seen to
repair nothing more, else `false`.

**Emission via the helper:**

```bash
python3 _system/scripts/emit_batch_manifest.py \
    --input <path-to-temp-json> \
    --output _system/state/batches/{batch_id}-lint.json
```

Exit codes per the helper's docstring; treat exit 3 as `/minder:mem:process` does —
a `process-compatibility` CLARIFICATION only when the root cause cannot be
auto-corrected in the assembly.

**Failure semantics:** the manifest is downstream routing, never the
authoritative artefact — `log_lint.md`, the applied autofixes and the raised
CLARIFICATIONs are. A failed write is surfaced as one CLARIFICATION and the
run goes on to the release of the lock; it is never a reason to abort a lint run or to
roll back a fix already applied. **No BATCH_LOG.md row** — that index belongs
to `/minder:mem:process` alone, and a lint run is not a batch to integrate. This is
also why Scan A.12 must not read lint manifests when computing its unprocessed
set: only process batches are integrable.

Scan H validates manifests written **before** the current run's baseline
window, so a manifest this step writes is checked by the NEXT tick rather than
by the run that produced it. That ordering is deliberate — a producer
validating its own output in the same breath tests nothing.

Last, prove that it is there:

```bash
python3 "$(git rev-parse --show-toplevel)/scripts/scheduler/run_steps.py" verify lint --phase manifest
```

---

## Step 8 — Release Lock

Release the lock (Open the run). Guaranteed finally path.

---

## Step 9 — Report

Write to stdout:

```
## Minder Memory Lint Report — {YYYY-MM-DD}

### Scans Run
- A (consistency): {counts}
- B (threads): {counts}
- C (people): {counts}
- D (notes): {counts}
- E (focus): {counts}
- F (constitution): {counts}
- G (archive contract): {counts}
- H (manifest schema): {counts}

### Auto-Fixes Applied: {total}
- Silent: {N} — {operations summary}
- Noted: {N} — {operations summary}
- Reviewed: {N} — {operations summary, cross-linked to CLARIFICATIONS}

### CLARIFICATIONS Raised: {total}
- Surfaced: {N} — {reason codes + subjects summary}
- Reviewed (apply + validate): {N} — {reason codes + subjects summary}

### State Changes
- Files modified: {N}
- Files created: {N} (profiles + daily + monthly)
- Files archived: {N} (dedup secondaries, to `4_archive/`)
- Files deleted: {N} (daily retention purge)

### Lint Context Store
- Daily: {created {dates}}
- Monthly: {created {YYYY-MM}.md | skipped}

### Completion Gate
- [x] `run_steps.py verify lint` and `verify lint --phase manifest` — complete, or: incomplete, missing {ids with reasons}
- [x] Lock released
- [x] No writes to forbidden territories (HARD RULES invariant)
- [x] **People consistency** — C.1 after Scan C → every class is autofixed (`decision-not-applied`, `mentions-stale`) or carried by an item (`person-consistency`, `people-backfill-pending`)
- [x] **Identity autofix residue** — after A.8 repairs `lint_scans.py run --only A.8` → no repaired identifier on a surface that was written
- [x] **Dedup backlink invariant** — for each archived secondary, grep `[[{secondary-id}]]` in non-audit files → 0 results
- [x] **Suppression via Resolved Items** — no surfaced CLARIFICATION raised для subject matching resolved suppression entry within active window

### Next Actions for Owner
Run `/minder:mem:resolve-clarifications` to review the queue interactively. {N} items accumulated:
- {reason-code-1}: {N items}
- {reason-code-2}: {N items}

The skill clusters items by theme, reminds context + verbatim quotes inline, and applies confirmed resolutions in-place.
```

---

## Question types and fix-ids

What each type of question means, and what ends it: `_system/docs/clarifications.md → Types`,
the rows raised by lint. A fix-id is no question: it names a repair in `log_lint.md`.

**Concept and audience autofix (A.7) — autonomous, fix-codes only.**
The concept layer is 100% autonomous:
the engine resolves every concept/audience format issue with
deterministic heuristics in `_common.py`. Owner sees no queue,
takes no action.

- `concept-format-autofix` — concept-name rewritten in place by
  `normalize_concept_name()` (case / kebab→snake / diacritic-fold /
  length truncate). Type prefixes are NOT stripped — names are kept
  verbatim (see CONCEPT_NAMING.md).
- `concept-drop-autofix` — concept-name entry dropped silently
  (non-ASCII residue, bare type-enum word, or otherwise
  unnormalisable). The `concepts:` list shrinks; other entries kept.
- `concept-alias-rewrite-autofix` — concept-name entry rewritten from a
  retired alias to its canonical name, per the `Aliases` column of
  `_system/registries/CONCEPTS.md`.
- `domain-normalise-autofix` — `domains:` entry rewritten (slash-compound
  expanded to its whitelisted parts)
- `domain-drop-autofix` — `domains:` entry dropped (not in canonical 13 ∪
  active DOMAINS.md extensions, unnormalisable, or wrong type). Fail-closed:
  the engine never coins a domain.
- `audience-tag-normalise-autofix` — audience-tag rewritten to
  normalised form when normalised version is in canonical 5 or
  AUDIENCES.md Extensions
- `audience-tag-drop-autofix` — audience-tag entry dropped (not in
  whitelist, can't be normalised to whitelisted form). Fail-closed:
  engine never coins an extension.
- `privacy-trio-backfill-autofix` — missing `origin` / `audience_tags`
  / `is_sensitive` field inserted with conservative defaults
  (`personal` / `[]` / `false`)
- `is-sensitive-coerce-autofix` — non-bool `is_sensitive` value
  coerced to bool (`"true"`/`"True"` → `true`, anything else → `false`)
- `origin-coerce-autofix` — out-of-enum `origin` value coerced to
  `personal`
- `portable-name-autofix` — non-portable `_sources/inbox/` entry renamed
  via `normalize_portable_name()` (A.10 — reference-safe by construction:
  unprocessed inbox items have no inbound references)
- `split-name-autofix` — the two halves of an inbox name split by a `/` rejoined (A.10a)
- `frontmatter-fence-repair-autofix` — the closing fence of a frontmatter moved above the body (A.2)

**Content markup autofix (A.11) — autonomous, fix-codes only** (via
`lint_content_markup.py`; targeted line-edits, not whole-frontmatter re-dumps):
- `content-type-canon-autofix` — drifted `content_type` synonym rewritten to its
  canonical type (technical/technical-decision/practice → expert; personal →
  reflection) with an Evidence-Trail note. Judgment / unknown drift is NOT
  autofixed — it routes to CLARIFICATIONs (`content-type-canon-surfaced`, `content-type-unknown`).
- `content-angle-format` — bare-string `content_angle` normalized to a 1-element
  YAML list (uniform shape), scalar preserved verbatim, note's list indent matched.

(Manifest concept and audience fields are conformant by upstream
construction in `/minder:mem:process` §4.7 and `/minder:mem:maintain` Step 4 hub
linkage — no separate manifest fix-ids needed.)

A file that cannot be read never stops a run: a note without a readable frontmatter is
`frontmatter-unfixable-schema`, and everything else goes into `### Errors / Warnings`
of the log entry.

Parsable fields are a stable contract (`_system/docs/clarifications.md → CLARIFICATIONS format`). A new type gets its row there first.

---

## Example Usage

```
/minder:mem:lint                        # full nightly run
/minder:mem:lint --dry-run              # hybrid preview (diffs for auto-fixes, prose for CLARIFICATIONS)
/minder:mem:lint --dry-run --verbose    # full diff including Lint Context Store generation
/minder:mem:lint --scope fast           # skip expensive scans (dedup + Evidence Trail backfill)
/minder:mem:lint --verbose              # reasoning traces в stdout
/minder:mem:lint --force                # bypass «ran recently» warning
/minder:mem:lint --weekly               # open the weekly and monthly checks on any day
```

---

## Invariants

Check during adversarial audit:

1. **HARD RULES (never auto-apply):** thread closure, SOUL.md, record/note body beyond the exceptions of the HARD RULES override, PEOPLE.md Mentions/Last other than `recount`, TASKS.md/CALENDAR.md/BATCH_LOG.md/batches/ writes
2. **Confidence tier routing:** silent requires strong+high, noted requires strong+confident (or strong+high with concern), without rule-floor max tier `surfaced`
3. **CLARIFICATIONS:** all items MUST have `**Context:**` field; one open item per type and subject; parsable fields stable (canonical Resolution-action vocabulary); Resolved items structured format с `Applied` field
4. **Idempotency:** second run on unchanged state → no repair and no change of the queue; only a new daily summary если new UTC day, the log entry and the manifest
5. **Best-effort:** single malformed file never aborts run; missing Lint Context Store first run handled gracefully
6. **Dedup safety:** no unique content lost (LLM confirmation required); frontmatter lists union (no deletion); Evidence Trail entry prepended; post-merge backlink redirect invariant
7. **Rollback via git:** every lint run produces diff-able changes; fix-id → git diff hunk
8. **Lint Context Store:** daily для every past day (quiet с template); monthly sealed first run new UTC month; retention purge > 30 days only; monthly never deleted
9. **Parsable Resolved:** ALL resolved items structured format
10. **Empty-run safe:** always ≥ 1 daily summary + 1 log_lint.md entry; zero auto-fixes + zero CLARIFICATIONS = valid healthy run
11. **Cross-skill exclusion symmetric:** the base is held by another run → abort
12. **Log file ownership:** log_lint.md written ONLY by /minder:mem:lint; others read-only
13. **Profile template unified:** all profiles match canonical schema; `## Мои наблюдения` structurally required, never auto-generated content
14. **CLARIFICATIONS single format:** `## Open Items` + `## Resolved Items` only
15. **SOUL advice cadence:** only immediately previous month raised; deep backfill skips; SOUL never auto-edited
16. **Suppression via Resolved Items:** no surfaced CLARIFICATION raised для subject matching resolved suppression entry within active window
17. **People consistency:** after Scan C, every `people_core.py check` class is autofixed or carried by an item; people state is written only by `people_core.py`
18. **Dedup backlink integrity:** post-merge grep `[[{secondary-id}]]` in non-audit files → 0 results
19. **Identity autofix residue:** per autofixed identifier, re-audit → 0 live findings on the written surfaces
20. **Proof, not claims:** what ran is what left a result in this run's ledger; `scans_executed` is copied from it and never written from memory; what an earlier run covered proves nothing

---

## Contract dependencies

Lint consumes artifacts produced by other skills:
- `_system/docs/batch-format.md` — batch output contract
- `/minder:mem:process` people occurrences (`_system/state/people-candidates.jsonl`), candidate markers and `people_pending:`
- `/minder:mem:maintain` threads + hub linkage

Forward-compatible: Resolved structured format + canonical `Resolution-action` vocabulary + confidence tier enum — all append-only evolution. New reason codes append-only. Downstream `/minder:mem:resolve-clarifications` consumer reads structured Resolved Items directly.
