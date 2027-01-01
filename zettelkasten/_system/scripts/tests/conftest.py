"""Session-wide test environment for the engine's test suite.

Every git process the suite starts — a fixture's own `git init` / `git commit`,
and every git a script under test runs — inherits `NO_BACKGROUND_GIT` through
`GIT_CONFIG_*` in this process's environment. A fixture repository is therefore
complete when the git command that built it returns: no detached maintenance is
still packing its loose objects while a test copies or removes it.

No test reaches a real agent home. `CODEX_HOME` names a temporary folder that does not
exist — a machine without Codex, until a test makes one. After every test file, and once
more when the run ends, what the engine installs is compared with what stood in the real
homes at the start: a difference fails the file it appeared in, or the run.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest

from ._fake_home import real_homes, wiring_state
from ._throwaway_tree import without_background_git


class _RealHomes:
    """The real homes of the run and the last reading of them."""

    def __init__(self, env):
        self.homes = real_homes(env)
        self.seen = wiring_state(self.homes)

    def touched(self):
        """What differs since the last call, each difference told once."""
        now, before = wiring_state(self.homes), self.seen
        self.seen = now
        return sorted(p for p in {*now, *before} if now.get(p) != before.get(p))


_KEY = pytest.StashKey()
_SAID = ("written in a real home while the suite ran (by a test, or by an install someone "
         "started meanwhile): ")


def pytest_configure(config):
    without_background_git(os.environ)
    scratch, before = tempfile.mkdtemp(prefix="suite-homes-"), os.environ.get("CODEX_HOME")
    config.stash[_KEY] = (_RealHomes(os.environ), scratch, before)
    os.environ["CODEX_HOME"] = str(Path(scratch) / ".codex")


def pytest_unconfigure(config):
    if _KEY in config.stash:
        _, scratch, before = config.stash[_KEY]
        shutil.rmtree(scratch, ignore_errors=True)
        os.environ.pop("CODEX_HOME", None)
        if before is not None:
            os.environ["CODEX_HOME"] = before


# Once per test file: a reading costs tens of milliseconds, and the suite has thousands of tests.
@pytest.fixture(autouse=True, scope="module")
def _real_homes_untouched(request):
    yield
    touched = request.config.stash[_KEY][0].touched()
    if touched:
        pytest.fail(_SAID + ", ".join(touched), pytrace=False)


@pytest.hookimpl(trylast=True)
def pytest_sessionfinish(session):
    touched = session.config.stash[_KEY][0].touched()
    if touched:
        session.config.get_terminal_writer().line("\n" + _SAID + ", ".join(touched), red=True)
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
