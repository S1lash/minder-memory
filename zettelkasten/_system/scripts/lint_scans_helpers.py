"""Checks that live in programs of their own, and the ones that ask git.

A helper is run as a command and its answer is turned into findings. What this
module adds is the difference between silence and an answer: a helper that broke
makes its check `failed` with the helper's own last line, never an empty list
that reads as a clean base.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import people_lib as pl
import source_items
from _common import normalize_portable_name
from lint_concept_audit import REGISTRY_UNREADABLE
from lint_scans_base import PROCESSED_REL, STATE, day_of, last_line, moment_of, one_line, run_git
from lint_scans_notes import names
from lint_scans_run import DEGRADED, DONE, FAILED, NOTHING, STRONG, WEAK, Run
from lint_scans_state import FRESH_HOURS

HERE = Path(__file__).resolve().parent
REPO_SCRIPTS = HERE.parents[2] / "scripts"
TELEMETRY_REL = STATE + "tick-telemetry.jsonl"
RECORDER_REL = "scripts/scheduler/record_tick_telemetry.py"
INBOX_REL = "_sources/inbox"

# Longer than the slowest helper on a large base; a helper past it is stuck.
HELPER_SECONDS = 900


class HelperFailed(Exception):
    """A helper gave no answer; the text says why, in its own last line."""


def ask(run: Run, script: str, *args: str, home: Path = HERE, cwd: Path | None = None) -> str:
    env = {**os.environ, "MINDER_MEMORY_BASE": str(run.base.root), "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    try:
        done = subprocess.run([sys.executable, str(home / script), *args], cwd=str(cwd or run.base.root), env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              stdin=subprocess.DEVNULL, timeout=HELPER_SECONDS)
    except subprocess.TimeoutExpired:
        raise HelperFailed(f"{script}: no answer in {HELPER_SECONDS} s")
    if done.returncode:
        said = last_line(done.stderr) or last_line(done.stdout) or "said nothing"
        raise HelperFailed(f"{script}: exit {done.returncode}: {one_line(said, 300)}")
    return done.stdout


def ask_json(run: Run, script: str, *args: str, **kw):
    try:
        return json.loads(ask(run, script, *args, **kw))
    except ValueError:
        raise HelperFailed(f"{script}: its answer is not JSON")


def ask_events(run: Run, script: str, *args: str) -> list:
    try:
        return [json.loads(line) for line in ask(run, script, *args).splitlines() if line.strip()]
    except ValueError:
        raise HelperFailed(f"{script}: its answer is not JSON lines")


def _stem(path) -> str:
    return Path(str(path or "")).stem


# --- A.6.1, A.6.3 -------------------------------------------------------------------------


def tasks(run: Run) -> None:
    said = ask_json(run, "reconcile_tasks.py", "--base", str(run.base.root), "--report", "--json")
    if said.get("orphan_count"):
        lacking = [f"^{each['task_id']} ({each['note_id']})" for each in said["orphans"]]
        run.finding("A.6.1", "task-aggregation-orphans", "TASKS.md",
                    f"{said['orphan_count']} task(s) of the notes are not in it: {names(lacking)}")
    lost, unread = said.get("dangling_lines"), said.get("unread_notes") or []
    behind = said.get("assignee_behind") or []
    foreign = [f"^{each['task_id']}" for each in behind if not each["fits"]]
    run.finish("A.6.1", detail="; ".join(filter(None, [
        f"{lost} line(s) of TASKS.md are dangling: no note holds their task open" if lost else "",
        f"{len(behind)} line(s) of TASKS.md call by a name an executor the notes name by id" if behind else "",
        f"the name is not that person's in {names(foreign)}, so it stays until somebody looks" if foreign else "",
        f"not read, so their tasks are not counted: {names(unread)}" if unread else ""])))


def calendar(run: Run) -> None:
    said = ask_json(run, "reconcile_calendar.py", "--base", str(run.base.root), "--report", "--json")
    if said.get("orphan_note_count"):
        run.finding("A.6.3", "calendar-aggregation-orphans", "CALENDAR.md",
                    f"{said['orphan_note_count']} note(s) with a future event it does not show: "
                    f"{names(str(n) for n in said.get('orphan_notes') or [])}")
    run.finish("A.6.3")


# --- A.7, A.11 -----------------------------------------------------------------------------


def concepts(run: Run) -> None:
    for n, event in enumerate(ask_events(run, "lint_concept_audit.py", "--mode", "fix" if run.fix else "scan",
                                         "--root", str(run.base.root))):
        fix, path = event.get("fix_id", "concept-audit"), str(event.get("path", ""))
        if fix == REGISTRY_UNREADABLE:
            run.finding("A.7", fix, path, one_line(event.get("reason", "")))
            continue
        result = event.get("result", event.get("fields_added", "dropped"))
        what = f"{event.get('field', '')}: {event.get('raw', '')} → {result}"
        if run.fix:
            run.repaired("A.7", f"{fix}:{path}:{n}", path, one_line(what))
        else:
            run.finding("A.7", fix, _stem(path), one_line(what), key=f"{fix}:{path}:{n}", floor=STRONG,
                        repair=one_line(what))
    run.finish("A.7")


def content_markup(run: Run) -> None:
    no_angle = []
    for event in ask_events(run, "lint_content_markup.py", "--mode", "fix" if run.fix else "scan",
                            "--root", str(run.base.root)):
        kind, path = event.get("kind", ""), str(event.get("path", ""))
        raw, target = event.get("raw", ""), event.get("target", "")
        if kind == "content-angle":
            no_angle.append(_stem(path))
        elif event.get("floor") == STRONG:
            fix = "content-type-canon-autofix" if kind == "content-type" else kind
            what = f"content_type: {raw} → {target}" if kind == "content-type" else "content_angle becomes a list"
            if event.get("applied"):
                run.repaired("A.11", f"{fix}:{path}", path, what)
            else:
                run.finding("A.11", fix, _stem(path), what, key=f"{fix}:{path}", floor=STRONG, repair=what)
        else:
            cls = "content-type-canon-surfaced" if kind == "content-type" else kind
            could = " or ".join(filter(None, [target, *(event.get("alternatives") or [])]))
            run.finding("A.11", cls, _stem(path), one_line(f"content_type: {raw or 'none'}"
                        + (f"; could be {could}" if could else "")), key=f"{cls}:{path}")
    if no_angle:
        run.finding("A.11", "content-angle-missing", "content_angle",
                    f"{len(no_angle)} note(s) with a content potential and no angle: {names(no_angle)}")
    run.finish("A.11")


# --- A.8, A.9 ----------------------------------------------------------------------------------


# The findings the skill may repair on its own, and the fix they are logged as.
IDENTITY_FIXES = {"projects-array-non-project": "projects-array-trajectory-demote",
                  "identity-field-retired": "identity-field-migrate-autofix",
                  "identity-tag-namespace": "identity-tag-renamespace-autofix",
                  "identity-tag-retired": "identity-tag-migrate-autofix"}


def identities(run: Run) -> None:
    root = str(run.base.root)
    with ThreadPoolExecutor(max_workers=2) as pool:
        stream = pool.submit(ask_events, run, "identity_audit.py", "--root", root)
        report = pool.submit(ask_json, run, "identity_audit.py", "--report", "--json", "--root", root)
        events, said = stream.result(), report.result()
    seen = set()
    for event in [*(said.get("findings") or []), *events]:
        cls = event.get("kind") or event.get("code") or event.get("type") or "identity"
        path = str(event.get("path") or event.get("registry") or "")
        subject = str(event.get("identity") or event.get("value") or event.get("entry") or _stem(path))
        key = f"{cls}:{subject}:{path}:{event.get('surface') or ''}:{event.get('line') or ''}"
        if key in seen:
            continue
        seen.add(key)
        target = event.get("target")
        fix = IDENTITY_FIXES.get(cls)
        offered = bool(fix and target and event.get("severity") == STRONG and event.get("autofixable", True))
        run.finding("A.8", cls, subject, one_line(f"{path}: {event.get('reason') or event.get('detail') or ''}", 300),
                    key=key, floor=STRONG if event.get("severity") == STRONG else WEAK,
                    repair=f"{fix}: {event.get('current')} → {target}" if offered else "")
    for orphan in said.get("orphans") or []:
        run.finding("A.8", "identity-orphan", str(orphan.get("tag")), f"no registry declares it: {orphan.get('path')}",
                    key=f"identity-orphan:{orphan.get('tag')}:{orphan.get('path')}")
    unproven_retirements(run)
    run.finish("A.8")


def _payload(item) -> dict:
    try:
        said = json.loads(item.fields.get("Resolution-payload", "").strip("`"))
    except ValueError:
        said = None
    return said if isinstance(said, dict) else {}


def unproven_retirements(run: Run) -> None:
    """A retirement says of itself that the gate passed; the gate keeps its own
    log. Only the two together tell a scan that ran from one that was remembered.
    A payload without `ts` is older than the log and is judged by itself."""
    logged = {(r.get("identity"), r.get("ts")): r for r in run.base.jsonl(STATE + "identity-gate.jsonl")}
    for item in run.base.archive + run.base.queue:
        action = item.fields.get("Resolution-action", "").strip("`").split(" ")[0]
        if action not in ("entity-retire", "entity-reclassify"):
            continue
        said = _payload(item)
        who, gate = str(said.get("entity_id") or item.subject), said.get("gate")
        if not isinstance(gate, dict):
            why = "its resolution carries no gate result"
        elif gate.get("exit_code") != 0:
            why = f"its gate ended with exit code {gate.get('exit_code')}"
        elif not gate.get("ts"):
            continue
        else:
            row = logged.get((who, gate["ts"]))
            if row is None:
                why = f"the gate has no record of a scan at {gate['ts']}"
            elif any(row.get(k) != gate.get(k) for k in ("exit_code", "residue_count")):
                why = f"the gate's record of {gate['ts']} says something else"
            else:
                continue
        run.finding("A.8", "identity-gate-unproven", who, one_line(f"{action} on "
                    f"{item.fields.get('Resolution-date') or 'an unknown day'}: {why}"),
                    key=f"identity-gate-unproven:{who}:{item.fields.get('Resolution-date', '')}", floor=STRONG)


def hub_schema(run: Run) -> None:
    for event in ask_events(run, "lint_hub_integrity.py", "--root", str(run.base.root)):
        run.finding("A.9", event.get("kind", "hub"), str(event.get("hub_id")),
                    one_line(event.get("reason") or "", 300),
                    key=f"{event.get('kind')}:{event.get('hub_id')}:{event.get('value') or event.get('record_id') or ''}")
    run.finish("A.9")


# --- A.10 names a file system may refuse -----------------------------------------------------------


def _tracked(run: Run) -> list:
    done = run_git(run.base.root, "ls-files", "-z")
    if done.returncode:
        raise HelperFailed(last_line(done.stderr) or "git ls-files failed")
    return [path for path in done.stdout.split("\0") if path]


def _offending(path: str) -> str:
    """The path up to its first segment that is not portable, "" when none is."""
    parts = path.split("/")
    return next(("/".join(parts[:n + 1]) for n, part in enumerate(parts)
                 if normalize_portable_name(part) != part), "")


def portable_names(run: Run) -> None:
    root = run.base.root
    # A processed source somebody points at keeps its name: a rename breaks the pointer.
    pointed_at = unicodedata.normalize("NFC", "\n".join(
        [run.base.text(PROCESSED_REL), *(str(n.get("source") or "") for n in run.base.notes)]))
    paths = set(_tracked(run))
    for folder, dirs, files in os.walk(str(root / INBOX_REL)):
        here = Path(folder).relative_to(root).as_posix()
        paths.update(f"{here}/{name}" for name in dirs + files)
    renamed: dict = {}
    for path in sorted(paths):
        while True:
            for old, new in renamed.items():
                if path == old or path.startswith(old + "/"):
                    path = new + path[len(old):]
            bad = _offending(path)
            if not bad:
                break
            parent, _, name = bad.rpartition("/")
            if not bad.startswith(INBOX_REL + "/"):
                if not (bad.startswith("_sources/processed/") and unicodedata.normalize("NFC", bad) in pointed_at):
                    run.finding("A.10", "portable-name-escape", bad, "a tracked path Windows cannot hold",
                                key=f"portable-name:{bad}")
                break
            clean = normalize_portable_name(name)
            if not clean or (root / parent / clean).exists():
                run.finding("A.10", "portable-name-collision", bad,
                            "its portable form is already taken" if clean else "it has no portable form",
                            key=f"portable-name:{bad}")
                break
            if not run.fix:
                run.finding("A.10", "portable-name-autofix", bad, f"becomes {clean}", key=f"portable-name:{bad}",
                            floor=STRONG, repair=f"{name} → {clean}")
                break
            if not (root / bad).exists():      # deleted in the tree, still in the index
                break
            (root / bad).rename(root / parent / clean)
            renamed[bad] = f"{parent}/{clean}"
            run.repaired("A.10", f"portable-name-autofix:{bad}", renamed[bad], f"{name} → {clean}")
    run.findings[:] = list({(f["scan"], f["key"]): f for f in run.findings}.values())
    run.finish("A.10")


def split_names(run: Run) -> None:
    inbox = run.base.root / INBOX_REL
    if not inbox.is_dir():
        return run.finish("A.10a", detail="no inbox")
    said = ask_json(run, "repair_split_names.py", "--inbox", str(inbox), "--apply" if run.fix else "--report", "--json")
    done = {str(a.get("parent")) for a in said.get("applied") or []}
    for item in said.get("applied") or []:
        run.repaired("A.10a", f"split-name-autofix:{item.get('parent')}", str(item.get("parent")), "rejoined")
    for item in said.get("candidates") or []:
        parent = str(item.get("parent"))
        if parent in done:
            continue
        joins = item.get("verdict") != "surface"
        run.finding("A.10a", "split-name-autofix" if joins else "source-layout-split-name", parent,
                    one_line(item.get("reason") or "one name split in two by a slash in the title"),
                    key=f"split-name:{parent}", floor=STRONG if joins else WEAK,
                    repair="rejoin the two folders" if joins else "")
    # After the joins: a rejoined folder is an item, and this one can be read by no run.
    for folder, files in source_items.unclear(run.base.root, source_items.source_types(run.base.root)):
        run.finding("A.10a", "source-format-anomaly", folder.relative_to(inbox).as_posix(),
                    one_line(", ".join(files), 300))
    run.finish("A.10a")


# --- A.13 ticks nobody measured -----------------------------------------------------------------------


def telemetry(run: Run) -> list:
    since = run.base.now - timedelta(hours=FRESH_HOURS)
    return [row for row in run.base.jsonl(TELEMETRY_REL) if (moment_of(row.get("ts")) or since) > since]


def ticks(run: Run) -> None:
    """Asked commit by commit with NUL-separated names, so neither the folder the
    run starts in nor a name outside ASCII changes the answer."""
    root = run.base.root
    listed = run_git(root, "log", f"--since={FRESH_HOURS} hours ago", "-F", "--grep=[scheduled]", "--format=%H%x00%s")
    if listed.returncode:
        raise HelperFailed(last_line(listed.stderr) or "git log failed")
    missed = []
    for line in listed.stdout.splitlines():
        sha, _, subject = line.partition("\0")
        # A checkpoint is not the end of a tick; a tick older than the recorder had nothing to record with.
        if ": checkpoint — " in subject or not run_git(
                root, "ls-tree", "--full-tree", "-r", "--name-only", sha, "--", RECORDER_REL).stdout.strip():
            continue
        touched = run_git(root, "show", "--name-only", "--format=", "-z", sha).stdout.split("\0")
        if not any(name.strip().endswith("tick-telemetry.jsonl") for name in touched):
            missed.append(f"{sha[:7]} ({one_line(subject.split(':', 1)[0], 60)})")
    rows = telemetry(run)
    unmeasured = [f"{r.get('tick')} at {r.get('ts')}: {one_line(r.get('note') or 'no reason given')}"
                  for r in rows if r.get("status") == "unmeasured"]
    if missed or unmeasured:
        said = [f"{len(missed)} tick(s) left no line, most often a routine that runs a pasted copy of its prompt: "
                + ", ".join(missed)] if missed else []
        said += ["the step ran and found no transcript — " + "; ".join(unmeasured)] if unmeasured else []
        run.finding("A.13", "telemetry-missing", "tick telemetry", "; ".join(said), key="telemetry-missing",
                    date=run.base.today)
    drifted = [f"{r.get('tick')} at {r.get('ts')}: {r.get('agent_dispatches')} dispatched, "
               f"{r.get('subagent_files')} transcript(s)" for r in rows if r.get("layout_check") == "drift"]
    if drifted:
        run.finding("A.13", "telemetry-layout-drift", "sub-agent transcripts", "; ".join(drifted),
                    key="telemetry-layout-drift", date=run.base.today)
    run.finish("A.13")


# --- A.15 work taken away ---------------------------------------------------------------------------------


def reverted(run: Run) -> None:
    if "dry-run" in run.modes:
        return run.close_gate("A.15", "a dry run does not fetch history")
    if run.base.repo is None:
        raise HelperFailed("not a git repository")
    if run.base.shallow:
        if not run.fix:
            raise HelperFailed("a shallow clone: the history the check needs is not here, and without --fix it is "
                               "not fetched")
        reason = run.base.deepen()
        if reason:
            raise HelperFailed(reason)
    window = ("--json", "--since", f"{FRESH_HOURS} hours ago")
    where = {"home": REPO_SCRIPTS, "cwd": run.base.repo}
    lost = ask_json(run, "recover_reverted_ticks.py", "detect", *window, **where)
    silent = ask_json(run, "recover_reverted_ticks.py", "identity", *window, **where)
    if lost:
        rows = []
        for row in lost:
            count = row.get("reverted")
            count = count if isinstance(count, int) else len(count or [])
            why = row.get("identity") or row.get("reason") or ""
            verdict = f"{count} path(s) put back to {row.get('base')}" if row.get("proven") \
                else "needs the owner's verdict" + (f": {one_line(why)}" if why else "")
            rows.append(f"{row['commit'][:7]} — {verdict}")
        run.finding("A.15", "scheduler-tick-reverted-content", "scheduled deliveries", "; ".join(rows),
                    key="scheduler-tick-reverted-content", date=run.base.today)
    if silent:
        run.finding("A.15", "scheduler-tick-identity-missing", "scheduled commits",
                    "; ".join(f"{row['commit'][:7]} — {one_line(row.get('reason') or 'declares no base')}"
                              for row in silent), key="scheduler-tick-identity-missing", date=run.base.today)
    run.finish("A.15")


# --- A.16, C people ------------------------------------------------------------------------------------------


def backfill(run: Run) -> None:
    root, kind = str(run.base.root), "people-backfill-pending"
    said = ask_json(run, "people_backfill.py", "status", "--json", "--root", root)
    if not said.get("done"):
        left = ", ".join(f"{name} {s['undone']} of {s['total']}" for name, s in (said.get("stages") or {}).items()
                         if s.get("undone"))
        run.finding("A.16", kind, "people-backfill", f"left: {left}. /minder:mem:lint --people-backfill finishes it")
    if run.fix and (not said.get("done") or any(i.type == kind and not i.resolved for i in run.base.queue)):
        ask(run, "people_backfill.py", "queue-item", "--lock", "lint", "--root", root)
    run.finish("A.16")


def _people_check(run: Run) -> dict:
    return ask_json(run, "people_core.py", "check", "--scope", "all", "--json", "--root", str(run.base.root))["classes"]


def people_consistency(run: Run) -> None:
    root = str(run.base.root)
    classes = _people_check(run)
    writes = {"decision-not-applied": ("apply-pending", "--lock", "lint", "--by", "lint"),
              "mentions-stale": ("recount", "--lock", "lint")}
    due = [cls for cls in writes if classes.get(cls)]
    if run.fix and due:
        for cls in due:
            ask(run, "people_core.py", *writes[cls], "--root", root)
        left = _people_check(run)
        for cls in due:
            if not left.get(cls):
                run.repaired("C.1", f"people-{writes[cls][0]}", "3_resources/people/PEOPLE.md",
                             f"{cls}: {len(classes[cls])} put right")
        classes = left
    for cls, places in sorted(classes.items()):
        if not places or cls == "people-backfill-pending":
            continue
        fix = f"people_core.py {writes[cls][0]}" if cls in writes and not run.fix else ""
        run.finding("C.1", cls if fix else "person-consistency", cls,
                    one_line(f"{len(places)}: {names(str(p) for p in places)}", 400),
                    key=f"person-consistency:{cls}", floor=STRONG if fix else WEAK, repair=fix)
    run.finish("C.1")


def _judged_tonight(run: Run) -> int:
    """How many questions of the nightly portion this run has already used.

    One answer about a cluster is written once per mention; `seen` — what it was
    given on — is the same in all of them."""
    since = moment_of(run.started) or run.base.now.replace(hour=0, minute=0, second=0, microsecond=0)
    used = set()
    for row in run.base.jsonl(pl.JOURNAL_REL):
        at = moment_of(row.get("ts"))
        if at is None or at < since or row.get("basis") != "context":
            continue
        if row.get("action") == "judge":
            used.add((row.get("target"), json.dumps(row.get("seen"), sort_keys=True)))
        elif row.get("action") == "attach":
            used.add((row.get("target"), row.get("ts"), row.get("evidence")))
    return len(used)


def people_step(run: Run) -> None:
    """Looks whether the people step is finished; the step itself is the skill's."""
    if "dry-run" in run.modes:
        return run.close_gate("C.2", "a dry run decides nothing about people")
    root = str(run.base.root)
    plan = ask_json(run, "people_core.py", "scan-plan", "--json", "--root", root)
    queue = ask_json(run, "people_core.py", "queue-plan", "--json", "--root", root)
    create, asked = len(plan.get("create") or []), len(plan.get("judge") or [])
    room = max(0, pl.JUDGE_MAX - _judged_tonight(run))
    now, later = min(asked, room), asked - min(asked, room) + int(plan.get("judge_left") or 0)
    texts = len(queue.get("render") or []) + len(queue.get("rewrite") or [])
    missing = [f"{n} {what}" for n, what in ((create, "person(s) to create"), (now, "question(s) to judge"),
                                             (texts, "item(s) to write into the queue")) if n]
    held = [f"{n} {what}" for n, what in (
        (later, "question(s) wait for the next night"),
        (int(queue.get("waiting_families") or 0), "name(s) wait for room in the queue"),
        (int(queue.get("held_back_families") or 0), "name(s) heard once are held back")) if n]
    status = FAILED if missing else DONE if run.unfinished("C.2") else NOTHING
    run.finish("C.2", status, "; ".join((["still to do: " + ", ".join(missing)] if missing else []) + held),
               remaining=later)


