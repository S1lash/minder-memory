"""Scan F: the health of the constitution.

F.2, F.3, F.4 and the exact merge of F.5 are finished by the skill, not here. The
program says when they are due and, asked again after the work, looks at what the
work should have left behind — so «done» means the trace is there, not that
somebody said so.
"""

from __future__ import annotations

import difflib
import hashlib
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from _common import find_evidence_trail_bounds
from lint_scans_base import (CANDIDATES_REL, KNOWLEDGE, LOG_REL, PRINCIPLE, RECORD, STATE, Base, day_of, days_ago,
                             digest, moment_of, one_line, run_git)
from lint_scans_notes import newest
from lint_scans_run import DONE, FAILED, SETTLING, STRONG, Run, waiting_note
from lint_scans_state import _frontmatter

REVIEW_DAYS = 180
CORE_LIMIT, CORE_WATCH = 10, 8
TRAIL_LIMIT = 50
DRIFT_DAYS, DRIFT_CAP = 30, 90
_OUT_OF_USE = ("archived", "deprecated", "placeholder", "candidate")


def _principles(run: Run) -> list:
    return [n for n in run.base.of(PRINCIPLE) if n.fm is not None and n.get("status") not in _OUT_OF_USE]


def _trail(note) -> list:
    bounds = find_evidence_trail_bounds(note.body)
    return [line for line in note.body[slice(*bounds)].split("\n") if line.startswith("- ")] if bounds else []


def _same_week(base: Base, day) -> bool:
    return day is not None and day.isocalendar()[:2] == base.today.isocalendar()[:2]


def _raised_this_week(base: Base, kind: str) -> bool:
    return any(i.type == kind and _same_week(base, day_of(i.lines[0])) for i in base.queue + base.archive)


# --- when a check is due ----------------------------------------------------------------------


GATED = ("F.2", "F.3", "F.4", "F.7")


def due(scan: str, root, modes=(), started: str = "", now: datetime | None = None) -> tuple:
    """(whether the check is owed in a run opened now, the reason when it is not).

    The one place that decides it: the gate of the ledger asks here too, or the
    two would one day owe and skip the same check. Writes nothing into the base; for
    F.2 it brings the history of a short clone here, for without it there is nothing
    to tell a change by."""
    base = Base(root, notes=False)
    if now is not None:
        base.now, base.today = now, now.date()
    return _due(base, scan, frozenset(modes), started)


def _due(base: Base, scan: str, modes: frozenset, started: str) -> tuple:
    if scan not in GATED:
        raise ValueError(f"{scan} has no gate here")
    if "people-backfill" in modes:
        return False, "a people conversion runs only the scans of people"
    if "dry-run" in modes:
        return False, "a dry run writes nothing"
    if scan == "F.2":
        if "rescan-drift" in modes:
            return True, ""
        changes, error = _constitution_changes(base, _marker(base))
        return (True, "") if changes or error or _marker(base) is None else (False, UNCHANGED)
    if "weekly" in modes:
        return True, ""
    closed = {"F.3": _candidates_closed, "F.4": _month_closed, "F.7": _trails_closed}[scan](base, moment_of(started))
    return not closed, closed


def _week(base: Base) -> str:
    year, week = base.today.isocalendar()[:2]
    return f"{year:04d}-W{week:02d}"


def _candidate_archive(base: Base):
    return base.root / STATE / f"lint-context/weekly/{_week(base)}-principle-candidates-archived.jsonl"


def _candidates_closed(base: Base, started) -> str:
    return f"{_week(base)} already has its archive" if _candidate_archive(base).is_file() else ""


def _month_written(base: Base) -> bool:
    return bool(re.search(r"^## Constitution\b", base.text(f"{STATE}lint-context/monthly/{base.today:%Y-%m}.md"), re.M))


def _month_closed(base: Base, started) -> str:
    return f"{base.today:%Y-%m} already has its numbers" if _month_written(base) else ""


def _trails_closed(base: Base, started) -> str:
    if _raised_this_week(base, "evidence-trail-compact"):
        return "already raised this week"
    monday = base.now - timedelta(days=base.today.weekday() + 1)
    # Both stamps are whole seconds: an earlier run may end in the second this one began.
    ran = any(_same_week(base, at.date()) and (started is None or at <= started)
              and "F.7" in ((doc.get("stats") or {}).get("scans_executed") or [])
              for at, doc in base.manifests("lint", monday))
    return "already ran this week" if ran else ""


