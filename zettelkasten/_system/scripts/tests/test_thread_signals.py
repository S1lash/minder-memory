"""`thread_signals.py`: what a maintain run asks about, and what it remembers.

Four signals speak for closing a thread, two are needed. Tasks and staleness are
mechanical; closure is read in the batch, so only on a thread the batch touches;
the hub's conclusions are read when the thread names a hub. A field a thread
lacks leaves its signal out altogether.

A touched thread is always asked about. Any other thread, and every decision of
the last thirty days, is asked about once and again only when it has changed, in
portions of 25 a run.
"""

from __future__ import annotations

import datetime as dt
import json

import pytest

from tests.step_checks_fixtures import (  # type: ignore # noqa: F401
    OTHER_BASE, MaintainRun, about, day, days_ago, make_world, now, read, thread, write,
)

NAME = "supplier-reply"
HUB = "hub-pumps"
RECENT, LONG_AGO = 5, 60
RECORD = "20260102-meeting-pump-talk"
FIRST_DECISION, SECOND_DECISION = "20260101-decision-pump", "20260102-decision-полив"
PORTION = 25
MANY = PORTION + 2


def quiet(name: str = NAME, age_days: int = LONG_AGO) -> str:
    """A thread no batch speaks of that is still asked about: it is stale and has a hub."""
    return thread(name, age_days=age_days, today=day(now()), hub=HUB)


def started(run: MaintainRun, *blocks: str, newline: str = "\n", **record) -> dict:
    """A maintain run past Step 2, and what the program prints in it.

    `record` is what the one record of the batch says; by itself it touches nothing."""
    run.hub(HUB)
    run.tasks(action=["task-open"], done=["task-done"], stale=["task-stale"])
    run.w.record(RECORD, **{"people": ["someone-else"], **record})
    run.batch(records=[RECORD])
    run.threads(*blocks, newline=newline)
    run.begin()
    run.w.owe("maintain", "threads")
    return run.scan()


@pytest.fixture
def run(make_world):
    return MaintainRun(make_world())


def offered(scan: dict, name: str = NAME) -> bool:
    return any(about(question["id"], name) for question in scan["questions"])


def asked(scan: dict, names) -> set:
    """The names among `names` that have a question."""
    ends = [question["id"].rsplit("/", 1)[-1] for question in scan["questions"]]
    return {name for name in names if name in ends}


# --------------------------------------------------------------------------
# which signals can make two
# --------------------------------------------------------------------------

@pytest.mark.parametrize("fields, age_days", [
    pytest.param({"hub": HUB}, LONG_AGO, id="stale-and-hub-possible"),
    pytest.param({"tasks": ["task-open"], "hub": HUB}, LONG_AGO, id="open-task-stale-and-hub"),
    pytest.param({"tasks": ["task-done"], "hub": HUB}, RECENT, id="task-done-and-hub-possible"),
    pytest.param({"tasks": ["task-stale"], "hub": HUB}, RECENT, id="task-stale-and-hub-possible"),
    pytest.param({"tasks": ["task-done", "task-stale"]}, LONG_AGO, id="both-mechanical-fired"),
])
def test_an_untouched_thread_that_can_reach_two_signals_is_offered(run, fields, age_days):
    scan = started(run, thread(NAME, age_days=age_days, today=day(now()), **fields))
    assert offered(scan), scan


@pytest.mark.parametrize("fields, age_days", [
    pytest.param({"tasks": ["task-open"]}, RECENT, id="open-task-no-hub"),
    pytest.param({"tasks": ["task-done", "task-open"]}, RECENT, id="one-task-of-two-open"),
    pytest.param({}, RECENT, id="missing-tasks-field-is-not-a-signal"),
    pytest.param({"hub": HUB}, RECENT, id="only-the-hub-possible"),
    pytest.param({"tasks": ["task-done", "task-open"], "hub": HUB}, RECENT,
                 id="one-task-of-two-open-and-hub"),
    pytest.param({}, LONG_AGO, id="only-stale"),
    pytest.param({"tasks": ["task-done"]}, RECENT, id="only-tasks"),
])
def test_an_untouched_thread_that_cannot_reach_two_signals_is_not_offered(run, fields, age_days):
    """Nobody spoke of it, so no closing words can be read either."""
    scan = started(run, thread(NAME, age_days=age_days, today=day(now()), **fields))
    assert not offered(scan), scan


