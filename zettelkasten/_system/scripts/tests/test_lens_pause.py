"""A lens that keeps being rejected is paused by its runs; lint asks about it."""

from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path

import pytest

import lens_due  # type: ignore

from tests.lint_scans_fixtures import ARCHIVE, QUEUE, LintBase, day, open_items  # type: ignore
from tests.step_checks_fixtures import LensRun, make_world  # type: ignore # noqa: F401
from tests.test_lens_due import THU, WEEKLY_THU, _base, _due  # type: ignore

DAILY = {"cadence": "daily"}
RUNS = "_system/state/agent-lens-runs.jsonl"


def history(lens: str, *statuses: str, end: int = 1) -> list:
    """One run a day, the last of them `end` days before THU."""
    total = len(statuses)
    return [(lens, THU - dt.timedelta(days=end + total - 1 - n), status) for n, status in enumerate(statuses)]


@pytest.mark.parametrize("statuses", [
    ("rejected", "rejected", "rejected"),
    ("ok", "rejected", "rejected", "rejected"),
    ("rejected", "error", "rejected", "rejected"),
    ("rejected", "rejected", "skipped", "rejected"),
    ("rejected", "rejected", "rejected", "error"),
], ids=["three", "after-an-ok", "error-between", "skipped-between", "error-after"])
def test_three_rejected_verdicts_pause_a_lens(tmp_path, statuses):
    base = _base(tmp_path, {"one": DAILY, "two": DAILY}, history("one", *statuses))
    assert _due(base, THU) == {"two": "scheduled"}


@pytest.mark.parametrize("statuses", [
    ("rejected", "rejected"),
    ("rejected", "rejected", "ok", "rejected"),
    ("rejected", "rejected", "empty", "rejected", "rejected"),
    ("rejected", "rejected", "rejected", "ok"),
    ("rejected", "rejected", "rejected", "empty"),
    ("error", "error", "error"),
    ("rejected", "error", "error", "rejected"),
], ids=["two", "ok-resets", "empty-resets", "lifted-by-ok", "lifted-by-empty", "errors", "errors-are-no-verdict"])
def test_fewer_than_three_in_a_row_leaves_it_due(tmp_path, statuses):
    base = _base(tmp_path, {"one": DAILY}, history("one", *statuses))
    assert _due(base, THU) == {"one": "scheduled"}


def test_several_runs_of_one_day_each_count(tmp_path):
    base = _base(tmp_path, {"one": DAILY}, [("one", THU - dt.timedelta(days=1), "rejected")] * 3)
    assert _due(base, THU) == {}


def test_the_pause_counts_runs_up_to_the_day_asked_about(tmp_path):
    runs = history("one", "rejected", "rejected", "rejected", end=-3)     # the last is after THU
    base = _base(tmp_path, {"one": DAILY}, runs)
    assert _due(base, THU - dt.timedelta(days=1)) == {"one": "scheduled"}
    assert _due(base, THU + dt.timedelta(days=4)) == {}


def test_a_line_nobody_can_read_changes_no_count(tmp_path):
    base = _base(tmp_path, {"one": DAILY}, history("one", "rejected", "rejected", "rejected"))
    path = base / lens_due.RUNS
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([*lines[:2], "{not json", "[]", lines[2]]) + "\n", encoding="utf-8")
    assert _due(base, THU) == {}


def test_a_paused_weekly_lens_gets_no_retry(tmp_path):
    week = dt.timedelta(days=7)
    runs = [("one", THU - 3 * week, "rejected"), ("one", THU - 2 * week, "rejected"),
            ("one", THU - week, "rejected"), ("one", THU, "error")]
    base = _base(tmp_path, {"one": WEEKLY_THU}, runs)
    assert _due(base, THU + dt.timedelta(days=1)) == {}


def test_paused_lists_the_lenses_their_runs_paused(tmp_path, capsys):
    runs = (history("one", "rejected", "rejected", "rejected") + history("two", "rejected", "rejected")
            + history("off", "rejected", "ok"))
    base = _base(tmp_path, {"one": DAILY, "two": DAILY, "off": {**DAILY, "status": "paused"}}, runs)
    try:
        code = lens_due.main(["--paused", "--base", str(base)])
    except SystemExit as stop:
        code = stop.code
    said = capsys.readouterr()
    assert code == 0, said.err
    assert [line.split()[0] for line in said.out.splitlines() if line.strip()] == ["one"]


# --- the step of the lens tick --------------------------------------------------------


def paused_world(make_world):
    run = LensRun(make_world())
    run.lens("dry-beds")
    for ago in (3, 2, 1):
        run.result("dry-beds", "rejected", when=dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=ago))
    return run


def test_the_tick_owes_no_paused_lens(make_world):
    run = paused_world(make_world)
    run.w.begin("agent-lens")
    assert run.w.owed("agent-lens", "lenses") == []


def test_a_paused_lens_asked_for_by_name_is_owed(make_world):
    run = paused_world(make_world)
    run.w.begin("agent-lens", "lens=dry-beds")
    assert run.w.owed("agent-lens", "lenses") == ["dry-beds"]