def unreviewed(run: Run) -> None:
    for note in _principles(run):
        seen = day_of(note.get("last_reviewed")) or note.created
        if seen and (run.base.today - seen).days > REVIEW_DAYS:
            run.finding("F.1", "principle-stale", note.id, f"last reviewed {seen}", date=seen)
    run.finish("F.1")


# --- F.2 ------------------------------------------------------------------------------------


MARKER = "f2_last_ran_at"


def _meaning(text: str) -> str:
    """A principle without what every check of a decision writes into it, and without the
    list of runtimes that load it. Citing a principle adds a line to its trail; counted
    as an edit, that line would send each night over the same decisions again because
    the night before did."""
    text = re.sub(r"(?m)^(last_applied|last_reviewed|modified):.*\n?|^applies_to:.*\n(?:[ \t]*- .*\n)*", "", text.replace("\r\n", "\n"))
    return re.split(r"(?m)^## Evidence Trail\b", text)[0].strip()


def _marker(base: Base) -> datetime | None:
    return moment_of(_frontmatter(base.text(LOG_REL)).get(MARKER) or "")


@dataclass
class Change:
    """One principle that reads differently now than at the marker."""

    id: str
    was: str                # "" for a new one
    now: str
    at: datetime            # its oldest commit since


def _in_use(text: str) -> bool:
    return bool(text) and _frontmatter(text).get("status") not in _OUT_OF_USE


def _nameless(text: str) -> str:
    """A principle's wording with its own name taken out: how a rename is told."""
    return text.replace(str(_frontmatter(text).get("id") or "\0"), "")


def _constitution_changes(base: Base, marker: datetime | None) -> tuple:
    """(what has changed in the principles in use since the marker, error). A principle
    that is gone, out of use or only renamed says nothing new about any decision."""
    if marker is None:
        return [], ""
    error = base.deepen()
    if error:
        return [], error
    root, since = base.root, marker.strftime("%Y-%m-%dT%H:%M:%SZ")
    # Without `--no-renames` git names only the new file of a renamed pair.
    done = run_git(root, "log", f"--since={since}", "--format=%x00%ct", "--name-only", "--no-renames", "--relative",
                   "--", *(f"0_constitution/{kind}/" for kind in ("axiom", "principle", "rule")))
    before = run_git(root, "rev-list", "-1", f"--before={since}", "HEAD")
    if done.returncode or before.returncode:
        return [], (done.stderr + before.stderr).strip() or "git log failed"
    oldest: dict = {}
    for block in done.stdout.split("\0")[1:]:
        stamp, *paths = [line for line in block.splitlines() if line]
        for path in paths:
            if path.endswith(".md") and "/_archived/" not in path and not path.endswith("/CONSTITUTION.md"):
                oldest[path] = min(int(stamp), oldest.get(path, int(stamp)))

    def read(rev: str, path: str) -> str:
        return _meaning(run_git(root, "show", f"{rev}:./{path}").stdout) if rev else ""

    texts = {path: (read(before.stdout.strip(), path), read("HEAD", path)) for path in oldest}
    moved = {}
    for was, now in texts.values():
        if was and not now:
            moved.update({_frontmatter(was).get("id"): was, _nameless(was): was})
    out = []
    for path, (was, now) in sorted(texts.items()):
        pid = str(_frontmatter(now).get("id") or path.rpartition("/")[2][:-3])
        was = was or moved.get(pid) or moved.get(_nameless(now)) or ""
        if _in_use(now) and _nameless(was) != _nameless(now):
            out.append(Change(pid, was, now, datetime.fromtimestamp(oldest[path], timezone.utc)))
    return out, ""


def _wording(change: Change) -> str:
    """The lines that differ, as they were and as they are."""
    was, now = change.was.split("\n"), change.now.split("\n")
    if not change.was:
        return f"It is new: «{one_line(_frontmatter(change.now).get('statement') or change.now, _WORDING)}»."
    lost, came = [], []
    for kind, a, b, c, d in difflib.SequenceMatcher(None, was, now, autojunk=False).get_opcodes():
        if kind != "equal":
            lost += was[a:b]
            came += now[c:d]
    lost, came = (one_line("\n".join(dict.fromkeys(filter(str.strip, side))), _WORDING) for side in (lost, came))
    return f"Was: «{lost}». Now: «{came}»."


_WORDING = 800
UNCHANGED = "no principle reads differently since the last look"
DRIFT = "principle-drift-retro"
_WATCHED = "observations since "


def _principle_text(run: Run, pid: str) -> str:
    return next((_meaning(n.text) for n in run.base.of(PRINCIPLE) if n.id == pid), "")


