"""Shared ground for the tests of the pipeline locks and of a tick that meets one.

Everything is real: the engine's scripts in a throwaway clone with a bare `origin`,
processes that race for the same lock, a loader acted out command by command. Time is
never waited for; it is written into the lock, the record and the file's own times.

`scripts/lib/locks.py` is asked the way its callers ask it, as a command. Its token is
read from the lock file, because that is the place every other program compares with.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_steps_fixtures as rsf  # noqa: E402

REPO_ROOT = rsf.REPO_ROOT
SESSION, OTHER_SESSION = rsf.SESSION, rsf.OTHER_SESSION
HOUR = 3600
YOUNG, DEAD = 3 * HOUR - 60, 3 * HOUR + 60          # 2:59 and 3:01

# Skill → lock file. Written out here and not taken from the program: an older skill
# looks for exactly these names, so the table may not move without a red test.
LOCK_OF = {
    "process": ".processing.lock", "maintain": ".maintain.lock", "lint": ".lint.lock",
    "agent-lens": ".agent-lens.lock", "content": ".content.lock", "roles": ".roles.lock",
    "resolve": ".resolve.lock",
}
SKIPPED = "final status: skipped"
LOADER_1_7_0 = Path(__file__).resolve().parent / "fixtures" / "loader_1_7_0_lint.txt"


def skill_text(folder: str, root: Path = REPO_ROOT) -> str:
    """A skill by the path a session finds it under, wherever its source lies."""
    return (root / ".claude" / "skills" / folder / "SKILL.md").read_text(encoding="utf-8")


def prompt_path(name: str, root: Path = REPO_ROOT) -> Path:
    """A scheduler prompt, in whichever of the two folders this tree keeps them."""
    for folder in ("integrations/scheduler", "integrations/claude-code/scheduler-prompts"):
        if (root / folder / name).is_file():
            return root / folder / name
    raise AssertionError(f"no scheduler prompt {name}")


def iso(moment: float) -> str:
    return datetime.fromtimestamp(moment, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_dead_quiet(inst: rsf.Instance) -> rsf.Instance:
    """A clone ignores its locks, as the engine's own `.gitignore` does."""
    with open(inst.root / ".git/info/exclude", "a", encoding="utf-8", newline="\n") as handle:
        handle.write("*/_sources/.*.lock\n")
    return inst


# --- locks ---------------------------------------------------------------------


def lock_path(inst, skill: str) -> Path:
    return inst.base / "_sources" / LOCK_OF[skill]


def put_lock(inst, skill: str, *, age: float = 60, token: str | None = "tok-held",
             session: str | None = OTHER_SESSION, words: str | None = None,
             file_age: float | None = None) -> Path:
    """A lock as it lies on disk. `token=None` is the form of older skills: one line.

    `file_age` sets the file's own time apart from the one written in it."""
    moment = time.time() - age
    text = f"{iso(moment)} — {words or f'/minder:mem:{skill}'}\n"
    if token is not None:
        text += f"token: {token}\nsession: {session or ''}\nhost: test-host\n"
    path = rsf.put_text(lock_path(inst, skill), text)
    changed = time.time() - (age if file_age is None else file_age)
    os.utime(path, (changed, changed))
    return path


def token_of(inst, skill: str) -> str:
    text = lock_path(inst, skill).read_text(encoding="utf-8")
    found = re.search(r"(?m)^token:\s*(\S+)\s*$", text)
    assert found, f"the lock carries no token: {text!r}"
    return found.group(1)


def locks(inst, *args: str, session: str | None = SESSION, **kw) -> subprocess.CompletedProcess:
    script = inst.root / "scripts/lib/locks.py"
    assert script.is_file(), "missing feature: scripts/lib/locks.py"
    res = inst.run(sys.executable, str(script), *args, session=session, **kw)
    assert "Traceback" not in res.stderr, res.stderr
    return res


def acquire(inst, skill: str, *args: str, **kw) -> str:
    """Take a lock that is free and return its token, which the command also prints."""
    res = locks(inst, "acquire", skill, *args, **kw)
    assert res.returncode == 0, res.stdout + res.stderr
    token = token_of(inst, skill)
    assert token in res.stdout, f"the token was not printed: {res.stdout!r}"
    return token


def said(res: subprocess.CompletedProcess) -> str:
    return res.stdout + res.stderr


# --- what a clone looks like ---------------------------------------------------------


def scheduler_state(inst) -> dict:
    root = inst.root / ".scheduler-state"
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in sorted(root.rglob("*")) if p.is_file()} if root.is_dir() else {}


def snapshot(inst) -> dict:
    """Everything a losing run has to leave as it was: HEAD, every ref, the index, the
    stash, the files with the locks among them, `.scheduler-state/` and the remote."""
    files = {}
    for path in sorted(inst.root.rglob("*")):
        rel = path.relative_to(inst.root)
        if rel.parts[0] in (".git", ".scheduler-state") or "__pycache__" in rel.parts:
            continue
        if path.is_file():
            files[rel.as_posix()] = path.read_bytes()
    fetched = inst.root / ".git/FETCH_HEAD"
    return {
        "head": inst.git("symbolic-ref", "HEAD") + inst.git("rev-parse", "HEAD"),
        "refs": inst.git("for-each-ref"),
        "index": inst.git("ls-files", "-s"),
        "stash": inst.git("stash", "list"),
        "merging": (inst.root / ".git/MERGE_HEAD").exists(),
        "fetched": fetched.read_bytes() if fetched.exists() else None,
        "files": files,
        "state": scheduler_state(inst),
        "remote": inst.run("git", "for-each-ref", cwd=inst.origin).stdout,
    }


