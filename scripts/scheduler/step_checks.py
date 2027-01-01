"""What proves each step of `run-steps.json`: one function per kind of proof.

Called by `run_steps.py` with `(ctx, step)`. `ctx` has `root` (the repository),
`base` (the notes), `ledger` (this run's) and `now` (UTC); `step` is the registry
entry.

  <check>        what the step left behind: `{"status", "items", "detail"}`, or None
                 when there is nothing to read yet. `items` answers the frozen list,
                 one `{"status", "detail"}` per item.
  <check>_owed   optional: the list to freeze before the step starts, or None when the
                 step has no list of its own.
  a gate         `(due, reason)`: whether the step is owed in this run at all.

A check reads the disk or a program's result; it never takes the model's word. Times
are compared with the run's own start, so an artefact of an earlier run proves nothing.
"""

from __future__ import annotations

import importlib
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DAILY_KEPT_DAYS = 30          # the skill's retention and its first-run window

_FROM = "%Y%m%d-%H%M%S"
_LINT_MANIFEST = re.compile(r"^(\d{8}-\d{6})(?:-\d+)?-lint\.json$")
_LINT_ENTRY = re.compile(r"(?m)^## (\S+) \| lint \|")
_RETRY_ITEM = re.compile(r"(?m)^\*\*Smart_resolve reasoning:\*\*")


def _answer(status: str, detail: str = "", items: dict | None = None) -> dict:
    return {"status": status, "items": items or {}, "detail": detail}


def _moment(text: str) -> datetime | None:
    try:
        value = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _started(ctx) -> datetime:
    return _moment(ctx.ledger["started_at"])


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""


def _state(ctx) -> Path:
    return ctx.base / "_system" / "state"


