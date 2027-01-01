"""One answer to «is this lens on»: the user's switch, the registry row, the prompt.

Four readers ask it: the choice of the night, a run by name, the listing, and the
checks that say afterwards what should have run. Each case below is put to all of them.
"""

from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import lens_due  # noqa: E402

from tests.lint_scans_fixtures import QUEUE, LintBase, clean_env, open_items, put  # noqa: E402
from tests.step_checks_fixtures import LensRun, make_world  # noqa: E402,F401
from tests.test_lens_due import _base  # noqa: E402

PROGRAM = Path(__file__).resolve().parents[1] / "lens_due.py"
CONFIG = "_system/state/insights-config.yaml"
TABLES = "_system/registries/AGENT_LENSES.md"
MINE, SHIPPED, DRAFTED = "my-garden", "stalled-thread", "time-allocation"      # the last ships as a draft
OTHER = "decision-review"
TODAY = dt.datetime.now(dt.timezone.utc).date()

# name: (lens, status in the prompt, status of the row, status of the switch) -> (status, whence)
CASES = {
    "the prompt alone": ((MINE, "active", None, None), ("active", "prompt")),
    "the prompt of a draft": ((MINE, "draft", None, None), ("draft", "prompt")),
    "both active": ((SHIPPED, "active", "active", None), ("active", "prompt")),
    "off in the row only": ((SHIPPED, "active", "paused", None), ("paused", "row")),
    "archived in the row": ((SHIPPED, "active", "archived", None), ("archived", "row")),
    "a draft row of a lens that ships active": ((SHIPPED, "active", "draft", None), ("draft", "row")),
    "a draft prompt and an active row": ((SHIPPED, "draft", "active", None), ("draft", "prompt")),
    "a shipped draft turned on in its prompt": ((DRAFTED, "active", "draft", None), ("active", "prompt")),
    "a shipped draft as it ships": ((DRAFTED, "draft", "draft", None), ("draft", "prompt")),
    "a shipped draft paused in its row": ((DRAFTED, "active", "paused", None), ("paused", "row")),
    "switched off against both": ((SHIPPED, "active", "active", "paused"), ("paused", "switch")),
    "switched on against both": ((SHIPPED, "draft", "paused", "active"), ("active", "switch")),
    "a shipped draft switched on": ((DRAFTED, "draft", "draft", "active"), ("active", "switch")),
    "switched back to a draft": ((MINE, "active", None, "draft"), ("draft", "switch")),
}
every_case = pytest.mark.parametrize("case,wanted", CASES.values(), ids=CASES.keys())


def registry(lens: str, status: str | None) -> str:
    head = "| ID | Name | Type | Input | Cadence | Self-history | Status |"
    row = f"| {lens} | A lens | mechanical | records | daily | longitudinal | {status} |"
    parts = ["# Agent lenses\n"]
    for title, held in (("Active Lenses", ("active",)), ("Draft Lenses", ("draft",)),
                        ("Paused/Archived Lenses", ("paused", "archived"))):
        why = title.startswith("Paused")
        parts.append(f"## {title}\n\n{head}{' Paused | Reason |' if why else ''}\n"
                     f"|---|---|---|---|---|---|---|{'---|---|' if why else ''}\n")
        if status in held:
            parts.append(row + (" 2026-10-01 | the beds are under snow |" if why else "") + "\n")
        parts.append("\n")
    return "".join(parts)


def switch(lens: str, status: str, reason: str | None = "the beds are under snow") -> str:
    said = f"    reason: {reason}\n" if reason and status != "active" else ""
    return (f"reasoning:\n  posture: balanced\nlenses:\n  {lens}:\n    status: {status}\n{said}"
            "    since: 2026-10-01\n")


def settle(base: Path, case: tuple) -> str:
    """The table and the switch of a case; the prompt is written by the caller."""
    lens, _, row, switched = case
    put(base / TABLES, registry(lens, row))
    put(base / CONFIG, switch(lens, switched) if switched else "reasoning:\n  posture: balanced\n")
    return lens


