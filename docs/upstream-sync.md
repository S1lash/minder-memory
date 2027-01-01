# Updating the engine

The engine and your notes live in one repository and come from two places. Your notes go to
`origin`, your own copy on GitHub. The engine comes from `upstream`, the public repository your copy
was made from. An update brings a new engine and leaves your notes to you.

## The usual way

In a session opened in your base, say that you want to update, or run:

```
/minder:mem:update
```

Your agent does the work and you answer questions. It shows what the release brings, asks about every
engine file you have changed yourself, runs the conversions the release needs, refreshes the links on
this machine, checks the result, and proposes one commit that holds the engine's files and nothing
else. At the end it says what the release gives you. The commit stays on your machine until you run
`/minder:mem:save`.

If the repository has no `upstream` yet, the agent offers to add it.

What to know while it runs:

- **Your open notes may stay open, and you may go on writing.** What you save while the update runs is
  not part of its commit. A file that changed meanwhile and is not the update's work alone is named and
  left to you.
- **An engine file with changes you have not saved stops the update** before anything is written. The
  agent names it and asks whether to save the change or put the file back.
- **An interrupted update is finished by running it again.** Every step does nothing where there is
  nothing left to do.

**On another computer** nothing has to be updated twice: run `/minder:mem:sync-data` there. It brings
the updated copy and offers to refresh the links of that machine.

## Routine sync (script — CI / power users)

**First see that nothing of yours is uncommitted in `scripts/`.** The program that starts an update is
the one in your copy, and an older one writes over that folder without looking. This holds for
`/minder:mem:update` too: ask your agent to look first.

```bash
git status --short --untracked-files=all -- scripts
```

When it lists files, commit them and nothing else, so that git holds your text whatever the update does:
`git add scripts`, then `git commit -m "my scripts" -- scripts`. A copy at 0.69.0 or older also empties
`.claude/skills/`: if you keep skills of your own there, commit that folder the same way.

The same steps in a terminal, without questions:

```bash
bash scripts/sync_engine.sh --self-heal # take the release's scripts/ first, then the rest
bash scripts/sync_engine.sh --dry-run   # show what would change; writes nothing
bash scripts/sync_engine.sh --help      # every option
```

Without `--self-heal` the script that runs is the one in your copy, which may be older than the release
and do less. `--self-heal` writes, so it cannot be joined with `--dry-run`. If `upstream` is missing, add
it with the address of the repository your copy was made from: `git remote add upstream <address>`.

What it does, in order:

1. It fetches the release and compares every engine file with yours. It stops, naming the file, when
   the release brings a file where you keep one of your own, or when an engine file has uncommitted
   changes. Nothing is written until this has passed.
2. It lands `scripts/`, goes on with the release's own copy of itself, and lands the rest. A file you
   changed **and committed** stays, and the output names it with the command that takes the release's
   version. A skill stays or is replaced as a whole.
3. It removes the files the engine no longer has, where they still hold the engine's text. A file you
   edited stays and is named, and so does one in a folder that is a link: what stands there is not in
   your copy.
4. It refreshes the vault's help pages, runs the pending conversions, and brings the engine's
   explanations inside your registries up to date. Your rows stay as they are.
5. It refreshes the links in your home folder, if this copy is the one installed on the machine.
6. It prints two commands: the check, and the commit of exactly the files it wrote. Run both.

Exit code 0 means done and 2 means that it stopped; the message says at what, and whether anything was
written. `already current` appears only when no step had anything to do.

**When it stops at uncommitted changes under `scripts/`**, commit those alone:
`git add scripts && git commit`. A `git add -A` here would put your open notes into a commit about the
engine.

**When it cannot tell your text from the engine's**, your copy of the engine's history is too short. It
keeps the file and says so; `git fetch --unshallow upstream` lets the next run decide.

**When it says that no engine path was found upstream**, the update program itself is damaged.
`bash scripts/sync_engine.sh --self-heal`, with the `--remote` and `--branch` you use, repairs it and
updates in one go, and `/minder:mem:update` runs that for you. No preview is possible until then.

## The version floor

The migration chain starts at `031`; a clone below `0.69.0` cannot jump
straight to the current engine, and the sync refuses rather than applying
migrations that assume a shape the clone never reached. The path is two
steps, and the refusal prints them:

```bash
bash scripts/sync_engine.sh --self-heal --branch release/0.69.0   # to the floor release
git add -A && git commit -m "engine 0.69.0"                       # what /minder:mem:update does for you
bash scripts/sync_engine.sh --self-heal                           # then to the current one
```

Both sync steps carry `--self-heal`, so each one runs the update program of the release it brings.
Without it the last step would run the older program you have just committed, which ends without
the check and without the commit line.

## When an update converts your people

An update converts the people your base collected under the older way of
working. You can see the size of that beforehand — this command reads your base
and writes nothing:

```bash
python3 zettelkasten/_system/scripts/people_backfill.py estimate
```

It prints counts only — people in the registry, candidates, unanswered
questions, and roughly how many questions the conversion will produce. No names
and no quotes, so you can forward the output to whoever maintains your engine
without forwarding your base.

`/minder:mem:update` starts the conversion in the same session, after the engine
files are committed: it runs `/minder:mem:lint --people-backfill`, which asks you
once whether to be asked about everyone the history holds or only about people
mentioned more than once. `scripts/sync_engine.sh` on its own only says the
conversion is due, and you run that command when you have time.

