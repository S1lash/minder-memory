"""Lint A.2 gives an older person profile its `layer`, `created` and `modified`.

A creation date is taken from the decision journal, else from the first commit of
the file; with neither it is reported and never guessed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.lint_scans_fixtures import LintBase, day, git, stamp  # type: ignore

PID = "tarin-quill"
REL = f"3_resources/people/{PID}.md"
JOURNAL = "_system/state/people-resolutions.jsonl"


def profile(extra: str = "", pid: str = PID) -> str:
    return (f"---\nid: {pid}\nname: \"Tarin Quill\"\naliases: []\norigin: personal\naudience_tags: []\n"
            f"is_sensitive: false\ntags:\n  - person/{pid}\n{extra}---\n\n# Tarin Quill\n\n## Контекст\n\nGardens.\n")


def journal_create(base: LintBase, ts: str, pid: str = PID) -> None:
    rel = f"3_resources/people/{pid}.md"
    row = {"schema": 1, "decision_id": "d-" + pid, "ts": ts, "candidate_id": None, "action": "create",
           "target": pid, "basis": "owner", "by": "resolve", "policy": None, "reason": None,
           "name_full_key": None, "role_conflict": None, "evidence": None, "reverses": None, "gate": None,
           "edits": [{"kind": "profile-create", "path": rel, "sha256": "0" * 64, "content": profile(pid=pid)}]}
    base.put(JOURNAL, json.dumps(row, ensure_ascii=False) + "\n")


def fields(text: str) -> dict:
    head = text.replace("\r\n", "\n").split("\n---", 1)[0]
    return dict(line.split(": ", 1) for line in head.split("\n") if ": " in line and not line.startswith(" "))


@pytest.fixture
def base(tmp_path):
    return LintBase(tmp_path).skeleton()


def test_the_date_comes_from_the_journal_not_from_git(base):
    base.put(REL, profile())
    journal_create(base, "2026-03-04T23:30:00Z")
    base.commit("people", when="2026-05-05T12:00:00Z")
    base.only("A.2", "--fix")
    got = fields(base.read(REL))
    assert (got["layer"], got["created"], got["modified"]) == ("person", "2026-03-04", "2026-03-04")
    assert base.read(REL).endswith("## Контекст\n\nGardens.\n")


def test_without_a_journal_line_the_first_commit_dates_the_profile(base):
    base.put(REL, profile())
    journal_create(base, "2026-03-04T12:00:00Z", pid="ruta-vale")
    base.commit("born", when="2026-04-02T12:00:00Z")
    base.put(REL, profile() + "\nA later line.\n")
    base.commit("edited", when="2026-06-06T12:00:00Z")
    base.only("A.2", "--fix")
    got = fields(base.read(REL))
    assert (got["created"], got["modified"]) == ("2026-04-02", "2026-04-02")


def test_a_profile_nothing_can_date_is_reported_and_not_guessed(base):
    base.commit("base")
    base.put(REL, profile())                    # never committed, no journal line
    report = base.only("A.2", "--fix")
    got = fields(base.read(REL))
    assert "created" not in got and "modified" not in got, got
    assert got["layer"] == "person"
    assert report.found("A.2", PID), report.findings


def test_without_fix_the_dates_are_offered_and_nothing_is_written(base):
    base.put(REL, profile())
    journal_create(base, "2026-03-04T12:00:00Z")
    base.commit("born")
    before = base.read(REL)
    report = base.only("A.2")
    assert base.read(REL) == before
    assert report.found("A.2", "2026-03-04"), report.findings


@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_a_profile_that_has_the_fields_stays_byte_identical(base, eol):
    text = profile(f"layer: person\ncreated: 2026-01-09\nmodified: {day(3)}\n").replace("\n", eol)
    base.put(REL, text)
    journal_create(base, "2026-03-04T12:00:00Z")
    base.commit("born")
    base.only("A.2", "--fix")
    assert (base.root / REL).read_bytes() == text.encode("utf-8")


def test_a_crlf_profile_stays_crlf(base):
    base.put(REL, profile().replace("\n", "\r\n"))
    journal_create(base, "2026-03-04T12:00:00Z")
    base.commit("born")
    base.only("A.2", "--fix")
    raw = (base.root / REL).read_bytes()
    assert b"created: 2026-03-04\r\n" in raw and b"modified: 2026-03-04\r\n" in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")


def _shallow(origin: LintBase, tmp_path: Path, depth: int) -> LintBase:
    target = tmp_path / "shallow"
    git(tmp_path, "clone", "-q", "--depth", str(depth), origin.repo.resolve().as_uri(), str(target))
    assert git(target, "rev-parse", "--is-shallow-repository") == "true"
    git(target, "remote", "remove", "origin")          # nothing to deepen from
    clone = LintBase.__new__(LintBase)
    clone.repo, clone.root, clone.program = target, target / origin.root.name, origin.program
    return clone


def test_a_shallow_clone_that_does_not_reach_the_birth_reports_it(tmp_path):
    origin = LintBase(tmp_path / "there").skeleton()
    origin.put(REL, profile())
    origin.commit("born", when=stamp(24 * 90))
    origin.commit("later", when=stamp(48))
    origin.commit("latest", when=stamp(24))
    clone = _shallow(origin, tmp_path, 2)
    report = clone.only("A.2", "--fix")
    assert "created" not in fields(clone.read(REL)), "the boundary commit's day is not the birthday"
    assert report.found("A.2", PID), report.findings


def test_a_shallow_clone_that_reaches_the_birth_dates_the_profile(tmp_path):
    origin = LintBase(tmp_path / "there").skeleton()
    origin.commit("base", when="2026-02-01T12:00:00Z")
    origin.commit("more", when="2026-03-01T12:00:00Z")
    origin.put(REL, profile())
    origin.commit("born", when="2026-04-02T12:00:00Z")
    clone = _shallow(origin, tmp_path, 2)
    clone.only("A.2", "--fix")
    assert fields(clone.read(REL)).get("created") == "2026-04-02"
