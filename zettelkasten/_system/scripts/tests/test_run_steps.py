"""The registry of mandatory steps and the ledger that proves they ran.

`scripts/scheduler/run-steps.json` says what each routine owes; `run_steps.py`
freezes that list, compares it with the results programs leave, names what is
missing once, and hands a verdict to the closing step. The property under test
throughout is one: a step that was not done can never read as done — not through a
stale ledger, an empty selector, a broken tool, or a second `begin`.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import shutil
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_steps_fixtures as rsf  # noqa: E402
from run_steps_fixtures import (  # noqa: E402,F401
    _no_outer_session, _trees, make_instance, step, small_registry)
from tests.step_checks_fixtures import (  # noqa: E402,F401
    MaintainRun, ProcessRun, World, make_world)

DONE = {"A.1": "done", "A.2": "done"}


@pytest.fixture
def inst(tmp_path: Path, make_instance) -> rsf.Instance:  # noqa: F811
    """A lint tick open for this session, on the two-step registry."""
    instance = make_instance(tmp_path)
    instance.open_tick()
    return instance


@pytest.fixture(scope="module")
def registry() -> dict:
    assert rsf.REGISTRY.is_file(), "missing feature: scripts/scheduler/run-steps.json"
    return rsf.read_json(rsf.REGISTRY)


def missing_lines(output: str) -> dict[str, str]:
    """`{step id: its whole MISSING line}`."""
    return {m.group(1): m.group(0)
            for m in re.finditer(r"(?m)^MISSING (\S+) .*$", output)}


# --- the shipped registry --------------------------------------------------------


ENTRY_LINE = ("`AGENTS.md` at the root of this repository is part of this run's contract. "
              "If its text is not in your context, read it now.")


def _entry_line_defect(prompt: str) -> str:
    """Why a tick prompt does not send its run to the entry before anything
    else, or ""."""
    text = " ".join(prompt.split())
    at = text.find(ENTRY_LINE)
    if at < 0:
        return "the line is missing"
    first_command = text.find("bash scripts/")
    if 0 <= first_command < at:
        return "a command stands before the line"
    return ""


@pytest.mark.parametrize("path", sorted(
    p for p in (rsf.REPO_ROOT / "integrations" / "scheduler").glob("*.md")
    if p.name != "README.md"), ids=lambda p: p.stem)
def test_a_tick_prompt_opens_with_the_entry(path: Path) -> None:
    """A runtime that loads no `AGENTS.md` on its own would run the tick without
    the repository's contract."""
    assert _entry_line_defect(path.read_text(encoding="utf-8")) == ""


@pytest.mark.parametrize("prompt, defect", [
    (ENTRY_LINE + "\n\n0. `bash scripts/scheduler/ensure-skills.sh`", False),
    (ENTRY_LINE.replace("contract. ", "contract.\n"), False),
    ("0. `bash scripts/scheduler/pin-main.sh`\n\n" + ENTRY_LINE, True),
    ("0. `bash scripts/scheduler/ensure-skills.sh`", True),
], ids=["first", "wrapped", "after-a-command", "absent"])
def test_the_entry_line_reader_accepts_and_rejects(prompt: str, defect: bool) -> None:
    assert bool(_entry_line_defect(prompt)) is defect


def test_the_registry_covers_every_tick_and_routine(registry: dict) -> None:
    assert registry["version"] == 1
    assert registry["ticks"] == rsf.TICKS
    owed = {routine for routines in rsf.TICKS.values() for routine in routines}
    assert set(registry["routines"]) == owed
    for routine, spec in registry["routines"].items():
        assert spec["steps"], f"{routine} owes nothing"
        ids = [s["id"] for s in spec["steps"]]
        assert len(ids) == len(set(ids)), f"{routine}: an id twice"
        for item in spec["steps"]:
            assert {"id", "title", "phase", "check", "do", "gate"} <= set(item), item
            assert item["title"] and item["phase"] and item["do"], item
            assert item["gate"] is None or isinstance(item["gate"], str), item
            assert item.get("after_gate", False) in (True, False), item


def test_what_only_the_end_can_prove_is_marked_after_the_gate(registry: dict) -> None:
    late = {routine: {s["phase"] for s in spec["steps"] if s.get("after_gate")}
            for routine, spec in registry["routines"].items()}
    assert late["lint"] == {"manifest"}
    assert late["process"], "process writes its batch artefacts after its gate"


def test_every_check_and_gate_is_a_function_of_step_checks(registry: dict, monkeypatch) -> None:
    monkeypatch.syspath_prepend(str(rsf.SCHEDULER_DIR))
    checks = importlib.import_module("step_checks")
    named = {name for spec in registry["routines"].values() for s in spec["steps"]
             for name in (s["check"], s["gate"]) if name}
    assert [n for n in sorted(named) if not callable(getattr(checks, n, None))] == []


def test_the_registry_equals_the_skills(registry: dict) -> None:
    assert rsf.parity_problems(rsf.REGISTRY, rsf.SKILLS_DIR) == []


class TestTheParityCheckItself:
    """On copies: a registry derived from the lint skill, then one side is moved."""

    @pytest.fixture
    def pair(self, tmp_path: Path) -> tuple[Path, Path]:
        skills = tmp_path / "skills"
        target = skills / rsf.LINT_SKILL / "SKILL.md"
        target.parent.mkdir(parents=True)
        shutil.copy(rsf.SKILLS_DIR / rsf.LINT_SKILL / "SKILL.md", target)
        checks = sorted(rsf.lettered_checks(target.read_text(encoding="utf-8")))
        assert len(checks) > 30, "the reader of headings sees the skill's checks"
        reg = {"version": 1, "ticks": {"lint": ["lint"]},
               "routines": {"lint": {"skill": rsf.LINT_SKILL,
                                     "steps": [step(c) for c in checks]}}}
        return rsf.put_json(tmp_path / "run-steps.json", reg), skills

    @staticmethod
    def _edit_skill(skills: Path, change) -> None:
        path = skills / rsf.LINT_SKILL / "SKILL.md"
        rsf.put_text(path, change(path.read_text(encoding="utf-8")))

    @staticmethod
    def _edit_steps(reg_path: Path, change) -> None:
        reg = rsf.read_json(reg_path)
        reg["routines"]["lint"]["steps"] = change(reg["routines"]["lint"]["steps"])
        rsf.put_json(reg_path, reg)

    def test_an_equal_pair_passes(self, pair) -> None:
        assert rsf.parity_problems(*pair) == []

    @pytest.mark.parametrize("heading", ["**B.9 Invented check:**", "#### F.99 — Invented"])
    def test_a_check_added_to_the_skill_fails(self, pair, heading: str) -> None:
        self._edit_skill(pair[1], lambda t: t + f"\n{heading}\n\nWords.\n")
        [problem] = rsf.parity_problems(*pair)
        assert problem.startswith(heading.strip("*# ").split()[0] + ":")

    def test_a_check_removed_from_the_skill_fails(self, pair) -> None:
        self._edit_skill(pair[1], lambda t: re.sub(r"(?m)^\*\*A\.3 .*\n", "", t))
        assert rsf.parity_problems(*pair) == ["A.3: in the registry, not in the skill"]

    def test_a_check_added_to_the_registry_fails(self, pair) -> None:
        self._edit_steps(pair[0], lambda steps: steps + [step("G.77")])
        assert rsf.parity_problems(*pair) == ["G.77: in the registry, not in the skill"]

    def test_a_check_removed_from_the_registry_fails(self, pair) -> None:
        self._edit_steps(pair[0], lambda steps: [s for s in steps if s["id"] != "A.3"])
        assert rsf.parity_problems(*pair) == ["A.3: in the skill, not in the registry"]

    @pytest.mark.parametrize("heading, problems", [("Step 8 — Release Lock", 0),
                                                   ("Step 88 — Nothing", 1)])
    def test_a_do_that_names_a_heading_names_an_existing_one(
            self, pair, heading: str, problems: int) -> None:
        pointer = {**step("lock", "Lock released", phase="end"),
                   "do": f"`SKILL.md` → `{heading}`"}
        self._edit_steps(pair[0], lambda steps: steps + [pointer])
        assert len(rsf.parity_problems(*pair)) == problems

    def test_a_routine_whose_skill_is_gone_fails(self, pair) -> None:
        reg = rsf.read_json(pair[0])
        reg["routines"]["roles"] = {"skill": "minder-mem-nowhere", "steps": [step("x")]}
        rsf.put_json(pair[0], reg)
        [problem] = rsf.parity_problems(*pair)
        assert "minder-mem-nowhere" in problem


