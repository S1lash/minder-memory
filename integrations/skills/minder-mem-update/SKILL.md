---
name: minder:mem:update
description: >
  Pull engine updates from `upstream` (the public skeleton repo) into
  the owner's clone, with a preview and the owner's word on every file
  they changed themselves. Fetches the release, compares every engine
  file (`scripts/lib/landing.py`, the same decisions as
  `scripts/sync_engine.sh`), lists pending migrations, lands the files,
  runs the migrations, refreshes the wiring in the owner's home, checks
  the result and proposes one commit of exactly the files that changed.
  Never touches `template:` or data paths. Default UX for non-technical
  owners; the shell script remains for CI / power users. Closes with a
  short, personalized benefit-first digest — what the update actually
  delivers for THIS owner, aligned to how they read, honest about
  marginal / technical changes, with detail on request.
disable-model-invocation: false
---

# /minder:mem:update — Pull engine updates from upstream

> **Clone.** This skill works in one clone: a folder that holds `.engine-manifest.yml`, with the base
> inside it. Take the clone of the base your caller or `MINDER_MEMORY_BASE` names; otherwise the
> repository you are in, when its root holds that file; otherwise the parent of the folder in the
> `**Minder Memory base:**` line of your instructions. With none of these, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. When the session stands
> outside that clone, begin every command with `cd "<clone>" || exit 1`; each path below then means that
> clone, not the folder you are in.

Engine = code, prompts, scripts, spec docs. The user's clone owns engine
paths in their `main`, but they flow upstream → user via this skill.
Data (records, knowledge, registries, constitution principles) is never
touched.

`scripts/sync_engine.sh` takes the same steps without prompts — use that
in CI or when scripting. This skill is the interactive default. What happens
to each file is decided by `scripts/lib/landing.py` for both: never re-decide
it here with git commands of your own.

## Arguments

`$ARGUMENTS`:
- `--remote <name>` — default `upstream`
- `--branch <name>` — default `main`
- `--dry-run` — show plan, apply nothing
- `--yes` — skip the confirmations; a file the owner changed is kept. What
  stops an update still stops it. Typed by the owner for this update, it is also their
  yes to connect Codex, unless they have said no before (Step 6.6)
- `--no-migrations` — apply file overwrites only, skip running scripts
  under `scripts/migrations/`

## Preconditions

1. Repo root has `.engine-manifest.yml` and `integrations/VERSION`.
2. No run holds the base: `python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py check --for update`.
   Exit 1 → stop with the holder it names. `sync_engine.sh` asks again itself before
   it writes. A leftover of a crashed run: ask, and after a yes
   `locks.py clear <skill>`. A clone without that program goes on.
3. Uncommitted changes to **engine** files stop the update (Step 1 names them);
   notes may stay open. A clone below `1.0.0` is the exception: read
   `docs/upgrade-1.0.0.md` → «Before the update» of the release first
   (`git show <commit>:docs/upgrade-1.0.0.md`, after Step 1).
4. `upstream` remote configured. If missing — offer to add it
   interactively:
   ```
   No `upstream` remote. Add it now? Default URL:
     https://github.com/<your-org>/minder-memory.git
   [y] add this URL   [u] enter custom URL   [n] abort
   ```

## Pipeline

Run every command from the repository root. `<commit>` below is always the one
commit Step 1 pinned: never write the branch name in its place, because the
branch can move while the owner is reading. Shell variables do not outlive one
command, so set `plan` and `list` as in Step 1 again wherever they are used.

### Step 1 — Fetch, pin, compare

```bash
plan="$(git rev-parse --git-dir)/minder-update.plan"
list="$(git rev-parse --git-dir)/minder-update.list"
bash scripts/lib/interpreter.sh scripts/lib/landing.py plan --remote <remote> --branch <branch> > "$plan"
bash scripts/lib/interpreter.sh scripts/lib/landing.py pick --plan "$plan" --to "$list"
```

