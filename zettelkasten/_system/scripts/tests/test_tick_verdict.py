"""An incomplete run says so in everything it delivers — and is still delivered.

The closing step records and never judges anew: one verdict, sealed before delivery
starts, repeated in the telemetry line, in the commit, in the squash body and in the
final status the prompt prints. None of it may change an exit code or a tick's
state: a run that loses its work because its own bookkeeping objected is worse than
one with no bookkeeping.

Every close here is the real `close-tick.sh` against a real bare `origin`.
"""

from __future__ import annotations

import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_steps_fixtures as rsf  # noqa: E402
import test_scheduler_finalize as tsf  # noqa: E402
import test_tick_reliability as ttr  # noqa: E402
from run_steps_fixtures import (  # noqa: E402,F401
    _no_outer_session, _trees, final_status, make_clone, make_instance, trailer)

sys.path.insert(0, str(rsf.REPO_ROOT / "scripts"))
from lib import tick_identity  # noqa: E402

DONE = {"A.1": "done", "A.2": "done"}
LEFT_OUT = {"A.1": "done"}
SUCCESS = ["final status: success"]
PARTIAL = ["final status: partial (missing: lint/A.2)"]
LOG = "_system/state/log_lint.md"


def _work(inst: rsf.Instance, text: str = "ran\n") -> None:
    """What the run itself wrote, so that there is something to deliver."""
    rsf.put_text(inst.base / LOG, text)


def _closed(inst: rsf.Instance, results: dict | None) -> SimpleNamespace:
    """Open a tick, leave the ledger `results` describes (None: no ledger), close."""
    opened = inst.open_tick()
    if results is not None:
        inst.put_ledger(results, opened_at=opened)
    _work(inst)
    res = inst.close()
    return SimpleNamespace(inst=inst, code=res.returncode, out=res.stdout,
                           log=res.stdout + res.stderr)


@pytest.fixture
def inst(tmp_path: Path, make_instance) -> rsf.Instance:  # noqa: F811
    instance = make_instance(tmp_path)
    instance.open_tick()
    return instance


@pytest.fixture
def clone(tmp_path: Path, make_clone) -> rsf.Instance:  # noqa: F811
    return make_clone(tmp_path)


# --- the telemetry line --------------------------------------------------------------


def _measure(inst: rsf.Instance, results: dict) -> tuple[dict, str]:
    inst.put_ledger(results, opened_at=inst.tick()["opened_at"])
    res = inst.record_telemetry()
    assert res.returncode == 0, res.stderr
    [line] = inst.lines()
    return line, res.stdout


def test_a_complete_run_is_recorded_as_complete(inst: rsf.Instance) -> None:
    line, out = _measure(inst, DONE)
    assert line["steps_complete"] is True
    assert (line["steps_missing"], line["steps_degraded"]) == ([], [])
    assert "steps_note" not in line
    assert "INCOMPLETE" not in out


def test_an_incomplete_run_names_its_steps(inst: rsf.Instance) -> None:
    line, out = _measure(inst, LEFT_OUT)
    assert line["steps_complete"] is False
    assert line["steps_missing"] == ["lint/A.2"]
    assert ("record-telemetry: INCOMPLETE — missing: lint/A.2; final status: partial"
            in out.splitlines())


def test_a_degraded_step_is_listed_apart_and_is_not_missing(inst: rsf.Instance) -> None:
    line, out = _measure(inst, {**DONE, "A.2": "degraded"})
    assert line["steps_complete"] is True
    assert (line["steps_missing"], line["steps_degraded"]) == ([], ["lint/A.2"])
    assert "INCOMPLETE" not in out


def test_one_run_is_one_line_however_often_it_is_closed(inst: rsf.Instance) -> None:
    _measure(inst, LEFT_OUT)
    before = inst.telemetry.read_bytes()
    inst.set_results(A_2="done")
    assert inst.record_telemetry().returncode == 0
    assert inst.telemetry.read_bytes() == before


def test_the_next_run_gets_a_line_of_its_own(inst: rsf.Instance) -> None:
    _measure(inst, LEFT_OUT)
    opened = inst.open_tick(session="sess-tick-2", opened_at=time.time() + 60)
    inst.put_ledger(DONE, session="sess-tick-2", opened_at=opened)
    assert inst.record_telemetry(session="sess-tick-2").returncode == 0
    assert [x["steps_complete"] for x in inst.lines()] == [False, True]


