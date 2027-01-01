#!/usr/bin/env python3
"""Wire this clone into the homes of Claude Code and Codex, say how it stands, or take it out.

  bash integrations/claude-code/install.sh [apply|check|print] [--take-over] [--force-clone] [--if-present]
  bash integrations/claude-code/install.sh apply --with codex | --without codex | --yes
  bash integrations/claude-code/uninstall.sh

  apply        do what is missing (the default); run it again after anything stopped it
  check        compare content and targets, write nothing; --json for a program
  print        show the block that `apply` keeps in CLAUDE.md
  print --core [--runtime claude-code|codex]
               show the whole core as text, as that runtime gets it (default: codex, without the
               comments); needs no home and names the main checkout's base
  --take-over    move a machine that another live clone owns to this one
  --force-clone  wire a linked git worktree, or the clone releases are published from
  --if-present   refresh a machine that is wired already; leave any other alone
  --with codex     the owner's yes: connect Codex, now and in later runs. Codex sends the core to
                   its provider, OpenAI, in every session (docs/privacy.md, «Codex»)
  --without codex  the owner's no: take our part out of the Codex home and keep it out of later
                   runs, where that home is not there yet and after an uninstall too
  --yes            the `--yes` a person gave an update: a yes for Codex, unless they have said no

Claude Code's home is CLAUDE_HOME, else CLAUDE_CONFIG_DIR, else ~/.claude; Codex's is CODEX_HOME,
else ~/.codex. Where a Codex home exists, a run without an answer writes nothing there, asks, and is
no failure; one whose AGENTS.md holds our block already is refreshed. An agent never answers for the
person. A machine with Codex alone gets no ~/.claude. MINDER_MEMORY_INSTALL_MODE is `link` or `copy`;
without it the mode in force stays, and a system that refuses links gets copies.

Exit codes: 0 done or nothing to do, 1 failed (or `check` found something), 2 refused before the
first write, 3 not ours to wire, 64 usage. With two homes the code is the worst of theirs, and 3
only when neither is ours to wire.

`run.sh` is the way in: it finds a Python and takes a lock per home, which this process releases.
"""

import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

CLONE = Path(os.path.abspath(__file__)).parents[2]
sys.path[0] = str(CLONE / "scripts")

from install import ancestors, core, files, homes, record  # noqa: E402
from install.machine import INSTALL, LOCK, Failed, Options, Refused, Skipped  # noqa: E402
from install.tables import RUNTIMES  # noqa: E402
from lib.portable import configure_std_streams, emit_lines  # noqa: E402

DONE, FAILED, REFUSED, SKIPPED, USAGE = 0, 1, 2, 3, 64
MODE_VARIABLE = "MINDER_MEMORY_INSTALL_MODE"


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(USAGE, f"error: {message}\n")


