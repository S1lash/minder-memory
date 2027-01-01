"""Tests for `lint_scans.py` — the mechanical checks of the nightly lint.

The checks used to be sentences a model read; a sentence can be skipped without
a trace. Each group below plants a defect the program must report, or a shape
that only looks like one and must be left alone. Read-only assertions share two
bases (`build_clean`, `build_defects`); everything that writes builds its own.
"""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

import people_lib  # type: ignore
import lint_scans_base
import lint_scans_rules  # type: ignore
from _common import read_frontmatter  # type: ignore

from tests._people_core_fixture import legacy_creates  # type: ignore
from tests.lint_scans_fixtures import (
    ARCHIVE, CANDIDATES, DEDUP, HELPER_SCANS, INJECTION, LEDGER_REL, LINT_LOG, PLANTED, PROSE_SCANS, QUEUE,
    RECORDER, REPAIRED, REPO_ROOT, STATUSES, TELEMETRY, THREADS, LintBase, Report, answer, batch_id,
    build_clean, build_defects, candidate, changed, clean_env, day, engine_copy, git, item_text,
    manifest, note_text, open_items, put, put_manifest, queue_items, queue_text, remaining_in, resolved_text, stamp,
    thread_text, tree,
)
from tests.test_people_queue_plan import base_with, cluster_occurrence  # type: ignore
from tests.test_people_render_queue import render as render_queue  # type: ignore
from tests.test_people_scan_plan import judge as judge_people  # type: ignore
from tests.test_people_scan_plan import legacy_proposal, person_ready, scan as scan_plan  # type: ignore

REPAIRING = ("A.1", "A.2", "A.3", "A.4", "D.2")
UNRESOLVABLE = "link-broken-unresolvable"
CLARIFICATIONS_DOC = REPO_ROOT / "zettelkasten/_system/docs/clarifications.md"


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    base = build_clean(tmp_path_factory.mktemp("clean"))
    return base, base.run("--mode", "weekly")


@pytest.fixture(scope="module")
def defects(tmp_path_factory):
    base = build_defects(tmp_path_factory.mktemp("defects"))
    before = tree(base.repo)
    report = base.run("--mode", "weekly")  # whatever weekday the suite runs on
    return base, report, before, tree(base.repo)


@pytest.fixture
def base(tmp_path):
    return LintBase(tmp_path).skeleton()


# --- what the run says -------------------------------------------------------

def test_every_lettered_check_has_a_result(clean):
    _, report = clean
    have = set(report.results)
    assert [s for s in PROSE_SCANS + HELPER_SCANS if s not in have] == []
    assert not have & {"H", "H.2"}  # H.2 describes how H.1 fails, it is not a check
    assert {r["status"] for r in report.results.values()} <= STATUSES
    # A sound base with every helper present: only what waits for the model is
    # unfinished — the focus question, and the month's summary that `weekly` forces.
    failed = {s: r for s, r in report.results.items() if r["status"] == "failed"}
    assert set(failed) <= {"E.1", "F.4"}, failed


@pytest.mark.parametrize("scan,cls,needle", PLANTED,
                         ids=[f"{s}-{c or 'repairable'}-{i}" for i, (s, c, _) in enumerate(PLANTED)])
def test_a_planted_defect_is_found(defects, scan, cls, needle):
    base, report, _, _ = defects
    needle = base.stale_batch if needle == "BATCH" else needle
    hits = report.found(scan, needle, cls)
    assert hits, f"{scan} reported: {report.found(scan)}"
    for hit in hits:
        assert hit["key"] and hit["class"] and hit["floor"] in ("strong", "weak"), hit


@pytest.mark.parametrize("scan", [s for s in PROSE_SCANS if s not in ("E.1", "F.4")] + ["F.8"])
def test_a_legitimate_neighbour_is_left_alone(clean, scan):
    _, report = clean
    assert report.raised(scan) == []
    # F.2 has nothing due while the constitution stands still: that may be a gate.
    allowed = ("done", "nothing") + (("not-applicable",) if scan == "F.2" else ())
    assert report.status(scan) in allowed, report.results.get(scan)


@pytest.mark.parametrize("scan,needles", [
    ("B.1", ("thread-20261101-warn",)),
    ("B.1", ("thread-20261001-escalate",)),
    ("B.2", ("thread-20261220-no-hub", "hub-porch")),
    ("D.1", ("20260914-insight-twin-a", "20260914-insight-twin-b")),
    ("D.4", ("hub-left-behind",)),
    ("E.1", ()),
    ("F.5", ()),
])
def test_what_needs_judgement_is_a_question(defects, scan, needles):
    _, report, _, _ = defects
    questions = report.asked(scan, *needles)
    assert questions, report.asked(scan)
    assert all(q["ask"] for q in questions)
    # An unjudged check must not pass for a finished one: it says how much is open.
    assert report.status(scan) == "failed"
    assert re.search(rf"(?<!\d){len(report.asked(scan))}(?!\d)", report.results[scan]["detail"])


def test_question_ids_are_unique(defects):
    _, report, _, _ = defects
    ids = [q["id"] for q in report.questions]
    assert ids and len(ids) == len(set(ids))


def test_only_strong_findings_carry_a_repair(defects):
    """Detection and repair are separate; an unclear case never offers a repair."""
    _, report, _, _ = defects
    offered = [f for f in report.findings if f["scan"] in REPAIRING and f.get("repair")]
    assert offered
    assert [f for f in offered if f["floor"] != "strong"] == []
    for scan, needle in (("A.1", "Quiet-Harbour"), ("A.2", "missing-keys"), ("A.3", "hub-double-bullet"),
                         ("A.4", "double-thread"), ("D.2", "no-trail")):
        assert any(f.get("repair") for f in report.found(scan, needle)), scan


def test_no_note_body_reaches_the_output(defects):
    base, report, _, _ = defects
    assert report.findings and report.questions
    assert INJECTION not in report.text
    assert "longer cord" not in report.text  # an ordinary sentence of a body
    plain = base.cli("run", "--only", "A.1")
    assert "no-such-lantern" in plain.stdout
    assert INJECTION not in plain.stdout


def test_only_one_check_runs_when_one_is_asked_for(defects):
    base, _, _, _ = defects
    report = base.only("A.5")
    assert report.found("A.5", "nobody-points-here")
    assert {f["scan"] for f in report.findings} == {"A.5"}


def test_show_lists_the_class_it_is_asked_for(base):
    broken_links(base, 1)
    base.record("20260910-meeting-nobody-points-here")
    base.ledger()
    base.only("A.1,A.5")
    res = base.cli("show", UNRESOLVABLE)
    assert res.returncode == 0, res.stderr
    assert "gone-lamp-00" in res.stdout and "nobody-points-here" not in res.stdout
    assert INJECTION not in res.stdout


# --- nothing is written unless asked -----------------------------------------

def test_a_run_without_fix_writes_nothing(defects):
    _, _, before, after = defects
    assert changed(before, after) == set()


def test_a_dry_run_writes_nothing_even_with_fix(tmp_path):
    base = build_defects(tmp_path)
    before = tree(base.repo)
    report = base.run("--fix", "--mode", "dry-run")
    assert report.found("A.1", "Quiet-Harbour")
    assert changed(before, tree(base.repo)) == set()


@pytest.fixture(scope="module")
def fixed(tmp_path_factory):
    base = build_defects(tmp_path_factory.mktemp("fixed"))
    before = tree(base.root)
    first = base.run("--fix")
    middle = tree(base.root)
    second = base.run("--fix")
    return base, before, first, middle, second


def test_fix_touches_only_what_may_be_repaired(fixed):
    """Every unrepairable class of the base stays byte for byte as it was."""
    _, before, _, after, _ = fixed
    assert changed(before, after) == REPAIRED


def test_every_repair_is_listed(fixed):
    _, _, first, _, _ = fixed
    own = [r for r in first.repairs if r.get("id")]
    assert len({r["id"] for r in own}) == len(own) >= len(REPAIRED)
    listed = json.dumps(own, ensure_ascii=False)
    for rel in REPAIRED:
        assert Path(rel).stem in listed, rel


def test_a_second_fix_finds_nothing_left_to_repair(fixed):
    base, _, _, after, second = fixed
    assert changed(after, tree(base.root)) == set()
    assert [f for f in second.findings if f["scan"] in REPAIRING and f.get("repair")] == []
    assert second.found("A.1", "no-such-lantern")  # what is not repairable is still reported


# --- A: each repair, on its own ----------------------------------------------

def test_a1_repairs_the_one_case_variant_and_keeps_label_and_anchor(base):
    base.note("quiet-harbour")
    rel = base.note("linker", body=("[[Quiet-Harbour]] [[Quiet-Harbour|подпись]] [[Quiet-Harbour#Раздел]]\n\n"
                                    "```\n[[Quiet-Harbour]]\n```\n"))
    was = base.read(rel)
    base.only("A.1", "--fix")
    assert base.read(rel) == was.replace(
        "[[Quiet-Harbour]] [[Quiet-Harbour|подпись]] [[Quiet-Harbour#Раздел]]",
        "[[quiet-harbour]] [[quiet-harbour|подпись]] [[quiet-harbour#Раздел]]")


@pytest.mark.parametrize("wrong,right", [
    ("[[2_areas/personal/Quiet-Harbour]]", "[[2_areas/personal/quiet-harbour]]"),
    ("[[Quiet-Harbour.md]]", "[[quiet-harbour.md]]"),
    ("[[2_areas/personal/Quiet-Harbour.md#Раздел|подпись]]", "[[2_areas/personal/quiet-harbour.md#Раздел|подпись]]"),
    ("[[Quiet-Harbour#Quiet-Harbour|Quiet-Harbour]]", "[[quiet-harbour#Quiet-Harbour|Quiet-Harbour]]"),
    ("![[Quiet-Harbour#^block-1]]", "![[quiet-harbour#^block-1]]"),
    ("[[2_areas/Lantern-shop/Lantern|Lantern]]", "[[2_areas/Lantern-shop/lantern|Lantern]]"),
    ("[[2_areas/personal/Тихая  Гавань.md]]", "[[2_areas/personal/тихая гавань.md]]"),
], ids=["folder", "extension", "everything", "same-word-in-anchor-and-label", "embedded", "name-inside-the-folders-name",
        "spaces"])
def test_a1_a_repair_changes_the_spelling_of_the_name_only(base, wrong, right):
    base.note("quiet-harbour")
    base.note("тихая гавань")
    base.note("lantern", "2_areas/Lantern-shop")
    rel = base.note("linker", body=f"See {wrong} first.\n")
    was = base.read(rel)
    base.only("A.1", "--fix")
    assert base.read(rel) == was.replace(wrong, right)
    base.only("A.1", "--fix")
    assert base.read(rel) == was.replace(wrong, right)
    assert base.only("A.1").found("A.1") == []


@pytest.mark.parametrize("second", ["quiet-Harbour", "quiet-harbour"], ids=["two-spellings", "one-spelling-twice"])
def test_a1_a_link_that_two_files_fit_is_left_alone(base, second):
    base.note("quiet-harbour")
    rel = base.note("linker", body="[[QUIET-HARBOUR]] [[QUIET-HARBOUR.md|подпись]]\n")
    was = base.read(rel)
    base.note(second, "3_resources/ideas")
    report = base.only("A.1", "--fix")
    assert base.read(rel) == was
    assert len(report.found("A.1", "QUIET-HARBOUR", "link-broken-2plus-candidates")) == 1
    (base.root / f"3_resources/ideas/{second}.md").unlink()
    base.only("A.1", "--fix")
    assert base.read(rel) == was.replace("QUIET-HARBOUR", "quiet-harbour")


@pytest.mark.parametrize("rel", [
    "_records/observations/20260901-observation-x.md", "2_areas/personal/20260901-insight-x.md",
    "5_meta/mocs/hub-x.md", "3_resources/people/vera-sample.md"])
def test_a1_reads_every_layer(base, rel):
    base.put(rel, note_text(Path(rel).stem, body="[[no-such-lantern]]\n"))
    assert base.only("A.1").found("A.1", "no-such-lantern", UNRESOLVABLE)


@pytest.mark.parametrize("name", ["QUIET-HARBOUR", "quiet-harbour"], ids=["other-case", "exact-name"])
def test_a1_a_link_to_the_wrong_folder_is_broken_and_not_repaired(base, name):
    base.note("quiet-harbour")
    rel = base.note("linker", body=f"[[3_resources/ideas/{name}.md]] [[personal/quiet-harbour]] [[../personal/quiet-harbour]]\n")
    was = base.read(rel)
    report = base.only("A.1", "--fix")
    assert base.read(rel) == was
    assert [f["class"] for f in report.found("A.1")] == [UNRESOLVABLE]
    assert "3_resources/ideas" in json.dumps(report.found("A.1")[0])

def test_a1_a_way_up_starts_at_the_note_that_has_the_link(base):
    base.note("lamp", "3_resources/ideas")
    base.note("lantern", "2_areas/ideas")
    rel = base.note("linker", body="[[../ideas/LAMP]] [[../ideas/LANTERN]] [[../ideas/lantern]] [[./linker]]\n")
    was = base.read(rel)
    report = base.only("A.1", "--fix")
    assert base.read(rel) == was.replace("LANTERN", "lantern")
    assert [(f["class"], f["subject"]) for f in report.found("A.1")] == [(UNRESOLVABLE, "LAMP")]

def test_a1_a_link_in_a_table_ends_before_the_escaped_bar(base):
    base.note("quiet-harbour")
    rel = base.note("linker", body=("| Where | What |\n|---|---|\n| [[quiet-harbour\\|Гавань]] | fine |\n"
                                    "| [[Quiet-Harbour\\|Гавань]] | case |\n| [[no-such-lantern\\|Лампа]] | gone |\n"))
    was = base.read(rel)
    assert "[[quiet-harbour\\|Гавань]]" in was
    report = base.only("A.1")
    broken = report.found("A.1", cls=UNRESOLVABLE)
    assert len(broken) == 1 and "no-such-lantern" in json.dumps(broken[0])
    assert "\\" not in broken[0]["subject"]
    base.only("A.1", "--fix")
    assert base.read(rel) == was.replace("[[Quiet-Harbour", "[[quiet-harbour")


def test_a1_a_thread_and_a_project_are_targets_too(base):
    base.threads(thread_text("thread-20260901-open", since=2),
                 resolved=thread_text("thread-20260801-closed", since=90))
    projects = "1_projects/PROJECTS.md"
    rule = "| ID | Name | Status |\n|---|---|---|\n"
    base.put(projects, base.read(projects).replace(rule, rule + "| lantern-catalogue | Lanterns | active |\n", 1))
    base.note("linker", body=("[[thread-20260901-open]] [[thread-20260801-closed]] [[lantern-catalogue]]\n"
                              "[[thread-20260701-never-was]] [[lantern-museum]]\n"))
    found = json.dumps(base.only("A.1").found("A.1", cls=UNRESOLVABLE))
    assert "thread-20260701-never-was" in found and "lantern-museum" in found
    assert [t for t in ("thread-20260901-open", "thread-20260801-closed", "lantern-catalogue")
            if t in found] == []


def test_a1_a_placeholder_in_a_manual_is_not_a_link(base):
    for rel in ("_system/docs/CONVENTIONS.md", "5_meta/CONCEPT.md", "1_projects/README.md",
                "5_meta/mocs/README.md", "_records/meetings/README.md"):
        base.put(rel, "# How to\n\nWrite [[example-placeholder]] in the text.\n")
    base.note("linker", body="[[no-such-lantern]]\n")
    report = base.only("A.1")
    assert report.found("A.1", "no-such-lantern", UNRESOLVABLE)
    assert report.found("A.1", "example-placeholder") == []


RETIRED = "link-to-retired-engine-doc"


def _retire(base, *, homes=True):
    """A clone whose engine gave up one document, with or without the record of where it went."""
    (base.repo / ".engine-manifest.yml").write_text(
        "engine:\n  - scripts/\nretired:\n  - zettelkasten/_system/docs/OLD_GUIDE.md\n", encoding="utf-8")
    if homes:
        (base.repo / "dev").mkdir(exist_ok=True)
        (base.repo / "dev/map.md").write_text(
            "# Map\n\n## Retired engine documents\n\n| retired path | home(s) |\n|---|---|\n"
            "| zettelkasten/_system/docs/OLD_GUIDE.md | `dev/new-home.md` |\n", encoding="utf-8")


