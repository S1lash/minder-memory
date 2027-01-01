---
name: minder:mem:sync-data
description: >
  Pull the owner's own data from `origin` with rebase. For multi-device
  setups: phone records into inbox/ on laptop A, laptop B wants to
  process the same content; or `/minder:mem:process` ran on a server and the
  owner wants the produced records locally. Safe-by-default — refuses
  to merge if there are uncommitted local changes, refuses to
  auto-resolve markdown conflicts (always escalates to owner), never
  touches engine paths (those belong to `/minder:mem:update`). Recommended
  before `/minder:mem:process`, `/minder:mem:lint`, `/minder:mem:maintain` on any device
  that is not the canonical writer.
disable-model-invocation: false
---

# /minder:mem:sync-data — Pull owner's data with rebase

> **Clone.** This skill works in one clone: a folder that holds `.engine-manifest.yml`, with the base
> inside it. Take the clone of the base your caller or `MINDER_MEMORY_BASE` names; otherwise the
> repository you are in, when its root holds that file; otherwise the parent of the folder in the
> `**Minder Memory base:**` line of your instructions. With none of these, say that this machine is not
> wired (`bash integrations/claude-code/install.sh apply` in the clone) and stop. When the session stands
> outside that clone, begin every command with `cd "<clone>" || exit 1`; each path below then means that
> clone, not the folder you are in.

The owner's repo is single-remote (`origin`) by default. Minder Memory content
flows: device A captures + processes → pushes → device B pulls before
working. This skill is the «before I start, am I current?» step.

Distinct from `/minder:mem:update`, which pulls **engine** updates from a
different remote (`upstream`, the public skeleton).

## Arguments

`$ARGUMENTS`:
- `--remote <name>` — default `origin`
- `--branch <name>` — default current branch
- `--dry-run` — show what would be pulled, apply nothing
- `--auto-stash` — stash local uncommitted changes before pull, pop
  after (default: refuse if dirty)

## Preconditions

1. Repo root has `.engine-manifest.yml`.
2. `origin` (or `--remote`) is configured and reachable.
3. No other run holds the base:

   ```bash
   python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py check --for sync-data
   ```

   Exit 1 → stop with the holder it names. A leftover of a crashed run: ask, and
   after a yes `locks.py clear <skill>`; in a scheduler tick stop. Inside a tick
   the check sees the tick's own session and lets it through.

   A rebase under any running tick moves the tree beneath it. A
   roles tick is the sharpest case — `roles_guard.py` attributes every
   write in its diff window to the running role and reverts what falls
   outside that role's zone, so a rebase landing mid-tick is attributed
   to a role that did not make it.

## Pipeline

### Step 1 — Fetch

```
git fetch <remote> <branch>
```

Compute:
- `local_ahead` = `git rev-list --count <remote>/<branch>..HEAD`
- `remote_ahead` = `git rev-list --count HEAD..<remote>/<branch>`

Cases:

| local_ahead | remote_ahead | Meaning | Action |
|---|---|---|---|
| 0 | 0 | already current | print «up to date», go to Step 5.1 |
| >0 | 0 | local ahead only | suggest `/minder:mem:save` to push, go to Step 5.1 |
| 0 | >0 | clean fast-forward | proceed to Step 3 |
| >0 | >0 | divergence — rebase needed | proceed to Step 2; in a scheduler tick nothing: print «left to the closing step», which is no block, and end |

A tick delivers its commits by their SHA, and a rebase would write new ones: the
closing step could never deliver them.

### Step 2 — Pre-rebase safety check (only when both diverge)

Show preview:
```
Локально: <N> коммит(а/ов) еще не отправлено
В origin:  <M> новых коммита/ов

Будут переподложены под remote (rebase). Конфликты возможны если
один и тот же файл изменён с обеих сторон.

Затронутые файлы (overlap):
  zettelkasten/_records/2026-04-28-*.md   (local + remote)
  zettelkasten/3_resources/people/PEOPLE.md (local + remote)

[y] continue   [n] abort
```

Compute overlap as `git diff --name-only <merge-base>..HEAD ∩ git diff
--name-only <merge-base>..<remote>/<branch>`.

If overlap is empty → low risk, default to `y`.
If overlap is non-empty → owner must explicitly confirm.

### Step 3 — Working tree check

The owner may have taken their time over Step 2. Ask again who holds the base,
directly before the first change to the tree:

```bash
python3 "$(git rev-parse --show-toplevel)"/scripts/lib/locks.py check --for sync-data
```

Exit 1 → stop and name the holder; only the fetch has happened.

If `git status --porcelain` is non-empty:
- Without `--auto-stash` → abort: «working tree has uncommitted changes
  on: <list>. Either commit via `/minder:mem:save`, or re-run with
  `--auto-stash`».
- With `--auto-stash` → `git stash push -u -m "minder:mem:sync-data autostash"`,
  remember to pop after.

### Step 4 — Rebase / fast-forward

For dry-run: print the planned operation and exit.

Otherwise:
- Fast-forward case: `git merge --ff-only <remote>/<branch>`.
- Divergence case: `git pull --rebase <remote> <branch>`.

If rebase encounters a conflict:
- Do NOT attempt auto-resolution.
- Run `git rebase --abort` to leave the tree in pre-pull state.
- With `--auto-stash`: `git stash pop`. The tree is the one the stash was taken
  from, so it goes back whole.
