"""Checks that read what the pipelines left behind: indexes, logs, threads,
the clarifications queue, the registries, the runs of the lenses.

Most of them look for an event that did not happen. Every file can be well-formed
while a step has stopped running, so these compare two accounts of the same thing
— a batch and the log of its integration, a counter and the notes it counted.
"""

from __future__ import annotations

import re
from datetime import timedelta

import lens_due
from _common import registry_tables, table_cells
from lint_scans_base import (HUB, HUBS_DIR, KNOWLEDGE, PEOPLE_REL, PRINCIPLE, PROJECTS_REL, RECORD, STATE, TASKS_REL,
                             _FM_RE, _Loader, batch_moment, day_of, days_ago, digest, link_target, links_in, one_line,
                             run_git, waiting_batches)
from lint_scans_notes import ARCHIVE_CONTRACT_ADOPTED, newest
from lint_scans_run import Run, waiting_note

import yaml

# A batch or a tick is given a day and the slack of a late scheduler.
FRESH_HOURS = 26


def _frontmatter(text: str) -> dict:
    m = _FM_RE.match(text)
    try:
        loaded = yaml.load(m.group(1), Loader=_Loader) if m else None
    except (yaml.YAMLError, ValueError):
        loaded = None
    return loaded if isinstance(loaded, dict) else {}


# --- A.6 the catalogues -----------------------------------------------------------------


INDEX_REL = "_system/views/INDEX.md"
HUB_INDEX_REL = "_system/views/HUB_INDEX.md"
INDEX_GRACE_DAYS = 7


def index_heartbeat(run: Run) -> None:
    base = run.base
    text = base.text(INDEX_REL)
    if not text:
        run.finding("A.6", "index-missing", "INDEX.md", "the catalogue is not there; maintain writes it")
        return run.finish("A.6")
    fm = _frontmatter(text)
    written = day_of(fm.get("generated"))
    if written is None or not fm.get("generator"):
        run.finding("A.6", "index-frontmatter-malformed", "INDEX.md", "no `generated:` or no `generator:`")
        return run.finish("A.6")
    latest = max((n.modified for n in base.of(KNOWLEDGE, HUB, PRINCIPLE)
                  if n.modified and n.modified <= base.today), default=written)
    if (latest - written).days > INDEX_GRACE_DAYS:
        run.finding("A.6", "index-stale", "INDEX.md", f"written {written}, the newest entry is of {latest}: "
                    f"{(latest - written).days} days behind", date=latest)
    run.finish("A.6")


def hub_index(run: Run) -> None:
    base = run.base
    listed = {link_target(raw) for raw in links_in(base.text(HUB_INDEX_REL))}
    there = [n.stem for n in base.of(HUB) if n.rel.startswith(HUBS_DIR) and n.stem.startswith("hub-")]
    missing = sorted(set(there) - listed)
    if missing:
        run.finding("A.6.2", "hub-index-incomplete", "HUB_INDEX.md",
                    f"lists {len(there) - len(missing)} of {len(there)} hubs; missing: {', '.join(missing)}")
    run.finish("A.6.2")


# --- A.12, A.14 a step that did not happen -------------------------------------------------


def unintegrated_batches(run: Run) -> None:
    base = run.base
    limit = base.now - timedelta(hours=FRESH_HOURS)
    stale = [batch for batch in waiting_batches(base) if (batch_moment(batch) or base.now) < limit]
    if stale:
        run.finding("A.12", "batch-not-integrated", "batches without a maintain entry",
                    f"{len(stale)} batch(es), the oldest {(base.now - batch_moment(stale[0])).days} day(s) old: "
                    f"{', '.join(stale)}", key="batch-not-integrated", date=batch_moment(stale[-1]).date())
    run.finish("A.12")


SELECTOR_WINDOW_DAYS = 14