# --- begin and owe ----------------------------------------------------------------


def test_begin_opens_a_ledger_bound_to_the_tick(inst: rsf.Instance) -> None:
    res = inst.steps("begin", "lint", "--mode", "scope=fast", "--mode", "dry-run")
    assert res.returncode == 0, res.stderr
    ledger = inst.ledger()
    assert ledger["routine"] == "lint"
    assert ledger["run_id"].startswith("lint-") and ledger["run_id"] in res.stdout
    assert ledger["registry_version"] == 1
    assert ledger["session_id"] == rsf.SESSION
    assert ledger["tick_opened_at"] == inst.tick()["opened_at"]
    assert ledger["mode"] == ["scope=fast", "dry-run"]
    assert (ledger["repeats"], ledger["results"], ledger["verdict"]) == (0, {}, None)
    folder = inst.ledger_path().parent
    assert [p.name for p in folder.iterdir()] == ["lint.json"], "nothing half-written stays"
    assert b"\r" not in inst.ledger_path().read_bytes()


def test_begin_works_by_hand_with_no_tick_open(tmp_path: Path, make_instance) -> None:  # noqa: F811
    instance = make_instance(tmp_path, base_name="second brain")
    assert instance.begin()["tick_opened_at"] is None


def test_every_command_works_from_inside_the_base(
        tmp_path: Path, make_instance) -> None:  # noqa: F811
    """Skills run most of their commands there."""
    instance = make_instance(tmp_path, base_name="brain")
    instance.open_tick()
    instance.begin(cwd=instance.base)
    assert instance.steps("owe", "lint", "scans", cwd=instance.base).returncode == 0
    instance.set_results(A_1="done", A_2="done")
    res = instance.steps("verify", "lint", cwd=instance.base)
    assert res.returncode == 0, res.stdout + res.stderr
    sealed = instance.steps("seal", "lint", "--session-id", rsf.SESSION, cwd=instance.base)
    assert json.loads(sealed.stdout)["complete"] is True
    assert not (instance.base / ".scheduler-state").exists()


def test_by_hand_another_mode_is_another_run(tmp_path: Path, make_instance) -> None:  # noqa: F811
    """A dry run leaves no verdict behind; the real run after it owes everything."""
    instance = make_instance(tmp_path)
    dry = instance.begin("lint", "--mode", "dry-run")
    assert instance.begin("lint", "--mode", "dry-run")["run_id"] == dry["run_id"]
    real = instance.begin("lint")
    assert real["run_id"] != dry["run_id"] and real["mode"] == []


def test_inside_a_tick_a_begin_without_modes_is_the_same_run(inst: rsf.Instance) -> None:
    first = inst.begin("lint", "--mode", "scope=fast")
    assert inst.begin("lint")["run_id"] == first["run_id"]


def test_begin_twice_in_one_run_keeps_the_ledger(inst: rsf.Instance) -> None:
    first = inst.begin_scans(A_1="done")
    second = inst.begin()
    assert second["run_id"] == first["run_id"]
    assert second["results"]["A.1"]["status"] == "done"


@pytest.mark.parametrize("session", [rsf.SESSION, "sess-tick-2"])
def test_begin_in_a_new_tick_starts_over(inst: rsf.Instance, session: str) -> None:
    first = inst.begin_scans(A_1="done", A_2="done")
    inst.open_tick(session=session, opened_at=time.time() + 60)
    second = inst.begin(session=session)
    assert second["run_id"] != first["run_id"]
    assert second["results"] == {}
    verdict = inst.seal(session=session)
    assert verdict["complete"] is False and verdict["missing"] == ["lint/A.1", "lint/A.2"]


@pytest.mark.parametrize("results", [{"A_1": "done", "A_2": "done"}, {}],
                         ids=["passed", "repeat used"])
def test_begin_after_a_verdict_starts_over(inst: rsf.Instance, results: dict) -> None:
    first = inst.begin_scans(**results)
    inst.steps("verify", "lint")
    if not results:
        assert inst.ledger()["verdict"] is None
        inst.steps("verify", "lint")
    assert inst.ledger()["verdict"] is not None
    assert inst.begin()["run_id"] != first["run_id"]


def test_begin_freezes_the_start_phase_and_no_other(
        tmp_path: Path, make_instance) -> None:  # noqa: F811
    instance = make_instance(tmp_path, small_registry(step("A.1", phase="start"),
                                                      step("A.2", phase="scans")))
    instance.open_tick()
    owed = instance.begin()["owed"]
    assert "A.1" in owed and "frozen_at" in owed["A.1"]
    assert "A.2" not in owed, "its input may still be growing"

    assert instance.steps("owe", "lint", "scans").returncode == 0
    assert set(instance.ledger()["owed"]) == {"A.1", "A.2"}


def test_a_frozen_phase_is_never_frozen_again(inst: rsf.Instance) -> None:
    inst.begin()
    assert inst.steps("owe", "lint", "scans").returncode == 0
    ledger = inst.ledger()
    frozen = {"items": ["src-1", "заметка-2"], "frozen_at": "2001-01-01T00:00:00Z"}
    ledger["owed"]["A.1"] = frozen
    rsf.put_json(inst.ledger_path(), ledger)

    assert inst.steps("owe", "lint", "scans").returncode == 0
    inst.begin()
    assert inst.ledger()["owed"]["A.1"] == frozen


