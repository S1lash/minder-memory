"""What proves the steps of each routine, asked through `run_steps.py`.

Every refusal has a sibling run that differs by one thing and is accepted. A
refusal is asserted on the item (a source, a batch, a role, a lens, a draft);
a step is named by id only where the contract names it.

The mechanics of the ledger have their own suite, and so do the lettered checks
of lint.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil

import pytest

from tests.step_checks_fixtures import (  # type: ignore # noqa: F401
    ENGINE_BASE, OTHER_BASE, PRINCIPLE, ContentRun, LensRun, LintRun, MaintainRun, ProcessRun,
    RolesRun, age, batch_id, day, days_ago, fallback, iso, make_world, matcher, no_candidates, now, read,
    self_review, thread, write,
)

FIRST = "2026-01-02T08-00-00Z"
SECOND = "2026-01-03T08-00-00Z_полив"
IDLE = {"nothing", "not-applicable"}
DEAD = re.compile(r"dead.selector")


# --------------------------------------------------------------------------
# process
# --------------------------------------------------------------------------

@pytest.fixture
def process(make_world):
    run = ProcessRun(make_world())
    run.drop(FIRST)
    return run


def close_process(run: ProcessRun, **finish):
    run.finish(**finish)
    run.w.owe_rest("process")
    return run.w.verify("process")


def test_process_a_run_that_did_everything_is_complete(process):
    process.drop(SECOND)
    process.begin()
    process.transcript(FIRST, note_types=["insight"])
    process.transcript(SECOND)
    close_process(process).complete()
    for verdict in process.w.verify_after_gate("process"):
        verdict.complete()


def test_process_in_a_base_with_another_name(make_world):
    run = ProcessRun(make_world(OTHER_BASE, processes=True))
    run.drop("заметка о поливе")
    run.begin()
    note = run.transcript("заметка о поливе", note_types=["decision"],
                          note_id="20260102-decision-полив")
    run.w.owe("process", "alignment")
    run.check_decision(note)
    close_process(run).complete()


def test_process_a_transcript_listed_nowhere_is_missing(process):
    process.drop(SECOND)
    process.begin()
    process.transcript(FIRST)
    process.transcript(SECOND)
    close_process(process, listed=[FIRST], processed=[FIRST]).incomplete(SECOND)


@pytest.mark.parametrize("where", ["listed", "processed"])
def test_process_either_list_proves_a_transcript(process, where):
    process.drop(SECOND)
    process.begin()
    process.transcript(FIRST)
    process.transcript(SECOND)
    other = "processed" if where == "listed" else "listed"
    close_process(process, **{other: [FIRST]}).complete()


def test_process_a_transcript_left_in_the_inbox_is_missing(process):
    process.drop(SECOND)
    process.begin()
    process.transcript(FIRST)
    close_process(process).incomplete(SECOND)


def test_process_no_self_review_file(process):
    process.begin()
    process.transcript(FIRST)
    process.answer_file("self-review", FIRST).unlink()
    close_process(process).incomplete(FIRST, step="self-review")


def test_process_a_self_review_of_another_run_does_not_count(process):
    process.begin()
    process.transcript(FIRST)
    path = process.answer_file("self-review", FIRST)
    other = path.parents[2] / "process-20260101T000000Z-0000" / "self-review" / path.name
    other.parent.mkdir(parents=True)
    shutil.move(str(path), str(other))
    close_process(process).incomplete(FIRST, step="self-review")


def _without(*keys):
    review = self_review()
    for key in keys:
        review.pop(key)
    return review


def _without_list(name):
    review = self_review()
    del review["coverage_manifest"][name]
    return review


@pytest.mark.parametrize("review", [
    pytest.param(_without("fixes_applied"), id="no-list-of-fixes"),
    pytest.param(_without("coverage_manifest"), id="no-scan-lists"),
    *(pytest.param(_without_list(name), id=f"no-list-of-{name}")
      for name in ("people", "topics", "decisions", "actions")),
    pytest.param("{\"coverage_manifest\": ", id="cut-short"),
])
def test_process_a_partial_self_review_is_refused(process, review):
    process.begin()
    process.transcript(FIRST, review=review)
    close_process(process).incomplete(FIRST, step="self-review")


@pytest.mark.parametrize("fixes", [
    [], [{"type": "MISSED", "target_note_id": "n", "brief": "added the hour"}]])
def test_process_a_full_self_review_is_accepted_with_or_without_fixes(process, fixes):
    process.begin()
    process.transcript(FIRST, review=self_review(fixes))
    close_process(process).complete()
    assert process.w.status("process", "self-review") == "done"


def test_process_no_matcher_file(process):
    process.begin()
    process.transcript(FIRST)
    process.answer_file("matcher", FIRST).unlink()
    close_process(process).incomplete(FIRST, step="matcher")


@pytest.mark.parametrize("text", ["", "drip_irrigation looks right", "{\"concepts\": [\"drip"])
def test_process_a_matcher_answer_that_does_not_parse(process, text):
    process.begin()
    process.transcript(FIRST, verdict=text)
    close_process(process).incomplete(FIRST, step="matcher")


def test_process_the_matcher_fallback_is_degraded_and_not_missing(process):
    process.begin()
    process.transcript(FIRST, note_types=["insight"], verdict=fallback())
    close_process(process).complete()
    assert process.w.status("process", "matcher") == "degraded"


def test_process_a_concept_the_matcher_never_returned(process):
    process.begin()
    process.transcript(FIRST, concepts=["drip_irrigation", "rain_barrel"], note_types=["insight"],
                       verdict=matcher(["drip_irrigation"]))
    close_process(process).incomplete(FIRST, step="matcher")


def test_process_a_stray_concept_in_the_note_alone(process):
    process.begin()
    note = process.transcript(FIRST, note_types=["insight"])
    path = process.notes[-1]
    write(path, read(path).replace("concepts: [drip_irrigation]", "concepts: [rain_barrel]"))
    assert note in path.name
    close_process(process).incomplete(FIRST, step="matcher")


@pytest.mark.parametrize("verdict", [
    pytest.param(matcher(["drip_irrigation"], new=["rain_barrel"]), id="existing-and-new"),
    pytest.param(matcher(["Drip Irrigation", "rain-barrel"]), id="names-before-normalising"),
])
def test_process_concepts_the_matcher_returned(process, verdict):
    process.begin()
    process.transcript(FIRST, concepts=["drip_irrigation", "rain_barrel"], note_types=["insight"],
                       verdict=verdict)
    close_process(process).complete()
    assert process.w.status("process", "matcher") == "done"


def test_process_an_honest_no_candidates_is_nothing(process):
    process.begin()
    process.transcript(FIRST, concepts=[], verdict=no_candidates())
    close_process(process).complete()
    assert process.w.status("process", "matcher") == "nothing"


def test_process_no_candidates_beside_written_concepts_is_refused(process):
    process.begin()
    process.transcript(FIRST, concepts=["drip_irrigation"], verdict=no_candidates())
    close_process(process).incomplete(FIRST, step="matcher")


def test_process_a_decision_neither_checked_nor_deferred(process):
    process.begin()
    note = process.transcript(FIRST, note_types=["decision", "insight"])
    assert any(note in item for item in process.w.owe("process", "alignment"))
    close_process(process).incomplete(note, step="alignment")


def test_process_a_decision_checked_in_this_run(process):
    process.begin()
    note = process.transcript(FIRST, note_types=["decision", "insight"])
    process.w.owe("process", "alignment")
    process.check_decision(note)
    close_process(process).complete()
    assert process.w.status("process", "alignment") == "done"


def test_process_a_check_of_an_earlier_run_does_not_count(process):
    process.begin()
    note = process.transcript(FIRST, note_types=["decision"])
    process.w.owe("process", "alignment")
    process.check_decision(note, when=days_ago(2))
    close_process(process).incomplete(note, step="alignment")


@pytest.mark.parametrize("kinds, deferred", [
    pytest.param(["DISTORTED", "MISSED", "THIN DECISION"], True, id="three-fixes"),
    pytest.param(["HALLUCINATED"], True, id="a-removed-invention"),
    pytest.param(["DISTORTED", "MISSED"], False, id="two-fixes"),
    pytest.param([], False, id="no-fixes"),
])
def test_process_a_deferral_follows_from_the_self_review(process, kinds, deferred):
    """Nobody declares it: the file of the self-review is the only evidence."""
    note_id = "20260102-decision-watering"
    fixes = [{"type": kind, "target_note_id": note_id, "brief": "corrected"} for kind in kinds]
    process.begin()
    process.transcript(FIRST, note_types=["decision"], note_id=note_id,
                       review=self_review(fixes))
    process.w.owe("process", "alignment")
    verdict = close_process(process)
    verdict.complete() if deferred else verdict.incomplete(note_id, step="alignment")


def test_process_fixes_are_counted_note_by_note(process):
    """Three in the transcript, two in this decision: it is not deferred."""
    note_id = "20260102-decision-watering"
    process.begin()
    process.transcript(FIRST, note_types=["decision"], note_id=note_id, review=self_review([
        {"type": "MISSED", "target_note_id": target, "brief": "corrected"}
        for target in (note_id, note_id, "20260102-insight-another")]))
    process.w.owe("process", "alignment")
    close_process(process).incomplete(note_id, step="alignment")


@pytest.mark.parametrize("checked", [True, False])
def test_process_a_listed_observation_is_owed_like_a_decision(process, checked):
    process.begin()
    record = f"{day(now()).replace('-', '')}-observation-garden-1"
    process.transcript(FIRST, kind="observation",
                       review=self_review(tradeoffs=[f"_records/observations/{record}.md"]))
    process.w.owe("process", "alignment")
    if checked:
        process.check_decision(record)
        close_process(process).complete()
    else:
        close_process(process).incomplete(record, step="alignment")


def test_process_decisions_on_disk_and_none_considered(process):
    """The list was frozen while empty; the note the selector should see exists."""
    process.begin()
    assert process.w.owe("process", "alignment") == []
    process.transcript(FIRST, note_types=["decision"])
    verdict = close_process(process, considered=0).incomplete(step="alignment")
    assert DEAD.search(verdict.missing["alignment"])


def test_process_no_decision_at_all_is_not_a_dead_selector(process):
    process.begin()
    process.transcript(FIRST, note_types=["insight"])
    assert process.w.owe("process", "alignment") == []
    close_process(process).complete()
    assert process.w.status("process", "alignment") == "nothing"


@pytest.mark.parametrize("artefact", ["manifest", "report", "row", "log"])
def test_process_each_batch_artefact_is_needed(process, artefact):
    process.w.prepend("log_process.md", f"## {day(days_ago(1))} — Processing: an earlier batch\n\n"
                                        "**Sources:** 1\n**Batches:** 1 — 20260101-080000\n")
    process.begin()
    process.transcript(FIRST)
    verdicts = [close_process(process, **{artefact: False}),
                *process.w.verify_after_gate("process")]
    assert any(verdict.missing for verdict in verdicts), verdicts


def test_process_an_empty_inbox_owes_nothing(make_world):
    world = make_world()
    world.begin("process")
    world.verify("process").complete()
    assert world.statuses("process") <= IDLE


def test_process_an_inbox_nobody_read_is_not_an_empty_one(process):
    process.begin()
    process.w.owe_rest("process")
    process.w.verify("process").incomplete(FIRST)


def test_process_metric_days_alone_need_no_sub_agent_files(make_world):
    run = ProcessRun(make_world())
    run.drop_metric("2026-01-02")
    run.begin()
    run.metric_day("2026-01-02")
    close_process(run).complete()
    assert {run.w.status("process", step) for step in ("self-review", "matcher")} == {"nothing"}
    assert run.w.status("process", "alignment") in IDLE


def test_process_a_metric_day_does_not_excuse_a_transcript(process):
    process.drop_metric("2026-01-02")
    process.begin()
    process.metric_day("2026-01-02")
    process.transcript(FIRST)
    process.answer_file("self-review", FIRST).unlink()
    close_process(process).incomplete(FIRST, step="self-review")


@pytest.mark.parametrize("answered", [True, False])
def test_process_reprocess_corpus_owes_the_matcher_and_no_review(process, answered):
    record = "20260101-meeting-garden-1"
    process.w.record(record, concepts=["drip_irrigation"], created="2026-01-01")
    process.w.note("20260101-decision-garden-1", types=("decision",), created="2026-01-01",
                   concepts=["drip_irrigation"], extra=f"extracted_from: {record}\n")
    process.begin("reprocess-corpus")
    owed = process.w.owe("process", "matcher")
    assert owed and FIRST not in owed
    for item in owed if answered else owed[:-1]:
        process.answer("matcher", item, matcher(["drip_irrigation"]))
    verdict = close_process(process)
    verdict.complete() if answered else verdict.incomplete(step="matcher")
    assert process.w.status("process", "self-review") == "not-applicable"
    assert process.w.status("process", "alignment") == "not-applicable"


def test_process_a_flat_file_is_known_by_its_stem(make_world):
    run = ProcessRun(make_world())
    stem = run.drop_flat("2026-01-02 полив грядок")
    run.begin()
    assert run.w.owe("process", "self-review") == [stem]
    run.transcript(stem, note_types=["insight"])
    close_process(run).complete()


@pytest.mark.parametrize("modes, taken", [
    ([], 12), (["limit=3"], 3), (["limit=all"], 14), (["limit=0"], 0), (["limit=40"], 14)])
def test_process_owes_the_oldest_up_to_the_cap(make_world, modes, taken):
    run = ProcessRun(make_world())
    names = [run.drop(f"2026-01-{n:02d}T08-00-00Z") for n in range(14, 0, -1)]
    run.drop_metric("2026-01-01")
    run.begin(*modes)
    assert sorted(run.w.owe("process", "self-review")) == sorted(names)[:taken]


def test_process_files_beyond_the_cap_are_not_missing(process):
    process.drop(SECOND)
    process.begin("limit=1")
    process.transcript(FIRST)
    close_process(process).complete()


ASKED = f"file=_sources/inbox/voice-notes/{FIRST}/transcript.md"
METRIC = "2026-01-09"


@pytest.fixture
def full_inbox(process):
    """FIRST among everything else an inbox may hold."""
    process.drop(SECOND)
    process.drop_flat("полив-вечером")
    process.drop_metric(METRIC)
    return process


@pytest.mark.parametrize("more", [[], ["reprocess"]], ids=["alone", "with-reprocess"])
def test_process_an_asked_file_is_the_only_one_owed(full_inbox, more):
    full_inbox.begin(ASKED, *more)
    assert full_inbox.w.owed("process", "sources") == [FIRST]
    assert full_inbox.w.owe("process", "self-review") == [FIRST]
    assert full_inbox.w.owe("process", "matcher") == [FIRST]
    full_inbox.transcript(FIRST)
    close_process(full_inbox).complete()
    inbox = full_inbox.w.base / "_sources/inbox"
    assert (inbox / "voice-notes" / SECOND / "transcript.md").is_file()
    assert (inbox / "garmin" / f"{METRIC}.md").is_file()


@pytest.mark.parametrize("more", [[], ["reprocess"]], ids=["alone", "with-reprocess"])
def test_process_an_asked_file_left_undone_is_the_only_one_missing(full_inbox, more):
    full_inbox.begin(ASKED, *more)
    full_inbox.w.owe_rest("process")
    verdict = full_inbox.w.verify("process").incomplete(FIRST, step="sources")
    said = "".join(verdict.missing.values())
    assert not [other for other in (SECOND, "полив-вечером", METRIC) if other in said]


def test_process_without_an_asked_file_everything_is_owed(full_inbox):
    full_inbox.begin()
    owed = " ".join(full_inbox.w.owed("process", "sources"))
    assert all(name in owed for name in (FIRST, SECOND, "полив-вечером", METRIC))


@pytest.mark.parametrize("more", [[], ["reprocess"]], ids=["alone", "with-reprocess"])
def test_process_two_asked_files_are_both_owed(full_inbox, more):
    full_inbox.begin(ASKED, ASKED.replace(FIRST, SECOND), *more)
    assert set(full_inbox.w.owed("process", "sources")) == {FIRST, SECOND}


@pytest.mark.parametrize("more", [[], ["reprocess"]], ids=["alone", "with-reprocess"])
def test_process_an_asked_file_that_was_processed_before(full_inbox, more):
    """It is looked at again, and the inbox still waits for its own run."""
    done = full_inbox.left_behind("2025-12-01T08-00-00Z", listed=True)
    full_inbox.begin(f"file={full_inbox.path_of(done)}", *more)
    assert full_inbox.w.owed("process", "sources") == [done]


@pytest.mark.parametrize("more", [[], ["reprocess"]], ids=["alone", "with-reprocess"])
def test_process_an_asked_metric_day_brings_no_transcript(full_inbox, more):
    full_inbox.begin(f"file=_sources/inbox/garmin/{METRIC}.md", *more)
    owed = full_inbox.w.owed("process", "sources")
    assert len(owed) == 1 and METRIC in owed[0]
    assert full_inbox.w.owe("process", "self-review") == []


@pytest.mark.parametrize("listed", [True, False])
def test_process_a_file_an_earlier_run_moved_and_never_finished(process, listed):
    process.w.git_init()
    left = process.left_behind("2026-01-01T08-00-00Z", listed)
    process.begin()
    assert sorted(process.w.owe("process", "matcher")) == ([FIRST] if listed else [left, FIRST])
    process.transcript(FIRST)
    verdict = close_process(process)
    verdict.complete() if listed else verdict.incomplete(left, step="self-review")


def test_process_a_leftover_committed_this_week_is_owed(process):
    """Its week starts when it reached `processed/`, not when it was first
    delivered, and the clock of the file says nothing about either."""
    process.w.git_init(days_ago(40))
    name = process.drop("2026-01-01T08-00-00Z_полив")
    process.w.commit(days_ago(30))
    inbox = process.w.base / "_sources/inbox/voice-notes" / name
    shutil.move(str(inbox), str(process.w.base / "_sources/processed/voice-notes" / name))
    age(process.w.base / process.path_of(name), days_ago(30))
    process.w.commit(days_ago(2))
    process.begin()
    assert sorted(process.w.owe("process", "self-review")) == [name, FIRST]


def test_process_older_leftovers_are_counted_and_not_owed(process):
    for name in ("2025-11-01T08-00-00Z", "2025-11-02T08-00-00Z_полив", "2025-11-03T08-00-00Z"):
        process.left_behind(name)
    process.w.git_init(days_ago(20))
    process.begin()
    assert process.w.owe("process", "self-review") == [FIRST]
    process.transcript(FIRST)
    close_process(process).complete()
    details = [row["detail"] for row in process.w.ledger("process")["results"].values()]
    assert any(re.search(r"\b3\b", detail) for detail in details), details


def test_process_a_leftover_on_the_shallow_boundary_is_counted_and_not_owed(process, tmp_path):
    """The oldest commit of a shallow clone seems to add every file there was;
    only what a later commit added is known to have arrived this week."""
    for name in ("2025-11-01T08-00-00Z", "2025-11-02T08-00-00Z_полив", "2025-11-03T08-00-00Z"):
        process.left_behind(name)
    process.w.git_init(days_ago(40))
    process.w.commit(days_ago(3))
    neighbour = process.left_behind("2026-01-01T08-00-00Z")
    process.w.commit(days_ago(2))
    process.w.git_shallow(2, tmp_path)
    process.begin()
    assert sorted(process.w.owe("process", "self-review")) == [neighbour, FIRST]
    for name in (neighbour, FIRST):
        process.transcript(name)
    close_process(process).complete()
    details = [row["detail"] for row in process.w.ledger("process")["results"].values()]
    assert any(re.search(r"\b3\b", detail) for detail in details), details


@pytest.mark.parametrize("cited", [True, False])
def test_process_a_leftover_some_note_cites_was_processed(process, cited):
    process.w.git_init()
    left = process.left_behind("2026-01-01T08-00-00Z")
    process.w.record("20260101-meeting-garden", source=process.path_of(left if cited else FIRST))
    process.begin()
    assert sorted(process.w.owe("process", "self-review")) == ([FIRST] if cited else [left, FIRST])


def test_process_leftovers_come_first_and_count_toward_the_cap(process):
    process.drop(SECOND)
    process.w.git_init()
    left = process.left_behind("2026-01-09T08-00-00Z")
    process.begin("limit=2")
    assert sorted(process.w.owe("process", "self-review")) == [FIRST, left]


@pytest.mark.parametrize("said", [True, False])
def test_process_a_noise_line_is_a_result(process, said):
    """A row in PROCESSED.md alone does not say why nothing was extracted."""
    process.drop(SECOND)
    process.begin()
    process.transcript(FIRST)
    inbox = process.w.base / "_sources/inbox/voice-notes" / SECOND
    shutil.move(str(inbox), str(process.w.base / "_sources/processed/voice-notes" / SECOND))
    process.w.append("_system/state/PROCESSED.md",
                     f"| {process.path_of(SECOND)} | noise | {day(now())} |")
    verdict = close_process(process, noise=[SECOND] if said else [])
    verdict.complete() if said else verdict.incomplete(SECOND, step="self-review")


# --------------------------------------------------------------------------
# maintain
# --------------------------------------------------------------------------

@pytest.fixture
def maintain(make_world):
    run = MaintainRun(make_world())
    run.threads()
    run.tasks(done=["task-over"])
    return run


def close_maintain(run: MaintainRun, skip: str | None = None):
    run.post_loop(skip)
    run.w.owe_rest("maintain")
    return run.w.verify("maintain")


def test_maintain_nothing_unprocessed(maintain):
    maintain.begin()
    maintain.w.verify("maintain").complete()
    assert maintain.w.statuses("maintain") <= IDLE


def test_maintain_a_batch_waiting_is_not_nothing(maintain):
    waiting = maintain.batch()
    maintain.begin()
    maintain.w.owe_rest("maintain")
    maintain.w.verify("maintain").incomplete(waiting)


def test_maintain_an_integrated_batch_is_not_waiting(maintain):
    maintain.integrate(maintain.batch())
    maintain.begin()
    maintain.w.owe_rest("maintain")
    maintain.w.verify("maintain").complete()


def _something_to_judge(run: MaintainRun) -> None:
    run.threads(_reachable("supplier-reply"))
    run.w.note("20260101-decision-pump", types=("decision",), created=day(days_ago(5)))


@pytest.mark.parametrize("dry", [True, False])
def test_maintain_a_dry_run_lists_the_batches_and_owes_no_work(maintain, dry):
    """The same base and the same nothing done: a real run is missing all of it."""
    _something_to_judge(maintain)
    batches = [maintain.batch(90), maintain.batch(30)]
    maintain.begin(*["dry-run"] * dry)
    listed = json.dumps(maintain.w.ledger("maintain"))
    assert all(batch in listed for batch in batches)
    maintain.w.owe_rest("maintain")
    verdict = maintain.w.verify("maintain")
    if dry:
        verdict.complete()
        others = {step: row["status"] for step, row in maintain.w.ledger("maintain")["results"].items()
                  if step != "batches"}
        assert set(others.values()) <= IDLE, others
    else:
        verdict.incomplete(*batches, step="batches")
        verdict.incomplete("supplier-reply", step="threads")


def test_maintain_a_dry_run_with_no_batch_waiting(maintain):
    maintain.integrate(maintain.batch())
    maintain.begin("dry-run")
    maintain.w.owe_rest("maintain")
    maintain.w.verify("maintain").complete()
    assert maintain.w.statuses("maintain") <= IDLE


def test_maintain_a_real_run_after_a_dry_one_owes_everything(maintain):
    _something_to_judge(maintain)
    waiting = maintain.batch()
    maintain.begin("dry-run")
    maintain.w.owe_rest("maintain")
    maintain.w.verify("maintain").complete()
    maintain.begin()
    assert maintain.w.owed("maintain", "batches") == [waiting]
    assert maintain.w.owe("maintain", "threads") and maintain.w.owe("maintain", "patterns")


def test_maintain_two_batches_integrated(maintain):
    batches = [maintain.batch(90), maintain.batch(30)]
    maintain.begin()
    for one in batches:
        maintain.integrate(one)
    close_maintain(maintain).complete()


@pytest.mark.parametrize("lost", ["log", "manifest"])
def test_maintain_one_of_two_batches_left_without_its_trace(maintain, lost):
    first, second = maintain.batch(90), maintain.batch(30)
    maintain.begin()
    maintain.integrate(first)
    maintain.integrate(second, **{lost: False})
    verdict = close_maintain(maintain).incomplete(second)
    assert first not in "".join(verdict.missing.values())


def _reachable(name: str) -> str:
    """Nobody spoke of it for long and its only task is over: two signals without a reader."""
    return thread(name, age_days=60, today=day(now()), tasks=["task-over"])


def test_maintain_threads_are_frozen_after_the_run_added_its_own(maintain):
    maintain.threads(_reachable("supplier-reply"))
    one = maintain.batch()
    maintain.begin()
    maintain.threads(_reachable("supplier-reply"), _reachable("ответ-соседа"))
    owed = maintain.w.owe("maintain", "threads")
    assert any("supplier-reply" in item for item in owed)
    assert any("ответ-соседа" in item for item in owed)
    maintain.judge_all()
    maintain.integrate(one)
    close_maintain(maintain).complete()
    assert maintain.w.status("maintain", "threads") == "done"


def test_maintain_a_thread_nobody_judged(maintain):
    maintain.threads(_reachable("supplier-reply"), _reachable("neighbour-reply"))
    one = maintain.batch()
    maintain.begin()
    maintain.w.owe("maintain", "threads")
    done = maintain.judge(maintain.answers(maintain.scan(), skip="neighbour-reply"))
    assert done.returncode == 0, done.stderr
    maintain.integrate(one)
    verdict = close_maintain(maintain).incomplete("neighbour-reply", step="threads")
    assert "supplier-reply" not in verdict.missing["threads"]


def test_maintain_a_thread_that_cannot_close_needs_no_answer(maintain):
    maintain.tasks(action=["task-order-pump"])
    maintain.threads(thread("supplier-reply", age_days=3, today=day(now()),
                            tasks=["task-order-pump"]))
    one = maintain.batch()
    maintain.begin()
    assert maintain.w.owe("maintain", "threads") == []
    maintain.scan()
    maintain.integrate(one)
    close_maintain(maintain).complete()
    assert maintain.w.status("maintain", "threads") == "nothing"


def test_maintain_nothing_new_to_ask_when_all_are_judged(maintain):
    """Both kinds are there, and both were answered in the run before."""
    maintain.threads(_reachable("supplier-reply"))
    maintain.w.note("20260101-decision-pump", types=("decision",), created=day(days_ago(5)))
    maintain.batch()
    maintain.begin()
    assert maintain.w.owe("maintain", "threads") and maintain.w.owe("maintain", "patterns")
    maintain.judge_all()
    maintain.next()
    assert maintain.w.owed("maintain", "threads") == []
    assert maintain.w.owed("maintain", "patterns") == []
    maintain.close().complete()
    assert maintain.w.status("maintain", "threads") == "nothing"
    assert maintain.w.status("maintain", "patterns") == "nothing"


@pytest.mark.parametrize("step", ["threads", "patterns"])
def test_maintain_something_new_is_owed_beside_the_judged(maintain, step):
    maintain.threads(_reachable("supplier-reply"))
    maintain.w.note("20260101-decision-pump", types=("decision",), created=day(days_ago(5)))
    maintain.batch()
    maintain.begin()
    maintain.w.owe("maintain", "threads")
    maintain.w.owe("maintain", "patterns")
    maintain.judge_all()
    maintain.close().complete()
    if step == "threads":
        maintain.threads(_reachable("supplier-reply"), _reachable("neighbour-reply"))
        new, old = "neighbour-reply", "supplier-reply"
    else:
        maintain.w.note("20260102-decision-полив", types=("decision",), created=day(days_ago(1)))
        new, old = "20260102-decision-полив", "20260101-decision-pump"
    maintain.next()
    verdict = maintain.close().incomplete(new, step=step)
    assert old not in "".join(verdict.missing.values())


@pytest.mark.parametrize("section, complete", [("Active", False), ("Resolved", True)])
def test_maintain_threads_the_selector_cannot_see(maintain, section, complete):
    """A code fence nobody closed hides an open thread; a resolved one is nobody's question."""
    path = maintain.w.state / "OPEN_THREADS.md"
    maintain.threads(_reachable("supplier-reply"))
    text = read(path)
    if section == "Active":
        text = text.replace("\n## Active\n", "\n## Active\n\n```\n")
    else:
        block = _reachable("supplier-reply")
        text = text.replace(block, "").replace("_(empty)_", block)
    write(path, text)
    maintain.batch()
    maintain.begin()
    owed = maintain.w.owe("maintain", "threads")
    verdict = maintain.close()
    if complete:
        assert owed == []
        verdict.complete()
        assert maintain.w.status("maintain", "threads") == "nothing"
    else:
        verdict.incomplete(step="threads")
        assert owed or DEAD.search(verdict.missing["threads"])


