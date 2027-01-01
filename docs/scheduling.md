# Scheduling — autonomous Minder Memory ticks

Minder Memory is designed to run **multiple times a day, every day**, without you
in the loop for the routine path. This doc describes the canonical
scheduling setup, the assumptions baked into it, and how to plug it in.

## Before the first routine

Any program that can start a Claude Code session with this repository as its folder can run the ticks:
Claude Code `/schedule`, GitHub Actions, a crontab, launchd. Set these up once:

1. **A result branch for every cloud routine** — «Plug-in — Claude Code `/schedule`» says which and why.
   A crontab, launchd or a GitHub Action needs none.
2. **Automatic deletion of merged branches** in the settings of your GitHub repository, for cloud
   routines — «Required repo setting — auto-delete head branches».
3. **Your timezone** on the roles routine — «Set `TZ` on the roles routine, or your day turns over
   somewhere else».
4. **Permission to push without a question.** A scheduled run cannot answer a passphrase or a second
   factor:
   - Claude Code `/schedule` uses your GitHub sign-in; there is nothing to set up.
   - On your own machine, an SSH key without a passphrase that is added to your GitHub account, or a
     fine-grained personal access token that may write the contents of this repository only, kept by
     git's credential helper.
5. **The key of the roles' credentials**, only if a role signs in to an outside service — «Credentials
   for the roles tick — MINDER_MEMORY_ROLES_KEY».

Then start one routine by hand, and look for two things: a commit with `[scheduled]` in its title on
`main` at GitHub, and, for a cloud routine, its `claude/…` branch gone after the merge.

## The canonical loop

Five scheduled jobs.

| Job | Cadence | Skill chain | Prompt source |
|---|---|---|---|
| `minder-mem-process` | ≥ 3× per day | `/minder:mem:sync-data` → `/minder:mem:process` → `/minder:mem:maintain --no-sync-check` → `finalize-tick.sh scheduler/process` | `integrations/scheduler/process-scheduled.md` |
| `minder-mem-agent-lens` | 1× nightly (03:00) | `/minder:mem:sync-data` → `/minder:mem:agent-lens --all-due` → `finalize-tick.sh scheduler/agent-lens` | `integrations/scheduler/agent-lens-nightly.md` |
| `minder-mem-lint` | 1× nightly (05:00) | `/minder:mem:sync-data` → `/minder:mem:lint` (Step 7.5 dispatches `/minder:mem:resolve-clarifications --auto-mode` inline) → `finalize-tick.sh scheduler/lint` | `integrations/scheduler/lint-nightly.md` |
| `minder-mem-content` | 1× weekly (Tue 06:00) | `/minder:mem:sync-data` → `/minder:mem:content --maintain` → `finalize-tick.sh scheduler/content` | `integrations/scheduler/content-tick.md` |
| `minder-mem-roles` | 1× daily (07:00) | `/minder:mem:sync-data` → `/minder:mem:roles` → `finalize-tick.sh scheduler/roles` | `integrations/scheduler/roles-nightly.md` |

The times here and in every cron line below are your local time. A cloud
routine reads its cron in UTC, so convert them when you enter them — and convert
all of them by the same offset, because the order and the gaps between the ticks
are what the slots are for.

The content pipeline runs across two ticks a day apart: the `content-synthesis`
lens (the classifier) is a registered agent-lens (`weekly mon`), so the existing
`minder-mem-agent-lens` tick runs it on Mondays; the `minder-mem-content` maintainer drafts on
Tuesdays. Producer (lens) and consumer (maintainer) stay in separate scheduler
contexts on purpose — the maintainer must not be the same context that just
produced the lens verdict.

The two deep-night ticks. Agent-lens runs first (03:00) in its own scheduler-
agent context — lens production isolated from resolve consumption,
prevents the agent that produces lens bodies from also voting on its
own proposals (confirmation bias). Lint runs later (05:00), invokes
its invariant scans, then Step 7.5 dispatches resolve --auto-mode
inline so the same tick consumes fresh lens hints + CLARIFICATIONS
that lint just emitted. The agent-lens skill runs only the lenses that
are due — on their cadence, or retried the night after a failed thinker —
so nightly fire ≠ nightly lens runs.

The roles tick closes the overnight sequence at 07:00. Three reasons for that
slot, in order of weight:

1. **After lint, before process.** A role that leaves a note in
   `_sources/inbox/roles/` needs `/minder:mem:process` to fold it in; landing two hours
   before the 09:00 process tick means the note is knowledge the same morning
   rather than the next day. Running it before lint would instead have roles read
   a base lint has not yet cleaned.
2. **The tick time is the floor for every role's cadence anchor.** A role
   declaring `daily 07:00` fires at this tick; one declaring `daily 14:00` is
   never due, because the anchor is not reached at tick time and the grammar
   does not catch up. The concierge that writes a role sizes its cadence to the
   tick, and an owner who moves the tick moves that floor with it.