@pytest.mark.parametrize("first_session", [rsf.SESSION, None])
def test_without_a_session_id_the_opening_time_tells_the_runs_apart(
        inst: rsf.Instance, first_session) -> None:
    opened = inst.tick()["opened_at"]
    inst.put_ledger(LEFT_OUT, opened_at=opened)
    assert inst.record_telemetry(session=first_session).returncode == 0
    [line] = inst.lines()
    assert line["steps_missing"] == ["lint/A.2"]
    before = inst.telemetry.read_bytes()
    assert inst.record_telemetry(session=None).returncode == 0
    assert inst.telemetry.read_bytes() == before, "the same tick"

    inst.open_tick(session=None, opened_at=opened + 60)
    assert inst.record_telemetry(session=None).returncode == 0
    assert len(inst.lines()) == 2, "the next one"


def test_the_next_tick_of_the_same_session_needs_a_run_of_its_own(inst: rsf.Instance) -> None:
    _measure(inst, DONE)
    inst.open_tick(opened_at=time.time() + 60)
    assert inst.record_telemetry().returncode == 0
    assert [(x["steps_complete"], x["steps_missing"]) for x in inst.lines()] == [
        (True, []), (False, ["lint/begin"])]


@pytest.mark.parametrize("mode, questions", [(("--mode", "dry-run"), 0), ((), 1)],
                         ids=["dry", "real"])
def test_the_close_of_a_dry_run_writes_no_question(
        inst: rsf.Instance, mode: tuple, questions: int) -> None:
    """No gate was asked, so the verdict is made here."""
    inst.begin("lint", *mode)
    assert inst.record_telemetry().returncode == 0
    assert inst.lines()[-1]["steps_missing"] == ["lint/A.1", "lint/A.2"]
    assert inst.open_questions() == questions


@pytest.mark.parametrize("days, questions", [(30, 0), (-30, 1)], ids=["ahead", "gone by"])
def test_the_close_respects_a_question_put_off(
        inst: rsf.Instance, days: int, questions: int) -> None:
    rsf.put_text(inst.archive, rsf.put_off((date.today() + timedelta(days=days)).isoformat()))
    line, _ = _measure(inst, LEFT_OUT)
    assert line["steps_missing"] == ["lint/A.2"]
    assert inst.open_questions() == questions


def _corrupt_ledger(inst: rsf.Instance) -> None:
    rsf.put_text(inst.ledger_path(), "{half")


def _unreadable_registry(inst: rsf.Instance) -> None:
    rsf.put_text(inst.root / "scripts/scheduler/run-steps.json", "[]")


def _raising_check(inst: rsf.Instance) -> None:
    rsf.put_text(inst.root / "scripts/scheduler/step_checks.py",
                   "def lint_scan(*args, **kwargs):\n    raise RuntimeError('boom')\n")


def _no_tool(inst: rsf.Instance) -> None:
    script = inst.root / "scripts/scheduler/run_steps.py"
    if script.exists():
        script.unlink()


HANGING = """\
import time


def lint_scan(ctx, step):
    time.sleep(12)
    return {"status": "done", "items": {}, "detail": ""}
"""

# The limit is a constant of the module and has no option; this is its only seam.
SHORT_LIMIT = """\
import sys
sys.path.insert(0, "scripts/scheduler")
import record_tick_telemetry as telemetry
assert 0 < telemetry.SEAL_TIMEOUT_S <= 120
telemetry.SEAL_TIMEOUT_S = float(sys.argv[1])
raise SystemExit(telemetry.main(["lint"]))
"""


@pytest.mark.parametrize("hangs", [True, False])
def test_a_check_that_hangs_does_not_hold_the_close(inst: rsf.Instance, hangs: bool) -> None:
    inst.put_ledger(DONE, opened_at=inst.tick()["opened_at"])
    if hangs:
        rsf.put_text(inst.root / "scripts/scheduler/step_checks.py", HANGING)
    res = inst.run(sys.executable, "-c", SHORT_LIMIT, "2" if hangs else "60")
    assert res.returncode == 0, res.stderr
    [line] = inst.lines()
    assert line["steps_complete"] is not hangs, "waited for the check to end"
    assert bool(line.get("steps_note")) is hangs


