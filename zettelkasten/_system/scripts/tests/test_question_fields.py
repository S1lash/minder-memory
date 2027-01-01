"""What a question needs to be answered months later, whichever program wrote it.

Type and Subject say which question it is, Source who asks, Context what happened. The
suggested action and the tier may be missing: that means the user is asked.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import process_metric_day as pmd  # noqa: E402
import render_soul_values as soul  # noqa: E402
import test_process_metric_day as metric  # noqa: E402
import test_repeated_uploads as uploads  # noqa: E402
from test_repeated_uploads import make_world, run  # noqa: E402,F401
from tests._fixture import (  # noqa: E402
    CLARIFICATIONS_TEMPLATE, SOUL_TEMPLATE, VALID_NOTE, clear_minder_memory_env, make_fixture)

REQUIRED = ("Type", "Subject", "Source", "Context")


def _missing(queue: Path, kind: str) -> list:
    """The required fields that the one question of this type leaves out or empty."""
    text = queue.read_text(encoding="utf-8")
    asked = [block for block in re.split(r"(?m)^(?=### )", text)[1:] if f"**Type:** {kind}\n" in block]
    assert len(asked) == 1, text
    return [field for field in REQUIRED if not re.search(rf"(?m)^\*\*{field}:\*\*[ \t]*\S", asked[0])]


def test_the_question_of_a_first_metric_day(tmp_path):
    base = metric._setup_base(tmp_path)
    pmd.run(metric._stage_source(base, "2024-01-01.md"), base_dir=base)
    assert _missing(base / uploads.QUEUE, "biometric-baseline-cold-start") == []


def test_the_question_of_a_repeated_upload(run):  # noqa: F811
    uploads.original(run)
    uploads.arrives(run, text=uploads.ANEW)
    uploads.settle(run)
    assert _missing(run.w.base / uploads.QUEUE, "process-compatibility") == []


def test_the_question_of_values_edited_by_hand(tmp_path):
    fx = make_fixture(tmp_path)
    try:
        fx.write_principle("axiom/identity/001.md", VALID_NOTE)
        page = fx.write_system_file("SOUL.md", SOUL_TEMPLATE)
        queue = fx.write_system_file("CLARIFICATIONS.md", CLARIFICATIONS_TEMPLATE)
        assert soul.main(["--soul", str(page)]) == 0
        text = page.read_text(encoding="utf-8")
        edited = text.replace("Leave the place clearer than you found it", "Edited by hand")
        assert edited != text
        page.write_text(edited, encoding="utf-8")
        assert soul.main(["--soul", str(page), "--write-clarification", "--clarifications", str(queue)]) == 0
        assert _missing(queue, "soul-manual-edit-to-auto-zone") == []
    finally:
        clear_minder_memory_env()
