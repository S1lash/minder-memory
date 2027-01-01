# The author canon

Owns: where to start for a change; how a rule enters, moves within and leaves this canon; how a clone that is not the maintainer's treats this canon.

Not here → how text an agent follows is written: `dev/writing.md`.
Not here → how a change is judged: `dev/review.md`.
Not here → what moves with a change, per part kind: `dev/closure.md`.

`dev/` is everything an agent needs to know about authoring this engine: what the repository is, how a
change travels to every user, how engine work is done here and what done means. Each file answers one
question. Before changing an engine path, find your rows below and read what they name; a change that
matches two rows reads both. In a user's clone no engine path is changed, so no row applies there: read
In a clone that is not the maintainer's (below). An invoking cycle skill, where one is used, supplies the stages of the
work; `dev/` supplies this repository's content for each stage.

## The router

review: none — a catalog that sends a change to its rows; the rules live in the files it names.

### By what you are doing

| What you are doing | Read |
|---|---|
| A new skill | `dev/consistency.md`, `dev/skills.md`, `dev/extending.md → Skill`, `dev/users.md → New features reach every user`, `dev/verification.md`, `dev/closure.md`, `dev/writing.md` |
| Changing a skill | `dev/skills.md`, `dev/users.md`, `dev/verification.md`, `dev/closure.md → Every caller of a changed contract`, `dev/writing.md` |
| A script or a check | `dev/consistency.md`, `dev/scripts.md`, `dev/verification.md`, `dev/closure.md` |
| A dependency | `dev/scripts.md`, `dev/users.md → The old text runs the crossing update` |
| A migration, or anything a user's clone must receive | `dev/users.md`, `dev/verification.md → Lenses`, `dev/closure.md` |
| The manifest, a seed or a template | `dev/closure.md → Templates and their live siblings`, `dev/release.md`, `dev/users.md` |
| Moving, renaming or deleting a shipped path | `dev/extending.md → Moving or renaming a shipped path`, `dev/users.md → Published interfaces and forwarders`, `dev/map.md → Consumers outside the code`, `dev/closure.md → Grep of an old name` |
| A global-core file — edited in a worktree, because the installed links point at the main checkout | `dev/writing.md → Universal floor or owner calibration`, `dev/writing.md → Hot text`, `dev/extending.md → Global-core file`, `dev/users.md → The host-harness lens` |
| A registry or a row | `dev/registries.md`, `dev/extending.md → Registry` |
| A lens | `dev/extending.md → Lens`, `dev/registries.md` |
| An inbox source | `dev/extending.md → An inbox source`, `dev/registries.md` |
| The installer, machine wiring or `scripts/lib/ownership.py` | `dev/map.md → Machine wiring as built`, `dev/users.md → Migrations and machine wiring`, `dev/users.md → The host-harness lens`, `dev/scripts.md` |
| A doc or a canon file | `dev/writing.md`, `dev/closure.md`; for `dev/` itself, the row below |
| A scheduler tick, a role kind or a hook | `dev/skills.md`, `dev/map.md → The tick list`, `dev/users.md → What a run needs from outside the repository`, `dev/principles.md → Hooks accelerate, scripts enforce` |
| A new runtime | `dev/extending.md → A runtime`, `docs/runtimes.md`, `dev/writing.md → Stamps` |
| Secrets, credentials or a privacy-bearing change | `dev/scripts.md`, `docs/privacy.md`, the privacy-trio section of `zettelkasten/_system/docs/formats.md`, `dev/verification.md → Lenses` |
| Fixing a reported defect or diagnosing a run | `dev/diagnosis.md`, `dev/verification.md → Red-green`, `dev/users.md → Repairing what a defect left behind` |
| An incident in the owner's base | `dev/diagnosis.md → Incidents in the owner's base` |
| A release | `dev/release.md`, `dev/users.md` |
| Reviewing a change | `dev/review.md` |
| Handling a user's contribution | `dev/review.md`, `dev/model.md → An engine defect in a user's clone` |
| Changing `dev/` itself | How this canon changes (below), `dev/writing.md` |
| A request to change owner data from an engine session | not an engine change: the owning skill, named in the owner-data section of `AGENTS.md` |

### By the kind of part you touch

Every kind in `dev/map.md → Part kinds` has its recipe in `dev/extending.md` and its row in
`dev/closure.md → What moves, per part kind`. What to read beyond those two:

| kind | Read |
|---|---|
| Entry file | `dev/writing.md → Hot text` |
| Author canon | How this canon changes (below) |
| Contract doc | `dev/writing.md`, `dev/users.md` |
| Global-core file | `dev/writing.md → Universal floor or owner calibration`, `dev/users.md → The host-harness lens` |
| Skill | `dev/skills.md`, `dev/consistency.md` |
| Role frame | `dev/skills.md`, `dev/principles.md → Unattended runs change neither the engine nor the machine` |
| Hook | `dev/principles.md → Hooks accelerate, scripts enforce` |
| Tick | `dev/map.md → The tick list`, `dev/users.md → What a run needs from outside the repository` |
| Migration | `dev/users.md → Migration and its test` |
| Engine script | `dev/scripts.md` |
| Installer | `dev/map.md → Machine wiring as built`, `dev/users.md → The host-harness lens` |
| Pipeline script | `dev/scripts.md` |
| Registry | `dev/registries.md` |
| Lens | `dev/registries.md` |
| Owner-data seed | `dev/closure.md → Templates and their live siblings`, `dev/release.md` |
| Base scaffolding | `dev/writing.md → No personal names or owner utterances` |
| Quick reference | `dev/writing.md` |
| User doc | `dev/writing.md → Language per class`, `dev/writing.md → What the engine tells a user is true about this run` |
| External integration | `dev/users.md → Published interfaces and forwarders` |
| Repository meta | `dev/release.md` |

