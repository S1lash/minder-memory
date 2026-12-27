# Person Profile Template

The one person profile template. `people_core.py create` writes a profile from the
first `markdown` block below and from nothing else (SYSTEM_CONFIG → Profile template).
ID format — SYSTEM_CONFIG → People Lifecycle.

Placeholders are filled by the core: `{id}`, `{name}`, `{role}`, `{org}`, `{role_line}`,
`{origin}`, `{is_sensitive}`, `{context}`. An empty `role` or `org` drops every line
carrying that placeholder, the tag included.

Privacy trio: `origin` inherits from the record the person was born from (work
meeting → `work`; personal capture → `personal`). `audience_tags` is always `[]` —
even a public colleague's profile aggregates owner-side context that is not
re-shared without explicit widening. `is_sensitive: true` on a profile carrying
health, legal or personal-risk context. See SYSTEM_CONFIG → Privacy Trio and
`_system/registries/AUDIENCES.md`.

```markdown
---
id: {id}
name: "{name}"
role: {role}
org: {org}
aliases: []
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
