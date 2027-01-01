# Set up Minder Memory on this computer

Give this page to your Claude Code together with the path of your copy of Minder Memory. It installs the
integration with one command and reports.

The rest is written for the agent.

## Input

`<MINDER_MEMORY_PATH>` — the absolute path of the user's copy of the repository. If you were not given
one, ask for it and stop.

If the computer has a Codex home (`~/.codex`, or `CODEX_HOME`), the installer asks about Codex and writes
nothing there without an answer. The answer is the user's: step 3 says how you ask.

## Steps

1. **Check the copy.** The path is a git repository and holds
   `integrations/claude-code/install.sh` and `zettelkasten/_system/`. If not, say what is missing and
   stop.
2. **Run the installer**, show its output, and go by its exit code:

   ```bash
   bash <MINDER_MEMORY_PATH>/integrations/claude-code/install.sh
   ```

   | Exit | Meaning | What you do |
   |---|---|---|
   | 0 | done | go on |
   | 1 | it stopped half-way | show the reason; the same command goes on from there |
   | 2 | it refused for Claude Code or for Codex and changed nothing there; the other one is wired when the output says so | the output names the reason and what to do about it; ask before you change a file of the user's |
   | 3 | another copy owns this machine, or this copy is not one to wire; nothing changed | tell the user which copy it named, and ask before you run it with `--take-over` or `--force-clone` |

3. **Ask about Codex**, when the output says that it is not connected. Tell the user: connected, Codex
   works by their rules and core principles, and sends that text, sensitive principles included, to OpenAI
   in every session (`docs/privacy.md → Codex`). Ask, **wait for their answer, and do not choose for them**. Then run it:

   ```bash
   bash <MINDER_MEMORY_PATH>/integrations/claude-code/install.sh --with codex      # yes
   bash <MINDER_MEMORY_PATH>/integrations/claude-code/install.sh --without codex   # no
   ```

   Without an answer run neither: the installation is complete, and the next update asks again.
4. **Check the result**; this writes nothing, and 0 means that everything is in place:

   ```bash
   bash <MINDER_MEMORY_PATH>/integrations/claude-code/install.sh check
   ```

5. **Report**: what was installed and for which agent, what of theirs was moved aside and where to, and
   that a **new session** reads the rules. Then name the next step: in a base that is still empty,
   `/minder:mem:bootstrap` in a session opened in the copy (`docs/onboarding.md`).

If the user wants scheduled runs, `docs/scheduling.md` is the page to follow, starting with
«Before the first routine».

## When something goes wrong

- A skill `/minder:mem:…` is not found: `install.sh check` names what is missing and `install.sh` puts
  it there; then open a new session.
- To take everything out: `bash <MINDER_MEMORY_PATH>/integrations/claude-code/uninstall.sh`. It returns
  the user's files and names what it could not return.

Delete nothing, and use no `--force`, `git reset --hard` or `rm -rf`, without the user's yes. What the
installer puts on a machine is listed in `docs/integrating.md`.