@pytest.mark.parametrize("left, complete", [
    pytest.param("renamed", False, id="its-heading-has-another-name"),
    pytest.param("no-heading", False, id="text-and-no-section"),
    pytest.param("empty", True, id="empty-section"),
    pytest.param("absent", True, id="no-file"),
])
def test_maintain_a_threads_file_without_its_active_section(maintain, left, complete):
    path = maintain.w.state / "OPEN_THREADS.md"
    maintain.threads(*([] if left == "empty" else [_reachable("supplier-reply")]))
    if left == "renamed":
        write(path, read(path).replace("\n## Active\n", "\n## Waiting for somebody\n"))
    elif left == "no-heading":
        write(path, "# Open Threads\n\nWe still wait for the supplier.\n")
    elif left == "absent":
        path.unlink()
    maintain.batch()
    maintain.begin()
    assert maintain.w.owe("maintain", "threads") == []
    verdict = maintain.close()
    if complete:
        verdict.complete()
        assert maintain.w.status("maintain", "threads") == "nothing"
    else:
        verdict.incomplete(step="threads")
        assert DEAD.search(verdict.missing["threads"])


def test_maintain_patterns_list_the_decisions_of_thirty_days(maintain):
    maintain.w.note("20260101-decision-recent", types=("decision", "insight"),
                    created=day(days_ago(10)))
    maintain.w.note("20260101-decision-long-ago", types=("decision",), created=day(days_ago(45)))
    maintain.w.note("20260101-insight-recent", types=("insight",), created=day(days_ago(10)))
    maintain.batch()
    maintain.begin()
    owed = " ".join(maintain.w.owe("maintain", "patterns"))
    assert "20260101-decision-recent" in owed
    assert "20260101-decision-long-ago" not in owed
    assert "20260101-insight-recent" not in owed