@pytest.mark.parametrize("person, stale", [("vera-lind", False), ("someone-else", True)])
def test_a_person_in_the_batch_keeps_an_old_thread_alive(run, person, stale):
    """The record does not link the hub, so the person alone does not touch the thread."""
    assert offered(started(run, quiet(), people=[person])) is stale


@pytest.mark.parametrize("fields", [{"tasks": ["task-lost", "task-open"]}, {"tasks": ["task-lost"]}])
def test_a_reference_to_a_missing_task_is_reported_and_counts_as_open(run, fields):
    """Reported although the thread itself is not offered."""
    scan = started(run, thread(NAME, age_days=RECENT, today=day(now()), **fields))
    assert not offered(scan)
    dangling = [f for f in scan["findings"] if f["class"] == "thread-dangling-task-ref"]
    assert len(dangling) == 1 and about(dangling[0], NAME) and about(dangling[0], "task-lost")
    assert not about(dangling[0], "task-open")


@pytest.mark.parametrize("fields", [{"tasks": ["task-open", "task-done", "task-stale"]}, {}])
def test_no_reference_is_reported_when_every_task_exists(run, fields):
    scan = started(run, thread(NAME, age_days=RECENT, today=day(now()), **fields))
    assert not [f for f in scan["findings"] if f["class"] == "thread-dangling-task-ref"]


def test_a_resolved_thread_is_not_evaluated(run):
    started(run, quiet())
    path = run.w.state / "OPEN_THREADS.md"
    closed = thread("closed-reply", age_days=LONG_AGO, today=day(now()), hub=HUB, tasks=["task-lost"])
    path.write_bytes((read(path).replace("_(empty)_", closed)).encode("utf-8"))
    scan = run.scan()
    assert offered(scan)
    assert not offered(scan, "closed-reply")
    assert not any(about(finding, "closed-reply") for finding in scan["findings"])


# --------------------------------------------------------------------------
# threads the batch touches
# --------------------------------------------------------------------------

TOUCHES = [
    pytest.param({"threads": [NAME]}, id="its-id-in-the-frontmatter"),
    pytest.param({"body": f"We came back to [[{NAME}]] at last."}, id="its-id-in-the-text"),
    pytest.param({"people": ["vera-lind"], "body": f"More for [[{HUB}]]."}, id="person-and-hub"),
]


def fresh_with_hub() -> str:
    """Nothing has fired: it takes both the closing words and the hub."""
    return thread(NAME, age_days=RECENT, today=day(now()), tasks=["task-open"], hub=HUB)


@pytest.mark.parametrize("says", TOUCHES)
def test_a_thread_a_record_of_the_batch_touches_is_offered(run, says):
    assert offered(started(run, fresh_with_hub(), **says))


@pytest.mark.parametrize("says", TOUCHES)
def test_a_thread_a_note_of_the_batch_touches_is_offered(run, says):
    run.w.note("20260102-insight-pumps", **says)
    run.batch(30, notes=["20260102-insight-pumps"])
    assert offered(started(run, fresh_with_hub()))


@pytest.mark.parametrize("says", [
    pytest.param({}, id="neither"),
    pytest.param({"people": ["vera-lind"]}, id="person-without-the-hub"),
    pytest.param({"body": f"More for [[{HUB}]]."}, id="hub-without-a-person"),
])
def test_a_thread_the_batch_only_brushes_is_not_touched(run, says):
    assert not offered(started(run, fresh_with_hub(), **says))


