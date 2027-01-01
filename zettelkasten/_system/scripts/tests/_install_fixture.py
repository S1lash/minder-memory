"""One disposable machine for the installer tests: a user's home and a tiny engine clone.

Every process a test starts gets an environment built here: `HOME` is a folder of
the fixture, `CODEX_HOME` is a folder of it, and each other variable that names a
runtime home (`CLAUDE_HOME`, `CLAUDE_CONFIG_DIR`, `USERPROFILE`) is absent or points
inside the fixture. The real homes of the person running the suite are never reachable.

The clone is the smallest tree the installer can work on: one rule, two skills with an
older place, the two that have none, the agent, the global files, an entry, a seedable vault,
and this repository's own `scripts/`. Its history is two commits: the release whose installer
rendered the rule and the commands (`uncommitted` goes back to it), and this one. It is built
once per process and copied per test. A machine always stands at the same path of the process, so one wired by a
real install can be put back from a copy (`wired`) where the install is only the
precondition of a test.

Faults are injected from outside, through an audit hook in a `sitecustomize` on
`PYTHONPATH`: it sees every filesystem mutation of the installer's own process, so
a test can stop the run after any of them without knowing how the code is laid out.
"""

from __future__ import annotations

import atexit
import json
import os
import shutil
import site
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

REPO = Path(__file__).resolve().parents[4]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDEN = FIXTURES / "install_1_8_0.json"       # the state to cross from
WIRED = FIXTURES / "install_base_in_block.json"  # the state every run ends in

BEGIN = "<!-- MINDER-MEMORY BEGIN — managed by install.sh, do not edit by hand -->"
END = "<!-- MINDER-MEMORY END -->"
HOT = ("minder-memory.md", "constitution-capture.md", "communication-baseline.md",
       "advisory-baseline.md", "constitution-core.md")
SKILLS = ("minder-mem-alpha", "minder-mem-beta")
LATE = ("minder-mem-recap", "minder-mem-search")     # skills without an older place
COMMANDS = "integrations/claude-code/commands/minder/mem"
RULE = "integrations/claude-code/rules/minder-memory.md"
BUILT = "integrations/claude-code/built"
INSTALL = "integrations/claude-code/install.sh"
UNINSTALL = "integrations/claude-code/uninstall.sh"
CLI = "scripts/install/cli.py"
LOCK = ".minder-memory-install.lock"
RECORD = "minder-memory/.wiring.json"
BACKUPS = ".minder-memory-backup-"
HELP = ("guide.md", "views.md", "privacy.md", "CHANGELOG.md")

HOME_VARIABLES = ("CLAUDE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "USERPROFILE")
_DROPPED_PREFIXES = ("MINDER_", "ENGINE_SYNC_", "GIT_", "XDG_", "ZTN_", "CLAUDE")

ENTRY = "# Agents\n\nRead this first.\n\n## Rules\n\n- One rule.\n"


def write(root: Path, rel: str, text) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text if isinstance(text, bytes) else text.encode("utf-8")
    path.write_bytes(data)
    return path


def clean_env(user: Path, **extra: str) -> Dict[str, str]:
    """An environment in which `~` is `user` and no runtime home points elsewhere.

    `CODEX_HOME=""` leaves the Codex home to its default, `~/.codex`."""
    env = {k: v for k, v in os.environ.items()
           if k not in HOME_VARIABLES and not k.startswith(_DROPPED_PREFIXES)}
    env.update({
        "HOME": str(user),
        "CODEX_HOME": str(user / ".codex"),
        # The interpreter running the suite first, so no version-manager shim is paid per call.
        "PATH": os.pathsep.join([str(Path(sys.executable).parent), "/usr/bin", "/bin",
                                 "/usr/sbin", "/sbin"]),
        # A child under another HOME would otherwise lose the user's site-packages (PyYAML).
        "PYTHONUSERBASE": site.getuserbase(),
        "PYTHONDONTWRITEBYTECODE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_CONFIG_COUNT": "3",
        "GIT_CONFIG_KEY_0": "gc.auto", "GIT_CONFIG_VALUE_0": "0",
        "GIT_CONFIG_KEY_1": "maintenance.auto", "GIT_CONFIG_VALUE_1": "false",
        "GIT_CONFIG_KEY_2": "init.defaultBranch", "GIT_CONFIG_VALUE_2": "main",
    })
    env.update(extra)
    return env


def git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                         encoding="utf-8", env=clean_env(root))
    if check and res.returncode != 0:
        raise AssertionError(f"git {' '.join(args)}: {res.stderr}")
    return res


