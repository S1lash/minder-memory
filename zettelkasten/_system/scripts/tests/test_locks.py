"""`scripts/lib/locks.py`: who holds the base, and how long a lock is believed.

One command answers for every skill: `acquire`, `release`, `check` and `clear`. The
rule it keeps is that at most one run writes into the base, and that nothing but the
age of a lock, or the person who owns the base, takes a lock from its holder.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _locks_fixture as lf  # noqa: E402
import run_steps_fixtures as rsf  # noqa: E402
from _locks_fixture import DEAD, HOUR, LOCK_OF, OTHER_SESSION, SESSION, YOUNG, said  # noqa: E402
from run_steps_fixtures import _no_outer_session, _trees, make_clone  # noqa: E402,F401

CLOUD = {"CLAUDE_CODE_REMOTE": "true"}

PIPELINES = ("process", "maintain", "lint", "agent-lens", "content", "roles")
RACES = 12


@pytest.fixture
def inst(make_clone, tmp_path):
    return lf.make_dead_quiet(make_clone(tmp_path))


def _held(inst) -> list:
    return [skill for skill in LOCK_OF if lf.lock_path(inst, skill).exists()]


def _gate(inst):
    return inst.root / ".scheduler-state/locks.gate"


def _names(res, skill: str) -> None:
    assert skill in lf.said(res) or LOCK_OF[skill] in lf.said(res), f"does not say who: {said(res)!r}"


# --- one holder ----------------------------------------------------------------


def test_of_different_skills_that_start_at_one_moment_one_gets_the_base(inst):
    for _ in range(RACES):
        results = lf.race(inst, *(("acquire", s) for s in ("process", "roles", "lint", "agent-lens")))
        held = _held(inst)
        assert len(held) == 1, f"together: {held}"
        assert sorted(r.returncode for r in results) == [0, 1, 1, 1], [said(r) for r in results]
        for res in results:
            if res.returncode:
                _names(res, held[0])
        done = lf.locks(inst, "release", held[0], "--token", lf.token_of(inst, held[0]))
        assert done.returncode == 0, said(done)
        assert not _held(inst)


def test_the_same_skill_twice_at_one_moment_starts_once(inst):
    for _ in range(RACES):
        results = lf.race(inst, ("acquire", "process"), ("acquire", "process"))
        assert sorted(r.returncode for r in results) == [0, 1], [said(r) for r in results]
        winner = next(r for r in results if r.returncode == 0)
        assert lf.token_of(inst, "process") in winner.stdout, "the lock is not the winner's"
        lf.lock_path(inst, "process").unlink()


def test_the_loser_starts_once_the_holder_has_let_go(inst):
    token = lf.acquire(inst, "process", session=OTHER_SESSION)
    refused = lf.locks(inst, "acquire", "roles")
    assert refused.returncode == 1 and _held(inst) == ["process"]
    _names(refused, "process")
    assert lf.locks(inst, "release", "process", "--token", token).returncode == 0
    lf.acquire(inst, "roles")
    assert _held(inst) == ["roles"]


def test_two_starters_that_meet_a_dead_lock_replace_it_once(inst):
    for _ in range(RACES):
        lf.put_lock(inst, "maintain", age=DEAD, token="tok-dead")
        results = lf.race(inst, ("acquire", "maintain"), ("acquire", "lint"))
        assert sorted(r.returncode for r in results) == [0, 1], [said(r) for r in results]
        (held,) = _held(inst)
        assert lf.token_of(inst, held) != "tok-dead"
        lf.lock_path(inst, held).unlink()


def test_each_run_gets_a_token_of_its_own(inst):
    tokens = set()
    for _ in range(3):
        token = lf.acquire(inst, "lint")
        tokens.add(token)
        assert lf.locks(inst, "release", "lint", "--token", token).returncode == 0
    assert len(tokens) == 3


@pytest.mark.parametrize("skill", sorted(LOCK_OF))
def test_an_older_skill_can_still_read_the_lock(inst, skill):
    """It looks for the file by its name and shows the first line."""
    lf.acquire(inst, skill)
    first, *rest = lf.lock_path(inst, skill).read_text(encoding="utf-8").splitlines()
    assert re.match(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", first) and len(first.split()) > 1, first
    fields = dict(line.split(":", 1) for line in rest if ":" in line)
    assert fields["session"].strip() == SESSION and fields["host"].strip()


def test_a_run_without_a_session_id_gets_a_lock_too(inst):
    lf.acquire(inst, "process", session=None)
    assert re.search(r"(?m)^session:\s*$", lf.lock_path(inst, "process").read_text(encoding="utf-8"))


def test_a_base_under_another_name(make_clone, tmp_path):
    inst = lf.make_dead_quiet(make_clone(tmp_path, base_name="моя-база"))
    lf.acquire(inst, "process", session=OTHER_SESSION)
    assert lf.locks(inst, "acquire", "lint").returncode == 1


# --- the gate ----------------------------------------------------------------------


def test_the_gate_is_gone_after_every_command(inst):
    token = lf.acquire(inst, "process")
    assert not _gate(inst).exists()
    lf.locks(inst, "acquire", "lint")
    assert not _gate(inst).exists()
    lf.locks(inst, "release", "process", "--token", token)
    assert not _gate(inst).exists()


def test_a_gate_left_by_a_killed_process_does_not_close_the_base(inst):
    gate = rsf.put_text(_gate(inst), "left behind\n")
    os.utime(gate, (time.time() - 61,) * 2)
    lf.acquire(inst, "process")
    assert not _gate(inst).exists()


def test_two_starters_that_meet_a_dead_gate_still_exclude_each_other(inst):
    for n in range(RACES):
        gate = rsf.put_text(_gate(inst), f"left behind {n}\n")
        os.utime(gate, (time.time() - 61,) * 2)
        results = lf.race(inst, ("acquire", "process"), ("acquire", "roles"))
        assert sorted(r.returncode for r in results) == [0, 1], [said(r) for r in results]
        (held,) = _held(inst)
        lf.lock_path(inst, held).unlink()


# Acts for the process that took over while this one slept behind the gate. It moves when
# the record of the tick is looked at, which is after the first look at the locks.
_OVERTAKES = '''
import os, sys
def _look(event, args):
    if event != "open" or not str(args[0]).replace(os.sep, "/").endswith("tick.json") or _look.done:
        return
    _look.done = True
    for name, text in (("GATE", "another process\\n"), ("LOCK", os.environ["TEXT"])):
        with open(os.environ[name], "w", encoding="utf-8") as handle:
            handle.write(text)
_look.done = False
sys.addaudithook(_look)
'''


@pytest.mark.parametrize("overtaken", [True, False])
def test_a_starter_whose_gate_was_taken_while_it_slept_takes_nothing(inst, tmp_path, overtaken):
    env = {"GATE": str(_gate(inst)), "LOCK": str(lf.lock_path(inst, "lint")),
           "TEXT": f"{lf.iso(time.time())} — /minder:mem:lint\ntoken: tok-other\nsession: {OTHER_SESSION}\n"}
    if overtaken:
        rsf.put_text(tmp_path / "hook/sitecustomize.py", _OVERTAKES)
        env["PYTHONPATH"] = str(tmp_path / "hook")
    res = lf.locks(inst, "acquire", "roles", env=env)
    assert _held(inst) == (["lint"] if overtaken else ["roles"]), "two runs hold the base"
    assert (res.returncode == 0) is not overtaken, said(res)


# --- letting go ----------------------------------------------------------------------


def test_a_lock_is_not_released_with_another_token(inst):
    """The same session, so only the token tells the runs apart: a run that slept
    through its three hours must not free the base under its successor."""
    path = lf.put_lock(inst, "process", token="tok-successor", session=SESSION, age=600)
    before = path.read_bytes()
    res = lf.locks(inst, "release", "process", "--token", "tok-old")
    assert res.returncode != 0 and path.read_bytes() == before
    _names(res, "process")
    assert before.decode("utf-8")[:16] in said(res), "does not say since when"
    assert lf.locks(inst, "release", "process", "--token", "tok-successor").returncode == 0
    assert not path.exists()


def test_a_lock_of_the_old_form_is_released_as_before(inst):
    path = lf.put_lock(inst, "process", token=None)
    assert lf.locks(inst, "release", "process", "--token", "tok-any").returncode == 0
    assert not path.exists()


def test_a_person_clears_what_a_skill_only_names(inst):
    path = lf.put_lock(inst, "maintain", age=DEAD)
    assert lf.locks(inst, "clear", "maintain").returncode == 0
    assert not path.exists()


def test_clearing_one_lock_leaves_the_others(inst):
    lf.put_lock(inst, "maintain", age=DEAD)
    other = lf.put_lock(inst, "roles")
    lf.locks(inst, "clear", "maintain")
    assert other.exists()


# --- how old is dead ------------------------------------------------------------------


def _start(inst, by: str):
    """Both ways a scheduled run gets the base."""
    if by == "acquire":
        return lf.locks(inst, "acquire", "lint")
    return inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint")


REFUSED = {"acquire": 1, "pin-main": 4}


@pytest.mark.parametrize("by", ["acquire", "pin-main"])
def test_a_lock_a_minute_short_of_three_hours_holds(inst, by):
    path = lf.put_lock(inst, "process", age=YOUNG)
    before = path.read_bytes()
    res = _start(inst, by)
    assert res.returncode == REFUSED[by], said(res)
    assert path.read_bytes() == before


@pytest.mark.parametrize("by", ["acquire", "pin-main"])
def test_a_lock_past_three_hours_goes_together_with_its_record(inst, by):
    path = lf.put_lock(inst, "process", age=DEAD)
    opened = inst.open_tick("scheduler/process", OTHER_SESSION, time.time() - DEAD)
    res = _start(inst, by)
    assert res.returncode == 0, said(res)
    assert not path.exists()
    record = inst.root / ".scheduler-state/tick.json"
    data = rsf.read_json(record) if record.exists() else {}
    assert data.get("opened_at") != opened or data.get("state") == "closed", "the dead record is still open"


@pytest.mark.parametrize("by", ["acquire", "pin-main"])
@pytest.mark.parametrize("lock_age,record_age", [(DEAD, YOUNG), (YOUNG, DEAD)])
def test_while_one_of_the_two_is_young_both_stay(inst, by, lock_age, record_age):
    path = lf.put_lock(inst, "process", age=lock_age)
    inst.open_tick("scheduler/process", OTHER_SESSION, time.time() - record_age)
    before = inst.tick()
    assert _start(inst, by).returncode == REFUSED[by]
    assert path.exists() and inst.tick() == before


def test_the_time_written_in_the_lock_decides_not_the_time_of_the_file(inst):
    path = lf.put_lock(inst, "process", age=YOUNG, file_age=9 * HOUR)
    assert lf.locks(inst, "acquire", "lint").returncode == 1 and path.exists()
    lf.put_lock(inst, "process", age=DEAD, file_age=0)
    lf.acquire(inst, "lint")


@pytest.mark.parametrize("age,code", [(YOUNG, 1), (DEAD, 0)])
def test_a_lock_without_a_time_is_as_old_as_its_file(inst, age, code):
    path = rsf.put_text(lf.lock_path(inst, "process"), "by hand\n")
    os.utime(path, (time.time() - age,) * 2)
    assert lf.locks(inst, "acquire", "lint").returncode == code


def _not_text(path):
    path.write_bytes(b"\xff\xfe\x80\x81")


def _a_folder(path):
    path.mkdir()


def _dated_ahead(path):
    rsf.put_text(path, f"{lf.iso(time.time() + 5 * HOUR)} — /minder:mem:process\n")


def _spoilt(inst, spoil, age: float) -> Path:
    path = lf.lock_path(inst, "process")
    spoil(path)
    os.utime(path, (time.time() - age,) * 2)
    return path


unjudgeable = pytest.mark.parametrize("spoil", [_not_text, _a_folder, _dated_ahead])


@unjudgeable
@pytest.mark.parametrize("by", ["acquire", "pin-main"])
def test_a_lock_that_tells_nothing_is_dead_by_the_time_of_its_file(inst, by, spoil):
    path = _spoilt(inst, spoil, DEAD)
    res = _start(inst, by)
    assert res.returncode == 0, said(res)
    assert not path.exists()


@unjudgeable
def test_a_lock_that_tells_nothing_holds_while_its_file_is_young(inst, spoil):
    path = _spoilt(inst, spoil, YOUNG)
    res = lf.locks(inst, "acquire", "lint")
    assert res.returncode == 1 and path.exists()
    assert ".processing.lock" in said(res)


@pytest.mark.parametrize("text", [f"{lf.iso(time.time() + 9 * HOUR)} — /minder:mem:process\n", "by hand\n"],
                         ids=["both ahead", "no time, the file ahead"])
def test_a_lock_without_any_usable_time_is_dead(inst, text):
    path = rsf.put_text(lf.lock_path(inst, "process"), text)
    os.utime(path, (time.time() + 9 * HOUR,) * 2)
    lf.acquire(inst, "lint")
    assert not path.exists()


@pytest.mark.parametrize("ahead,code", [(9 * 60, 1), (11 * 60, 0)])
def test_a_clock_a_few_minutes_ahead_is_still_a_clock(inst, ahead, code):
    lf.put_lock(inst, "process", age=-ahead, file_age=DEAD)
    res = lf.locks(inst, "acquire", "lint")
    assert res.returncode == code, said(res)


# --- a lock that will not go --------------------------------------------------------------


def _full_folder(inst):
    path = lf.lock_path(inst, "process")
    rsf.put_text(path / "kept.txt", "somebody put this here\n")
    os.utime(path, (time.time() - DEAD,) * 2)
    return path


def _no_permission(inst):
    path = lf.put_lock(inst, "process", age=DEAD)
    path.parent.chmod(0o555)
    if os.name != "posix" or os.access(path.parent, os.W_OK):
        path.parent.chmod(0o755)
        pytest.skip("this system lets the owner of a folder remove a file from it anyway")
    return path


@pytest.fixture(params=[_full_folder, _no_permission])
def stuck(inst, request):
    path = request.param(inst)
    yield path
    path.parent.chmod(0o755)


def _tells_what_to_do(text: str) -> bool:
    return ".processing.lock" in text and bool(re.search(r"(?i)\b(remove|delete)\b", text))


def test_a_lock_that_cannot_be_removed_is_no_other_run(inst, stuck):
    res = lf.locks(inst, "acquire", "lint")
    assert res.returncode not in (0, 1), f"1 says that another run is at work: {said(res)}"
    assert _tells_what_to_do(said(res)) and "holds the base" not in said(res), said(res)
    assert stuck.exists() and _held(inst) == ["process"]


def test_a_tick_that_cannot_remove_a_lock_ends_as_failed_and_its_note_says_which(inst, stuck):
    res = inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint")
    assert res.returncode not in (0, 4) and lf.SKIPPED not in said(res), said(res)
    # The cause is what the step said: that is all whoever follows the prompt has.
    note = inst.run("bash", "scripts/scheduler/ship-failure-note.sh", " ".join(said(res).split()), "lint-nightly")
    assert note.returncode == 0 and lf.SKIPPED not in said(note), said(note)
    failures = inst.delivered("_system/state/CLARIFICATIONS.md").partition("### Scheduler failures")[2]
    assert _tells_what_to_do(failures), failures


def test_a_dead_lock_that_can_be_removed_stops_no_tick(inst):
    path = _full_folder(inst)
    (path / "kept.txt").unlink()
    os.utime(path, (time.time() - DEAD,) * 2)
    res = inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint")
    assert res.returncode == 0 and not path.exists(), said(res)


# --- a refusal names the way out ------------------------------------------------------------


def _held_by_a_lock(inst):
    lf.put_lock(inst, "process", age=5 * 60 + 5)
    return "process"


def _held_by_a_record(inst):
    inst.open_tick("scheduler/content", OTHER_SESSION, time.time() - 5 * 60 - 5)
    return "content"


def _held_by_a_person(inst):
    lf.put_lock(inst, "resolve", age=5 * 60 + 5)
    return "resolve"


ASKED = {
    "acquire": lambda inst: lf.locks(inst, "acquire", "lint"),
    "acquire by a person": lambda inst: lf.locks(inst, "acquire", "person-add"),
    "check": lambda inst: lf.locks(inst, "check", "--for", "save"),
    "pin-main": lambda inst: inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint"),
    "lock-check": lambda inst: inst.run("bash", "scripts/scheduler/lock-check.sh"),
}


@pytest.mark.parametrize("hold", [_held_by_a_lock, _held_by_a_record, _held_by_a_person])
@pytest.mark.parametrize("ask", ASKED.values(), ids=ASKED.keys())
def test_a_refusal_names_the_holder_its_age_and_the_way_out(inst, ask, hold):
    skill = hold(inst)
    res = ask(inst)
    text = said(res)
    assert res.returncode != 0 and skill in text
    assert re.search(r"\b0?5 ?min", text), f"no age: {text}"
    way = re.search(r"(scripts/lib/locks\.py) (clear) (\S+)", text)
    assert way and way.group(3).strip("`.,;:") == skill, f"no way out: {text}"
    assert re.search(r"(?i)no longer|not (at work|working|running)|still (at work|works|working|runs|running)|is gone",
                     text), f"it does not say when clearing is right: {text}"
    assert lf.locks(inst, "clear", skill).returncode == 0
    lf.acquire(inst, "lint")


def test_a_free_base_names_no_way_out(inst):
    for name in ("check", "lock-check"):
        res = ASKED[name](inst)
        assert res.returncode == 0 and "clear " not in said(res).replace("lock-check: clear", ""), said(res)


# --- the record of a tick ---------------------------------------------------------------


def test_an_open_tick_of_another_session_holds_the_base_without_any_lock(inst):
    """Between a tick's last skill and its delivery no lock is held, and its files
    are not committed yet."""
    inst.open_tick("scheduler/process", OTHER_SESSION)
    refused = lf.locks(inst, "acquire", "lint")
    assert refused.returncode == 1 and "process" in said(refused)
    assert lf.locks(inst, "check").returncode == 1


def test_the_second_skill_of_a_tick_starts(inst):
    inst.open_tick("scheduler/process", SESSION)
    token = lf.acquire(inst, "process")
    assert lf.locks(inst, "release", "process", "--token", token).returncode == 0
    lf.acquire(inst, "maintain")


def test_a_closed_tick_holds_nothing(inst):
    inst.open_tick("scheduler/process", OTHER_SESSION)
    rsf.put_json(inst.root / ".scheduler-state/tick.json", {**inst.tick(), "state": "closed"})
    lf.acquire(inst, "lint")


@pytest.mark.parametrize("recorded,asking", [(None, SESSION), (OTHER_SESSION, None), (None, None)])
def test_without_a_session_on_both_sides_only_the_locks_count(inst, recorded, asking):
    inst.open_tick("scheduler/process", recorded)
    lf.acquire(inst, "lint", session=asking)


@pytest.mark.parametrize("reader,recorded,asking,code", [
    ("update", OTHER_SESSION, None, 1), ("save", OTHER_SESSION, None, 1),
    ("save", OTHER_SESSION, SESSION, 1), ("update", None, None, 1),
    ("agent-lens-add", OTHER_SESSION, None, 1),
    ("save", SESSION, SESSION, 0),
    ("sync-data", SESSION, SESSION, 0), ("sync-data", OTHER_SESSION, None, 0),
])
def test_what_no_tick_runs_is_held_up_by_every_open_tick_but_its_sessions(inst, reader, recorded, asking, code):
    """A terminal has no session id, and between a tick's skills and its delivery there is
    no lock. A sync is a step of the tick, whose session may be unknown to it."""
    inst.open_tick("scheduler/agent-lens", recorded)
    res = lf.locks(inst, "check", "--for", reader, session=asking)
    assert res.returncode == code, said(res)


@pytest.mark.parametrize("asking,code", [(None, 1), (SESSION, 0)])
def test_a_resolve_session_from_a_terminal_waits_for_an_open_tick(inst, asking, code):
    inst.open_tick("scheduler/lint", SESSION)
    assert lf.locks(inst, "acquire", "resolve", session=asking).returncode == code


def test_a_child_of_lint_starts_in_a_tick_without_a_session(inst):
    inst.open_tick("scheduler/lint", SESSION)
    token = lf.acquire(inst, "lint", session=None)
    lf.acquire(inst, "resolve", "--under", token, session=None)


@pytest.mark.parametrize("env,code", [(CLOUD, 0), ({}, 1)])
def test_in_the_cloud_no_tick_holds_a_person_up(inst, env, code):
    inst.open_tick("scheduler/process", OTHER_SESSION)
    assert lf.locks(inst, "check", "--for", "save", session=None, env=env).returncode == code


def _record(inst, opened_at, file_at: float) -> None:
    path = inst.root / ".scheduler-state/tick.json"
    inst.open_tick("scheduler/process", OTHER_SESSION)
    rsf.put_json(path, {**inst.tick(), "opened_at": opened_at})
    os.utime(path, (file_at,) * 2)


@pytest.mark.parametrize("opened,file_age,code", [
    (5 * HOUR, YOUNG, 1), (5 * HOUR, DEAD, 0), (5 * HOUR, -5 * HOUR, 0), (9 * 60, DEAD, 1), (11 * 60, DEAD, 0),
    ("soon", YOUNG, 1), ("soon", DEAD, 0),
])
def test_an_open_record_is_judged_like_a_lock(inst, opened, file_age, code):
    """`opened` in seconds ahead of now, or a word no clock writes."""
    now = time.time()
    _record(inst, opened if isinstance(opened, str) else now + opened, now - file_age)
    res = lf.locks(inst, "acquire", "lint")
    assert res.returncode == code, said(res)
    assert (inst.tick()["state"] == "open") is bool(code)


# --- a check changes nothing ---------------------------------------------------------------


def test_a_check_tells_what_blocks_and_who(inst):
    free = lf.locks(inst, "check")
    assert free.returncode == 0, said(free)
    lf.put_lock(inst, "roles")
    before = lf.snapshot(inst)
    held = lf.locks(inst, "check", "--for", "save")
    assert held.returncode == 1
    _names(held, "roles")
    assert not lf.differences(before, lf.snapshot(inst))


@pytest.mark.parametrize("command", [("check", "--for", "save"), ("acquire", "resolve"),
                                     ("acquire", "person-add")])
def test_what_a_person_runs_names_a_dead_lock_and_leaves_it(inst, command):
    """There is somebody to ask, so the lock goes only on their word."""
    lf.put_lock(inst, "process", age=DEAD)
    inst.open_tick("scheduler/process", OTHER_SESSION, time.time() - DEAD)
    before = lf.snapshot(inst)
    res = lf.locks(inst, *command)
    _names(res, "process")
    assert not lf.differences(before, lf.snapshot(inst))
    if command[0] == "acquire":
        assert res.returncode == 1
        lf.locks(inst, "clear", "process")
        assert lf.locks(inst, *command).returncode == 0


def _dead_with_its_record(inst) -> dict:
    lf.put_lock(inst, "process", age=DEAD)
    inst.open_tick("scheduler/process", OTHER_SESSION, time.time() - DEAD)
    return lf.snapshot(inst)


@pytest.mark.parametrize("reader", ["process", "maintain", "lint", "agent-lens", "content", "roles"])
def test_a_check_for_a_pipeline_passes_a_dead_lock_and_names_it(inst, reader):
    """It may start, and its start will replace the lock. The check itself does not."""
    before = _dead_with_its_record(inst)
    res = lf.locks(inst, "check", "--for", reader)
    assert res.returncode == 0, said(res)
    _names(res, "process")
    assert not lf.differences(before, lf.snapshot(inst))
    lf.put_lock(inst, "process", age=YOUNG)
    assert lf.locks(inst, "check", "--for", reader).returncode == 1


@pytest.mark.parametrize("reader", ["save", "sync-data", "resolve", "person-add"])
def test_a_check_for_a_person_stops_at_a_dead_lock(inst, reader):
    before = _dead_with_its_record(inst)
    res = lf.locks(inst, "check", "--for", reader)
    assert res.returncode == 1, said(res)
    _names(res, "process")
    assert not lf.differences(before, lf.snapshot(inst))


# --- a clone in the cloud ------------------------------------------------------------------


@pytest.mark.parametrize("env,code", [(CLOUD, 0), ({"CLAUDE_CODE_REMOTE": "false"}, 1), ({}, 1)])
def test_in_the_cloud_no_record_is_another_runs(inst, env, code):
    """The clone is one run's own, whatever ids the platform gave."""
    inst.open_tick("scheduler/process", OTHER_SESSION)
    assert lf.locks(inst, "acquire", "lint", env=env).returncode == code