3. **No overlap.** Roles hold `.roles.lock` for the whole tick and every
   pipeline aborts on it; 07:00 is clear of 03:00 / 05:00 / 06:00-Tuesday and of
   the 09:00 process tick.

Like agent-lens, one fire ≠ one run per role: the tick runs only the roles whose
own cadence has elapsed, sequentially, never two at once.

**Keep at least five and a half hours between the last process tick and
agent-lens.** Every tick draws on the same account's usage, and a subscription
meters it in five-hour windows. The evening process tick is the heaviest of the
day — up to two hours on a full inbox — and when it shares a window with the
night sequence, the ticks at the end of that sequence are the ones refused for
the limit: roles, which runs last, is the one that goes missing. Starting
agent-lens a full window after the last process tick gives the night sequence a
window of its own. The night sequence itself needs about an hour per tick; the
slots above keep that spacing. Shift the whole night sequence together if the
evening process tick runs late — the order and the spacing are what matter, not
the clock.

There is no `minder-mem-maintain` schedule — maintain has no cadence of its own
and runs as Step 4.5 of the process tick, once `/minder:mem:process` has
returned and released its lock (the two are mutually exclusive, so the
integrator cannot run inside the producer). There is no `minder-mem-resolve-clarifications` schedule —
the owner reviews the queue manually; that is the human-in-loop hinge
of the whole system. There is no `minder-mem-agent-lens-add` schedule — lens
creation is owner-driven (wizard-style); see
`integrations/skills/minder-mem-agent-lens-add/SKILL.md`.

## Single-commit guarantee

Every scheduler tick produces **exactly one commit on `origin/main`** — except
process, which delivers twice: once with its records, before maintain starts,
and once with what maintain integrated, so a run cut short during maintain
does not take its records with it. The prompts close a tick with
`scripts/scheduler/close-tick.sh <tag>` (`--checkpoint` for process's first
delivery), which measures the tick and runs `scripts/scheduler/finalize-tick.sh`
— the single point that commits + delivers. Two helpers feed into it:

- `scripts/scheduler/stage.sh` — staging-only (idempotent). Engine
  paths are filtered (defined in `.engine-manifest.yml` + a small
  conservative-prefix list in `_classify_paths.py`); only owner data
  is staged. May be called any number of times during a tick. A note that still holds
  the `<<<<<<<` / `>>>>>>>` lines of a stopped sync is left out and named in
  CLARIFICATIONS.md; a clone with an unmerged file starts no tick.
- `scripts/scheduler/finalize-tick.sh <tag>` — single commit + delivery.
  Folds any unpushed `[scheduled]` commits from a previous partial tick
  into one commit, and with them a line `/minder:mem:check-decision` committed.
  Refuses to rewrite history if owner has manual
  non-scheduled commits ahead of `origin/main` (no force-push, ever).

In a clone that persists between runs, a tick that starts on commits an earlier
one could not deliver merges `origin/main` into them (`pin-main.sh`) and never
rebases them: delivery knows them by their SHA. Where the two do not join by
themselves, the tick works on what it has, and the closing step settles it.

`/minder:mem:save` is owner-interactive only. Scheduler prompts never invoke
it and never call `git commit` / `git push` / `git add` outside the
helper scripts (with one narrow exception below for the MCP fallback).

**One skill commits inside its own tick: `/minder:mem:roles`.** Its write guard
compares the repository before and after each role, so whatever a role leaves
uncommitted is still dirty when the next one starts — and a path already dirty
when a role starts is one the guard may not revert, because restoring it would
destroy content that role did not write. The tick therefore commits each role's
own paths before dispatching the next, every commit marked `[scheduled]`, and
`finalize-tick.sh` folds them all into the one delivered commit like any
partial-tick leftover. The guarantee is unchanged: one commit reaches
`origin/main` per tick.

## Skill discovery — the Step 0 preflight

Every tick invokes `/minder:mem:*` skills as slash commands. The runtime discovers
them from `.claude/skills/<name>/SKILL.md` in the clone. If that layout is
broken, the tick dies at its first slash invocation — historically the most
common scheduler failure.

The layout is cross-platform by construction: the skeleton ships
`.claude/skills/<name>/SKILL.md` as **real files**, not symlinks. Git symlinks
do not survive a Windows clone (`core.symlinks=false` materialises the symlink
blob as a text file, so `.claude/skills/minder-mem-process` becomes a file and its
`SKILL.md` disappears). The owner repo keeps symlinks for the dev loop;
`scripts/release_engine.py` dereferences them into real files on release, and
an update replaces a broken entry of `.claude/skills/` with the real files,
leaving skills of your own beside them alone.