def test_a_record_of_another_batch_touches_nothing(run):
    """An older record names it; the batches of this run do not hold that record."""
    run.w.record("20251201-meeting-old-talk", threads=[NAME])
    assert not offered(started(run, fresh_with_hub()))


@pytest.mark.parametrize("touched", [True, False])
def test_a_judged_thread_is_asked_about_again_only_when_touched(run, touched):
    started(run, quiet())
    run.judge_all()
    record = "20260103-meeting-second-talk"
    run.w.record(record, threads=[NAME] if touched else [])
    assert offered(run.next(records=[record])) is touched


def test_touched_threads_have_no_cap(run):
    names = [f"reply-{n:02}" for n in range(MANY)]
    scan = started(run, *map(quiet, names), threads=names)
    assert asked(scan, names) == set(names)
    assert scan["remaining"] == 0


# --------------------------------------------------------------------------
# the portion of a run
# --------------------------------------------------------------------------

def many_threads() -> tuple:
    """(blocks, names oldest first); the file has them in another order."""
    names = [f"reply-{n:02}" for n in range(MANY)]
    blocks = [quiet(name, LONG_AGO + MANY - n) for n, name in enumerate(names)]
    return blocks[1::2] + blocks[::2], names


def test_threads_come_oldest_first_and_the_rest_is_counted(run):
    blocks, names = many_threads()
    scan = started(run, *blocks)
    assert asked(scan, names) == set(names[:PORTION])
    assert scan["remaining"] == MANY - PORTION


def test_a_whole_portion_leaves_nothing_behind(run):
    blocks, names = many_threads()
    scan = started(run, *(b for b in blocks if not any(n in b for n in names[PORTION:])))
    assert asked(scan, names) == set(names[:PORTION])
    assert scan["remaining"] == 0


def test_a_touched_thread_comes_beside_the_portion(run):
    """It is the youngest of all, and takes nobody's place."""
    blocks, names = many_threads()
    scan = started(run, fresh_with_hub(), *blocks, threads=[NAME])
    assert offered(scan)
    assert asked(scan, names) == set(names[:PORTION])


@pytest.mark.parametrize("answered", [0, 10, PORTION])
def test_a_repeated_run_offers_no_more(run, answered):
    blocks, names = many_threads()
    scan = started(run, *blocks)
    if answered:
        assert run.judge(run.answers(scan)[:answered]).returncode == 0
    for options in ((), ("--only", "threads")):
        assert not asked(run.scan(*options), names[PORTION:])


def test_the_next_run_goes_on_with_the_rest(run):
    blocks, names = many_threads()
    started(run, *blocks)
    run.judge_all()
    scan = run.next()
    assert asked(scan, names) == set(names[PORTION:])
    assert scan["remaining"] == 0


def many_decisions(run: MaintainRun) -> list:
    """Their names, newest first."""
    names = [f"20260101-decision-{(n * 7) % MANY:02}" for n in range(MANY)]
    for n, name in enumerate(names):
        run.w.note(name, types=("decision",), created=day(days_ago(n)))
    return names


def test_decisions_come_newest_first_and_the_rest_waits_for_the_next_run(run):
    names = many_decisions(run)
    scan = started(run)
    assert asked(scan, names) == set(names[:PORTION])
    assert scan["remaining"] == MANY - PORTION
    run.judge_all()
    assert not asked(run.scan(), names[PORTION:])
    assert not set(names[PORTION:]) & {item.rsplit("/", 1)[-1]
                                       for item in run.w.owe("maintain", "patterns")}
    scan = run.next()
    assert asked(scan, names) == set(names[PORTION:])
    assert scan["remaining"] == 0


def test_each_kind_has_its_own_portion(run):
    decisions = many_decisions(run)
    blocks, threads = many_threads()
    scan = started(run, *blocks)
    assert len(asked(scan, decisions)) == PORTION and len(asked(scan, threads)) == PORTION
    assert scan["remaining"] == 2 * (MANY - PORTION)