def test_a1_links_to_a_retired_engine_document_are_one_finding_with_its_new_home(base):
    _retire(base)
    base.note("one", body="[[OLD_GUIDE]] and [[no-such-lantern]]\n")
    base.note("two", body="[[_system/docs/OLD_GUIDE|guide]] [the guide](../../_system/docs/OLD_GUIDE.md)\n")
    report = base.only("A.1")
    found = report.found("A.1", cls=RETIRED)
    assert len(found) == 1 and "OLD_GUIDE" in found[0]["subject"]
    said = json.dumps(found[0])
    assert "dev/new-home.md" in said and "one.md" in said and "two.md" in said
    assert [f["subject"] for f in report.found("A.1", cls=UNRESOLVABLE)] == ["no-such-lantern"]


def test_a1_without_the_record_of_the_new_homes_says_so_and_reports_the_link_as_any_other(base):
    _retire(base, homes=False)
    base.note("one", body="[[OLD_GUIDE]]\n")
    report = base.only("A.1")
    assert report.found("A.1", cls=RETIRED) == []
    assert [f["subject"] for f in report.found("A.1", cls=UNRESOLVABLE)] == ["OLD_GUIDE"]
    result = report.results["A.1"]
    assert result["status"] == "degraded" and "dev/map.md" in result["detail"]


def test_a1_without_the_record_a_base_with_no_lost_link_is_looked_at_in_full(base):
    _retire(base, homes=False)
    base.note("two")
    base.note("one", body="[[two]]\n")
    assert base.only("A.1").results["A.1"]["status"] in ("done", "nothing")


def test_a1_a_note_of_the_owners_with_the_retired_name_is_an_ordinary_target(base):
    _retire(base)
    base.note("OLD_GUIDE")
    base.note("one", body="[[OLD_GUIDE]]\n")
    assert base.only("A.1").found("A.1") == []


@pytest.mark.parametrize("scan", ["A.5", "D.3"])
def test_a_draft_is_nobodys_orphan(base, scan):
    base.note("draft-about-lamps", "6_posts/drafts")
    base.note("note-about-lamps")
    report = base.only(scan)
    assert report.found(scan, "note-about-lamps")
    assert report.found(scan, "draft-about-lamps") == []


@pytest.mark.parametrize("folder,expected", [
    ("_records/meetings", "record"), ("2_areas/personal", "knowledge"), ("5_meta/mocs", "hub")])
def test_a2_infers_the_layer_from_the_folder(base, folder, expected):
    name = "hub-x" if expected == "hub" else "20260901-x"
    rel = f"{folder}/{name}.md"
    base.put(rel, note_text(name, layer=None))
    base.put(rel, base.read(rel).replace("layer: knowledge\n", ""))
    base.only("A.2", "--fix")
    assert read_frontmatter(base.root / rel)[0].get("layer") == expected


def test_a2_fills_missing_keys_and_changes_nothing_else(base):
    rel = base.note("n", modified=None, tags=None, ago=9)
    fm, body = read_frontmatter(base.root / rel)
    base.only("A.2", "--fix")
    after, body_after = read_frontmatter(base.root / rel)
    assert str(after["modified"]) == day(9) and after["tags"] == []
    assert body_after == body
    assert {k: v for k, v in after.items() if k not in ("modified", "tags")} == fm


def test_a2_wraps_a_single_tag_in_a_list(base):
    rel = base.note("n", tags="topic/lamp")
    base.only("A.2", "--fix")
    assert read_frontmatter(base.root / rel)[0]["tags"] == ["topic/lamp"]


def test_a2_keeps_the_body_of_a_crlf_note(base):
    rel = "2_areas/personal/заметка-crlf.md"
    text = note_text("заметка-crlf", modified=None, body="Первая строка.\nВторая строка.\n")
    base.put(rel, text.replace("\n", "\r\n"))
    base.only("A.2", "--fix")
    fm, body = read_frontmatter(base.root / rel)
    assert str(fm["modified"]) == day(3)
    assert body.replace("\r\n", "\n") == text.split("\n---\n", 1)[1]


def test_a2_moves_a_misplaced_fence_and_refuses_an_unclear_one(tmp_path):
    base = build_defects(tmp_path)
    unclear = base.read("2_areas/personal/ambiguous-fence.md")
    report = base.only("A.2", "--fix")
    fm, body = read_frontmatter(base.root / "2_areas/personal/misplaced-fence.md")
    assert fm["id"] == "misplaced-fence" and "## Evidence Trail" in body and INJECTION in body
    assert base.read("2_areas/personal/ambiguous-fence.md") == unclear
    assert report.found("A.2", "ambiguous-fence", "frontmatter-fence-misplaced")


@pytest.mark.parametrize("ends", ["crlf", "crlf-then-lf", "lf-then-crlf"])
def test_a_file_with_mixed_line_ends_is_not_written_back(base, ends):
    """A repair must not change lines nobody asked to change."""
    base.note("quiet-harbour")
    lines = note_text("linker", body="[[Quiet-Harbour]]\nВторая строка.\n").split("\n")
    half = len(lines) // 2
    crlf = {"crlf": lambda n: True, "crlf-then-lf": lambda n: n < half, "lf-then-crlf": lambda n: n >= half}[ends]
    raw = "".join(line + ("\r\n" if crlf(n) else "\n") for n, line in enumerate(lines[:-1]))
    rel = "2_areas/personal/linker.md"
    base.put(rel, raw)
    report = base.only("A.1", "--fix")
    if ends == "crlf":
        assert base.read(rel) == raw.replace("[[Quiet-Harbour]]", "[[quiet-harbour]]")
        return
    assert base.read(rel) == raw
    assert report.found("A.1", "linker")      # not repaired, and said so
    assert report.repairs == []


@pytest.mark.parametrize("level", ["##", "###"])
def test_a3_keeps_the_first_of_two_equal_questions(base, level):
    body = (f"{level} Открытые вопросы\n\n- [[a]] — when\n- [[b]] — when\n- [[a]] — when\n- [[a]] — why\n\n"
            "## Changelog\n\n- same\n- same\n")
    rel = base.hub("hub-lamps", body=body)
    was = base.read(rel)
    base.only("A.3", "--fix")
    assert base.read(rel) == was.replace("- [[b]] — when\n- [[a]] — when\n", "- [[b]] — when\n")


@pytest.mark.parametrize("was,now_", [
    ("- When?\n  - the porch\n- Who?\n- When?\n  - the porch\n- Why?\n",
     "- When?\n  - the porch\n- Who?\n- Why?\n"),
    ("- When?\n\n  Vera asked it twice.\n- Who?\n- When?\n\n  Vera asked it twice.\n- Why?\n",
     "- When?\n\n  Vera asked it twice.\n- Who?\n- Why?\n"),
    ("- When?\n  - the porch\n- When?\n  - the attic\n", None),
    ("- When?\n  - the porch\n- When?\n", None),
    ("- When?\n- When?\n  - the porch\n", None),
    ("- When?\n  - the porch\n- Who?\n  - the porch\n", None),
    ("- When?\n\n```\n- same\n- same\n```\n", None),
    ("- same\n\n~~~\n- same\n~~~\n", None),
], ids=["block", "block-with-a-paragraph", "another-body", "the-second-has-no-body", "the-first-has-no-body",
        "same-body-of-two-questions", "fence", "fence-repeats-a-bullet"])
def test_a3_a_question_goes_only_with_all_that_hangs_on_it(base, was, now_):
    head, tail = "## Открытые вопросы\n\n", "\n## Changelog\n\n- same\n"
    rel = base.hub("hub-lamps", body=head + was + tail)
    text = base.read(rel)
    base.only("A.3", "--fix")
    assert base.read(rel) == text.replace(head + was, head + (was if now_ is None else now_))


def test_a4_removes_only_the_repeated_thread(base):
    rel = base.note("n", threads=["thread-1", "thread-2", "thread-1"])
    fm, body = read_frontmatter(base.root / rel)
    base.only("A.4", "--fix")
    after, body_after = read_frontmatter(base.root / rel)
    assert after == {**fm, "threads": ["thread-1", "thread-2"]}
    assert body_after == body


# --- A.12, A.14: a step that did not happen ----------------------------------

def test_a12_is_one_finding_for_all_stale_batches(base):
    ids = [batch_id(h) for h in (30, 60, 90)]
    base.put("_system/state/BATCH_LOG.md", "# Batch Log\n\n| batch_id | timestamp | sources |\n|---|---|---|\n"
             + "".join(f"| {i} | {stamp(h)} | 1 |\n" for i, h in zip(ids, (30, 60, 90))))
    found = base.only("A.12").found("A.12", cls="batch-not-integrated")
    assert len(found) == 1
    assert all(i in json.dumps(found[0]) for i in ids)


def test_a14_one_live_batch_clears_the_selector(base):
    put_manifest(base, manifest(50, typed=0))
    put_manifest(base, manifest(70, typed=0))
    assert base.only("A.14").found("A.14")
    put_manifest(base, manifest(90, typed=2))
    assert base.only("A.14").found("A.14") == []


def test_a14_a_layer_with_no_notes_proves_nothing(base):
    for hours in (50, 70):
        put_manifest(base, manifest(hours, typed=0, notes=0))
    assert base.only("A.14").found("A.14") == []


# --- A.13: ticks nobody measured ---------------------------------------------

def ticks(tmp_path: Path, name: str = "notes-base") -> LintBase:
    """Six commits, exactly one of them a tick that should have been measured."""
    base = LintBase(tmp_path, name).skeleton()
    b = base

    def step(rel: str, message: str, hours: float, telemetry: bool = False) -> str:
        b.put(f"2_areas/{rel}.md", note_text(rel))
        if telemetry:
            b.put(TELEMETRY, b.read(TELEMETRY) + json.dumps(
                {"ts": stamp(hours), "tick": "process", "status": "measured", "layout_check": "ok"}) + "\n")
        return b.commit(message, when=stamp(hours))

    b.shas = {"before-recorder": step("n1", "scheduler/process: a [scheduled]", 20)}
    put(b.repo / RECORDER, "# recorder\n")
    b.commit("engine update", when=stamp(19))
    b.shas["measured"] = step("n2", "scheduler/process: b [scheduled]", 10, telemetry=True)
    b.shas["checkpoint"] = step("n3", "scheduler/process: checkpoint — c [scheduled]", 9)
    b.shas["by-hand"] = step("n4", "notes: a scheduled lunch", 8)
    b.shas["missed"] = step("n5", "scheduler/lint: d [scheduled]", 7)
    return b


@pytest.mark.parametrize("name", ["notes-base", "мои-заметки"])
def test_a13_names_the_unmeasured_tick_from_either_directory(tmp_path, name):
    base = ticks(tmp_path, name)
    inside = base.only("A.13", cwd=base.root, root=".")
    outside = base.only("A.13", cwd=base.repo, root=name)
    found = inside.found("A.13", cls="telemetry-missing")
    assert len(found) == 1
    text = json.dumps(found[0])
    assert base.shas["missed"][:7] in text
    assert [k for k, sha in base.shas.items() if sha[:7] in text] == ["missed"]
    assert outside.found("A.13") == inside.found("A.13")


def test_a13_a_tick_older_than_the_window_is_not_raised(tmp_path):
    base = LintBase(tmp_path).skeleton()
    put(base.repo / RECORDER, "# recorder\n")
    base.commit("engine", when=stamp(60))
    base.note("n")
    base.commit("scheduler/lint: old [scheduled]", when=stamp(40))
    report = base.only("A.13")
    assert report.found("A.13") == [] and report.status("A.13") in ("done", "nothing")


def test_a13_reads_what_the_tick_wrote_about_itself(base):
    rows = [{"ts": stamp(5), "tick": "roles", "status": "unmeasured", "note": "no transcript found",
             "layout_check": "ok"},
            {"ts": stamp(4), "tick": "process", "status": "measured", "layout_check": "drift",
             "agent_dispatches": 7, "subagent_files": 2}]
    base.put(TELEMETRY, "".join(json.dumps(r) + "\n" for r in rows))
    base.commit()
    report = base.only("A.13")
    assert report.found("A.13", "no transcript found", "telemetry-missing")
    assert len(report.found("A.13", cls="telemetry-layout-drift")) == 1


# --- A.15: work taken away ---------------------------------------------------

def reverted(tmp_path: Path) -> LintBase:
    """A tick that delivered the tree it started from over somebody else's work."""
    base = LintBase(tmp_path / "origin").skeleton()
    base.put("_system/roles/pm/state/today.md", "day one\n")
    first = base.commit("base", when=stamp(12))
    lost = [base.note(f"20260910-insight-lost-{n}") for n in range(4)]
    base.commit("scheduler/process: process batch: 4 record(s) [scheduled]", when=stamp(10))
    for rel in lost:
        (base.root / rel).unlink()
    base.put("_system/roles/pm/state/today.md", "day two\n")
    base.put("_system/roles/pm/log.jsonl", '{"outcome": "ok"}\n')
    base.bad = base.commit(f"scheduler/roles: run [scheduled]\n\nMinder-Tick-Base: {first}\n"
                           "Minder-Tick-Run: run-1", when=stamp(8))
    return base


def shallow(origin: LintBase, tmp_path: Path) -> LintBase:
    target = tmp_path / "clone" / "repo"
    git(tmp_path, "clone", "-q", "--depth", "1", origin.repo.resolve().as_uri(), str(target))
    copy = object.__new__(LintBase)
    copy.repo, copy.root, copy.program = target, target / origin.root.name, origin.program
    assert git(target, "rev-parse", "--is-shallow-repository") == "true"
    return copy


def test_a15_full_clone_reports_the_loss_and_asks_nobody(tmp_path):
    base = reverted(tmp_path)
    git(base.repo, "remote", "add", "origin", str(tmp_path / "there-is-no-origin"))
    report = base.only("A.15")
    found = report.found("A.15", cls="scheduler-tick-reverted-content")
    assert len(found) == 1 and base.bad[:7] in json.dumps(found[0])
    assert report.status("A.15") != "failed"


def test_a15_shallow_clone_is_deepened_and_then_read(tmp_path):
    origin = reverted(tmp_path)
    clone = shallow(origin, tmp_path)
    report = clone.only("A.15", "--fix")
    assert git(clone.repo, "rev-parse", "--is-shallow-repository") == "false"
    assert report.status("A.15") != "failed"
    assert report.found("A.15", origin.bad[:7], "scheduler-tick-reverted-content")


def test_a15_without_its_origin_is_failed_not_clean(tmp_path):
    origin = reverted(tmp_path)
    clone = shallow(origin, tmp_path)
    origin.repo.rename(tmp_path / "moved-away")
    report = clone.only("A.15", "--fix")
    assert report.status("A.15") == "failed"
    assert report.results["A.15"].get("detail")
    assert report.found("A.15") == []


def test_a15_without_fix_a_shallow_clone_is_failed_and_left_as_it_is(tmp_path):
    clone = shallow(reverted(tmp_path), tmp_path)
    report = clone.only("A.15")
    assert report.status("A.15") == "failed" and report.results["A.15"]["detail"]
    assert git(clone.repo, "rev-parse", "--is-shallow-repository") == "true"


def test_a15_a_dry_run_fetches_nothing(tmp_path):
    clone = shallow(reverted(tmp_path), tmp_path)
    report = clone.only("A.15", "--fix", "--mode", "dry-run")
    assert report.status("A.15") == "not-applicable"
    assert git(clone.repo, "rev-parse", "--is-shallow-repository") == "true"


def test_a15_a_tick_that_declares_no_base_is_named(tmp_path):
    base = LintBase(tmp_path).skeleton()
    first = base.commit("base", when=stamp(12))
    base.note("n1")
    base.commit(f"scheduler/lint: a [scheduled]\n\nMinder-Tick-Base: {first}\nMinder-Tick-Run: r1",
                when=stamp(10))
    assert base.only("A.15").found("A.15") == []
    base.note("n2")
    silent = base.commit("scheduler/lint: b [scheduled]", when=stamp(8))
    found = base.only("A.15").found("A.15", cls="scheduler-tick-identity-missing")
    assert len(found) == 1 and silent[:7] in json.dumps(found[0])


# --- B -----------------------------------------------------------------------

@pytest.mark.parametrize("heading", ["## Active", "## Active Threads"])
@pytest.mark.parametrize("status,warn", [("waiting-for-response", 14), ("needs-decision", 21),
                                         ("needs-research", 28), ("blocked", 42)])
def test_b1_each_status_has_its_own_patience(base, heading, status, warn):
    base.threads(thread_text("thread-past", since=warn + 2, status=status)
                 + thread_text("thread-within", since=warn - 2, status=status), heading=heading)
    report = base.only("B.1")
    assert report.asked("B.1", "thread-past")
    assert report.raised("B.1", "thread-within") == []