As a fail-fast guard, **Step 0** of every tick runs
`scripts/scheduler/ensure-skills.sh` (check-only) and, if any skill does not
resolve, ships a precise failure note and exits `partial` instead of cascading
into confused recovery. The tick does **not** try to repair the layout
in-session: the runtime scans skills at clone time, so a mid-tick fix cannot
make the slash commands load, and a cloud sandbox is ephemeral so it cannot
persist either. Repair belongs to persistent local setups — `install.sh` runs
`ensure-skills.sh --repair` there. It brings back what your clone last had,
from git, never writes over a file of yours or through a link, and leaves
anything of yours that stands at a skill's name, telling you where it is. The
durable fix for a broken clone is the real-file skeleton layout delivered via
`/minder:mem:update`.

## Delivery model — two modes with an MCP fallback

`finalize-tick.sh` auto-detects how to deliver the tick's commit:

**LOCAL mode** — start branch is `main` (local cron, launchd, GitHub
Actions running with full push rights to main). Single
`git push origin main`. No sandbox branch involved.

**ROUTINES mode** — start branch is a sandbox ref (`claude/...`).
Anthropic Cloud Routines' git proxy refuses direct push to `main` and
refuses `git push origin --delete <branch>` (both HTTP 403). The script
instead:

1. `git push origin HEAD:<sandbox-branch>` (proxy-allowed).
2. Opens a PR `<sandbox-branch>` → `main` with `gh api` (REST).
3. Squash-merges it with `gh api` and an explicit commit body — left
   empty, GitHub writes its own and credits the sandbox's commit author. The body
   is `tick_identity.py squash-body`, so the tick's declared base (below) reaches
   `main`.

End state: `main` has one squash commit, sandbox branch deleted.

Every GitHub call is `gh api` against REST, never `gh pr` / `gh auth status`.
Those run on GraphQL, which the Claude Code sandbox proxy refuses with HTTP 403,
and gh words that refusal as "the token in GH_TOKEN is invalid" — whatever the
token is. A fresh token changes nothing there; the proxy authenticates REST calls
itself. gh still needs *some* `GH_TOKEN` in the routine's environment to send a
request at all.

**MCP fallback** — a Cloud Routines sandbox may have no `gh`, or a `gh` that
cannot reach the repository (no `GH_TOKEN`, or the call refused).
`finalize-tick.sh` probes the repository with `gh api` before delivering and
reports both the same way, so neither strands a tick.
When `finalize-tick.sh` exits 2 with `"gh CLI not found in PATH"`, the
scheduler prompts have an explicit Step 5b that routes through the
`github` MCP server: push HEAD to the sandbox branch via plain `git
push`, call MCP `create_pull_request`, call MCP `merge_pull_request`
with `merge_method: squash` and `commit_message` set to the output of
`python3 scripts/lib/tick_identity.py squash-body`. Branch cleanup falls to the repo setting
described in the next section. Step 5b is the **only** authorized
non-script git/MCP path in the prompts.

## The delivery surface — every step that commits records what it staged

`finalize-tick.sh` refuses to push when a path differs from `origin/main` and no
step of the tick recorded staging it. The record is `.scheduler-state/staged-paths`
(gitignored, one repo-relative path per line, appended, cleared only on a
successful delivery), and the rule behind it is general rather than one skill's
habit:

**A step that stages or commits inside a tick appends what it staged to that file,
at the moment it stages it.** `stage.sh` does this for every tick. A skill that
makes its own commit mid-tick does it too — `/minder:mem:roles` is the only one
today, once per role — and it records the set *before* committing, because
afterwards the index is clean and there is nothing left to read.

Two consequences worth stating, because both are easy to get backwards:

- **The record is never derived from the commits it polices.** After the fold
  (`reset --soft`), a folded commit's changes are back in the index, so a surface
  read from the index would authorise exactly the stale tree the check exists to
  catch. It is written by the producing step, from what that step staged.
- **A missing or empty record fails closed.** Then every differing path is
  unauthorised and the tick refuses to deliver — which is the safe direction for a
  guard protecting owner data, and the reason a skill that forgets to record finds
  its own work refused rather than quietly published.

## The identity a delivery declares

Every commit a tick delivers states, in its message body, the base its tree was
built on and the run that made it:

```
Minder-Tick-Base: <the last origin/main commit the tick worked from>
Minder-Tick-Run: <the session id, or a generated one>
```

`finalize-tick.sh` takes the base when it commits — `HEAD`, the commit the tree
was built on, before integrating onto a tip that moved — and
`ship-failure-note.sh` does the same for its local fallback commit, where `HEAD`
may be the owner's own unpushed commit. Nothing is
carried over from `.scheduler-state`, which outlives runs. A squash merge writes a
new message on `main`, so both cloud delivery routes hand the declaration over
explicitly (`tick_identity.py squash-body`); the subject line is unchanged.