@pytest.fixture
def base_of(tmp_path):
    def make(case: tuple, runs=()) -> Path:
        base = _base(tmp_path, {case[0]: {"cadence": "daily", "status": case[1], "description": "Looks at the beds"},
                                OTHER: {"cadence": "daily"}}, list(runs))
        settle(base, case)
        return base
    return make


def ask(base: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(PROGRAM), *args, "--base", str(base), "--today", TODAY.isoformat()],
                          capture_output=True, text=True, encoding="utf-8", env=clean_env())


def named(res: subprocess.CompletedProcess) -> list:
    return [line.split()[0] for line in res.stdout.splitlines() if line.strip()]


# --- the function -----------------------------------------------------------------------------


def _state(base: Path, lens: str):
    assert hasattr(lens_due, "lens_state"), "missing feature: lens_due.lens_state"
    return lens_due.lens_state(base, lens)


@every_case
def test_the_state_and_where_it_comes_from(base_of, case, wanted):
    status, source, _ = _state(base_of(case), case[0])
    assert (status, source) == wanted


@pytest.mark.parametrize("name", ["off in the row only", "switched off against both"])
def test_the_reason_comes_with_the_state(base_of, name):
    case, _ = CASES[name]
    assert "under snow" in _state(base_of(case), case[0])[2]


@pytest.mark.parametrize("config", [None, "", "classes: {}\n", "lenses:\n", "lenses: {}\n"],
                         ids=["no file", "empty", "no key", "a bare key", "an empty map"])
def test_no_switch_is_no_switch(base_of, config):
    base = base_of(CASES["both active"][0])
    if config is None:
        (base / CONFIG).unlink()
    else:
        put(base / CONFIG, config)
    assert _state(base, SHIPPED)[:2] == ("active", "prompt")


def test_a_base_without_the_table_goes_by_the_prompt(base_of):
    base = base_of(CASES["the prompt alone"][0])
    (base / TABLES).unlink()
    assert _state(base, MINE)[:2] == ("active", "prompt")


# --- the readers agree ------------------------------------------------------------------------------


@every_case
def test_the_night_the_name_and_the_listing_agree(base_of, case, wanted):
    lens, on = case[0], wanted[0] == "active"
    base = base_of(case)
    assert (lens in named(ask(base, "due"))) == on, "due"
    by_name = ask(base, "--lens", lens)
    assert "usage:" not in by_name.stderr, "missing feature: lens_due.py --lens"
    assert by_name.returncode == (0 if on else 1), by_name.stdout + by_name.stderr
    if not on:
        assert wanted[0] in by_name.stdout + by_name.stderr, "it does not say why the lens may not run"
    drafts = ask(base, "--lens", lens, "--include-draft")
    assert drafts.returncode == (0 if wanted[0] in ("active", "draft") else 1), drafts.stdout + drafts.stderr
    listed = ask(base, "--list")
    assert listed.returncode == 0, listed.stderr
    (line,) = [ln for ln in listed.stdout.splitlines() if ln.split() and ln.split()[0] == lens]
    assert line.split()[1] == wanted[0] and "Looks at the beds" in line


@every_case
def test_the_pause_by_its_runs_is_asked_of_a_lens_that_is_on(base_of, case, wanted):
    runs = [(case[0], TODAY - dt.timedelta(days=ago), "rejected") for ago in (3, 2, 1)]
    base = base_of(case, runs)
    assert (case[0] in named(ask(base, "--paused"))) == (wanted[0] == "active")
    assert case[0] not in named(ask(base, "due"))


@every_case
def test_the_nightly_question_about_a_paused_lens_agrees(tmp_path, case, wanted):
    lint = LintBase(tmp_path).skeleton()
    runs = [(case[0], TODAY - dt.timedelta(days=ago), "rejected") for ago in (3, 2, 1)]
    held = _base(tmp_path / "made", {case[0]: {"cadence": "daily", "status": case[1]}}, runs)
    for rel in (f"_system/registries/lenses/{case[0]}/prompt.md", "_system/state/agent-lens-runs.jsonl"):
        lint.put(rel, (held / rel).read_text(encoding="utf-8"))
    settle(lint.root, case)
    lint.commit("lenses")
    lint.night("--only", "G.5")
    asked = [i for i in open_items(lint.read(QUEUE), "agent-lens-compatibility") if i["subject"] == case[0]]
    assert bool(asked) == (wanted[0] == "active")