@pytest.mark.parametrize("layer", ["note", "record"])
def test_b1_a_note_that_names_the_thread_keeps_it_alive(base, layer):
    base.threads(thread_text("thread-alive", since=50) + thread_text("thread-quiet", since=50)
                 + thread_text("thread-silent", since=50))
    write = getattr(base, layer)
    write("20260901-long-ago", ago=40, threads=["thread-alive"])
    write("20260902-lately", ago=3, threads=["thread-alive", "thread-other"])
    write("20260903-too-old-to-count", ago=20, threads=["thread-quiet"])
    report = base.only("B.1")
    assert report.raised("B.1", "thread-alive") == []
    assert report.asked("B.1", "thread-quiet") and report.asked("B.1", "thread-silent")


def test_b2_only_a_thread_without_a_hub_is_asked_about(base):
    base.hub("hub-porch", people=["vera-sample", "oleg-sample"])
    people = "vera-sample, oleg-sample"
    base.threads(thread_text("thread-homeless", since=2, hub=None, people=people, title="Porch light")
                 + thread_text("thread-housed", since=2, hub="hub-porch", people=people))
    report = base.only("B.2")
    assert report.asked("B.2", "thread-homeless", "hub-porch")
    assert report.raised("B.2", "thread-housed") == []


# --- A.8: a retirement and the log of its gate -----------------------------------

GATE = {"ts": "2026-09-10T08:00:00Z", "command": "identity_audit.py --identity old-lamp",
        "exit_code": 0, "residue_count": 0}
UNPROVEN = "identity-gate-unproven"


@pytest.mark.parametrize("gate,logged,unproven", [
    (GATE, GATE, False),
    (GATE, None, True),
    (None, GATE, True),
    (GATE, {**GATE, "ts": "2026-09-01T08:00:00Z"}, True),
    (GATE, {**GATE, "exit_code": 2, "residue_count": 3}, True),
    (GATE, {**GATE, "identity": "another-lamp"}, True),
    ({**GATE, "exit_code": 2, "residue_count": 3}, {**GATE, "exit_code": 2, "residue_count": 3}, True),
], ids=["proven", "not-logged", "no-gate", "another-moment", "contradicted", "another-identity", "did-not-pass"])
@pytest.mark.parametrize("action", ["entity-retire", "entity-reclassify"])
def test_a8_a_retirement_is_proven_by_the_log_of_the_gate(base, action, gate, logged, unproven):
    if logged:
        base.put("_system/state/identity-gate.jsonl",
                 json.dumps({"identity": "old-lamp", "head": None, "clean": True, **logged}) + "\n")
    said = {"registry": "1_projects/PROJECTS.md", "entity_id": "old-lamp", "date": day(2),
            **({"gate": gate} if gate else {})}
    base.put(ARCHIVE, queue_text(resolved=resolved_text(
        "identity-residue", "old-lamp", action=action, payload=f"`{json.dumps(said)}`")))
    found = base.only("A.8").found("A.8", cls=UNPROVEN)
    assert [f["subject"] for f in found] == (["old-lamp"] if unproven else [])


def test_a8_only_a_change_of_identity_needs_a_gate(base):
    base.put(ARCHIVE, queue_text(resolved=resolved_text("identity-residue", "old-lamp", action="dismiss")))
    assert base.only("A.8").found("A.8", cls=UNPROVEN) == []


# --- D.1: duplicates, a floor and a portion a night ---------------------------

WORDS = ("amber birch cedar delta ember fjord grove hazel inlet jetty knoll larch maple north oasis "
         "plume quartz ridge slate thorn umber vale willow yarrow zephyr").split()