def _produced(doc: dict, path: str) -> int:
    """How many artefacts of the layer a selector reads this batch made."""
    section = doc.get("knowledge_notes" if path == "typed_decision" else "records")
    entries = [e for part in ("created", "updated") for e in ((section or {}).get(part) or [])] \
        if isinstance(section, dict) else []
    if path == "typed_decision":
        return len(entries)
    return sum("observations/" in str(e.get("path") if isinstance(e, dict) else e) for e in entries)


def dead_selectors(run: Run) -> None:
    base = run.base
    docs = [d for _, d in base.manifests("process", base.now - timedelta(days=SELECTOR_WINDOW_DAYS))]
    for path, what in (("typed_decision", "knowledge notes with `types: decision`"),
                       ("tradeoff_observation", "observation records with a trade-off")):
        seen = []
        for doc in docs:
            counts = ((doc.get("constitution") or {}).get("alignment") or {}).get("candidates_considered")
            if isinstance(counts, dict) and isinstance(counts.get(path), int):
                seen.append((counts[path], _produced(doc, path)))
        made = sum(n for _, n in seen)
        if seen and made and not any(count for count, _ in seen):
            run.finding("A.14", "process-compatibility", f"constitution alignment: {path}",
                        f"the step that looks for {what} considered none in {len(seen)} batch(es) of "
                        f"{SELECTOR_WINDOW_DAYS} days, while they made {made} artefact(s) of that layer")
    run.finish("A.14")


# --- B threads and questions -------------------------------------------------------------------


# Days without a sign of life: when to ask, and when a decision is due.
PATIENCE = {"waiting-for-response": (14, 35), "needs-decision": (21, 42),
            "needs-research": (28, 56), "blocked": (42, 70)}
_THREAD_ID_RE = re.compile(r"thread-[\w-]+")
# What lint itself wrote about a thread's silence is not a sign of its life.
_OWN_SECTIONS = ("## CLARIFICATIONS", "## Auto-Fixes")


def _daily_mentions(run: Run) -> dict:
    """Thread id -> the last day a daily summary spoke of it."""
    out: dict = {}
    folder = run.base.root / STATE / "lint-context/daily"
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else ():
        day = day_of(path.stem)
        if day is None:
            continue
        for section in re.split(r"^(?=## )", path.read_text(encoding="utf-8", errors="replace"), flags=re.M):
            if not section.startswith(_OWN_SECTIONS):
                out.update((t, day) for t in _THREAD_ID_RE.findall(section))
    return out


def stale_threads(run: Run) -> None:
    base, covered, offered = run.base, 0, []
    if base.threads_unread:
        run.fail("B.1", base.threads_unread)
        return
    naming: dict = {}
    for note in base.of(RECORD, KNOWLEDGE):
        for thread in note.items("threads"):
            naming.setdefault(thread, []).append(note)
    daily = _daily_mentions(run)
    for thread in base.threads[0]:
        status = (thread.fields.get("status", "").split() or [""])[0].strip("`*.,;()")
        if status not in PATIENCE:
            continue
        notes = newest(naming.get(thread.id, ()))
        signs = [thread.since, day_of(thread.fields.get("last activity")), daily.get(thread.id),
                 *(n.modified for n in notes)]
        last = max((d for d in signs if d and d <= base.today), default=None)
        if last is None:
            continue
        warn, escalate = PATIENCE[status]
        quiet = (base.today - last).days
        if quiet <= warn:
            continue
        cls = "thread-stale-escalate" if quiet > escalate else "thread-stale-warn"
        if base.covered("thread-stale-warn", thread.id) or base.covered("thread-stale-escalate", thread.id):
            covered += 1
            continue
        # Past the second threshold the question is another one, and is asked anew.
        offered.append(dict(
            name=thread.id, ask=f"Status {status}, last sign of life {last}. Is it still alive? Look at the records "
            "of the last week, its tasks and its hub. stale: nothing moves; active: name what does.",
            refs=[thread.id] + [n.stem for n in notes[:3]], cls=cls, subject=thread.id, date=last,
            state=digest(cls, thread.fingerprint), detail=f"{status}, last sign of life {last}"))
    remaining = run.weigh("B.1", offered)
    run.finish("B.1", detail="; ".join(filter(None, [
        f"{covered} thread(s) already asked about" if covered else "", waiting_note(remaining, "thread(s)")])),
        remaining=remaining)