@pytest.mark.parametrize("env,code", [(CLOUD, 0), ({}, 4)])
def test_in_the_cloud_a_tick_without_a_session_starts_beside_any_record(inst, env, code):
    inst.open_tick("scheduler/process", OTHER_SESSION)
    res = inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint", session=None, env=env)
    assert res.returncode == code, said(res)


# --- who may run under whom --------------------------------------------------------------


@pytest.mark.parametrize("parent,child", [("lint", "resolve"), ("resolve", "person-add")])
def test_a_child_runs_under_its_parent_and_leaves_the_parents_lock(inst, parent, child):
    token = lf.acquire(inst, parent)
    before = lf.lock_path(inst, parent).read_bytes()
    assert lf.locks(inst, "acquire", child, "--under", "tok-wrong").returncode == 1
    res = lf.locks(inst, "acquire", child, "--under", token)
    assert res.returncode == 0, said(res)
    assert lf.lock_path(inst, parent).read_bytes() == before


def test_a_child_that_does_not_name_its_parent_is_refused(inst):
    lf.acquire(inst, "lint", session=OTHER_SESSION)
    assert lf.locks(inst, "acquire", "resolve").returncode == 1


def test_a_parent_with_a_lock_of_the_old_form_is_accepted(inst):
    lf.put_lock(inst, "lint", token=None)
    assert lf.locks(inst, "acquire", "resolve", "--under", "tok-any").returncode == 0