@every_case
def test_what_the_tick_owes_agrees(make_world, case, wanted):
    run = LensRun(make_world())
    run.lens(case[0], status=case[1])
    run.lens(OTHER)
    settle(run.w.base, case)
    run.w.begin("agent-lens")
    assert (case[0] in run.w.owed("agent-lens", "lenses")) == (wanted[0] == "active")
    assert OTHER in run.w.owed("agent-lens", "lenses")


def test_a_lens_nobody_has_is_no_lens(base_of):
    res = ask(base_of(CASES["both active"][0]), "--lens", "no-such-lens")
    assert res.returncode not in (0, 2) and "no-such-lens" in res.stdout + res.stderr


# --- a switch nobody can read ---------------------------------------------------------------------------


BROKEN = {
    "not yaml": "lenses:\n  my-garden: {status: paused\nreasoning: [\n",
    "a list": "lenses:\n  - my-garden\n",
    "not utf-8": b"lenses:\n  \xff\xfe: {status: paused}\n",
}


@pytest.mark.parametrize("config", BROKEN.values(), ids=BROKEN.keys())
def test_a_switch_nobody_can_read_starts_no_lens(base_of, config):
    """Guessing could start a lens its owner had stopped."""
    base = base_of(CASES["the prompt alone"][0])
    (base / CONFIG).write_bytes(config if isinstance(config, bytes) else config.encode("utf-8"))
    for args in (("due",), ("--lens", MINE), ("--paused",)):
        res = ask(base, *args)
        assert (res.returncode, res.stdout.strip()) == (2, ""), args
        assert "insights-config.yaml" in res.stderr and "Traceback" not in res.stderr


def test_the_nightly_check_says_it_could_not_read_the_switch(tmp_path):
    lint = LintBase(tmp_path).skeleton()
    lint.put(f"_system/registries/lenses/{MINE}/prompt.md", f"---\nid: {MINE}\nstatus: active\ncadence: daily\n---\n")
    lint.put(CONFIG, BROKEN["not yaml"])
    lint.commit("a broken switch")
    assert lint.night("--only", "G.5").status("G.5") == "failed"


# --- a switch that is wrong for one lens ---------------------------------------------------------------------


UNUSABLE = {
    "a word nobody knows": switch(MINE, "asleep"),
    "a bare off": f"lenses:\n  {MINE}:\n    status: off\n    reason: the beds are under snow\n",
    "no status": f"lenses:\n  {MINE}:\n    reason: the beds are under snow\n",
    "no map": f"lenses:\n  {MINE}: paused\n",
}
unusable = pytest.mark.parametrize("config", UNUSABLE.values(), ids=UNUSABLE.keys())


@unusable
def test_a_switch_nobody_can_use_costs_its_own_lens_only(base_of, config):
    base = base_of(CASES["the prompt alone"][0], [(OTHER, TODAY - dt.timedelta(days=1), "ok")])
    put(base / CONFIG, config)
    due = ask(base, "due")
    assert (due.returncode, named(due)) == (0, [OTHER]), due.stdout + due.stderr
    by_name = ask(base, "--lens", MINE)
    assert by_name.returncode == 1 and ask(base, "--lens", OTHER).returncode == 0, by_name.stdout + by_name.stderr
    assert ask(base, "--lens", MINE, "--include-draft").returncode == 1
    listed = ask(base, "--list")
    assert listed.returncode == 0, listed.stderr
    lines = {line.split()[0]: line for line in listed.stdout.splitlines() if line.strip()}
    assert lines[OTHER].split()[1] == "active"
    assert lines[MINE].split()[1] != "active" and re.search("switch|insights-config", lines[MINE]), \
        f"it does not say why: {lines[MINE]}"


@unusable
def test_a_tick_owes_the_other_lenses_beside_such_a_switch(make_world, config):
    run = LensRun(make_world())
    run.lens(MINE)
    run.lens(OTHER)
    put(run.w.base / CONFIG, config)
    run.w.begin("agent-lens")
    assert run.w.owed("agent-lens", "lenses") == [OTHER]


ABOUT_LENSES = "G.2,G.3,G.4,G.5"


