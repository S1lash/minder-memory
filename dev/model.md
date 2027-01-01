# The model

Owns: what this repository is; the clone roles; an engine defect met in a user's clone; the places the engine runs; how a change travels from an edit to every user; what belongs in the engine; where generated artefacts go.

Not here → the update contract: `dev/users.md`.
Not here → versioning and the release: `dev/release.md`.
Not here → what is where: `dev/map.md`.

## What this repository is

review: none — a description of the tree; which path is which is the manifest's, read through `scripts/lib/manifest.py`.

Two things side by side in one tree. The **engine** — skills, scripts, contract documents, integration
tooling and this canon — is authored here and shipped to every user. The **owner's base** under
`zettelkasten/` — records, knowledge notes, the constitution, registries, hubs — belongs to the person
whose clone this is and is written only through the engine's skills. `.engine-manifest.yml` decides which
path is which, and `scripts/lib/manifest.py` is its one reader; every tool that needs the answer asks it.

## Clone roles

review: none — a catalog of the clone roles that exist; the duties of each are stated in the first section of `AGENTS.md`.

| Role | What it is | What the agent does there |
|---|---|---|
| Maintainer | the source repository the engine is authored in; also the maintainer's own live base | changes engine paths, proves them on this base, releases |
| User | a clone of the skeleton; its owner is the user | keeps the engine updated, writes owner data through skills, never edits an engine path, and routes an engine defect upstream as a contribution note |
| Contributor's fork | a copy of the public release made to change the engine; the person says so, or `AGENTS.local.md` does | changes engine paths under the rules of `dev/` and offers the change as a pull request; no machine wiring, no pipeline skill |
| Unattended run | a scheduled tick or a role subagent, in the maintainer's or a user's clone | runs its procedure, surfaces judgement to CLARIFICATIONS, never edits engine paths or machine wiring |

The maintainer's clone is recognised by a tracked directory the manifest excludes, so every worktree of the
source has it and no released clone does; `AGENTS.md` states the test in its first section. That test
reads the tree, never a remote: a fresh clone may not have its remotes yet. A fork that keeps
that directory is its own maintainer, correctly. A fork of the public release holds the same files as a new
user's clone, so there the person's word decides — unless somebody's records are in it: then it is a user's
clone.

The maintainer's clone is three things at once — the source, a real owner's live base where every change
first runs for real, and a test bench. It is one shape among many and an unusual one, never the shape a
change is judged by alone.

## The places the engine runs

review: none — a catalog of what exists; `users-first` asks a change of each place.

- the maintainer's repository;
- the skeleton — the public repository users clone, assembled from the manifest by
  `scripts/release_engine.py`: engine paths and seeds, no owner data;
- users' clones, on Windows (Git Bash), macOS and Linux;
- several devices of one user: the one that runs the update, and others that only pull the owner's own
  repository through `/minder:mem:sync-data` and receive the engine files with it;
- scheduled ticks — in a cloud sandbox that starts from a fresh clone on every run, or on a local machine
  (`docs/scheduling.md`);
- role subagents, which the roles tick spawns one per due role;
- the user's own harness — the installer writes the global core and skill discovery into a runtime's user
  home, beside whatever the user already keeps there.

## How a change travels

1. An edit on a branch, in a worktree of the maintainer's repository.
2. Proven (`dev/verification.md`), judged (`dev/review.md`), closed (`dev/closure.md`).
3. Merged into `main` on the maintainer's word.
4. Run for real on the maintainer's base: the scheduled routines run from `main`. The maintainer's clone
   is upstream and does not update from itself, so its machine wiring and the effect of any migration it
   ships are brought there on purpose (`dev/users.md → For me and for users`).
5. Released to the skeleton (`dev/release.md`).
6. Received by each user through `/minder:mem:update` or `scripts/sync_engine.sh`
   (`dev/users.md → The update contract`).
7. Carried to the user's other devices and to their cloud ticks through the user's own repository.

Every change travels two channels — the maintainer's own instance and users' clones — and two entry paths
on the user's side — the skill and the script. A behaviour placed where only one of them runs reaches
only part of the fleet.

## What done means

review: none — a definition the closure and release checks apply; a single change is asked by `done`, a release by the `release-` checks.

A change is done end to end when it is merged; proven on the maintainer's base by a real run of what it
touches — a real routine run for anything a scheduler drives; released; and received by a user's update
from every supported release with nothing left to do by hand, `python3 scripts/check_update.py` reporting
the clone healthy. Until then it is in progress, whatever state its branch is in. When a single change is
finished is `dev/closure.md`.

## What belongs in the engine

A request made in the maintainer's repository can mean three different things, and the home differs:

- **The engine** — it benefits every user's base, or it needs the engine's internals. It is an engine path
  in the manifest and ships to everyone.
- **An extension for this owner only** — it lives outside the shipped set (release is deny-by-default,
  so a path the manifest does not ship stays in this clone), or in the owner's own harness.
- **A separate project** — its own repository, meeting the engine at a published interface; a collector
  that produces inbox files is the shape, with the inbox file format as the contract.

When the request does not say which, ask. An optional extra does not ship to every user by default.

## Where generated artefacts go

- **Owner data** — into the base, through the skill that owns that path.
- **A generated view** — derived from owner data, regenerable at any time, written by the skill that owns
  the view.
- **An outbound artefact** — something made for a person to take away, such as an export or a rendering:
  outside the tracked tree unless the owner names a place, and honouring the privacy fields of whatever
  it carries. A generated file left in the tracked tree is committed by every save and pulled by every
  device.

## An engine defect in a user's clone

review: none — guidance to a user's clone, where no engine review runs; the contribution itself is judged by every check.

An agent in a user's clone that meets an engine defect — or is asked to change the engine — reports it
and never fixes it there: not in place, not on a branch of the live base, not as a new test. An
engine file changed there stops receiving the engine's fixes, and where a local scheduler runs ticks in that clone, each tick
moves it back onto `main` (`scripts/scheduler/pin-main.sh`); a cloud routine works in its own fresh
clone. Instead the agent:

- drafts a contribution note in `upstream-notes/` — owner space, which no update, release or tick
  touches — for the user to read and forward; what the note holds, and what it never holds, is
  `docs/upstream-sync.md → While an engine fix is pending`;
- tells the user what to do while the fix is pending, as the same section describes — never an engine
  edit.

The engine change itself is made in a contributor's fork, never in the clone that holds a
base: change engine paths only, run the gates, and open a pull request as `CONTRIBUTING.md` describes.
How a clone that is not the maintainer's treats this canon is `dev/README.md → In a clone that is not the maintainer's`.