BREAKAGES = [_corrupt_ledger, _unreadable_registry, _raising_check, _no_tool]


@pytest.mark.parametrize("break_it", BREAKAGES, ids=lambda f: f.__name__.strip("_"))
def test_a_broken_verification_is_a_line_with_a_note_and_exit_zero(
        inst: rsf.Instance, break_it) -> None:
    inst.put_ledger(DONE, opened_at=inst.tick()["opened_at"])
    break_it(inst)
    res = inst.record_telemetry()
    assert res.returncode == 0
    assert "Traceback" not in res.stderr, res.stderr
    [line] = inst.lines()
    assert line["steps_complete"] is False
    assert line["steps_note"].strip()
    assert "INCOMPLETE" in res.stdout and "final status: partial" in res.stdout


@pytest.mark.parametrize("file_routine, ledger", [
    ("lint", {"session": rsf.OTHER_SESSION, "opened_at": 1.0}),
    ("process", {"routine": "process"}),
], ids=["yesterday's run", "another routine"])
def test_a_ledger_that_is_not_this_runs_proves_nothing(
        inst: rsf.Instance, file_routine: str, ledger: dict) -> None:
    kept = {"opened_at": inst.tick()["opened_at"], **ledger}
    inst.put_ledger(DONE, file_routine=file_routine, **kept)
    assert inst.record_telemetry().returncode == 0
    [line] = inst.lines()
    assert (line["steps_complete"], line["steps_missing"]) == (False, ["lint/begin"])


# --- an incomplete tick, delivered ---------------------------------------------------


@pytest.fixture(scope="module")
def partial(tmp_path_factory, make_clone) -> SimpleNamespace:  # noqa: F811
    """A run that did one step of two and never reached its gate."""
    return _closed(make_clone(tmp_path_factory.mktemp("partial")), LEFT_OUT)


@pytest.fixture(scope="module")
def complete(tmp_path_factory, make_clone) -> SimpleNamespace:  # noqa: F811
    """A run that did everything, on a queue where the question already stands."""
    clone_ = make_clone(tmp_path_factory.mktemp("complete"))
    rsf.put_text(clone_.queue, rsf.EMPTY_QUEUE + rsf.OPEN_QUESTION)
    clone_.git("commit", "-q", "-am", "the question of an earlier night")
    clone_.git("push", "-q", "origin", "main")
    return _closed(clone_, DONE)


@pytest.fixture(scope="module")
def silent(tmp_path_factory, make_clone) -> SimpleNamespace:  # noqa: F811
    """A run that never even began its ledger, in a base with a name of its own."""
    return _closed(make_clone(tmp_path_factory.mktemp("silent"), base_name="brain"), None)


def test_an_incomplete_run_is_delivered_and_closed_as_ever(partial: SimpleNamespace) -> None:
    assert partial.code == 0, partial.log
    assert partial.inst.delivered(LOG) == "ran\n"
    assert partial.inst.tick()["state"] == "closed"
    assert '"steps_missing": ["lint/A.2"]' in partial.inst.delivered(
        "_system/state/tick-telemetry.jsonl")


def test_the_final_status_is_the_verdict(partial: SimpleNamespace,
                                         complete: SimpleNamespace) -> None:
    assert final_status(partial.out) == PARTIAL
    assert final_status(complete.out) == SUCCESS


def test_the_commit_names_what_is_missing_beside_the_identity(partial: SimpleNamespace) -> None:
    message = partial.inst.delivered_message()
    assert trailer(message) == "lint/A.2", message
    assert tick_identity.parse(message).status == "valid", message
    assert "Tick-Incomplete" not in message.splitlines()[0]


def test_a_complete_commit_carries_no_such_line(complete: SimpleNamespace) -> None:
    assert complete.code == 0, complete.log
    assert complete.inst.lines()[-1]["steps_complete"] is True
    assert "Tick-Incomplete" not in complete.inst.delivered_message()


def test_a_run_without_a_ledger_names_the_missing_begin(silent: SimpleNamespace) -> None:
    assert silent.code == 0, silent.log
    assert silent.inst.lines()[-1]["steps_missing"] == ["lint/begin"]
    assert trailer(silent.inst.delivered_message()) == "lint/begin"
    assert final_status(silent.out) == ["final status: partial (missing: lint/begin)"]


