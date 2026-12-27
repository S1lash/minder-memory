---
id: minder-mem-person-add-skill
title: 'Skill: /minder:mem:person:add'
type: skill
created: 2026-09-16
modified: '2026-09-16'
tags:
- type/skill
- topic/people
---

# /minder:mem:person:add

Pointer card. The full flow lives in the installed skill, not here.

## Sources of truth

- **Flow and the model specification M1–M5:**
  `~/.claude/skills/minder-mem-person-add/SKILL.md` (after `install.sh`) →
  `## Model specification` is the one home of the people judgments that
  [[minder-mem-process]], `/minder:mem:lint` and
  `/minder:mem:resolve-clarifications` apply.
- **The lifecycle it enters:** `_system/docs/SYSTEM_CONFIG.md` →
  `## People Lifecycle`.
- **What writes:** `_system/scripts/people_core.py` (`create`, `attach`), under
  `.resolve.lock`.
- **Full orientation card:** [[CLAUDE_MINDER_MEMORY]].

## What it does (one paragraph)

Adds a person from what the base already heard about them. Finds the unrecognised
mentions of the name, shows each with date, note and quote, and asks which are
this person. Drafts the profile only from those quotes, takes corrections, and
creates the person through the core; then offers the other open mentions that may
be the same person and links the ones the owner confirms. Refuses while any
pipeline runs, holds `.resolve.lock` only around the writes, and adds no one who
has no mentions in the base.

## When to use

- «Добавь Сашу-прораба» — someone the owner talks about who is not a person in
  the base yet.
- A `person-create` answer in resolve, when the owner wants the person made now.

## When NOT to use

- Linking a mention to a person who already exists, dismissing one, splitting a
  probable person in two — a `person-cluster` item in
  `/minder:mem:resolve-clarifications`.
- Removing a person — Class I `forget` there.
- Hand-adding a row to `PEOPLE.md`: a row with no creation behind it is caught as
  `registry-row-without-provenance`.

This card carries no flow detail of its own.