@pytest.mark.parametrize("answered", [True, False])
def test_maintain_every_listed_decision_has_its_answer(maintain, answered):
    for name in ("pump", "полив"):
        maintain.w.note(f"20260101-decision-{name}", types=("decision",), created=day(days_ago(5)))
    one = maintain.batch()
    maintain.begin()
    maintain.w.owe("maintain", "patterns")
    skip = None if answered else "20260101-decision-полив"
    done = maintain.judge(maintain.answers(maintain.scan(), skip=skip))
    assert done.returncode == 0, done.stderr
    maintain.integrate(one)
    verdict = close_maintain(maintain)
    if answered:
        verdict.complete()
        assert maintain.w.status("maintain", "patterns") == "done"
    else:
        verdict.incomplete("20260101-decision-полив", step="patterns")
        assert "20260101-decision-pump" not in verdict.missing["patterns"]


def test_maintain_a_decision_the_selector_cannot_read(maintain):
    """Its frontmatter does not parse, so a selector that reads it finds no decision at all."""
    maintain.w.note("20260101-decision-recent", types=("decision",), created=day(days_ago(1)),
                    extra="aliases: [never closed\n")
    maintain.batch()
    maintain.begin()
    owed = maintain.w.owe("maintain", "patterns")
    verdict = maintain.close().incomplete(step="patterns")
    assert owed or DEAD.search(verdict.missing["patterns"])


