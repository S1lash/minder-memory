# Scripts

Owns: how a script or check is written; portability; dependency tiers; the interpreter a script runs under; ownership decisions through `scripts/lib/ownership.py`; guards; instrumentation.

Not here → how to prove a change works: `dev/verification.md`.
Not here → migration and its test: `dev/users.md`.
Not here → the registry header: `dev/registries.md`.

Engine scripts run on every user's machine, in cloud sandboxes and inside unattended ticks, where
nobody reads a stack trace. Each rule below names the failure it prevents.

## Python for logic, shell as glue

- **Logic is Python 3; shell is thin glue.** Portability dies in non-trivial shell, and a shell
  script's failure modes are the hardest to test. Code that runs in a user's clone stays within
  Python 3.9.
- **Call a script through its interpreter** — `bash x.sh`, `python3 x.py` — never through the
  executable bit, which a Windows checkout does not have. A running Python that starts another
  Python uses `sys.executable`, never a name lookup.
- **No inline Python on a shell boundary.** A `python3 - <<'PY'` heredoc whose output a shell reads
  breaks on Git Bash: Python's text-mode stdout writes CRLF there, and a path read with a trailing
  carriage return resolves to nothing. Put the logic in a script that emits LF lines
  (`emit_lines` in `scripts/lib/portable.py`; `scripts/manifest_paths.py` is the example).
- **Streams and encoding are explicit.** A script that prints calls `configure_std_streams()` from
  `scripts/lib/portable.py`; every file open, read or write passes `encoding="utf-8"`. Without it,
  non-ASCII output crashes the script on Windows.
- **Git plumbing has one home**, `scripts/lib/git.sh`: branch detection that survives a detached
  HEAD, path listing that survives non-ASCII names, ref reads that survive MSYS path conversion.
- **Under `set -e`, read a status only in the forms that do not abort** — `cmd || rc=$?`, an `if`
  condition, the left side of `&&` — and give the failing branch a test that runs it. A failure
  swallowed by the wrong form reports success over a half-done step.

## The interpreter

review: none — the `bare-python` rule of `python3 scripts/check_portability.py` holds it.

`python3` is not a name every machine answers to: on Windows it may be a Store alias that prints an
advertisement. A shell script that runs on a user's machine reaches Python through
`scripts/lib/interpreter.sh` — executed, `bash "$ROOT/scripts/lib/interpreter.sh" x.py ARGS`, or sourced
for `$MINDER_PY` — which tries the launchers in order and accepts the first that proves it is Python 3.9
or newer. The hooks of `.claude/settings.json` and the scripts under `scripts/scheduler/` call `python3`
themselves: they run in the cloud, where it exists. The `bare-python` rule of the portability gate holds
this boundary.

## Portability

Every shipped script behaves the same on Windows (Git Bash with Python), macOS (bash 3.2) and Linux;
"works on my machine" is never the bar. `scripts/check_portability.py` enforces the constructs that
break one of them — `python3 scripts/check_portability.py --rules` prints each with why it breaks
and what to write instead, so the list lives in the gate, not here. Line endings stay LF through
`.gitattributes`; paths are resolved from the repository root with `pathlib`, never hard-coded.

A finding the gate gets wrong is escaped on its line with `portability-ok: <reason>`, or by a row
with its reason in `scripts/portability-allowlist.txt` — never by narrowing the gate in general. A
gate must see where the work actually happens (Python inside a shell heredoc, a migration) and stay
precise: a rule that produces ten findings for one real one is narrowed, because a noisy gate is
read as no gate.

## Dependencies

Three tiers, chosen by where the code runs:

1. **Standard library only** — anything that runs before dependencies can be installed, or where
   none is guaranteed: migrations, `scripts/sync_engine.sh` and what it calls, the installer, hooks,
   the scripts under `scripts/scheduler/` (a scheduler sandbox guarantees no package), and
   `scripts/verify.py` with its invariant registry. A module these import keeps any third-party
   import lazy, inside the function that needs it (`load_manifest` in `scripts/lib/manifest.py`).
2. **Declared** in `zettelkasten/_system/scripts/requirements.txt` — anything else. A missing
   package fails with a message naming the install command. A package only one optional feature
   needs is imported inside that feature, so a base that never uses it neither needs it nor breaks
   (`cryptography` for the credential store).
3. **External binaries** only behind a probe that reports their absence, with their availability on
   Windows checked before they are relied on.

Nothing installs a declared package for an existing user automatically: the user installs the
requirements, and the roles tick installs its own (`scripts/scheduler/ensure-roles-deps.sh`). A
change that adds a package existing users need therefore says, in the same change, how it reaches
them.