def _words(text: str) -> set:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 3}


HOMELESS = "thread-hub-linkage-backfill"


def homeless_threads(run: Run) -> None:
    base = run.base
    if base.threads_unread:
        run.fail("B.2", base.threads_unread)
        return
    hubs = [(n, set(n.items("people")), _words(f"{n.get('title') or ''} {n.stem} {' '.join(n.items('tags'))}")
             - {"topic", "domain", "project"}) for n in base.of(HUB) if not n.archived]
    alone = covered = 0
    offered = []
    for thread in base.threads[0]:
        if thread.fields.get("hub", "").strip("`_()[] -—"):
            continue
        people = {p.strip("`[] ") for p in re.split(r"[,;]", thread.fields.get("people", ""))} - {""}
        topic = _words(f"{thread.title} {thread.id}") - {"thread"}
        scored = [(2 * len(people & who) + len(topic & what), n.stem) for n, who, what in hubs]
        best = [stem for score, stem in sorted(scored, key=lambda s: (-s[0], s[1])) if score][:3]
        # Under the second name the queue holds questions about single threads.
        if any(base.covered(kind, thread.id) for kind in (HOMELESS, HOMELESS + "-surfaced")):
            covered += 1
            continue
        if not best:
            alone += 1
            continue
        offered.append(dict(
            name=thread.id, ask="The thread has no hub. Does one of these hold its subject? raise: yes, name it; "
            "clear: none does.", refs=[thread.id] + best, cls=HOMELESS, detail="closest: " + ", ".join(best),
            subject=thread.id, date=thread.since, state=digest(thread.fingerprint)))
    remaining = run.weigh("B.2", offered)
    run.finish("B.2", detail="; ".join(filter(None, [
        f"{alone} thread(s) share nothing with any hub" if alone else "",
        f"{covered} already asked about" if covered else "", waiting_note(remaining, "thread(s)")])),
        remaining=remaining)


OPEN_TOO_LONG_DAYS = 21
UNAPPLIED_DAYS = 14