def lamp_body(n: int, count: int = 40) -> str:
    """`count` words, no two alike and none of them in the text of another `n`."""
    def abc(k: int) -> str:
        return chr(97 + k % 26) + (abc(k // 26) if k >= 26 else "")
    return " ".join(f"{WORDS[i % len(WORDS)]}{abc(i)}q{abc(n)}" for i in range(count)) + "\n"


def partly(n: int, shared: int, own: int, text: int = 900) -> str:
    """A text whose first `shared` words are those of every other text of `text`."""
    return lamp_body(text, shared).strip() + " " + lamp_body(n, own)


TITLES = ("Rain on the roof", "How bees fly", "Old ship ropes", "Tax letter", "Winter bread",
          "Chess with Oleg", "A blue door", "Sleep and noise")
LAMP = ["topic/lamp", "room/hall"]


def eight_notes(base: LintBase) -> list:
    """Eight notes that tell much of the same: 28 candidates. Two pairs are twins, and
    the three pairs among 0, 1 and 4 are the least alike of all."""
    ids = [f"2026090{n + 1}-insight-заметка-{n}" for n in range(8)]
    for n, nid in enumerate(ids):
        body, title = partly(n, 70, 40 if n in (0, 1, 4) else 20), TITLES[n]
        if n == 5:
            body = partly(2, 70, 20)       # the text of note 2 under another title
        if n == 7:
            title = TITLES[3]              # the title of note 3 over another text
        base.note(nid, body=body, title=f'"{title}"', tags=LAMP)
    return ids


def pair_of(question: dict, ids: list) -> frozenset:
    text = json.dumps(question, ensure_ascii=False)
    return frozenset(n for n, nid in enumerate(ids) if nid in text)


def next_run(base: LintBase, mode=()) -> None:
    """Another night. Moments are kept to the second, so the clock has to move on."""
    time.sleep(1.1)
    base.ledger(mode=mode)


def judge_all(base: LintBase, questions: list, *verdict: str) -> None:
    res = base.judge([answer(q, *verdict) for q in questions])
    assert res.returncode == 0, res.stderr


def test_d1_asks_the_likeliest_first_and_the_next_run_goes_on(base):
    ids = eight_notes(base)
    base.ledger()
    first = base.only("D.1")
    asked = first.asked("D.1")
    pairs = [pair_of(q, ids) for q in asked]
    assert len(asked) == 25 and first.remaining("D.1") == 3
    assert all(len(p) == 2 for p in pairs) and len(set(pairs)) == 25
    assert set(pairs[:2]) == {frozenset({2, 5}), frozenset({3, 7})}
    least = {frozenset({0, 1}), frozenset({0, 4}), frozenset({1, 4})}
    assert not least & set(pairs)

    # Nothing answered: the same pairs, under the same ids.
    assert [q["id"] for q in base.only("D.1").asked("D.1")] == [q["id"] for q in asked]
    assert base.ledger_status("D.1") == "failed"

    # A part answered: what is left of the portion, not a new portion.
    judge_all(base, asked[:10])
    again = base.only("D.1")
    assert [q["id"] for q in again.asked("D.1")] == [q["id"] for q in asked[10:]]
    assert again.remaining("D.1") == 3 and base.ledger_status("D.1") == "failed"

    # A full portion answered is a finished night; the rest is named, not hidden.
    judge_all(base, asked[10:])
    assert base.ledger_status("D.1") == "done"
    assert remaining_in(base.ledger_result("D.1")) == 3

    next_run(base)
    second = base.only("D.1")
    assert {pair_of(q, ids) for q in second.asked("D.1")} == least
    assert len(second.asked("D.1")) == 3 and second.remaining("D.1") == 0
    judge_all(base, second.asked("D.1"))
    assert base.ledger_status("D.1") == "done"

    next_run(base)
    third = base.only("D.1")
    assert third.asked("D.1") == [] and third.remaining("D.1") == 0
    assert third.status("D.1") == "nothing"


@pytest.mark.parametrize("how", [("--only", "D.1"), ()], ids=["alone", "whole"])
def test_d1_offers_no_second_portion_in_the_same_run(base, how):
    eight_notes(base)
    base.ledger()
    judge_all(base, base.only("D.1").asked("D.1"))
    for _ in range(2):
        report = base.run(*how)
        assert report.asked("D.1") == []
        assert report.status("D.1") == base.ledger_status("D.1") == "done"
        assert report.remaining("D.1") == remaining_in(base.ledger_result("D.1")) == 3


def is_a_candidate(base: LintBase) -> bool:
    """Whether the one pair of the base is offered. When it is not, it is no backlog either."""
    report = base.only("D.1")
    asked = report.asked("D.1")
    assert len(asked) <= 1
    if asked:
        assert report.status("D.1") == "failed" and report.remaining("D.1") == 0
        return True
    assert report.status("D.1") == "nothing" and report.remaining("D.1") == 0
    return False


@pytest.mark.parametrize("shared,candidate_", [(40, False), (65, True)])
def test_d1_a_text_makes_a_pair_from_half_of_it(base, shared, candidate_):
    for n in (0, 1):
        base.note(f"note-{n}", title=f'"{TITLES[n]}"', tags=LAMP, body=partly(n, shared, 100 - shared))
    base.ledger()
    assert is_a_candidate(base) is candidate_


@pytest.mark.parametrize("own,candidate_", [
    ("ijklmnopqrst", False), ("ijklmnopqr", True), ("ijklmno", True)], ids=["0.4", "0.5", "0.65"])
def test_d1_a_title_makes_a_pair_from_half_of_it(base, own, candidate_):
    """Twenty letters each, the first of them the same: the distance is the length of the rest."""
    other = "бвгджзклмнпр"[:len(own)]
    same = "abcdefghuvwxyz"[:20 - len(own)]
    for n, title in enumerate((same + own, same + other)):
        assert len(title) == 20
        base.note(f"note-{n}", title=f'"{title}"', tags=LAMP, body=lamp_body(n))
    base.ledger()
    assert is_a_candidate(base) is candidate_


@pytest.mark.parametrize("layer,same_title,same_text,days,candidate_", [
    ("record", True, False, (3, 10), False),     # a weekly meeting is another meeting each week
    ("record", True, False, (3, 3), True),
    ("record", False, True, (3, 10), True),
    ("record", False, False, (3, 3), False),
    ("note", True, False, (3, 10), True),
], ids=["title-other-day", "title-same-day", "text-other-day", "only-the-day", "note-title-other-day"])
def test_d1_the_title_of_a_record_counts_only_on_its_day(base, layer, same_title, same_text, days, candidate_):
    write = base.record if layer == "record" else base.note
    for n, ago in enumerate(days):
        write(f"{day(ago).replace('-', '')}-meeting-{'ab'[n]}", ago=ago, tags=LAMP,
              title=f'"{TITLES[0 if same_title else n]}"', body=lamp_body(0 if same_text else n))
    base.ledger()
    assert is_a_candidate(base) is candidate_


@pytest.mark.parametrize("sources,candidate_", [
    (("inbox/one.md", "inbox/one.md"), True), (("inbox/one.md", "inbox/two.md"), False), ((None, None), False)],
    ids=["one-recording", "two-recordings", "no-source"])
def test_d1_a_recording_told_twice_is_known_by_the_names_of_its_notes(base, sources, candidate_):
    """Worked through twice, a recording gives notes with reworded titles and texts."""
    names = ("20260901-decision-hang-the-lamp-over-the-porch", "20260901-decision-we-hang-a-lamp-over-the-porch")
    for n, nid in enumerate(names):
        base.note(nid, title=f'"{TITLES[n]}"', tags=LAMP, body=lamp_body(n), source=sources[n])
    base.ledger()
    assert is_a_candidate(base) is candidate_


@pytest.mark.parametrize("words,candidate_", [((0, 0), False), ((20, 20), False), ((20, 80), False),
                                              ((40, 40), True), ((40, 80), True)])
def test_d1_a_short_text_makes_no_pair_by_itself(base, words, candidate_):
    """The shorter text stands whole in the longer one; only its length decides."""
    for n, count in enumerate(words):
        base.note(f"note-{n}", title=f'"{TITLES[n]}"', tags=LAMP, trail=False,
                  body=lamp_body(0, count) if count else "\n")
    base.ledger()
    assert is_a_candidate(base) is candidate_


@pytest.mark.parametrize("words,headings,trail,candidate_", [
    (22, True, False, False), (22, False, True, False), (22, True, True, False), (34, True, True, True)],
    ids=["headings", "trail", "both", "enough-without-them"])
def test_d1_headings_and_the_trail_are_not_the_text(base, words, headings, trail, candidate_):
    text = lamp_body(0, words)
    if headings:
        text = f"## {lamp_body(1, 12)}\n{text}\n### {lamp_body(2, 12)}"
    if trail:
        text += f"\n## Evidence Trail\n\n- **{day(3)}** | {lamp_body(3, 30)}"
    for n in (0, 1):
        base.note(f"note-{n}", title=f'"{TITLES[n]}"', tags=LAMP, trail=False, body=text)
    base.ledger()
    assert is_a_candidate(base) is candidate_


def test_d1_an_edited_note_is_asked_about_again(base):
    ids = ["note-a", "note-b", "note-c"]
    for n, nid in enumerate(ids):
        base.note(nid, body=partly(n, 70, 20), title=f'"{TITLES[n]}"', tags=LAMP)
    base.ledger()
    asked = base.only("D.1").asked("D.1")
    assert len(asked) == 3
    judge_all(base, asked)
    next_run(base)
    assert base.only("D.1").asked("D.1") == []
    base.put("2_areas/personal/note-b.md", base.read("2_areas/personal/note-b.md") + "\nOne more thought.\n")
    assert {pair_of(q, ids) for q in base.only("D.1").asked("D.1")} == {frozenset({0, 1}), frozenset({1, 2})}


def test_d1_a_judgement_is_kept_with_the_state_it_was_made_on(base):
    twins(base)
    base.ledger()
    assert base.judge([answer(q) for q in base.only("D.1").asked("D.1")]).returncode == 0
    rows = [json.loads(line) for line in base.read(DEDUP).splitlines()]
    assert len(rows) == 1
    text = json.dumps(rows[0], ensure_ascii=False)
    assert "D.1" in rows[0].values() and "different" in rows[0].values()
    assert "twin-a" in text and "twin-b" in text
    assert re.search(rf"{day(0)}T|{day(1)}T", text)      # the moment; the suite may cross midnight
    assert not (base.root / "_system/state/lint-dedup.jsonl").exists()


@pytest.mark.parametrize("earlier", [
    '{"a": "old-a",  "b": "старая-б", "verdict": "different"}\r\n{"a":"old-c","b":"old-d"}\n'.encode("utf-8"),
    b'{"a": "old-a", "b": "old-b"}\n{"a": "old-c", "b": "ol',
    '{"a": "old-a", "b": "old-b"}\n{"a": "old-c", "b": "ста'.encode("utf-8")[:-1],
], ids=["whole", "cut-off", "cut-inside-a-letter"])
def test_d1_the_journal_only_grows(base, earlier):
    twins(base)
    path = base.root / DEDUP
    path.write_bytes(earlier)
    file_id = path.stat().st_ino
    base.ledger()
    judge_all(base, base.only("D.1").asked("D.1"))
    now_ = path.read_bytes()
    assert now_.startswith(earlier) and path.stat().st_ino == file_id
    added = now_[len(earlier):].decode("utf-8")
    assert added.startswith("\n") is not earlier.endswith(b"\n")   # the new row has a line of its own
    rows = [json.loads(line) for line in added.splitlines() if line]
    assert len(rows) == 1 and "twin-a" in json.dumps(rows[0]) and "twin-b" in json.dumps(rows[0])
    next_run(base)
    assert base.only("D.1").asked("D.1") == []


def twins(base: LintBase) -> None:
    for nid in ("twin-a", "twin-b"):
        base.note(nid, tags=["topic/lamp", "room/hall"])


# --- judge -------------------------------------------------------------------

def test_a_check_is_done_only_when_its_questions_are_answered(base):
    twins(base)
    base.ledger()
    question = base.only("D.1").asked("D.1")[0]
    assert base.ledger_status("D.1") == "failed"
    assert base.judge([answer(question)]).returncode == 0
    assert base.ledger_status("D.1") == "done"


@pytest.mark.parametrize("spoil", [
    {"id": "D.1:no-such-question"}, {"evidence": ""}, {"evidence": "   "}, {"evidence": None},
    {"verdict": "perhaps"}, {"verdict": "stale"}])
def test_judge_refuses_an_unknown_id_an_empty_reason_and_a_strange_verdict(base, spoil):
    twins(base)
    base.ledger()
    question = base.only("D.1").asked("D.1")[0]
    bad = {k: v for k, v in {**answer(question), **spoil}.items() if v is not None}
    res = base.judge([bad])
    assert res.returncode != 0
    assert bad["id"] in res.stdout + res.stderr
    assert not (base.root / DEDUP).exists() or base.read(DEDUP) == ""
    assert base.ledger_status("D.1") == "failed"


def test_one_bad_answer_refuses_the_whole_file(base):
    for nid in ("note-a", "note-b", "note-c"):
        base.note(nid, tags=["topic/lamp", "room/hall"])
    base.ledger()
    good = [answer(q) for q in base.only("D.1").asked("D.1")]
    assert len(good) == 3
    assert base.judge([*good[:2], {**good[2], "evidence": ""}]).returncode != 0
    assert not (base.root / DEDUP).exists() or base.read(DEDUP) == ""
    assert base.ledger_status("D.1") == "failed"
    assert base.judge(good).returncode == 0
    assert len(base.read(DEDUP).splitlines()) == 3


def test_not_knowing_is_an_answer_and_goes_to_the_owner(base):
    for theme in ("porch", "hall", "attic"):
        for side in "ab":
            base.note(f"{theme}-{side}", tags=[f"topic/{theme}", f"room/{theme}"])
    base.ledger()
    questions = {pair: base.only("D.1").asked("D.1", f"{pair}-a", f"{pair}-b")[0] for pair in ("porch", "hall", "attic")}
    res = base.judge([answer(questions["porch"], "unknown", "Both speak of a lamp, the year is missing."),
                      answer(questions["hall"], "same", "One lamp, one repair, told twice."),
                      answer(questions["attic"])])
    assert res.returncode == 0, res.stderr
    assert base.ledger_status("D.1") == "done"
    base.publish()
    items = open_items(base.read(QUEUE))
    assert len(items) == 2 and all(i["type"].startswith("dedup-") for i in items)
    for theme in ("porch", "hall"):
        assert [f"{theme}-a" in i["text"] and f"{theme}-b" in i["text"] for i in items].count(True) == 1
    assert "attic-a" not in base.read(QUEUE)
    assert (base.root / "2_areas/personal/hall-b.md").is_file()  # nothing is merged here


def test_publish_passes_over_a_pair_that_is_merged_already(base):
    themes = ("porch", "hall", "attic")
    for theme in themes:
        for side in "ab":
            base.note(f"{theme}-{side}", tags=[f"topic/{theme}", f"room/{theme}"])
    base.ledger()
    asked = base.only("D.1").asked("D.1")
    assert len(asked) == 3
    judge_all(base, asked, "same")
    (base.root / "2_areas/personal/porch-b.md").unlink()
    base.note("hall-b", tags=["topic/hall", "room/hall"], status="merged-into", merged_into="hall-a")
    base.publish()
    items = open_items(base.read(QUEUE))
    assert len(items) == 1 and "attic-a" in items[0]["text"] and "attic-b" in items[0]["text"]


def judged_but_not_published(base: LintBase) -> None:
    """A run that got its answers and ended before it published them."""
    verdicts = {"porch": "same", "hall": "unknown", "attic": "different"}
    for theme in verdicts:
        for side in "ab":
            base.note(f"{theme}-{side}", tags=[f"topic/{theme}", f"room/{theme}"])
    base.ledger()
    report = base.only("D.1")
    res = base.judge([answer(report.asked("D.1", f"{theme}-a")[0], verdict) for theme, verdict in verdicts.items()])
    assert res.returncode == 0, res.stderr
    assert open_items(base.read(QUEUE)) == []


def pairs_in_the_queue(base: LintBase) -> list:
    return sorted(theme for item in open_items(base.read(QUEUE)) for theme in ("porch", "hall", "attic")
                  if f"{theme}-a" in item["text"] and f"{theme}-b" in item["text"])


def publish_next_run(base: LintBase) -> None:
    next_run(base)
    base.only("D.1")
    base.publish()


def test_a_verdict_no_run_published_is_published_by_the_next(base):
    judged_but_not_published(base)
    publish_next_run(base)
    assert pairs_in_the_queue(base) == ["hall", "porch"]
    items = open_items(base.read(QUEUE))
    assert len(items) == 2 and all(i["type"].startswith("dedup-") for i in items)

    once = base.read(QUEUE)
    publish_next_run(base)
    assert base.read(QUEUE) == once


@pytest.mark.parametrize("late", [False, True], ids=["published-at-once", "published-by-the-next-run"])
def test_a_pair_the_owner_has_answered_does_not_come_back(base, late):
    judged_but_not_published(base)
    if late:
        publish_next_run(base)
    else:
        base.publish()
    item = next(i for i in open_items(base.read(QUEUE)) if "hall-a" in i["text"])
    base.put(QUEUE, base.read(QUEUE).replace(item["text"], ""))
    base.put(ARCHIVE, queue_text(resolved=resolved_text(item["type"], item["subject"], action="dismiss", ago=0)))
    assert pairs_in_the_queue(base) == ["porch"]
    for _ in range(2):
        publish_next_run(base)
        assert pairs_in_the_queue(base) == ["porch"]


def archived_by_the_owner(base: LintBase, theme: str, **answer_) -> str:
    """The question about a pair leaves the queue with the owner's answer; its archived text."""
    item = next(i for i in open_items(base.read(QUEUE)) if f"{theme}-a" in i["text"])
    base.put(QUEUE, base.read(QUEUE).replace(item["text"], ""))
    text = resolved_text(item["type"], item["subject"], ago=0, **answer_)
    base.put(ARCHIVE, queue_text(resolved=text))
    return text


def test_an_answer_archived_without_its_date_is_an_answer(base):
    judged_but_not_published(base)
    base.publish()
    text = archived_by_the_owner(base, "hall", action="dismiss")
    base.put(ARCHIVE, queue_text(resolved=re.sub(r"(?m)^\*\*Resolution-date:.*\n", "", text)))
    assert "Resolution-date" not in base.read(ARCHIVE)
    for _ in range(2):
        publish_next_run(base)
        assert pairs_in_the_queue(base) == ["porch"]


@pytest.mark.parametrize("until, back", [(1, []), (-1, ["hall"])], ids=["still-off", "the-day-has-come"])
def test_a_question_put_off_comes_back_on_its_day(base, until, back):
    judged_but_not_published(base)
    base.publish()
    archived_by_the_owner(base, "hall", action="suppress-until", payload=f'date: {day(-until)}, reason: "later"')
    publish_next_run(base)
    assert pairs_in_the_queue(base) == sorted(["porch", *back])


def test_a_pair_stays_asked_about_when_only_a_tag_has_gone(base):
    judged_but_not_published(base)
    base.publish()
    rel = "2_areas/personal/hall-b.md"
    was = base.read(rel)
    base.put(rel, re.sub(r"(?m)^tags:.*$", "tags: [topic/other]", was, count=1))
    assert base.read(rel) != was
    publish_next_run(base)
    assert pairs_in_the_queue(base) == ["hall", "porch"]


def test_the_newest_judgement_counts_wherever_its_line_is(base):
    twins(base)
    base.ledger()
    judge_all(base, base.only("D.1").asked("D.1"))
    row = json.loads(base.read(DEDUP))
    older = {**row, "verdict": "same", "at": stamp(72)}
    base.put(DEDUP, base.read(DEDUP) + json.dumps(older, ensure_ascii=False) + "\n")
    publish_next_run(base)
    assert open_items(base.read(QUEUE)) == [] and base.only("D.1").asked("D.1") == []

def test_a_late_verdict_on_a_pair_merged_meanwhile_is_not_published(base):
    judged_but_not_published(base)
    (base.root / "2_areas/personal/porch-b.md").unlink()
    publish_next_run(base)
    assert pairs_in_the_queue(base) == ["hall"]


HOMELESS = "thread-hub-linkage-backfill"


def homeless(names, linked=()) -> str:
    return "".join(thread_text(f"thread-{name}", since=n + 2, people="vera-sample, oleg-sample",
                               hub="hub-porch" if name in linked else None) for n, name in enumerate(names))


def test_b2_threads_without_a_hub_are_one_question(base):
    names = ("raised", "unsure", "cleared", "linked")
    base.hub("hub-porch", people=["vera-sample", "oleg-sample"])
    base.threads(homeless(names))
    base.ledger()
    said = {"raised": "raise", "unsure": "unknown", "cleared": "clear", "linked": "raise"}
    report = base.only("B.2")
    questions = {name: report.asked("B.2", f"thread-{name}") for name in names}
    assert [len(q) for q in questions.values()] == [1] * 4
    res = base.judge([answer(questions[name][0], said[name], "Both speak of the porch.") for name in names])
    assert res.returncode == 0, res.stderr
    base.threads(homeless(names, linked=["linked"]))   # what the skill did after its answer
    base.publish()
    items = open_items(base.read(QUEUE))
    assert [(i["type"], i["subject"]) for i in items] == [(HOMELESS, "lint-b.2")]
    assert [name for name in names if f"thread-{name}" in items[0]["text"]] == ["raised", "unsure"]
    once = base.read(QUEUE)
    base.publish()
    assert base.read(QUEUE) == once

    base.threads(homeless(names, linked=names))
    base.night("--only", "B.2")
    assert open_items(base.read(QUEUE)) == []
    assert [i["type"] for i in queue_items(base.read(ARCHIVE))] == [HOMELESS]


@pytest.mark.parametrize("verdict,linked", [("clear", ()), ("raise", ("raised",))], ids=["cleared", "linked"])
def test_b2_with_no_thread_left_there_is_no_question(base, verdict, linked):
    base.hub("hub-porch", people=["vera-sample", "oleg-sample"])
    base.threads(homeless(["raised"]))
    base.ledger()
    judge_all(base, base.only("B.2").asked("B.2"), verdict)
    base.threads(homeless(["raised"], linked=linked))
    base.publish()
    assert open_items(base.read(QUEUE)) == []


@pytest.mark.parametrize("scan,kind,listing,clearing,since", [
    ("B.1", "thread-stale-warn", "stale", "active", 20), ("B.2", HOMELESS, "raise", "clear", 2)], ids=["B.1", "B.2"])
def test_a_listed_thread_is_asked_again_only_when_its_entry_changed(base, scan, kind, listing, clearing, since):
    base.hub("hub-porch", people=["vera-sample", "oleg-sample"])

    def write(names, changed_=(), settled=()):
        def entry(name, **over):
            return thread_text(f"thread-{name}", since=since, people="vera-sample, oleg-sample",
                               **{"hub": "hub-porch" if scan == "B.1" else None, **over})
        closed = {"extra": f"**Resolved-date:** {day(0)}\n**Resolution:** decided on the porch\n"}
        active = "".join(entry(n, extra="- Next step: ask Oleg once more.\n" if n in changed_ else "")
                         for n in names if n not in settled)
        if scan == "B.1":
            base.threads(active, resolved="".join(entry(n, **closed) for n in settled))
        else:
            base.threads(active + "".join(entry(n, hub="hub-porch") for n in settled))

    def night(asked, verdict=None):
        base.ledger()
        questions = base.only(scan).asked(scan)
        assert sorted(q["id"] for q in questions) == sorted(f"{scan}:thread-{n}" for n in asked)
        assert (base.ledger_status(scan) == "failed") is bool(asked)
        if asked:
            judge_all(base, questions, verdict)
        base.publish()

    def listed():
        items = open_items(base.read(QUEUE))
        assert [i["type"] for i in items] == [kind]
        return [n for n in ("oak", "elm", "fir", "new") if f"thread-{n}" in items[0]["text"]]

    trees = ("oak", "elm", "fir")
    write(trees)
    night(trees, listing)
    assert listed() == ["oak", "elm", "fir"]
    for _ in range(2):                       # nobody was asked, and nothing was solved
        night(())
        assert listed() == ["oak", "elm", "fir"]
    assert queue_items(base.read(ARCHIVE)) == []

    write((*trees, "new"), changed_=["oak", "elm"])
    base.ledger()
    questions = base.only(scan).asked(scan)
    assert {q["id"] for q in questions} == {f"{scan}:thread-{n}" for n in ("oak", "elm", "new")}
    res = base.judge([answer(q, clearing if "thread-oak" in q["id"] else listing) for q in questions])
    assert res.returncode == 0, res.stderr
    base.publish()
    assert listed() == ["elm", "fir", "new"]

    write(("elm", "fir", "new"), changed_=["elm"], settled=["fir"])
    night(())
    assert listed() == ["elm", "new"]
    write(("elm", "fir", "new"), settled=["elm", "fir", "new"])
    night(())
    assert open_items(base.read(QUEUE)) == []
    assert [i["type"] for i in queue_items(base.read(ARCHIVE))] == [kind]


def test_a_night_adds_one_question_per_class_and_what_was_left_undecided(tmp_path):
    base = build_defects(tmp_path)
    more = "".join(thread_text(f"thread-more-{n}", since=2, hub=None, people="vera-sample, oleg-sample")
                   for n in range(3))
    base.put(THREADS, base.read(THREADS).replace("## Active\n\n", f"## Active\n\n{more}", 1))
    before = len(open_items(base.read(QUEUE)))
    base.ledger(mode=["weekly"])
    report = base.run("--mode", "weekly")
    assert len(report.asked("B.2")) == 4
    res = base.judge([answer(q, "unknown", "The notes do not say.") for q in report.questions])
    assert res.returncode == 0, res.stderr
    base.publish()
    added = open_items(base.read(QUEUE))[before:]
    undecided = sum(len(report.asked(s)) for s in ("D.1", "E.1", "F.2", "F.5")) + len(report.found("F.7"))
    assert added and len(added) <= len({i["type"] for i in added}) + undecided
    one_by_one = [i for i in added if "standing:end" not in i["text"]]
    assert len(one_by_one) <= undecided
    kinds = [i["type"] for i in added if "standing:end" in i["text"]]
    assert HOMELESS in kinds and len(kinds) == len(set(kinds))


def ask_e1(base: LintBase) -> None:
    for ago in (1, 2, 3):
        base.record(f"{day(ago).replace('-', '')}-meeting-beekeeping", ago=ago)


def ask_f2(base: LintBase) -> None:
    base.note("20260901-decision-lamp", types=["decision"])
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(24)}\n---\n\n# Lint Log\n")
    base.principle("principle-work-001")
    base.commit("constitution edit", when=stamp(3))


def ask_f5(base: LintBase) -> None:
    base.principle("principle-work-001", statement="Ask before moving a lamp.")
    base.candidates(candidate("open", hypothesis="Never move another person's lamp unasked"))


def edit_principle(base: LintBase, statement: str, ago: float) -> None:
    base.principle("principle-work-001", statement=statement)
    base.commit("constitution edit", when=stamp(ago))


def drifted(base: LintBase) -> None:
    base.note("20260901-decision-lamp", types=["decision"])
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(24)}\n---\n\n# Lint Log\n")
    base.principle("principle-work-001")
    base.commit("base", when=stamp(48))
    edit_principle(base, "Say it twice.", 8)


def agreeing(base: LintBase) -> None:
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(6)}\n---\n\n# Lint Log\n")
    edit_principle(base, "Say it plainly.", 3)


def second_twin(**over):
    return lambda base: base.note("twin-b", tags=LAMP, **over)


# scan -> what is planted, the answer that raises it, what happens after, the answer that clears it
SETTLED = {
    "D.1-gone": (twins, "same", lambda base: (base.root / "2_areas/personal/twin-b.md").unlink(), "different"),
    "D.1-merged": (twins, "same", second_twin(status="merged-into", merged_into="twin-a"), "different"),
    "D.1-archived": (twins, "unknown", second_twin(status="archived", archived_at=day(0)), "different"),
    "D.1-different": (twins, "same", second_twin(body="Now it tells of the attic."), "different"),
    "E.1-clear": (ask_e1, "raise", lambda base: None, "clear"),
    "F.2-agrees": (drifted, "raise", agreeing, "clear"),
    "F.5-gone": (ask_f5, "raise", lambda base: base.candidates(), "clear"),
    "F.7-short": (lambda base: base.principle("principle-work-003", trail=51), None,
                  lambda base: base.principle("principle-work-003", trail=3), None),
}


@pytest.mark.parametrize("case", SETTLED)
@pytest.mark.parametrize("then", ["looked", "did-not-look", "owner-wrote"])
def test_a_single_question_leaves_when_its_reason_is_gone(base, case, then):
    plant, raising, settle, clearing = SETTLED[case]
    scan = case.split("-")[0]

    def night(verdict) -> None:
        next_run(base, mode=["weekly"])
        report = base.only(scan, "--mode", "weekly")
        if report.asked(scan):
            judge_all(base, report.asked(scan), verdict)
        if scan == "F.2":            # finished only when the skill has moved the marker
            base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(0)}\n---\n\n# Lint Log\n")
            base.only(scan)
        base.publish()

    plant(base)
    night(raising)
    items = open_items(base.read(QUEUE))
    assert len(items) == 1
    own = "Спросить Веру -- [[lamp]]   \n"
    if then == "owner-wrote":
        base.put(QUEUE, base.read(QUEUE).replace("<!-- standing:end -->\n", "<!-- standing:end -->\n" + own))
    kept = base.read(QUEUE)
    settle(base)
    if then == "did-not-look":
        base.night("--only", "A.5")
        assert items[0]["text"] in base.read(QUEUE)
        assert queue_items(base.read(ARCHIVE)) == []
        return
    night(clearing)
    if then == "owner-wrote":
        assert base.read(QUEUE) == kept and queue_items(base.read(ARCHIVE)) == []
        return
    assert open_items(base.read(QUEUE)) == []
    archived = queue_items(base.read(ARCHIVE))
    assert [(i["type"], i["subject"]) for i in archived] == [(items[0]["type"], items[0]["subject"])]
    assert re.search(r"^\*\*Rationale:\*\* *\S", archived[0]["text"], re.M)


