"""The suite cannot leave a trace in a real agent home (`conftest.py`, `_fake_home.py`).

Each test runs a small suite of its own under this one's `conftest.py`, in a process whose
`~` is a temporary folder: that folder plays the real home, so a planted write is safe.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from ._fake_home import fake_home_env
from ._install_fixture import clean_env

HERE = Path(__file__).resolve().parent
PLUGIN = ("__init__.py", "conftest.py", "_fake_home.py", "_throwaway_tree.py")


def suite(tmp_path: Path, body: str, **extra: str) -> subprocess.CompletedProcess:
    """Run `body` as the only test file of a suite whose real home is `tmp_path/me`."""
    me = tmp_path / "me"
    (me / ".claude/minder-memory").mkdir(parents=True)
    (me / ".claude/CLAUDE.md").write_text("mine\n", encoding="utf-8")
    tests = tmp_path / "tree/tests"
    tests.mkdir(parents=True)
    for name in PLUGIN:
        shutil.copy2(HERE / name, tests / name)
    (tests / "test_planted.py").write_text(
        "import os\nfrom pathlib import Path\n\n" + textwrap.dedent(body), encoding="utf-8")
    env = fake_home_env(me, {k: v for k, v in os.environ.items()
                             if k not in ("CODEX_HOME", "CLAUDE_HOME", "CLAUDE_CONFIG_DIR")})
    env.pop("CODEX_HOME", None)      # as on a person's machine: `~/.codex`, or what they set
    env.update({"PYTHONDONTWRITEBYTECODE": "1", **extra})
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                           f"--basetemp={tmp_path / 'inner'}", "tests"],
                          cwd=str(tests.parent), env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


PLANTED = {
    "the Codex instructions": """
        def test_it():
            path = Path.home() / ".codex/AGENTS.md"
            path.parent.mkdir()
            path.write_text("x", encoding="utf-8")
        """,
    "a Codex home where there was none": """
        def test_it():
            (Path.home() / ".codex").mkdir()
        """,
    "the Claude instructions, same length": """
        def test_it():
            (Path.home() / ".claude/CLAUDE.md").write_text("Mine\\n", encoding="utf-8")
        """,
    "the installer's record": """
        def test_it():
            (Path.home() / ".claude/minder-memory/.wiring.json").write_text("{}", encoding="utf-8")
        """,
    "a skill link in the shared home": """
        def test_it():
            (Path.home() / ".agents/skills/minder-mem-search").mkdir(parents=True)
        """,
    "after the last test": """
        import pytest

        @pytest.fixture(scope="session")
        def late():
            yield
            (Path.home() / ".claude/.minder-memory-install.lock").mkdir()

        def test_it(late):
            pass
        """,
}


@pytest.mark.parametrize("what", sorted(PLANTED))
def test_a_write_into_a_real_home_fails_the_run(tmp_path, what):
    res = suite(tmp_path, PLANTED[what])
    assert res.returncode == 1, res.stdout + res.stderr
    assert "real home" in res.stdout + res.stderr


def test_a_home_named_by_a_variable_is_a_real_home_too(tmp_path):
    mine = tmp_path / "elsewhere"
    res = suite(tmp_path, f"""
        def test_it():
            path = Path({str(mine)!r})
            assert os.environ["CODEX_HOME"] != str(path)
            path.mkdir()
            (path / "AGENTS.md").write_text("x", encoding="utf-8")
        """, CODEX_HOME=str(mine))
    assert res.returncode == 1, res.stdout + res.stderr
    assert "real home" in res.stdout + res.stderr


def test_the_suites_own_codex_home_and_other_files_of_a_real_home_are_free(tmp_path):
    """What other programs write in a live home while the suite runs is not the suite's doing."""
    res = suite(tmp_path, """
        def test_it():
            codex = Path(os.environ["CODEX_HOME"])
            assert Path.home() not in codex.parents
            assert not codex.exists()      # a machine without Codex, until a test makes one
            codex.mkdir()
            (codex / "AGENTS.md").write_text("x", encoding="utf-8")
            (Path.home() / ".claude/history.jsonl").write_text("{}", encoding="utf-8")
            (Path.home() / ".claude/skills/someone-elses").mkdir(parents=True)
        """)
    assert res.returncode == 0, res.stdout + res.stderr


def test_every_built_environment_names_a_codex_home_inside_its_user(tmp_path):
    for env in (clean_env(tmp_path), fake_home_env(tmp_path),
                fake_home_env(tmp_path, {"CODEX_HOME": "/somewhere/else"})):
        assert env["CODEX_HOME"] == str(tmp_path / ".codex")
    assert clean_env(tmp_path, CODEX_HOME="")["CODEX_HOME"] == ""