- Print:
  ```
  Конфликт при rebase. Файлы:
    <list of conflicted paths>

  Авто-резолюшен не применяется — это owner data в прозе.
  Твои коммиты целы, ничего не изменилось. Что делать:
    1. Если есть незакоммиченные правки — /minder:mem:save --no-push
    2. git pull --rebase <remote> <branch>
    3. В каждом файле из списка оставь нужные строки и удали строки
       с <<<<<<<, ======= и >>>>>>>
    4. git add <эти файлы> && git rebase --continue
       (снова конфликт — повтори 3 и 4; передумал — git rebase --abort)
    5. /minder:mem:save — отправит коммиты
  ```
- Exit non-zero.

### Step 5 — Post-pull tasks

If `--auto-stash` was applied → `git stash pop`. Exit 0: go on. Otherwise git has
kept the stash, so nothing is lost, and the sync is not finished until this is
settled:

1. **Files with both versions in them** — `git -c core.quotepath=false diff --name-only
   --diff-filter=U`. In each, the lines from `<<<<<<<` to `=======` came with the pull,
   those from `=======` to `>>>>>>>` are the owner's. Show the owner both in plain words,
   propose the text that keeps what each side added, and write it on their yes, without
   the marker lines. Then `git add -- <file>`.
2. **A new file whose name also came with the pull** — git says «already exists, no
   checkout» and leaves the pulled one. The owner's is
   `MSYS_NO_PATHCONV=1 git show 'stash@{0}^3:<path>'`: bring the two together the same way.
3. Check: `git -c core.quotepath=false diff --name-only HEAD | python3
   scripts/scheduler/_resolve_conflicts.py unsettled`, from the clone's root, prints
   nothing. Then, on the owner's yes, `git stash drop`.

When the owner wants to do it later, name the files and say that until then
`/minder:mem:save` refuses and scheduled runs in this clone do not start; everything of
theirs is in `git stash list` under «minder:mem:sync-data autostash». Do not drop it.

If pulled commits touched any of:
- `_system/views/CURRENT_CONTEXT.md` → mention «context refreshed».
- `_system/registries/*.md` → mention «registries updated».
- `_records/**` → count new records, report.
- `_sources/inbox/**` → count new transcripts, suggest `/minder:mem:process`.

### Step 5.1 — The wiring on this machine (only with a person present)

A pull can bring engine files another device updated, and the links in this
machine's home may then name what is no longer there. When a person is in the
session — not in a scheduler tick, not under `--dry-run` — look, whether or not
anything was pulled:

```bash
bash integrations/claude-code/install.sh check --if-present
```

It writes nothing. Exit 0: say nothing. Exit 3, the home is wired to another clone
or to none: nothing to offer either. Anything else: tell the owner in one
line what it found and offer the action it names (`bash
integrations/claude-code/install.sh --if-present`), and run that only on their
yes. Whatever the answer, the result of the sync stays what it was.

When it says that **Codex still gets the core as it was**, say exactly that, and
first: a principle the owner has withdrawn, here or on another device, is still sent to Codex's
provider in every session until the refresh.

### Step 6 — Recap

```
Synced.
  Pulled: <N> commit(s) from <remote>/<branch>
  Files:  +<added> ~<modified> -<deleted>
  Notable:
    • <count> new transcript(s) in _sources/inbox/  → /minder:mem:process
    • registries refreshed: PEOPLE, PROJECTS
    • <K> new record(s) in _records/

Working tree: <clean | N file(s) not committed | N file(s) with a conflict to settle: list>
```

The last line is what `git status --short` says now, never assumed.

## What this skill does NOT do

- **Pull engine updates.** That is `/minder:mem:update` against `upstream`,
  not `origin`. This skill refuses if `--remote upstream` is passed.
- **Resolve merge conflicts.** Always aborts, hands off to owner.
- **Push.** Read-only against remote (besides fetch). Push is
  `/minder:mem:save`'s job.
- **Modify Minder Memory content.** Only re-arranges git history.

## Idempotency

Up-to-date repo → nothing pulled, exit 0. Re-running immediately → no-op.

## Recommended cadence

- Before `/minder:mem:process` if inbox/ may have grown elsewhere.
- Before `/minder:mem:lint` or `/minder:mem:maintain` if processing happens on
  another device.
- After waking up a long-dormant clone.

A producer skill never fires this one mid-pipeline — a surprise rebase
under a running pipeline is the failure it avoids. Two callers invoke it
as an explicit pre-work step, before any lock is taken: the scheduler
prompts (Step 3 of every tick) and `/minder:mem:resolve-clarifications` (its
Step 0, so the queue reflects every device).

## Failure modes

| Symptom | Cause | Fix |
|---|---|---|
| «working tree dirty» | Uncommitted local edits | `/minder:mem:save --no-push` first, or pass `--auto-stash` |
| «conflict» after `--auto-stash` | The owner's uncommitted edit and the pull changed the same file | Step 5: settle each file, then drop the stash |
| «conflict during rebase» | Same file edited on both sides | Resolve manually per the printed instructions |
| «remote upstream rejected» | Wrong remote | Use default `origin`; engine syncs go through `/minder:mem:update` |
| «no upstream branch» | Branch never pushed | Push first via `/minder:mem:save` |
