"""The portability gate's `py-exec-bit` rule flags a `.sh` run by its executable bit, not through bash.

Windows has no executable bit, so `subprocess.run(["x.sh"])` fails there
(`WinError 193`). The rule's own remedy is `["bash", path]`; a call already in
that form is correct and must not need an annotation to pass.
"""
from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPO / "scripts"))

import check_portability as gate  # noqa: E402


def _rule_hits(tmp_path: Path, source: str) -> list:
    path = tmp_path / "probe.py"
    path.write_bytes(source.encode("utf-8"))
    return [f for f in gate.scan_file(path, "probe.py") if f.rule.rule_id == "py-exec-bit"]


def test_a_script_run_by_its_executable_bit_is_flagged(tmp_path: Path) -> None:
    source = 'subprocess.run(["scripts/scheduler/stage.sh"], cwd=w)\n'  # portability-ok: fixture
    assert len(_rule_hits(tmp_path, source)) == 1


def test_a_script_named_after_a_flag_is_flagged(tmp_path: Path) -> None:
    source = 'subprocess.check_call(["./run.sh", "--fast"])\n'  # portability-ok: fixture
    assert len(_rule_hits(tmp_path, source)) == 1


def test_a_script_run_through_bash_passes(tmp_path: Path) -> None:
    source = ('subprocess.run(["bash", "scripts/scheduler/stage.sh"], cwd=w)\n'
              "subprocess.Popen(['bash', 'x.sh', '--y'])\n"
              'subprocess.run(["sh", "lib/git.sh"])\n')
    assert _rule_hits(tmp_path, source) == []
