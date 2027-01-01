# Runtimes

Owns: the runtime facts the canon cites; how each was proven; the probe that re-proves it.

The engine runs inside agent runtimes it does not own — Claude Code and Codex. How a runtime loads
instruction files, finds skills or runs repository hooks can change in any release of that runtime
while the engine stays the same, so every such fact the canon relies on is a row here, stamped with how
it was proven — `LIVE`, `DOCS` or `INFERENCE`, in the forms `dev/writing.md → Stamps` defines.

A change that relies on a row re-runs its probe and restamps it (`dev/verification.md → Probes`). A
runtime the engine adds is added here first (`dev/extending.md → A runtime`). Each row's id names the
fact in the maintainer's stored probe outputs, one file per run and date.

## Which runtimes are wired

An `installed` runtime is wired by `bash integrations/claude-code/install.sh`, Codex only after the person
has said yes (`--with codex`; `docs/privacy.md → Codex`); a `documented` one the user wires by hand from
this table. The rows come from the installer's own table, so the page and the
wiring cannot disagree.

<!-- BEGIN GENERATED: runtimes from scripts/install/tables.py — `python3 scripts/check_runtimes.py --write` -->
| runtime | status | user instructions | home | user skills | follows `@` imports | project instructions |
|---|---|---|---|---|---|---|
| claude-code | installed | `~/.claude/CLAUDE.md` | CLAUDE_HOME, else CLAUDE_CONFIG_DIR, else ~/.claude | `~/.claude/skills/` | yes | no limit known |
| codex | installed | `~/.codex/AGENTS.md` | CODEX_HOME, else ~/.codex | `~/.codex/skills/` | no | first 32768 bytes |
<!-- END GENERATED: runtimes -->

## How the probes run

Every probe runs against a synthetic git repository created for it under the system temp directory,
holding only the files the row names and a distinct token in each — never inside a real clone, and
never below `$HOME`. With project settings only (`--setting-sources project,local`) and a working
directory under `$HOME`, Claude Code walks up to `~/.claude/CLAUDE.md` and loads it as a project
file, which counts as a CLAUDE-family file above the clone and changes the result of every loading
probe.

| Probe | Command, run in the fixture | Read |
|---|---|---|
| `claude-load` | `claude -p "<question>" --setting-sources project,local --strict-mcp-config --no-session-persistence --tools "" --output-format json < /dev/null` | the question asks for every loaded instruction file quoted with its loader header; the header names the path and its kind |
| `claude-tokens` | the `claude-load` command | the question asks yes or no per planted token, with one token planted nowhere, which must answer no |
| `codex-prompt` | `HOME=<temp dir> CODEX_HOME=<temp dir> codex debug prompt-input "hi" < /dev/null` | the assembled prompt, searched for each planted token; no model call |
| `codex-subagent` | `codex exec --ignore-user-config --ephemeral -s read-only --json "<question>" < /dev/null`, signed in: a model call | the `spawn_agent` item in the event stream, and the token in the answer |
| `skills-listing` | Claude Code: the `claude-load` command with tools on, asking for the skills it can invoke; Codex: the `codex-prompt` command | a skill planted under each candidate directory, its name a token |

A row that needs a user layer runs Claude Code with `CLAUDE_CONFIG_DIR` set to a temp directory, so the
machine's own configuration is neither read nor written.

## Claude Code — instruction files

