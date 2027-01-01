# Person Profile Template

The one person profile template. `people_core.py create` writes a profile from the
first `markdown` block below and from nothing else (`_system/docs/people.md → Profile template`).
ID format — `_system/docs/people.md → Person id`.

Placeholders are filled by the core: `{id}`, `{name}`, `{role}`, `{org}`, `{role_line}`,
`{origin}`, `{is_sensitive}`, `{context}`, `{day}` — the day (UTC) of the decision
that makes the profile. An empty `role` or `org` drops every line
carrying that placeholder, the tag included.

Privacy trio: `origin` inherits from the record the person was born from (work
meeting → `work`; personal capture → `personal`). `audience_tags` is always `[]` —
even a public colleague's profile aggregates owner-side context that is not
re-shared without explicit widening. `is_sensitive: true` on a profile carrying
health, legal or personal-risk context. See
`_system/docs/formats.md → Privacy Trio` and
`_system/registries/AUDIENCES.md`.

```markdown
---
id: {id}
layer: person
name: "{name}"
role: {role}
org: {org}
aliases: []
created: {day}
modified: {day}
origin: {origin}
audience_tags: []
is_sensitive: {is_sensitive}
tags:
  - person/{id}
  - org/{org}
  - role/{role}
---

# {name}

**Role:** {role_line}

## Контекст

{context}

## Мои наблюдения

_(заполняется вручную)_

## Упоминания

```