def old_questions(run: Run) -> None:
    base = run.base

    def by_age(cls: str, items: list, limit: int, what: str) -> str:
        old = [(day, item) for day, item in items if day and (base.today - day).days > limit]
        seen = set()
        for day, item in sorted(old, key=lambda e: e[0], reverse=True):
            subject = one_line(f"{item.type}: {item.subject}")
            if subject not in seen:
                seen.add(subject)
                run.finding("B.3", cls, subject, f"{what} since {day}", key=f"clarification:{subject}", date=day)
        months = [sum((base.today - day).days // 30 == n for day, _ in old) for n in range(3)]
        return f"{len(old)} {what} (under a month {months[0]}, under two {months[1]}, under three {months[2]}, " \
               f"longer {len(old) - sum(months)})" if old else ""

    # A standing question is refreshed by its program; its age says nothing.
    waiting = by_age("orphan-clarification-escalate",
                     [(day_of(i.lines[0]), i) for i in base.queue if not i.resolved and i.span is None],
                     OPEN_TOO_LONG_DAYS, "open")
    unapplied = by_age("applied-pending",
                       [(day_of(i.fields.get("Resolution-date")) or day_of(i.lines[0]), i) for i in base.queue
                        if i.resolved and i.fields.get("Applied", "").lower().startswith("no")],
                       UNAPPLIED_DAYS, "answered, not applied")
    run.finish("B.3", detail="; ".join(filter(None, [waiting, unapplied])))


# --- E.1 focus ------------------------------------------------------------------------------------


def focus(run: Run) -> None:
    base = run.base
    if not base.text("_system/SOUL.md"):
        return run.finish("E.1", detail="no SOUL.md to compare with")
    since = days_ago(base.today, 14)
    folder = base.root / STATE / "lint-context/daily"
    refs = [f"{STATE}lint-context/daily/{p.name}" for p in (sorted(folder.glob("*.md")) if folder.is_dir() else ())
            if (day_of(p.stem) or since) > since]
    if len(refs) < 7:
        refs += [n.stem for n in newest(base.of(RECORD)) if n.created and n.created > since][:40]
    run.ask("E.1", "focus", "Compare SOUL.md → Focus with the last two weeks: themes in the activity that the focus "
            "lacks, focus items nothing happened on, something new taking shape. raise: they have drifted apart; "
            "clear: they agree.", ["_system/SOUL.md"] + refs, cls="soul-focus-drift", subject="SOUL focus",
            date=base.today)
    run.finish("E.1")


# --- G archived without a reason ---------------------------------------------------------------------


_REASON_TABLES = (
    ("_system/registries/SOURCES.md", "Deprecated Sources"), (PEOPLE_REL, "Stale People"),
    (PROJECTS_REL, "Archived Projects"), (PROJECTS_REL, "Retired Identifiers"),
    ("_system/registries/AGENT_LENSES.md", "Paused/Archived Lenses"),
)
_DATE_COLUMNS = ("archived", "paused", "date")
MISSING_REASON = "archive-reason-missing"


def _empty(cell: str) -> bool:
    return cell.strip("*_` ").lower() in ("", "-", "—", "–", "(empty)")


def registry_reasons(run: Run) -> None:
    undated = 0
    for rel, section in _REASON_TABLES:
        lines = run.base.text(rel).split("\n")
        for table in registry_tables(lines):
            if not table.headers or (table.heading or "").lstrip("# ").strip() != section:
                continue
            columns = [h.strip("*` ").lower() for h in table.headers]
            if "reason" not in columns:
                continue
            dated = next((columns.index(c) for c in _DATE_COLUMNS if c in columns), None)
            for i in table.row_indexes:
                cells = table_cells(lines[i]) + [""] * len(columns)
                if _empty(cells[0]) or not _empty(cells[columns.index("reason")]):
                    continue
                when = day_of(cells[dated]) if dated is not None else None
                if when is None:
                    undated += 1
                elif when >= ARCHIVE_CONTRACT_ADOPTED:
                    name = cells[0].strip("*` ")
                    run.finding("G.2", MISSING_REASON, name, f"{rel} → {section}: archived {when} without a reason",
                                key=f"archive-reason:{rel}:{name}", date=when)
    run.finish("G.2", detail=f"{undated} row(s) without a reason carry no date, so they cannot be told from the "
                             f"ones archived before a reason was asked for" if undated else "")


_TASK_RE = re.compile(r"\^([\w-]+)")
_SUFFIX_RE = re.compile(r"\*\([^)]*\S[^)]*\)\*")


def _stale_tasks(text: str) -> dict:
    out, inside = {}, False
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("## "):
            inside = re.match(r"## Stale\b", line) is not None
        elif inside and re.match(r"\s*- \[ \]", line):
            m = _TASK_RE.search(line)
            if m:
                out[m.group(1)] = line
    return out


def stale_tasks(run: Run) -> None:
    now = _stale_tasks(run.base.text(TASKS_REL))
    was = run_git(run.base.root, "show", f"HEAD~1:./{TASKS_REL}")
    before = _stale_tasks(was.stdout) if not was.returncode else now
    for task, line in now.items():
        # The commit shows a task coming in once; reported, it stays until it is settled.
        if (task not in before or ("G.3", task) in run.base.judgements) and not _SUFFIX_RE.search(line):
            run.finding("G.3", MISSING_REASON, task, f"{TASKS_REL} → Stale: the task came in without a reason",
                        key=f"archive-reason:{task}", date=run.base.today)
    run.finish("G.3", detail="no earlier version of the task list to compare with" if was.returncode else "")


LENS_SWITCH = "lens-switch-unusable"
_ARCHIVING = ("dismiss", "dismiss-duplicate", "person-dismiss", "archive-hub", "close-thread", "merge-notes")


def queue_reasons(run: Run) -> None:
    base = run.base
    for item in base.queue:
        action = item.fields.get("Resolution-action", "").strip("`").split(" ")[0]
        closes = action in _ARCHIVING or (
            action == "pursue-or-close"
            and re.search(r"choice:\s*[\"'`]?close\b", item.fields.get("Resolution-payload", "")))
        when = day_of(item.fields.get("Resolution-date"))
        if item.resolved and closes and when and when >= ARCHIVE_CONTRACT_ADOPTED \
                and _empty(item.fields.get("Rationale", "")):
            subject = one_line(f"{item.type}: {item.subject}")
            run.finding("G.4", MISSING_REASON, subject, f"closed on {when} by {action} without a rationale",
                        key=f"archive-reason:{subject}", date=when)
    for thread in base.threads[1]:
        when = day_of(thread.fields.get("resolved-date") or thread.fields.get("resolved"))
        said = thread.fields.get("resolution") or thread.fields.get("resolution_text") or ""
        if when and when >= ARCHIVE_CONTRACT_ADOPTED and _empty(said):
            run.finding("G.4", MISSING_REASON, thread.id, f"closed on {when} without a resolution",
                        key=f"archive-reason:{thread.id}", date=when)
    try:
        switched, wrong = lens_due.switches(base.root).usable, lens_due.wrong_switches(base.root)
    except lens_due.Unreadable as exc:
        return run.fail("G.4", str(exc))
    for lens_id, why in wrong.items():
        run.finding("G.4", LENS_SWITCH, lens_id, why, date=base.today)
    for lens_id, said in switched.items():
        if lens_id not in wrong and said["status"] != "active" and _empty(str(said.get("reason") or "")):
            run.finding("G.4", MISSING_REASON, lens_id, f"the lens is switched to {said['status']} without a reason: "
                        f"`lenses:` in {lens_due.CONFIG.as_posix()}", key=f"archive-reason:lens:{lens_id}",
                        date=day_of(str(said.get("since") or "")) or base.today)
    run.finish("G.4")


# --- G.5 lenses their own runs paused ------------------------------------------------------


LENS_PAUSED = "agent-lens-compatibility"


def paused_lenses(run: Run) -> None:
    """One question per lens, whether or not any lens is due: a paused one never is. A
    question ends on proof that the pause is over, never on not finding the lens."""
    base = run.base
    asked = [item.subject for item in base.standing(LENS_PAUSED)]
    if not asked and not (base.root / lens_due.LENSES_DIR).is_dir():
        return run.finish("G.5", detail="no lens registry")
    try:
        now = dict(lens_due.paused(base.root, base.today))
        over = {lens_id: lens_due.pause_over(base.root, lens_id, base.today) for lens_id in asked if lens_id not in now}
        unread = lens_due.unreadable(base.root)
    except lens_due.Unreadable as exc:
        return run.fail("G.5", str(exc))
    for lens_id, since in now.items():
        run.finding("G.5", LENS_PAUSED, lens_id, f"`{lens_id}` was rejected {lens_due.PAUSE_AFTER} times in a row, "
                    f"the third time on {since}", date=since)
    for lens_id, why in over.items():
        if why:
            run.close("G.5", LENS_PAUSED, lens_id, why)
    run.finish("G.5", detail=f"cannot be read, so not looked at: {', '.join(sorted(unread))}" if unread else "")
