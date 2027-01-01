"""A scheduled run that finds the base taken leaves without a trace.

The whole way is walked: the loader of a prompt, command by command, with the closing
guard called as the harness calls it, in a clone where somebody else is half done. What
is compared is everything the winner owns: HEAD and the refs, the index, the files with
the locks, `.scheduler-state/`, and the remote.

The loader of release 1.7.0 is acted out word for word, because a user pastes a loader
once and keeps it for years: it calls the failure note on any non-zero exit.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _locks_fixture as lf  # noqa: E402
import run_steps_fixtures as rsf  # noqa: E402
from _locks_fixture import DEAD, HOUR, OTHER_SESSION, SESSION, SKIPPED, said  # noqa: E402
from run_steps_fixtures import _no_outer_session, _trees, make_clone  # noqa: E402,F401

QUEUE = "_system/state/CLARIFICATIONS.md"
LOG = "_system/state/PROCESSED.md"
HALF = "_records/meetings/20261201-meeting-half-written.md"


# --- the winner -----------------------------------------------------------------------


def _half_a_batch(inst) -> None:
    """A new note, a changed file, one path staged, and the marks of a delivery."""
    rsf.put_text(inst.base / HALF, "---\nid: half\n---\n\nThe first ha")
    with open(inst.base / LOG, "a", encoding="utf-8", newline="\n") as handle:
        handle.write("| _sources/processed/notes/a.md | half | 2026-12-01 |\n")
    rsf.put_text(inst.base / "1_projects/staged.md", "staged by the winner\n")
    inst.git("add", f"{inst.base_name}/1_projects/staged.md")
    state = inst.root / ".scheduler-state"
    rsf.put_text(state / "start-branch", "claude/the-winners\n")
    rsf.put_text(state / "staged-paths", f"{inst.base_name}/1_projects/staged.md\n")
    rsf.put_text(state / "conflict", f"{inst.base_name}/{LOG}\n")
    rsf.put_text(state / "conflict-snapshot.json", "{}\n")


def _a_tick_at_work(inst):
    inst.open_tick("scheduler/process", OTHER_SESSION, time.time() - 600)
    lf.put_lock(inst, "process", age=300)


def _the_same_routine(inst):
    inst.open_tick("scheduler/lint", OTHER_SESSION, time.time() - 600)
    lf.put_lock(inst, "lint", age=300)


def _between_skills_and_delivery(inst):
    inst.open_tick("scheduler/process", OTHER_SESSION, time.time() - 600)


def _a_tick_nobody_is_bound_to(inst):
    inst.open_tick("scheduler/process", None, time.time() - 600)
    lf.put_lock(inst, "process", age=300, session=None)


def _a_skill_run_by_hand(inst):
    lf.put_lock(inst, "process", age=300)


def _a_skill_of_an_older_release(inst):
    lf.put_lock(inst, "resolve", age=300, token=None)


WINNERS = [_a_tick_at_work, _the_same_routine, _between_skills_and_delivery,
           _a_tick_nobody_is_bound_to, _a_skill_run_by_hand, _a_skill_of_an_older_release]


@pytest.fixture
def inst(make_clone, tmp_path):
    clone = lf.make_dead_quiet(make_clone(tmp_path))
    # The skills are where a session looks for them, so the loader's first step passes.
    for folder in (".claude/skills", "integrations/skills", "integrations/claude-code/skills"):
        rsf.put_text(clone.root / folder / "minder-mem-lint/SKILL.md", "# lint\n")
    clone.git("add", "-A")
    clone.git("commit", "-q", "-m", "skills")
    clone.git("push", "-q", "origin", "main")
    lf.remote_moves(clone, tmp_path)
    return clone


def _unchanged(before, inst) -> None:
    moved = lf.differences(before, lf.snapshot(inst))
    assert not moved, f"the losing run changed: {moved}"


def _new_loader() -> str:
    return lf.prompt_path("lint-nightly.md").read_text(encoding="utf-8")


def _old_loader() -> str:
    return lf.LOADER_1_7_0.read_text(encoding="utf-8")


# --- the way out before anything was opened ----------------------------------------------


@pytest.mark.parametrize("winner", WINNERS)
def test_the_first_step_leaves_a_taken_base_as_it_was(inst, winner):
    winner(inst)
    _half_a_batch(inst)
    before = lf.snapshot(inst)
    res = inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint")
    _unchanged(before, inst)
    assert res.returncode == 4 and SKIPPED in said(res), said(res)
    assert "resolve" in said(res) or "process" in said(res) or "lint" in said(res).split(SKIPPED)[1]


@pytest.mark.parametrize("winner", WINNERS)
def test_a_loader_pasted_years_ago_leaves_a_taken_base_as_it_was(inst, winner):
    winner(inst)
    _half_a_batch(inst)
    before = lf.snapshot(inst)
    loader = lf.Loader(inst, _old_loader())
    assert not loader.until_a_skill(), "it went on to the skills"
    assert loader.ends() is None, "the guard keeps a run that has nothing to finish"
    _unchanged(before, inst)
    last = loader.ran[-1][1]
    assert last.returncode == 0 and SKIPPED in said(last), said(last)


def test_a_new_loader_leaves_a_taken_base_as_it_was(inst):
    """Even when its reader takes the refusal for a failure, against the prompt."""
    _a_tick_at_work(inst)
    _half_a_batch(inst)
    before = lf.snapshot(inst)
    loader = lf.Loader(inst, _new_loader())
    assert not loader.until_a_skill()
    assert loader.ends() is None
    _unchanged(before, inst)
    assert any(res.returncode == 4 for _, res in loader.ran), "no step said that the base is taken"


def test_a_loader_that_fails_before_the_first_step_leaves_a_taken_base_too(inst):
    """`ensure-skills.sh` comes before `pin-main.sh`, and its failure calls the note."""
    _a_tick_at_work(inst)
    _half_a_batch(inst)
    (inst.root / ".claude/skills/minder-mem-lint/SKILL.md").unlink()
    before = lf.snapshot(inst)
    loader = lf.Loader(inst, _old_loader())
    assert not loader.until_a_skill()
    assert "ensure-skills" in loader.ran[0][0] and loader.ran[0][1].returncode != 0
    _unchanged(before, inst)


def test_the_first_step_leaves_an_open_merge_of_a_run_by_hand(inst):
    lf.put_lock(inst, "resolve")
    inst.git("checkout", "-q", "-b", "side")
    rsf.put_text(inst.base / LOG, "theirs\n")
    inst.git("commit", "-qam", "theirs")
    inst.git("checkout", "-q", "main")
    rsf.put_text(inst.base / LOG, "ours\n")
    inst.git("commit", "-qam", "ours")
    assert inst.run("git", "merge", "side").returncode != 0
    before = lf.snapshot(inst)
    assert before["merging"]
    assert inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint").returncode == 4
    _unchanged(before, inst)


# --- the way out after its own record was opened --------------------------------------------


def _opens_and_loses(inst) -> dict:
    """The base was free at the first step and is taken a moment later."""
    loader = lf.Loader(inst, _old_loader())
    assert loader.call(loader.step("pin-main.sh")).returncode == 0
    lf.put_lock(inst, "process", age=0)
    _half_a_batch(inst)
    return lf.snapshot(inst)


def _but_for_the_record(before, inst) -> list:
    return [d for d in lf.differences(before, lf.snapshot(inst)) if d != "state: tick.json"]


CLOSINGS = {
    "the failure note": 'bash scripts/scheduler/ship-failure-note.sh "lock-check failed" lint-nightly',
    "the note of the guard": 'bash scripts/scheduler/ship-failure-note.sh --note-only "stopped" lint',
    "the close": "bash scripts/scheduler/close-tick.sh scheduler/lint",
    "the close of the guard": "bash scripts/scheduler/close-tick.sh scheduler/lint --resolve-by-main",
    "the delivery": "bash scripts/scheduler/finalize-tick.sh scheduler/lint",
}


@pytest.mark.parametrize("line", CLOSINGS.values(), ids=CLOSINGS.keys())
def test_every_closing_script_steps_back_from_a_taken_base(inst, line):
    before = _opens_and_loses(inst)
    res = lf.shell(inst, line)
    assert _but_for_the_record(before, inst) == []
    assert res.returncode == 0 and SKIPPED in said(res), said(res)


def test_a_run_that_lost_a_moment_later_may_end(inst):
    before = _opens_and_loses(inst)
    loader = lf.Loader(inst, _old_loader())
    assert loader.call(loader.step("lock-check.sh")).returncode == 1
    assert loader.fail("lock-check failed").returncode == 0
    assert inst.tick()["state"] == "closed", "its own record is still open"
    assert loader.ends() is None
    assert _but_for_the_record(before, inst) == []


def test_the_guard_does_not_put_away_the_files_of_another_run(inst):
    """It counts a lock as proof that its own run was cut short. This one is not its own."""
    before = _opens_and_loses(inst)
    for _ in range(2):
        lf.hook(inst, "Stop", SESSION, stop_hook_active=False)
    lf.hook(inst, "Stop", SESSION, stop_hook_active=False)
    assert _but_for_the_record(before, inst) == []


def test_a_closing_script_takes_an_older_lock_without_a_session_for_another_runs(inst):
    """It was there before this run opened its record."""
    inst.open_tick("scheduler/lint", SESSION, time.time() - 60)
    lf.put_lock(inst, "process", age=600, token=None)
    _half_a_batch(inst)
    before = lf.snapshot(inst)
    assert lf.shell(inst, CLOSINGS["the failure note"]).returncode == 0
    assert _but_for_the_record(before, inst) == []


def test_the_delivery_looks_again_when_the_base_is_taken_after_the_close_began(inst):
    """Between the look of `close-tick.sh` and the commit lies the odometer."""
    inst.open_tick()
    rsf.put_text(inst.base / WORK, "done\n")
    rsf.put_text(inst.root / "scripts/scheduler/record_tick_telemetry.py", (
        "import os, time\n"
        f"with open({str(lf.lock_path(inst, 'process'))!r}, 'w', encoding='utf-8') as handle:\n"
        "    handle.write(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()) + ' x\\ntoken: t\\nsession: "
        f"{OTHER_SESSION}\\n')\n"))
    before = lf.snapshot(inst)
    res = inst.close()
    assert lf.lock_path(inst, "process").exists(), "the test did not take the base"
    assert res.returncode == 0 and SKIPPED in said(res), said(res)
    after = lf.snapshot(inst)
    assert (after["head"], after["index"], after["remote"]) == (before["head"], before["index"], before["remote"])


# --- what is still delivered ---------------------------------------------------------------


@pytest.mark.parametrize("lock", [{"session": SESSION}, {"token": None}], ids=["its own session", "old form"])
def test_a_run_whose_own_skill_crashed_still_ships_its_note(inst, lock):
    loader = lf.Loader(inst, _old_loader())
    assert loader.until_a_skill()
    # The skill took its lock a while after the tick was opened.
    path = inst.root / ".scheduler-state/tick.json"
    rsf.put_json(path, {**inst.tick(), "opened_at": time.time() - 120})
    lf.put_lock(inst, "lint", age=0, **lock)
    res = loader.fail("the skill stopped")
    assert res.returncode == 0 and SKIPPED not in said(res), said(res)
    assert "the skill stopped" in inst.delivered(QUEUE)


def test_a_failure_in_a_free_base_still_ships_its_note(inst):
    (inst.root / ".claude/skills/minder-mem-lint/SKILL.md").unlink()
    loader = lf.Loader(inst, _old_loader())
    assert not loader.until_a_skill()
    assert "ensure-skills" in loader.ran[0][0]
    assert "ensure-skills.sh failed" in inst.delivered(QUEUE)


def test_a_tick_in_a_free_base_opens_its_record_under_its_own_session(inst):
    res = inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint")
    assert res.returncode == 0, said(res)
    assert inst.tick()["session_id"] == SESSION, "a hook could still bind another session to it"


# The three scripts that end a tick, and where each one's work is seen on the remote.
WORK = "1_projects/done.md"
ENDINGS = {
    "the close": (CLOSINGS["the close"], WORK, "done"),
    "the failure note": (CLOSINGS["the failure note"], QUEUE, "lock-check failed"),
    "the delivery": (CLOSINGS["the delivery"], WORK, "done"),
}
every_ending = pytest.mark.parametrize("line,where,what", ENDINGS.values(), ids=ENDINGS.keys())
# `finalize-tick.sh` delivers and closes nothing, so what a close owes is asked of these.
each_close = pytest.mark.parametrize("line,where,what", list(ENDINGS.values())[:2], ids=list(ENDINGS)[:2])


def _at_work(inst, tag: str = "scheduler/lint") -> None:
    inst.open_tick(tag, SESSION, time.time() - 600)
    rsf.put_text(inst.base / WORK, "done\n")


def _not_text(path):
    path.write_bytes(b"\xff\xfe\x80\x81")


def _a_folder(path):
    rsf.put_text(path / "kept.txt", "somebody put this here\n")


def _dated_ahead(path):
    rsf.put_text(path, f"{lf.iso(time.time() + 9 * HOUR)} — /minder:mem:process\ntoken: tok-held\n"
                       f"session: {OTHER_SESSION}\n")
    os.utime(path, (time.time() + 9 * HOUR,) * 2)


@every_ending
@pytest.mark.parametrize("spoil", [_not_text, _a_folder, _dated_ahead])
def test_a_lock_that_proves_no_run_holds_no_delivery_back(inst, spoil, line, where, what):
    _at_work(inst)
    path = lf.lock_path(inst, "process")
    spoil(path)
    res = lf.shell(inst, line)
    assert res.returncode == 0 and SKIPPED not in said(res), said(res)
    assert what in inst.delivered(where)
    assert path.exists(), "it was not this run's to remove"


@each_close
def test_a_run_that_stepped_back_delivers_once_the_holder_is_gone(inst, line, where, what):
    _at_work(inst)
    held = lf.put_lock(inst, "process", age=0)
    for _ in range(2):
        res = lf.shell(inst, line)
        assert res.returncode == 0 and SKIPPED in said(res), said(res)
        assert what not in inst.delivered(where)
    held.unlink()
    res = lf.shell(inst, line)
    assert res.returncode == 0 and SKIPPED not in said(res), said(res)
    assert what in inst.delivered(where), "its work stays behind though nobody holds the base"


@every_ending
@pytest.mark.parametrize("remote", ["true", "false"])
def test_only_in_the_cloud_a_lock_that_travelled_there_holds_no_delivery_back(inst, remote, line, where, what):
    _at_work(inst)
    lf.put_lock(inst, "process", age=0)
    res = lf.shell(inst, line, env={"CLAUDE_CODE_REMOTE": remote})
    assert res.returncode == 0 and (SKIPPED in said(res)) is (remote == "false"), said(res)
    assert (what in inst.delivered(where)) is (remote == "true")


# --- a close frees its own lock --------------------------------------------------------------


def _watch_the_delivery(inst, lock: Path) -> Path:
    """The remote writes down whether the lock is there when the push arrives."""
    seen = inst.root.parent / "seen"
    hook = rsf.put_text(inst.origin / "hooks/update", (
        "#!/bin/sh\n"
        f"if [ -e '{lock.as_posix()}' ]; then echo held; else echo free; fi >> '{seen.as_posix()}'\n"))
    hook.chmod(0o755)
    inst.run("git", "config", "core.hooksPath", (inst.origin / "hooks").as_posix(), cwd=inst.origin)
    return seen


@each_close
@pytest.mark.parametrize("tag,skills", [("scheduler/lint", ("lint",)), ("scheduler/lint", ("lint", "resolve")),
                                        ("scheduler/process", ("maintain",))])
def test_a_close_frees_what_its_skill_forgot_and_only_after_the_delivery(inst, tag, skills, line, where, what):
    _at_work(inst, tag)
    held = [lf.put_lock(inst, skill, age=300, session=SESSION) for skill in skills]
    seen = _watch_the_delivery(inst, held[0])
    name = tag.split("/")[1]
    res = lf.shell(inst, line.replace("lint-nightly", name).replace("scheduler/lint", tag))
    assert res.returncode == 0 and SKIPPED not in said(res), said(res)
    assert what in inst.delivered(where)
    assert set(seen.read_text(encoding="utf-8").split()) == {"held"}, "the base was free before the work had left"
    assert not [path.name for path in held if path.exists()], "the next run finds a lock nobody will free"


def test_a_note_that_could_not_leave_the_machine_frees_the_lock_too(inst):
    _at_work(inst)
    held = lf.put_lock(inst, "lint", age=300, session=SESSION)
    # A commit of the owner's own, which no tick folds away.
    rsf.put_text(inst.base / "1_projects/by-hand.md", "by hand\n")
    inst.git("add", f"{inst.base_name}/1_projects/by-hand.md")
    inst.git("commit", "-q", "-m", "by hand")
    res = lf.shell(inst, CLOSINGS["the failure note"])
    assert res.returncode == 0 and "locally" in said(res), said(res)
    assert not held.exists()


@each_close
def test_a_close_leaves_the_lock_of_another_run(inst, line, where, what):
    """A dead one too: it holds nothing back, and only a start replaces it."""
    _at_work(inst)
    path = lf.put_lock(inst, "process", age=DEAD)
    before = path.read_bytes()
    res = lf.shell(inst, line)
    assert SKIPPED not in said(res) and what in inst.delivered(where), said(res)
    assert path.read_bytes() == before


# --- a tick longer than the age of a dead lock -----------------------------------------------


@pytest.mark.parametrize("hours", [3 + 1 / 6, 8 - 1 / 60])
def test_a_long_tick_is_still_held_and_proven(inst, hours):
    """Its own record does not grow old for it: the guard keeps it, its steps count."""
    opened = inst.open_tick(opened_at=time.time() - hours * HOUR)
    inst.put_ledger({"A.1": "done", "A.2": "done"}, opened_at=opened)
    rsf.put_text(inst.base / "1_projects/late.md", "worked for a long time\n")
    kept = lf.hook(inst, "Stop", SESSION, stop_hook_active=False)
    assert kept and kept["decision"] == "block", "the guard let the tick go undelivered"
    res = inst.close()
    assert res.returncode == 0, said(res)
    assert rsf.final_status(res.stdout) == ["final status: success"], said(res)
    assert rsf.trailer(inst.delivered_message()) is None
    assert inst.delivered("1_projects/late.md") == "worked for a long time\n"


@pytest.mark.parametrize("state", ["open", "conflict", "failed", "needs-mcp"])
def test_after_eight_hours_the_guard_lets_go_and_commits_nothing(inst, state):
    """A session somebody opens again the next day is no tick any more."""
    inst.open_tick(opened_at=time.time() - 8 * HOUR - 60)
    rsf.put_json(inst.root / ".scheduler-state/tick.json", {**inst.tick(), "state": state})
    rsf.put_text(inst.base / WORK, "half done\n")
    lf.put_lock(inst, "lint", age=8 * HOUR, session=SESSION)
    before = lf.snapshot(inst)
    for _ in range(4):
        assert lf.hook(inst, "Stop", SESSION, stop_hook_active=False) is None, "the session is kept"
    assert _but_for_the_record(before, inst) == []


def test_a_tick_past_eight_hours_that_closes_itself_still_delivers(inst):
    """Only the guard lets go. What the run asks for itself is done."""
    inst.open_tick(opened_at=time.time() - 9 * HOUR)
    rsf.put_text(inst.base / WORK, "done\n")
    res = inst.close()
    assert res.returncode == 0 and SKIPPED not in said(res), said(res)
    assert inst.delivered(WORK) == "done\n"


def test_another_routine_may_start_beside_a_tick_that_long(inst):
    """The price of one age for all."""
    inst.open_tick("scheduler/process", OTHER_SESSION, time.time() - (3 + 1 / 6) * HOUR)
    lf.put_lock(inst, "process", age=3 * HOUR + 300)
    res = inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/lint")
    assert res.returncode == 0, said(res)
    assert inst.tick()["tag"] == "scheduler/lint"


def _replaced(inst, *, lock: bool) -> dict:
    """A lint tick of more than three hours works on; a process tick took it for dead."""
    inst.open_tick("scheduler/lint", SESSION, time.time() - (3 + 1 / 6) * HOUR)
    rsf.put_text(inst.base / "1_projects/late.md", "worked for a long time\n")
    res = inst.run("bash", "scripts/scheduler/pin-main.sh", "scheduler/process", session=OTHER_SESSION)
    assert res.returncode == 0, said(res)
    assert inst.tick()["session_id"] == OTHER_SESSION
    if lock:
        lf.put_lock(inst, "process", age=0)
    return lf.snapshot(inst)


@pytest.mark.parametrize("line", CLOSINGS.values(), ids=CLOSINGS.keys())
def test_a_long_tick_whose_record_was_replaced_ships_nothing_itself(inst, line):
    before = _replaced(inst, lock=True)
    res = lf.shell(inst, line)
    _unchanged(before, inst)
    assert res.returncode == 0 and SKIPPED in said(res), said(res)


def test_the_files_of_a_replaced_tick_travel_with_the_other_run(inst):
    """No lock is held here: the open record alone says whose turn it is."""
    before = _replaced(inst, lock=False)
    res = inst.close()
    _unchanged(before, inst)
    assert res.returncode == 0 and SKIPPED in said(res), said(res)
    assert lf.hook(inst, "Stop", SESSION, stop_hook_active=False) is None, "it is kept with nothing to finish"
    assert (inst.base / "1_projects/late.md").read_text(encoding="utf-8") == "worked for a long time\n"
    res = inst.close("scheduler/process", session=OTHER_SESSION)
    assert SKIPPED not in said(res), said(res)
    assert inst.delivered("1_projects/late.md") == "worked for a long time\n"


# --- a run that does not know its session ----------------------------------------------------


@pytest.mark.parametrize("line", CLOSINGS.values(), ids=CLOSINGS.keys())
def test_without_a_session_the_record_of_another_pipeline_is_a_rival_at_closing_too(inst, line):
    """As at the start: `pin-main.sh` refuses here, and the note that follows is a closing."""
    _between_skills_and_delivery(inst)
    _half_a_batch(inst)
    before = lf.snapshot(inst)
    res = lf.shell(inst, line, session=None)
    _unchanged(before, inst)
    assert res.returncode == 0 and SKIPPED in said(res), said(res)


def test_an_old_loader_without_a_session_leaves_a_running_tick_as_it_was(inst):
    _between_skills_and_delivery(inst)
    _half_a_batch(inst)
    before = lf.snapshot(inst)
    loader = lf.Loader(inst, _old_loader(), session=None)
    assert not loader.until_a_skill(), "it went on to the skills"
    _unchanged(before, inst)


@pytest.mark.parametrize("tag,age", [("scheduler/lint", 600), ("scheduler/process", 4 * HOUR)],
                         ids=["its own pipeline by another name", "another pipeline, long gone"])
def test_without_a_session_a_record_that_proves_no_rival_holds_no_note_back(inst, tag, age):
    """`lint-nightly` is the name a prompt gives; the record says `scheduler/lint`."""
    inst.open_tick(tag, OTHER_SESSION, time.time() - age)
    res = lf.shell(inst, CLOSINGS["the failure note"], session=None)
    assert res.returncode == 0 and SKIPPED not in said(res), said(res)
    assert "lock-check failed" in inst.delivered(QUEUE)


# --- what the guard knows and its scripts do not --------------------------------------------------


def _stops_for_good(inst) -> None:
    """The hook is told the session; the environment it runs in does not carry it."""
    payload = json.dumps({"hook_event_name": "Stop", "session_id": SESSION, "cwd": str(inst.root),
                          "stop_hook_active": False})
    for _ in range(3):
        res = inst.run(sys.executable, str(inst.root / ".claude/hooks/tick_guard.py"), session=None, stdin=payload,
                       env={"CLAUDE_PROJECT_DIR": str(inst.root)})
        assert res.returncode == 0, res.stderr


@pytest.mark.parametrize("state", ["open", "failed"])
def test_the_guard_closes_a_run_whose_session_only_it_was_told(inst, state):
    _at_work(inst)
    rsf.put_json(inst.root / ".scheduler-state/tick.json", {**inst.tick(), "state": state})
    held = lf.put_lock(inst, "lint", age=300, session=SESSION)
    _stops_for_good(inst)
    assert "scheduler-lint" in inst.delivered(QUEUE), "its own lock was taken for another run's"
    assert not held.exists()
    if state == "open":
        assert not inst.delivered(WORK) and "unfinished" in inst.git("stash", "list"), "half a run was delivered"


def test_the_guard_leaves_the_base_to_another_session_whatever_the_environment_says(inst):
    _at_work(inst)
    lf.put_lock(inst, "process", age=300)
    before = lf.snapshot(inst)
    _stops_for_good(inst)
    assert _but_for_the_record(before, inst) == []


# --- a close that comes late ---------------------------------------------------------------------


# Plays the run that takes the place of this one. It moves either just before the record is
# read for the n-th time, as a release without the gate would, or in the last moment before
# the record is written, and then only when nobody holds the gate.
_SUCCEEDS = '''
import os, sys
def _look(event, args):
    if _look.done or "closing" not in getattr(sys, "argv", ()):
        return
    moment = os.environ["MOMENT"]
    if event == "open" and moment != "write" and str(args[0]).replace(os.sep, "/").endswith("/tick.json"):
        _look.seen += 1
        if _look.seen != int(moment):
            return
    elif event == "os.rename" and moment == "write" and str(args[1]).replace(os.sep, "/").endswith("/tick.json"):
        if os.path.exists(os.environ["GATE"]):
            return
    else:
        return
    _look.done = True
    with open(os.environ["SUCCESSOR"], "rb") as handle:
        text = handle.read()
    with open(os.environ["RECORD"], "wb") as handle:
        handle.write(text)
    open(os.environ["MOVED"], "w").close()
_look.done, _look.seen = False, 0
sys.addaudithook(_look)
'''


def _successor(tmp_path, tag: str, session: str | None = OTHER_SESSION) -> Path:
    return rsf.put_json(tmp_path / "successor.json", {
        "tag": tag, "state": "open", "opened_at": time.time(), "session_id": session,
        "nudges": 0, "checkpoints": 0, "detail": ""})


@pytest.mark.parametrize("tag", ["scheduler/process", "scheduler/lint"])
@pytest.mark.parametrize("moment", ["1", "2", "3", "write"])
def test_a_late_close_never_closes_the_record_of_its_successor(inst, tmp_path, moment, tag):
    inst.open_tick("scheduler/lint", SESSION, time.time() - 4 * HOUR)
    if moment == "write":
        lf.put_lock(inst, "process", age=0)     # so that it has to step back and say so
    successor, moved = _successor(tmp_path, tag), tmp_path / "moved"
    record = inst.root / ".scheduler-state/tick.json"
    rsf.put_text(tmp_path / "hook/sitecustomize.py", _SUCCEEDS)
    res = lf.locks(inst, "closing", "scheduler/lint", env={
        "PYTHONPATH": str(tmp_path / "hook"), "MOMENT": moment, "SUCCESSOR": str(successor), "RECORD": str(record),
        "GATE": str(inst.root / ".scheduler-state/locks.gate"), "MOVED": str(moved)})
    assert res.returncode in (0, 4), said(res)
    assert moment != "1" or moved.exists(), "the test did not change the record"
    if moved.exists():
        assert rsf.read_json(record) == rsf.read_json(successor), "the running tick lost its record"
    else:
        # The gate was held, or the record was not read as often.
        assert inst.tick()["session_id"] == SESSION
        assert moment != "write" or inst.tick()["state"] == "closed"


@pytest.mark.parametrize("replaced", [True, False])
def test_a_close_after_its_delivery_closes_its_own_record_only(inst, tmp_path, replaced):
    """The same routine started again while the push was on its way."""
    _at_work(inst)
    successor, record = _successor(tmp_path, "scheduler/lint"), inst.root / ".scheduler-state/tick.json"
    if replaced:
        hook = rsf.put_text(inst.origin / "hooks/update",
                            f"#!/bin/sh\ncat '{successor.as_posix()}' > '{record.as_posix()}'\n")
        hook.chmod(0o755)
        inst.run("git", "config", "core.hooksPath", (inst.origin / "hooks").as_posix(), cwd=inst.origin)
    res = inst.close()
    assert res.returncode == 0 and inst.delivered(WORK) == "done\n", said(res)
    if replaced:
        assert inst.tick() == rsf.read_json(successor), "the running tick lost its record"
    else:
        assert (inst.tick()["state"], inst.tick()["detail"]) == ("closed", "delivered")


@pytest.mark.parametrize("theirs", [OTHER_SESSION, None], ids=["it has one", "nor has it"])
def test_a_close_without_a_session_leaves_the_record_and_the_lock_of_its_successor(inst, tmp_path, theirs):
    """Its push was on the way when the same routine started again."""
    inst.open_tick("scheduler/lint", None, time.time() - 600)
    rsf.put_text(inst.base / WORK, "done\n")
    successor, record = _successor(tmp_path, "scheduler/lint", theirs), inst.root / ".scheduler-state/tick.json"
    lock = rsf.put_text(tmp_path / "lock", f"{lf.iso(time.time())} — /minder:mem:lint\ntoken: tok-next\n"
                                           f"session: {theirs or ''}\nhost: test-host\n")
    held = lf.lock_path(inst, "lint")
    hook = rsf.put_text(inst.origin / "hooks/update",
                        f"#!/bin/sh\ncat '{successor.as_posix()}' > '{record.as_posix()}'\n"
                        f"cat '{lock.as_posix()}' > '{held.as_posix()}'\n")
    hook.chmod(0o755)
    inst.run("git", "config", "core.hooksPath", (inst.origin / "hooks").as_posix(), cwd=inst.origin)
    res = inst.close(session=None)
    assert res.returncode == 0 and inst.delivered(WORK) == "done\n", said(res)
    assert inst.tick() == rsf.read_json(successor), "the running tick lost its record"
    assert held.read_bytes() == lock.read_bytes(), "the running tick lost its lock"


# Puts another record in place the first time the program named in AFTER has ended.
_STARTS_AFTER = '''
import atexit, os, sys
def _start():
    program, _, word = os.environ["AFTER"].partition(" ")
    if not sys.argv[0].endswith(program) or word not in ["", *sys.argv] or os.path.exists(os.environ["MOVED"]):
        return
    open(os.environ["MOVED"], "w").close()
    with open(os.environ["SUCCESSOR"], "rb") as source, open(os.environ["RECORD"], "wb") as target:
        target.write(source.read())
atexit.register(_start)
'''


def _closes_while(inst, tmp_path, line: str, session, after: str, successor: Path):
    rsf.put_text(tmp_path / "hook/sitecustomize.py", _STARTS_AFTER)
    res = lf.shell(inst, line, session=session, env={
        "PYTHONPATH": str(tmp_path / "hook"), "AFTER": after, "SUCCESSOR": str(successor),
        "RECORD": str(inst.root / ".scheduler-state/tick.json"), "MOVED": str(tmp_path / "moved")})
    assert (tmp_path / "moved").exists(), f"the test did not change the record: {said(res)}"
    return res


def test_a_note_without_a_session_leaves_the_record_of_its_successor(inst, tmp_path):
    """The other routine started while the files of this one were being set aside."""
    inst.open_tick("scheduler/lint", None, time.time() - 600)
    rsf.put_text(inst.base / WORK, "done\n")
    successor = _successor(tmp_path, "scheduler/lint")
    _closes_while(inst, tmp_path, CLOSINGS["the note of the guard"], None, "_classify_paths.py", successor)
    assert inst.tick() == rsf.read_json(successor), "the running tick lost its record"


@pytest.mark.parametrize("mine,theirs", [(None, OTHER_SESSION), (None, None), (SESSION, SESSION)],
                         ids=["only the other has a session", "neither has one", "one session, two ticks"])
@pytest.mark.parametrize("end", ["the failure note", "the note of the guard", "the close"])
def test_a_successor_of_the_same_routine_is_a_rival_of_a_late_close(inst, tmp_path, end, mine, theirs):
    """It works on and holds no lock at this moment: when it opened is all that tells."""
    inst.open_tick("scheduler/lint", mine, time.time() - 600)
    rsf.put_text(inst.base / WORK, "half of the successor's\n")
    successor, before = _successor(tmp_path, "scheduler/lint", theirs), lf.snapshot(inst)
    res = _closes_while(inst, tmp_path, CLOSINGS[end], mine, "tick_state.py opened", successor)
    assert _but_for_the_record(before, inst) == []
    assert inst.tick() == rsf.read_json(successor)
    assert res.returncode == 0 and SKIPPED in said(res), said(res)


@pytest.mark.parametrize("end", ["the failure note", "the close"])
def test_a_successor_that_comes_after_the_first_look_is_seen_before_the_delivery(inst, tmp_path, end):
    inst.open_tick("scheduler/lint", None, time.time() - 600)
    rsf.put_text(inst.base / WORK, "half of the successor's\n")
    successor, before = _successor(tmp_path, "scheduler/lint"), lf.snapshot(inst)
    res = _closes_while(inst, tmp_path, CLOSINGS[end], None, "locks.py closing", successor)
    assert not {"head", "refs", "index", "remote"} & set(lf.differences(before, lf.snapshot(inst)))
    assert not inst.delivered(WORK) and inst.tick() == rsf.read_json(successor)
    assert res.returncode == 0 and SKIPPED in said(res), said(res)


@pytest.mark.parametrize("session", [None, SESSION])
def test_a_record_that_only_changed_is_still_the_own_one(inst, tmp_path, session):
    """The guard counts its nudges in it; the opening time stays."""
    opened = inst.open_tick("scheduler/lint", session, time.time() - 600)
    rsf.put_text(inst.base / WORK, "done\n")
    same = rsf.put_json(tmp_path / "same.json", {**inst.tick(), "nudges": 1})
    res = _closes_while(inst, tmp_path, CLOSINGS["the close"], session, "tick_state.py opened", same)
    assert res.returncode == 0 and inst.delivered(WORK) == "done\n", said(res)
    assert (inst.tick()["state"], inst.tick()["opened_at"]) == ("closed", opened)