`plan` writes nothing into the tree. Its first two lines are the pinned
`commit` and the `version` here and there; then one line per engine file.
`pick` turns them into the list of files that land and says what stands in
the way. With `--dry-run` pass the flag to `plan` too, show what `pick`
printed, preview Step 9 and stop: nothing was written, not even a ref.

| `pick` | Meaning | What you do |
|---|---|---|
| exit 0 | nothing stands in the way | go on, whatever the two versions are |
| exit 3, `collision` | the owner keeps a file of their own where the release brings one | stop. Offer to rename theirs, and commit that; then start again |
| exit 3, `open` | an engine file has uncommitted changes | stop. Commit those files alone (their notes must not go into that commit) or put them back, on the owner's word; then start again |
| (`plan` itself fails, exit 1) | nothing could be compared: no network, no such branch, or a release with no engine in it. Nothing was written | show its message, which names the cause, and stop. Only when it says that no engine path was found, or the program does not start, go to «A broken updater» below |

**Equal versions are no reason to leave.** An earlier update may have been
interrupted, or run by an older text that did not know a folder the release
ships. Every step below does nothing when there is nothing to do; run them
all, and say «engine already current» only when all of them had nothing to do.

A local version **ahead** of upstream does not happen in a user's clone: warn,
and go on only on the owner's explicit word.

**The version floor.** A local version below `0.69.0` cannot go to the current
release in one step: the migration chain starts at `031` and assumes a shape
that clone never reached. Run the first step as a command, commit it, then start
this skill again from Step 1:

```bash
bash scripts/sync_engine.sh --self-heal --branch release/0.69.0 --remote <remote>
```

With `--dry-run` name that first step and stop: it writes.

`scripts/lib/version_floor.py` is the one home of the floor version and the
branch name; the bash script refuses the same jump.

**A broken updater.** Where `scripts/lib/landing.py` or `interpreter.sh` is
missing or fails to start, nothing can be compared, and the repair is a whole
update. What the owner asked for decides:

- `--dry-run`: stop. Say that no preview is possible, why, and that the repair
  below would update the clone. Nothing was written, and you run nothing more.
- `--no-migrations`: the repair runs the migrations too. Say so and go on only
  on the owner's word; with `--yes` stop.
- otherwise repair and update in one go, with the remote and branch of this run,
  `bash scripts/sync_engine.sh --self-heal --remote <remote> --branch <branch>`,
  then continue at Step 7. It asks nothing and keeps every file the owner changed.

### Step 2 — The update machinery first

`scripts/` lands before anything else of it runs, so a clone with a broken copy
of the machinery receives its repair, and the migrations and helpers used below
are the release's own.

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py begin --commit <commit>
bash scripts/lib/interpreter.sh scripts/lib/landing.py pick --plan "$plan" --to "$list" --under scripts/
bash scripts/lib/interpreter.sh scripts/lib/landing.py land --commit <commit> --paths-file "$list"
```

From `begin` until the commit of Step 8 the clone keeps a record of what the
update writes: `land` adds its files, and `landing.py step -- <command>` those of
the command it runs, whose output and exit code stay its own. A note the owner saves
meanwhile is not taken in. Run every step below
that is written that way through it, or its files miss the commit. Exit 70 means
that the record failed, not the step: show the reason and stop; a rerun goes on.
Pass on what `begin` says: files of an interrupted update that join this commit,
and scripts of the owner's that an older updater removed and `begin` gave back.

A file under `scripts/` the owner changed and committed is kept (`=` in the
output): name it now with the owner's commits on it, and settle it in Step 4 with the
others. If `land` fails, say so and stop: an updater that cannot update itself
must not go on to everything else. Running the skill again finishes the landing.

### Step 3 — Migration inventory

Ask the runner what is pending rather than reading a marker file directly:

```bash
bash scripts/lib/interpreter.sh scripts/run_migrations.py --inventory
```

It returns `{"pending": N, "ran": [{"name", "kind", "outcome"}, ...]}`. The
ledger (`.engine-migrations.jsonl`, with the legacy flat
`.engine-migrations-applied` folded in) is its business, not this skill's — one
owner of "what has run here". Each entry carries the migration's declared
`kind`, which is what Step 6 acts on. The header comment of each pending script
(its first 30 lines) holds the human-readable summary.

Render:
```
Engine update: 0.1.0 → 0.3.0