# --------------------------------------------------------------------------
# what is remembered, and when it is asked again
# --------------------------------------------------------------------------

def test_the_memory_gets_a_line_for_every_answer(run):
    run.w.note(FIRST_DECISION, types=("decision",))
    scan = started(run, quiet(), quiet("ответ-соседа"))
    assert run.memory() == []
    before = now() - dt.timedelta(minutes=5)
    assert run.judge([{**one, "verdict": "unknown"} for one in run.answers(scan)]).returncode == 0
    lines = run.memory()
    assert len(lines) == 3
    for name in (NAME, "ответ-соседа", FIRST_DECISION):
        line = next(one for one in lines if name in one["id"])
        assert line["verdict"] == "unknown" and line["hash"]
        assert line["run"] == run.w.ledger("maintain")["run_id"]
        assert dt.datetime.fromisoformat(line["at"].replace("Z", "+00:00")) > before


def test_the_memory_only_grows(run):
    started(run, quiet())
    run.judge_all()
    path = run.w.state / "maintain-judgements.jsonl"
    before = path.read_bytes()
    run.threads(quiet(), quiet("neighbour-reply"))
    run.next()
    run.judge_all()
    after = path.read_bytes()
    assert before and after.startswith(before) and len(after) > len(before)


def test_a_run_alone_remembers_nothing(run):
    """To be asked is not to be judged: the next run asks again."""
    started(run, quiet())
    run.scan()
    assert run.memory() == []


@pytest.mark.parametrize("verdict", ["raise", "clear", "unknown"])
def test_a_judged_thread_is_not_asked_about_again(run, verdict):
    scan = started(run, quiet())
    assert run.judge([{**one, "verdict": verdict} for one in run.answers(scan)]).returncode == 0
    run.threads(quiet(), quiet("neighbour-reply"))
    scan = run.next()
    assert not offered(scan)
    assert offered(scan, "neighbour-reply"), "it was never judged"


def judged_once(run: MaintainRun) -> str:
    """The thread of the tests on change: two tasks, one of them open, a hub and an answer."""
    block = thread(NAME, age_days=LONG_AGO, today=day(now()), tasks=["task-open", "task-stale"],
                   hub=HUB)
    started(run, block)
    run.judge_all()
    return block


def new_words(run, block):
    run.threads(block.replace("nobody has answered yet", "the answer was half a promise"))


def task_over(run, _block):
    run.tasks(done=["task-open", "task-done"], stale=["task-stale"])


def task_back(run, _block):
    """No signal fires or falls silent by it, and still the thread is not what was judged."""
    run.tasks(action=["task-open", "task-stale"], done=["task-done"])


def hub_concludes(run, _block):
    run.hub(HUB, conclusion="The supplier will not deliver, we buy elsewhere.")


def other_thread(run, block):
    run.threads(block, thread("neighbour-reply", age_days=RECENT, today=day(now())))


def other_task(run, _block):
    run.tasks(action=["task-open", "task-new"], stale=["task-stale", "task-done"])


def hub_asks(run, _block):
    run.hub(HUB, question="Which bed is the driest?")


def other_hub(run, _block):
    run.hub("hub-beds", conclusion="The beds are fine.")


@pytest.mark.parametrize("change", [new_words, task_over, task_back, hub_concludes])
def test_a_judged_thread_that_changed_is_asked_about_again(run, change):
    change(run, judged_once(run))
    assert offered(run.next())


@pytest.mark.parametrize("change", [other_thread, other_task, hub_asks, other_hub])
def test_a_change_elsewhere_does_not_ask_about_it_again(run, change):
    change(run, judged_once(run))
    assert not offered(run.next())