# --- lint G.5 ------------------------------------------------------------------------


def lint_base(tmp_path, **lenses) -> LintBase:
    """`lens_id=[(days ago, status), …]`, every lens active and daily."""
    base = LintBase(tmp_path).skeleton()
    rows = []
    for lens_id, runs in lenses.items():
        lens_id = lens_id.replace("_", "-")
        base.put(f"_system/registries/lenses/{lens_id}/prompt.md",
                 f"---\nid: {lens_id}\nstatus: active\ncadence: daily\n---\n\n# {lens_id}\n")
        rows += [{"lens_id": lens_id, "run_at": f"{day(ago)}T00:00:00Z", "status": status} for ago, status in runs]
    base.put(RUNS, "".join(json.dumps(row) + "\n" for row in rows))
    base.commit("lenses")
    return base


def add_run(base: LintBase, lens_id: str, status: str, ago: int = 0) -> None:
    row = {"lens_id": lens_id, "run_at": f"{day(ago)}T00:00:00Z", "status": status}
    base.put(RUNS, base.read(RUNS) + json.dumps(row) + "\n")


def about(base: LintBase, lens_id: str) -> list:
    return [item for item in open_items(base.read(QUEUE)) if lens_id in item["text"]]


REJECTED = [(3, "rejected"), (2, "rejected"), (1, "rejected")]


def test_g5_keeps_one_question_per_paused_lens_over_the_nights(tmp_path):
    base = lint_base(tmp_path, dry_beds=REJECTED, quiet_corners=REJECTED, fine_one=[(1, "ok")])
    base.night("--only", "G.5")
    first = base.read(QUEUE)
    base.night("--only", "G.5")
    base.night("--only", "G.5")
    assert base.read(QUEUE) == first
    assert len(about(base, "dry-beds")) == 1 and len(about(base, "quiet-corners")) == 1
    assert about(base, "dry-beds")[0] != about(base, "quiet-corners")[0]
    assert about(base, "fine-one") == []


@pytest.mark.parametrize("verdict", ["ok", "empty"])
def test_g5_closes_the_question_when_a_good_verdict_comes_with_nothing_due(tmp_path, verdict):
    base = lint_base(tmp_path, dry_beds=REJECTED)
    base.night("--only", "G.5")
    assert len(about(base, "dry-beds")) == 1
    add_run(base, "dry-beds", verdict)             # it ran today: no lens is due
    base.night("--only", "G.5")
    assert about(base, "dry-beds") == []
    assert "dry-beds" in base.read(ARCHIVE)


def test_g5_keeps_the_question_when_only_an_error_follows(tmp_path):
    base = lint_base(tmp_path, dry_beds=REJECTED)
    base.night("--only", "G.5")
    add_run(base, "dry-beds", "error")
    base.night("--only", "G.5")
    assert len(about(base, "dry-beds")) == 1


@pytest.mark.parametrize("runs", [[], [(2, "rejected"), (1, "rejected")]], ids=["never-run", "two-rejections"])
def test_g5_finds_nothing_in_a_lens_that_is_not_paused(tmp_path, runs):
    base = lint_base(tmp_path, dry_beds=runs)
    report = base.night("--only", "G.5")
    assert report.status("G.5") == "nothing", report.results
    assert about(base, "dry-beds") == []


PROMPT = "_system/registries/lenses/dry-beds/prompt.md"


def spoil_prompt(base: LintBase) -> None:
    base.put(PROMPT, "---\nid: [dry-beds\nstatus: active\n---\n\n# dry-beds\n")


def spoil_history(base: LintBase) -> None:
    (base.root / RUNS).write_bytes(b"\xff\xfe not a history\n")


def lose_registry(base: LintBase) -> None:
    shutil.rmtree(base.root / "_system/registries/lenses")


@pytest.mark.parametrize("spoil", [spoil_prompt, spoil_history, lose_registry],
                         ids=["broken-prompt", "unreadable-history", "no-registry"])
def test_g5_keeps_the_question_while_the_state_cannot_be_read(tmp_path, spoil):
    base = lint_base(tmp_path, dry_beds=REJECTED)
    base.night("--only", "G.5")
    spoil(base)
    base.night("--only", "G.5")
    assert len(about(base, "dry-beds")) == 1
    assert "dry-beds" not in base.read(ARCHIVE)


def test_g5_closes_the_question_of_a_lens_the_owner_paused(tmp_path):
    base = lint_base(tmp_path, dry_beds=REJECTED)
    base.night("--only", "G.5")
    base.put(PROMPT, base.read(PROMPT).replace("status: active", "status: paused"))
    base.night("--only", "G.5")
    assert about(base, "dry-beds") == []


def test_g5_one_broken_lens_does_not_hold_another_open(tmp_path):
    base = lint_base(tmp_path, dry_beds=REJECTED, quiet_corners=REJECTED)
    base.night("--only", "G.5")
    spoil_prompt(base)
    add_run(base, "quiet-corners", "ok")
    base.night("--only", "G.5")
    assert len(about(base, "dry-beds")) == 1 and about(base, "quiet-corners") == []