def _with_lenses(tmp_path, config: str) -> LintBase:
    lint = LintBase(tmp_path).skeleton()
    for lens in (MINE, SHIPPED):
        lint.put(f"_system/registries/lenses/{lens}/prompt.md", f"---\nid: {lens}\nstatus: active\ncadence: daily\n---\n")
    lint.put(CONFIG, config)
    lint.commit("lenses")
    return lint


def _about_the_switch(lint: LintBase) -> list:
    return [item for item in open_items(lint.read(QUEUE)) if "insights-config.yaml" in str(item)]


@unusable
def test_such_a_switch_is_asked_about_once_with_its_line(tmp_path, config):
    lint = _with_lenses(tmp_path, config)
    for _ in range(2):
        report = lint.night("--only", ABOUT_LENSES)
        assert "failed" not in (report.status("G.4"), report.status("G.5")), "one switch stops the whole check"
        (item,) = _about_the_switch(lint)
    assert MINE in str(item)
    at = next(n for n, line in enumerate(config.splitlines(), 1) if MINE in line)
    # The line of the lens or, below it, the one of its status.
    assert re.search(rf"\bline ({at}|{at + 1})\b", str(item)), f"it does not say which line: {item}"


# --- the same thing said twice ------------------------------------------------------------------------------


def _said(lens: str, status: str) -> str:
    return f"  {lens}:\n    status: {status}\n    reason: the beds are under snow\n"


# name: (what the first says, what the second says, whose switch is then none)
TWICE = {
    "two blocks": (f"lenses:\n{_said(MINE, 'paused')}", f"lenses:\n{_said(SHIPPED, 'paused')}", {MINE, SHIPPED}),
    "two blocks for one lens": (f"lenses:\n{_said(MINE, 'paused')}", f"lenses:\n{_said(MINE, 'active')}", {MINE}),
    "the second block is empty": (f"lenses:\n{_said(MINE, 'paused')}", "lenses:\n", {MINE}),
    "one id twice": (f"lenses:\n{_said(MINE, 'paused')}", _said(MINE, "active"), {MINE}),
    "one id twice, once in quotes": (f"lenses:\n{_said(MINE, 'paused')}", _said(f'"{MINE}"', "active"), {MINE}),
}
twice = pytest.mark.parametrize("first,second,unsure", TWICE.values(), ids=TWICE.keys())
BETWEEN = "    since: 2026-10-01\n"


@pytest.fixture
def three(tmp_path) -> Path:
    base = _base(tmp_path, {lens: {"cadence": "daily", "description": "Looks at the beds"}
                            for lens in (MINE, SHIPPED, OTHER)}, [])
    put(base / TABLES, registry(MINE, None))
    return base


@twice
def test_a_switch_said_twice_runs_none_of_the_lenses_it_names(three, first, second, unsure):
    put(three / CONFIG, first + BETWEEN + second)
    due = ask(three, "due")
    assert due.returncode == 0, due.stderr
    assert set(named(due)) == {MINE, SHIPPED, OTHER} - unsure
    for lens in (MINE, SHIPPED, OTHER):
        assert ask(three, "--lens", lens).returncode == (1 if lens in unsure else 0), lens
    listed = ask(three, "--list")
    lines = {line.split()[0]: line for line in listed.stdout.splitlines() if line.strip()}
    assert listed.returncode == 0, listed.stderr
    for lens in unsure:
        assert lines[lens].split()[1] != "active" and re.search("switch|insights-config", lines[lens]), lines[lens]


@twice
def test_a_switch_said_twice_is_one_question_with_both_lines(tmp_path, first, second, unsure):
    lint = _with_lenses(tmp_path, first + BETWEEN + second)
    for _ in range(2):
        lint.night("--only", ABOUT_LENSES)
        (item,) = _about_the_switch(lint)
    assert all(lens in str(item) for lens in unsure)
    numbers = {int(n) for found in re.findall(r"\blines? (\d+(?:(?:,? and |, | & )(?:line )?\d+)*)", str(item))
               for n in re.findall(r"\d+", found)}
    border = (first + BETWEEN).count("\n")
    assert min(numbers, default=border + 1) <= border < max(numbers, default=0), f"it does not name both lines: {item}"