def engine(ctx, name: str):
    """A module of the engine's own scripts, which live inside the base."""
    scripts = str(ctx.base / "_system" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return importlib.import_module(name)


def _written_at(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)


def _today(ctx) -> date:
    """The day both UTC and this machine's calendar have reached: a day is over, and
    owes its summary, only once it is over in both."""
    return min(ctx.now.date(), ctx.now.astimezone().date())


# --- gates ------------------------------------------------------------------------


def _mode(ctx, name: str) -> bool:
    return name in ctx.ledger.get("mode", ())


def real_run(ctx, step) -> tuple:
    """Closed under a dry run, which writes nothing."""
    return (False, "a dry run writes nothing") if _mode(ctx, "dry-run") else (True, "")


def full_run(ctx, step) -> tuple:
    """Closed under the people conversion, which runs only the scans of people."""
    if _mode(ctx, "people-backfill"):
        return False, "a people conversion runs only the scans of people"
    return True, ""


def full_real_run(ctx, step) -> tuple:
    due, why = full_run(ctx, step)
    return real_run(ctx, step) if due else (due, why)


def full_scope(ctx, step) -> tuple:
    """Closed under `scope=fast`, which leaves out the two expensive scans."""
    if _mode(ctx, "scope=fast"):
        return False, "left out of the fast scope"
    return full_run(ctx, step)


def lint_due(ctx, step) -> tuple:
    """The lint checks that are not owed every night. When one is due is decided
    where the check lives; a question that cannot be asked means it is."""
    try:
        return engine(ctx, "lint_scans_rules").due(
            step["id"], ctx.base, ctx.ledger.get("mode") or (), ctx.ledger["started_at"], ctx.now)
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        print(f"step_checks: {step['id']} taken as due, its gate cannot be asked "
              f"({type(exc).__name__}: {exc})", file=sys.stderr)
        return True, ""


# The names the registry uses.
candidates_due = month_due = trail_due = drift_due = lint_due


# --- lint --------------------------------------------------------------------------


def lint_scan(ctx, step) -> dict | None:
    """The result `lint_scans.py` left in this run's ledger."""
    return ctx.ledger["results"].get(step["id"])


def constitution_regenerated(ctx, step) -> dict:
    index = ctx.base / "_system" / "views" / "CONSTITUTION_INDEX.md"
    if index.exists() and _written_at(index) >= _started(ctx):
        return _answer("done")
    return _answer("failed", "the constitution index is older than this run")


def daily_context_owed(ctx, step) -> list:
    """Every finished day after the newest summary; without any, the kept window."""
    folder = _state(ctx) / "lint-context" / "daily"
    today = _today(ctx)
    have = [day for day in (_day(path.stem) for path in folder.glob("*.md")) if day and day < today]
    first = today - timedelta(days=DAILY_KEPT_DAYS)
    if have:
        first = max(first, max(have) + timedelta(days=1))
    return [(first + timedelta(days=n)).isoformat() for n in range((today - first).days)]


def daily_context(ctx, step) -> dict:
    folder = _state(ctx) / "lint-context" / "daily"
    # The run's own clean-up removes what fell out of the window since the start.
    oldest = max(ctx.now.date(), ctx.now.astimezone().date()) - timedelta(days=DAILY_KEPT_DAYS)
    return _files(ctx, step, folder, Path.exists, lambda name: _day(name) < oldest)


def monthly_context_owed(ctx, step) -> list:
    """Every finished month after the newest summary; without any, the months that
    still have daily summaries to be written from."""
    current = _today(ctx).strftime("%Y-%m")
    context = _state(ctx) / "lint-context"
    have = [p.stem for p in (context / "monthly").glob("????-??.md")
            if p.stem < current and _is_summary(p)]
    if not have:
        return sorted({p.stem[:7] for p in (context / "daily").glob("*.md")
                       if _day(p.stem) and p.stem[:7] < current})
    owed, month = [], _next_month(max(have))
    while month < current:
        owed.append(month)
        month = _next_month(month)
    return owed


def monthly_context(ctx, step) -> dict:
    return _files(ctx, step, _state(ctx) / "lint-context" / "monthly", _is_summary)


def _is_summary(path: Path) -> bool:
    """A month's file can exist before its summary: on the first day of the month F.4
    puts its `## Constitution` block there. A summary has a title."""
    return bool(re.search(r"(?m)^# \S", _text(path)))


def _files(ctx, step, folder: Path, written, excused=lambda name: False) -> dict:
    """One summary file per name of the frozen list."""
    names = (ctx.ledger["owed"].get(step["id"]) or {}).get("items") or []
    items = {name: _answer("done") if written(folder / f"{name}.md") or excused(name)
             else _answer("failed", "no summary file") for name in names}
    if not names:
        return _answer("nothing", "no summary was due")
    return _answer("done", items=items)


def _day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _next_month(month: str) -> str:
    year, number = map(int, month.split("-"))
    return f"{year + number // 12:04d}-{number % 12 + 1:02d}"


def clarifications_resolved(ctx, step) -> dict:
    """The resolver moved its marker, or had nothing to look at."""
    lenses = engine(ctx, "lens_hints")
    moved, _ = lenses.read_marker(ctx.base)
    if moved and moved >= _started(ctx):
        return _answer("done")
    waiting = lenses.fresh(ctx.base, ctx.now)
    if waiting:
        return _answer("failed", f"{len(waiting)} lens output(s) the resolver has not looked at")
    if _RETRY_ITEM.search(_text(_state(ctx) / "CLARIFICATIONS.md")):
        return _answer("failed", "the queue holds proposals the resolver has to look at again")
    return _answer("nothing", "no new lens output and no waiting proposal")


def findings_published(ctx, step) -> dict:
    """`lint_scans.py publish` has seen everything this run found and was told."""
    scans = engine(ctx, "lint_scans")
    state = scans.Ledger(ctx.base).state()
    lost = [name for name, result in ctx.ledger["results"].items() if name in scans.SCANS
            and result.get("status") in ("done", "nothing", "degraded") and name not in state["results"]]
    if lost:
        return _answer("failed", f"what {len(lost)} check(s) of this run found is no longer there: run the checks again")
    if not state["results"]:
        return _answer("nothing", "no check has looked in this run")
    if state.get("published") == engine(ctx, "lint_scans_publish").shown_state(state):
        return _answer("done")
    return _answer("failed", "the queue does not hold what was found or answered last"
                   if state.get("published") else "nothing of this run was published")


def lint_logged(ctx, step) -> dict:
    started = _started(ctx)
    for stamp in _LINT_ENTRY.findall(_text(_state(ctx) / "log_lint.md")):
        moment = _moment(stamp)
        # A stamp without seconds names its whole minute.
        whole = started if stamp.count(":") > 1 else started.replace(second=0)
        if moment and moment >= whole:
            return _answer("done")
    return _answer("failed", "log_lint.md has no entry of this run")


def lint_manifest(ctx, step) -> dict:
    for path, moment in _lint_manifests(ctx):
        if moment >= _started(ctx) and _manifest(path).get("processor") == "minder:mem:lint":
            return _answer("done", path.name)
    return _answer("failed", "no lint manifest of this run")


def _lint_manifests(ctx) -> list:
    found = []
    for path in sorted((_state(ctx) / "batches").glob("*-lint.json")):
        match = _LINT_MANIFEST.match(path.name)
        if match:
            try:
                moment = datetime.strptime(match.group(1), _FROM)
            except ValueError:
                continue
            found.append((path, moment.replace(tzinfo=timezone.utc)))
    return found


def _manifest(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# --- the other routines --------------------------------------------------------------
#
# They use the helpers above, so they are imported once those exist.

from step_checks_process import (  # noqa: E402, F401
    batch_artefacts, concept_matcher, concept_matcher_owed, decision_alignment,
    decision_alignment_owed, not_reprocess_corpus, process_logged, process_sources,
    process_sources_owed, self_review, self_review_owed,
)
from step_checks_routines import (  # noqa: E402, F401
    batch_waiting, decision_patterns, decision_patterns_owed, draft_outcomes,
    draft_outcomes_owed, lens_runs, lens_runs_owed, maintain_batches, maintain_batches_owed,
    maintain_render, post_loop_due, role_runs, role_runs_owed, thread_answers,
    thread_answers_owed,
)