def _late_drift(run: Run) -> None:
    """Bring to the queue what an earlier run judged and did not publish, unless the
    principle has changed since: then it is asked about again. And let go the
    questions about what is no longer there."""
    base = run.base
    for (scan, name), row in base.judgements.items():
        text = _principle_text(run, name) if scan == "F.2" and row.get("verdict") not in SETTLING else ""
        if not text or row.get("hash") != digest(text) or base.covered(DRIFT, name) \
                or any(item.subject == name for item in base.standing(DRIFT)):
            continue
        answered, told = base.answered(DRIFT, name), day_of(row.get("at"))
        if not (answered and told and answered >= told):
            run.carry("F.2", {"name": name, "cls": DRIFT, "subject": name, "refs": [name]}, row)
    there = {n.id for n in _principles(run)} | {n.stem for n in base.of(KNOWLEDGE) if not n.archived}
    for item in base.standing(DRIFT):
        if item.subject not in there and not item.subject.startswith(_WATCHED):
            run.close("F.2", DRIFT, item.subject, f"{item.subject} is no longer in use")


def drift(run: Run) -> None:
    base = run.base
    if "dry-run" in run.modes:
        return run.close_gate("F.2", _due(base, "F.2", run.modes, run.started)[1])
    _late_drift(run)
    asked = next((int(m.split("=", 1)[1]) for m in run.modes if re.fullmatch(r"days=\d+", m)), DRIFT_DAYS) \
        if "rescan-drift" in run.modes else 0
    marker = _marker(base)
    move = f"write `{MARKER}: {run.started or 'the start of this run'}` into the frontmatter of log_lint.md"
    if marker is None and not asked:
        return run.finish("F.2", FAILED, f"no earlier look to compare the constitution with: {move}")
    changes, error = _constitution_changes(base, marker)
    if error:
        return run.fail("F.2", error)
    # A run that went by the changed principles is over once its marker has moved: what
    # the owner asked to look at again was looked at.
    if not changes and (not asked or run.marks.get("F.2")):
        # Moving the marker is not an answer: what this run asked still waits for one.
        run.questions += [q for q in run.prior.get("questions", ()) if q["scan"] == "F.2" and q["id"] not in run.answers]
        looked = run.looked("F.2") or any(each["scan"] == "F.2" for each in run.over)
        return run.finish("F.2", detail=UNCHANGED) if looked else run.close_gate("F.2", UNCHANGED)
    decisions = [n for n in newest(base.of(KNOWLEDGE)) if "decision" in n.items("types") and n.created
                 and not n.archived]
    observations = [n for n in newest(base.of(RECORD)) if "/observations/" in n.rel and n.created]
    if not changes:
        _ask_all(run, decisions, observations, days_ago(base.today, asked))
        return run.finish("F.2")
    idle, run.marks["F.2"] = 0, sorted(change.id for change in changes)
    for change in changes:
        age = math.ceil((base.now - change.at).total_seconds() / 86400)
        since = days_ago(base.today, max(asked, min(DRIFT_CAP, max(DRIFT_DAYS, age))))
        made, seen = ([n.stem for n in notes if n.created >= since] for notes in (decisions, observations))
        if not made and not seen:
            idle += 1
        elif _answered_here(run, change):
            continue
        elif not base.covered(DRIFT, change.id):
            run.ask("F.2", change.id, f"This principle reads differently now. {_wording(change)}"
                    f"{_still_open(base, change.id)} Since {since} there are {len(made)} decision(s) "
                    f"and {len(seen)} observation(s), listed by id. Name those the change bears "
                    "on, and check only them with /minder:mem:check-decision. raise: name the ones that go against the "
                    "principle now; clear: say how many you looked at and how many you checked.",
                    [change.id, *made, *seen], cls=DRIFT, subject=change.id, date=change.at.date(),
                    state=digest(change.now), shown=1)
    run.finish("F.2", then=move, detail=f"{idle} changed principle(s) with nothing decided or observed since"
               if idle else "")


def _answered_here(run: Run, change: Change) -> bool:
    """Whether this run has the answer already. The question cannot be compared word for
    word: it quotes the journal, and the answer is in the journal now."""
    known = run.answers.get(f"F.2:{change.id}")
    return bool(known and known["question"]["about"].get("state") == digest(change.now))


def _still_open(base: Base, pid: str) -> str:
    """What the owner is already asked about this principle: a later change must not
    end that question by being harmless itself."""
    if not any(item.subject == pid for item in base.standing(DRIFT)):
        return ""
    said = " ".join(str(base.judgements.get(("F.2", pid), {}).get("evidence") or "").split())
    return f" An earlier change of it already has an open question: «{said}». Check what it names again too, and " \
           "name it once more if it still disagrees; clear means that none of it does."