@pytest.mark.parametrize("child,parent", [("resolve", "process"), ("maintain", "process"), ("process", "lint")])
def test_nobody_else_runs_under_another(inst, child, parent):
    token = lf.acquire(inst, parent, session=OTHER_SESSION)
    assert lf.locks(inst, "acquire", child, "--under", token).returncode == 1


def test_a_third_run_stops_the_child_too(inst):
    token = lf.acquire(inst, "lint")
    lf.put_lock(inst, "roles")
    res = lf.locks(inst, "acquire", "resolve", "--under", token)
    assert res.returncode == 1
    _names(res, "roles")


# --- one number for every reader ------------------------------------------------------------


def test_every_reader_of_an_age_takes_it_from_one_place(inst):
    """Changed in `locks.py`, it is changed for the check of the ticks as well."""
    module = inst.root / "scripts/lib/locks.py"
    assert module.is_file(), "missing feature: scripts/lib/locks.py"
    res = inst.run(sys.executable, "-c", (
        "import json, sys; sys.path[:0] = ['scripts', 'scripts/scheduler']\n"
        "from lib import locks\n"
        "import tick_state\n"
        "print(json.dumps([locks.STALE_AFTER_S, tick_state.STALE_AFTER_S]))"))
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == [3 * HOUR, 3 * HOUR]