def test_maintain_patterns_without_a_recent_decision_is_nothing(maintain):
    maintain.w.note("20260101-decision-long-ago", types=("decision",), created=day(days_ago(45)))
    one = maintain.batch()
    maintain.begin()
    maintain.integrate(one)
    close_maintain(maintain).complete()
    assert maintain.w.status("maintain", "patterns") == "nothing"


@pytest.mark.parametrize("view", ["CURRENT_CONTEXT.md", "INDEX.md", "CONTENT_MAP.md"])
def test_maintain_a_view_older_than_the_run(maintain, view):
    one = maintain.batch()
    maintain.begin()
    maintain.integrate(one)
    age(maintain.w.base / "_system/views" / view)
    close_maintain(maintain, skip=view).incomplete()


def _sources_of_every_render_change(run: MaintainRun) -> None:
    """Something each of the renders that write only on change has to pick up."""
    base = run.w.base
    run.hub("hub-pumps")
    hub = base / "5_meta/mocs/hub-pumps.md"
    write(hub, read(hub).replace("map_mode: curated", "map_mode: derived"))
    run.w.record("20260102-meeting-pumps", projects=["pumps"])
    run.w.note("20260102-insight-pumps", tags=("topic/pumps",))
    write(base / "0_constitution/axiom/axiom-identity-001.md",
          PRINCIPLE.replace("status: active", "status: active\ncognitive_axes: [structure-of-thought]"))