def test_a_question_that_still_stands_is_not_closed(base):
    twins(base)
    base.principle("principle-work-003", trail=51)
    for _ in range(2):
        next_run(base, mode=["weekly"])
        report = base.run("--only", "D.1,F.7", "--mode", "weekly")
        if report.asked("D.1"):
            judge_all(base, report.asked("D.1"), "same")
        base.publish()
        assert len(open_items(base.read(QUEUE))) == 2
    assert queue_items(base.read(ARCHIVE)) == []


@pytest.mark.parametrize("verdict", ["raise", "unknown", "clear"])
@pytest.mark.parametrize("scan,plant,kind", [
    ("E.1", ask_e1, "soul-focus-drift"), ("F.2", ask_f2, "principle-drift-retro"),
    ("F.5", ask_f5, "principle-")], ids=lambda v: v if v in PROSE_SCANS else "")
def test_an_answered_question_is_one_item_or_none(base, scan, plant, kind, verdict):
    plant(base)
    base.ledger()
    questions = base.only(scan).asked(scan)
    assert questions
    res = base.judge([answer(q, verdict, "The notes of this week say so.") for q in questions])
    assert res.returncode == 0, res.stderr
    base.publish()
    items = open_items(base.read(QUEUE))
    assert len(items) == (0 if verdict == "clear" else len(questions))
    assert all(i["type"].startswith(kind) for i in items), items
    once = base.read(QUEUE)
    base.publish()
    assert base.read(QUEUE) == once


@pytest.mark.parametrize("command", [("judge", "--file"), ("publish",), ("manifest-stats",),
                                     ("show", UNRESOLVABLE)],
                         ids=lambda c: c[0])
def test_without_a_ledger_there_is_nothing_to_answer_to(base, command):
    """Findings live with the run that made them; without one these say how to begin."""
    broken_links(base, 1)
    base.commit()
    answers = put(base.repo.parent / "answers.json", "[]")
    argv = [*command, str(answers)] if "--file" in command else list(command)
    before = tree(base.repo)
    res = base.cli(*argv)
    assert res.returncode != 0 and "Traceback" not in res.stderr
    assert "run_steps.py begin lint" in res.stdout + res.stderr
    assert changed(before, tree(base.repo)) == set()
    base.ledger()
    base.only("A.1")
    if command[0] != "judge":  # what `judge` accepts has tests of its own above
        assert base.cli(*argv).returncode == 0


# --- D.2, D.3, D.4 -------------------------------------------------------------

def test_d2_adds_the_pointer_to_the_source_and_nothing_more(base):
    base.put("_sources/processed/plaud/чердак/transcript.md", "words\n")
    rel = base.note("n", trail=False, ago=9, source="_sources/processed/plaud/чердак/transcript.md")
    was = base.read(rel)
    base.only("D.2", "--fix")
    now_ = base.read(rel)
    added = now_.replace(was.rstrip("\n"), "", 1)
    assert now_.startswith(was.rstrip("\n"))
    assert added.count("## Evidence Trail") == 1
    line = next(x for x in added.splitlines() if day(9) in x)
    assert "original insight captured" in line and "`transcript.md`" in line
    assert "(backfilled retroactively)" in line


@pytest.mark.parametrize("over", [{"source": "_sources/processed/plaud/gone/transcript.md"}, {}])
def test_d2_invents_no_source(base, over):
    rel = base.note("n", trail=False, **over)
    was = base.read(rel)
    base.only("D.2", "--fix")
    assert base.read(rel) == was


@pytest.mark.parametrize("inbound", ["hub", "note", "table", "record", "thread"])
def test_d3_one_reference_of_any_kind_is_enough(base, inbound):
    base.note("lonely")
    assert base.only("D.3").found("D.3", "lonely", "orphan-note")
    if inbound == "hub":
        base.hub("hub-x", body="- [[lonely]]\n")
    elif inbound == "note":
        base.note("other", body="[[lonely|label]]\n")
    elif inbound == "table":
        base.note("other", body="| A |\n|---|\n| [[lonely\\|label]] |\n")
    elif inbound == "record":
        base.record("20260901-meeting-x", body="[[lonely#Part]]\n")
    else:
        base.threads(thread_text("thread-x", since=1, source="[[lonely]]"))
    assert base.only("D.3").found("D.3", "lonely") == []


def test_d4_counts_a_link_from_either_side(base):
    base.hub("hub-lamps", ago=100, body="[[new-a]]\n")
    base.note("new-a", ago=1)
    base.note("new-b", ago=1, body="See [[hub-lamps]].\n")
    assert base.only("D.4").raised("D.4", "hub-lamps")
    base.note("new-b", ago=1, body="Nothing about the hub, same domain.\n")
    assert base.only("D.4").raised("D.4", "hub-lamps") == []


@pytest.mark.parametrize("answered,notes,asked", [
    (None, (15, 20), True), (10, (15, 20), False), (10, (5, 20), False), (10, (5, 8), True), (35, (37, 39), True)],
    ids=["never", "lately", "one-note-since", "two-notes-since", "over-a-month-ago"])
def test_d4_is_quiet_for_a_month_after_the_owner_answered(base, answered, notes, asked):
    base.hub("hub-lamps", ago=120, body="[[new-a]] [[new-b]]\n")
    for nid, ago in zip(("new-a", "new-b"), notes):
        base.note(nid, ago=ago)
    if answered:
        base.put(ARCHIVE, queue_text(resolved=resolved_text(
            "hub-stale-vs-material", "hub-lamps", action="dismiss", ago=answered)))
    assert bool(base.only("D.4").asked("D.4", "hub-lamps")) is asked


# --- answers that hold, and the portion of a night -----------------------------------

def aged(base: LintBase, ago: int, *names: str) -> None:
    """The journal as if the answers about `names` (all, when none are given) were older."""
    rows = base.read(DEDUP).splitlines()
    base.put(DEDUP, "".join((re.sub(r"\d{4}-\d\d-\d\dT", day(ago) + "T", row)
                             if not names or any(name in row for name in names) else row) + "\n" for row in rows))


def many_b1(base: LintBase, count: int = 1, more: str = "") -> None:
    base.threads("".join(thread_text(f"thread-t{n:02d}", since=20, extra=more) for n in range(count)))


def many_b2(base: LintBase, count: int = 1, more: str = "") -> None:
    base.hub("hub-porch", people=["vera-sample", "oleg-sample"])
    base.threads("".join(thread_text(f"thread-t{n:02d}", since=2, hub=None, people="vera-sample, oleg-sample",
                                     extra=more) for n in range(count)))


def many_d1(base: LintBase, count: int = 1, more: str = "") -> None:
    for n in range(count):
        for side in "ab":
            base.note(f"twin-t{n:02d}-{side}", tags=[f"topic/t{n}", f"room/t{n}"], body=f"Plain text.\n{more}\n")


def many_d4(base: LintBase, count: int = 1, more: str = "") -> None:
    base.note("new-a", ago=1)
    base.note("new-b", ago=1)
    for n in range(count):
        base.hub(f"hub-t{n:02d}", ago=100, body=f"[[new-a]] [[new-b]]\n{more}\n")


def many_f5(base: LintBase, count: int = 1, more: str = "") -> None:
    base.principle("principle-work-001", statement="Ask before moving a lamp." + more)
    base.candidates(*(candidate(f"t{n:02d}", hypothesis=f"Never move lamp t{n:02d} unasked") for n in range(count)))


HOLDING = {"B.1": (many_b1, "active", "- Next step: ask Oleg once more.\n"),
           "B.2": (many_b2, "clear", "- Next step: ask Oleg once more.\n"),
           "D.1": (many_d1, "different", "One more thought."),
           "D.4": (many_d4, "clear", "One more thought."),
           "F.5": (many_f5, "clear", " Always.")}


@pytest.mark.parametrize("scan", HOLDING)
def test_an_answer_that_raised_nothing_holds_for_a_month(base, scan):
    plant, verdict, more = HOLDING[scan]
    plant(base)
    base.ledger()
    judge_all(base, base.only(scan).asked(scan), verdict)
    base.publish()
    assert open_items(base.read(QUEUE)) == []
    next_run(base)
    assert base.only(scan).asked(scan) == []
    aged(base, 29)
    assert base.only(scan).asked(scan) == []
    aged(base, 31)
    # Two notes that were found to be different stay so for as long as they read the same.
    assert len(base.only(scan).asked(scan)) == (0 if scan == "D.1" else 1)


@pytest.mark.parametrize("scan", HOLDING)
def test_an_answer_holds_only_while_the_subject_reads_the_same(base, scan):
    plant, verdict, more = HOLDING[scan]
    plant(base)
    base.ledger()
    judge_all(base, base.only(scan).asked(scan), verdict)
    next_run(base)
    assert base.only(scan).asked(scan) == []
    plant(base, more=more)
    assert len(base.only(scan).asked(scan)) == 1


def test_e1_is_asked_every_night(base):
    ask_e1(base)
    for _ in range(2):
        next_run(base)
        questions = base.only("E.1").asked("E.1")
        assert len(questions) == 1
        judge_all(base, questions, "clear")


@pytest.mark.parametrize("scan,portion", [("B.1", 25), ("B.2", 25), ("F.5", 25), ("D.4", 10)])
def test_a_night_has_its_portion_and_the_rest_is_counted(base, scan, portion):
    plant, verdict, _ = HOLDING[scan]
    plant(base, portion + 3)
    base.ledger()
    first = base.only(scan)
    asked = first.asked(scan)
    assert len(asked) == portion and first.remaining(scan) == 3
    assert [q["id"] for q in base.only(scan).asked(scan)] == [q["id"] for q in asked]
    judge_all(base, asked, verdict)
    assert base.ledger_status(scan) == "done" and remaining_in(base.ledger_result(scan)) == 3
    again = base.only(scan)
    assert again.asked(scan) == [] and again.status(scan) == "done"

    next_run(base)
    rest = base.only(scan).asked(scan)
    assert len(rest) == 3 and not {q["id"] for q in rest} & {q["id"] for q in asked}
    judge_all(base, rest, verdict)

    # A month and more later everything is due again: the longest unanswered come first.
    aged(base, 40)
    subjects = [q["id"].split(":", 1)[1] for q in rest]
    aged(base, 50, *subjects)
    next_run(base)
    later = base.only(scan)
    assert len(later.asked(scan)) == portion and later.remaining(scan) == 3
    assert {q["id"] for q in later.asked(scan)[:3]} == {q["id"] for q in rest}


def test_a_raised_subject_that_changed_and_found_no_room_tonight_stays_in_its_question(base):
    many_d4(base, 13)
    base.ledger()
    for _ in range(2):
        judge_all(base, base.only("D.4").asked("D.4"), "raise")
        base.publish()
        next_run(base)
    hubs = {f"hub-t{n:02d}" for n in range(13)}
    listed = lambda: {hub for hub in hubs for item in open_items(base.read(QUEUE), "hub-stale-vs-material")
                      if hub in item["text"]}
    assert base.only("D.4").asked("D.4") == []
    base.publish()
    assert listed() == hubs

    many_d4(base, 13, more="One more thought.")
    next_run(base)
    report = base.only("D.4")
    asked = report.asked("D.4")
    assert len(asked) == 10 and report.remaining("D.4") == 3
    judge_all(base, asked, "clear")
    base.publish()
    assert listed() == hubs - {q["id"].split(":", 1)[1] for q in asked}


def test_a_small_night_has_no_rest(base):
    many_b1(base, 3)
    base.ledger()
    report = base.only("B.1")
    assert len(report.asked("B.1")) == 3
    assert "remaining" not in json.dumps(report.results["B.1"]) or report.remaining("B.1") == 0


# --- F: gates ----------------------------------------------------------------

def archive_candidates(base: LintBase) -> None:
    """What `archive_buffer.py` leaves: the week's archive and an empty buffer."""
    week = time.strftime("%G-W%V", time.gmtime())
    base.put(f"_system/state/lint-context/weekly/{week}-principle-candidates-archived.jsonl",
             base.read(CANDIDATES) or "{}\n")
    base.put(CANDIDATES, "")


def month_file(base: LintBase) -> None:
    month = day(0)[:7]
    base.put(f"_system/state/lint-context/monthly/{month}.md",
             f"---\nid: lint-monthly-{month}\n---\n\n## Constitution ({month})\n- Active principles: 1\n")


def lint_manifest(base: LintBase, hours: float = 0) -> None:
    base.put(f"_system/state/batches/{batch_id(hours)}-lint.json", json.dumps(
        {"batch_id": batch_id(hours), "timestamp": stamp(hours), "format_version": "2.4",
         "processor": "minder:mem:lint", "stats": {"scans_executed": ["F.7"]}}))


def trail_item(base: LintBase) -> None:
    base.put(QUEUE, queue_text(item_text("evidence-trail-compact", "principle-work-900", ago=0)))


@pytest.mark.parametrize("scan,trace", [("F.3", archive_candidates), ("F.4", month_file),
                                        ("F.7", lint_manifest), ("F.7", trail_item)])
def test_a_closed_gate_is_seen_and_an_open_one_runs(base, scan, trace):
    base.principle("principle-work-003", trail=51)
    trace(base)
    base.candidates(candidate(1, hypothesis="Ask first"))
    base.ledger()          # a run that never recorded this check as unfinished
    closed = base.only(scan)
    assert closed.status(scan) == "not-applicable" and closed.raised(scan) == []
    opened = base.only(scan, "--mode", "weekly")
    assert opened.status(scan) not in (None, "not-applicable")
    if scan == "F.3":
        assert opened.raised(scan)


def test_f7_last_weeks_run_does_not_close_this_week(base):
    base.principle("principle-work-003", trail=51)
    lint_manifest(base, hours=24 * 8)
    assert base.only("F.7").found("F.7", "principle-work-003", "evidence-trail-compact")


# The skill does the work of these four; the program is asked again afterwards and
# looks at what the work left behind.

def rerun(base: LintBase, scan: str) -> str:
    report = base.only(scan, "--mode", "weekly")
    assert base.ledger_status(scan) == report.status(scan)
    if report.status(scan) == "failed":
        assert report.results[scan]["detail"], f"{scan} does not say what is missing"
    return report.status(scan)


def moment(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H").replace(tzinfo=timezone.utc)


@pytest.mark.parametrize("today", ["2026-09-14 03", "2026-09-16 03", "2026-09-20 23"], ids=["mon", "wed", "sun"])
def test_f3_is_due_until_this_weeks_archive_is_there(base, today):
    base.candidates(candidate(1, hypothesis="Ask first"))
    folder = "_system/state/lint-context/weekly/"
    base.put(folder + "2026-W37-principle-candidates-archived.jsonl", "{}\n")
    assert lint_scans_rules.due("F.3", base.root, now=moment(today))[0] is True
    base.put(folder + "2026-W38-principle-candidates-archived.jsonl", "{}\n")
    owed, why = lint_scans_rules.due("F.3", base.root, now=moment(today))
    assert owed is False and why


@pytest.mark.parametrize("today", ["2026-09-01 03", "2026-09-16 03", "2026-09-30 23"], ids=["1st", "16th", "30th"])
def test_f4_is_due_until_this_months_block_is_there(base, today):
    folder, block = "_system/state/lint-context/monthly/", "## Constitution (n)\n- Active principles: 1\n"
    base.put(folder + "2026-08.md", block)
    base.put(folder + "2026-09.md", "# September\n\n## Summary\n\nQuiet.\n")
    assert lint_scans_rules.due("F.4", base.root, now=moment(today))[0] is True
    base.put(folder + "2026-09.md", "# September\n\n" + block)
    owed, why = lint_scans_rules.due("F.4", base.root, now=moment(today))
    assert owed is False and why


def test_f3_and_f4_are_owed_on_whatever_day_the_suite_runs(base):
    base.candidates(candidate(1, hypothesis="Ask first"))
    base.ledger()
    for scan in ("F.3", "F.4"):
        assert base.only(scan).status(scan) == "failed" == base.ledger_status(scan)


@pytest.mark.parametrize("item,archived", [(True, True), (True, False), (False, True)])
def test_f3_is_done_when_the_item_is_raised_and_the_buffer_archived(base, item, archived):
    base.candidates(candidate(1, hypothesis="Ask first"))
    base.ledger(mode=["weekly"])
    assert rerun(base, "F.3") == "failed"
    if item:
        base.put(QUEUE, queue_text(item_text("principle-candidate-batch", "1 candidate", ago=0,
                                             context="Hypothesis: Ask first")))
    if archived:
        archive_candidates(base)
    assert rerun(base, "F.3") == ("done" if item and archived else "failed")


def test_f4_is_done_when_the_month_is_written(base):
    base.principle("principle-work-001")
    base.ledger(mode=["weekly"])
    assert rerun(base, "F.4") == "failed"
    month_file(base)
    assert rerun(base, "F.4") == "done"


def test_f2_is_done_when_its_marker_has_moved(base):
    base.note("20260901-decision-lamp", types=["decision"])
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(24)}\n---\n\n# Lint Log\n")
    base.principle("principle-work-001")
    base.commit("constitution edit", when=stamp(3))
    base.ledger()
    assert rerun(base, "F.2") == "failed"
    questions = base.only("F.2").asked("F.2")
    assert base.judge([answer(q, "clear", "looked at 1, checked 1") for q in questions]).returncode == 0
    assert rerun(base, "F.2") == "failed", "answered, and the marker still to move"
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(0)}\n---\n\n# Lint Log\n")
    assert rerun(base, "F.2") == "done"