def test_the_list_frozen_at_the_start_survives_a_later_arrival(
        tmp_path: Path, make_instance) -> None:  # noqa: F811
    instance = make_instance(tmp_path, shipped=True)
    instance.open_tick("scheduler/process")
    instance.waiting_batch("20261228-010000")
    owed = instance.begin("maintain")["owed"]
    assert "20261228-010000" in json.dumps(owed)

    instance.waiting_batch("20261228-020000")
    assert instance.steps("owe", "maintain", "start").returncode == 0
    assert instance.begin("maintain")["owed"] == owed


# --- a second start while a run is under way --------------------------------------------------


def _lock(instance: rsf.Instance, routine: str = "lint", hours: float = 0.1) -> Path:
    """The routine's own lock, as old as `hours` by its text and by its clock alike."""
    name = {"process": "processing"}.get(routine, routine)
    at = time.time() - hours * 3600
    path = instance.base / "_sources" / f".{name}.lock"
    rsf.put_text(path, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)) + " — a run\n")
    os.utime(path, (at, at))
    return path


@pytest.fixture
def by_hand(tmp_path: Path, make_instance) -> rsf.Instance:  # noqa: F811
    """No tick; the first session is in the middle of its scans."""
    instance = make_instance(tmp_path, base_name="brain")
    instance.begin(session=rsf.SESSION)
    assert instance.steps("owe", "lint", "scans").returncode == 0
    instance.set_results(A_1="done")
    return instance


@pytest.mark.parametrize("mode", [(), ("--mode", "dry-run")], ids=["same mode", "another mode"])
def test_a_second_start_leaves_the_ledger_of_a_run_under_way(
        by_hand: rsf.Instance, mode: tuple) -> None:
    lock = _lock(by_hand)
    ledger, held = by_hand.ledger_path().read_bytes(), lock.read_bytes()
    run_id = by_hand.ledger()["run_id"]

    second = by_hand.steps("begin", "lint", *mode, session=rsf.OTHER_SESSION)
    assert second.returncode == 3, "whoever asked must stop: " + second.stdout + second.stderr
    assert by_hand.ledger_path().read_bytes() == ledger
    assert lock.read_bytes() == held
    said = second.stdout + second.stderr
    assert re.search(r"under way|running|in progress|lock", said, re.IGNORECASE), said

    first = by_hand.steps("verify", "lint")
    assert first.returncode == 1 and set(missing_lines(first.stdout)) == {"A.2"}
    by_hand.set_results(A_2="done")
    again = by_hand.steps("verify", "lint")
    assert again.returncode == 0 and "REPEAT USED" not in again.stdout, again.stdout
    assert by_hand.ledger()["run_id"] == run_id
    assert by_hand.ledger()["verdict"]["complete"] is True


@pytest.mark.parametrize("routine", ["process", "maintain"])
@pytest.mark.parametrize("own", [True, False], ids=["its own lock", "the lock of another"])
def test_a_ledger_is_kept_whichever_pipeline_holds_the_base(
        tmp_path: Path, make_instance, routine: str, own: bool) -> None:  # noqa: F811
    instance = make_instance(tmp_path, shipped=True)
    first = instance.begin(routine)
    _lock(instance, routine if own else "lint")
    second = instance.steps("begin", routine, session=rsf.OTHER_SESSION)
    assert second.returncode == 3, second.stdout + second.stderr
    assert instance.ledger(routine)["run_id"] == first["run_id"]


@pytest.mark.parametrize("hours", [None, 3.1], ids=["no lock", "a stale lock"])
def test_a_second_start_with_nobody_running_is_a_new_run(by_hand: rsf.Instance, hours) -> None:
    first = by_hand.ledger()
    if hours:
        _lock(by_hand, hours=hours)
    second = by_hand.begin(session=rsf.OTHER_SESSION)
    assert second["run_id"] != first["run_id"]
    assert (second["session_id"], second["results"]) == (rsf.OTHER_SESSION, {})


def test_a_second_start_after_the_verdict_is_a_new_run(by_hand: rsf.Instance) -> None:
    by_hand.set_results(A_2="done")
    assert by_hand.steps("verify", "lint").returncode == 0
    first = by_hand.ledger()
    assert first["verdict"] is not None
    lock = _lock(by_hand)
    assert by_hand.steps("begin", "lint", session=rsf.OTHER_SESSION).returncode == 3, "the base is still held"
    assert by_hand.ledger() == first
    lock.unlink()
    assert by_hand.begin(session=rsf.OTHER_SESSION)["run_id"] != first["run_id"]


def test_a_second_start_by_the_same_session_is_the_same_run(by_hand: rsf.Instance) -> None:
    first = by_hand.ledger()
    _lock(by_hand)
    assert by_hand.begin(session=rsf.SESSION) == first


def test_inside_a_tick_its_own_lock_changes_nothing(inst: rsf.Instance) -> None:
    first = inst.begin_scans(A_1="done")
    # Taken after the tick was opened; its text holds whole seconds only.
    _lock(inst, hours=-0.001)
    assert inst.begin() == first
    inst.set_results(A_2="done")
    assert inst.steps("verify", "lint").returncode == 0
    assert inst.begin()["run_id"] != first["run_id"], "it has its verdict"


def test_inside_a_tick_its_own_session_is_the_same_run(inst: rsf.Instance) -> None:
    first = inst.begin_scans(A_1="done")
    second = inst.begin(session=rsf.SESSION)
    assert second["run_id"] == first["run_id"] and set(second["results"]) == {"A.1"}


def test_inside_a_tick_another_session_opens_no_ledger(inst: rsf.Instance) -> None:
    """No lock is held: the open record of the tick keeps the other session out."""
    first = inst.begin_scans(A_1="done")
    assert inst.steps("begin", "lint", session=rsf.OTHER_SESSION).returncode == 3
    assert inst.ledger() == first


# --- what counts as missing ---------------------------------------------------------


@pytest.mark.parametrize("status", ["done", "nothing", "degraded"])
def test_a_result_that_counts(inst: rsf.Instance, status: str) -> None:
    inst.put_ledger({**DONE, "A.1": status}, opened_at=inst.tick()["opened_at"])
    verdict = inst.seal()
    assert (verdict["complete"], verdict["missing"]) == (True, [])
    assert verdict["degraded"] == (["lint/A.1"] if status == "degraded" else [])


@pytest.mark.parametrize("status", [None, "failed", "not-applicable", "deferred"])
def test_a_result_that_does_not_count(inst: rsf.Instance, status: str | None) -> None:
    """No result, a failure, "not applicable" no gate or mode said, and a word the
    contract does not have."""
    results = {"A.2": "done"} if status is None else {**DONE, "A.1": status}
    inst.put_ledger(results, opened_at=inst.tick()["opened_at"])
    verdict = inst.seal()
    assert verdict["complete"] is False
    assert verdict["missing"] == ["lint/A.1"]