Pending migrations:
  • 0001-example-structural.sh   (kind: structural)
      One-line summary from the migration's header comment.

  • 0002-example-heal.sh         (kind: heal)
      One-line summary from the migration's header comment.

[y] proceed with full update   [m] migrations only   [f] file copy only
[d] show full migration scripts   [n] abort
```

What each answer runs:

- `[y]` — every step below.
- `[m]` — skips Steps 4 to 5.2 and 6.5: no other file lands, and the version stays.
- `[f]` — skips Step 6, as `--no-migrations` does; they stay pending for the next update.
- `[n]` — skips everything below. It leaves `scripts/` landed and uncommitted; say
  so, and that running the update again goes on from there.

### Step 4 — Files the owner changed

The release's own `landing.py` stands in the clone now; let it judge the rest:

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py plan --remote <remote> --commit <commit> > "$plan"
bash scripts/lib/interpreter.sh scripts/lib/landing.py pick --plan "$plan" --to "$list"
```

An exit of 3 stops the update here as in Step 1. The files the owner changed
are the `=` lines of `pick`: `owner-changed`, and `unknown` where a
shallow history cannot tell (offer `git fetch --unshallow <remote>` and a fresh
Step 1 first). Everything else lands without a question. A file of which `pick`
says that the release brings nothing new to it stays, without asking. Where it
says that a file is no longer the text that runs, tell the owner both paths and
offer to carry their change over to the new one.
For each of the others render:
```
DIVERGENCE: integrations/skills/minder-mem-process/SKILL.md
  Local commits:    2 (last: «tweak process step 4 wording»)
  Diff stat (upstream vs local):  +47 -12

  [o] overwrite with upstream  (your version stays in git history)
  [k] keep local                (skip this file in update)
  [m] merge by hand             (keep it now, merge after the update)
  [d] show full diff
```

A lens can have been turned on or off by hand in two places: `status:` of its `prompt.md`, and
its row in `_system/registries/AGENT_LENSES.md`, moved to another table or given another status.
Does the owner's version of either file differ there, name each such lens and ask whether that
choice, on as well as off, shall stay. After a yes, and after the update,
`/minder:mem:agent-lens --switch {id} {active, paused or draft}` keeps it through every
update, also with `[o]`; an `archived` row becomes `paused`. Nobody has to edit the prompt or the
table for it again.

The commits come from
`git log --oneline --diff-filter=M <commit>..HEAD -- <path>` — the filter leaves
out the first commit of a clone made from a template, which only added the file;
an earlier update's commit in the list is not an edit of the owner's either. The
diff comes from `git diff HEAD <commit> -- <path>`. Files `pick` names on one
line are one question with one answer: a skill with its copies in
`.claude/skills/` and `.agents/skills/`. With `--yes` every such
file is kept — the safe default never silently loses work. For `[m]`, once the
update is committed, put the release's text beside the owner's outside the
repository (`git show <commit>:<path>`), merge with the owner, and commit that
file alone.

**The entry file.** Where the kept file is `AGENTS.md`, `pick` shows the lines
that differ, each under its heading (`+` the owner's, `-` the engine's), also
when the release brings nothing new to it. Do not ask «overwrite or keep» about
it. Say which of the `+` lines are the owner's own instructions and which are an
edit of the engine's text, and offer:

- their instructions go, word for word, into `AGENTS.local.md`, which every
  session here reads and no update replaces;
- the release's `AGENTS.md` lands (`--take AGENTS.md` in Step 5).

On a yes do both, and save `AGENTS.local.md` with `/minder:mem:save` after the
update's commit: it is the owner's file and never part of that commit. On a no,
and with `--yes`, the file stays and nothing is written; name the lines in the
digest.

### Step 5 — Land the files