def _arguments(argv):
    parser = _Parser(prog="install.sh", description=__doc__, allow_abbrev=False,
                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("verb", nargs="?", default="apply",
                        choices=("apply", "check", "print", "uninstall"))
    for flag in ("--json", "--take-over", "--force-clone", "--if-present", "--core", "--yes"):
        parser.add_argument(flag, action="store_true")
    parser.add_argument("--without", action="append", default=[], choices=["codex"])
    parser.add_argument("--with", action="append", default=[], choices=["codex"], dest="wanted")
    parser.add_argument("--runtime", choices=[runtime.id for runtime in RUNTIMES])
    parser.add_argument("--prepare", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.json and args.verb != "check":
        parser.error("--json goes with check")
    if args.verb in ("print", "uninstall") and (args.take_over or args.force_clone or args.if_present):
        parser.error(f"{args.verb} takes none of --take-over, --force-clone and --if-present")
    if (args.without or args.wanted or args.yes) and args.verb != "apply":
        parser.error("--without, --with and --yes go with apply")
    if set(args.without) & set(args.wanted):
        parser.error("--without and --with name the same program")
    if args.core and args.verb != "print":
        parser.error("--core goes with print")
    if args.runtime and not args.core:
        parser.error("--runtime goes with print --core")
    if os.environ.get(MODE_VARIABLE, "") not in ("", "link", "copy"):
        parser.error(f"{MODE_VARIABLE} is link or copy")
    return args


def _say(text):
    print(f"[install] {text}")


def _holds_lock(home):
    try:
        owner = (home / LOCK / "owner").read_text(encoding="utf-8").split()
    except OSError:
        return False
    return len(owner) == 2 and owner[1] in os.environ.get("MINDER_LOCK_TOKEN", "").split()


def _release_lock(home):
    """Renamed away in one step: a lock folder without its owner file blocks every later run."""
    try:
        files.remove(home / LOCK)
    except OSError:
        pass    # its owner is about to be a dead process, which the next run recovers from


def _beside_the_wiring():
    """The clone's own discovery folder and the vault: a failure there leaves the wiring good."""
    bash = shutil.which("bash")
    vault = CLONE / "zettelkasten"
    for script, args, what in (
            ("scripts/scheduler/ensure-skills.sh", ["--repair"], ".claude/skills/ of this clone"),
            ("integrations/obsidian/seed.sh", ["--vault", str(vault)], "the Obsidian vault")):
        if not bash or not (CLONE / script).is_file():
            continue
        sys.stdout.flush()
        if subprocess.run([bash, str(CLONE / script), *args], cwd=str(CLONE)).returncode != 0:
            _say(f"warning: {what} could not be prepared — run: bash {script} {args[0]}")


def _say_grouped(rows):
    """One line for all entries that stand the same way."""
    grouped = {}
    for status, rel, why in rows:
        grouped.setdefault((status, why), []).append(rel)
    for (status, why), rels in grouped.items():
        _say(f"{status}: {', '.join(rels)} — {why}")


def _say_entry(machine):
    state = machine.entry_copy()
    for item in machine.need().found:
        _say(ancestors.advice(item, CLONE))
    if state == "present":
        _say(f"until then sessions here read {ancestors.COPY_REL}, this machine's copy of AGENTS.md")
    elif state == "owner file":
        _say(f"{CLONE / ancestors.COPY_REL} holds text of yours and is left as it is; sessions here "
             "read it instead of AGENTS.md. Move your text to AGENTS.local.md and delete the file")


def _say_error(text):
    print(f"[install] {text}", file=sys.stderr)


def _each(machines, do, again):
    """The exit code of doing it for every home: one that is refused or fails stops no other.
    `do` answers False where there was nothing to do or to refuse; `again` is the command to repeat."""
    codes, said = [], set()

    def tell(text):
        if text not in said:        # one reason may hold for both homes
            said.add(text)
            _say_error(text)

    for machine in machines:
        try:
            if do(machine) is not False:
                codes.append(DONE)
        except Skipped as exc:
            tell(f"skipped: {exc}")
            codes.append(SKIPPED)
        except Refused as exc:
            for reason in exc.args:
                tell(f"refused, nothing was written: {reason}")
            codes.append(REFUSED)
        except (Failed, OSError, KeyboardInterrupt) as exc:
            tell(f"failed: {exc or 'interrupted'}\n  Run the same command again: it goes on "
                 f"from here ({again}).")
            codes.append(FAILED)
            if isinstance(exc, KeyboardInterrupt):
                break
    return next((code for code in (FAILED, REFUSED, DONE, SKIPPED) if code in codes), DONE)


def _again(verb, options):
    """The command that was given: without the owner's answer in it, it would be another one."""
    if verb == "uninstall":
        return INSTALL.replace("install.sh", "uninstall.sh")
    said = [f"--with {name}" for name in options.wanted] + [f"--without {name}" for name in options.without]
    given = [flag for flag, is_given in (
        ("--take-over", options.take_over), ("--force-clone", options.force_clone),
        ("--if-present", options.if_present), ("--yes", options.yes)) if is_given]
    return " ".join([INSTALL] + given + said)


def _carry_on(machines, options):
    """A no that a stopped run did not carry out to the end is carried out by any later one."""
    unfinished = tuple(machine.ID for machine in machines
                       if machine.is_leaving and machine.ID not in options.wanted + options.without)
    return options._replace(without=options.without + unfinished)


def _need_lock(machine):
    if not _holds_lock(machine.home):
        raise Failed(f"{machine.home} changed while this run started")


def _is_news(machine, state, options):
    """That there is no Codex here is news only to an owner who has named it."""
    return state != "absent" or machine.ID != "codex" \
        or machine.ID in options.wanted + options.without


def _ask(machine, options):
    """(state, why) where there is nothing to write; raises where this run must not."""
    if machine.ID in options.without + options.wanted and not machine.is_there():
        machine.beside.standing(options)    # its record keeps the answer: this run must reach it
        machine.beside.refuse()
        return "absent", f"no {machine.home} here yet"
    if machine.ID in options.without:
        machine.guard_leaving(options)
        return "", ""
    state, why = machine.standing(options)
    if not state:
        machine.refuse()
    return state, why


def _keep_beside(machine, word):
    """An answer about a home that is not there yet; False when it was kept already."""
    _need_lock(machine.beside)
    is_new = machine.beside.keep(word, machine.home)
    if not machine.beside.keeps(word, machine.home):
        raise Failed(f"your answer about {machine.LABEL} could not be kept")
    return is_new


def _has_yes_beside(machine):
    """A yes said before this home was there; a no takes it back, however the other home stands."""
    return machine.is_there() and machine.beside.keeps(record.LET_IN, machine.home)


def _leave_out(machine):
    if _has_yes_beside(machine):
        _need_lock(machine.beside)
        machine.beside.keep(None, machine.home)
    is_new = machine.leave_out() if machine.is_there() else _keep_beside(machine, record.LEFT_OUT)
    _say(f"done: {machine.LABEL} is left out, and later runs keep it so. To wire it: "
         f"{INSTALL} --with {machine.ID}" if is_new
         else f"nothing to do: {machine.LABEL} is left out already")
    return True


def _has_yes_to_keep(machine, state, options):
    return state == "waiting" and not machine.agreed and machine.is_agreed(options)


def _drop_word_beside(machine):
    """An answer kept in the other home while this one was not there, once this one keeps its own."""
    if machine.agreed and _holds_lock(machine.beside.home):
        machine.beside.keep(None, machine.home)


def _apply(machine, options, state, why):
    if state == "absent" and machine.ID in options.without:
        return _leave_out(machine)
    if state == "absent" and machine.ID in options.wanted:
        _keep_beside(machine, record.LET_IN)
        _say(f"{why}: your yes is kept, and a later run connects {machine.LABEL} when it is here")
        return True
    if _has_yes_to_keep(machine, state, options):
        _need_lock(machine)
        machine.note_yes()
        _say(f"your yes is kept: {machine.LABEL} is connected after the commit")
    if state:
        _drop_word_beside(machine)
        if why and _is_news(machine, state, options):
            _say(why)
        _say_grouped(("waiting", f"{machine.LABEL}'s {rel}", why) for rel, why in
                     (machine.waiting() if state == "waiting" else ()))
        return state == "waiting"
    _need_lock(machine)
    if machine.ID in options.without:
        return _leave_out(machine)
    machine.agreed = machine.agreed or machine.ID == "codex" and machine.is_agreed(options)
    changed = machine.apply(os.environ.get(MODE_VARIABLE) or None)
    _drop_word_beside(machine)
    _say_grouped(("waiting", rel, why) for rel, why in machine.waiting())
    if machine.ID == "claude-code":
        _say_entry(machine)
    for action in machine.left_to_owner():
        _say(f"→ {action}")
    for note in machine.notes():
        _say(f"note: {note}")
    _say(f"done: {machine.home} is wired to {CLONE}. Open a new {machine.LABEL} session to load it."
         if changed else f"nothing to do: {machine.home} is wired to {CLONE}")
    return True


def _uninstall(machine):
    if machine.word():
        _say(f"your choice to leave Codex out stays, in {machine.home / record.REL}. "
             f"To take it back: {INSTALL} --with codex")
    if not machine.is_anything_there():
        return False
    machine.guard_uninstall()
    _need_lock(machine)
    _say(f"done: {machine.home} is no longer wired" if machine.uninstall()
         else f"nothing of ours in {machine.home}")
    return True


def _say_check(machine, one, entry, options):
    if not _is_news(machine, one["status"], options):
        return
    _say_grouped((row["status"], row["entry"], row["detail"]) for row in one["rows"]
                 if row["status"] not in ("ok", "waiting"))
    _say_grouped(("waiting", rel, why) for rel, why in (machine.waiting() if one["rows"] else ()))
    for note in one["notes"]:
        _say(note if one["status"] == "unanswered" else f"note: {note}")
    if one["status"] == "absent":
        return
    if machine.ID == "claude-code":
        _say(f"AGENTS.md in this clone: copy {entry}")
        _say_entry(machine)
    _say(f"{one['status']}: {machine.home}")


def _check(machines, options, as_json):
    found = homes.check(machines, options)
    if as_json:
        print(json.dumps(found, ensure_ascii=False, indent=2))
    else:
        for machine in machines:
            _say_check(machine, found["runtimes"][machine.ID], found["entry"]["state"], options)
        for action in found["actions"]:
            _say(f"→ {action}")
    return {"ok": DONE, "stale": FAILED, "refused": REFUSED, "skipped": SKIPPED}[found["status"]]


def _print_core(runtime):
    text, missing = core.text(CLONE, runtime, os.environ)
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
    for why in missing:
        print(f"[install] {why}", file=sys.stderr)
    return FAILED if missing else DONE


def _prepare(machines, verb, options):
    """Before the locks: a run that ends without a write ends here. Prints the homes to lock, one
    a line; what there is to say of the others is said by the run that holds the locks."""
    to_lock, about = [], []

    def ask(machine):
        if verb == "uninstall":
            if not machine.is_anything_there():
                about.append(f"no {machine.home} — nothing to remove" if not machine.is_there()
                             else f"nothing of ours in {machine.home}")
                return False
            machine.guard_uninstall()
        else:
            state, why = _ask(machine, options)
            if state:
                if _is_news(machine, state, options):
                    about.append(why or f"waiting: {machine.home} {machine.waiting()[0][1]}")
                if _has_yes_to_keep(machine, state, options):
                    to_lock.append(machine.home.as_posix())
                return state == "waiting"
            if machine.ID in options.without and _has_yes_beside(machine):
                to_lock.append(machine.beside.home.as_posix())
        to_lock.append(machine.home.as_posix())
        return True

    with contextlib.redirect_stderr(io.StringIO()) as said:
        code = _each(machines, ask, _again(verb, options))
    if to_lock:
        emit_lines(list(dict.fromkeys(to_lock)))
        return DONE
    for text in about + said.getvalue().splitlines():
        print(text if text.startswith(("[install] ", "  ")) else f"[install] {text}", file=sys.stderr)
    return code


def _write(machines, verb, options):
    """Under the locks. A process that holds none was not started through `run.sh`."""
    held = [machine for machine in machines if _holds_lock(machine.home)]
    if not held:
        print("error: run this through integrations/claude-code/install.sh or uninstall.sh, "
              "which take the lock", file=sys.stderr)
        return USAGE
    try:
        if verb == "uninstall":
            return _each(machines, _uninstall, _again(verb, options))
        # Every home is asked before the first is written: a write in one can change the other.
        asked = {}
        for machine in machines:
            try:
                asked[machine] = _ask(machine, options)
            except (Skipped, Refused, OSError) as exc:
                asked[machine] = exc

        def do(machine):
            if isinstance(asked[machine], Exception):
                raise asked[machine]
            return _apply(machine, options, *asked[machine])

        code = _each(machines, do, _again(verb, options))
        if code in (DONE, REFUSED):     # at least one home stands as it should
            _beside_the_wiring()
        return code
    finally:
        sys.stdout.flush()
        for machine in held:
            _release_lock(machine.home)


def main(argv=None):
    configure_std_streams()
    args = _arguments(argv)
    if args.core:
        return _print_core(args.runtime or core.CODEX)
    machines = homes.of(CLONE, os.environ, _say)
    options = Options(args.take_over, args.force_clone, args.if_present,
                      tuple(args.without), tuple(args.wanted), args.yes)
    if args.verb == "apply":
        options = _carry_on(machines, options)
    if args.prepare:
        return _prepare(machines, args.verb, options)
    if args.verb == "print":
        print(machines[0].block(), end="")
        return DONE
    if args.verb == "check":
        return _check(machines, options, args.json)
    return _write(machines, args.verb, options)


if __name__ == "__main__":
    sys.exit(main())