def compact(root: Path) -> None:
    """One pack and no sample hooks: a repository copied per test is few files."""
    git(root, "repack", "-adq")
    shutil.rmtree(root / ".git/hooks", ignore_errors=True)


MANIFEST = """\
version: 1
engine:
  - .engine-manifest.yml
  - AGENTS.md
  - scripts/
  - docs/
  - integrations/
  - .claude/skills
  - .claude/agents/minder-mem-role.md
  - zettelkasten/_system/docs/
template: []
exclude: []
retired: []
"""


def _unused(folder: str, names: List[str]) -> List[str]:
    """What a clone of the fixture leaves out: ticks and migrations no installer test starts."""
    keep = {"scheduler": ("ensure-skills.sh",), "migrations": ("031", "_031", "035", "_035", "036", "037", "040")}
    wanted = keep.get(Path(folder).name)
    return [n for n in names if n == "__pycache__" or wanted and not n.startswith(wanted)]


def _older_release(root: Path) -> None:
    """The texts an older installer renders."""
    write(root, "integrations/VERSION", "1.8.0\n")
    write(root, RULE, "# Rule\n\n**Minder Memory base:** `{{MINDER_MEMORY_BASE}}/`\n")
    write(root, f"{COMMANDS}/recap.md", "read {{MINDER_MEMORY_BASE}}/notes\n")
    write(root, f"{COMMANDS}/search.md", "search {{MINDER_MEMORY_BASE}}\n")


def _this_release(root: Path) -> None:
    shutil.rmtree(root / "integrations/claude-code/commands")
    write(root, "integrations/VERSION", "1.9.0\n")
    write(root, RULE, "# Rule\n")
    for name in LATE:
        write(root, f".claude/skills/{name}/SKILL.md", f"---\nname: {name}\n---\n\nbody\n")


def _build_clone(root: Path) -> None:
    for rel in (INSTALL, UNINSTALL, "integrations/obsidian/seed.sh"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, root / rel)
    shutil.copytree(REPO / "scripts", root / "scripts",
                    ignore=_unused)
    write(root, ".engine-manifest.yml", MANIFEST)
    write(root, "AGENTS.md", ENTRY)
    _older_release(root)
    for name in SKILLS:
        text = f"---\nname: {name}\n---\n\nbody\n"
        write(root, f"integrations/claude-code/skills/{name}/SKILL.md", text)
        write(root, f".claude/skills/{name}/SKILL.md", text)
    write(root, ".claude/agents/minder-mem-role.md", "---\nname: minder-mem-role\n---\n")
    for name in HOT[1:4]:
        write(root, f"zettelkasten/_system/docs/{name}", f"# {name}\n")
    write(root, "zettelkasten/_system/views/constitution-core.md", "# core\n")
    write(root, "zettelkasten/_sources/inbox/.gitkeep", "")
    write(root, "integrations/obsidian/guide.md", "# Guide\n")
    write(root, "integrations/obsidian/views.md", "# Views\n")
    write(root, "integrations/obsidian/minder-memory.template.md", "# Dashboard\n")
    write(root, "integrations/obsidian/vault-config/app.json", "{}\n")
    write(root, "integrations/obsidian/vault-config/graph.json", "{\"g\": 1}\n")
    write(root, "integrations/obsidian/vault-config/snippets/a.css", "a{}\n")
    write(root, "docs/privacy.md", "# Privacy\n")
    write(root, "docs/CHANGELOG.md", "# Changelog\n")
    for name, source in (("guide.md", "integrations/obsidian/guide.md"),
                         ("views.md", "integrations/obsidian/views.md"),
                         ("privacy.md", "docs/privacy.md"), ("CHANGELOG.md", "docs/CHANGELOG.md")):
        write(root, f"zettelkasten/5_meta/help/{name}", (root / source).read_bytes())
    write(root, "zettelkasten/minder-memory.md", "# Dashboard\n")
    write(root, "zettelkasten/.obsidian/app.json", "{}\n")
    write(root, "zettelkasten/.obsidian/graph.json", "{\"g\": 1}\n")
    write(root, "zettelkasten/.obsidian/graph-defaults.json", "{\"g\": 1}\n")
    write(root, ".gitignore", "__pycache__/\nintegrations/claude-code/built/\n"
                              "integrations/claude-code/built.*/\n.DS_Store\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "the release that renders")
    _this_release(root)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "the release that renders nothing")
    compact(root)