**What reads it.** `scripts/recover_reverted_ticks.py` judges a stale delivery by
the declared base: a path the commit put back to its base content, while its
parent held something newer, is work the tick never read — an incident, whoever
produced it. A base equal to the parent means the tick saw everything it undid.
So a declared commit is never left for the owner to settle by hand; only commits
from before declarations existed are judged from history alone.

**What watches it.** `/minder:mem:lint` A.15 names every `[scheduled]` commit,
after the first declared one, that declares nothing usable — a routine still
holding a pasted prompt body, or a delivery route that drops the message body.

Writing the declaration never fails a delivery: if the base cannot be established,
the tick delivers without it and says so on stderr.

## ⚠️ Required repo setting — auto-delete head branches

The Routines proxy blocks `git push origin --delete <branch>`, and the
github MCP server does not currently have a `delete_branch` tool. The
scheduler therefore **cannot** delete its own sandbox branch from
within a Routines tick. The cleanup mechanism is GitHub itself:

**Settings → General → Pull Requests → ☑ Automatically delete head
branches**

Enable this **once per repository**. With it on, GitHub removes the
head branch the moment its PR is squash-merged. With it off, each
scheduler tick leaves a sandbox branch on origin and they accumulate.

This is the load-bearing assumption of the ROUTINES delivery path. Verify it is
on before relying on cloud scheduling.

For LOCAL mode the setting is not required (no PR involved), but
enabling it does no harm.

## Set `TZ` on the roles routine, or your day turns over somewhere else

A role's cadence is counted in days, and a day needs a timezone. The tick takes
it from `TZ`, and falls back to whatever clock the machine has. A cloud run has
no `TZ` and no idea where you live, so it counts in UTC — and a `daily` role's
day then turns over at midnight UTC rather than at midnight where you are.