| id | Fact | Stamp | Fixture |
|---|---|---|---|
| F1 | Claude Code loads `AGENTS.md` through its built-in plugin `cc-plugin-agents-md`, whose default mode reads it only when no CLAUDE.md, `.claude/CLAUDE.md` or CLAUDE.local.md sits in the working directory or any ancestor; with one present, only the CLAUDE file loads. The user file in the config home (`~/.claude/CLAUDE.md`, or the one under `CLAUDE_CONFIG_DIR`) does not count | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens` without a user layer; `INFERENCE` for the user file — observed on Claude Code 2.1.300 on 2026-10-15 with `claude-load`; refuted by a session with a CLAUDE.md in the temp config home that does not load a root `AGENTS.md` | `AGENTS.md` beside CLAUDE.md; beside `.claude/CLAUDE.md`; below a directory holding CLAUDE.md; alone — each with and without a user layer |
| F1v | Claude Code reads `AGENTS.md` by itself from version 2.1.277 on; before 2.1.281 not in every session (Amazon Bedrock, telemetry off). It does not where the built-in plugin is disabled, and in some cases not in the first session after an upgrade from 2.1.276 or older | `DOCS 2026-12-29` | — |
| N1 | .claude/AGENTS.md, with no CLAUDE-family file, is read by Claude Code as project instructions; Codex does not read it | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens`; `LIVE codex-cli 0.180.0, 2026-12-30, codex-prompt` | .claude/AGENTS.md alone |
| F2 | Reading both files (the plugin option `instructionFiles` set to `claude-md-and-agents-md`) is honoured only from user settings, `--settings` or managed settings; the same option in a project's `.claude/settings.json` has no effect | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens` for `--settings` and the project file; `INFERENCE` for user and managed settings — observed on Claude Code 2.1.300 on 2026-10-15; refuted by the option in user settings leaving one file unread | `AGENTS.md` beside CLAUDE.md, the option once through `--settings` and once in `.claude/settings.json` |
| F2v | `instructionFiles` takes four values: `claude-md-or-agents-md` (the default, row F1), `claude-md-and-agents-md` (both), `claude-md` (never `AGENTS.md`) and `managed-only` (what an organization manages; no project or user file, the one in the config home included). It stands in the user's `settings.json` under `pluginConfigs`, at `cc-plugin-agents-md@builtin` or `agents-md@builtin`, in `options`; before 2.1.285 only the second name is read | `DOCS 2026-12-29` | — |
| F3 | A CLAUDE.md that imports @AGENTS.md loses the import in a session started in a subfolder unless the project has approved external includes; a headless or fresh environment (`claude -p`, a cloud clone) has no such approval | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens` without the approval; `INFERENCE` for the approval — observed on Claude Code 2.1.300 on 2026-10-15 with `claude-load`; refuted by a subfolder session with the approval set that does not load the import | CLAUDE.md importing `AGENTS.md`, run from the root, from a subfolder, and from the subfolder with the approval set in the temp config |
| F4 | An `@` import inside `AGENTS.md` is expanded by Claude Code from the root, and from a subfolder only after the same approval; Codex never expands imports | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens` without the approval; `LIVE codex-cli 0.180.0, 2026-12-30, codex-prompt`; `INFERENCE` for the approval — observed on Claude Code 2.1.300 on 2026-10-15 with `claude-load`; refuted by a subfolder session with the approval set that does not load the import | `AGENTS.md` importing a second file, run from the root and from a subfolder |
| F5 | A root `AGENTS.md` with no CLAUDE-family file above it loads in Claude Code from every subfolder | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens` | `AGENTS.md` alone, run from a subfolder |
| F5c | That `AGENTS.md` survives `/compact` | `INFERENCE` — observed on Claude Code 2.1.296 at design time and not re-run, since it needs an interactive session; refuted by an interactive session that, after `/compact`, cannot quote a token planted in the root `AGENTS.md` | `AGENTS.md` alone, interactive, `/compact`, then the token question |
| F6 | An `AGENTS.md` in the Claude config home is not read. An `AGENTS.md` or .claude/AGENTS.md in an ancestor directory is read as project instructions in a session where no CLAUDE-family file makes the directory a Claude project — and `$HOME` is an ancestor of every clone under it | `INFERENCE` — observed on Claude Code 2.1.300 on 2026-10-15 with `claude-load`; refuted by the same probe giving another answer on the installed version (this covers the config home and an `AGENTS.md` in `$HOME`); `INFERENCE` for .claude/AGENTS.md in `$HOME` — a fixture with that file above a repository loads it, and the plugin's ancestor walk excludes only the user and managed CLAUDE.md; refuted by a session under `$HOME`, with no CLAUDE-family file above it, that does not quote a token planted in `~/.claude/AGENTS.md` | `AGENTS.md` and CLAUDE.md in the temp config home; .claude/AGENTS.md in a directory above a repository |
| N2 | With the fallback active, Claude Code attaches the `AGENTS.md` of a subdirectory when a file below it is read or mentioned | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens`, with the Read tool on | `AGENTS.md` at the root and in a subdirectory, tools on, a read of a file in the subdirectory |
| F43 | Claude Code strips a block-level HTML comment at the top of a CLAUDE.md before injecting it | `LIVE Claude Code 2.1.358, 2026-12-30, claude-tokens` | a CLAUDE.md opening with a three-line comment holding a token; a control token outside it |

## Codex — instruction files