def test_what_is_said_twice_beside_the_switches_changes_none(three, tmp_path):
    config = switch(MINE, "paused") + "reasoning:\n  posture: bold\n"
    put(three / CONFIG, config)
    assert set(named(ask(three, "due"))) == {SHIPPED, OTHER}
    lint = _with_lenses(tmp_path / "lint", config)
    lint.night("--only", ABOUT_LENSES)
    assert not _about_the_switch(lint)


# --- a switch for a lens there is not ----------------------------------------------------------------------------


@pytest.mark.parametrize("wrong,near", [("stalled-threads", SHIPPED), ("moon-phases", None)])
def test_an_id_no_lens_has_is_named_and_stops_nothing(base_of, tmp_path, wrong, near):
    base = base_of(CASES["both active"][0])
    put(base / CONFIG, switch(wrong, "paused"))
    assert set(named(ask(base, "due"))) == {SHIPPED, OTHER}, "a guess switched a lens off"
    listed = ask(base, "--list")
    assert listed.returncode == 0, listed.stderr
    (line,) = [line for line in listed.stdout.splitlines() if wrong in line] or [""]
    assert line, f"--list keeps silent about it: {listed.stdout}"
    assert not near or re.search(rf"{near}(?![\w-])", line.replace(wrong, "")), f"it does not name the nearest: {line}"
    lint = _with_lenses(tmp_path / "lint", switch(wrong, "paused"))
    for _ in range(2):
        lint.night("--only", ABOUT_LENSES)
        (item,) = _about_the_switch(lint)
    assert wrong in str(item)
    assert not near or re.search(rf"{near}(?![\w-])", str(item).replace(wrong, ""))


def test_both_kinds_of_a_wrong_switch_are_one_question(tmp_path):
    lint = _with_lenses(tmp_path, switch(MINE, "asleep") + switch("stalled-threads", "paused").partition("lenses:\n")[2])
    lint.night("--only", ABOUT_LENSES)
    (item,) = _about_the_switch(lint)
    assert MINE in str(item) and "stalled-threads" in str(item)


def test_good_switches_are_not_asked_about(tmp_path):
    lint = _with_lenses(tmp_path, switch(MINE, "paused") + switch(SHIPPED, "active").partition("lenses:\n")[2])
    lint.night("--only", ABOUT_LENSES)
    assert not _about_the_switch(lint)


# --- who switched a lens the old way ----------------------------------------------------------------------------


REPO = PROGRAM.parents[3]


@pytest.mark.parametrize("rel", [".claude/skills/minder-mem-update/SKILL.md", "docs/CHANGELOG.md"])
def test_the_update_speaks_of_both_old_ways_of_switching_on_and_off(rel):
    """An edited prompt and an edited row of the table: a new release writes over both."""
    text = (REPO / rel).read_text(encoding="utf-8")
    said = [part for part in re.split(r"\n\s*\n|\n(?=- )", text) if "agent-lens --switch" in part]
    assert said, "it does not name the switch"
    whole = " ".join(said)
    assert re.search(r"(?i)\bprompt", whole), "not a word on an edited prompt"
    assert re.search(r"AGENT_LENSES|(?i:\b(table|row)\b)", whole), "not a word on an edited row of the table"
    assert re.search(r"(?i)\boff\b|\bpaused\b", whole) and re.search(r"(?i)\bon\b|\bactive\b", whole)


# --- a switch without its reason ----------------------------------------------------------------------------


@pytest.mark.parametrize("status,reason,asked", [
    ("paused", None, True), ("draft", None, True), ("paused", "the beds are under snow", False), ("active", None, False)])
def test_a_lens_switched_off_without_a_reason_is_asked_about(tmp_path, status, reason, asked):
    lint = LintBase(tmp_path).skeleton()
    lint.put(f"_system/registries/lenses/{MINE}/prompt.md", f"---\nid: {MINE}\nstatus: active\ncadence: daily\n---\n")
    lint.put(CONFIG, switch(MINE, status, reason))
    lint.commit("a switch")
    lint.night("--only", "G.2,G.3,G.4")
    assert (MINE in lint.read(QUEUE)) == asked