Nothing breaks, and that is what makes it confusing: the scheduled tick still
fires at the hour you picked and still runs. What surprises you is a run started
by hand in the hours between your midnight and UTC's, which reports `already ran
on this local date` and does nothing, correctly, while your calendar says it is
a new day.

**Set `TZ` to your IANA zone in the routine's environment config**, beside the
cron line — `TZ=Europe/Berlin`, `TZ=America/New_York`, `TZ=Asia/Tokyo`. The
further you live from UTC the more it matters: a few hours east of it the
boundary lands in the small hours and you meet it once; in the Americas it lands
in the afternoon and a day's work gets counted against the wrong day.

On Windows, `zoneinfo` needs the `tzdata` package to resolve a zone name at all;
without it the tick uses a fixed offset, which is right except across a
daylight-saving change.

## Credentials for the roles tick — MINDER_MEMORY_ROLES_KEY

Skip this until you have a role that reaches an outside service — a task
board, a mail API, anything authenticated. Roles that only read and write
your own notes need none of it.

Such a role reads its credential from an encrypted store committed to your
repo, `zettelkasten/_system/state/secrets.enc.json`. Every value in it is
encrypted on its own, and none is readable without a single key:
`MINDER_MEMORY_ROLES_KEY`, one 44-character value, one per base.

**The key goes in the environment config of your `minder-mem-roles` routine and
nowhere else.** Not in the prompt — that is text you paste and share around.
Not in the repo — the engine writes it to no file, and nothing in the tick
prints it.

- **Claude Code `/schedule`** — set it in the routine's environment /
  secrets configuration, next to the cron line and the prompt.
- **cron, launchd, GitHub Actions** — set it in whatever launches
  `claude`: a wrapper script that exports it, a launchd
  `EnvironmentVariables` entry, a systemd `Environment=` line, or an
  Actions secret exposed through `env:`. Not in a shell profile you also
  use interactively.

**You never invent the key yourself.** `/minder:mem:role:add` generates it the
first time a role on this base needs a credential, shows it once, and says
where it goes. Once, because the engine keeps no copy. **A lost key cannot
be recovered** — everything encrypted with it is gone and you enter those
credentials again against a new key. Keep it wherever you keep passwords,
not only in the routine config.

**If the key is missing the tick degrades; it does not die.** Roles that
declare no credential run exactly as usual. Every due role that declares one
is skipped, with an error line in its own log naming the cause, and the tick
raises a single clarification for your morning review. It never generates a
key to get past this — a new key does not open what the old one wrote, so it
would silently orphan every credential already stored. The tick's output
carries:

```
error: MINDER_MEMORY_ROLES_KEY is not set: the credential store is encrypted and the key arrives from the environment. Set MINDER_MEMORY_ROLES_KEY in the scheduler routine's env config — never in the prompt body and never in git.
```

**A base that has credentials also needs the `cryptography` package** in the
environment the tick runs in:

```bash
python3 -m pip install "cryptography>=41.0"
```

It is imported only when a store exists, so a base without credentials
neither needs it nor breaks without it.

**The scheduled tick installs it for you when it has to.** A cloud sandbox
starts from a fresh clone every run, so anything you install there is gone by
the next one — which would make «install it where the tick runs» advice you
cannot act on. The tick therefore checks at startup and installs the one
declared package itself, but only when a credential store exists and only
when the import fails; a base without credentials never installs anything.
Run the command above yourself only for the machine where you use
`/minder:mem:role:add`, since role creation needs the package too.

If the install cannot happen, nothing crashes: the tick degrades exactly as
above and names the package instead of the key.

**What committing the store trades away.** If your repo is ever exposed, an
attacker holds the ciphertext — not the key, but ciphertext plus time is not
nothing. It is committed deliberately: a file git ignores does not exist in
a fresh cloud clone, so with one a scheduled role could only reach an
authenticated service while your own machine happened to be awake.
Committing it is what makes an unattended outward role possible at all.
`docs/privacy.md` carries the same trade in full.

## Opinionated assumptions

These are not configurable. If you need a different model, the
scheduler prompts are not for you yet.

- **Process at least daily, usually multiple times.** Minder Memory's value
  comes from cadence. Less than once a day means transcripts pile up
  and the macro picture lags reality.
- **Lint at night, after the day's last process tick.** Lint reads the
  day's accumulated state. Running it before processing is wasteful;
  running it concurrently with processing risks lock contention.
- **Every scheduled run autocommits and delivers its commit** — the
  standing exception in `docs/privacy.md` → «Who pushes». Without
  delivery, multi-device use breaks. Without autocommit, the working
  tree accumulates uncommitted scheduler output and the next manual
  `/minder:mem:save` becomes ambiguous.
- **Ambiguity goes to CLARIFICATIONS, not to you.** The whole
  CLARIFICATIONS mechanism exists for this exact case. A scheduled
  run that pauses on a question is broken — it just hangs the agent
  until timeout. CLARIFICATIONS is the async hand-off.
- **Engine drift is never resolved by the scheduler.** `stage.sh` and
  `finalize-tick.sh` refuse engine paths. If you edited engine files
  locally, the scheduler will leave them dirty and surface a
  CLARIFICATIONS note. Run `/minder:mem:update` (or revert) yourself.

## What the scheduler will NEVER do

| Operation | Why not |
|---|---|
| `git push --force` (or `--force-with-lease`) | Data-loss risk. Push rejection means «sync next tick», not «overwrite remote». |
| Stage engine paths | Engine is owned upstream. Local edits to engine paths are an owner concern; engine drift is logged to CLARIFICATIONS instead. |
| `/minder:mem:resolve-clarifications` interactive | Resolution is the human-in-loop step by design. The auto-mode dispatch inside lint Step 7.5 is the exception. |
| `/minder:mem:update` | Engine sync needs owner attention (VERSION delta, migrations, divergence resolution). |
| Pause and ask the owner | No human in this loop. Anything that would be a question becomes a CLARIFICATIONS row. |
| Retry delivery by hand | The closing script already retries each network call three times and integrates again when main moved. What still fails surfaces as `partial`; the model never improvises its own retry loop. |
| Skip commit on «small» changes | Every tick commits, even routine state-only churn. Predictability beats minimalism. |

## A tick cannot end undelivered

Most lost ticks were not delivery failures at all: the model running the tick
finished its skills, wrote its report, and ended its turn before the closing
step, and the platform recorded a success. Three pieces make that impossible
to do silently:

- **The tick's record.** `pin-main.sh <tag>` opens it
  (`.scheduler-state/tick.json`, via `scripts/scheduler/tick_state.py`);
  `close-tick.sh` and `ship-failure-note.sh` close it. It is bound to the
  session that opened it, and ignored once it is hours old. While it is open and
  young, another run in the same clone stands back: a second tick ends with
  `final status: skipped (…)`, changing nothing, and a skill the owner starts says who
  is at work.
- **The closing guard** (`.claude/hooks/tick_guard.py`, registered in
  `.claude/settings.json` for the `Stop` and `PostToolUse` events). When that
  session tries to end with its tick open, the guard refuses twice and names
  the step that is left. The third time it closes the tick itself: work that
  finished (no pipeline lock held) is delivered; work interrupted mid-skill is
  NOT — only a failure note ships, because half of it delivered now is what
  would turn the next tick's redo into duplicates. The unfinished files are
  set aside in a git stash named in the note (only files in the base; your
  `AGENTS.local.md` and notes for upstream stay where they are), so a clone that persists between
  runs does not deliver them with its next tick either. (A skill that reports
  its own error still goes through ordinary failure handling, which delivers
  what is in the tree.) A turn that ends while work the run started in the
  background is still running — a subagent, a background command, a monitor,
  an agent it sent a message to — is the run waiting to be woken, not walking
  away: the guard lets it end, counts nothing, and acts only once that work has
  reported back (or once the tick is three hours old, so a subagent that never
  reports cannot keep the tick open for good). It reads this from the session's own
  transcript. This is the ordinary case, not an edge: the cloud runs a tick's
  subagents in the background even when the skill asks for them in the
  foreground, so a processing tick ends its turn to wait as a matter of course.
  A wait is written into the tick's record (`waiting_on`), so a run that ended
  inside one — its work never reported back, and nothing woke it — is visible
  afterwards.
- **Conflicts are settled, not fatal.** A run that delivered first and touched
  the same files used to cost the later run everything. Now, where both sides
  only added lines, both are kept mechanically
  (`scripts/scheduler/_resolve_conflicts.py`); a real overlap stops the
  closing step with exit 3 and the tick resolves it itself (Step 5c of each
  prompt, keeping what both sides meant); and if it cannot, the guard's last
  resort keeps main's version for those files only, delivers the rest, and
  names the files in CLARIFICATIONS. The delivery rail behaves the same way: a
  path the tick never recorded writing is put back and named, and everything
  else still lands. Every call that leaves the machine is retried three times.

## Partial-tick handling

If a tick aborts between push and PR-merge — `gh` rejecting its token,
a failed PR creation, a network error — the sandbox branch on origin
holds the tick's one unmerged commit, and nothing replays it: the next
tick starts from a fresh clone of `main` and never sees that branch.

Whether the work comes back depends on the pipeline:

- **process** re-derives it. Its sources stay in `_sources/inbox/`, so
  the next tick that delivers processes them again and the stranded
  commit is superseded. Delete the branch once a later process commit
  on `main` shows the same sources in `_sources/processed/`.
- **lint, roles, agent-lens, content** do not. Their output is a
  function of the moment they ran — a sealed monthly context, a resolve
  session, a role's memory between runs, a weekly lens window — and the
  next run does not redo it. A stranded commit from these pipelines is
  lost unless it is replayed.

Replay from a local clone, oldest first, onto a branch cut from
`origin/main`:

```bash
git cherry-pick <stranded-sha>
```

Conflicts are expected in three shapes, each with one correct answer:
generated views (`_system/views/*`, the `Last regenerated` stamp in
`SOUL.md`) differ only by timestamp — keep `main`'s side; queues the
pipelines prepend to (`CLARIFICATIONS.md`) and logs they append to
(`log_*.md`) — keep both blocks, newest first in `CLARIFICATIONS.md`;
the append-only ledgers resolve themselves through `merge=union` in
`.gitattributes`. Deliver through a PR, then delete the replayed
sandbox branches.

Routines tick output ends with the contract status: `success <SHA>`,
`partial`, or `sync-blocked`. Owner sees the line in the Routine's
own log and can intervene if needed.

## How skills reach the scheduler agent

The scheduler agent is just a Claude Code session running your prompt
body. For the slash invocations (`/minder:mem:sync-data`, `/minder:mem:process`,
`/minder:mem:maintain`, `/minder:mem:agent-lens --all-due`, `/minder:mem:lint`,
`/minder:mem:content --maintain`, `/minder:mem:roles`) to actually fire, Minder Memory skills
must be visible in the session's skill registry.

- **Cloud Routines / `/schedule`** — clone the repo fresh and look at
  `.claude/skills/<name>/SKILL.md` at the repo root. Your clone ships
  those as **real files** (see «Skill discovery — the Step 0 preflight»
  above for why they are not symlinks), so all skills load
  automatically. Nothing to configure.
- **Local cron / launchd / GitHub Actions** — the same
  `.claude/skills/` tree loads when the runner has the repo as CWD. If
  the runner invokes `claude` from a different CWD, also run
  `bash integrations/claude-code/install.sh` once on the runner so
  user-level `~/.claude/skills/` symlinks cover the case. The repository's
  entry file, which points at the engine doctrine, loads only in a session
  started inside the repo, so prefer `cd <repo> && claude …`; the skills
  that bind on the doctrine read it themselves.

The bash helpers under `scripts/scheduler/` (`ensure-skills.sh`,
`pin-main.sh`, `lock-check.sh`, `stage.sh`, `finalize-tick.sh`,
`ship-failure-note.sh`, plus `ensure-roles-deps.sh` for the roles tick)
are repo-local — every prompt body invokes them via
`bash scripts/scheduler/<name>.sh`. They handle skill-layout preflight +
git plumbing + the look at who holds the base (`scripts/lib/locks.py`) + single-commit delivery so the
prompt bodies stay thin and near-identical across all five ticks.

## Plug-in — Claude Code `/schedule`

The recommended path. Five routines — one per row of the canonical table above.

**Each routine's prompt is a loader, not the tick body.** A scheduler holds
the prompt text you gave it, verbatim and forever; the tick body lives in this
repository and changes with every engine update. Pasting the body puts one
contract in two places, and the copy in the scheduler silently becomes the
older of the two — a tick then runs last quarter's instructions against this
quarter's engine, and nothing announces it. So the scheduler holds a pointer
and the repository holds the contract. Paste each loader once; engine updates
reach every tick on their own from then on.

**Give each routine its own result branch — `claude/<routine-name>`.** It is the
configuration field beside the cron line and the prompt (the platform calls it the
outcome or result branch), and it decides how the tick delivers. With a branch,
`finalize-tick.sh` takes the ROUTINES path below: push to that branch, open a pull
request, squash-merge — the merge happens on the server, so a tick that ran for
hours **cannot** overwrite what another tick delivered while it worked. Without
one, the same tick pushes straight to `main`.

Delivery is written to survive the direct-push case too — it folds onto the point
it started from and replays its own patch onto the current tip — but the branch
removes the class instead of handling it, and costs one field. One branch per
routine, never shared: two routines pushing to the same branch race each other on
it.

A host crontab, launchd or a GitHub Action needs no branch — those have push
rights to `main` by design, and LOCAL mode is the correct path for them.

```
/schedule
  name: minder-mem-process
  cron: 0 9,14,19 * * *
  prompt: Read integrations/scheduler/process-scheduled.md
    in this repository and follow it exactly, from its first step to its last.
    That file is the entire contract for this run — do nothing it does not
    authorize, and do not substitute your own judgement for any step. If it
    cannot be read, stop immediately, change nothing, and report `partial`.
```

```
/schedule
  name: minder-mem-agent-lens
  cron: 0 3 * * *
  prompt: Read integrations/scheduler/agent-lens-nightly.md
    in this repository and follow it exactly, from its first step to its last.
    That file is the entire contract for this run — do nothing it does not
    authorize, and do not substitute your own judgement for any step. If it
    cannot be read, stop immediately, change nothing, and report `partial`.
```

```
/schedule
  name: minder-mem-lint
  cron: 0 5 * * *
  prompt: Read integrations/scheduler/lint-nightly.md
    in this repository and follow it exactly, from its first step to its last.
    That file is the entire contract for this run — do nothing it does not
    authorize, and do not substitute your own judgement for any step. If it
    cannot be read, stop immediately, change nothing, and report `partial`.
```

```
/schedule
  name: minder-mem-content
  cron: 0 6 * * 2
  prompt: Read integrations/scheduler/content-tick.md
    in this repository and follow it exactly, from its first step to its last.
    That file is the entire contract for this run — do nothing it does not
    authorize, and do not substitute your own judgement for any step. If it
    cannot be read, stop immediately, change nothing, and report `partial`.
```

```
/schedule
  name: minder-mem-roles
  cron: 0 7 * * *
  prompt: Read integrations/scheduler/roles-nightly.md
    in this repository and follow it exactly, from its first step to its last.
    That file is the entire contract for this run — do nothing it does not
    authorize, and do not substitute your own judgement for any step. If it
    cannot be read, stop immediately, change nothing, and report `partial`.
```

If any of your roles reaches an outside service, the `minder-mem-roles` routine
also needs `MINDER_MEMORY_ROLES_KEY` in its environment config — see «Credentials for
the roles tick — MINDER_MEMORY_ROLES_KEY» above.

Each routine runs in a fresh agent against a fresh clone, so the file it reads
is the current one — which is what makes the loader safe. The refusal clause is
load-bearing: a tick that cannot read its contract must do nothing at all, never
improvise a plausible one.

The body stays fully self-contained. Nothing about the loader changes what a
tick does; it changes only where the tick gets its instructions, so that an
engine update reaches your schedules without you re-pasting anything.

**Name your routines whatever you like.** `minder-mem-lint` above is a suggestion, not
a handle the engine uses — you may well call yours `minder-memory: lint (nightly)`
or `ночная уборка`. Nothing reads these names. When a future engine update
changes a prompt file, `/minder:mem:update` finds the affected routines by comparing
what each one's prompt actually says against the shipped files, then tells you
which of YOUR routines are involved and offers to update them for you. A
recommendation phrased as «re-paste the prompt» is one you cannot act on
without first working out which routine it means — so the engine does that
work instead of handing it to you.

## When an update changed a prompt file

This is what `/minder:mem:update` does for you when a release changed a file under
`integrations/scheduler/`, written for the assistant that does it.
New loaders take that path.

A scheduler holds the prompt text it was given, verbatim and forever. So a
changed prompt file reaches a running routine only if that routine reads the
file (a **loader**) — and if it holds a pasted **body**, that copy is now the
older of the two and the tick is running an old release's contract against a
current engine.

**Identify by CONTENT, never by name.** Routine names are the owner's own —
`minder-mem-lint`, `minder-memory: lint (nightly)`, `nightly cleanup`, anything. Matching
on a name the engine invented is how this step silently skips the routine that
needed it most, or edits one that has nothing to do with Minder Memory.

1. List the owner's routines. In Claude Code that is the `RemoteTrigger` tool
   (`{action: "list"}`); load it with `ToolSearch select:RemoteTrigger`. If it
   is unavailable — another runtime, no cloud routines, tool not present — say
   so plainly, list the changed prompt FILES, and stop. Never guess.
2. Classify each routine by its stored prompt text:
   - **Loader** — it names a file under `integrations/scheduler/`, or under
     `integrations/claude-code/scheduler-prompts/`, the published older name of
     the same prompts. Both hold the current text and both are kept, so either
     is self-updating: report it as up to date, change nothing, and do not
     offer to change it.
   - **Pasted body** — it matches one of the shipped prompt files (compare
     against each file's content; the best match at high similarity is the
     tick it is, whatever it is called). Report it as stale, naming the
     routine's own name and id **and** which tick it is.
   - **Neither** — not a Minder Memory routine. Leave it entirely alone and do not
     mention it as an action item.
3. **Check every stale routine for owner customisation before touching it.**
   Diff its stored prompt against the shipped file it matched. Anything present
   in theirs and absent from the file is the owner's, and overwriting it is
   data loss — surface what you found and let them decide.

   The case that must never be got wrong is a **credential in the prompt
   body**. The engine's own instruction is that `MINDER_MEMORY_ROLES_KEY` belongs in the
   routine's environment config, but an owner may well have put it in the
   prompt instead, and a blind replace silently kills every role that reaches
   an outside service — with nothing in the failure that points back here.
   So: carry any such line into the new prompt **verbatim**, so the routine
   keeps working, and then tell the owner it would be safer in the environment
   config and offer to help move it. Never print the value back to them, into
   a log, or into a commit — say *that* a credential was found and carried,
   not what it is.

4. Lead with the offer, not with the mechanics. The owner does not need to
   know what a loader is: **«your scheduled routines need updating — want me to
   do it?»** is the whole message, plus which of their routines it touches.
   Explain the how only if they ask. Changing a live schedule is an external
   action — act only on an explicit yes.
5. When switching: replace the prompt content ONLY. Preserve name, cron,
   enabled, environment, model, tool allowlist, sources, notification settings
   and the event uuid — send them back unchanged in the update body. Verify by
   reading the routine back after the write.
6. Prefer proving it once over switching several at a time: convert the
   cheapest routine first, trigger a run, read its log, and convert the rest
   only after that run shows the loader was read and followed.

## Plug-in — non-Claude-Code schedulers

cron + `claude --print`, launchd, GitHub Actions on a private fork:
same prompt bodies. Ensure:

- Filesystem access to the Minder Memory repo working tree.
- Configured git identity for autonomous push.
- Permission to push to `origin` — «Before the first routine» above.
- A way to surface non-zero exit (logs, email, pager) — the prompt
  bodies exit non-zero on sync-blocked / partial.
- For the roles job only, and only if one of your roles reaches an outside
  service: `MINDER_MEMORY_ROLES_KEY` in that job's environment and the `cryptography`
  package installed for that runner's `python3` — see «Credentials for the
  roles tick — MINDER_MEMORY_ROLES_KEY» above.

Local cron starts on the `main` branch by default, so LOCAL mode in
`finalize-tick.sh` applies — no PR ceremony, just direct push.

## Owner morning routine

The other half of the loop. Whatever happened overnight + during the
day lands in CLARIFICATIONS by morning.

1. `/minder:mem:resolve-clarifications` — pre-syncs against `origin`, walks
   you through the queue one theme at a time, refreshes derived views
   (`/minder:mem:regen-constitution`, `/minder:mem:maintain`) when your resolutions
   touched constitution / registries, and reminds you to save.
2. `/minder:mem:save` (interactive, not `--auto`) — commit + push your
   resolutions when the skill prompts you.

That's it. The scheduler covers ingestion + slop-catching; you cover
judgement + resolution.

## Why this shape (instead of N tiny jobs or one big one)

- **One big nightly job.** A transcript dropped at 10am would not surface
  until 03:00 the next day. Minder Memory is a
  thinking aid; latency >12h kills the feedback loop.
- **Per-skill schedules (process, maintain, lint, resolve, agent-lens,
  agent-lens-add, content, roles, role-add).** Maintain has no
  independent cadence (it is a step of the process tick); resolve, agent-lens-add and
  `/minder:mem:role:{add,edit,list,ask}` must not be autonomous (owner judgement /
  concierge interview). The five scheduled jobs (process / agent-lens / lint /
  content / roles) cover the autonomous surface area; every other skill is
  either owner-gated or tails another tick, so it earns no standalone schedule.
- **Process every hour.** Wasteful for typical input rates and burns
  Claude Code budget; revisit only if you start dropping transcripts
  faster than the recommended 3× cadence drains them.