@pytest.mark.parametrize("mode, step_id", [("dry-run", "A.15"), ("scope=fast", "D.1")])
def test_not_applicable_counts_only_when_a_mode_says_so(
        tmp_path: Path, make_instance, registry: dict, mode: str,  # noqa: F811
        step_id: str) -> None:
    for name, modes in (("with", ("--mode", mode)), ("without", ())):
        instance = make_instance(tmp_path / name, shipped=True)
        instance.open_tick()
        instance.begin("lint", *modes)
        phase = next(s["phase"] for s in registry["routines"]["lint"]["steps"]
                     if s["id"] == step_id)
        assert instance.steps("owe", "lint", phase).returncode == 0
        instance.set_results(**{step_id.replace(".", "_"): "not-applicable"})
        res = instance.steps("verify", "lint")
        assert res.returncode == 1, res.stdout + res.stderr
        assert (step_id in missing_lines(res.stdout)) is (name == "without"), res.stdout


def _with_items(instance: rsf.Instance, results: dict) -> dict:
    data = instance.put_ledger(DONE, opened_at=instance.tick()["opened_at"],
                               items={"A.1": ["src-1", "запись-2"]})
    data["results"]["A.1"]["items"] = results
    rsf.put_json(instance.ledger_path(), data)
    return instance.seal()


ITEM_DONE = {"status": "done", "detail": ""}


@pytest.mark.parametrize("second", [None, {"status": "failed", "detail": "no answer"}],
                         ids=["no result", "failed"])
def test_an_owed_item_that_is_not_answered_is_missing(inst: rsf.Instance, second) -> None:
    answers = {"src-1": ITEM_DONE, **({"запись-2": second} if second else {})}
    assert _with_items(inst, answers)["missing"] == ["lint/A.1"]


def test_every_owed_item_answered_is_complete(inst: rsf.Instance) -> None:
    assert _with_items(inst, {"src-1": ITEM_DONE, "запись-2": ITEM_DONE})["complete"] is True


@pytest.mark.parametrize("second, degraded", [("degraded", ["lint/A.1"]), ("done", [])])
def test_one_degraded_item_makes_the_step_degraded(
        inst: rsf.Instance, second: str, degraded: list) -> None:
    verdict = _with_items(inst, {"src-1": ITEM_DONE, "запись-2": {**ITEM_DONE, "status": second}})
    assert (verdict["complete"], verdict["degraded"]) == (True, degraded)


def test_a_phase_nobody_froze_is_missing_whatever_its_results_say(inst: rsf.Instance) -> None:
    inst.begin()
    inst.set_results(A_1="done", A_2="done")
    res = inst.steps("verify", "lint")
    assert res.returncode == 1, res.stdout + res.stderr
    assert set(missing_lines(res.stdout)) == {"A.1", "A.2"}


def test_the_seal_misses_an_unfrozen_phase_too(inst: rsf.Instance) -> None:
    inst.begin()
    inst.set_results(A_1="done", A_2="done")
    assert inst.seal()["missing"] == ["lint/A.1", "lint/A.2"]


# --- the functions a step names ----------------------------------------------------------

# One check per behaviour, in the settled form: called with `(ctx, step)`.
CHECKS = """\
import json


def _answer(status, items=None, detail=""):
    return {"status": status, "items": items or {}, "detail": detail}


def fine(ctx, step):
    return _answer("done")


def undone(ctx, step):
    return _answer("failed", detail="nothing was left")


def says_not_applicable(ctx, step):
    return _answer("not-applicable")


def listed(ctx, step):
    return _answer("done", {name: {"status": "done", "detail": ""} for name in ("one", "два")})


def listed_owed(ctx, step):
    return ["one", "два"]


def short(ctx, step):
    return _answer("done", {"one": {"status": "done", "detail": ""}})


short_owed = listed_owed


def unlisted(ctx, step):
    return _answer("done")


def unlisted_owed(ctx, step):
    return None


def idle(ctx, step):
    return _answer("nothing")


def idle_owed(ctx, step):
    return []


def due(ctx, step):
    return True, "it is the first run of the week"


def not_due(ctx, step):
    return False, "already ran this week"


def witness(ctx, step):
    seen = {"root": str(ctx.root), "base": str(ctx.base), "run_id": ctx.ledger["run_id"],
            "now": str(ctx.now), "step": step["id"]}
    with open(str(ctx.root) + "/.scheduler-state/seen.json", "w", encoding="utf-8") as handle:
        json.dump(seen, handle)
    return _answer("done")
"""


@pytest.fixture
def custom(tmp_path: Path, make_instance):  # noqa: F811
    """`custom(*steps)` — a begun lint run on CHECKS; `freeze` names further phases."""

    def make(*steps: dict, freeze: tuple = (), base_name: str = "brain") -> rsf.Instance:
        instance = make_instance(tmp_path, small_registry(*steps), base_name=base_name)
        instance.checks(CHECKS)
        instance.open_tick()
        instance.begin()
        for phase in freeze:
            assert instance.steps("owe", "lint", phase).returncode == 0
        return instance

    return make


def test_a_check_is_called_with_the_context_and_its_step(custom) -> None:
    instance = custom(step("X.1", check="witness", phase="start"))
    res = instance.steps("verify", "lint")
    assert res.returncode == 0, res.stdout + res.stderr
    seen = rsf.read_json(instance.root / ".scheduler-state" / "seen.json")
    assert Path(seen["root"]).resolve() == instance.root.resolve()
    assert Path(seen["base"]).resolve() == instance.base.resolve()
    assert seen["run_id"] == instance.ledger()["run_id"]
    assert seen["step"] == "X.1" and seen["now"] not in ("", "None")


@pytest.mark.parametrize("check, frozen", [
    ("listed", ["one", "два"]), ("unlisted", None), ("fine", None)],
    ids=["a list", "None", "no such function"])
def test_the_owed_function_gives_the_list_to_freeze(custom, check: str, frozen) -> None:
    instance = custom(step("X.1", check=check), freeze=("scans",))
    assert instance.ledger()["owed"]["X.1"]["items"] == frozen
    assert instance.steps("verify", "lint").returncode == 0


def test_a_check_that_answers_for_part_of_its_list_is_missing(custom) -> None:
    instance = custom(step("X.1", check="short"), freeze=("scans",))
    res = instance.steps("verify", "lint")
    assert res.returncode == 1 and set(missing_lines(res.stdout)) == {"X.1"}


@pytest.mark.parametrize("gate, code", [("not_due", 0), ("due", 1), (None, 1)])
@pytest.mark.parametrize("check", ["says_not_applicable", "undone"])
def test_only_a_gate_that_is_closed_excuses_a_step(custom, gate, code: int, check: str) -> None:
    instance = custom(step("X.1", check=check, gate=gate), step("X.2", check="fine"),
                      freeze=("scans",))
    res = instance.steps("verify", "lint")
    assert res.returncode == code, res.stdout + res.stderr
    assert set(missing_lines(res.stdout)) == ({"X.1"} if code else set())