**No provider API keys and no model SDK calls in engine flows.** The engine's model work happens
inside the agent session the user already runs; a direct API call adds a credential the user must
manage and a cost outside their plan.

## A script's header

A script opens with what failure it prevents and why it exists, written for a reader six months
out. The header is the home of the script's rationale: docs point at the script, never restate it,
so the reason cannot drift from the code it explains.

## Fail loudly

- **A gate answers with three exit codes** — `0` green, `1` red, `2` could not run with the reason
  on stderr (the protocol in the header of `scripts/lib/invariants.py`). Anything else — another
  exit, a missing script or dependency, a timeout — is could-not-run. "Could not look" is never
  "clean".
- **An unreadable input is a failure**, never an empty result: a check that parses nothing and
  reports nothing found has hidden the one fact it existed to report.
- **One meaning per value.** A status, an exit code or a probe outcome never covers two cases; a
  `skip` says why it skipped and is never a pass in disguise (the outcomes of
  `scripts/check_update.py` are the model).

## Parse, don't grep

A check reads structure — YAML, a Markdown table, a Python syntax tree, JSON — and never matches a
substring or one serialisation of a fact, because the next harmless reformatting breaks it or, worse,
lets a real defect through. A gate imports the parser the code under check uses, so the two cannot
disagree about what the file says: `scripts/lib/manifest.py` is the one reader of the manifest,
`scripts/lib/landing.py` is the one judge of whether an engine file in a clone holds the owner's text —
what lands, and what `scripts/retire_paths.py` may remove — and every tool asks them.

## Ownership decisions

`scripts/lib/ownership.py` is the one home of "is this name or path the engine's or the owner's":
which environment variables the engine owns, which spans of a text are names the owner chose, which
harness entries the engine ever shipped, which paths are the owner's to write, and whether a token
names something the engine owns. Every consumer imports it; none restates it, because a rule kept in
several files drifts even while tests hold the copies equal. Ownership is decided by provenance —
did the engine ship this? — never by shape, suffix or whether git tracks it.

When a name could be either, it is the owner's. Renaming or removing something of theirs breaks, in
silence, the one place they would look for their own files; leaving one of ours alone leaves a stale
word that a later change can still fix.

## Guards

- **A guard is not disarmable by what it guards.** Its input is not writable by the step it polices,
  and a limit is not declared in the file it limits: the migration-coverage gate keeps its ceiling
  as a constant in `scripts/check_migration_coverage.py`, not in the allowlist it caps. Ask of every
  guard which documented step turns it off.
- **Every exemption is where the guarded thing will sit.** An allowlist row names its reason; an
  exempt directory is audited like the code it exempts.
- **A guard's heuristic nominates; its write needs proof**
  (`dev/principles.md → Detect by signature, write only on proof`).
- **The remedy follows restorability.** The question is "can this be put back exactly?", not "whose
  is it?". If not, report and leave; destroying is never the remedy.
- **Deletion moves before it removes**: to a backup first, reporting what was kept and why. A file
  written through must not be a symlink unless that is the intent, keeps its mode, and is never one
  carrying uncommitted work. Writes are atomic: a temporary name, then a rename
  (`write_bytes_atomic` in `scripts/lib/portable.py`).
- **A lock or staging name carries a per-run token.** A process id is reused and identifies nothing;
  a run releases only what it took.
- **A bulk rewrite runs as a dry run first**, with an inventory read beside the diff, a never-touch
  list derived from the contracts (matchers, retired paths, append-only logs, the credential store,
  `zettelkasten/_sources/`), an existing destination treated as a conflict, and code and prose
  rewritten in separate modes — a token inside a matcher, a schema enum or quoted speech is not the
  same occurrence as the token in a sentence.
- **A scanner decodes what it cannot read as bytes with replacement**; refusing an undecodable file
  is a bypass. A value too short to scan for is stated as the floor.

## Instrumentation

Telemetry is best effort: it never blocks or alters the work it measures, it exits `0`, it is
written on every exit path, and its going quiet is watched by something that reads it (the tick
telemetry recorder, `scripts/scheduler/record_tick_telemetry.py`, is watched by the lint skill's
tick backstop). A mandatory field on a cheap path is how instrumentation starts degrading the work.

What a later decision will need is written at the time of the act, into the artefact, where rebase
and squash cannot remove it: history cannot be given information it never carried. A scheduler
delivery declares the base it was built on in its own commit (`scripts/lib/tick_identity.py`) for
exactly this reason.

## A check that can fail

Every check ships with a test that plants the defect and sees the check turn red, and with a sibling
that feeds it an unusual but legitimate shape and sees it accept. A gate's row in
`scripts/lib/invariants.py` names that red test. How a test is made to prove anything is
`dev/verification.md`.