def test_a_broken_verification_does_not_stop_the_delivery(clone: rsf.Instance) -> None:
    opened = clone.open_tick()
    clone.put_ledger(DONE, opened_at=opened)
    _corrupt_ledger(clone)
    _work(clone)
    res = clone.close()
    assert res.returncode == 0, res.stdout + res.stderr
    assert clone.delivered(LOG) == "ran\n"
    assert clone.tick()["state"] == "closed"
    assert trailer(clone.delivered_message()) == "unverified"
    assert final_status(res.stdout) == ["final status: partial (unverified)"]


def test_several_missing_steps_are_joined_by_a_comma(clone: rsf.Instance) -> None:
    assert _closed(clone, {}).code == 0
    assert trailer(clone.delivered_message()) == "lint/A.1, lint/A.2"


@pytest.mark.parametrize("in_a_tick", [True, False], ids=["the tick failed", "no tick"])
def test_a_failure_note_carries_no_trailer(clone: rsf.Instance, in_a_tick: bool) -> None:
    if in_a_tick:
        clone.open_tick()
    res = clone.run("bash", "scripts/scheduler/ship-failure-note.sh", "sync blocked",
                    "lint-nightly")
    assert res.returncode == 0, res.stdout + res.stderr
    message = clone.delivered_message()
    assert message.startswith("scheduler/failure:")
    assert trailer(message) is None
    if in_a_tick:
        assert clone.tick()["state"] == "closed"
        assert final_status(res.stdout) == ["final status: partial (failure: sync blocked)"]


@pytest.mark.parametrize("results, kept", [(LEFT_OUT, "lint/A.2"), (DONE, None)],
                         ids=["incomplete", "complete"])
def test_a_failure_note_keeps_the_trailer_of_the_work_it_folds(
        clone: rsf.Instance, results: dict, kept) -> None:
    """The close committed and could not push; the note then delivers that commit."""
    opened = clone.open_tick()
    clone.put_ledger(results, opened_at=opened)
    _work(clone)
    assert clone.record_telemetry().returncode == 0
    assert clone.lines()[-1]["steps_complete"] is (kept is None)
    assert clone.run("bash", "scripts/scheduler/stage.sh").returncode == 0
    body = ["-m", f"Tick-Incomplete: {kept}"] if kept else []
    clone.git("commit", "-q", "-m", "scheduler/lint: 1 file(s) updated [scheduled]", *body)

    res = clone.run("bash", "scripts/scheduler/ship-failure-note.sh", "push refused",
                    "lint-nightly")
    assert res.returncode == 0, res.stdout + res.stderr
    assert clone.delivered(LOG) == "ran\n"
    assert trailer(clone.delivered_message()) == kept
    assert final_status(res.stdout) == ["final status: partial (failure: push refused)"]


def test_a_direct_delivery_outside_a_tick_carries_no_trailer(clone: rsf.Instance) -> None:
    _work(clone)
    res = clone.run("bash", "scripts/scheduler/finalize-tick.sh", "scheduler/lint")
    assert res.returncode == 0, res.stdout + res.stderr
    assert clone.delivered(LOG) == "ran\n"
    assert trailer(clone.delivered_message()) is None


def test_an_older_prompt_that_delivers_by_itself_carries_the_verdict(
        clone: rsf.Instance) -> None:
    """Prompts pasted before the one closing command call the two scripts in turn."""
    opened = clone.open_tick()
    clone.put_ledger(LEFT_OUT, opened_at=opened)
    _work(clone)
    assert clone.record_telemetry().returncode == 0
    res = clone.run("bash", "scripts/scheduler/finalize-tick.sh", "scheduler/lint")
    assert res.returncode == 0, res.stdout + res.stderr
    assert trailer(clone.delivered_message()) == "lint/A.2"


def test_the_verdict_of_one_run_does_not_stick_to_the_next(clone: rsf.Instance) -> None:
    assert final_status(_closed(clone, LEFT_OUT).out) == PARTIAL
    opened = clone.open_tick(session="sess-tick-2", opened_at=time.time() + 60)
    clone.put_ledger(DONE, session="sess-tick-2", opened_at=opened)
    _work(clone, "ran again\n")
    res = clone.close(session="sess-tick-2")
    assert res.returncode == 0, res.stdout + res.stderr
    assert final_status(res.stdout) == SUCCESS
    assert trailer(clone.delivered_message()) is None


