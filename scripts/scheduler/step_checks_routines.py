"""What proves the steps of maintain, roles, agent-lens and content; `step_checks.py`
says how a check is called and offers these functions to the registry.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from step_checks import (  # noqa: E402 — imported from the end of that module
    _FROM, _answer, _day, _manifest, _mode, _moment, _started, _state, _text, engine,
)
from step_checks_process import _summed  # noqa: E402

PATTERN_DAYS = 30
GREW = "unchanged, though its theme grew"
SYNTHESIS_DAYS = 8            # the content skill's window: a synthesis older than this is last week's

_GENERATED = re.compile(r"(?m)^generated:[ \t]*['\"]?([^\s'\"]+)")
_PENDING = re.compile(r"(?m)^- (?:CURRENT_CONTEXT|INDEX)\.md: pending")
_FRONTMATTER = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---", re.S)
_DECISION_TYPE = re.compile(r"(?m)^types:(?:[^\n]*\bdecision\b|[^\n]*(?:\n[ \t]*-[^\n]*)*\n[ \t]*-[ \t]*['\"]?decision\b)")
_CREATED = re.compile(r"(?m)^created:[ \t]*['\"]?(\d{4}-\d{2}-\d{2})")
_CANDIDATE = re.compile(r"(?m)^(?=## Candidate\b)")
_THEMES = re.compile(r"(?m)^\*\*theme_ids:\*\*[ \t]*\[?([^\]\n]*)")
_VERDICT = re.compile(r"(?m)^\*\*Verdict:\*\*[ \t]*([\w-]+)")


def _given(ctx, name: str) -> list:
    """The values of a mode that may carry one: `batch=…`, `role=…`, `lens=…`."""
    return [mode.partition("=")[2] for mode in ctx.ledger.get("mode", ()) if mode.startswith(f"{name}=")]


def _frozen(ctx, step) -> list:
    return (ctx.ledger["owed"].get(step["id"]) or {}).get("items") or []


def _since_start(ctx, stamp: str) -> bool:
    """Whether a stamp belongs to this run; one without seconds names its whole minute."""
    moment, started = _moment(stamp), _started(ctx)
    return bool(moment) and moment >= (started if stamp.count(":") > 1 else started.replace(second=0))


# --- maintain ---------------------------------------------------------------------------


def maintain_batches_owed(ctx, step) -> list | None:
    """The batches to integrate. Whether the renders are due is decided here too: a
    run changes the log this is read from. None when only they are: `[]` would say
    that the whole run has nothing to do. A dry run lists what waits and owes none of it."""
    reader = engine(ctx, "lint_scans_base")
    dry = _mode(ctx, "dry-run")
    batches = _given(ctx, "batch") or reader.waiting_batches(reader.Base(ctx.base, notes=False))
    left = _mode(ctx, "post-loop") and not dry and _left_pending(ctx)
    ctx.ledger["post_loop"] = not dry and bool(batches) or left
    return None if left and not batches else batches


def _left_pending(ctx) -> bool:
    """Whether the newest maintain entry still waits for its renders."""
    reader = engine(ctx, "lint_scans_base")
    entries = reader.maintain_entries(reader.Base(ctx.base, notes=False))
    return bool(entries and _PENDING.search(entries[-1]))


def batch_waiting(ctx, step) -> tuple:
    if _mode(ctx, "dry-run"):
        return False, "a dry run writes nothing"
    if (ctx.ledger["owed"].get("batches") or {}).get("items"):
        return True, ""
    return False, "no batch was waiting"


def post_loop_due(ctx, step) -> tuple:
    if _mode(ctx, "dry-run"):
        return False, "a dry run writes nothing"
    return (True, "") if ctx.ledger.get("post_loop") else (False, "no batch was waiting and no render was left undone")


def maintain_batches(ctx, step) -> dict:
    if _mode(ctx, "dry-run"):
        return _summed({batch: _answer("nothing", "waits; a dry run integrates nothing")
                        for batch in _frozen(ctx, step)}, "no batch was waiting")
    reader = engine(ctx, "lint_scans_base")
    base = reader.Base(ctx.base, notes=False)
    waiting = set(reader.waiting_batches(base))
    # A batch that was integrated before and is asked for again needs a new entry.
    fresh = {batch for entry in reader.maintain_entries(base)
             if _since_start(ctx, entry[3:].split("|")[0].strip()) for batch in reader.batches_of(entry)}
    again = set(_given(ctx, "batch"))
    items = {}
    for batch in _frozen(ctx, step):
        path = _state(ctx) / "batches" / f"{batch}-maintain.json"
        why = []
        if batch in waiting or (batch in again and batch not in fresh):
            why.append("no entry in log_maintenance.md")
        if _manifest(path).get("processor") != "minder:mem:maintain":
            why.append(f"no {path.name}")
        items[batch] = _answer("failed", " and ".join(why)) if why else _answer("done")
    return _summed(items, "no batch was waiting")


def _signals(ctx, only: str) -> list:
    """What the run has to answer; how many the program saw at all is kept beside it."""
    found = engine(ctx, "thread_signals").look(ctx.base, only)
    ctx.ledger.setdefault("there", {}).update(found["there"])
    return [question["id"] for question in found["questions"]]


def _judged(ctx, step) -> dict:
    answers = engine(ctx, "thread_signals").Ledger(ctx.base).state()["answers"]
    return {name: _answer("done", answers[name]["verdict"]) if name in answers
            else _answer("failed", "nobody has answered") for name in _frozen(ctx, step)}


def thread_answers_owed(ctx, step) -> list:
    return _signals(ctx, "threads")


def thread_answers(ctx, step) -> dict:
    if not _frozen(ctx, step):
        unread = engine(ctx, "lint_scans_base").Base(ctx.base, notes=False).threads_unread
        return _answer("failed", unread) if unread else _answer("nothing", "no thread waits for an answer")
    return _summed(_judged(ctx, step), "")


def decision_patterns_owed(ctx, step) -> list:
    owed = _signals(ctx, "patterns")
    # Counted now: a note that appears later waits for the next run.
    ctx.ledger["decisions_unread"] = 0 if ctx.ledger["there"]["patterns"] else _recent_decisions(ctx)
    return owed


def decision_patterns(ctx, step) -> dict:
    if _frozen(ctx, step):
        return _summed(_judged(ctx, step), "")
    if (ctx.ledger.get("there") or {}).get(step["id"]):
        return _answer("nothing", "every decision of these days has its answer")
    unread = ctx.ledger.get("decisions_unread")
    if unread:
        return _answer("failed", f"dead-selector: nothing was listed, and {unread} decision note(s) of the last "
                                 f"{PATTERN_DAYS} days are there")
    return _answer("nothing", f"no decision in the last {PATTERN_DAYS} days")


def _recent_decisions(ctx) -> int:
    """The same notes counted by their plain text, not by the program that lists them:
    a selector that has gone blind cannot be asked about itself."""
    oldest, count = ctx.now.date() - timedelta(days=PATTERN_DAYS), 0
    for top in ("1_projects", "2_areas", "3_resources", "4_archive"):
        for path in (ctx.base / top).rglob("*.md"):
            head = _FRONTMATTER.match(_text(path))
            if head and "\nlayer: knowledge" in head.group(1) and _DECISION_TYPE.search(head.group(1)):
                created = _CREATED.search(head.group(1))
                day = _day(created.group(1)) if created else None
                count += bool(day and day >= oldest)
    return count


# Written on every run, so their own stamp proves them.
STAMPED = {"current-context": "CURRENT_CONTEXT.md", "index": "INDEX.md", "content-map": "CONTENT_MAP.md"}
# Written only when something changed, so only their content does.
COMPARED = {"hub-maps": "render_hub_maps.py", "cognitive-model-hub": "render_cognitive_model_hub.py",
            "tags": "render_tags.py", "hub-index": "render_hub_index.py"}


def maintain_render(ctx, step) -> dict:
    if step["id"] in STAMPED:
        name = STAMPED[step["id"]]
        stamp = _GENERATED.search(_text(ctx.base / "_system/views" / name)[:4000])
        if stamp and _since_start(ctx, stamp.group(1)):
            return _answer("done")
        return _answer("failed", f"{name} was not generated in this run")
    script = COMPARED[step["id"]]
    done = subprocess.run(
        [sys.executable, str(ctx.base / "_system/scripts" / script), "--check"], cwd=str(ctx.base),
        env={**os.environ, "MINDER_MEMORY_BASE": str(ctx.base), "PYTHONIOENCODING": "utf-8"},
        stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode == 3:
        return _answer("failed", f"what {script} would write now differs from what is there")
    try:
        said = json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError):
        said = {}
    if isinstance(said, dict) and said.get("ok") is False:
        # Its own rule for writing nothing; an unexpected error is none.
        reason = str(said.get("reason") or said.get("error") or "")
        if reason and not reason.startswith("unexpected"):
            return _answer("nothing", reason)
        return _answer("failed", f"{script}: {reason or 'no reason given'}")
    if done.returncode:
        lines = done.stderr.strip().splitlines()
        return _answer("failed", f"{script} --check ended with {done.returncode}: {lines[-1] if lines else ''}")
    return _answer("done")


# --- roles --------------------------------------------------------------------------------


def role_runs_owed(ctx, step) -> list:
    rows = engine(ctx, "roles_run").due_rows(ctx.base, ctx.now)
    asked = _given(ctx, "role")
    return [row["id"] for row in rows
            if (row["id"] in asked and row["status"] == "active" if asked else row["due"])]


def role_runs(ctx, step) -> dict:
    """Any line of this run is a result: an error or a degraded run reaches the owner
    through its own standing question."""
    log = engine(ctx, "roles_log")
    items = {}
    for role in _frozen(ctx, step):
        lines = _rows(ctx.base / "_system/roles" / role / "log.jsonl")
        ran = [line for line in lines if (log.parse_ts(line.get("ts")) or _never) >= _started(ctx)]
        reason = _manifest(ctx.root / ".scheduler-state/steps/roles" / ctx.ledger["run_id"] / f"{role}.json").get("reason")
        if ran:
            items[role] = _answer("done", str(ran[-1].get("outcome")))
        elif reason:
            items[role] = _answer("done", f"stopped before it was sent: {reason}")
        else:
            items[role] = _answer("failed", "no run line and no reason for not running")
    return _summed(items, "no role was due")


_never = datetime.min.replace(tzinfo=timezone.utc)


def _rows(path: Path) -> list:
    rows = []
    for line in _text(path).splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


# --- agent-lens ------------------------------------------------------------------------------


def lens_runs_owed(ctx, step) -> list:
    if _mode(ctx, "dry-run"):
        return []
    asked = _given(ctx, "lens")
    if asked:
        return asked
    lens_due = engine(ctx, "lens_due")
    if not (ctx.base / lens_due.LENSES_DIR).is_dir():
        return []
    # Whether a lens nobody can read is due cannot be known; silence would hide that it stopped.
    owed = [lens for lens, _ in lens_due.due(ctx.base, ctx.now.date())]
    return list(dict.fromkeys(owed + list(lens_due.unreadable(ctx.base))))


def lens_runs(ctx, step) -> dict:
    last: dict = {}
    for row in _rows(_state(ctx) / "agent-lens-runs.jsonl"):
        if (_moment(str(row.get("run_at") or "")) or _never) >= _started(ctx):
            last[row.get("lens_id")] = row
    shipped = _lens_entries(ctx)
    lens_due = engine(ctx, "lens_due")
    broken = lens_due.unreadable(ctx.base) if (ctx.base / lens_due.LENSES_DIR).is_dir() else {}
    items = {}
    for lens in _frozen(ctx, step):
        row = last.get(lens)
        status = str((row or {}).get("status"))
        output = str((row or {}).get("output_path") or "")
        if lens in broken:
            items[lens] = _answer("failed", f"its definition cannot be read: {broken[lens]}")
        elif row is None:
            items[lens] = _answer("failed", "no line of this run in agent-lens-runs.jsonl")
        elif status in ("empty", "rejected"):
            items[lens] = _answer("done", status)
        elif status != "ok":
            items[lens] = _answer("failed", f"its run ended with `{status}`")
        elif not output or not (ctx.base / output).is_file():
            items[lens] = _answer("failed", f"no output file {output}".rstrip())
        elif lens not in shipped:
            items[lens] = _answer("failed", "the manifest of this run does not name it")
        else:
            items[lens] = _answer("done")
    return _summed(items, "no lens was due")


def _lens_entries(ctx) -> set:
    """Lenses the manifests of this run carry an observation of."""
    found = set()
    for path in (_state(ctx) / "batches").glob("*-agent-lens.json"):
        try:
            moment = datetime.strptime(path.name[:15], _FROM).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if moment >= _started(ctx):
            objects = _manifest(path).get("tier2_objects") or {}
            entries = (objects.get("lens_observation") or {}).get("upserts") or []
            found |= {entry.get("lens_name") for entry in entries if isinstance(entry, dict)}
    return found


# --- content -------------------------------------------------------------------------------------


def draft_outcomes_owed(ctx, step) -> list:
    """The candidates of this week's synthesis, and the drafts that are alive."""
    folder = ctx.base / "_system/agent-lens/content-synthesis"
    days = [day for day in (_day(path.stem) for path in folder.glob("*.md")) if day and day <= _tomorrow(ctx)]
    if _mode(ctx, "dry-run") or not days or (ctx.now.date() - max(days)).days > SYNTHESIS_DAYS:
        return []
    text = _text(folder / f"{max(days).isoformat()}.md")
    candidates: dict = {}
    for block in _CANDIDATE.split(text)[1:]:
        themes = _THEMES.search(block)
        names = [name.strip().strip("`[]\"'") for name in themes.group(1).split(",")] if themes else []
        names = [name for name in names if name]
        title = " + ".join(names) or block.splitlines()[0][3:].strip()
        twin = sum(key.split(" #")[0] == title for key in candidates)
        verdict = _VERDICT.search(block)
        candidates[f"{title} #{twin + 1}" if twin else title] = {
            "themes": names, "verdict": verdict.group(1) if verdict else ""}
    drafts = {f"draft {draft.get('draft_id')}": draft.get("draft_id") for draft in _drafts(ctx)
              if not _archived(draft)}
    ctx.ledger["synthesis"] = {"day": max(days).isoformat(), "candidates": candidates, "drafts": drafts}
    return [*candidates, *drafts]