One `--take <path>` for each file the owner answered `[o]`:

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py pick --plan "$plan" --to "$list" --take <path>
bash scripts/lib/interpreter.sh scripts/lib/landing.py land --commit <commit> --paths-file "$list"
```

`land` checks out exactly the files of the list, and removes from `scripts/`,
`.claude/skills/` and `.agents/skills/` only files the engine shipped there and
no longer does. A skill, script or note of the owner's beside them stays. Run it
once more after a failure: it goes on where it stopped.

### Step 5.1 — Apply retirements

```bash
ENGINE_SYNC_REMOTE=<remote> ENGINE_SYNC_BRANCH=<branch> \
  bash scripts/lib/interpreter.sh scripts/lib/landing.py step -- \
  bash scripts/lib/interpreter.sh scripts/retire_paths.py
```

Step 5 can only copy what the release HAS. A path upstream no longer has is
never walked, so without this every file the engine ever removed stays on the
clone — dead modules beside live ones, dead tests still collected, a log nothing
writes that still reads as one that stopped.

The helper removes only what `.engine-manifest.yml` lists under `retired:`, and
it can refuse for two different reasons that want opposite things from you. The
exit code says which:

| Exit | What happened | What you do |
|---|---|---|
| `2` | a retired path falls inside owner space — the ENGINE's manifest is wrong, not the clone | nothing was deleted; report it and stop rather than proceeding with a half-applied update |
| `3` | this clone is below the version floor | NOT a bug. The refusal printed the two-step path; walk the owner through it. Say nothing about the manifest — theirs is fine, and sending them to look at it wastes their evening |

Report what it removed in the closing digest — a file disappearing from an
owner's clone is something they should read about, not discover. Report what it
KEPT too, and why — each `retire: kept …` line says which of these it is, and
names the history it consulted:

- a retired directory holds files the engine never shipped, or shipped with another
  text — left in place, those files named; or a file at a retired path whose text the
  engine never shipped: the owner's own file, or their edit of the engine's. That is the guard working, and it is the only notice the owner gets
  that something of theirs sits where the engine has abandoned a path;
- **cannot tell** — the clone's upstream history is shallow and does not show the
  path. Nothing was deleted; give the owner the `git fetch --unshallow <remote>`
  command the line names, and run the update again after it;
- no engine history is reachable — nothing was deleted; the next update with the
  sync remote fetched answers it;
- an engine document whose content went to a file this clone does not have as the
  release ships it — the document stays until that file is here; the next update
  removes it;
- the entry's old copy, which the owner changed: while it stands, Claude Code reads
  it instead of `AGENTS.md`. Offer the owner what the line says: their own rules go
  word for word into `AGENTS.local.md`, then the file goes with `git rm`, and both are
  saved with `/minder:mem:save` after the update's commit.

**No `kept` line means say nothing.** Not «your files are safe»: this run cannot
vouch for what an earlier release removed.

### Step 5.2 — The vault's help pages

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py step -- \
  bash integrations/obsidian/seed.sh --refresh-help
```

`<vault>/5_meta/help/` holds copies of engine docs; this brings them up to the
docs that just landed. A failure here never fails the update: put it in the
Step 8 recovery list with the command.

### Step 6 — Apply migrations

If `--no-migrations` — skip.

Otherwise, hand the whole chain to the runner and **capture its combined
stdout+stderr**:

```bash
out="$(ENGINE_SYNC_REMOTE=<remote> ENGINE_SYNC_BRANCH=<branch> \
  bash scripts/lib/interpreter.sh scripts/lib/landing.py step -- \
  bash scripts/lib/interpreter.sh scripts/run_migrations.py 2>&1)"; rc=$?
```

The runner applies each pending migration in order and records the outcome in
the ledger. It acts on the migration's declared `kind`:

| Kind | On failure |
|---|---|
| `structural` | abort the chain, record nothing, exit non-zero — the next update resumes at exactly that migration |
| `heal` | record `partial`, print the failure, **keep going**; retried on the next update |

A repair of old data must never be able to block a future engine update.

