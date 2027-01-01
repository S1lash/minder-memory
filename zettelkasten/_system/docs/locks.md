# Locks

Who excludes whom, and when a lock is dead. How a tick delivers: `docs/scheduling.md` at the top of the repository. Nobody
loads this page to take a lock: the program prints what to do.

## Who excludes whom

The six pipeline skills (`/minder:mem:process`, `/minder:mem:maintain`, `/minder:mem:lint`, `/minder:mem:agent-lens`,
`/minder:mem:content`, `/minder:mem:roles`) and `/minder:mem:resolve-clarifications` exclude each other. One program takes,
reads and frees their locks, `scripts/lib/locks.py`; no skill looks at or writes a lock file itself.

| Call | What it does |
|---|---|
| `acquire <skill>` | Takes the lock and prints its token. Exit 1 names who holds the base, since when, and the way out. Looking and taking are one act, so of two runs that start together one is refused |
| `release <skill> --token T` | Frees the lock of that token, and no other run's |
| `check --for <reader>` | The same look without taking anything; exit 1 when the base is held |
| `clear <skill>` | Removes a leftover on the owner's word, once that run is no longer at work |

Exit 2 of any of them is no other run: the answer could not be found, or a leftover cannot be removed, and the text names
its path. A tick then ends as failed.

**What holds the base:** a lock, and the open record of another session's scheduler tick (`.scheduler-state/tick.json`).
Between a tick's last skill and its delivery no lock is held and its files are not committed. A session is never held up by
its own record, so a sync inside a tick goes through. A run that knows no session is held up by the open record of another
pipeline. What a person runs and no tick does (`/minder:mem:save`, `/minder:mem:update`, a resolve session) is held up by
every open record but its own session's; one that names no session counts too. A start and a close ask the same question. A
record opened after a close began is another run's, of the same routine or session too; the delivery asks once more before
it commits.

**The order in a pipeline:** the freshness question, which only a run with an owner at it asks; the lock; the ledger of the
run (`run_steps.py begin <skill> --token T`, which opens none for a token that is not in that skill's lock, and dates the
run by the second the lock was taken, the one its batch id names); then every early exit. Each way out releases the lock. `people_core.py`, `repeated_uploads.py` and
`archive_duplicate.py` take the token as `--lock-token` and write nothing once the lock is another run's; the people core refuses every write whose lock is not held.

**A tick that finds the base taken** changes nothing: `pin-main.sh` exits 4, the closing scripts exit 0, each prints
`final status: skipped (…)`. It is no failure and leaves no note. Closed again after the other run is gone, it delivers. A
close writes into the record of its own run only: one that ends late leaves alone the record of the tick that took its
place. A cloud run has a clone of its own and never meets this.

**The end of a tick.** `close-tick.sh`, once its delivery went through, and `ship-failure-note.sh`, always, free the locks
of the session they close, whatever a skill forgot; a lock that names no session grows old instead. The closing guard holds
a session to its open tick for eight hours; after that it neither refuses the end of a turn nor delivers.

| Skill | Lock | Why |
|---|---|---|
| `/minder:mem:content` | Only when it writes (`--maintain`, `--draft`); its status view takes none | It reads the content map while maintain writes it |
| `/minder:mem:roles` | One for the whole tick, across all roles | The check after a role counts every write in that time as the role's and puts it back. So a role never starts a pipeline skill: it would meet its own runner's lock |
| `/minder:mem:role:list`, `/minder:mem:role:ask` | None | They only read |
| `/minder:mem:role:add`, `/minder:mem:role:edit` | That of roles, only around the write; they stop when it is taken | A tick must not read half a role. Never during a talk or a trial run, for the trial takes that lock itself |
| `/minder:mem:resolve-clarifications` | Its own, in both modes. With `--auto-mode` lint starts it, and it works under lint's token (`acquire resolve --under T`); refused, it stops without a word and the next night tries again | — |
| `/minder:mem:person:add` | That of resolve, only around its write; called from resolve, under resolve's token, and its release leaves that lock in place | — |
| `/minder:mem:save`, `/minder:mem:sync-data`, `/minder:mem:update` | None. They look at the start and once more directly before the first change; a pipeline that starts after that is not held up | A commit or a rebase moves the files under a run |
| `/minder:mem:agent-lens-add` | None. It stops while the base is held and looks for a parallel edit before it writes | — |
| `/minder:mem:bootstrap` | None: the owner makes sure that nothing else runs. Only for the step that appends candidates it takes that of process, and leaves the step out when it is refused | It runs once |

Lenses and lint are separate runs, although both work at night: what judges a lens's proposal must not be what has just
written it. The times stand in `docs/scheduling.md`.

## When a lock is dead

A lock or a record older than three hours belongs to a run that died. A pipeline replaces it when nothing younger is left. A
skill the owner runs does not: it names the skill and the time, asks, and calls `clear` after a yes.

The age is the time written in it; where that is missing or lies more than ten minutes ahead, the time of its file; where
neither can be true, it is a leftover. So every lock ends. A young lock that cannot be read refuses a start and holds no
delivery back.