def tasks_over(run: MaintainRun, *batch) -> dict:
    """A thread of long ago whose tasks are over, with a hub. A person of it in the
    batch, without the hub, silences staleness and does not touch the thread."""
    return started(run, thread(NAME, age_days=LONG_AGO, today=day(now()), tasks=["task-done"],
                               hub=HUB), people=batch or ["someone-else"])


def answered_then(run: MaintainRun, *people: str) -> dict:
    """What was asked is answered, and the next batch speaks of `people`."""
    run.judge_all()
    record = f"20260103-meeting-talk-{len(run.batches)}"
    run.w.record(record, people=people)
    return run.next(records=[record])


def test_a_signal_that_joins_asks_again(run):
    assert offered(tasks_over(run, "vera-lind")), "tasks fired, the hub is to be read"
    assert offered(answered_then(run, "someone-else")), "staleness joined"


def test_the_same_signals_ask_nothing(run):
    assert offered(tasks_over(run, "vera-lind"))
    assert not offered(answered_then(run, "vera-lind"))


def test_a_signal_that_goes_out_asks_nothing_and_neither_does_its_return(run):
    assert offered(tasks_over(run)), "tasks and staleness"
    assert not offered(answered_then(run, "vera-lind")), "staleness went out"
    assert not offered(answered_then(run, "someone-else")), "a set already answered"


def test_a_signal_that_joined_and_was_answered_does_not_ask_twice(run):
    tasks_over(run, "vera-lind")
    assert offered(answered_then(run, "someone-else"))
    assert not offered(answered_then(run, "vera-lind"))
    assert not offered(answered_then(run, "someone-else"))


@pytest.mark.parametrize("dry", [True, False])
def test_a_dry_run_remembers_nothing(run, dry):
    run.threads(quiet())
    run.hub(HUB)
    run.batch()
    run.begin(*["dry-run"] * dry)
    answers = run.answers(run.scan())
    if answers:
        run.judge(answers)
    assert bool(run.memory()) is not dry


@pytest.mark.parametrize("last_is_present", [True, False])
def test_the_last_line_of_an_id_counts(run, last_is_present):
    judged_once(run)
    present = run.memory()[-1]
    lines = [{**present, "hash": "0" * len(str(present["hash"]))}] + [present] * last_is_present
    for line in lines:
        run.w.append("_system/state/maintain-judgements.jsonl", json.dumps(line, ensure_ascii=False))
    assert offered(run.next()) is not last_is_present


@pytest.mark.parametrize("verdict", ["alone", "unknown"])
@pytest.mark.parametrize("change, again", [
    pytest.param(None, False, id="as-it-was"),
    pytest.param(("— first capture", "— first capture\n- **2026-01-03** | cited | — again"), False,
                 id="its-evidence-trail"),
    pytest.param(("\n\nText.\n", "\n\nWe take the smaller pump, it is easier to return.\n"), True,
                 id="its-text"),
])
def test_a_decision_is_asked_about_once_and_again_when_it_changed(run, verdict, change, again):
    note = run.w.note(FIRST_DECISION, types=("decision",))
    scan = started(run)
    assert offered(scan, FIRST_DECISION)
    assert run.judge([{**one, "verdict": verdict} for one in run.answers(scan)]).returncode == 0
    if change:
        text = read(note)
        assert text.count(change[0]) == 1
        write(note, text.replace(*change))
    assert offered(run.next(), FIRST_DECISION) is again


def test_a_pattern_is_found_when_its_second_member_arrives(run):
    """The first was judged alone; the question about the second is about both."""
    run.w.note(FIRST_DECISION, types=("decision",), created=day(days_ago(3)))
    started(run)
    run.judge_all()
    run.w.note(SECOND_DECISION, types=("decision",))
    scan = run.next(notes=[SECOND_DECISION])
    assert asked(scan, (FIRST_DECISION, SECOND_DECISION)) == {SECOND_DECISION}
    printed = run.program("run", "--root", run.w.base, "--json").stdout
    assert FIRST_DECISION in printed, "the model has to learn what to compare it with"
    answers = [{**one, "verdict": "grouped", "evidence": f"The same reason as {FIRST_DECISION}."}
               for one in run.answers(scan)]
    assert run.judge(answers).returncode == 0
    run.close().complete()
    assert run.w.status("maintain", "patterns") == "done"