def test_f5_is_done_when_the_merge_is_logged(base):
    pid = "principle-work-002"
    rel = base.principle(pid, statement="Measure twice, cut once.")
    base.candidates(candidate("exact", hypothesis="Measure twice", observation="cut once"))
    base.ledger()
    assert rerun(base, "F.5") == "failed"
    base.put(rel, base.read(rel).replace("## Evidence Trail\n", "## Evidence Trail\n"
             f"- **{day(0)}** | automerge-exact | — absorbed exact-duplicate candidate s-exact\n"))
    base.candidates()
    base.put(QUEUE, queue_text(item_text("principle-automerge-exact", pid, ago=0)))
    base.put(LINT_LOG, base.read(LINT_LOG) + f"\n## {stamp(0)} | lint\n\n- F.5 automerge-exact → {pid}\n")
    assert rerun(base, "F.5") == "done"


@pytest.mark.parametrize("origin", ["personal", "work", "external", "agent-lens", None])
def test_f5_only_what_the_owner_said_merges_by_itself(base, origin):
    pid = "principle-work-002"
    rel = base.principle(pid, statement="Measure twice, cut once.")
    row = candidate("exact", hypothesis="Measure twice, cut once")
    row["origin"] = origin
    if origin is None:
        del row["origin"]
    base.candidates(row)
    base.ledger()
    was = base.read(rel), base.read(CANDIDATES)
    report = base.only("F.5", "--fix")
    exact = report.found("F.5", cls="principle-automerge-exact")
    if origin == "personal":
        assert len(exact) == 1 and pid in json.dumps(exact[0])
        assert report.asked("F.5") == [] and report.status("F.5") == "failed"   # the merge is still to be made
        return
    assert exact == []
    if report.asked("F.5"):
        judge_all(base, report.asked("F.5"), "raise")
    assert base.ledger_status("F.5") == "done"      # nothing is left to merge
    base.publish()
    items = open_items(base.read(QUEUE))
    assert len(items) == 1 and items[0]["type"].startswith("principle-") and pid in items[0]["text"]
    assert (base.read(rel), base.read(CANDIDATES)) == was


@pytest.mark.parametrize("statement,said,same", [
    ("Only proceed if risk > 5.", "Only proceed if risk < 5", False),
    ("Начинать, только если риск > 5.", "Начинать, только если риск < 5", False),
    ("Нельзя рубить, помиловать.", "Нельзя, рубить помиловать", False),
    ("Keep a reserve of 1.5 months.", "Keep a reserve of 15 months", False),
    ("Ship at ±10 % of the plan.", "Ship at 10 % of the plan", False),
    ("Always ask.", "Always ask?", False),
    ("Держи запас — 5 недель.", "Держи запас, 5 недель", True),
    ("Не обещай; сначала проверь!", "не обещай,  сначала проверь", True),
    ("Сначала спроси: потом делай.", "Сначала спроси — потом делай", True),
])
def test_f5_word_for_word_minds_every_sign_that_carries_meaning(base, statement, said, same):
    base.principle("principle-work-002", statement=json.dumps(statement, ensure_ascii=False))
    base.candidates(candidate("sign", hypothesis=said))
    report = base.only("F.5")
    assert bool(report.found("F.5", cls="principle-automerge-exact")) is same
    assert len(report.asked("F.5")) == (0 if same else 1)


@pytest.mark.parametrize("row,over,merges", [
    ({"suggested_type": "rule"}, {}, False),
    ({"suggested_type": "unknown"}, {}, False),
    ({}, {"scope": "shared"}, False),
    ({"scope": "personal"}, {"scope": "shared"}, False),
    ({"scope": "shared"}, {"scope": "shared"}, True),
    ({}, {"scope": "personal"}, True),
], ids=["another-type", "type-not-known", "no-scope-is-personal", "another-scope", "both-shared", "both-personal"])
def test_f5_the_same_words_merge_only_within_one_type_and_scope(base, row, over, merges):
    base.principle("principle-work-002", statement="Measure twice, cut once.", **over)
    base.candidates({**candidate("exact", hypothesis="Measure twice, cut once"), **row})
    base.ledger()
    report = base.only("F.5", "--fix")
    assert len(report.found("F.5", cls="principle-automerge-exact")) == merges
    if not merges:
        assert base.ledger_status("F.5") == "done"
        base.publish()
        [item] = open_items(base.read(QUEUE))
        assert item["type"] == "principle-automerge-llm" and "principle-work-002" in item["text"]


def test_f5_two_principles_with_the_same_words_are_the_owners_to_sort(base):
    for pid in ("principle-work-002", "principle-work-003"):
        base.principle(pid, statement="Measure twice, cut once.")
    base.candidates(candidate("exact", hypothesis="Measure twice, cut once"))
    report = base.only("F.5")
    assert report.found("F.5", cls="principle-automerge-exact") == []
    [found] = report.found("F.5", cls="principle-automerge-llm")
    assert "principle-work-002" in found["detail"] and "principle-work-003" in found["detail"]


def test_f5_opposite_candidates_of_one_session_are_two_questions(base):
    base.candidates(candidate(1, hypothesis="Go if risk < 5"), candidate(1, hypothesis="Go if risk > 5"))
    assert len({q["id"] for q in base.only("F.5").asked("F.5")}) == 2


def test_f3_a_second_batch_of_the_week_is_told_to_have_its_own_item(base):
    base.candidates(candidate(1, hypothesis="Ask first"))
    archive_candidates(base)
    base.put(QUEUE, queue_text(item_text("principle-candidate-batch", "1 candidate", ago=0)))
    base.candidates(candidate(2, hypothesis="Ask twice"))
    base.ledger(mode=["weekly"])
    assert rerun(base, "F.3") == "failed"
    said = base.only("F.3", "--mode", "weekly").results["F.3"]["detail"]
    assert "raise" in said and "--week" in said
    archive_candidates(base)
    assert rerun(base, "F.3") == "done"


SOURCES = ("# Sources\n\n## Active Sources\n\n| ID | Inbox Path | Family | Layout | Skip Subdirs |\n|---|---|---|---|---|\n"
           "| voice | `_sources/inbox/voice/` | transcript | dir-per-item | raw |\n"
           "| pages | `_sources/inbox/pages/` | transcript | flat-md | — |\n")


def test_a10a_a_folder_no_run_can_read_reaches_the_owner_and_leaves(base):
    """A folder with two unnamed transcripts is in no run's list: without a question the
    owner would never hear of it."""
    base.put("_system/registries/SOURCES.md", SOURCES)
    inbox = "_sources/inbox/voice/"
    for rel in ("two/Morning.md", "two/Evening.md", "one/Morning.md", "named/transcript.md", "named/Notes.md",
                "raw/a.md", "raw/b.md", "empty/sound.txt"):
        base.put(inbox + rel, "Vera: hello.\n")
    base.ledger()
    found = base.only("A.10a", "--fix").found("A.10a", cls="source-format-anomaly")
    assert [f["subject"] for f in found] == ["voice/two"]
    base.publish()
    [item] = open_items(base.read(QUEUE))
    assert item["type"] == "source-format-anomaly" and "Morning.md" in item["text"] and "voice/two" in item["text"]
    (base.root / inbox / "two/Morning.md").rename(base.root / inbox / "two/transcript.md")
    base.only("A.10a", "--fix")
    base.publish()
    assert open_items(base.read(QUEUE)) == []


def test_f5_compares_the_hypothesis_together_with_the_quote(base):
    base.principle("principle-work-002", statement="Measure twice, cut once.")
    base.candidates(candidate("joined", hypothesis="Measure twice", observation="— cut once!"))
    assert base.only("F.5").found("F.5", "principle-work-002", "principle-automerge-exact")
    base.candidates(candidate("other", hypothesis="Measure twice, cut once", observation="and sand it"))
    assert base.only("F.5").found("F.5", cls="principle-automerge-exact") == []


def test_what_the_skill_completes_the_program_does_not_write(tmp_path):
    base = build_defects(tmp_path)
    base.put(LINT_LOG, "---\nid: log-lint\n---\n\n# Lint Log\n")   # no F.2 marker yet
    kept = [LINT_LOG, CANDIDATES, "0_constitution/principle/principle-work-002.md"]
    before = [base.read(rel) for rel in kept]
    base.night("--fix", "--only", "F.2,F.3,F.4,F.5", mode=["weekly"])
    assert [base.read(rel) for rel in kept] == before
    assert not (base.root / "_system/state/lint-context/monthly").exists()


def test_fast_scope_leaves_out_the_two_expensive_checks(base):
    twins(base)
    report = base.run("--mode", "scope=fast")
    assert [report.status(s) for s in ("D.1", "D.2")] == ["not-applicable"] * 2
    assert report.asked("D.1") == []
    assert report.status("A.1") in ("done", "nothing")


def test_f1_half_a_year_is_the_limit(base):
    base.principle("principle-work-001", reviewed=182)
    base.principle("principle-work-002", reviewed=178)
    found = base.only("F.1").found("F.1", cls="principle-stale")
    assert len(found) == 1 and "principle-work-001" in json.dumps(found[0])


DRIFT = "principle-drift-retro"


def looked_a_day_ago(base: LintBase) -> None:
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(24)}\n---\n\n# Lint Log\n")


def three_principles(base: LintBase) -> None:
    """Four decisions and three observations of the last month, one of each older."""
    for n, ago in enumerate((2, 5, 9, 20, 40)):
        base.note(f"decision-lamp-{n}", types=["decision"], ago=ago)
    for n, ago in enumerate((2, 6, 12, 45)):
        base.record(f"observation-lamp-{n}", "_records/observations", ago=ago, kind="observation")
    base.note("insight-lamp")
    for n in (1, 2, 3):
        base.principle(f"principle-work-00{n}")
    looked_a_day_ago(base)
    base.commit("base", when=stamp(48))


def counted(question: dict, number: int, what: str) -> bool:
    text = json.dumps(question, ensure_ascii=False)
    return bool(re.search(rf"(?<!\d){number}(?!\d)\D{{0,30}}{what}|{what}\D{{0,30}}(?<!\d){number}(?!\d)", text))


def test_f2_asks_once_about_a_changed_principle(base):
    three_principles(base)
    assert base.only("F.2").raised("F.2") == []
    base.principle("principle-work-001", statement="Say it twice.")
    base.principle("principle-work-002", trail=3, last_applied=day(0), modified=day(0))   # cited, not changed
    base.commit("constitution edit", when=stamp(3))
    base.ledger()
    questions = base.only("F.2").asked("F.2")
    assert len(questions) == 1
    text = json.dumps(questions[0], ensure_ascii=False)
    assert "principle-work-001" in text and "principle-work-002" not in text
    assert "Say it plainly." in text and "Say it twice." in text
    assert counted(questions[0], 4, "decision") and counted(questions[0], 3, "observation")

    res = base.judge([answer(questions[0], "raise", "decision-lamp-1 disagrees now.")])
    assert res.returncode == 0, res.stderr
    base.publish()
    items = open_items(base.read(QUEUE))
    assert [(i["type"], i["subject"]) for i in items] == [(DRIFT, "principle-work-001")]
    assert "decision-lamp-1 disagrees now." in items[0]["text"]


def test_f2_a_later_change_does_not_lose_the_open_disagreement(base):
    three_principles(base)
    base.principle("principle-work-001", statement="Say it twice.")
    base.commit("constitution edit", when=stamp(5))
    base.ledger()
    question, = base.only("F.2").asked("F.2")
    base.judge([answer(question, "raise", "decision-lamp-1 disagrees now.")])
    base.publish()
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(4)}\n---\n\n# Lint Log\n")
    base.principle("principle-work-001", statement="Say it twice.", confidence="proven")
    base.commit("another line", when=stamp(3))
    base.ledger()
    second, = base.only("F.2").asked("F.2")
    assert "decision-lamp-1 disagrees now." in second["ask"] and "again" in second["ask"]
    base.judge([answer(second, "clear", "looked at 4, checked 2")])
    assert base.only("F.2").asked("F.2") == [], "answered in this run, asked in the same words"

def test_f2_who_loads_a_principle_is_not_what_it_says(base):
    three_principles(base)
    base.principle("principle-work-001", applies_to=["claude-code", "another-runtime"])
    base.commit("a name of a runtime", when=stamp(3))
    assert base.only("F.2").asked("F.2") == []


def test_f2_two_changed_principles_are_two_questions(base):
    three_principles(base)
    base.principle("principle-work-001", statement="Say it twice.")
    base.commit("constitution edit", when=stamp(8))
    base.principle("principle-work-003", statement="Say it kindly.")
    base.principle("principle-work-004", statement="Say it early.")      # new: there is no wording before
    base.commit("constitution edit", when=stamp(3))
    questions = base.only("F.2").asked("F.2")
    assert len(questions) == 3
    for pid, wording in (("001", "Say it twice."), ("003", "Say it kindly."), ("004", "Say it early.")):
        assert [wording in json.dumps(q, ensure_ascii=False) for q in questions
                if f"principle-work-{pid}" in json.dumps(q)] == [True], pid


def test_f2_a_rescan_the_owner_asked_for_goes_through_the_decisions(base):
    three_principles(base)
    assert base.only("F.2").asked("F.2") == []
    report = base.only("F.2", "--mode", "rescan-drift")
    for n in range(4):
        assert len(report.asked("F.2", f"decision-lamp-{n}")) == 1
    assert report.asked("F.2", "decision-lamp-4") == report.asked("F.2", "insight-lamp") == []
    assert report.asked("F.2", "principle-work-00") == []
    assert base.only("F.2", "--mode", "rescan-drift", "--mode", "days=60").asked("F.2", "decision-lamp-4")


def test_f2_a_rescan_that_went_by_the_changes_ends_when_the_marker_moves(base):
    three_principles(base)
    base.principle("principle-work-001", statement="Say it twice.")
    base.commit("constitution edit", when=stamp(3))
    base.ledger(mode=["rescan-drift"])
    questions = base.only("F.2", "--mode", "rescan-drift").asked("F.2")
    assert len(questions) == 1
    assert base.judge([answer(questions[0], "clear", "looked at 4, checked 1")]).returncode == 0
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(0)}\n---\n\n# Lint Log\n")
    report = base.only("F.2", "--mode", "rescan-drift")
    assert report.asked("F.2") == [] and report.status("F.2") == "done"


@pytest.mark.parametrize("mode", [(), ("--mode", "rescan-drift")], ids=["plain", "rescan"])
def test_f2_a_marker_moved_before_the_answer_ends_nothing(base, mode):
    three_principles(base)
    base.principle("principle-work-001", statement="Say it twice.")
    base.commit("constitution edit", when=stamp(3))
    base.ledger(mode=[m for m in mode if m != "--mode"])
    question, = base.only("F.2", *mode).asked("F.2")
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(0)}\n---\n\n# Lint Log\n")
    report = base.only("F.2", *mode)
    assert report.status("F.2") == "failed" and [q["id"] for q in report.asked("F.2")] == [question["id"]]
    assert base.judge([answer(question, "clear", "looked at 4, checked 1")]).returncode == 0
    assert base.only("F.2", *mode).status("F.2") == "done"