def _tomorrow(ctx):
    """The owner's calendar may be a day ahead of UTC."""
    return ctx.now.date() + timedelta(days=1)


def _drafts(ctx) -> list:
    try:
        drafts = json.loads(_text(_state(ctx) / "content-pipeline-state.json") or "{}").get("drafts")
    except (ValueError, AttributeError):
        return []
    return [draft for draft in drafts or () if isinstance(draft, dict)]


def _archived(draft: dict) -> bool:
    return str(draft.get("draft_status") or "").startswith("archived")


def draft_outcomes(ctx, step) -> dict:
    chosen = ctx.ledger.get("synthesis")
    if not chosen:
        return _answer("nothing", "no synthesis output this week")
    drafts = _drafts(ctx)
    scores = _ripeness(_text(ctx.base / "_system/views/CONTENT_MAP.md"))
    # What was surfaced since the synthesis appeared answers it, by whichever run.
    free = [draft for draft in drafts if _surfaced(ctx, draft, chosen)]
    items: dict = {}
    themes_of = {name: set(one["themes"]) for name, one in chosen["candidates"].items()}
    without = {name: _unanswered(ctx, one, drafts, scores) for name, one in chosen["candidates"].items()}
    # Who cannot do without a draft chooses first; a stable candidate uses none up.
    in_need = [name for name, result in without.items() if result["status"] == "failed"]
    others = [name for name, one in chosen["candidates"].items() if name not in in_need and not _stable(one)]
    for name, draft in _paired(in_need + others, themes_of, free).items():
        items[name] = _written(ctx, draft)
    items = {name: items.get(name, without[name]) for name in chosen["candidates"]}
    named = set().union(*themes_of.values(), set())
    by_id = {draft.get("draft_id"): draft for draft in drafts}
    for item, draft_id in chosen["drafts"].items():
        draft = by_id.get(draft_id)
        items[item] = _kept(ctx, draft, scores, bool(_themes(draft) & named)) if draft \
            else _answer("failed", "its ledger entry is gone")
    return _summed(items, "no candidate and no live draft")