@pytest.mark.parametrize("behind", [None, "hub-maps", "hub-cognitive-model.md", "TAGS.md",
                                    "HUB_INDEX.md"])
def test_maintain_a_render_whose_sources_moved_on(maintain, behind):
    """These write only on change, so only their content can show it."""
    for shipped, seeded in (
            ("5_meta/mocs/hub-cognitive-model.template.md", "5_meta/mocs/hub-cognitive-model.md"),
            ("_system/registries/lenses/cognitive-model/prompt.md",) * 2):
        write(maintain.w.base / seeded, read(ENGINE_BASE / shipped))
    one = maintain.batch()
    maintain.begin()
    _sources_of_every_render_change(maintain)
    maintain.integrate(one)
    verdict = close_maintain(maintain, skip=behind)
    verdict.incomplete() if behind else verdict.complete()


def test_maintain_a_render_its_own_rule_leaves_untouched(maintain):
    """Nothing the registry reads has changed, so its renderer writes nothing."""
    tags = maintain.w.base / "_system/registries/TAGS.md"
    before = tags.stat().st_mtime
    one = maintain.batch()
    maintain.begin()
    maintain.integrate(one)
    maintain.post_loop()
    assert tags.stat().st_mtime == before
    maintain.w.owe_rest("maintain")
    maintain.w.verify("maintain").complete()


@pytest.mark.parametrize("skip, complete", [
    pytest.param(None, True, id="rendered"),
    pytest.param("all", False, id="only-the-log-says-so"),
])
def test_maintain_post_loop_finishes_what_the_last_run_left(maintain, skip, complete):
    maintain.integrate(maintain.batch())
    maintain.begin("post-loop")
    verdict = close_maintain(maintain, skip=skip)
    verdict.complete() if complete else verdict.incomplete()
    assert maintain.w.status("maintain", "threads") in IDLE


def test_maintain_post_loop_due_and_nothing_done(maintain):
    maintain.integrate(maintain.batch())
    maintain.begin("post-loop")
    maintain.w.owe_rest("maintain")
    maintain.w.verify("maintain").incomplete()


def test_maintain_post_loop_is_not_due_after_a_finished_run(maintain):
    maintain.integrate(maintain.batch())
    maintain.post_loop()
    for view in (maintain.w.base / "_system/views").glob("*.md"):
        age(view)
    maintain.begin("post-loop")
    maintain.w.owe_rest("maintain")
    maintain.w.verify("maintain").complete()
    assert maintain.w.statuses("maintain") <= IDLE