@pytest.mark.parametrize("first, second, code", [("idle", "undone", 0), ("listed", "fine", 1)],
                         ids=["the phase before owed nothing", "the phase before owed work"])
def test_an_unfrozen_phase_is_nothing_only_after_an_empty_one(
        custom, first: str, second: str, code: int) -> None:
    instance = custom(step("X.1", check=first, phase="start"),
                      step("X.2", check=second, phase="late"))
    res = instance.steps("verify", "lint")
    assert res.returncode == code, res.stdout + res.stderr
    assert set(missing_lines(res.stdout)) == ({"X.2"} if code else set())


# --- an empty list in the middle of a run ----------------------------------------------------


def _with_an_empty_middle(custom, last: str, freeze: tuple) -> rsf.Instance:
    """The run took work at its start; the phase in the middle found nothing to do."""
    return custom(step("X.1", check="listed", phase="start"),
                  step("X.2", check="idle", phase="middle"),
                  step("X.3", check=last, phase="late"),
                  step("X.4", check=last, phase="last", after_gate=True),
                  freeze=("middle", *freeze))


@pytest.mark.parametrize("last, freeze, missing", [
    ("undone", (), True), ("fine", (), True), ("undone", ("late",), True),
    ("fine", ("late",), False)],
    ids=["left out", "never started", "started and not done", "done"])
def test_an_empty_list_in_the_middle_does_not_excuse_the_next_phase(
        custom, last: str, freeze: tuple, missing: bool) -> None:
    instance = _with_an_empty_middle(custom, last, freeze)
    res = instance.steps("verify", "lint")
    assert res.returncode == int(missing), res.stdout + res.stderr
    assert set(missing_lines(res.stdout)) == ({"X.3"} if missing else set())


@pytest.mark.parametrize("last, freeze, missing", [
    ("undone", (), ["lint/X.3", "lint/X.4"]), ("fine", ("late",), [])],
    ids=["left out", "done"])
def test_nor_the_steps_after_the_gate(custom, last: str, freeze: tuple, missing: list) -> None:
    instance = _with_an_empty_middle(custom, last, freeze)
    late = instance.steps("verify", "lint", "--phase", "last")
    assert set(missing_lines(late.stdout)) == ({"X.4"} if missing else set())
    assert late.returncode == (1 if missing else 0), late.stdout + late.stderr
    assert instance.seal()["missing"] == missing


def test_an_empty_run_excuses_every_phase_after_it(custom) -> None:
    instance = custom(step("X.1", check="idle", phase="start"),
                      step("X.2", check="undone", phase="middle"),
                      step("X.3", check="undone", phase="late"),
                      step("X.4", check="undone", phase="last", after_gate=True))
    for args in ((), ("--phase", "last")):
        res = instance.steps("verify", "lint", *args)
        assert res.returncode == 0 and "MISSING" not in res.stdout, res.stdout + res.stderr
    assert instance.seal()["complete"] is True