def _paired(names: list, themes_of: dict, drafts: list) -> dict:
    """name -> its draft, one each, for as many names as can have one. An earlier name
    keeps a draft once it has one; the same themes are tried before shared ones."""
    holder: dict = {}

    def give(name: str, tried: set) -> bool:
        fits = [i for i, draft in enumerate(drafts) if themes_of[name] & _themes(draft)]
        for i in sorted(fits, key=lambda i: themes_of[name] != _themes(drafts[i])):
            if i not in tried:
                tried.add(i)
                if i not in holder or give(holder[i], tried):
                    holder[i] = name
                    return True
        return False

    for name in names:
        give(name, set())
    return {name: drafts[i] for i, name in holder.items()}


def _themes(draft: dict) -> set:
    return {str(name) for name in draft.get("theme_ids") or ()}


def _surfaced(ctx, draft: dict, chosen: dict) -> bool:
    day = _day(str(draft.get("last_surfaced") or "")[:10])
    archived_now = _archived(draft) and draft.get("draft_id") in chosen["drafts"].values()
    return archived_now or bool(day and day >= _day(chosen["day"]))


def _written(ctx, draft: dict) -> dict:
    there = draft.get("draft_path") and (ctx.base / str(draft["draft_path"])).is_file()
    if there or _archived(draft):
        return _answer("done", str(draft.get("draft_status")))
    return _answer("failed", f"the ledger names {draft.get('draft_path')}, which is not there")