def test_maintain_in_a_base_with_another_name(make_world):
    run = MaintainRun(make_world(OTHER_BASE, processes=True))
    run.tasks(done=["task-over"])
    run.threads(_reachable("ответ-соседа"))
    one = run.batch()
    run.begin()
    assert run.w.owe("maintain", "threads")
    run.judge_all()
    run.integrate(one)
    close_maintain(run).complete()


# --------------------------------------------------------------------------
# roles
# --------------------------------------------------------------------------

@pytest.fixture
def roles(make_world):
    return RolesRun(make_world())


def close_roles(run: RolesRun):
    run.w.owe_rest("roles")
    return run.w.verify("roles")


@pytest.mark.parametrize("outcome", ["ok", "idle", "degraded", "error"])
def test_roles_a_due_role_with_its_line(roles, outcome):
    roles.role("gardener")
    roles.w.begin("roles")
    roles.log("gardener", outcome)
    close_roles(roles).complete()


def test_roles_a_due_role_without_a_line_is_not_run_again(roles):
    roles.role("gardener")
    roles.role("librarian")
    roles.w.begin("roles")
    roles.log("gardener", "ok")
    verdict = close_roles(roles).incomplete("librarian")
    assert "gardener" not in "".join(verdict.missing.values())
    assert verdict.do and all(do.startswith("none") for do in verdict.do.values()), repr(verdict)


def test_roles_a_line_of_yesterday_does_not_count(roles):
    roles.role("gardener")
    roles.log("gardener", "ok", when=days_ago(2))
    roles.w.begin("roles")
    close_roles(roles).incomplete("gardener")


def test_roles_a_role_skipped_before_dispatch_has_its_reason(roles):
    """The skill logs a role whose credentials are unavailable, and does not run it."""
    roles.role("gardener")
    roles.w.begin("roles")
    roles.log("gardener", "error", note="credentials unavailable: GARDEN_TOKEN")
    close_roles(roles).complete()


def _reason(roles: RolesRun, ledger: dict, role: str):
    path = roles.w.repo / ".scheduler-state/steps/roles" / ledger["run_id"] / f"{role}.json"
    return json.loads(read(path)) if path.exists() else None


@pytest.mark.parametrize("command", ["role-begin", "context"])
def test_roles_a_role_stopped_before_dispatch_leaves_its_reason(roles, command):
    """No git repository stops the first command, no run frame the second."""
    if command == "context":
        roles.w.git_init()
    roles.role("gardener")
    roles.role("librarian")
    ledger = roles.w.begin("roles")
    assert roles.command(command, "gardener").returncode != 0
    assert "reason" in json.dumps(_reason(roles, ledger, "gardener"))
    assert not (roles.w.base / "_system/roles/gardener/log.jsonl").exists()
    verdict = close_roles(roles).incomplete("librarian")
    assert "gardener" not in "".join(verdict.missing.values())


def test_roles_a_role_that_was_ready_and_never_ran_is_missing(roles):
    roles.w.git_init()
    roles.frame()
    roles.role("gardener")
    ledger = roles.w.begin("roles")
    for command in ("role-begin", "context"):
        done = roles.command(command, "gardener")
        assert done.returncode == 0, done.stderr
    assert _reason(roles, ledger, "gardener") is None
    close_roles(roles).incomplete("gardener")


def test_roles_paused_and_not_due_roles_owe_nothing(roles):
    roles.role("gardener", status="paused")
    roles.role("librarian", cadence="daily")
    roles.log("librarian", "ok")
    roles.w.begin("roles")
    close_roles(roles).complete()
    assert roles.w.statuses("roles") <= IDLE


def test_roles_a_role_that_ran_stays_owed(roles):
    """Its own line makes it no longer due; the list frozen at the start holds."""
    roles.role("gardener")
    ledger = roles.w.begin("roles")
    assert "gardener" in json.dumps(ledger["owed"])
    roles.log("gardener", "ok")
    close_roles(roles).complete()
    assert "done" in roles.w.statuses("roles")


def test_roles_in_a_base_with_another_name(make_world):
    run = RolesRun(make_world(OTHER_BASE, processes=True))
    run.role("gardener")
    run.role("librarian")
    run.w.begin("roles")
    run.log("gardener", "ok", note="полив проверен")
    close_roles(run).incomplete("librarian")


# --------------------------------------------------------------------------
# agent-lens
# --------------------------------------------------------------------------

@pytest.fixture
def lenses(make_world):
    run = LensRun(make_world())
    run.lens("dry-beds")
    run.lens("quiet-corners")
    return run


def close_lenses(run: LensRun, **finish):
    run.finish(**finish)
    run.w.owe_rest("agent-lens")
    return run.w.verify("agent-lens")


@pytest.mark.parametrize("second", ["ok", "empty", "rejected"])
def test_lens_every_due_lens_has_a_result(lenses, second):
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "ok")
    lenses.result("quiet-corners", second)
    close_lenses(lenses).complete()


def test_lens_a_night_with_nothing_found_needs_no_manifest(lenses):
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "empty")
    lenses.result("quiet-corners", "rejected")
    close_lenses(lenses).complete()


def test_lens_a_due_lens_without_a_line(lenses):
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "ok")
    verdict = close_lenses(lenses).incomplete("quiet-corners")
    assert "dry-beds" not in "".join(verdict.missing.values())


def test_lens_ok_without_its_output(lenses):
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "ok")
    lenses.result("quiet-corners", "ok", output=False)
    close_lenses(lenses).incomplete("quiet-corners")


def test_lens_ok_without_its_manifest_entry(lenses):
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "ok")
    lenses.result("quiet-corners", "ok")
    close_lenses(lenses, without="quiet-corners").incomplete("quiet-corners")


def test_lens_an_error_is_missing(lenses):
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "ok")
    lenses.result("quiet-corners", "error")
    close_lenses(lenses).incomplete("quiet-corners")


@pytest.mark.parametrize("refused", [True, False])
def test_lens_a_row_the_registry_check_refuses(lenses, refused):
    """`self_history` has no default: without it the runner skips the lens and no line appears."""
    if refused:
        prompt = lenses.w.base / "_system/registries/lenses/quiet-corners/prompt.md"
        write(prompt, read(prompt).replace("self_history: longitudinal\n", ""))
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "ok")
    if not refused:
        lenses.result("quiet-corners", "ok")
    verdict = close_lenses(lenses)
    if refused:
        verdict.incomplete("quiet-corners")
        assert "dry-beds" not in "".join(verdict.missing.values())
    else:
        verdict.complete()