def _ask_all(run: Run, decisions: list, observations: list, since) -> None:
    """A look back the owner asked for while no principle has changed: every decision."""
    for note in decisions:
        if note.created >= since and not run.base.covered(DRIFT, note.stem):
            run.ask("F.2", note.stem, "Does this decision agree with the constitution as it reads now? Check it with "
                    "/minder:mem:check-decision. raise: it goes against a principle or trades one for another; "
                    "clear: it agrees, or no principle speaks of it.", [note.stem], cls=DRIFT, subject=note.stem,
                    date=note.created)
    watched = [n.stem for n in observations if n.created >= since]
    if watched:
        run.ask("F.2", f"observations-{since}", f"Which of these observations since {since} hold a conscious trade-off, "
                "and does each still agree with the constitution? raise: name the ones that do not; clear: all do.",
                watched, cls=DRIFT, subject=f"{_WATCHED}{since}", date=run.base.today, shown=0)


# --- F.3, F.4 ----------------------------------------------------------------------------------


def candidate_batch(run: Run) -> None:
    base, scan = run.base, "F.3"
    owed, why = _due(base, scan, run.modes, run.started)
    if not owed and not run.unfinished(scan):
        return run.close_gate(scan, why)
    archive = _candidate_archive(base)
    waiting = base.jsonl(CANDIDATES_REL)
    kind = "principle-candidate-batch"
    missing = [] if _raised_this_week(base, kind) else [f"raise the `{kind}` item"]
    if waiting:
        noise = sum(bool(row.get("suggested_noise")) for row in waiting)
        run.finding(scan, kind, _week(base), f"{len(waiting)} candidate(s) wait for the owner"
                    + (f", {noise} of them marked as likely noise" if noise else ""), date=base.today)
        # A batch that came after this week's item is not in it.
        missing = [f"raise a `{kind}` item for the candidates no item of this week lists"]
    if waiting or not archive.is_file():
        missing.append(f"archive the buffer with archive_buffer.py --week {_week(base)}")
    if not waiting and not run.unfinished(scan):
        return run.finish(scan, detail="no candidates")
    run.finish(scan, FAILED if missing else DONE, "still to do: " + ", ".join(missing) if missing else "")


def month(run: Run) -> None:
    base, scan = run.base, "F.4"
    owed, why = _due(base, scan, run.modes, run.started)
    if not owed and not run.unfinished(scan):
        return run.close_gate(scan, why)
    name = f"{base.today:%Y-%m}"
    if _month_written(base):
        return run.finish(scan, DONE)
    run.finish(scan, FAILED, f"still to do: the `## Constitution` block in lint-context/monthly/{name}.md")


# --- F.5 --------------------------------------------------------------------------------------------


def _plain(text) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", str(text or "").lower()).split())


_PAUSE = re.compile(r"[,;:.!…]+(?=\s|$)|(?<!\d)\s[—–]\s|\s[—–]\s(?!\d)")


def _verbatim(*parts) -> str:
    """A text as two of them are compared word for word. Case, spaces and which sign makes
    a pause do not matter; where the pause stands does, and so does every other sign:
    «< 5» is not «> 5», and a comma moved turns a ban into its opposite."""
    text = " , ".join(unicodedata.normalize("NFC", str(part)).strip() for part in parts if part)
    return re.sub(r"(?: ,)+(?= )", " ,", f" {' '.join(_PAUSE.sub(' , ', f' {text} ').lower().split())} ").strip(" ,")


def _merge_recorded(run: Run, pid: str) -> bool:
    note = next((n for n in run.base.of(PRINCIPLE) if n.id == pid), None)
    today = {str(run.base.today), str(moment_of(run.started).date()) if run.started else ""}
    return note is not None and any("automerge-exact" in line and str(day_of(line)) in today for line in _trail(note))


MERGE = "principle-automerge-llm"


def _said_by(row: dict) -> str:
    return _verbatim(row.get("hypothesis"), row.get("observation"))


def _candidate_name(row: dict) -> str:
    text = _plain(f"{row.get('hypothesis') or ''} {row.get('observation') or ''}")
    return f"{row.get('date')}/{row.get('session_id')}-{hashlib.sha1(text.encode('utf-8')).hexdigest()[:6]}"


