"""Which lens outputs the resolver looks at (lens_hints.py)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import lens_hints as lh
import pytest

NOW = datetime(2026, 3, 20, 3, 0, tzinfo=timezone.utc)
HINT = """
## Action Hints

- type: wikilink_add
  params:
    note_a: 2_areas/{a}.md
    note_b: 2_areas/pumps.md
  confidence: high
  brief_reasoning: Both speak of the same pump.
"""


def output(base, lens, day, run_at=None, hint_to=None):
    path = base / "_system/agent-lens" / lens / f"{day}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = f"run_at: {run_at}\n" if run_at else ""
    path.write_text(f"---\nid: {lens}\n{stamp}---\n\nText.\n" + (HINT.format(a=hint_to) if hint_to else ""),
                    encoding="utf-8")
    return path


def names(base, now=NOW):
    return [f"{path.parent.name}/{path.stem}" for path, _ in lh.fresh(base, now)]


@pytest.fixture
def base(tmp_path):
    (tmp_path / "2_areas").mkdir()
    for name in ("pumps", "valves"):
        (tmp_path / f"2_areas/{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    return tmp_path


def marker(base, text):
    path = base / lh.MARKER_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_a_fresh_clone_does_not_make_old_outputs_new(base):
    marker(base, "2026-03-19T03:00:00Z\n")
    output(base, "quiet", "2025-11-02", "2025-11-02T01:00:00Z", "valves")
    output(base, "quiet", "2026-03-19", "2026-03-19T02:00:00Z")
    for path in (base / lh.OUTPUTS_REL).glob("*/*.md"):
        os.utime(path, (NOW.timestamp(), NOW.timestamp()))
    assert names(base) == []
    output(base, "quiet", "2026-03-20", "2026-03-20T01:00:00Z")
    assert names(base) == ["quiet/2026-03-20"]


def test_what_was_looked_at_is_not_shown_again(base):
    output(base, "quiet", "2026-03-20", "2026-03-20T01:00:00Z")
    lh.done(base, NOW)
    assert names(base, NOW + timedelta(days=1)) == []


def test_an_output_that_arrives_late_is_seen_once(base):
    output(base, "quiet", "2026-03-20", "2026-03-20T01:00:00Z")
    lh.done(base, NOW)
    output(base, "far", "2026-03-05", "2026-03-05T01:00:00Z")
    tomorrow = NOW + timedelta(days=1)
    assert names(base, tomorrow) == ["far/2026-03-05"]
    lh.done(base, tomorrow)
    assert names(base, tomorrow) == []


def test_an_output_written_again_is_fresh_again(base):
    output(base, "quiet", "2026-03-20", "2026-03-20T01:00:00Z")
    lh.done(base, NOW)
    output(base, "quiet", "2026-03-20", "2026-03-20T09:00:00Z")
    assert names(base, NOW + timedelta(days=1)) == ["quiet/2026-03-20"]


def test_a_long_pause_loses_nothing_and_brings_nothing_older_back(base):
    output(base, "quiet", "2026-01-10", "2026-01-10T01:00:00Z")
    output(base, "quiet", "2026-03-10", "2026-03-10T01:00:00Z")
    lh.done(base, NOW)
    output(base, "quiet", "2026-04-01", "2026-04-01T01:00:00Z")
    assert names(base, NOW + timedelta(days=90)) == ["quiet/2026-04-01"]


def test_a_base_that_never_looked_takes_the_last_day(base):
    output(base, "quiet", "2026-03-01", "2026-03-01T01:00:00Z")
    output(base, "quiet", "2026-03-20", "2026-03-20T01:00:00Z")
    assert names(base) == ["quiet/2026-03-20"]
    marker(base, "not a time\n")
    assert names(base) == ["quiet/2026-03-20"]


def test_an_output_without_a_stamp_counts_by_its_name(base):
    marker(base, "2026-03-19T03:00:00Z\n")
    output(base, "quiet", "2026-03-18")
    output(base, "quiet", "2026-03-19")
    assert names(base) == ["quiet/2026-03-19"]


def test_hints_are_checked_against_the_base(base, capsys):
    today = datetime.now(timezone.utc)
    stamp = today.strftime("%Y-%m-%dT%H:%M:%SZ")
    output(base, "good", f"{today:%Y-%m-%d}", stamp, "valves")
    output(base, "stale", f"{today:%Y-%m-%d}", stamp, "gone")
    assert lh.main(["fresh", "--base", str(base)]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert [hint["lens"] for hint in shown["hints"]] == [f"good/{today:%Y-%m-%d}"]
    assert [(drop["lens"], "gone" in drop["reason"]) for drop in shown["dropped"]] == [
        (f"stale/{today:%Y-%m-%d}", True)]
    assert lh.main(["done", "--base", str(base)]) == 0
    capsys.readouterr()
    lh.main(["fresh", "--base", str(base)])
    assert json.loads(capsys.readouterr().out)["files"] == []
