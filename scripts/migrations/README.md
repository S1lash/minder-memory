# Engine migrations

Migration scripts run by `scripts/run_migrations.py`, which both
`scripts/sync_engine.sh` and the `/minder:mem:update` skill call after a successful
fetch + checkout. One file per breaking engine change.

## Convention

- Filename: `NNN-short-slug.sh` (zero-padded order). NNN starts at `001`.
- Each script is idempotent. The runner records every attempt in the ledger at
  repo root and never re-runs a migration that succeeded.
- Scripts run from the repo root. They may rewrite files, move paths,
  or print upgrade instructions for the user. **Owner data — records, knowledge,
  registries, SOUL, constitution — is off limits, with one narrow exception, and
  the exception is a decision rather than a judgment call in the moment
  (ADR-029, ADR-030).** A migration may write owner data only when all of these
  hold:

  1. **The engine's own defect caused the state it repairs.** Not a shape the
     engine would prefer, not a convention that changed — damage this code did.
  2. **The repair is computed from the clone itself, and invents nothing.** The
     content comes from that clone's own history or from a deterministic
     transformation of what is already there.
  3. **It is deterministic and idempotent**, so a second run is a no-op and two
     clones with the same history get the same result.
  4. **It refuses rather than guesses.** Anything a rule does not settle is left
     alone and handed to the agent running the update, or to the owner.
  5. **`git` undoes it in one step**, which means it never writes into a file
     carrying the owner's uncommitted work — there the two could not be
     separated afterwards.

  The two that qualify today are `032` (the product rename: one token map over
  the clone) and `035` (returning content a stale scheduler delivery deleted).
  Anything that does not meet all five reports and asks; that is the default, and
  the exception is deliberately hard to reach.