@pytest.mark.parametrize("age,code", [(YOUNG, 1), (DEAD, 0)])
def test_the_ticks_lock_check_keeps_its_name_and_its_answers(inst, age, code):
    lf.put_lock(inst, "process", age=age)
    res = inst.run("bash", "scripts/scheduler/lock-check.sh")
    assert res.returncode == code, said(res)
    assert lf.lock_path(inst, "process").exists() is bool(code)


# --- programs that write under somebody's lock ------------------------------------------------


def _people(inst, *args):
    return inst.run(sys.executable, str(inst.base / "_system/scripts/people_core.py"),
                    "recount", "--root", str(inst.base), "--lock", "lint", *args)


def _uploads(inst, *args):
    return inst.run(sys.executable, str(inst.base / "_system/scripts/repeated_uploads.py"),
                    "settle", "--base", str(inst.base), "--lock", "process", *args)


@pytest.mark.parametrize("program,skill", [(_people, "lint"), (_uploads, "process")])
def test_a_program_refuses_a_run_that_has_lost_its_lock(inst, program, skill):
    rsf.put_text(inst.base / "3_resources/people/PEOPLE.md", (
        "# People Registry\n\n## People\n\n| ID | Name | Role | Org | Profile | Mentions | Last |\n"
        "|---|---|---|---|---|---|---|\n"))
    lf.put_lock(inst, skill, token="tok-successor")
    before = lf.snapshot(inst)
    refused = program(inst, "--lock-token", "tok-old")
    assert refused.returncode == 3 and "E_LOCK" in said(refused), said(refused)
    assert not lf.differences(before, lf.snapshot(inst))
    accepted = program(inst, "--lock-token", "tok-successor")
    assert accepted.returncode == 0, said(accepted)
    without = program(inst)
    assert without.returncode == 0, said(without)
    lf.lock_path(inst, skill).unlink()
    assert program(inst).returncode == 3