def test_f2_a_question_about_a_retired_principle_closes_by_itself(base):
    three_principles(base)
    base.principle("principle-work-001", statement="Say it twice.")
    base.commit("constitution edit", when=stamp(5))
    base.ledger()
    question, = base.only("F.2").asked("F.2")
    base.judge([answer(question, "raise", "decision-lamp-1 disagrees now.")])
    base.publish()
    assert [i["subject"] for i in open_items(base.read(QUEUE))] == ["principle-work-001"]
    (base.root / "0_constitution/principle/principle-work-001.md").unlink()
    base.put(LINT_LOG, f"---\nid: log-lint\nf2_last_ran_at: {stamp(4)}\n---\n\n# Lint Log\n")
    base.commit("retire it", when=stamp(3))
    base.ledger()
    assert base.only("F.2").status("F.2") in ("done", "nothing")
    base.publish()
    assert open_items(base.read(QUEUE)) == []


def test_f2_the_question_names_every_decision_that_disagrees(base):
    three_principles(base)
    base.principle("principle-work-001", statement="Say it twice.")
    base.commit("constitution edit", when=stamp(3))
    base.ledger()
    question, = base.only("F.2").asked("F.2")
    named = [f"decision-of-the-lantern-shop-number-{n}: it says the opposite" for n in range(40)]
    base.judge([answer(question, "raise", "; ".join(named))])
    base.publish()
    item, = open_items(base.read(QUEUE))
    assert [one for one in named if one not in item["text"]] == []

def drifting(tmp_path: Path, changed_: bool) -> LintBase:
    """An origin whose last commit is not about principles; `changed_`: the one before it is."""
    origin = LintBase(tmp_path / "origin").skeleton()
    three_principles(origin)
    if changed_:
        origin.principle("principle-work-002", statement="Say it twice.")
        origin.commit("constitution edit", when=stamp(10))
    origin.note("заметка-after")
    origin.commit("a note", when=stamp(3))
    return origin


def is_shallow(clone: LintBase) -> bool:
    return git(clone.repo, "rev-parse", "--is-shallow-repository") == "true"


@pytest.mark.parametrize("changed_", [False, True], ids=["none-changed", "changed-before-the-boundary"])
@pytest.mark.parametrize("gate_first", [False, True], ids=["run", "gate-first"])
def test_f2_a_shallow_clone_gets_its_history_before_it_is_read(tmp_path, gate_first, changed_):
    clone = shallow(drifting(tmp_path, changed_), tmp_path)
    if gate_first:
        owed, why = lint_scans_rules.due("F.2", clone.root)
        assert owed is changed_ and bool(why) is not changed_
        assert not is_shallow(clone)
    report = clone.only("F.2", "--fix")
    assert not is_shallow(clone)
    asked = report.asked("F.2")
    if changed_:
        assert len(asked) == 1 and "principle-work-002" in json.dumps(asked[0])
        assert "Say it plainly." in json.dumps(asked[0]) and "Say it twice." in json.dumps(asked[0])
    else:
        assert asked == [] and report.status("F.2") == "not-applicable"


def test_f2_and_a15_share_one_deepened_history(tmp_path):
    clone = shallow(drifting(tmp_path, True), tmp_path)
    report = clone.run("--only", "F.2,A.15", "--fix")
    assert not is_shallow(clone)
    assert len(report.asked("F.2")) == 1
    assert report.status("A.15") not in (None, "failed"), report.results["A.15"]


@pytest.mark.parametrize("gate_first", [False, True], ids=["run", "gate-first"])
def test_f2_without_its_origin_is_due_and_failed_with_the_reason(tmp_path, gate_first):
    origin = drifting(tmp_path, True)
    clone = shallow(origin, tmp_path)
    origin.repo.rename(tmp_path / "moved-away")
    refused = subprocess.run(["git", "fetch", "--unshallow"], cwd=str(clone.repo), env=clean_env(),
                             capture_output=True, text=True, encoding="utf-8")
    assert refused.returncode != 0
    if gate_first:
        assert lint_scans_rules.due("F.2", clone.root)[0] is True
    report = clone.only("F.2", "--fix")
    assert report.status("F.2") == "failed" and report.raised("F.2") == []
    reasons = [line.strip() for line in refused.stderr.splitlines() if len(line.strip()) > 15]
    assert any(reason in report.results["F.2"]["detail"] for reason in reasons), report.results["F.2"]


def test_a_history_that_cannot_be_fetched_is_tried_once_in_a_run(tmp_path, monkeypatch):
    origin = drifting(tmp_path, True)
    clone = shallow(origin, tmp_path)
    origin.repo.rename(tmp_path / "moved-away")
    base = lint_scans_base.Base(clone.root)
    tried, real = [], lint_scans_base.run_git
    monkeypatch.setattr(lint_scans_base, "run_git", lambda root, *args, **kw: (
        tried.append(args) if args[0] == "fetch" else None, real(root, *args, **kw))[1])
    first = base.deepen()
    assert first and base.deepen() == first
    assert len(tried) == 1

def test_f2_a_full_history_needs_no_origin(tmp_path):
    base = drifting(tmp_path, False)
    git(base.repo, "remote", "add", "origin", str(tmp_path / "there-is-no-origin"))
    assert lint_scans_rules.due("F.2", base.root)[0] is False
    assert base.only("F.2", "--fix").status("F.2") == "not-applicable"


def test_f2_a_dry_run_fetches_nothing(tmp_path):
    clone = shallow(drifting(tmp_path, True), tmp_path)
    assert lint_scans_rules.due("F.2", clone.root, ("dry-run",))[0] is False
    assert clone.only("F.2", "--mode", "dry-run").status("F.2") == "not-applicable"
    assert is_shallow(clone)


def test_f6_ten_and_a_placeholder_are_not_eleven(base):
    for n in range(1, 11):
        base.principle(f"axiom-ethics-{n:03d}", core=True)
    base.principle("axiom-ethics-011", core=True, status="placeholder")
    assert base.only("F.6").raised("F.6") == []
    base.principle("axiom-ethics-012", core=True)
    assert len(base.only("F.6").found("F.6", cls="core-bloat")) == 1


# --- G -----------------------------------------------------------------------

def registry(section: str, columns: str, *rows: str) -> str:
    rule = "|---" * len(columns.split("|")) + "|"
    return f"# Registry\n\n{section}\n\n| {columns} |\n{rule}\n" + "".join(f"| {r} |\n" for r in rows)


@pytest.mark.parametrize("rel,section,columns,row", [
    ("1_projects/PROJECTS.md", "## Archived Projects",
     "ID | Name | Description | Folder | Scope | Status | Archived | Reason",
     "shed | Shed | A shed | shed | side | archived | {when} | {reason}"),
    ("1_projects/PROJECTS.md", "## Retired Identifiers", "Old ID | Kind | Successor | Date | Reason",
     "shed | rename | barn | {when} | {reason}"),
    ("_system/registries/AGENT_LENSES.md", "## Paused/Archived Lenses",
     "ID | Name | Type | Input | Cadence | Self-history | Status | Paused | Reason",
     "shed | Shed | t | records | weekly | no | paused | {when} | {reason}"),
])
def test_g2_every_dated_registry_asks_for_a_reason(base, rel, section, columns, row):
    def put_row(reason: str, when: str) -> None:
        base.put(rel, registry(section, columns, row.format(when=when, reason=reason)))

    for empty in ("", "-", "_(empty)_"):
        put_row(empty, day(3))
        assert base.only("G.2").found("G.2", "shed", "archive-reason-missing"), repr(empty)
    put_row("No longer used", day(3))
    assert base.only("G.2").found("G.2") == []
    put_row("", "2026-05-03")
    assert base.only("G.2").found("G.2") == []


def test_g2_rows_of_an_undated_table_are_counted_not_reported(base):
    """`Last` is the last mention of a person, not the day the row was retired."""
    base.put("_system/registries/SOURCES.md", registry(
        "## Deprecated Sources",
        "ID | Inbox Path | Family | Layout | Default Domain | Skip Subdirs | Description | Status | Reason",
        "old-recorder | in/a | voice | flat | work | | Old | deprecated |",
        "older-recorder | in/b | voice | flat | work | | Older | deprecated |"))
    base.put("3_resources/people/PEOPLE.md", registry(
        "## Stale People", "ID | Name | Role | Org | Profile | Mentions | Last | Reason",
        f"vera-sample | Vera | | | | 2 | {day(3)} |"))
    report = base.only("G.2")
    assert report.found("G.2") == [] and report.status("G.2") in ("done", "nothing")
    assert re.search(r"(?<!\d)3(?!\d)", report.results["G.2"]["detail"])


def test_g2_the_placeholder_of_an_empty_table_is_not_an_entry(base):
    head = ("# Project Registry\n\n## Archived Projects\n\n| ID | Name | Status | Archived | Reason |\n"
            "|---|---|---|---|---|\n")
    rel = "1_projects/PROJECTS.md"
    for row in ("| _(empty)_ | | | | |\n", "| _(empty)_ | — | — | — | — |\n",
                f"| _(empty)_ | | | {day(3)} | |\n"):
        base.put(rel, head + row)
        assert base.only("G.2").found("G.2") == [], row
    base.put(rel, head + f"| _(empty)_ | — | — | — | — |\n| shed | Shed | archived | {day(3)} | |\n")
    found = base.only("G.2").found("G.2", cls="archive-reason-missing")
    assert len(found) == 1 and "shed" in json.dumps(found[0])


@pytest.mark.parametrize("heading", ["## Stale", "## Stale — кандидаты на архивацию"])
def test_g3_only_a_new_named_task_without_a_reason(base, heading):
    text = f"# Tasks\n\n## Action\n\n{heading}\n\n- [ ] Long here ^task-old\n"
    base.put("_system/TASKS.md", text)
    base.commit("yesterday")
    base.put("_system/TASKS.md", text + "- [ ] Sand the bench ^task-silent\n- [ ] A bullet with no name\n"
                                        "- [ ] Paint it ^task-told *(the shed was sold)*\n")
    base.commit("today")
    found = base.only("G.3").found("G.3", cls="archive-reason-missing")
    assert len(found) == 1 and "task-silent" in json.dumps(found[0])


@pytest.mark.parametrize("ending", ["reason", "leaves", "done"])
def test_g3_a_reported_task_stays_until_it_is_settled(base, ending):
    head, old = "# Tasks\n\n## Action\n\n", "\n## Stale\n\n- [ ] Long here ^task-old\n"
    silent, second = "- [ ] Sand the bench ^task-silent\n", "- [ ] Oil the door ^task-second\n"

    def night(text: str) -> list:
        base.put("_system/TASKS.md", text)
        base.commit("another day")
        base.night("--only", "G.2,G.3,G.4")
        items = open_items(base.read(QUEUE), "archive-reason-missing")
        assert len(items) <= 1
        return [t for t in ("task-old", "task-silent", "task-second") if items and t in items[0]["text"]]

    assert night(head + old) == []
    assert night(head + old + silent) == ["task-silent"]
    for n in range(3):
        base.note(f"another-day-{n}")
        assert night(head + old + silent) == ["task-silent"]
    assert night(head + old + silent + second) == ["task-silent", "task-second"]
    settled = {"reason": head + old + silent.replace("\n", " *(the bench was sold)*\n") + second,
               "leaves": head + silent + old + second, "done": head + old + second}[ending]
    assert night(settled) == ["task-second"]
    assert night(head + old) == []


@pytest.mark.parametrize("action,rationale,asked", [
    ("person-dismiss", None, True), ("person-dismiss (one_off)", "", True),
    ("person-dismiss", "one_off", False), ("person-attach", None, False)])
def test_g4_a_person_dismissed_without_a_reason(base, action, rationale, asked):
    base.put(QUEUE, queue_text(resolved=resolved_text("person-cluster", "somebody-named-twice", action=action,
                                                      ago=2, rationale=rationale)))
    found = base.only("G.4").found("G.4", cls="archive-reason-missing")
    assert ["somebody-named-twice" in json.dumps(f) for f in found] == [True] * asked


def test_g4_shares_the_question_of_g2(base):
    base.threads(resolved=thread_text("thread-silent", since=90, extra=f"**Resolved-date:** {day(5)}\n"))
    base.night("--only", "G.2,G.3,G.4")
    assert [i["subject"] for i in open_items(base.read(QUEUE), "archive-reason-missing")] == ["lint-g.2"]


# --- C.2: the people step, looked at from outside --------------------------------

def people(base: LintBase, *names: str, proposed: bool = False, cap: int = 50):
    """Open mentions of `names`; `proposed` gives the model a question about each."""
    policy = f"people:\n  create: auto\n  attach_context: auto\n  historical: all\n  queue_open_max: {cap}\n"
    found = [cluster_occurrence(name, n, f"2026-05-{n % 28 + 1:02d}") for n, name in enumerate(names, 1)]
    b = base_with(str(base.root), found, policy=policy)
    b.set_journal(legacy_creates() + [legacy_proposal(o["candidate_id"]) for o in found if proposed])
    return b


def judge_portion(b) -> int:
    asked = scan_plan(b)["judge"]
    code, out = judge_people(b, *[(e["anchor"], e["person"], "unknown") for e in asked])
    assert code == 0, out
    return len(asked)


def write_portion(b) -> int:
    """The step's own end: every anchor the queue plan names gets its item."""
    _, plan = b.core("queue-plan", "--json")
    texts = {"suggested_action": "person-dismiss", "proposal": "person-dismiss", "evidence": ["One mention."],
             "competitors": [], "context": "Met once.", "dismiss_reason": "one_off"}
    code, out = render_queue(b, {anchor: texts for anchor in plan["render"]}, date=day(0))
    assert code == 0, out
    return len(plan["render"])


def test_c2_waits_for_the_people_step_and_never_does_it(base):
    b = people(base, "Саша", "Саша", proposed=True)
    base.ledger()
    before = tree(base.root)
    report = base.only("C.2", "--fix")
    assert report.status("C.2") == "failed" and report.results["C.2"]["detail"]
    assert report.asked("C.2") == []                       # the core asks, not this program
    assert changed(before, tree(base.root)) == set()
    assert judge_portion(b) == 2
    assert base.only("C.2").status("C.2") == "failed"      # judged, but not in the queue yet
    assert write_portion(b) == 1
    assert base.only("C.2").status("C.2") == "done"
    assert base.ledger_status("C.2") == "done"


def test_c2_a_person_ready_to_be_created_is_unfinished_work(base):
    b = people(base)
    b.set_buffer([person_ready(n, "Селезнёв") for n in (1, 2)])
    b.core("link-mechanical", "--lock", "lint", "--by", "lint")
    write_portion(b)       # nothing is left to write into the queue, only to create
    assert scan_plan(b)["create"] and not scan_plan(b)["judge"]
    base.ledger()
    before = tree(base.root)
    assert base.only("C.2", "--fix").status("C.2") == "failed"
    assert changed(before, tree(base.root)) == set()


def test_c2_what_the_queue_has_no_room_for_is_counted(base):
    b = people(base, "Глеб", "Пров", "Фока", cap=1)
    base.ledger()
    assert base.only("C.2").status("C.2") == "failed"
    assert write_portion(b) == 1
    report = base.only("C.2")
    assert report.status("C.2") == "done"
    assert re.search(r"(?<!\d)2(?!\d)", report.results["C.2"]["detail"])


def test_c2_what_the_nightly_cap_leaves_for_tomorrow_is_counted(base):
    b = people(base, *["Саша"] * (people_lib.JUDGE_MAX + 5), proposed=True)
    base.ledger()
    assert base.only("C.2").status("C.2") == "failed"
    assert judge_portion(b) == people_lib.JUDGE_MAX
    write_portion(b)
    report = base.only("C.2")
    assert report.status("C.2") == "done", report.results["C.2"]
    assert re.search(r"(?<!\d)5(?!\d)", report.results["C.2"]["detail"])


# --- a helper that breaks ------------------------------------------------------

def test_a_broken_helper_is_failed_and_says_why(tmp_path):
    base = LintBase(tmp_path)
    base.program = engine_copy(base.repo, base.root.name)
    base.skeleton()
    base.hub("hub-lamps", hub_kind="galaxy")
    sound = base.only("A.9", root=None)      # the base is found without being named
    assert sound.status("A.9") != "failed" and sound.found("A.9", "hub-lamps")
    base.put("_system/scripts/lint_hub_integrity.py",
             "import sys\nprint('starting', file=sys.stderr)\nsys.exit('the lamp went out')\n")
    report = base.only("A.9", root=None)
    assert report.status("A.9") == "failed"
    assert "the lamp went out" in json.dumps(report.results["A.9"], ensure_ascii=False)
    assert report.found("A.9") == []