- **It names what it writes, so that the update's commit holds it.** The commit takes no file it
  cannot account for, because the owner may save a note while the update runs. A migration that is
  recorded as applied while its files stay uncommitted reaches the owner's other machines as done and is
  not, and is lost when the working tree is thrown away. A Python program names each change just before
  it makes it, with the text it read: `landing.Work(root)`, then `writes`, `moves`, or `puts` for a text
  of the clone's own history. A shell script names it right after: `bash scripts/lib/interpreter.sh
  scripts/lib/landing.py wrote -- <path>`, with `--from <old>` for a file it moved and `--was <file>`
  for one it edited. The runner tells the migrations to do so also where an older program started it,
  and in any other run the calls do nothing. **A file that held an open edit of the owner's, or got one
  meanwhile, may still be converted; it is then left out of the commit and named.** Work a migration
  hands to a skill is not its own: such a migration exits non-zero until that work is done, and
  `/minder:mem:save` saves it. `test_migrations_commit.py` runs every migration that writes in owner
  space and allows nothing in the tree after the commit but what the owner had open; a new one gets its
  case there.
- Keep migrations small and reversible.
- **Declared kind — `structural` vs `heal`.** Every migration states, in a
  header comment on the second line, what its failure means:

  ```bash
  #!/usr/bin/env bash
  # migration-kind: heal
  ```

  **Choose by ONE question: after this migration fails, is CONTINUING the update
  DANGEROUS — would the engine then read or write the wrong place?** Not "is this
  migration important"; every migration is important, and that question yields
  `structural` for all of them.

  - **`structural`** — yes, dangerous. A non-zero exit ABORTS the update and is
    deliberately NOT recorded, so the next update resumes at exactly that
    migration. Conservative default when the header is absent.
  - **`heal`** — no, merely incomplete. A non-zero exit is recorded as
    `partial`, the update CONTINUES, and the migration is retried on the next
    update — so an improved repair shipped later reaches a clone **where it kept
    failing**.

  **Retry follows failure, never improvement.** A migration recorded `applied`
  never runs again, of any kind. So improving a migration reaches only clones
  that have not run it yet: the population that already succeeded is
  unreachable through that file, forever. This is correct — re-running a
  succeeded migration on every update is how a chain becomes unbounded work —
  but it decides where a repair goes, and getting it wrong ships a fix into a
  branch nothing can execute.

  Two ways to reach an already-migrated clone, in order of preference:

  1. **Derive at read time instead of storing.** When the artifact is a VIEW of
     data the clone still holds, have the consumer rebuild it rather than trust
     a file written once. This removes the whole «written before we knew
     better» class rather than one instance, and needs no ledger entry at all
     (`018`'s conversion plans, rebuilt by `/minder:mem:role:add --from-previous`).
  2. **A new migration.** When the artifact is read by a person rather than by
     code, there is no read-time hook to hang the rebuild on, and a new ledger
     entry is the only mechanism. Delegate to the original's producers rather
     than restating them (`020`, which re-runs `018`'s two).

  Worked examples on both sides, because the line is not "does it touch owner
  data":

  | Migration | Kind | Why |
  |---|---|---|
  | `031` harness wiring | structural | after the sync the old skills are gone and the old hot rule dangles; a session that continues imports a dead rule and finds no skill under either name |
  | `032` product rename over the clone | heal | un-run means the old name in files the engine still reads correctly — stale words, not a wrong place |
  | `033` names an earlier rename damaged | heal | it only RAISES a question with the owner; a clone where it never ran is unwarned, not broken, and a notice must never be able to block an update. It also NEEDS the retry `heal` gives it: on a first update the state it reads has not been committed yet, so it exits non-zero, is recorded `partial`, and looks for real on the next one — a `structural` migration here would abort the update, and a migration that exited 0 would be retired before it ever looked |
  | `036` hot-context wiring | heal | it runs the same installer `031` runs, and is a `heal` where `031` is `structural`, because the installer writes the new wiring before removing the old: a failed run never leaves sessions loading less than before (if only the removal failed, they load the new imports and the old links side by side). The installer exits non-zero whenever it cannot remove one of this clone's old links, so the migration is retried rather than retired |
  | `037` converge clones and backups | heal | it re-runs the installer for clones that already ran `036`, so a second clone's old links and a pile of CLAUDE.md backups go too; failing leaves the `036` wiring working, so the update continues and retries |
  | `040` base line in the block | heal | every step of the installer leaves a machine that works, and before the update is committed the entries an older installer rendered go on answering; a failure costs nothing but the retry |

  The distinction is not stylistic. A repair of historical data used to abort
  the whole update and stay unrecorded, so every future update re-ran it and
  re-aborted at the same point; a user's clone was unable to update for weeks
  because of one. **A repair of old data must never be able to block a future
  engine update** — and neither may a notice.

  A detection-only migration asks the agent running `/minder:mem:update` to run
  the command that finishes its work; Step 6 runs it, whatever the exit code. It must
  NOT coerce a failed detector run into a false "all clear" — if the detector
  produces no valid output, say so and point to a manual check.

- **The ledger, not a name list.** `scripts/run_migrations.py` runs the chain and
  records one JSONL line per attempt in `.engine-migrations.jsonl` — name, kind,
  rc, outcome, timestamp, note. A clone carrying the older flat
  `.engine-migrations-applied` has it folded in automatically on first read.
  Never write either file from a migration; the runner owns them.

- **Cross-platform — Windows + macOS + Linux (HARD RULE).** A migration runs on
  EVERY user's machine, so it MUST work on all three. macOS ships **bash 3.2**
  (no `mapfile`/`readarray`/`declare -A`/`${x^^}`); Windows runs Git Bash. Use
  `python3` for logic; portable commands only (no `md5`/`md5sum` split, use
  `sed -i.bak` not `sed -i`/`sed -i ''`, no `readlink -f`); resolve paths from
  `BASH_SOURCE`/repo-root (never hardcode `/` or `C:\`); invoke helpers via
  `bash`/`python3` (no exec-bit reliance). `.sh` stays LF (`.gitattributes`
  enforces it — a CRLF migration breaks bash on a Windows checkout). Verify with
  `/bin/bash -n <migration>.sh` on macOS before shipping. Full rule:
  `dev/scripts.md → Portability`.

## Helpers beside a migration

A migration whose logic does not fit in portable bash keeps its python beside it,
named `_NNN_*.py` — the leading underscore is what keeps the runner from globbing
it as a migration of its own (`pending()` globs `*.sh`).

- `_031_harness_wiring.py` — migration `031`'s producer: the Claude Code home
  re-wired for Minder Memory (markers, links, the installer, the upstream
  remote) and the digest that tells the owner what they hold outside the
  repository.
- `_032_minder_memory_rebrand.py` — the rename engine: the one token map and
  path rule that turned the former product name into Minder Memory. Migration
  `032` runs it over the clone; the maintainer ran it over the authoring base
  and the sibling repositories, and it leaves a file alone whose
  text is the installed release's own.
- `_033_own_names.py` — migration `033`'s producer: the names an earlier
  release's map renamed out from under the owner, raised as one clarification
  with the text from before the rename beside the text now. It rewrites
  nothing, and it does not restate the detection — that lives in
  `scripts/check_update.py`, which the post-update check uses too. The import
  runs migration → permanent script and never the other way, so retiring the
  migration cannot take the check down with it.

- `_039_finish_the_move.py` — migration `039`'s question: would landing the
  installed release (`scripts/lib/landing.py`), or retiring its documents, still
  change a file here? While it would, it prints the one command that finishes it.
  In a clone whose release is from before the move it stays unanswered, and the
  next update asks again. All it writes is a committed skill of the owner's that
  an older update text removed from `.claude/skills/`.

## The floor

The chain starts at `031`. A clone older than engine `0.69.0` updates to
`0.69.0` first (`scripts/sync_engine.sh --self-heal --branch release/0.69.0`), then to the
current release; `sync_engine.sh` refuses the direct jump, because the
migrations that shaped a base between those versions are not part of the
current engine.

## When to author one

Whenever an engine change requires users to do something other than
"pull the new files". Examples:

- A skill is renamed (need to remove the old `~/.claude/skills/foo`
  symlink before re-installing).
- A state file changes shape (new column, renamed field).
- A path moves under `_system/` (needs `git mv` mirrored locally).

## When NOT to author one

- New skill / new doc / additive change — `sync_engine.sh` already
  pulls the new file in. No migration needed.
- Internal refactor of an engine script that doesn't change its
  contract — no migration needed.

## Template

```bash
#!/usr/bin/env bash
# migration-kind: structural
# 001-example-rename.sh
# Brief: explain the breaking change in one sentence.
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

# ... idempotent migration steps here ...

echo "[migration 001] done"
```