**A migration that asks you to run a step — do it, never let it scroll past.**
Some work only a skill or a conversation with the owner can finish; a migration
leaves it as a request addressed to you to run a `/minder:mem:...` command after
the update, or the engine's own `scripts/sync_engine.sh`. Collect every such request verbatim into the **Post-update recovery**
list for Step 8, whatever the migration's exit code — a `heal` that keeps asking
until the work is done exits non-zero on purpose, to be retried. After the Step 8
commit, run the requested commands in this same session. What a skill writes is owner
data: it is saved with `/minder:mem:save`, never in the engine commit;
`sync_engine.sh` prints the command that commits what it wrote. A request
that is only shown leaves the work undone.

If the runner exits non-zero, a **structural** migration failed:
- The chain is already stopped and nothing after it ran.
- Print: «migration `<name>` failed. Engine files are already overwritten, so
  this clone is in a partial state. Inspect the output above, fix the cause,
  then re-run `/minder:mem:update` — it resumes at that migration.»
- Exit non-zero.

If the runner exits 0 but reported `partial` outcomes, surface each one in the
**Post-update recovery** list for Step 8, naming the migration and what it could
not finish. The update itself succeeded; the owner should know what is still
outstanding, and that it will be retried automatically. A `partial` whose
message asks you to run a step follows the rule above.

A `partial` is not always a fault to report loudly. A migration that reads a
state the owner has not committed yet — the update's own commit is Step 8, after
this — is `partial` by design on a first run, and its line says so («runs again
on your next update»). Pass those on in the owner's words, without dressing them
up as something that went wrong.

### Step 6.5 — Engine text inside the owner's registries

Some registries hold the engine's explanations beside the owner's rows. The
program brings the engine's part to this release and leaves every row alone:

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py step -- \
  bash scripts/lib/interpreter.sh scripts/lib/spec_sections.py --apply --template-ref <commit>
```

Exit 1 names a file and the sections of it that hold the owner's own wording:
those were left as they are. Offer to move the owner's lines below the table or
into a note, on their word; it never fails the update.

### Step 6.6 — The wiring in the owner's home

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py step -- \
  bash integrations/claude-code/install.sh --if-present
bash integrations/claude-code/install.sh check --if-present
```

**Codex is the owner's to answer.** When the output says that Codex is not connected, nothing was written for
it. Connected, it works by the owner's rules and core principles and sends their text, sensitive principles
included, to OpenAI in every session (`docs/privacy.md → Codex`). Tell the owner exactly that, ask, and **wait
for their answer; never choose for them**. Then run their answer, through `landing.py step --` as above:

- yes: `bash integrations/claude-code/install.sh --with codex`
- no: `bash integrations/claude-code/install.sh --without codex`
- no answer, or nobody there to ask: run neither. That is no fault, the update is complete, and the next one
  asks again. Say in the digest that Codex waits for an answer.
- the owner typed `--yes` for this update: `bash integrations/claude-code/install.sh --if-present --yes`. It connects Codex
  unless they have said no before; an earlier no stands. When Codex is connected by it, the digest says so in
  plain words: that it is, that it sends the text to OpenAI, and the command that leaves it out. A `--yes`
  you added yourself is not theirs.

An answer is remembered. A refusal given to an installer older than 1.9.0 left no trace, so ask even when they
say they refused before the update.

`--if-present` refreshes the wiring only where THIS clone is the one installed
on the machine. Exit 3 says that another clone is wired, or none, or that the
owner unwired it: no fault of the update, so say it in one line and leave it.
Anything else `check` finds goes into Step 7.2 with the action it names; never pass
`--take-over` or `--force-clone` without the owner's explicit word.

### Step 7 — Follow-up detection

Inspect what changed:

| Pattern in changed files | Recommendation |
|---|---|
| Any file under `0_constitution/` engine paths or constitution tooling changed | «Run `/minder:mem:regen-constitution` to refresh views.» |
| `_system/scripts/**` changed | «Run tests: `pytest zettelkasten/_system/scripts/tests/`.» |
| A NEW file added under `integrations/scheduler/**` (git status `A`), unless the clone had a file of that name under `integrations/claude-code/scheduler-prompts/` before: that is the same job at its new place, and saved loaders keep working | «A new scheduled job shipped — set up a new `/schedule` routine for it (see `docs/scheduling.md` for the cron slot + its loader prompt).» |
| ANY file under `integrations/scheduler/**` changed (git status `M`) | Follow `docs/scheduling.md` → «When an update changed a prompt file»: it finds which of the owner's routines hold an old copy, and offers to update them. Do **not** emit a bare «re-paste the prompt» line — the owner cannot act on it without knowing which of their routines it means |

### Step 7.1 — When the update crosses 1.0.0

When `version_before` is below `1.0.0` and `version_after` is at or above it,
`docs/upgrade-1.0.0.md` belongs to this update: walk its lists with the owner,
and take from it what the Step 9 digest must say. Do not call the update
finished while an item is open without the owner having said so.

### Step 7.2 — Post-update self-check

Before the owner is told anything, prove from the filesystem that the update
did what it should have. What an update gets wrong is usually an ABSENCE — a
rule that stopped loading, a skill nothing resolves — and nothing in the tree
announces an absence: every artefact still looks correct. A migration that
succeeded at the wrong thing is recorded `applied` and never runs again, so the
proof has to be gathered now, by the run that made the change.

```bash
bash scripts/lib/interpreter.sh scripts/check_update.py    # --json: the machine-readable report
```

The probes live in that script, not here, for two reasons: a probe described in
a prompt drifts from the one that ran last time, and the literals a rename check
needs cannot live in a file the rename rewrites. It checks the version against
the remote (fetched first; only a clone BEHIND upstream fails), the managed block (and that it imports every global file), the
global-file / command / agent links, that nothing of the engine's remains in
`~/.claude/rules/`, the skill count, leftovers and foreign dangling links
under the harness home, the residue
grep of `docs/upgrade-1.0.0.md` row 7, conflict markers, the dashboard,
`_sources/`, the roles list and credential store, the migration ledger,
older names whose copy differs from the path the engine runs, and
the spec sections of the spec-bearing registries (`AUDIENCES.md`,
`DOMAINS.md`) against the engine's text. Each probe answers `ok` / `fail` /
`warn` / `skip` — `warn` is reported and never a failure: its evidence names
the step that closes it, and that is what you tell the owner. The exit code is
0 when nothing failed, 1 when something did, 2 when the check could not run at
all.

The script's credential probe runs the roles preflight for you. If you run
`roles_run.py validate` yourself it will also report that
`MINDER_MEMORY_ROLES_KEY` is not set — that is about the shell you are standing
in: the key lives in the scheduler's environment. Only findings that name a
**secret** are the update's business.

**Judgement.**

- A `fail` is yours to fix once and re-run the script — that is the whole point
  of checking while the change is still in hand.
- A `fail` that names an **engine** file — anything the manifest ships — is a
  defect of the check, not of the clone. Report it and leave the file alone.
  Editing a shipped file to satisfy a probe makes that path differ from
  upstream forever, and every later update keeps it as the owner's own; you
  would have traded a wrong answer for a file that stops receiving fixes.
- Two exceptions you do not act on: a remote that did not answer (nothing local
  fixes an offline host), and a credential that lives outside the repository.
- Never repoint a remote other than the one the engine syncs from.
- A `skip` is not a pass. Say which question could not be asked, and why, if it
  matters to the owner.
- `git status` must show only what this update produced and what was open before.

**What the owner sees:** one line — «checked everything after the update — all
wired» — plus what you fixed, plus the one thing that needs them, if any. No
probe table, no command output. The evidence is for you; the conclusion is for
them.