@pytest.fixture
def world(make_world, monkeypatch) -> World:  # noqa: F811
    """The shipped registry and its checks, on a base with the engine's own programs."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", rsf.SESSION)
    return make_world()


def _sealed(world: World, routine: str) -> list:
    """What the seal of the process tick misses of one of its two routines."""
    res = world.steps("seal", "process", "--session-id", rsf.SESSION)
    return [m for m in json.loads(res.stdout)["missing"] if m.startswith(f"{routine}/")]


@pytest.mark.parametrize("finished", [False, True])
def test_process_without_a_decision_still_owes_its_log_and_batch_files(
        world: World, finished: bool) -> None:
    run = ProcessRun(world)
    name = run.drop("2026-01-02T08-00-00Z_полив")
    run.begin()
    run.transcript(name, note_types=["insight"])
    assert world.owe("process", "alignment") == []
    run.finish(log=finished, manifest=finished, report=finished, row=finished)
    if finished:
        world.owe("process", "log")
    bare, late = world.verify("process"), world.verify("process", "batch")
    assert set(bare.missing) == (set() if finished else {"log"}), bare
    assert set(late.missing) == (set() if finished else {"batch"}), late
    assert _sealed(world, "process") == ([] if finished else ["process/log", "process/batch"])


@pytest.mark.parametrize("finished", [False, True])
def test_maintain_without_a_pattern_to_judge_still_owes_its_renders(
        world: World, finished: bool) -> None:
    run = MaintainRun(world)
    run.threads()
    run.tasks()
    batch = run.batch()
    run.begin()
    run.integrate(batch)
    assert (world.owe("maintain", "threads"), world.owe("maintain", "patterns")) == ([], [])
    if finished:
        run.post_loop()
        world.owe("maintain", "index")
    renders = {s["id"] for s in world.registry("maintain") if s["phase"] == "post-loop"}
    verdict = world.verify("maintain")
    assert renders and set(verdict.missing) == (set() if finished else renders), verdict


def test_an_empty_inbox_is_complete_with_nothing_written(world: World) -> None:
    def files() -> dict:
        return {p: p.read_bytes() for p in world.state.rglob("*") if p.is_file()}

    before = files()
    world.begin("process")
    world.verify("process").complete()
    world.verify("process", "batch").complete()
    assert _sealed(world, "process") == []
    assert files() == before


# --- what only the end can prove -----------------------------------------------------------


def _with_manifest(custom, scans: str = "fine", manifest: str = "undone") -> rsf.Instance:
    return custom(step("X.1", check=scans),
                  step("manifest", check=manifest, phase="manifest", after_gate=True),
                  freeze=("scans",))


def test_an_after_gate_step_is_left_to_its_own_phase(custom) -> None:
    instance = _with_manifest(custom)
    bare = instance.steps("verify", "lint")
    assert bare.returncode == 0, bare.stdout + bare.stderr
    assert "manifest" not in bare.stdout
    late = instance.steps("verify", "lint", "--phase", "manifest")
    assert late.returncode == 1 and set(missing_lines(late.stdout)) == {"manifest"}


@pytest.mark.parametrize("manifest, missing", [("undone", ["lint/manifest"]), ("fine", [])])
def test_the_seal_looks_at_the_after_gate_step_the_gate_left_out(
        custom, manifest: str, missing: list) -> None:
    instance = _with_manifest(custom, manifest=manifest)
    assert instance.steps("verify", "lint").returncode == 0
    if not missing:
        assert instance.steps("verify", "lint", "--phase", "manifest").returncode == 0
    verdict = instance.seal()
    assert (verdict["complete"], verdict["missing"]) == (not missing, missing)


def test_the_gate_and_the_after_gate_phase_have_a_repeat_each(custom) -> None:
    instance = _with_manifest(custom, scans="undone")
    for args in ((), ("--phase", "manifest")):
        first = instance.steps("verify", "lint", *args)
        assert first.returncode == 1 and "REPEAT USED" not in first.stdout, args
        second = instance.steps("verify", "lint", *args)
        assert second.returncode == 0 and "REPEAT USED" in second.stdout, args
    assert instance.seal()["missing"] == ["lint/X.1", "lint/manifest"]


def test_the_ledger_keeps_the_two_groups_apart(custom) -> None:
    instance = _with_manifest(custom)
    assert instance.steps("verify", "lint").returncode == 0
    bare = instance.ledger()
    assert bare["verdict"] is not None
    late = ("verify", "lint", "--phase", "manifest")
    assert instance.steps(*late).returncode == 1
    once = instance.ledger()
    assert (once["verdict"], once["repeats"]) == (bare["verdict"], bare["repeats"])
    assert (once["after_gate"]["verdict"], once["after_gate"]["repeats"]) == (None, 1)
    assert instance.steps(*late).returncode == 0
    assert instance.ledger()["after_gate"]["verdict"] is not None
    assert instance.ledger()["verdict"] == bare["verdict"]


def test_a_begin_between_the_gate_and_the_manifest_loses_nothing(custom) -> None:
    instance = _with_manifest(custom, manifest="fine")
    assert instance.steps("verify", "lint").returncode == 0
    gated = instance.ledger()
    assert instance.begin() == gated

    assert instance.steps("verify", "lint", "--phase", "manifest").returncode == 0
    assert instance.begin()["run_id"] != gated["run_id"], "both groups have a verdict"


@pytest.mark.parametrize("check, code", [("undone", 1), ("fine", 0)])
def test_verify_of_an_ordinary_phase_only_reports(custom, check: str, code: int) -> None:
    instance = custom(step("X.1", check=check), step("X.2", check="undone", phase="late"),
                      freeze=("scans", "late"))
    before = instance.ledger()
    for _ in range(3):
        res = instance.steps("verify", "lint", "--phase", "scans")
        assert res.returncode == code and "REPEAT USED" not in res.stdout
    assert instance.ledger() == before
    assert instance.open_questions() == 0
    assert instance.steps("verify", "lint").returncode == 1, "the gate still has its repeat"


@pytest.mark.parametrize("decision_exists", [True, False])
def test_an_empty_list_from_a_source_that_is_not_empty_is_a_dead_selector(
        tmp_path: Path, make_instance, decision_exists: bool) -> None:  # noqa: F811
    """Maintain's pattern step lists the decision notes of the last 30 days. This one's
    frontmatter does not parse, so the selector goes past it; the check must not."""
    instance = make_instance(tmp_path, shipped=True)
    if decision_exists:
        today = date.today().isoformat()
        rsf.put_text(instance.base / "2_areas" / "решение о маршруте.md",
                       f"---\nid: {today.replace('-', '')}-decision-route\n"
                       f"title: \"Route decision\nlayer: knowledge\ntypes:\n- decision\n"
                       f"created: {today}\nmodified: {today}\ndomains: [work]\ntags: []\n---\n\n"
                       "# Route decision\n\n## Rationale\n\nThe short route is cheaper.\n")
    instance.open_tick("scheduler/process")
    instance.waiting_batch("20261228-010000")
    before = set(instance.begin("maintain")["owed"])
    assert instance.steps("owe", "maintain", "patterns").returncode == 0
    ledger = instance.ledger("maintain")
    fresh = set(ledger["owed"]) - before
    assert fresh, "the phase froze its list"
    assert [ledger["owed"][sid]["items"] for sid in fresh] == [[]] * len(fresh)

    res = instance.steps("verify", "maintain")
    assert res.returncode == 1, res.stdout + res.stderr
    found = {sid for sid, line in missing_lines(res.stdout).items() if "dead-selector" in line}
    assert found == (fresh if decision_exists else set()), res.stdout


def test_maintain_with_no_batch_waiting_owes_nothing_more(
        tmp_path: Path, make_instance) -> None:  # noqa: F811
    instance = make_instance(tmp_path, shipped=True, base_name="brain")
    instance.open_tick("scheduler/process")
    instance.begin("maintain")
    res = instance.steps("verify", "maintain")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "MISSING" not in res.stdout
    missing = instance.seal("process")["missing"]
    assert [m for m in missing if m.startswith("maintain/")] == []


def test_maintain_with_a_batch_left_alone_is_incomplete(
        tmp_path: Path, make_instance) -> None:  # noqa: F811
    instance = make_instance(tmp_path, shipped=True, base_name="brain")
    instance.open_tick("scheduler/process")
    instance.waiting_batch("20261228-010000")
    instance.begin("maintain")
    res = instance.steps("verify", "maintain")
    assert res.returncode == 1, res.stdout + res.stderr
    assert missing_lines(res.stdout)


# --- verify: one repeat ---------------------------------------------------------------


def test_verify_accepts_a_complete_run(inst: rsf.Instance) -> None:
    inst.begin_scans(A_1="done", A_2="nothing")
    res = inst.steps("verify", "lint")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "MISSING" not in res.stdout and "REPEAT USED" not in res.stdout


def test_verify_names_the_step_and_what_to_do_then_lets_go(inst: rsf.Instance) -> None:
    inst.begin_scans(A_1="done")
    first = inst.steps("verify", "lint")
    assert first.returncode == 1
    lines = first.stdout.splitlines()
    [at] = [n for n, x in enumerate(lines) if x.startswith("MISSING ")]
    assert lines[at].startswith("MISSING A.2 Frontmatter schema — ")
    assert lines[at].partition(" — ")[2].strip(), "a reason"
    assert lines[at + 1] == "  do: python3 _system/scripts/lint_scans.py run --only A.2"
    assert inst.ledger()["verdict"] is None

    second = inst.steps("verify", "lint")
    assert second.returncode == 0
    assert second.stdout.rstrip().splitlines()[-1] == (
        "REPEAT USED — continue and finish; the run is recorded as incomplete")
    assert inst.ledger()["verdict"] is not None
    verdict = inst.seal()
    assert (verdict["complete"], verdict["missing"]) == (False, ["lint/A.2"])


def test_a_step_done_in_the_repeat_makes_the_run_complete(inst: rsf.Instance) -> None:
    inst.begin_scans(A_1="done")
    assert inst.steps("verify", "lint").returncode == 1
    inst.set_results(A_2="done")
    second = inst.steps("verify", "lint")
    assert second.returncode == 0
    assert "MISSING" not in second.stdout and "REPEAT USED" not in second.stdout
    assert inst.seal()["complete"] is True


def test_the_gate_raises_the_question_itself_when_the_repeat_is_used(
        inst: rsf.Instance) -> None:
    inst.begin_scans(A_1="done")
    assert inst.steps("verify", "lint").returncode == 1
    assert inst.open_questions() == 0, "the step may still be done"
    assert inst.steps("verify", "lint").returncode == 0
    assert inst.open_questions() == 1
    assert rsf.OWNER_LINE in inst.queue.read_text(encoding="utf-8")


@pytest.mark.parametrize("modes, questions", [
    (("dry-run",), 0), (("dry-run", "verbose"), 0), (("scope=fast",), 1), ((), 1)],
    ids=["dry", "dry and verbose", "real, another mode", "real"])
def test_a_dry_run_keeps_its_verdict_and_writes_no_question(
        tmp_path: Path, make_instance, modes: tuple, questions: int) -> None:  # noqa: F811
    instance = make_instance(tmp_path, base_name="brain")
    instance.begin("lint", *(part for mode in modes for part in ("--mode", mode)))
    assert instance.steps("verify", "lint").returncode == 1
    second = instance.steps("verify", "lint")
    assert second.returncode == 0 and "REPEAT USED" in second.stdout, second.stdout
    verdict = instance.ledger()["verdict"]
    assert (verdict["complete"], verdict["missing"]) == (False, ["A.1", "A.2"])
    assert instance.open_questions() == questions
    if not questions:
        assert instance.queue.read_bytes() == rsf.EMPTY_QUEUE.encode("utf-8")


@pytest.mark.parametrize("subject, days, questions", [
    ("lint", 30, 0), ("lint", -30, 1), ("process", 30, 1)],
    ids=["until a date ahead", "until a date gone by", "another routine"])
def test_a_question_the_owner_put_off_is_not_raised(
        inst: rsf.Instance, subject: str, days: int, questions: int) -> None:
    until = (date.today() + timedelta(days=days)).isoformat()
    rsf.put_text(inst.archive, rsf.put_off(until, subject))
    archived = inst.archive.read_bytes()
    inst.begin_scans(A_1="done")
    for code in (1, 0):
        assert inst.steps("verify", "lint").returncode == code
    assert inst.ledger()["verdict"]["missing"] == ["A.2"], "the verdict stands either way"
    assert inst.open_questions() == questions
    assert inst.archive.read_bytes() == archived


def test_a_gate_that_passes_raises_nothing(inst: rsf.Instance) -> None:
    inst.begin_scans(A_1="done", A_2="done")
    assert inst.steps("verify", "lint").returncode == 0
    assert inst.ledger()["verdict"] is not None
    assert inst.queue.read_text(encoding="utf-8") == rsf.EMPTY_QUEUE


def test_beginning_again_does_not_buy_a_second_repeat(inst: rsf.Instance) -> None:
    inst.begin()
    assert inst.steps("verify", "lint").returncode == 1
    inst.begin()
    res = inst.steps("verify", "lint")
    assert res.returncode == 0 and "REPEAT USED" in res.stdout


def test_the_next_run_has_its_own_repeat(inst: rsf.Instance) -> None:
    inst.begin()
    assert inst.steps("verify", "lint").returncode == 1
    inst.open_tick(opened_at=time.time() + 60)
    inst.begin()
    res = inst.steps("verify", "lint")
    assert res.returncode == 1 and "REPEAT USED" not in res.stdout


@pytest.mark.parametrize("phase, code", [("scans", 0), ("end", 1)])
def test_verify_of_one_phase_looks_at_that_phase(
        tmp_path: Path, make_instance, phase: str, code: int) -> None:  # noqa: F811
    instance = make_instance(tmp_path, small_registry(step("A.1", phase="scans"),
                                                      step("A.2", phase="end")))
    instance.open_tick()
    instance.begin_scans(A_1="done")
    res = instance.steps("verify", "lint", "--phase", phase)
    assert res.returncode == code, res.stdout + res.stderr
    assert set(missing_lines(res.stdout)) == ({"A.2"} if code else set())


# --- whose ledger it is ------------------------------------------------------------------


def test_a_ledger_binds_by_session_or_by_opening_time(inst: rsf.Instance) -> None:
    opened = inst.tick()["opened_at"]
    inst.put_ledger(DONE, session=rsf.OTHER_SESSION, opened_at=opened)
    assert inst.seal()["complete"] is True, "the same opening of the tick"
    inst.put_ledger(DONE, session=rsf.SESSION, opened_at=None)
    assert inst.seal()["complete"] is True, "the same session, begun with no tick known"
    inst.put_ledger(DONE, session=rsf.SESSION, opened_at=opened - 3600)
    assert inst.seal()["missing"] == ["lint/begin"], "the same session, an earlier tick"


def test_a_run_by_hand_proves_nothing_for_the_tick_after_it(tmp_path: Path, make_instance) -> None:  # noqa: F811
    """The same session ran it before the tick opened."""
    inst = make_instance(tmp_path)
    inst.begin_scans(A_1="done", A_2="done")
    assert inst.steps("verify", "lint").returncode == 0
    inst.open_tick(opened_at=time.time() + 60)
    assert inst.seal()["missing"] == ["lint/begin"]

def test_a_complete_tick_proves_nothing_for_the_next_one(inst: rsf.Instance) -> None:
    """One session, two ticks: the second ran nothing."""
    inst.begin_scans(A_1="done", A_2="done")
    assert inst.steps("verify", "lint").returncode == 0
    assert inst.seal()["complete"] is True

    inst.open_tick(opened_at=time.time() + 60)
    res = inst.steps("verify", "lint")
    assert res.returncode == 1 and set(missing_lines(res.stdout)) == {"begin"}, res.stdout
    verdict = inst.seal()
    assert (verdict["complete"], verdict["missing"]) == (False, ["lint/begin"])

    inst.begin_scans(A_1="done", A_2="done")
    assert inst.seal()["complete"] is True, "once it did its own"


@pytest.mark.parametrize("ledger_session, session",
                         [(rsf.OTHER_SESSION, rsf.SESSION), (None, None)],
                         ids=["another session", "no session known on either side"])
def test_a_ledger_of_another_run_never_passes(
        inst: rsf.Instance, ledger_session, session) -> None:
    opened = inst.open_tick(session=session)
    inst.put_ledger(DONE, session=ledger_session, opened_at=opened - 86400)
    verdict = inst.seal(session=session)
    assert (verdict["complete"], verdict["missing"]) == (False, ["lint/begin"])


@pytest.mark.parametrize("around", [rsf.OTHER_SESSION, rsf.SESSION, None],
                         ids=["another session", "the same", "none"])
@pytest.mark.parametrize("age, complete", [(0, True), (3600, False)], ids=["this tick", "an earlier tick"])
def test_the_seal_asks_about_the_session_it_was_given(inst: rsf.Instance, age, complete, around) -> None:
    """The odometer names it; the environment around it may know another or none."""
    inst.put_ledger(DONE, session=rsf.SESSION, opened_at=inst.tick()["opened_at"] - age)
    res = inst.steps("seal", "lint", "--session-id", rsf.SESSION, session=around)
    verdict = json.loads(res.stdout)
    assert (verdict["complete"], verdict["missing"]) == (complete, [] if complete else ["lint/begin"])


@pytest.mark.parametrize("asked, complete", [(rsf.SESSION, True), (rsf.OTHER_SESSION, False)])
def test_the_tick_around_the_seal_is_no_proof_for_another_session(inst: rsf.Instance, asked, complete) -> None:
    inst.put_ledger(DONE, session=rsf.SESSION, opened_at=inst.tick()["opened_at"])
    res = inst.steps("seal", "lint", "--session-id", asked, session=rsf.SESSION)
    assert json.loads(res.stdout)["complete"] is complete


def test_no_ledger_at_all_is_a_missing_begin(inst: rsf.Instance) -> None:
    verdict = inst.seal()
    assert (verdict["complete"], verdict["missing"]) == (False, ["lint/begin"])


def test_a_ledger_of_another_routine_never_passes(inst: rsf.Instance) -> None:
    inst.put_ledger(DONE, routine="process", file_routine="lint",
                    opened_at=inst.tick()["opened_at"])
    assert inst.seal()["complete"] is False


def test_a_tick_needs_the_ledger_of_each_of_its_routines(inst: rsf.Instance) -> None:
    opened = inst.open_tick("scheduler/process")
    inst.put_ledger(DONE, routine="process", opened_at=opened)
    verdict = inst.seal("process")
    assert verdict["complete"] is False
    assert "maintain/begin" in verdict["missing"]
    assert "process/begin" not in verdict["missing"]


# --- the advice it prints ------------------------------------------------------------------


@pytest.mark.parametrize("begun", [False, True], ids=["no ledger", "a phase never started"])
def test_the_advice_works_where_the_skills_work(
        tmp_path: Path, make_instance, begun: bool) -> None:  # noqa: F811
    """They work in the base; the scheduler's scripts live beside it."""
    instance = make_instance(tmp_path, base_name="brain")
    if begun:
        instance.begin()
    res = instance.steps("verify", "lint", cwd=instance.base)
    assert res.returncode == 1, res.stdout + res.stderr
    advice = re.findall(r"(\S*run_steps\.py) ((?:begin|owe) lint(?: scans)?)", res.stdout)
    assert advice, res.stdout
    script, args = advice[0]
    done = instance.run(sys.executable, script.strip("`(\"'"), *args.split(), cwd=instance.base)
    assert done.returncode == 0, f"{script}: {done.stderr}"
    assert ("A.1" in instance.ledger()["owed"]) is begun