def _kept_apart(row: dict, same: list) -> str:
    """Why a candidate is not merged by itself into the principles that say its very
    words; "" when it is (CONSTITUTION.md §8.1). One that names no scope is personal."""
    if row.get("origin") != "personal":
        return f"its origin is {one_line(row.get('origin') or 'not stated', 40)}"
    if len(same) > 1:
        return "more than one principle says them"
    for field, own in (("type", row.get("suggested_type") or "unknown"), ("scope", row.get("scope") or "personal")):
        if own != same[0].get(field):
            return f"its {field} is {one_line(own, 40)}, the principle's {one_line(same[0].get(field) or 'not stated', 40)}"
    return ""


def merges(run: Run) -> None:
    base, scan = run.base, "F.5"
    principles = _principles(run)
    by_statement: dict = {}
    for note in principles:
        by_statement.setdefault(_verbatim(note.get("statement")), []).append(note)
    by_statement.pop("", None)
    exact, offered, buffered = [], [], set()
    rows, told = base.jsonl(CANDIDATES_REL), {}
    for row in rows:
        told.setdefault(_candidate_name(row), set()).add(_said_by(row))
    for row in rows:
        text = _plain(f"{row.get('hypothesis') or ''} {row.get('observation') or ''}")
        name = _candidate_name(row)
        if len(told[name]) > 1:         # two of one session that differ in a sign alone
            name += "-" + hashlib.sha1(_said_by(row).encode("utf-8")).hexdigest()[:6]
        subject, when = f"candidate {name}", day_of(row.get("date"))
        buffered.add(subject)
        same = by_statement.get(_said_by(row), [])
        if same:
            why = _kept_apart(row, same)
            if not why:
                exact.append(same[0].id)
                run.finding(scan, "principle-automerge-exact", same[0].id,
                            f"candidate {name} says the same word for word", key=f"candidate:{name}", floor=STRONG,
                            date=when)
            elif not base.covered(MERGE, subject) and not base.answered(MERGE, subject):
                run.finding(scan, MERGE, subject, "says the same word for word as "
                            f"{', '.join(f'`{note.id}`' for note in same)}, and {why}", date=when)
        elif not row.get("suggested_noise") and not base.covered(MERGE, subject):
            near = [n for n in principles if n.get("domain") == row.get("suggested_domain")]
            offered.append(dict(
                name=name, ask="Is this candidate already said by a principle, or an edge case of one? Judge it as F.5 "
                "describes. raise: the owner has to decide on a merge now; clear: it is new or noise, and waits "
                "for the weekly batch, or it has been merged.", refs=[subject] + [n.id for n in near],
                cls=MERGE, subject=subject, date=when, shown=1,
                state=digest(text, *sorted(_meaning(n.text) for n in near))))
    for item in base.standing(MERGE):
        if item.subject not in buffered:
            run.close(scan, MERGE, item.subject, "the candidate has left the buffer")
    remaining = run.weigh(scan, offered)
    left = [p for p in run.marks.get(scan, []) if p not in exact and not _merge_recorded(run, p)]
    run.marks[scan] = sorted(set(exact) | set(run.marks.get(scan, [])))
    then = "; ".join(filter(None, [
        f"merge the exact match(es) into {', '.join(sorted(set(exact)))}" if exact else "",
        f"no `automerge-exact` entry of today in {', '.join(left)}" if left else ""]))
    run.finish(scan, then=then, detail=waiting_note(remaining, "candidate(s)"), remaining=remaining)


# --- F.6, F.7 -------------------------------------------------------------------------------------------


def core_size(run: Run) -> None:
    core = [n for n in run.base.of(PRINCIPLE) if n.get("core") is True and n.get("status") != "placeholder"]
    if len(core) > CORE_LIMIT:
        run.finding("F.6", "core-bloat", "core size", f"the core has grown to {len(core)} principles", key="core-bloat")
    run.finish("F.6", detail=f"{len(core)} in the core: a line for the monthly summary"
               if CORE_WATCH < len(core) <= CORE_LIMIT else "")


def long_trails(run: Run) -> None:
    scan, kind = "F.7", "evidence-trail-compact"
    owed, why = _due(run.base, scan, run.modes, run.started)
    if not owed and not run.looked(scan):
        return run.close_gate(scan, why)
    long = set()
    for note in run.base.of(PRINCIPLE):
        entries = len(_trail(note))
        if entries > TRAIL_LIMIT:
            long.add(note.id)
            run.finding(scan, kind, note.id, f"{entries} entries in the Evidence Trail", date=note.modified)
    for item in run.base.standing(kind):
        if item.subject not in long:
            run.close(scan, kind, item.subject, f"its Evidence Trail is within {TRAIL_LIMIT} entries again")
    run.finish(scan)
