# Living beside another setup

This page is for you if your computer already has agent instructions of its own: your rules in
`~/.claude/CLAUDE.md`, a set of shared skills, or a program that manages both. It says what
Minder Memory puts there, what it promises about the rest, and what it needs from you. Your agent can
follow it as it stands.

Below, `~/.claude` stands for the Claude Code home: `CLAUDE_HOME` if that is set, else
`CLAUDE_CONFIG_DIR`, else `~/.claude`; `~/.codex` stands for the Codex home, `CODEX_HOME` if that is
set, else `~/.codex`. An agent without a home is not wired, Codex is wired only after you say yes, and the
installer never creates `~/.codex`;
it creates `~/.claude` only where there is no Codex home to wire either. Which agents are wired, and
which you wire yourself, is `docs/runtimes.md → Which runtimes are wired`.

## What it adds

| Where | What |
|---|---|
| `~/.claude/CLAUDE.md` | one block, from `<!-- MINDER-MEMORY BEGIN — managed by install.sh, do not edit by hand -->` to `<!-- MINDER-MEMORY END -->`. It names the folder of your notes on the line `**Minder Memory base:**`, imports the files of the next row and holds nothing else |
| `~/.claude/minder-memory/` | the files every session reads: when to search your notes, when to capture a principle, how to present a result, how to weigh one, and your own principles; and `.wiring.json`, the installer's record |
| `~/.claude/skills/minder-mem-*` | one entry per skill |
| `~/.claude/agents/minder-mem-role.md` | the agent that runs a role |
| `~/.claude/.minder-memory-backup-*` | files of yours that stood in one of these places |
| `~/.codex/AGENTS.md` | one block between the same two markers. Codex follows no imports, so it holds the text itself: the line that names the base, the files above and your core principles (`docs/privacy.md → Codex`) |
| `~/.codex/skills/minder-mem-*` | every skill, as for Claude Code |
| `~/.codex/minder-memory/.wiring.json` | the installer's record for this home |
| `~/.codex/.minder-memory-backup-*` | your `AGENTS.md` as it was before the first block, and files of yours that stood in one of these places |

The entries are links into your copy of Minder Memory, or copies where the system refuses links. If one
of these folders is itself a link to a shared folder, the entries appear in the shared folder.
`~/.claude/rules/` and `~/.agents/` get nothing.

On a computer where Claude Code cannot read the `AGENTS.md` of the copy, the installer keeps the same text
in a second file, in the copy's `.claude/` folder. Git ignores that file, and it goes when the reason does.

In the copy itself, `AGENTS.local.md` and `upstream-notes/` are yours, and the engine never ships a file
under those names.

## What you can rely on

- **Everything outside the block and these names is left alone**, in every file and folder.
- **It never guesses about the block.** If one of its markers has no partner, or its block and another
  tool's stand one inside the other, the installer names the line and writes nothing for that agent.
- **What it moved aside comes back.** `uninstall.sh` takes out what the installer put there and returns
  the files it has on record. What it cannot return, because the place is taken or the copy was edited,
  it names. The backup of your `~/.codex/AGENTS.md` stays for you to delete. If you left Codex out, one
  record file stays too, so that a later install still knows it (`docs/privacy.md → Codex`).
- **Names you store stay valid:** the two markers, the names in `~/.claude/minder-memory/`, the
  `/minder:mem:…` names with their arguments, the line `**Minder Memory base:**` in the block that says
  where the base is (`check --json` gives it as `base` under each agent), the folders
  `_sources/inbox/<source>/`, the connector name `minder-memory`, and the paths of `install.sh`,
  `uninstall.sh` and `scripts/sync_engine.sh`.
- **One copy owns a machine.** A second copy's installer names the owner and changes nothing;
  `install.sh --take-over` moves the machine.
- **An update refreshes, it does not install.** Where Minder Memory was taken out, it stays out. The one
  thing it asks: on a computer that this copy is wired to, whether to connect a Codex that is there and
  not connected. It writes nothing there until you answer. Where Codex is the only agent, it also asks after
  an uninstall.

## What it needs from you

- Leave the block and the names above alone. To change how agents behave, write a file of your own and
  import it in `~/.claude/CLAUDE.md` outside the block.
- Keep the markers of every managed block in that file and in `~/.codex/AGENTS.md` in pairs: `BEGIN` and
  `END`.
- Keep `~/.codex/AGENTS.md` a plain file that git does not track, or leave Codex out with the command
  below. The block holds principles of yours, and a repository would carry them along; the installer
  refuses to write it into a link or a tracked file.
- If you use `~/.codex/AGENTS.override.md`, Codex reads it instead of `AGENTS.md`, block and all. Put what
  you need there, or remove it.
- Keep the copy of Minder Memory outside your other repositories. A `CLAUDE.md` in a folder above it
  keeps Claude Code from reading the copy's own rules (`docs/runtimes.md`, row F1). The installer names
  such a file and says what it did about it.
- Rules for the whole computer belong in your own setup. `AGENTS.local.md` is for rules about this one
  repository.
- If another set of rules decides where facts go, say there what goes to Minder Memory: principles
  through `/minder:mem:capture-candidate`, a session through `/minder:mem:recap`, any other material as a
  file in `_sources/inbox/<source>/`. Notes are never written by hand from outside; `/minder:mem:process`
  files what arrives.

If two rules answer the same question differently, say in your own file which one holds.

## For a program that manages the machine

Call the engine's own commands instead of repeating what they do:

| To | Run |
|---|---|
| wire a machine | `bash integrations/claude-code/install.sh` |
| refresh one that is wired, and leave any other alone | `bash integrations/claude-code/install.sh --if-present` |
| see how it stands, writing nothing | `bash integrations/claude-code/install.sh check --json` |
| get the text of the core, for an agent that is not wired | `bash integrations/claude-code/install.sh print --core` |
| connect Codex, after the person has said yes | `bash integrations/claude-code/install.sh apply --with codex` |
| leave Codex out, now and in later runs, also after an uninstall (`--with codex` takes it back) | `bash integrations/claude-code/install.sh apply --without codex` |
| update the engine | `/minder:mem:update` in a session |
| fetch your notes from another device | `/minder:mem:sync-data` in a session |
| check the copy after an update | `python3 scripts/check_update.py --json` |
| take it out | `bash integrations/claude-code/uninstall.sh` |

The installer ends with 0 when the machine is as it should be, 1 when it failed or `check` found
something, 2 when it refused an agent before writing anything there, 3 when the machine or the copy is not its to wire,
and 64 when it was called wrongly. In the JSON, `status` is `ok`, `stale`, `skipped` or `refused`, and
`actions` holds the command or the reason to show. It is the worst state of the wired agents; look
under `runtimes` for each one, where `status` may also be `absent`, `declined` (left out by you),
`unanswered` (Codex is there, and nobody has said yes or no; nothing was written, and that is no failure) or
`waiting` (for the commit of an update), and `notes` says what no run of the installer changes. One agent
that is refused does not keep the other from being wired, and the exit code is then still 2.

A check of your own looks for the two markers and the line `**Minder Memory base:**`, and at nothing else
between them: the text of the block changes with releases. For anything more, ask `check --json`.