### Step 8 — Stage + propose commit

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py changed
```

This names every file the update wrote, the migrations' and the ledger's among
them. A file `left to you` changed while the update ran, and the update cannot
account for its whole text: a note the owner saved meanwhile, or a file with both
hands in it. It stays out of the commit. Name it to the owner; a note goes with
`/minder:mem:save`, an engine file is committed alone, on their word. Commit
exactly the others; never `git add` a folder, and never the owner's open notes:

```bash
bash scripts/lib/interpreter.sh scripts/lib/landing.py commit --message "<message>"
```

Do NOT push — push is `/minder:mem:save`'s job. An empty list means nothing
to commit.

After the commit run `bash integrations/claude-code/install.sh --if-present` once
more: the links of this machine follow a moved source, and a skill new in this
release (`waiting` until then), only once it is committed, so that an update thrown
away leaves none dead.

Render:
```
Engine updated locally.

Files:    <K> overwritten
Skipped:  <D> kept local (divergence)
Migrated: <M> migration(s) applied

Proposed commit:
  engine: update 0.1.0 → 0.3.0

  - <N> engine paths refreshed from upstream/main
  - migrations: 0001-example-structural, 0002-example-heal
  - kept local: integrations/skills/minder-mem-process/SKILL.md

Follow-ups:
  • run /minder:mem:regen-constitution
  • run pytest zettelkasten/_system/scripts/tests/

⚠ Post-update recovery — work a migration left for a skill. I run these after
  the commit; what they write is saved with /minder:mem:save:
  • <verbatim request captured in Step 6 from each migration that asks you to
    run a /minder:mem:... command>
  (Omit this block entirely when no migration asked for one.)

[y] commit now   [m] edit message   [n] leave the files uncommitted
```

After commit, suggest `/minder:mem:save` for push (skill itself never pushes).

### Step 9 — What arrived for you (personalized benefit digest)

The final, human step. Everything above is plumbing; here the owner
should walk away knowing **what this update gives them** and wanting to
try what is new — not reading a changelog. Minder is already adopted —
this step does not sell the product, it sells the *value that just
landed*.

**When it runs:**
- No-op (every step had nothing to do) → skip entirely.
- `--dry-run` → render as a PREVIEW ("here is what you'd get if you
  update"), present-tense-conditional instead of past-tense.
- `--yes` / non-interactive → still print the digest; only the
  interactive "ask more" prompt is skipped.

Where Step 6.6 connected Codex, or Codex still waits for an answer, the digest says it.

**Source — what changed (in this order):**
1. `git show <commit>:docs/CHANGELOG.md` — the user-readable
   release notes. Take every `## <version>` entry in the delta range
   (local VERSION < version ≤ upstream VERSION). This is the primary,
   already-benefit-oriented source. Read it from `<commit>`,
   not the working copy, so it is correct even if CHANGELOG was
   kept-local at Step 4.
2. Migration summaries from Step 3 + recovery nudges from Step 6 —
   technical detail and one-time actions.
3. Changed engine paths from Step 8 — fallback when a version has no
   CHANGELOG entry (infer feature vs internal from the path).

**Who reads it — align + personalize (reuses the lens reader-alignment
contract).** Read whichever of these exist; a missing file is not an
error, skip it silently:
- `_system/docs/communication-baseline.md` — presentation floor.
- `_system/SOUL.md` → "Working Style", "Context for Agents", and
  "Active Goals" / "Current Focus" — how THIS owner reads AND what they
  currently care about (for honest personalization).
- `_system/views/constitution-core.md` — the owner's ai-interaction /
  cognitive principles.

This calibrates PRESENTATION only — it never changes which items you
report or invents value that isn't in the changelog. If a file is
absent or its profile doesn't fit, ignore it and use the floor.

**Stance — sell the benefit, honestly:**
- **New capability / owner-facing feature** → lead with the benefit,
  not the mechanism: "what you can do now" and why it matters. Make it
  vivid enough to want to try, and give the one action that starts it
  (the enable / try command from the CHANGELOG entry). Personalize when
  there is a REAL link to the owner's focus or goals ("you're deep in X
  right now — this is exactly about that") — never force a link that
  isn't there.