_TEMPLATE: List[Path] = []


def clone_template() -> Path:
    if not _TEMPLATE:
        holder = Path(tempfile.mkdtemp(prefix="install-template-"))
        atexit.register(shutil.rmtree, str(holder), ignore_errors=True)
        _build_clone(holder / "clone")
        _TEMPLATE.append(holder / "clone")
    return _TEMPLATE[0]


def make_clone(dst: Path) -> Path:
    shutil.copytree(clone_template(), dst, symlinks=True)
    return dst


def uncommitted(clone: Path) -> Path:
    """The same files, with this release not committed yet: an update run by an older text."""
    git(clone, "reset", "-q", "HEAD~1")
    return clone


def state_of(source: Path, clone: Path) -> dict:
    """A recorded wiring, for this clone."""
    data = json.loads(source.read_text(encoding="utf-8").replace("<CLONE>", str(clone)))
    for part in ("entries", "built"):
        data[part] = {k: tuple(v) for k, v in data.get(part, {}).items()}
    return data


def wire_like_1_8_0(case: "InstallCase", clone: Path, *, home: Optional[Path] = None,
                    copies: bool = False) -> None:
    """The home a 1.8.0 install of `clone` left: links (or copies) and the block, no record."""
    data, home = state_of(GOLDEN, clone), home or case.home
    for base, entries in ((clone / BUILT, data["built"]), (home, data["entries"])):
        for rel, (kind, value) in entries.items():
            path = base / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if kind == "dir":
                path.mkdir(exist_ok=True)
            elif kind == "file":
                write(base, rel, value)
            elif copies:
                (shutil.copytree if Path(value).is_dir() else shutil.copy)(value, path)
            else:
                os.symlink(value, path)
    write(home, "CLAUDE.md", data["claude_md"])


# --- what is on disk ------------------------------------------------------- #

def tree(root: Path, *, everything: bool = False) -> Dict[str, Tuple[str, str]]:
    """Each path under `root` as (kind, target or text).

    By default the listing is of the wiring: the lock, the record and the backups
    are left out. `everything=True` is the whole folder, for «nothing changed».
    """
    out: Dict[str, Tuple[str, str]] = {}
    for base, dirs, files in os.walk(root):
        for name in sorted(dirs + files):
            path = Path(base) / name
            rel = path.relative_to(root).as_posix()
            if not everything and (rel.startswith((BACKUPS, LOCK)) or rel == RECORD):
                continue
            if path.is_symlink():
                out[rel] = ("link", os.readlink(path))
            elif path.is_dir():
                out[rel] = ("dir", "")
            else:
                out[rel] = ("file", path.read_bytes().decode("utf-8", "surrogateescape"))
    return out


def backups(home: Path) -> List[Path]:
    """Every file the installer moved aside."""
    return sorted(p for d in home.glob(BACKUPS + "*") for p in d.rglob("*")
                  if p.is_file() or p.is_symlink())


