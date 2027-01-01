# Release

Owns: versioning and the release; the release procedure; the seed contract at release; what users are told about a release.

Not here → the update contract: `dev/users.md`.
Not here → how to prove a change works: `dev/verification.md`.
Not here → how a change is judged: `dev/review.md`.

Applies in the maintainer role.

A release is the one moment the engine reaches every user at once, and the last moment a defect in
it is cheap. The machine-specific half of the procedure — the identities of the source and the
skeleton, where the skeleton clone lives, the branch and pull-request steps — is
`maintainer/MAINTAINER.md → Release — the local details`.

## Before building

- **List what changed since the last release**, and open the result each change's `Proof:` line names
  (`dev/closure.md → The change description`). The owner's base meets every change before any user does:
  for anything a tick executes, a real scheduled run on it stands beside that result. A change without
  the line, or with a part it calls `unproven`, is either proven now or named in the release as unproven.
- **Fetch, and name the `main` commit** the release is built from. A stale local `main` releases
  someone else's state.
- **`python3 scripts/verify.py` is green** on that commit, run in full, not `--fast`.

## Versions

- `integrations/VERSION` follows semantic versioning. A change to a skill's contract moves it; a
  change that needs users to do more than receive new files ships a migration (`dev/users.md`).
- **A published version number is never reused.** Users and their agents identify what they hold by
  the number; two contents under one number make every report about that version ambiguous. A fix
  after publishing is the next patch; when another release lands first, the waiting change is
  renumbered, never merged into the published number.

## Build and publish

1. **Build to an empty target**: `python3 scripts/release_engine.py --target <empty directory>`. It
   refuses a non-empty target and never prunes; it runs every gate the invariant registry marks for
   the release over the source before copying and over the assembled tree after, and aborts on any
   row that is red or could not run. It turns the entries of `.claude/skills/` and `.agents/skills/` into real files, and refuses
   to assemble anything under `maintainer/`.
2. **Compare with the skeleton**: the same command with `--publish <skeleton clone>` lists every file
   that is new, changed or leaves, and writes nothing outside the target. A path the engine no longer
   ships is declared under `retired:`, so it also leaves every user's clone; an undeclared one stops the
   step.
3. **Prove the release from a user's side** before publishing: update clones that hold the previous
   release and the oldest supported one, with `HOME` isolated, and search the assembled tree for what
   each change meant to add or remove (`dev/verification.md`).
4. **Publish**: the command of step 2 with `--push` puts the assembled tree, path for path, on a release
   branch of the skeleton, and a pull request brings it into the skeleton's `main`. The identity of the
   source and the skeleton is checked in this step only; building, dry runs and gates never check it, so
   a fork builds and tests exactly as the maintainer does.

Nothing reaches the skeleton by hand-copying a file: a file the release did not assemble is a file
no gate has seen.

## The seed contract at release

The header comment above `template:` in `.engine-manifest.yml` is the contract's source, enforced
by `scripts/check_seed_contract.py`. At release it means:

- `template:` strips the `.template` segment from a strip-seed's name, so a file whose name must
  survive ships under `engine:` (`zettelkasten/_sources/inbox/describe-me/PROFILE.template.md`);
- the role agent ships as its single-file entry, so an owner's own agents beside it never ship;
- every shipped starter file meets the promise its README makes, asserted on the assembled tree;
- every deleted shipped path is declared under `retired:` (`scripts/check_retirements.py`).

## What users are told

- **`docs/CHANGELOG.md`** describes the release in plain English for a user who knows no engine
  vocabulary, in the present tense, with a separate part for anything that changes outside the
  clone (a host harness, a scheduler routine, the user's global files) (`dev/writing.md`).
- **The announcement has two parts**: a short text for the person, in their language, and a prompt
  they hand to their own agent, which carries out whatever the release needs from them.
- **Scheduler routines.** Compare each of the owner's own routines with the prompts this release
  ships, and list the routines a user must replace or create; a routine lives on the user's
  scheduler, where no update reaches it.