- **Technical / internal** (fix, refactor, perf, schema, plumbing) → no
  hype. One plain line on what it means for the owner *if* there is
  owner-relevant meaning ("faster", "more reliable", "no longer loses
  X"); if there is none, fold the rest into a single terse "under the
  hood" line, or omit. Depends on the update.
- **Recovery actions** (steps migrations asked for, Step 6) → frame as "do
  this once to reclaim X" — benefit-first but honest that it's a
  one-time chore.

**Honesty guard — load-bearing (this is `principle-ai-interaction-012`,
not marketing).** Sell REAL value vividly; never manufacture excitement
for a marginal change, never oversell a benefit that isn't there. A
minor update is stated as minor. Personalization is a true link to the
owner's context, never flattery or an echo of what's pleasant to hear.
Inspiration rides on truth — the moment it doesn't, it costs the
owner's trust in every future digest, and the whole digest stops being
read.

**Shape — rails, not a template.** Short by default: a one-line
headline of the release's essence, then a benefit blurb per feature
(most-valuable first), then at most one "under the hood" line for the
technical remainder. Write the digest in the owner's language — match
how their notes and SOUL read; a user's clone writes in theirs (the
illustration below is in English as the engine-doc default). Plain
language, no jargon — a non-technical user must get it. End with an
open door: the owner can ask "tell me more about X" and this step
expands that one item (how it works / how to enable / a concrete
example), pulling from the CHANGELOG entry, the relevant skill doc, and
`docs/privacy.md` when the feature reads owner-data. Do not pre-dump the
detail — default short, depth on request.

The block below is an ILLUSTRATION of the stance, not a required
layout — adapt freely per update:

```
Update 0.42.0 → 0.43.0 — Minder now learns how you think, out of the box.

✨ New for you:
  • The cognitive-model lens is on by default. Your "how I think" hub
    used to stay blank until you switched it on yourself. Now it reads
    your reflections every other week and proposes "you seem to want X"
    — into a buffer you control (it never edits your constitution on
    its own). Want to see it fill in now → `/minder:mem:agent-lens --lens
    cognitive-model`.

🔧 Under the hood: new lenses are active by default (except the
   biometric ones — those need your health data first).

Ask for more detail on any point?
```

## What this skill does NOT do

- **Touch data paths.** Records, knowledge notes, registries,
  constitution principles, SOUL/TASKS/CALENDAR/POSTS, `*.template.md` —
  all left alone. One named exception, and it is not owner content:
  `<vault>/5_meta/help/` holds copies of engine docs and is refreshed in
  Step 5.2. A DERIVED surface is regenerated, never preserved
  (`_system/docs/lifecycle.md → Surface classes`); leaving these
  four alone is what froze them.
- **Auto-resolve divergence.** Three-way merge of prompts is not safe;
  owner decides per file.
- **Push.** Hands off to `/minder:mem:save`.
- **Run regen-constitution or the tests automatically.** Suggests; owner runs
  explicitly.
- **Move a machine to this clone.** Where the home is wired to another clone,
  it stays so until the owner asks for `install.sh --take-over`.
- **Rewrite the migration ledger.** If the owner needs to re-run a migration
  that already succeeded, they remove its line from
  `.engine-migrations.jsonl` themselves — guarded territory. A `heal` that
  ended `partial` needs no ledger edit: it is retried on the next update by
  design.

## Idempotency

A second run right after the first changes nothing and says «already current».
An interrupted run is finished by running the skill again, from any step.

## Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| `open: <path>` | Uncommitted engine edits | Commit those files alone, or put them back, on the owner's word |
| `collision: <path>` | The owner keeps a file at a path the release ships | Rename theirs, commit, start again |
| «remote not configured» | First-time use | Skill offers to add `upstream` interactively |
| Local VERSION ahead of upstream | Owner is the maintainer running this in the wrong repo | Skill warns, requires explicit confirm |

## Relationship to other skills

- `/minder:mem:sync-data` pulls **owner's data** from `origin` (multi-device).
- `/minder:mem:update` pulls **engine** from `upstream` (skeleton).
- `/minder:mem:save` commits + pushes whatever the owner currently has staged.

These three never run automatically from each other. Owner orchestrates.