## How this canon changes

### Who changes it

This canon changes only in the maintainer's repository, through a change the maintainer merges.
Unattended runs never write here: `dev/` lies outside every unattended write zone, and
`python3 scripts/check_canon.py` checks that against the zones' own definitions. Each file answers the
one question its `Owns:` line names; that line is a border the other files do not cross, and the file
each Not here line names claims that question back.

### What enters

The test is `dev/writing.md → What enters canon, and where the reasoning goes`: would the next engine
session, with this canon, the code and the same access, get it wrong or waste work without the rule? The
evidence is one of:

- the maintainer stated or corrected how engine work is done;
- a defect reached, or would have reached, a user or the owner's base, and the rule would have prevented
  it;
- a second, independent piece of work met the same trap.

A single case with neither of the first two signs is parked, not written (below), and enters on its
second independent case. Effort, novelty, "I did not know" and anything one search would find are not
evidence.

### Where it goes

- A fact about one part — a script's trap, a skill's edge case — lives in that part: its header, its
  section.
- A rule about a class of parts, or about how engine work is done, lives in the file whose question it
  answers. When two files fit, the narrower one holds it and names its parent.
- Inside a file the section is the home: rewrite the section to what is true now.

### What a rule carries

Its scope, the imperative, the question that decides a case its author did not foresee, and the failure
it prevents (`dev/writing.md → Rules that get followed`); its parent in `dev/principles.md`; and its
carrier, decided in the same change — a check in `python3 scripts/verify.py` when the condition is a fact
a script can read, a check in `dev/review.md` when it needs judgement, both when a mechanical signal can
nominate the cases judgement then decides. Every rule section is asked by at least one check in
`dev/review.md`, or says `review: none — <reason>`; a file that holds no rule says so once, with that
line before its first `##` heading.

### Changing, moving, retiring

- **Change.** Rewrite in place. The maintainer's later word replaces the earlier one in the same change;
  a change that meets a decision trigger gets its entry in `dev/decisions.md`.
- **Move.** The old place is deleted whole. Inbound pointers, the router, both sides of `Owns:` and
  Not here, and the `dev/review.md` check move in the same change; a search for the old heading and
  for the rule's distinctive phrase returns nothing.
- **Retire** when its subject is gone, its removal condition holds, or a mechanism now enforces it. A rule
  absorbed by a mechanism leaves behind the command and the failure it prevents, never the steps the code
  performs. The change names the absorbing home or the reason, and the review check leaves with the rule.
- **A new file** answers a question no file owns and that coming work will ask. The router, the map,
  `dev/review.md`, the neighbours' Not here lines and a `dev/decisions.md` entry land with it; the
  same holds for merging or retiring a file.

### The closing question

Every engine change answers "what must the next engine session not rediscover?" in its `Engine canon:`
line (`dev/closure.md → The change description`). The answer covers what the session learned, what the
maintainer said that this canon does not hold or says differently, the lessons of any design record the
change closes, and durable entries in the runtime's private memory for this repository — each moves to
its home by object and leaves the private store; a preference of the person rather than a rule of the
engine goes to their own base (`dev/writing.md → Universal floor or owner calibration`).

### Volatile facts

A claim about something the engine does not own carries a stamp (`dev/writing.md → Stamps`); a change
that relies on it re-runs its probe.

## The maintainer's side of this canon

Applies in the maintainer role.

review: none — the strict review it calls for is the procedure of `dev/review.md`, which the review skill runs on every self-canon change; parked lessons are asked by `canon-change`.

- **Parked lessons** live in `maintainer/lessons.md`: the case, where, when, and the sign it lacks. A
  closing question that meets a parked case searches there first — a hit is the second independent case
  and promotes it. The entry leaves the file when it is promoted or found false.
- **A change to this canon is a self-canon change** — a change to `dev/`, to the Authorship section of
  `AGENTS.md`, to `dev/review.md`, to the review skill or to an invariant of `verify`, or one whose
  weakening print is not empty. The maintainer's review skill judges it in strict mode: the canon is read
  from the base the change merges into, so no change lowers the bar it is judged by; scope covers each
  touched file and the files its `Owns:` and Not here lines name; a second model reviews it when one is
  available, and "not run" is named when none is; the change description names every check, rule, router
  row or recipe line it removes or weakens; the maintainer reads the whole diff.
- Maintainer-only work — design records, CI, the behavioural suite — is routed by
  `maintainer/MAINTAINER.md`, never by a shipped file.

## In a clone that is not the maintainer's

review: none — it governs a clone where no engine review runs; `python3 scripts/check_update.py` reports a `dev/` file that differs from upstream.

This canon is upstream's. A user's agent reads it to understand the engine, and follows it. It
does not edit `dev/` — or any engine path: a file with local commits stops receiving the engine's fixes, because
`/minder:mem:update` asks about it and `scripts/sync_engine.sh` keeps it and names it, on every update. A rule the user wants for their own sessions lives in their own
instructions — `AGENTS.local.md` — outside the engine paths. A defect in this canon, like any engine
defect met here, becomes a contribution note, never an edit (`dev/model.md → An engine defect in a user's clone`);
a contributor edits `dev/` only in a fork of the public release, never in the clone that holds a base.
In that fork — the contributor's role of `AGENTS.md → 1. Which clone this is` — this canon binds as it does in
the maintainer's clone, and a change to it reaches the maintainer as a pull request. After
an update, `python3 scripts/check_update.py` runs this canon's checks and reports any file in `dev/` that
differs from upstream.