# --- F.8, H.1 ---------------------------------------------------------------------------------------------------


def axes(run: Run) -> None:
    for event in ask_events(run, "lint_cognitive_axes.py", "--root", str(run.base.root)):
        kind, pid = event.get("kind", ""), str(event.get("principle_id") or "hub-cognitive-model")
        if kind == "axis-sot-unreadable":
            raise HelperFailed(one_line(event.get("detail") or kind, 300))
        run.finding("F.8", kind, pid, one_line(event.get("detail") or "", 300),
                    key=f"{kind}:{pid}:{event.get('slug') or ''}")
    run.finish("F.8")


_MANIFEST_CLASSES = {"violation": "manifest-schema-violation", "unknown-version": "manifest-schema-unknown-version",
                     "internal-error": "validator-internal-error"}


def manifests(run: Run) -> None:
    root = run.base.root
    # The first run writes the day from which manifests are held to the schema.
    baseline = ("--init-baseline",) if run.fix else ()
    events = ask_events(run, "lint_manifest_schema.py", "--batches-dir", str(root / STATE / "batches"),
                        "--schemas-dir", str(root / "_system/docs/manifest-schema"), *baseline)
    quarantined = 0
    for event in events:
        kind, batch = event.get("kind"), str(event.get("batch"))
        quarantined += kind == "quarantined"
        if kind not in _MANIFEST_CLASSES:
            continue
        errors = [f"{'/'.join(map(str, e.get('path') or [])) or 'top level'}: {one_line(e.get('message') or '')}"
                  for e in event.get("errors") or []]
        said = "; ".join(errors[:5]) or event.get("error") \
            or f"format_version {event.get('format_version')}, schemas for {event.get('available_majors')}"
        run.finding("H.1", _MANIFEST_CLASSES[kind], batch,
                    one_line(f"{event.get('errors_total') or len(errors)} error(s): {said}" if errors else said, 600),
                    date=day_of(f"{batch[:4]}-{batch[4:6]}-{batch[6:8]}"))
    detail = f"{quarantined} manifest(s) in quarantine" if quarantined else ""
    if any(event.get("degraded") for event in events):
        return run.finish("H.1", DEGRADED, "; ".join(filter(None, ["jsonschema is not installed, only the outline "
                                                                    "of each manifest was checked", detail])))
    run.finish("H.1", detail=detail)