def differences(before: dict, after: dict) -> list:
    """What moved, by name: a failure is read far more often than it is debugged."""
    found = [part for part in before if part not in ("files", "state") and before[part] != after[part]]
    for part in ("files", "state"):
        names = set(before[part]) | set(after[part])
        found += [f"{part}: {n}" for n in sorted(names) if before[part].get(n) != after[part].get(n)]
    return found


def remote_moves(inst, tmp: Path) -> None:
    """Another device has pushed, so any fetch and any pin to `origin/main` shows."""
    other = tmp / "elsewhere"
    inst.run("git", "clone", "-q", str(inst.origin), str(other), cwd=tmp)
    rsf.put_text(other / inst.base_name / "2_areas/from-elsewhere.md", "pushed meanwhile\n")
    for args in (("add", "-A"), ("commit", "-q", "-m", "elsewhere"), ("push", "-q", "origin", "main")):
        res = inst.run("git", *args, cwd=other)
        assert res.returncode == 0, res.stderr


# --- processes that start together ------------------------------------------------------

# The interpreter is up and the program is read before the line comes: what is left to
# race is the command itself, not the start of Python.
_WAITS = """
import runpy, sys
script, sys.argv = sys.argv[1], sys.argv[1:]
source = compile(open(script, encoding="utf-8").read(), script, "exec")
print("ready", flush=True)
sys.stdin.readline()
sys.path.insert(0, __import__("os").path.dirname(script))
exec(source, {"__name__": "__main__", "__file__": script})
"""


class Starter:
    """One command held at the barrier until `go`."""

    def __init__(self, inst, *args: str, session: str):
        script = inst.root / "scripts/lib/locks.py"
        assert script.is_file(), "missing feature: scripts/lib/locks.py"
        env = {**os.environ, "CLAUDE_CODE_SESSION_ID": session, "PYTHONDONTWRITEBYTECODE": "1"}
        self.args = args
        self.proc = subprocess.Popen(
            [sys.executable, "-c", _WAITS, str(script), *args], cwd=inst.root, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8")

    def ready(self) -> "Starter":
        assert self.proc.stdout.readline().strip() == "ready", self.proc.stderr.read()
        return self

    def go(self) -> None:
        self.proc.stdin.write("\n")
        self.proc.stdin.flush()

    def ended(self) -> subprocess.CompletedProcess:
        out, err = self.proc.communicate(timeout=60)
        assert "Traceback" not in err, err
        return subprocess.CompletedProcess(self.args, self.proc.returncode, out, err)


def race(inst, *commands: tuple) -> list:
    """Release the commands at one moment; their results in the order given."""
    starters = [Starter(inst, *args, session=f"sess-race-{n}") for n, args in enumerate(commands)]
    for starter in starters:
        starter.ready()
    for starter in starters:
        starter.go()
    return [starter.ended() for starter in starters]


# --- a loader, acted out ----------------------------------------------------------------


def shell(inst, line: str, **kw) -> subprocess.CompletedProcess:
    return inst.run("bash", "-c", line, **kw)


def hook(inst, event: str, session: str = SESSION, **payload) -> dict | None:
    """The closing guard, called as the harness calls it."""
    data = {"hook_event_name": event, "session_id": session, "cwd": str(inst.root), **payload}
    res = inst.run(sys.executable, str(inst.root / ".claude/hooks/tick_guard.py"), session=session,
                   stdin=json.dumps(data), env={"CLAUDE_PROJECT_DIR": str(inst.root)})
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout) if res.stdout.strip() else None


class Loader:
    """A scheduler prompt followed to the letter by somebody who does not think.

    `steps` are its numbered bash commands in order. Any non-zero exit runs the command
    of its failure handling with the reason, and the run is over. The skills themselves
    are the test's: a prompt only says that they are called.
    """

    def __init__(self, inst, text: str, session: str = SESSION):
        self.inst, self.session = inst, session
        self.steps = re.findall(r"(?m)^\d+\. `(bash scripts/scheduler/[^`]+)`", text)
        assert any("pin-main.sh" in s for s in self.steps), self.steps
        handling = re.search(r"(?m)^(bash scripts/scheduler/ship-failure-note\.sh) \"<[^>]+>\" (\S+)$", text)
        assert handling, "the prompt has no failure handling"
        self.on_failure = handling.groups()
        self.ran: list = []

    def step(self, script: str) -> str:
        return next(s for s in self.steps if script in s)

    def call(self, line: str) -> subprocess.CompletedProcess:
        res = shell(self.inst, line, session=self.session)
        self.ran.append((line, res))
        # The harness tells the hook only of calls that succeeded.
        if res.returncode == 0:
            hook(self.inst, "PostToolUse", self.session, tool_name="Bash", tool_input={"command": line})
        return res

    def fail(self, cause: str) -> subprocess.CompletedProcess:
        command, tick = self.on_failure
        return self.call(f'{command} "{cause}" {tick}')

    def until_a_skill(self) -> bool:
        """The steps before the first skill. False when one of them ended the run."""
        for line in self.steps:
            if "close-tick.sh" in line:
                return True
            res = self.call(line)
            if res.returncode != 0:
                self.fail(f"{line.split('/')[-1].split()[0]} failed")
                return False
        return True

    def ends(self) -> dict | None:
        return hook(self.inst, "Stop", self.session, stop_hook_active=False)

    @property
    def output(self) -> str:
        return "\n".join(said(res) for _, res in self.ran)