# --- the standing question --------------------------------------------------------------


def test_the_close_raises_the_question_when_the_gate_never_ran(
        partial: SimpleNamespace, silent: SimpleNamespace) -> None:
    for run in (partial, silent):
        assert run.inst.open_questions() == 1, run.inst.queue.read_text(encoding="utf-8")
        queue = run.inst.queue.read_text(encoding="utf-8")
        assert rsf.OWNER_LINE in queue
        assert run.inst.delivered("_system/state/CLARIFICATIONS.md") == queue


def test_the_question_names_the_routine_that_skipped(clone: rsf.Instance) -> None:
    opened = clone.open_tick("scheduler/process")
    clone.put_ledger(DONE, routine="process", opened_at=opened)
    _work(clone)
    res = clone.close("scheduler/process")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "maintain/begin" in clone.lines()[-1]["steps_missing"]
    assert clone.open_questions("maintain") == 1


def test_a_second_such_night_keeps_one_question(clone: rsf.Instance) -> None:
    for night, session in enumerate(("night-1", "night-2")):
        clone.open_tick(session=session, opened_at=time.time() + 60 * night)
        _work(clone, f"{session}\n")
        assert clone.close(session=session).returncode == 0
        assert clone.open_questions() == 1
    assert len(clone.lines()) == 2


def test_a_run_whose_gate_gave_its_verdict_gets_no_question_from_the_close(
        clone: rsf.Instance) -> None:
    """The gate asks under the skill's own lock; the close must not ask beside it."""
    clone.open_tick()
    clone.begin_scans(A_1="done")
    assert clone.steps("verify", "lint").returncode == 1
    assert clone.steps("verify", "lint").returncode == 0
    _work(clone)
    assert clone.open_questions() == 1, "the gate asked"
    before = clone.queue.read_bytes()
    res = clone.close()
    assert res.returncode == 0, res.stdout + res.stderr
    assert clone.lines()[-1]["steps_missing"] == ["lint/A.2"]
    assert final_status(res.stdout) == PARTIAL
    assert clone.queue.read_bytes() == before


def test_a_gate_that_was_sent_back_and_never_returned_counts_as_not_run(
        clone: rsf.Instance) -> None:
    clone.open_tick()
    clone.begin_scans(A_1="done")
    assert clone.steps("verify", "lint").returncode == 1
    _work(clone)
    assert clone.close().returncode == 0
    assert clone.open_questions() == 1


MANIFEST = ("verify", "lint", "--phase", "manifest")


def _with_manifest(clone: rsf.Instance) -> Path:
    """The clone's registry gains a step only the end can prove."""
    path = clone.root / "scripts" / "scheduler" / "run-steps.json"
    rsf.put_json(path, rsf.small_registry(
        rsf.step("A.1"), rsf.step("A.2"),
        rsf.step("A.3", phase="manifest", after_gate=True)))
    clone.git("commit", "-q", "-am", "a manifest step")
    clone.git("push", "-q", "origin", "main")
    return path


@pytest.mark.parametrize("calls, manifest, asked", [
    (0, None, 1), (1, None, 1), (0, "done", 0)],
    ids=["never verified", "failed once", "done but never verified"])
def test_an_after_gate_group_without_a_verdict_is_judged_by_the_close(
        clone: rsf.Instance, calls: int, manifest, asked: int) -> None:
    _with_manifest(clone)
    clone.open_tick()
    clone.begin_scans(A_1="done", A_2="done")
    assert clone.steps("verify", "lint").returncode == 0
    for _ in range(calls):
        assert clone.steps(*MANIFEST).returncode == 1
    if manifest:
        clone.set_results(A_3=manifest)
    _work(clone)
    assert clone.open_questions() == 0
    res = clone.close()
    assert res.returncode == 0, res.stdout + res.stderr
    assert clone.lines()[-1]["steps_missing"] == (["lint/A.3"] if asked else [])
    assert clone.open_questions() == asked