def strings(value) -> List[str]:
    """Every string in a JSON value, keys included."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in strings(k) + strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in strings(v)]
    return []


# --- faults ---------------------------------------------------------------- #

_HOOK = '''\
import errno, os, signal, sys, time
_env = os.environ
_kind = _env.get("INSTALL_FAULT")
if _kind:
    _roots = _env["INSTALL_FAULT_ROOTS"].split(os.pathsep)
    _log = _env["INSTALL_FAULT_LOG"]
    _at = int(_env.get("INSTALL_FAULT_AT", "0"))
    _on = _env.get("INSTALL_FAULT_ON", "")
    _busy = []
    _spots = {"os.rename": (0, 1), "os.symlink": (1,), "os.link": (1,), "os.mkdir": (0,),
              "os.remove": (0,), "os.rmdir": (0,), "os.truncate": (0,), "open": (0,)}

    def _hook(event, args):
        if event not in _spots or _busy:
            return
        if event == "open":
            flags = args[2] or 0
            if not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
                return
        if isinstance(args[0], int):
            return
        paths = [os.path.abspath(os.fsdecode(args[i])) for i in _spots[event]]
        relative = event in ("os.remove", "os.rmdir") and args[1] != -1
        if any("__pycache__" in p or "/.git/" in p for p in paths):
            return
        if not relative and not any(p == r or p.startswith(r + os.sep)
                                    for p in paths for r in _roots):
            return
        _busy.append(1)
        try:
            with open(_log, "a", encoding="utf-8") as fh:
                fh.write(event + "\\t" + "\\t".join(paths) + "\\n")
            with open(_log, encoding="utf-8") as fh:
                count = len(fh.readlines())
            if _kind in ("no-links", "no-folder-links"):
                if event == "os.symlink" and (
                        _kind == "no-links" or os.path.isdir(os.fsdecode(args[0]))):
                    raise PermissionError(errno.EPERM, "links are not permitted here")
                return
            if _kind == "no-space-for-links":
                if event == "os.symlink":
                    raise OSError(errno.ENOSPC, "no space left on device")
                return
            if _on:
                hit = os.path.basename(paths[-1]) == _on and event == "os.rename"
            else:
                hit = _at and count == _at
            if not hit:
                return
            if _kind == "kill":
                os.kill(os.getpid(), signal.SIGKILL)
            if _kind == "fail":
                raise OSError(errno.EIO, "injected input/output error")
            if _kind == "pause":
                with open(_log + ".pid", "w", encoding="utf-8") as fh:
                    fh.write(str(os.getpid()))
                while not os.path.exists(_log + ".go"):
                    time.sleep(0.02)
        finally:
            _busy.pop()

    sys.addaudithook(_hook)
'''


def fault_env(tmp: Path, roots: List[Path], kind: str, *, at: int = 0, on: str = "",
              name: str = "fault") -> Dict[str, str]:
    """The environment in which a process under `roots` meets the fault `kind`."""
    hook = tmp / "hook"
    write(hook, "sitecustomize.py", _HOOK)
    return {"PYTHONPATH": str(hook), "INSTALL_FAULT": kind, "INSTALL_FAULT_AT": str(at),
            "INSTALL_FAULT_ON": on,
            "INSTALL_FAULT_ROOTS": os.pathsep.join(str(r) for r in roots),
            "INSTALL_FAULT_LOG": str(tmp / f"{name}.log")}


_GROUND: List[Path] = []
_WIRED: Dict[tuple, Path] = {}


def _ground() -> Path:
    """The folder of this process: `machine-<slot>/` and the copies of wired homes."""
    if not _GROUND:
        ground = Path(tempfile.mkdtemp(prefix="install-")).resolve()
        atexit.register(shutil.rmtree, str(ground), ignore_errors=True)
        _GROUND.append(ground)
    return _GROUND[0]


def on_machines(count: int, body: Callable[["InstallCase", int], None], *,
                every: int = 1, workers: int = 8) -> None:
    """Run `body(machine, n)` for n in 1..count, each on a machine of its own.

    `every=3` takes each third n and the last one.

    A test that stops an install after every one of its steps needs as many
    machines as there are steps; they are independent, so they run side by side.
    """
    def one(n: int) -> None:
        machine = InstallCase()
        machine.slot = str(n)
        machine.setUp()
        try:
            body(machine, n)
        except AssertionError as exc:
            raise AssertionError(f"step {n}: {exc}") from exc
        finally:
            machine.doCleanups()

    clone_template()
    _ground()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for future in [pool.submit(one, n) for n in sorted({*range(1, count + 1, every), count})]:
            future.result()


class InstallCase(unittest.TestCase):
    """A user's home, one clone, and the commands a person or a migration runs."""

    maxDiff = None
    clone_name = "clone"
    slot = "0"

    def setUp(self):
        self.tmp = _ground() / f"machine-{self.slot}"
        self.tmp.mkdir()
        self.addCleanup(shutil.rmtree, str(self.tmp))
        self.user = self.tmp / "user"
        self.user.mkdir()
        self.home = self.user / ".claude"
        self.clone = make_clone(self.tmp / self.clone_name)

    # -- running ----------------------------------------------------------- #

    def run_script(self, rel: str, *args: str, clone: Optional[Path] = None,
                   env: Optional[Dict[str, str]] = None, **kw) -> subprocess.CompletedProcess:
        root = clone or self.clone
        return subprocess.run(["bash", str(root / rel), *args], cwd=str(self.tmp),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=clean_env(self.user, **(env or {})), **kw)

    def install(self, *args: str, **kw) -> subprocess.CompletedProcess:
        return self.run_script(INSTALL, *args, **kw)

    def uninstall(self, *args: str, **kw) -> subprocess.CompletedProcess:
        return self.run_script(UNINSTALL, *args, **kw)

    def installed(self, *args: str, **kw) -> subprocess.CompletedProcess:
        res = self.install(*args, **kw)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def wired(self, *, clone: Optional[Path] = None, env: Optional[Dict[str, str]] = None) -> None:
        """An untouched machine, wired: by a real install the first time, then from a copy."""
        clone = clone or self.clone
        self.assertEqual(tree(self.user, everything=True), {}, "the machine is not untouched")
        key = (str(clone), tuple(sorted((env or {}).items())))
        kept = _WIRED.get(key)
        if kept is None:
            self.installed(clone=clone, env=env)
            kept = _ground() / f"wired-{len(_WIRED)}"
            shutil.copytree(self.user, kept / "user", symlinks=True)
            _WIRED[key] = kept
            return
        shutil.rmtree(self.user)
        shutil.copytree(kept / "user", self.user, symlinks=True)

    def uninstalled(self, *args: str, **kw) -> subprocess.CompletedProcess:
        res = self.uninstall(*args, **kw)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def check(self, **kw) -> Tuple[int, dict]:
        res = self.install("check", "--json", **kw)
        try:
            payload = json.loads(res.stdout)
        except ValueError:
            self.fail(f"`install.sh check --json` printed no JSON (exit {res.returncode}): "
                      f"{(res.stdout + res.stderr)[-400:]}")
        return res.returncode, payload

    def rows(self, payload: dict) -> Dict[str, str]:
        return {r["entry"]: r["status"] for r in payload["runtimes"]["claude-code"]["rows"]}

    # -- faults ------------------------------------------------------------ #

    def fault(self, kind: str, *, at: int = 0, on: str = "", name: str = "fault",
              clone: Optional[Path] = None) -> Dict[str, str]:
        return fault_env(self.tmp, [self.user, clone or self.clone], kind, at=at, on=on, name=name)

    def mutations(self, name: str = "fault") -> List[str]:
        log = self.tmp / f"{name}.log"
        return log.read_text(encoding="utf-8").splitlines() if log.is_file() else []

    # -- the state on disk ------------------------------------------------- #

    @property
    def claude_md(self) -> Path:
        return self.home / "CLAUDE.md"

    def text(self) -> str:
        return self.claude_md.read_bytes().decode("utf-8")

    def record(self, home: Optional[Path] = None) -> dict:
        path = (home or self.home) / RECORD
        self.assertTrue(path.is_file(), f"the installer left no record at {RECORD}")
        return json.loads(path.read_text(encoding="utf-8"))

    def assertRefused(self, res: subprocess.CompletedProcess, before: dict, *names: str) -> None:
        said = res.stdout + res.stderr
        self.assertEqual(res.returncode, 2, said)
        self.assertEqual(tree(self.user, everything=True), before, "a refusal wrote something")
        for name in names:
            self.assertIn(name, said)

    def assertSkipped(self, res: subprocess.CompletedProcess, before: dict, *names: str) -> None:
        said = res.stdout + res.stderr
        self.assertEqual(res.returncode, 3, said)
        self.assertEqual(tree(self.user, everything=True), before, "a skip wrote something")
        for name in names:
            self.assertIn(name, said)

    def assertWiredTo(self, clone: Path, home: Optional[Path] = None) -> None:
        home = home or self.home
        for name in HOT:
            path = home / "minder-memory" / name
            self.assertTrue(path.is_file(), f"{name} does not resolve")
            self.assertTrue(os.path.realpath(path).startswith(os.path.realpath(clone) + os.sep),
                            f"{name} comes from {os.path.realpath(path)}, not from {clone}")
        for name in SKILLS:
            self.assertTrue((home / "skills" / name / "SKILL.md").is_file(), name)