def test_f8_without_its_authority_file_is_failed(base):
    base.principle("principle-work-001", cognitive_axes=["risk-appetite"])
    assert base.only("F.8").status("F.8") in ("done", "nothing")
    (base.root / "_system/registries/lenses/cognitive-model/prompt.md").unlink()
    assert base.only("F.8").status("F.8") == "failed"


def test_h_without_schemas_is_failed(base):
    assert base.only("H.1").status("H.1") in ("done", "nothing")
    shutil.rmtree(str(base.root / "_system/docs/manifest-schema"))
    assert base.only("H.1").status("H.1") == "failed"


# --- the ledger ----------------------------------------------------------------

def test_a_full_run_leaves_its_results_in_the_ledger(tmp_path):
    base = build_clean(tmp_path)
    base.ledger(mode=["weekly"])
    report = base.run("--fix", "--mode", "weekly")
    for scan in PROSE_SCANS:
        if report.status(scan) is not None:
            assert base.ledger_status(scan) == report.status(scan), scan
    assert base.ledger_status("A.1") in ("done", "nothing")
    assert base.ledger_status("A.15") in ("done", "nothing")


def test_manifest_stats_tell_executed_from_deferred(base):
    at = stamp(0)
    base.ledger(owed=["A.1", "A.3", "A.15", "D.1", "F.4", "H.1"], results={
        "A.1": {"status": "done", "items": {}, "detail": "", "at": at},
        "A.3": {"status": "nothing", "items": {}, "detail": "", "at": at},
        "H.1": {"status": "degraded", "items": {}, "detail": "no jsonschema", "at": at},
        "A.15": {"status": "failed", "items": {}, "detail": "origin refused the fetch", "at": at},
        "F.4": {"status": "not-applicable", "items": {}, "detail": "not the first day of the month", "at": at}})
    res = base.cli("manifest-stats")
    assert res.returncode == 0, res.stderr
    stats = json.loads(res.stdout)
    executed, deferred = set(stats["scans_executed"]), set(stats["scans_deferred"])
    assert {"A.1", "A.3", "H.1"} <= executed and {"A.15", "F.4", "D.1"} <= deferred
    assert not executed & deferred
    reasons = stats["scans_deferred_reasons"]
    assert set(reasons) == deferred and all(reasons.values())
    assert "origin refused the fetch" in str(reasons["A.15"])
    assert "not the first day of the month" in str(reasons["F.4"])


# --- publish ---------------------------------------------------------------------

def broken_links(base: LintBase, count: int) -> list:
    """`count` notes with one dead link each, the first the oldest."""
    tokens = []
    for n in range(count):
        token = f"gone-lamp-{n:02d}"
        base.note(f"{day(count - n).replace('-', '')}-insight-x{n:02d}", ago=count - n,
                  body=f"{INJECTION} [[{token}]]\n")
        tokens.append(token)
    return tokens


def test_publish_asks_one_question_per_class(tmp_path):
    base = build_defects(tmp_path)
    base.night()
    text = base.read(QUEUE)
    for kind in (UNRESOLVABLE, "frontmatter-unfixable-schema", "orphan-file", "orphan-note",
                 "principle-stale", "archive-note-missing", "archive-reason-missing", "applied-pending",
                 "orphan-clarification-escalate"):
        assert len(open_items(text, kind)) == 1, kind
        assert open_items(text, kind)[0]["subject"].startswith("lint-")
    assert "a question long open" in text and INJECTION not in text


@pytest.mark.parametrize("scan,kind,plant", [
    ("A.1", UNRESOLVABLE, lambda b: broken_links(b, 1)),
    ("A.1", "link-broken-2plus-candidates", lambda b: (
        b.note("two-faces"), b.note("Two-Faces", "3_resources/lamps"), b.note("l", body="[[TWO-FACES]]\n"))),
    ("A.2", "frontmatter-fence-misplaced", lambda b: b.put(
        "2_areas/x.md", "---\nid: x\n## Evidence Trail\n\n---\n\ntext\n---\n\nbody\n")),
    ("A.5", "orphan-file", lambda b: b.record("20260901-meeting-x")),
    ("F.1", "principle-stale", lambda b: b.principle("principle-work-001", reviewed=200)),
])
def test_an_aggregate_is_named_after_its_check(base, scan, kind, plant):
    plant(base)
    base.night("--only", scan)
    assert [i["subject"] for i in open_items(base.read(QUEUE), kind)] == [f"lint-{scan.lower()}"]


def test_the_owner_sees_threads_judged_stale_or_unclear(base):
    base.threads("".join(thread_text(f"thread-{n}", since=20) for n in ("cold", "warm", "misty")))
    base.ledger()
    asked = {n: base.only("B.1").asked("B.1", f"thread-{n}")[0] for n in ("cold", "warm", "misty")}
    res = base.judge([answer(asked["cold"], "stale", "Nobody has written since the spring."),
                      answer(asked["warm"], "active", "Discussed at the last meeting."),
                      answer(asked["misty"], "unknown", "One mention, of another lamp perhaps.")])
    assert res.returncode == 0, res.stderr
    assert base.ledger_status("B.1") == "done"
    base.publish()
    items = open_items(base.read(QUEUE), "thread-stale-warn")
    assert [i["subject"] for i in items] == ["lint-b.1"]
    assert "thread-cold" in items[0]["text"] and "thread-misty" in items[0]["text"]
    assert "thread-warm" not in items[0]["text"]


def test_the_owner_sees_a_hub_the_model_raised(base):
    for hub in ("hub-raised", "hub-cleared"):
        base.hub(hub, ago=100, body="[[new-a]] [[new-b]]\n")
    for nid in ("new-a", "new-b"):
        base.note(nid, ago=1)
    base.ledger()
    report = base.only("D.4")
    res = base.judge([answer(report.asked("D.4", "hub-raised")[0], "raise", "The synthesis names neither note."),
                      answer(report.asked("D.4", "hub-cleared")[0], "clear", "The synthesis already says it.")])
    assert res.returncode == 0, res.stderr
    base.publish()
    items = open_items(base.read(QUEUE), "hub-stale-vs-material")
    assert [i["subject"] for i in items] == ["lint-d.4"]
    assert "hub-raised" in items[0]["text"] and "hub-cleared" not in items[0]["text"]


def test_a_second_look_at_one_check_keeps_the_others_findings(base):
    broken_links(base, 1)
    base.record("20260910-meeting-nobody-points-here")
    base.ledger()
    base.only("A.1")
    base.only("A.5")
    base.publish()
    text = base.read(QUEUE)
    assert open_items(text, UNRESOLVABLE) and open_items(text, "orphan-file")


def test_findings_belong_to_the_run_that_made_them(base):
    broken_links(base, 1)
    base.ledger()
    base.only("A.1")
    home = (base.repo / LEDGER_REL).parent / "lint" / base.run_id / "scans.json"
    assert "gone-lamp-00" in home.read_text(encoding="utf-8")
    base.ledger()          # the next night, before its own checks ran
    base.publish()
    assert open_items(base.read(QUEUE)) == []


def test_archive_reasons_close_only_when_all_three_checks_looked(base):
    projects = "1_projects/PROJECTS.md"
    columns = "ID | Name | Status | Archived | Reason"
    base.put(projects, registry("## Archived Projects", columns, f"shed | Shed | archived | {day(3)} |"))
    base.night("--only", "G.2,G.3,G.4")
    assert [i["subject"] for i in open_items(base.read(QUEUE), "archive-reason-missing")] == ["lint-g.2"]
    base.put(projects, registry("## Archived Projects", columns, f"shed | Shed | archived | {day(3)} | Sold"))
    base.night("--only", "G.2")
    assert len(open_items(base.read(QUEUE), "archive-reason-missing")) == 1
    base.night("--only", "G.2,G.3,G.4")
    assert open_items(base.read(QUEUE), "archive-reason-missing") == []


def test_publish_twice_changes_nothing(tmp_path):
    base = build_defects(tmp_path)
    base.night()
    once = base.read(QUEUE), base.read(ARCHIVE)
    assert open_items(once[0], UNRESOLVABLE)
    base.publish()
    base.night()
    assert (base.read(QUEUE), base.read(ARCHIVE)) == once


def test_a_published_question_follows_the_queue_format(base):
    broken_links(base, 2)
    base.night("--only", "A.1")
    item = open_items(base.read(QUEUE), UNRESOLVABLE)[0]["text"]
    for field in ("Type", "Subject", "Source", "Suggested action", "Confidence tier", "Context"):
        assert re.search(rf"^\*\*{field}:\*\* *\S", item, re.M), field
    rules = CLARIFICATIONS_DOC.read_text(encoding="utf-8")
    table = rules.split("\n## Resolution-action vocabulary\n", 1)[1].split("\n## ")[0]
    verbs = set(re.findall(r"^\| `([a-z-]+)`", table, re.M))
    action = re.search(r"^\*\*Suggested action:\*\* *`?([a-z-]+)", item, re.M).group(1)
    assert "dismiss" in verbs and action in verbs


def test_an_aggregate_lists_the_twenty_newest_and_counts_the_rest(base):
    tokens = broken_links(base, 23)
    base.night("--only", "A.1")
    item = open_items(base.read(QUEUE), UNRESOLVABLE)[0]["text"]
    listed = [t for t in tokens if t in item]
    assert listed == tokens[3:]
    assert item.index(tokens[-1]) < item.index(tokens[3])
    assert re.search(r"(?<!\d)3(?!\d)", re.sub(r"\d{4}-?\d{2}-?\d{2}", "", item))
    assert "lint_scans.py show" in item and UNRESOLVABLE in item
    shown = base.cli("show", UNRESOLVABLE).stdout
    assert [t for t in tokens if t not in shown] == []


def test_an_aggregate_of_twenty_leaves_nobody_out(base):
    tokens = broken_links(base, 20)
    base.night("--only", "A.1")
    item = open_items(base.read(QUEUE), UNRESOLVABLE)[0]["text"]
    assert [t for t in tokens if t not in item] == []


def finding_of(report: Report, token: str) -> dict:
    return report.found("A.1", token, UNRESOLVABLE)[0]


def test_a_subject_already_open_is_not_listed_again(base):
    tokens = broken_links(base, 3)
    asked = finding_of(base.only("A.1"), tokens[1])
    own = item_text(UNRESOLVABLE, asked["subject"], ago=2, extra="**Note:** my own words\n")
    base.put(QUEUE, queue_text(own))
    base.night("--only", "A.1")
    text = base.read(QUEUE)
    assert own in text
    rest = [i for i in open_items(text, UNRESOLVABLE) if "my own words" not in i["text"]]
    assert len(rest) == 1
    assert [t for t in tokens if t in rest[0]["text"]] == [tokens[0], tokens[2]]


@pytest.mark.parametrize("home", [QUEUE, ARCHIVE])
@pytest.mark.parametrize("until,listed", [("2099-01-01", False), ("2026-01-01", True)])
def test_a_suppressed_subject_waits_for_its_date(base, until, listed, home):
    tokens = broken_links(base, 3)
    hushed = finding_of(base.only("A.1"), tokens[1])
    base.put(home, queue_text(resolved=resolved_text(
        UNRESOLVABLE, hushed["subject"], action="suppress-until",
        payload=f'date: {until}, reason: "later"')))
    base.night("--only", "A.1")
    item = open_items(base.read(QUEUE), UNRESOLVABLE)[0]["text"]
    assert tokens[0] in item and tokens[2] in item
    assert (tokens[1] in item) is listed


@pytest.mark.parametrize("home", [QUEUE, ARCHIVE])
@pytest.mark.parametrize("until,raised", [("2099-01-01", False), ("2026-01-01", True)])
def test_a_whole_class_can_be_put_off(base, until, raised, home):
    broken_links(base, 2)
    base.record("20260910-meeting-nobody-points-here")
    base.put(home, queue_text(resolved=resolved_text(
        UNRESOLVABLE, "lint-a.1", action="suppress-until", payload=f'date: {until}, reason: "later"')))
    base.night("--only", "A.1,A.5")
    text = base.read(QUEUE)
    assert len(open_items(text, UNRESOLVABLE)) == (1 if raised else 0)
    assert len(open_items(text, "orphan-file")) == 1   # the owner put off one class, not the lint


def test_a_refresh_keeps_what_the_owner_wrote_and_the_last_repair_closes(base):
    tokens = broken_links(base, 2)
    base.night("--only", "A.1")
    own = "Спросить Веру про лампу -- [[gone]]   \n\tвторая строка\n"
    marker = "<!-- standing:end -->\n"
    item = open_items(base.read(QUEUE), UNRESOLVABLE)[0]["text"]
    assert item.count(marker) == 1
    base.put(QUEUE, base.read(QUEUE).replace(item, item.replace(marker, marker + own)))

    base.note(tokens[0])
    base.night("--only", "A.1")
    item = open_items(base.read(QUEUE), UNRESOLVABLE)
    assert len(item) == 1 and own in item[0]["text"] + "\n"
    assert tokens[1] in item[0]["text"] and tokens[0] not in item[0]["text"]

    base.note(tokens[1])
    base.night("--only", "A.1")
    assert open_items(base.read(QUEUE), UNRESOLVABLE) == []
    archived = [i for i in queue_items(base.read(ARCHIVE)) if i["type"] == UNRESOLVABLE]
    assert len(archived) == 1 and own in archived[0]["text"] + "\n"
    assert re.search(r"^\*\*Rationale:\*\* *\S", archived[0]["text"], re.M)
    closed = base.read(QUEUE), base.read(ARCHIVE)
    base.night("--only", "A.1")
    assert (base.read(QUEUE), base.read(ARCHIVE)) == closed


def advised(text: str) -> list:
    return re.findall(r"python3 (\S+?\.py)\b", text)


@pytest.mark.parametrize("name", ["notes-base", "мои заметки"])
def test_the_programs_an_answer_names_are_there(tmp_path, name):
    """The skills work inside the base, so that is where a printed command has to run."""
    base = LintBase(tmp_path, name).skeleton()
    base.program = engine_copy(base.repo, name)
    broken_links(base, 22)
    base.commit()
    refused = base.cli("show", UNRESOLVABLE)
    assert refused.returncode != 0
    begin = [p for p in advised(refused.stdout + refused.stderr) if p.endswith("run_steps.py")]
    assert begin and all((base.root / p).is_file() for p in begin)
    opened = subprocess.run([sys.executable, begin[0], "begin", "lint"], cwd=str(base.root), env=clean_env(),
                            capture_output=True, text=True, encoding="utf-8")
    assert opened.returncode == 0, opened.stdout + opened.stderr
    printed = base.cli("run", "--only", "A.1")
    assert printed.returncode == 0
    base.publish()
    item = open_items(base.read(QUEUE), UNRESOLVABLE)[0]["text"]
    assert advised(item)
    for path in advised(item + printed.stdout):
        assert (base.root / path).is_file(), path
    assert base.cli("show", UNRESOLVABLE).stdout.count("gone-lamp-") >= 22


def test_a_class_that_was_not_looked_at_is_not_closed(base):
    broken_links(base, 2)
    base.record("20260910-meeting-nobody-points-here")
    base.night("--only", "A.5")
    was = open_items(base.read(QUEUE), "orphan-file")
    assert len(was) == 1
    base.night("--only", "A.1")
    assert open_items(base.read(QUEUE), "orphan-file") == was


# --- size --------------------------------------------------------------------------

def test_two_thousand_notes_are_read_within_a_minute_and_a_half(base):
    """Forty themes of fifty notes: about 49 thousand pairs share two tags. In each
    theme three notes tell the same thing, which makes 120 candidates."""
    letters = random.Random(7)
    for n in range(2000):
        theme = n % 40
        title = " ".join("".join(letters.choices("abcdefghijklmnopqrstuvwxyz", k=9)) for _ in range(3))
        body = partly(n, 60, 20, text=9000 + theme) if n < 120 else lamp_body(n)
        base.note(f"big-{n:04d}", f"2_areas/theme-{theme:02d}", title=f'"{title}"',
                  tags=[f"topic/t{theme}", f"room/r{theme}"], body=body + f"[[big-{(n + 1) % 2000:04d}]]\n")
    base.commit()
    started = time.monotonic()
    report = base.run(timeout=300)
    assert time.monotonic() - started < 90
    assert report.found("A.1") == [] and report.found("D.3") == []
    asked = report.asked("D.1")
    assert len(asked) == 25 and report.remaining("D.1") == 120 - 25
    assert all(int(n) < 120 for q in asked for n in re.findall(r"big-(\d{4})", json.dumps(q)))