@pytest.mark.parametrize("status", ["active", "paused"])
@pytest.mark.parametrize("broken, folders", [
    pytest.param("frontmatter", ["полив"], id="frontmatter-that-does-not-parse"),
    pytest.param("id", ["полив", "watering-copy"], id="an-id-used-twice"),
])
def test_lens_a_definition_that_cannot_be_read(lenses, broken, folders, status):
    """An active one is owed by its folder, whatever it calls itself; a paused one owes nothing."""
    for folder in folders:
        lenses.lens(folder, status=status)
        prompt = lenses.w.base / "_system/registries/lenses" / folder / "prompt.md"
        wrong = (f"id: {folder}\n", "id: watering\n") if broken == "id" else \
            (f"name: {folder}\n", "name: [never closed\n")
        assert read(prompt).count(wrong[0]) == 1
        write(prompt, read(prompt).replace(*wrong))
    lenses.w.begin("agent-lens")
    lenses.result("dry-beds", "ok")
    lenses.result("quiet-corners", "ok")
    owed = lenses.w.owed("agent-lens", "lenses")
    verdict = close_lenses(lenses)
    if status == "active":
        assert set(owed) == {"dry-beds", "quiet-corners", *folders}
        verdict.incomplete(*folders)
        assert "dry-beds" not in "".join(verdict.missing.values())
    else:
        assert set(owed) == {"dry-beds", "quiet-corners"}
        verdict.complete()


def test_lens_nothing_due(make_world):
    run = LensRun(make_world())
    run.lens("dry-beds", status="paused")
    run.lens("quiet-corners")
    run.result("quiet-corners", "empty")
    run.w.begin("agent-lens")
    run.w.owe_rest("agent-lens")
    run.w.verify("agent-lens").complete()
    assert run.w.statuses("agent-lens") <= IDLE


@pytest.mark.parametrize("output", [True, False])
def test_lens_in_a_base_with_another_name(make_world, output):
    run = LensRun(make_world(OTHER_BASE, processes=True))
    run.lens("dry-beds")
    run.w.begin("agent-lens")
    run.result("dry-beds", "ok", output=output)
    verdict = close_lenses(run)
    verdict.complete() if output else verdict.incomplete("dry-beds")


# --------------------------------------------------------------------------
# content
# --------------------------------------------------------------------------

@pytest.fixture
def content(make_world):
    return ContentRun(make_world())


def close_content(run: ContentRun):
    run.w.owe_rest("content")
    return run.w.verify("content")


def test_content_a_candidate_with_a_new_draft(content):
    hub = content.theme("watering")
    content.synthesis(hub)
    content.w.begin("content")
    content.draft(hub)
    close_content(content).complete()


def test_content_a_candidate_with_no_outcome(content):
    first, second = content.theme("watering"), content.theme("compost")
    content.synthesis(first, second)
    content.w.begin("content")
    content.draft(first)
    verdict = close_content(content).incomplete("compost")
    assert "watering" not in "".join(verdict.missing.values())


@pytest.mark.parametrize("acted", [True, False])
def test_content_a_draft_whose_theme_grew(content, acted):
    hub = content.theme("watering")
    content.draft(hub, when=days_ago(9))
    content.grow("watering", 7)
    content.synthesis(hub)
    content.w.begin("content")
    if acted:
        content.draft(hub)
        close_content(content).complete()
    else:
        close_content(content).incomplete("watering")


def test_content_a_draft_with_nothing_new_is_left_as_it_is(content):
    hub = content.theme("watering")
    content.draft(hub, when=days_ago(9))
    content.synthesis(hub)
    content.w.begin("content")
    close_content(content).complete()


def test_content_a_published_draft_is_archived(content):
    hub = content.theme("watering")
    entry = content.draft(hub, when=days_ago(9))
    content.synthesis(hub)
    content.w.begin("content")
    archived = entry["draft_path"].replace("drafts/", "drafts/archived/")
    write(content.w.base / archived, read(content.w.base / entry["draft_path"])
          + "\n## Archive Note\n\n- published\n")
    (content.w.base / entry["draft_path"]).unlink()
    content.put({**entry, "draft_status": "archived-published", "draft_path": archived,
                 "last_surfaced": day(now()), "published_post_ids": ["post-1"]})
    close_content(content).complete()


@pytest.mark.parametrize("grew", [True, False])
@pytest.mark.parametrize("flagged", [True, False])
def test_content_a_draft_the_owner_edited_is_kept(content, flagged, grew):
    hub = content.theme("watering")
    entry = content.draft(hub, when=days_ago(9))
    path = content.w.base / entry["draft_path"]
    write(path, read(path) + "\nMy own ending.\n")
    if grew:
        content.grow("watering", 7)
    content.synthesis(hub)
    content.w.begin("content")
    if flagged:
        content.put({**entry, "draft_status": "owner-editing", "owner_touched": True,
                     "new_insight_available": grew})
        close_content(content).complete()
        assert "My own ending." in read(path)
    else:
        close_content(content).incomplete("watering")


STABLE, NEW, GREW = "stable-detection", "new", "strengthened"


def _missing_themes(content, verdict) -> int:
    if "themes" not in verdict.missing:
        verdict.complete()
        return 0
    items = content.w.ledger("content")["results"]["themes"]["items"]
    return sum(item["status"] == "failed" for item in items.values())


@pytest.mark.parametrize("verdicts, drafts, missing", [
    pytest.param([STABLE, NEW], 1, 0, id="stable-first"),
    pytest.param([NEW, STABLE], 1, 0, id="stable-last"),
    pytest.param([STABLE, GREW], 1, 0, id="stable-before-a-stronger-one"),
    pytest.param([STABLE, NEW], 0, 1, id="stable-first-and-no-draft"),
    pytest.param([NEW, STABLE], 0, 1, id="stable-last-and-no-draft"),
    pytest.param([STABLE, STABLE], 0, 0, id="both-stable"),
    pytest.param([NEW, NEW], 1, 1, id="both-need-one"),
    pytest.param([NEW, NEW], 2, 0, id="both-got-one"),
    pytest.param([NEW, STABLE, NEW], 1, 1, id="two-of-three-need-one"),
    pytest.param([STABLE, NEW, NEW], 2, 0, id="two-of-three-got-one"),
])
def test_content_two_candidates_on_one_theme(content, verdicts, drafts, missing):
    """A draft answers a candidate that needs one; a stable candidate needs none."""
    hub = content.theme("watering")
    content.synthesis(*[(hub, verdict) for verdict in verdicts])
    content.w.begin("content")
    for number in range(drafts):
        content.draft(hub, angle=f"-angle-{number}")
    verdict = close_content(content)
    assert _missing_themes(content, verdict) == missing, verdict
    if missing:
        verdict.incomplete("watering", step="themes")


@pytest.mark.parametrize("wide_first", [True, False])
def test_content_a_draft_goes_where_nothing_else_fits(content, wide_first):
    """One candidate may be answered by either draft, the other by only one of them."""
    watering, pruning, lamps = (content.theme(slug) for slug in ("watering", "pruning", "lamps"))
    wide, narrow = f"{watering}, {pruning}", watering
    content.synthesis(*[(one, NEW) for one in ((wide, narrow) if wide_first else (narrow, wide))])
    content.w.begin("content")
    for hub, angle in ((watering, "-by-hand"), (pruning, "-in-spring")):
        entry = content.draft(hub, angle=angle)
        content.put({**entry, "theme_ids": [hub, lamps]})
    close_content(content).complete()


@pytest.mark.parametrize("ago", [None, 20])
def test_content_no_synthesis_this_week(content, ago):
    hub = content.theme("watering")
    if ago:
        content.synthesis(hub, when=days_ago(ago))
    content.w.begin("content")
    close_content(content).complete()
    assert content.w.statuses("content") <= IDLE


