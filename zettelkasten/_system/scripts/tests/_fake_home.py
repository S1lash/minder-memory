"""A fake HOME for a test's child processes that keeps the interpreter's packages.

A test points HOME at a temporary directory so nothing it starts can read or
write the real one. Python derives its user site from HOME
(`~/Library/Python/X.Y`, `~/.local/lib/pythonX.Y`), so a child python started
under the fake HOME loses every package installed there with `pip install
--user` — PyYAML, jsonschema — and the script under test fails on an import
instead of on its behaviour. A user-site install is a valid install, so the
test environment must not depend on where the packages live.

`PYTHONUSERBASE` pinned to this interpreter's own user base keeps that site
visible under any HOME. The base is read once, when this module is imported —
before any test moves HOME. A virtual environment ignores the user site
altogether, so there the variable changes nothing.

An installer reaches a home by more names than HOME: `CODEX_HOME`, unset, is
`~/.codex` of whoever runs the suite. `fake_home_env` therefore names one inside the
fake home, and `real_homes` / `wiring_state` let `conftest.py` prove after every test file
that nothing the engine installs was touched in a real one.
"""

from __future__ import annotations

import os
import site
import stat
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

USER_BASE = site.getuserbase()


def fake_home_env(home: Path, env: dict | None = None) -> dict:
    """`env` (default: this process's environment) with HOME at `home`, the Codex home
    inside it, and the interpreter's user site kept."""
    out = dict(os.environ if env is None else env)
    out["HOME"] = str(home)
    out["CODEX_HOME"] = str(home / ".codex")
    out["PYTHONUSERBASE"] = USER_BASE
    return out


# What the engine puts into a home, as patterns under it. Everything else there belongs to
# programs that are running while the suite does.
_OURS = ("CLAUDE.md", "AGENTS.md", "AGENTS.override.md", ".minder-memory*", "minder-memory",
         "minder-memory/*", "minder-memory/.*", "commands/minder", "commands/minder/*",
         "skills/minder-mem-*", "agents/minder-mem-*", "rules/minder-*", "rules/constitution-*",
         ".*.minder-new*", ".*.minder-old*")


def real_homes(env: Mapping[str, str]) -> List[Path]:
    """Each agent home a process with `env` could reach: the ones its variables name, and those
    under `~` and under the account's own folder, which HOME may already hide."""
    users = {Path.home()}
    try:
        import pwd
        users.add(Path(pwd.getpwuid(os.getuid()).pw_dir))
    except (ImportError, KeyError):    # Windows has no such module; a container may have no account
        pass
    homes = {user / name for user in users for name in (".claude", ".codex", ".agents")}
    homes |= {Path(env[name]) for name in ("CLAUDE_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME")
              if env.get(name)}
    return sorted(homes)


def _signature(path: Path) -> Optional[Tuple[int, ...]]:
    try:
        info = os.lstat(path)
    except OSError:
        return None
    if stat.S_ISDIR(info.st_mode):     # its time moves with entries that are not ours
        return info.st_mode, info.st_ino
    return info.st_mode, info.st_ino, info.st_size, info.st_mtime_ns


def wiring_state(homes: Iterable[Path]) -> Dict[str, Tuple[int, ...]]:
    """What of ours stands in `homes`, so that two readings differ when one entry was written."""
    out = {}
    for home in homes:
        for path in [home, *(p for pattern in _OURS for p in home.glob(pattern))]:
            signature = _signature(path)
            if signature is not None:
                out[str(path)] = signature
    return out