@pytest.mark.parametrize("group", [("verify", "lint"), MANIFEST], ids=["gate", "after-gate"])
def test_a_group_whose_verification_broke_is_judged_by_the_close(
        clone: rsf.Instance, group: tuple) -> None:
    registry = _with_manifest(clone)
    clone.open_tick()
    clone.begin_scans(A_1="done", A_3="done")
    if group == MANIFEST:
        clone.set_results(A_2="done", A_3="failed")
        assert clone.steps("verify", "lint").returncode == 0
    good = registry.read_text(encoding="utf-8")
    rsf.put_text(registry, "{half")
    assert clone.steps(*group).returncode == 2
    rsf.put_text(registry, good)
    _work(clone)
    assert clone.open_questions() == 0
    assert clone.close().returncode == 0
    assert clone.lines()[-1]["steps_missing"] == [
        "lint/A.3" if group == MANIFEST else "lint/A.2"]
    assert clone.open_questions() == 1


def test_a_complete_close_neither_archives_nor_edits_an_open_question(
        complete: SimpleNamespace) -> None:
    inst_ = complete.inst
    assert inst_.lines()[-1]["steps_complete"] is True
    assert inst_.queue.read_text(encoding="utf-8") == rsf.EMPTY_QUEUE + rsf.OPEN_QUESTION
    assert not inst_.archive.exists()


# --- tick_state.py ------------------------------------------------------------------------


@pytest.mark.parametrize("results, status", [(DONE, SUCCESS), (LEFT_OUT, PARTIAL)],
                         ids=["complete", "incomplete"])
def test_closing_the_record_prints_the_final_status(
        inst: rsf.Instance, results: dict, status: list) -> None:
    """The connector delivery (Step 5b) closes the record with this command."""
    _measure(inst, results)
    kept = inst.run(sys.executable, "scripts/scheduler/tick_state.py", "set", "needs-mcp")
    assert (kept.returncode, final_status(kept.stdout)) == (0, [])
    res = inst.run(sys.executable, "scripts/scheduler/tick_state.py", "set", "closed",
                   "delivered-mcp")
    assert res.returncode == 0
    assert final_status(res.stdout) == status
    assert (inst.tick()["state"], inst.tick()["detail"]) == ("closed", "delivered-mcp")


@pytest.mark.parametrize("sealed", ["this tick", "an earlier tick", None])
def test_a_close_that_is_not_a_proven_success_never_says_success(
        inst: rsf.Instance, sealed) -> None:
    """A failure after a complete run; a verdict of another night; no verdict."""
    if sealed:
        _measure(inst, DONE)
    if sealed == "an earlier tick":
        inst.open_tick(session="sess-tick-2", opened_at=time.time() + 60)
    detail = "failure: finalize-tick failed" if sealed == "this tick" else "delivered"
    res = inst.run(sys.executable, "scripts/scheduler/tick_state.py", "set", "closed", detail)
    assert res.returncode == 0
    reason = detail if sealed == "this tick" else "unverified"
    assert final_status(res.stdout) == [f"final status: partial ({reason})"]
    assert inst.tick()["state"] == "closed"


# --- the trailer on its way to main ---------------------------------------------------------


IDENTITY = f"{tick_identity.BASE_KEY}: {'a' * 40}\n{tick_identity.RUN_KEY}: run-1"


@pytest.mark.parametrize("body, kept", [
    (f"{IDENTITY}\nTick-Incomplete: lint/A.2", "lint/A.2"),
    (f"{IDENTITY}\n\nTick-Incomplete: lint/A.2", "lint/A.2"),
    ("Tick-Incomplete: lint/A.2", "lint/A.2"),
    (IDENTITY, None),
], ids=["with identity", "in its own paragraph", "without identity", "complete"])
def test_the_squash_body_keeps_the_trailer(clone: rsf.Instance, body: str, kept) -> None:
    clone.git("commit", "-q", "--allow-empty", "-m", "scheduler/lint: x [scheduled]", "-m", body)
    res = clone.run(sys.executable, "scripts/lib/tick_identity.py", "squash-body")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines()[0] == tick_identity.SQUASH_LEAD
    assert trailer(res.stdout) == kept, res.stdout
    ident = tick_identity.parse(res.stdout)
    assert (ident.status, ident.run) == (
        ("valid", "run-1") if IDENTITY in body else ("absent", ""))


@pytest.mark.parametrize("results, kept", [(LEFT_OUT, "lint/A.2"), (DONE, None)],
                         ids=["incomplete", "complete"])