The new order starts with the update, not with the conversion: `/minder:mem:process`
no longer creates people and keeps every unknown name as a candidate. What waits
for the conversion is the history — the people, notes and questions from before.
Until then one item in the clarifications queue says it is pending, and it is
refreshed rather than repeated.

One thing to expect afterwards, so it does not read as a bug. A name with no
surname is never recognised as a particular person: dozens of people share a
first name, and the base will not guess which one a new mention belongs to. So
after you have made a «Misha», the next mention of a bare «Misha» comes back as
a question — carrying your previous answer about that name, so answering it is
one line, not a fresh decision. A mention that carries a surname is recognised
and linked without asking.

## While an engine fix is pending

When your agent meets a defect in the engine, it does not fix it in your
clone: a file changed there stops receiving the engine's fixes. It drafts a contribution
note for you instead, as `upstream-notes/<yyyy-mm-dd>-<slug>.md`:

- **What it holds:** what fails and where, a synthetic reproduction — made-up
  data that shows the defect — the change it proposes, and counts (how many
  files, runs or lines are affected).
- **What it never holds:** anything from your notes — no record content, no
  names, no quotes. It is written to be forwarded as it is.

You read the note and forward it to the maintainer. `upstream-notes/` is
yours: no sync or release touches it, and a scheduled tick neither commits it
nor reports it. Commit it yourself if you want it kept, with
`/minder:mem:save`.

Until a release carries the fix:

- **Pause the affected tick** in the scheduler that runs it, if a scheduled
  run keeps meeting the defect; resume it after the update that brings the
  fix.
- **Put a local instruction in `AGENTS.local.md`** — the workaround your
  agent should use meanwhile. That file is yours and no update touches it;
  remove the instruction once the fix arrives.
- **Leave the engine paths as they are.** A change you want everyone to get
  is made in a fork of the public repository and offered as a pull request
  (`CONTRIBUTING.md`).

## Customizing engine behaviour

An engine path is better not edited in your clone. An update keeps a change you
committed, and from then on that file receives none of the engine's fixes until
you take the release's version. What you can change, and where it lives:

- **How agents work in this clone:** your own rules go in `AGENTS.local.md`
  at the repository root. Every agent session in the clone reads it, and no
  update touches it.
- **How agents work across your machine:** the installer links the global
  files (`~/.claude/minder-memory/`) and skills, and every run
  re-links them, moving a file you put in their place into
  `~/.claude/.minder-memory-backup-*`. Write your own file instead and
  `@`-import it from `~/.claude/CLAUDE.md` outside the managed
  `MINDER-MEMORY` block, which the installer never touches. It loads beside
  the engine's file, not instead of it — write it as an addendum, not a
  substitute.
- **A different behaviour of an engine prompt or skill:** say what you want
  as an instruction in one of the two files above. A copy of an engine file
  kept somewhere of yours stops receiving every fix the engine file gets.
- **A change everyone should get:** contribute it upstream — see
  `CONTRIBUTING.md`.

## What an update leaves alone

- your notes, records and recordings: `_records/`, `_sources/`, `1_projects/`, `2_areas/`,
  `3_resources/`, `4_archive/`, `6_posts/`;
- your principles: `0_constitution/axiom/`, `principle/` and `rule/`;
- your files in `_system/`: `SOUL.md`, `TASKS.md`, `CALENDAR.md`, `POSTS.md`, the two playbooks, your
  roles, and the engine's working state;
- your rows in the registries: people, projects, tags, sources, audiences, domains;
- `AGENTS.local.md` and `upstream-notes/`.

A new copy gets a starter version of some of these files; from then on they are yours. Which path is
which is written in `.engine-manifest.yml`. A conversion that a release brings is the one thing that may
edit notes, and `docs/privacy.md` → «Engine boundaries — what the engine is not allowed to do» names the
cases.

### Restore the public seed for SOUL

The release publishes this seed as `zettelkasten/_system/SOUL.md`. From the
repository root in Bash, fetch and preview the change against your working copy.

```bash
soul=zettelkasten/_system/SOUL.md
seed_ref=
. scripts/lib/git.sh

preview_soul_seed() (
  preview_file=$(mktemp) || exit 1
  trap 'rm -f "$preview_file"' EXIT
  git_ref_read_path "$1" "$soul" > "$preview_file" || exit 1
  if [ -e "$soul" ] || [ -L "$soul" ]; then
    diff_code=0
    git diff --no-index --no-ext-diff --no-textconv -- "$soul" "$preview_file" ||
      diff_code=$?
    [ "$diff_code" -le 1 ]
  else
    cat "$preview_file"
  fi
)

git fetch upstream main &&
  seed_candidate=$(git rev-parse --verify 'FETCH_HEAD^{commit}') &&
  preview_soul_seed "$seed_candidate" &&
  seed_ref="$seed_candidate"
```

After reviewing the diff, run the restore in the same shell if you want to
replace your working copy. Any existing file is backed up in a unique directory
inside this repository's Git directory. Git applies the seed to the working
tree, where you can review the result before staging.

```bash
git_ref_has_path "${seed_ref:?Run the preview first}" "$soul" &&
  if [ -e "$soul" ] || [ -L "$soul" ]; then
    backup_root=$(git rev-parse --git-dir) &&
      backup_dir=$(mktemp -d "$backup_root/minder-soul-backup.XXXXXX") &&
      cp -p "$soul" "$backup_dir/SOUL.md" &&
      printf 'Backup: %s\n' "$backup_dir/SOUL.md"
  fi &&
  git restore --source="$seed_ref" --worktree -- "$soul"
```