# --------------------------------------------------------------------------
# the answers
# --------------------------------------------------------------------------

@pytest.mark.parametrize("answer", [
    {"id": "no-such-question"}, {"evidence": ""}, {"evidence": None}, {"verdict": "perhaps"}])
def test_one_bad_answer_refuses_the_whole_file(run, answer):
    scan = started(run, quiet(), quiet("other-reply"))
    good, bad = run.answers(scan)
    assert run.judge([good, {**bad, **answer}]).returncode != 0
    assert run.memory() == []
    run.w.verify("maintain").incomplete(NAME, "other-reply", step="threads")


@pytest.mark.parametrize("verdict", ["raise", "clear", "unknown"])
def test_judge_accepts_an_answer_with_its_evidence(run, verdict):
    scan = started(run, quiet())
    done = run.judge([{**one, "verdict": verdict} for one in run.answers(scan)])
    assert done.returncode == 0, done.stderr
    assert "threads" not in run.w.verify("maintain").missing


@pytest.mark.parametrize("verdict, accepted", [
    ("grouped", True), ("alone", True), ("covered", True), ("unknown", True),
    ("perhaps", False)])
def test_the_answers_about_a_decision_note(run, verdict, accepted):
    run.w.note(FIRST_DECISION, types=("decision",))
    scan = started(run)
    run.w.owe("maintain", "patterns")
    answers = [{**one, "verdict": verdict} for one in run.answers(run.scan())]
    assert len(answers) == 1 and not scan["findings"]
    assert (run.judge(answers).returncode == 0) is accepted
    assert ("patterns" not in run.w.verify("maintain").missing) is accepted


# --------------------------------------------------------------------------
# the program itself
# --------------------------------------------------------------------------

@pytest.mark.parametrize("only, seen", [
    (None, {NAME, FIRST_DECISION}), ("threads", {NAME}), ("patterns", {FIRST_DECISION})])
def test_one_run_prints_both_kinds_and_only_narrows_it(run, only, seen):
    run.w.note(FIRST_DECISION, types=("decision",))
    started(run, quiet())
    scan = run.scan(*(["--only", only] if only else []))
    assert {name for name in (NAME, FIRST_DECISION) if offered(scan, name)} == seen


def test_a_question_carries_ids_and_no_note_body(run):
    scan = started(run, quiet())
    question = next(q for q in scan["questions"] if about(q, NAME))
    assert {"id", "scan", "ask", "refs"} <= set(question)
    assert "The pump question was settled" not in json.dumps(scan, ensure_ascii=False)


def test_the_threads_of_the_owner_are_never_written(run):
    started(run, quiet(), quiet("neighbour-reply"), threads=[NAME])
    path = run.w.state / "OPEN_THREADS.md"
    before = path.read_bytes()
    run.scan()
    run.judge_all()
    assert path.read_bytes() == before, "closing a thread is the owner's"


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_another_base_name_other_scripts_and_line_ends(make_world, newline):
    run = MaintainRun(make_world(OTHER_BASE, processes=True))
    blocks = [quiet("ответ-соседа"),
              thread("новый-насос", age_days=RECENT, today=day(now()), tasks=["task-open"])]
    scan = started(run, *blocks, newline=newline)
    assert offered(scan, "ответ-соседа")
    assert not offered(scan, "новый-насос")
    run.judge_all()
    run.threads(*blocks, quiet("новый-ответ"), newline=newline)
    scan = run.next()
    assert not offered(scan, "ответ-соседа")
    assert offered(scan, "новый-ответ")