def test_a_routines_delivery_hands_the_trailer_to_the_squash(
        tmp_path: Path, clone: rsf.Instance, results: dict, kept) -> None:
    _, gh_env = tsf._install_fake_gh(tmp_path, clone.origin)
    opened = clone.open_tick()
    rsf.put_text(clone.root / ".scheduler-state" / "start-branch", "claude/sandbox-1\n")
    clone.put_ledger(results, opened_at=opened)
    _work(clone)
    res = clone.close(env=gh_env)
    assert res.returncode == 0, res.stdout + res.stderr
    body = (tmp_path / "fake-gh-state" / "merge-body").read_text(encoding="utf-8")
    assert trailer(body) == kept, body
    assert tick_identity.parse(body).status == "valid", body
    assert final_status(res.stdout) == (PARTIAL if kept else SUCCESS)


# --- checkpoint, conflict, the guard ----------------------------------------------------------


def test_the_checkpoint_seals_nothing_and_judges_nothing(clone: rsf.Instance) -> None:
    opened = clone.open_tick("scheduler/process")
    clone.put_ledger(LEFT_OUT, routine="process", opened_at=opened)
    ledger = clone.ledger_path("process").read_bytes()
    _work(clone)
    first = clone.close("scheduler/process", "--checkpoint")
    assert first.returncode == 0, first.stdout + first.stderr
    assert trailer(clone.delivered_message()) is None
    assert "INCOMPLETE" not in first.stdout
    assert clone.ledger_path("process").read_bytes() == ledger
    assert final_status(first.stdout) == []
    assert clone.lines() == []
    assert clone.open_questions("process") + clone.open_questions("maintain") == 0
    assert clone.tick()["state"] == "open"

    # Both are judged once, by the close that comes after maintain.
    _work(clone, "ran, then maintain was skipped\n")
    last = clone.close("scheduler/process")
    assert last.returncode == 0, last.stdout + last.stderr
    [line] = clone.lines()
    assert line["steps_missing"] == ["process/A.2", "maintain/begin"]
    assert trailer(clone.delivered_message()) == "process/A.2, maintain/begin"


@pytest.mark.parametrize("results, status, kept", [
    (LEFT_OUT, PARTIAL, "lint/A.2"), (DONE, SUCCESS, None)], ids=["incomplete", "complete"])
def test_resuming_a_conflict_does_not_reopen_the_verdict(
        tmp_path: Path, clone: rsf.Instance, results: dict, status: list, kept) -> None:
    ttr._overlap(tmp_path, clone.root, clone.origin)
    opened = clone.open_tick()
    clone.put_ledger(results, opened_at=opened)
    first = clone.close()
    assert first.returncode == 3, first.stdout + first.stderr
    assert final_status(first.stdout) == [], "the tick is not over"
    [sealed] = clone.lines()
    assert sealed["steps_missing"] == ([kept] if kept else [])

    # Between the two calls the ledger says something else; the verdict stands.
    clone.set_results(A_1="failed" if kept is None else "done", A_2="done")
    rsf.put_text(clone.root / ttr.SHARED, "status: main\nnote: tick\n")
    second = clone.close()
    assert second.returncode == 0, second.stdout + second.stderr
    assert clone.lines() == [sealed]
    assert trailer(clone.delivered_message()) == kept
    assert final_status(second.stdout) == status


def test_the_guards_own_close_records_the_incomplete_tick(clone: rsf.Instance) -> None:
    """The guard closes from a hook, where no session id is in the environment: the
    ledger is still this tick's, so the step is named and not a missing begin."""
    clone.open_tick()
    clone.begin_scans(A_1="done")
    _work(clone)
    for _ in range(ttr_nudges()):
        assert ttr._stop(clone.root, session=rsf.SESSION)["decision"] == "block"
    assert ttr._stop(clone.root, session=rsf.SESSION) is None
    assert clone.tick()["state"] == "closed"
    assert clone.delivered(LOG) == "ran\n"
    [line] = clone.lines()
    assert (line["steps_complete"], line["steps_missing"]) == (False, ["lint/A.2"])
    assert trailer(clone.delivered_message()) == "lint/A.2"
    assert clone.open_questions() == 1


def ttr_nudges() -> int:
    source = ttr.GUARD.read_text(encoding="utf-8")
    return int(re.search(r"(?m)^MAX_NUDGES = (\d+)$", source).group(1))