def _stable(one: dict) -> bool:
    return one["verdict"].startswith("stable")


def _unanswered(ctx, one: dict, drafts: list, scores: dict) -> dict:
    """A candidate no draft was written for since: right only when nothing is new."""
    if _stable(one):
        return _answer("nothing", "the synthesis itself calls it stable")
    mine = [draft for draft in drafts if _themes(draft) & set(one["themes"]) and not _archived(draft)]
    if not mine or one["verdict"].startswith("new"):
        return _answer("failed", "no draft was written for it")
    results = [_kept(ctx, draft, scores, True) for draft in mine]
    failed = next((result for result in results if result["status"] == "failed"), None)
    if not failed and any(result["detail"] == GREW for result in results):
        return _answer("failed", "its theme grew and no draft was rewritten")
    return failed or results[0]


def _kept(ctx, draft: dict, scores: dict, named: bool) -> dict:
    """What a live draft looks like after the run. That its theme grew asks nothing of
    this one draft: a rich theme has a dozen of them and its score rises with every
    note, so the candidate, which names one angle, is what has to be answered."""
    status = str(draft.get("draft_status") or "")
    if _archived(draft) or status == "stale":
        return _answer("done", status)
    path = ctx.base / str(draft.get("draft_path") or "")
    if not path.is_file():
        return _answer("failed", f"the ledger names {draft.get('draft_path')}, which is not there")
    before = draft.get("last_surfaced_ripeness")
    before = before if isinstance(before, dict) else {}
    grew = any(scores.get(theme, 0) > float((before.get(theme) or {}).get("score") or 0)
               for theme in _themes(draft) if theme in before)
    if draft.get("owner_touched") or status == "owner-editing":
        if grew and named and not draft.get("new_insight_available"):
            return _answer("failed", "the owner edits it and its theme grew, which the ledger does not say")
        return _answer("done", "kept, the owner edits it")
    if engine(ctx, "content_draft_hash").hash_file(path) != draft.get("last_auto_hash"):
        return _answer("failed", "the owner edited it, which the ledger does not say")
    return _answer("nothing", GREW if grew else "unchanged")


def _ripeness(text: str) -> dict:
    """Theme -> its score on the content map: a hub by its heading, a note by its line."""
    out: dict = {}
    for line in text.splitlines():
        score = re.search(r"\bripeness ([\d.]+)", line)
        if not score:
            continue
        name = re.search(r"\[\[([^\]|]+)", line)
        if name:
            key = name.group(1).strip()
            out[key if line.startswith("### ") else f"note:{key}"] = float(score.group(1).rstrip("."))
    return out