def test_every_path_a_step_points_to_is_there_from_the_base(registry: dict) -> None:
    paths = {found.group(1) for spec in registry["routines"].values() for s in spec["steps"]
             for found in [re.search(r"([\w./-]+\.(?:py|sh|md))", s["do"])] if found}
    assert paths
    assert [p for p in sorted(paths) if not (rsf.ENGINE_BASE_SCRIPTS.parents[1] / p).is_file()] == []


# --- the verdict -------------------------------------------------------------------------


def test_a_sealed_verdict_is_not_reopened(inst: rsf.Instance) -> None:
    inst.put_ledger({"A.1": "done"}, opened_at=inst.tick()["opened_at"])
    first = inst.seal()
    assert first["missing"] == ["lint/A.2"]
    assert inst.seal() == first
    inst.set_results(A_2="done")
    assert inst.seal() == first


@pytest.mark.parametrize("version", [1, 2])
def test_a_registry_that_changed_under_the_run_is_not_guessed(
        tmp_path: Path, make_instance, version: int) -> None:  # noqa: F811
    instance = make_instance(tmp_path, small_registry(version=version))
    opened = instance.open_tick()
    instance.put_ledger(DONE, opened_at=opened, version=1)
    assert instance.seal()["complete"] is (version == 1)


# --- the tool itself fails -------------------------------------------------------------------