@pytest.mark.parametrize("drafted", [True, False])
def test_content_in_a_base_with_another_name(make_world, drafted):
    run = ContentRun(make_world(OTHER_BASE, processes=True))
    hub = run.theme("полив")
    run.synthesis(hub)
    run.w.begin("content")
    if drafted:
        run.draft(hub)
    verdict = close_content(run)
    verdict.complete() if drafted else verdict.incomplete("полив")


def _lock_taken(world, skill: str, name: str, seconds_ago: int):
    """This run took its lock then and opens its ledger now, one second boundary or more on."""
    moment = now() - dt.timedelta(seconds=seconds_ago)
    write(world.base / "_sources" / name,
          f"{iso(moment)} — /minder:mem:{skill}\ntoken: tok\nsession: \nhost: here\nskill: {skill}\n")
    done = world.steps("begin", skill, "--token", "tok")
    assert done.returncode == 0, done.stderr
    return moment


@pytest.mark.parametrize("late,counts", [(0, True), (-60, False)])
def test_process_a_batch_named_by_the_second_of_the_lock_is_this_runs(process, late, counts):
    """The skill fixes its batch id when it takes the lock, before the ledger opens. A
    batch older than the lock is still another run's."""
    taken = _lock_taken(process.w, "process", ".processing.lock", 5)
    process.run_id = process.w.ledger("process")["run_id"]
    process.batch, process.stamp = batch_id(taken + dt.timedelta(seconds=late)), iso(taken)
    process.transcript(FIRST)
    verdict = close_process(process)
    assert bool(verdict.missing) is not counts, verdict


@pytest.mark.parametrize("late,counts", [(0, True), (-60, False)])
def test_lint_a_manifest_named_by_the_second_of_the_lock_is_this_runs(make_world, late, counts):
    run = LintRun(make_world())
    taken = _lock_taken(run.w, "lint", ".lint.lock", 5)
    run.manifest(taken + dt.timedelta(seconds=late))
    run.w.owe_rest("lint")
    verdict, = run.w.verify_after_gate("lint")
    assert bool(verdict.missing) is not counts, verdict


# --------------------------------------------------------------------------
# lint: the steps without a letter
# --------------------------------------------------------------------------

@pytest.fixture
def lint(make_world):
    run = LintRun(make_world())
    run.lens_output()
    return run


def test_lint_a_whole_night_leaves_no_unlettered_step_missing(lint):
    assert lint.night() == set()


@pytest.mark.parametrize("skip", [
    "regeneration", "day-1", "day-2", "month", "auto-resolve", "log"])
def test_lint_a_night_that_skipped_one_step(lint, skip):
    if skip == "day-1" and dt_local_differs():
        pytest.skip("the local calendar and UTC disagree about yesterday right now")
    assert lint.night(skip)


def dt_local_differs() -> bool:
    return now().astimezone().date() != now().date()


@pytest.fixture
def stale_threads(lint):
    """A run in which one check asked about two threads."""
    run = MaintainRun(lint.w)
    run.threads(*[thread(name, age_days=300, today=day(now())) for name in ("supplier-reply", "ответ-соседа")])
    lint.w.begin("lint")
    lint.asked = {name: next(q for q in lint.questions("B.1") if name in q["id"])
                  for name in ("supplier-reply", "ответ-соседа")}
    return lint


def published(lint) -> bool:
    """Whether the gate takes the queue for brought up to date."""
    lint.w.phase_of("lint", "publish")
    lint.w.owe_rest("lint")
    verdict = lint.w.verify("lint")
    done = lint.w.status("lint", "publish") in ("done", "nothing")
    assert done is ("publish" not in verdict.missing), verdict
    return done


def test_lint_answers_nobody_published(stale_threads):
    for question in stale_threads.asked.values():
        stale_threads.judge(question, "stale")
    assert not published(stale_threads)


def test_lint_published_after_the_last_answer(stale_threads):
    for question in stale_threads.asked.values():
        stale_threads.judge(question, "stale")
    stale_threads.scans("publish")
    assert published(stale_threads)
    assert all(name in stale_threads.queue() for name in stale_threads.asked)


def test_lint_what_was_found_is_lost_before_the_publication(stale_threads):
    for question in stale_threads.asked.values():
        stale_threads.judge(question, "stale")
    found = list((stale_threads.w.repo / ".scheduler-state").rglob("scans.json"))
    assert found
    for path in found:
        path.unlink()
    assert not published(stale_threads)

def test_lint_one_more_answer_after_the_publication(stale_threads):
    first, second = stale_threads.asked.values()
    stale_threads.judge(first, "stale")
    stale_threads.scans("publish")
    stale_threads.judge(second, "stale")
    assert not published(stale_threads)
    stale_threads.scans("publish")
    assert published(stale_threads)


def test_lint_nothing_for_the_queue_leaves_it_as_it_is(stale_threads):
    before = stale_threads.queue()
    for question in stale_threads.asked.values():
        stale_threads.judge(question, "active")
    stale_threads.scans("publish")
    assert published(stale_threads)
    assert stale_threads.queue() == before


def test_lint_a_dry_run_owes_no_publication(lint):
    lint.w.phase_of("lint", "publish")
    MaintainRun(lint.w).threads(thread("supplier-reply", age_days=300, today=day(now())))
    before = lint.queue()
    lint.w.begin("lint", "dry-run")
    lint.judge(lint.questions("B.1")[0], "stale")
    lint.scans("publish")
    lint.w.owe_rest("lint")
    assert "publish" not in lint.w.verify("lint").missing
    assert lint.w.status("lint", "publish") in IDLE
    assert lint.queue() == before


def test_lint_the_resolver_with_nothing_to_look_at(make_world):
    """Its early exit: no lens output since the last tick, no waiting proposal."""
    assert LintRun(make_world()).night("auto-resolve") == set()


def test_lint_old_lens_outputs_of_a_fresh_clone_are_not_new(make_world):
    """Every file of a clone has today's time; what the resolver saw stays seen."""
    run = LintRun(make_world())
    old = days_ago(40)
    write(run.w.base / "_system/agent-lens/quiet-corners" / f"{day(old)}.md",
          f"---\nid: quiet-corners\nstatus: ok\n---\n\nText of {day(old)}.\n")
    assert run.night("auto-resolve") == set()


def test_lint_a_waiting_proposal_cancels_the_early_exit(make_world):
    run = LintRun(make_world())
    run.w.append("_system/state/CLARIFICATIONS.md", (
        "\n### 2026-01-02 — lens-action-proposal: a link between two notes\n\n"
        "**Type:** lens-action-proposal\n**Subject:** 20260102-insight-pumps\n"
        "**Smart_resolve reasoning:** no precedent yet\n\n---\n"))
    assert run.night("auto-resolve")


def test_lint_the_first_gate_does_not_ask_for_the_manifest(lint):
    """It comes before the manifest is written."""
    assert lint.night("manifest") == set()


@pytest.mark.parametrize("written", [True, False])
def test_lint_the_manifest_has_its_own_phase(lint, written):
    lint.w.begin("lint")
    if written:
        lint.manifest(now())
    verdict = lint.w.verify("lint", phase="manifest")
    verdict.complete() if written else verdict.incomplete()


@pytest.mark.parametrize("skip", ["", "day-2"])
def test_lint_in_a_base_with_another_name(make_world, skip):
    run = LintRun(make_world(OTHER_BASE, processes=True))
    run.lens_output()
    assert bool(run.night(skip)) == bool(skip)