| id | Fact | Stamp | Fixture |
|---|---|---|---|
| F7 | Codex reads the `AGENTS.md` of its home (`$CODEX_HOME`, by default `~/.codex`) whole, outside any budget: one of 57 010 bytes ran. The project chain — `AGENTS.md` from the git root down to the working directory — is capped at 32 768 bytes and cut silently past it, mid-line; a deeper `AGENTS.md` past the cap is dropped | `LIVE codex-cli 0.180.0, 2026-12-29, codex-prompt` | a root `AGENTS.md` of about 40 000 bytes with a token at its end and a small `AGENTS.md` in a subfolder; a 57 010-byte `AGENTS.md` in the temp Codex home |
| F14 | An AGENTS.override.md replaces `AGENTS.md` in its directory, the Codex home included. An empty or blank one replaces nothing in the Codex home; in a repository it leaves `AGENTS.md` unread all the same | `LIVE codex-cli 0.180.0, 2026-12-29, codex-prompt` | both files in a repository's root, and both in the temp Codex home, a token in each; the same with a blank override |

## Skills

| id | Fact | Stamp | Fixture |
|---|---|---|---|
| F9 | In a project, Claude Code discovers skills under `.claude/skills/` and not under .agents/skills/; Codex discovers them under .agents/skills/ and not under `.claude/skills/` | `LIVE Claude Code 2.1.358, 2026-12-30, skills-listing`; `LIVE codex-cli 0.180.0, 2026-12-30, skills-listing` | one skill under each of the two directories |
| F9u | At user level, Claude Code discovers skills under `~/.claude/skills/` | `DOCS 2026-10-11` | — |
| F9c | At user level, Codex discovers skills under `~/.agents/skills/` and the skills/ directory of its home. It follows a symlinked skill folder, lists one target reached from several places once, and passes over a link that leads nowhere | `LIVE codex-cli 0.180.0, 2026-12-29, codex-prompt` | a linked and a real skill in the temp Codex home, a linked one in `~/.agents/skills/` of the temp home, one target linked from both, a dangling link |
| F9d | Claude Code follows a symlinked skill directory and loads entries that resolve to the same target once | `DOCS 2026-10-11` | — |
| F9n | Of two Claude Code skills with one name, the enterprise one runs over the personal one (`~/.claude/skills/`), and the personal one over the project one (`.claude/skills/`); a skill nested in a subdirectory's `.claude/skills/` stays available beside a root skill of its name | `DOCS 2026-10-16` | — |
| F9r | Claude Code loads every file under `~/.claude/rules/` into every session, before project rules | `DOCS 2026-10-11` | — |

## Sub-agents

How a skill that hands work to a sub-agent does it in each runtime. A skill names the Claude Code call
and points here for Codex.

| | Claude Code | Codex |
|---|---|---|
| a general one | `Agent` (or `Task`), `subagent_type: general-purpose`, `run_in_background: false` | `spawn_agent` with `fork_turns: "none"`, the whole task in `message`; then `wait_agent` until it has finished. What it said last is its return value |
| several at once | several calls in one message | one `spawn_agent` each, then wait for all of them; three at most beside the session |
| its model | the session's; `model` names another | the session's; for a step that asks for `sonnet`, a lighter `model` from `list_agent_models`, or none named |
| an agent of `.claude/agents/` | `subagent_type: <its name>` | there are none: a general one whose `message` opens with the body of that file, word for word |

| id | Fact | Stamp | Fixture |
|---|---|---|---|
| S1 | Codex starts a sub-agent with `spawn_agent` (`task_name`, `message`, `fork_turns`, `model`, `reasoning_effort`), takes its answer through `wait_agent`, and has no parameter for an agent type. Another model needs `fork_turns: "none"` | `LIVE codex-cli 0.180.0, 2026-12-30, codex-subagent` | an empty repository; a live session is asked for its sub-agent tools and to start one that answers with a token |

## What only Claude Code has

Every skill is linked for both runtimes. These parts of the engine are Claude Code's alone:

- **the scheduler and its hooks** (row H1): the ticks run in Claude Code; from Codex their skills are
  started by hand;
- **the thinker of a lens**: `lens_think.py` calls `claude -p`, so in Codex `/minder:mem:agent-lens` needs
  that program, signed in;
- **the model a skill names in its header**: Codex answers with the session's own.

Codex works in a sandbox: by default a session outside the clone cannot write to the base, and no session
reaches the network or `.git` without the user's approval. A skill that saves, commits or pushes asks
for it there.

## Hooks in a cloud run

| id | Fact | Stamp | Fixture |
|---|---|---|---|
| H1 | A scheduled cloud run, which starts from a fresh clone, runs the hooks the repository registers in `.claude/settings.json`, while the repository's `permissions.allow` is not applied there | `INFERENCE` — the roles tick hung for about thirteen hours a run on a tool-permission prompt until `.claude/hooks/approve_role_artifact.py` was registered, and has finished within minutes since, with no other change between; refuted by a cloud tick in which a registered hook does not fire, or in which an action the allow-list names proceeds without a prompt and without a hook | — |