def _corrupt_ledger(instance: rsf.Instance) -> None:
    rsf.put_text(instance.ledger_path(), '{"routine": "lint", "run_id"')


def _unreadable_registry(instance: rsf.Instance) -> None:
    rsf.put_text(instance.root / "scripts/scheduler/run-steps.json", "{not json")


def _unknown_check(instance: rsf.Instance) -> None:
    rsf.put_json(instance.root / "scripts/scheduler/run-steps.json",
                   small_registry(step("A.1", check="no_such_check"), step("A.2")))


def _raising_check(instance: rsf.Instance) -> None:
    rsf.put_text(instance.root / "scripts/scheduler/step_checks.py",
                   "def lint_scan(*args, **kwargs):\n    raise RuntimeError('boom')\n")


BREAKAGES = [
    pytest.param(_corrupt_ledger, r"ledger", id="ledger"),
    pytest.param(_unreadable_registry, r"registry|run-steps", id="registry"),
    pytest.param(_unknown_check, r"no_such_check", id="unknown-check"),
    pytest.param(_raising_check, r"boom|lint_scan|A\.1", id="raising-check"),
]


@pytest.mark.parametrize("break_it, names", BREAKAGES)
def test_a_broken_verification_is_incomplete_and_says_why(
        inst: rsf.Instance, break_it, names: str) -> None:
    inst.put_ledger(DONE, opened_at=inst.tick()["opened_at"])
    break_it(inst)
    verdict = inst.seal()
    assert verdict["complete"] is False
    assert re.search(names, verdict["reason"], re.IGNORECASE), verdict


@pytest.mark.parametrize("break_it, names", BREAKAGES)
def test_verify_says_the_verification_broke_not_that_a_step_is_missing(
        inst: rsf.Instance, break_it, names: str) -> None:
    inst.put_ledger(DONE, opened_at=inst.tick()["opened_at"])
    break_it(inst)
    assert inst.steps("verify", "lint").returncode == 2


# --- nothing marks a step as done --------------------------------------------------------------


def test_no_command_marks_a_step_as_done(inst: rsf.Instance) -> None:
    inst.begin()
    before = inst.ledger_path().read_bytes()
    for verb in ("done", "mark", "set", "result", "record", "complete", "finish", "judge"):
        assert inst.steps(verb, "lint", "A.1").returncode != 0, verb
    assert inst.ledger_path().read_bytes() == before


def test_the_commands_there_are_leave_results_alone(inst: rsf.Instance) -> None:
    inst.begin()
    for args in (("owe", "lint", "scans"), ("show", "lint"), ("verify", "lint"),
                 ("begin", "lint")):
        inst.steps(*args)
        assert inst.ledger()["results"] == {}, args


def test_show_prints_the_ledger(inst: rsf.Instance) -> None:
    data = inst.put_ledger({"A.1": "done"}, opened_at=inst.tick()["opened_at"],
                           items={"A.2": ["заметка-ж"]})
    res = inst.steps("show", "lint")
    assert res.returncode == 0, res.stderr
    for text in (data["run_id"], "A.1", "A.2", "заметка-ж"):
        assert text in res.stdout
