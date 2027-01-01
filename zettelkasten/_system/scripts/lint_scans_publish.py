"""`publish`: what the run found, as questions in the owner's queue.

A class of defects is one standing question that lists its newest members and
counts the rest, so four hundred unlinked notes are one decision and not four
hundred. What the owner answers one by one — a pair of twins, a decision that
left a principle — is an item each. Everything here goes through
`standing_items`, which is why publishing the same night twice writes nothing.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import standing_items
from lint_scans_base import Base, day_of, moment_of, one_line
from lint_scans_run import LOOKED, SETTLING

LISTED = 20
SHOW = "python3 _system/scripts/lint_scans.py show"

# class -> (checks that must all have looked, what it is about, what the owner can do)
AGGREGATES = {
    "link-broken-unresolvable": (
        ("A.1",), "link target(s) match no file, thread or project of the base",
        "write the missing note, or take the link out where it stands"),
    "link-broken-2plus-candidates": (
        ("A.1",), "link target(s) could mean more than one note", "say which note each link means"),
    "link-to-retired-engine-doc": (
        ("A.1",), "engine document(s) your notes link are gone from the engine; their content has a new home",
        "point the links at the new home, or take them out"),
    "frontmatter-unfixable-schema": (
        ("A.2",), "note(s) have a frontmatter that does not parse or lacks what nothing else can supply",
        "put the frontmatter right by hand"),
    "frontmatter-fence-misplaced": (
        ("A.2",), "note(s) have a frontmatter whose closing fence cannot be placed with certainty",
        "close the frontmatter by hand, above the first line of the body"),
    "orphan-file": (
        ("A.5",), "file(s) nothing refers to: no hub, thread, note or processed source",
        "link them from where they belong, or archive them"),
    "thread-stale-warn": (
        ("B.1",), "open thread(s) have been silent past the warning threshold of their status",
        "close, snooze or move each on"),
    "thread-stale-escalate": (
        ("B.1",), "open thread(s) have been silent so long that a decision is due", "close, snooze or move each on"),
    "thread-hub-linkage-backfill": (
        ("B.2",), "open thread(s) have no hub although one seems to hold their subject",
        "say which hub each belongs to, or that it needs none"),
    "orphan-clarification-escalate": (
        ("B.3",), "question(s) of this queue have been open for over three weeks",
        "go through them with /minder:mem:resolve-clarifications"),
    "applied-pending": (
        ("B.3",), "answered question(s) were never applied",
        "let /minder:mem:resolve-clarifications apply them, or drop the answer"),
    "orphan-note": (
        ("D.3",), "knowledge note(s) no hub, record, thread or other note links to",
        "link them from a hub, or archive them"),
    "hub-stale-vs-material": (
        ("D.4",), "hub(s) do not say what their newer notes add", "bring the synthesis up to date"),
    "principle-stale": (
        ("F.1",), "principle(s) have not been reviewed for over half a year", "reread them and set `last_reviewed`"),
    "archive-note-missing": (
        ("G.1",), "archived note(s) do not say why they were archived", "add a `## Archive Note`"),
    "archive-reason-missing": (
        ("G.2", "G.3", "G.4"), "archived entry(ies) of registries, tasks and this queue give no reason",
        "fill in the reason where each stands"),
}
_INDEX = "run /minder:mem:maintain, which writes the catalogue"
_HUBS = "put the hub's frontmatter right"
_AXES = "fix the slug against the axis list in `_system/registries/lenses/cognitive-model/prompt.md`"
# States of the engine's own files and of the names in the tree. What happened in
# one night (a tick unmeasured, a delivery undone, a bad manifest) is not here: its
# finding is gone the next day, and the question must not leave with it.
AGGREGATES.update({
    "index-missing": (("A.6",), "catalogue is missing", _INDEX),
    "index-stale": (("A.6",), "catalogue is behind the notes", _INDEX),
    "index-frontmatter-malformed": (("A.6",), "catalogue was not written by its program", _INDEX),
    "task-aggregation-orphans": (("A.6.1",), "task list is incomplete", "run /minder:mem:process --reconcile-tasks"),
    "hub-index-incomplete": (("A.6.2",), "hub index is incomplete", "run /minder:mem:maintain"),
    "calendar-aggregation-orphans": (
        ("A.6.3",), "calendar is incomplete", "run /minder:mem:process --reconcile-calendar"),
    "hub-kind-unknown": (("A.9",), "hub(s) declare a `hub_kind` that does not exist", _HUBS),
    "hub-chronological-map-mode-unknown": (("A.9",), "hub(s) declare a map mode that does not exist", _HUBS),
    "hub-derived-map-markers-missing": (
        ("A.9",), "hub(s) with a derived map have no place for it", "run /minder:mem:maintain, or "
        "`python3 _system/scripts/render_hub_maps.py --apply`"),
    "hub-excluded-arrays-length-mismatch": (
        ("A.9",), "hub(s) list exclusions and reasons of different length", _HUBS),
    "hub-excluded-id-unresolvable": (
        ("A.9",), "hub(s) exclude a record that is not there", "drop the entry, or give the record's new name"),
    "hub-trajectory-derived-policy": (
        ("A.9",), "hub(s) of a trajectory or a domain have a derived map",
        "make the map curated, or keep it derived on purpose"),
    "portable-name-collision": (
        ("A.10",), "inbox name(s) cannot be made portable: the clean name is taken or empty", "rename by hand"),
    "portable-name-escape": (
        ("A.10",), "tracked path(s) cannot exist on Windows and nothing points at them",
        "rename each together with whatever mentions it"),
    "source-layout-split-name": (
        ("A.10a",), "inbox folder(s) look like one name split in two, and which parts belong together is unclear",
        "rejoin them by hand"),
    "source-format-anomaly": (
        ("A.10a",), "inbox folder(s) hold several files and none is named as the transcript, so no run reads them",
        "name the one to read `transcript.md`, or give each recording a folder of its own"),
    "registry-unreadable": (
        ("A.7",), "registry(ies) of your own labels cannot be read whole, so a note with a label nobody knows is left "
        "as it is", "put the named line right, in the form the file describes above its table"),
    "lens-switch-unusable": (
        ("G.4",), "switch(es) of a lens in `_system/state/insights-config.yaml` cannot be followed",
        "put the named line right: the id as `lens_due.py --list` prints it, and `status:` active, paused or draft"),
    "content-type-missing": (
        ("A.11",), "note(s) have a content potential and no `content_type`", "set the type"),
    "content-angle-missing": (
        ("A.11",), "group of notes has a content potential and no angle",
        "nothing by hand: /minder:mem:content --maintain proposes one for each"),
    "batch-not-integrated": (
        ("A.12",), "gap between what process produced and what maintain took in", "run /minder:mem:maintain"),
    "process-compatibility": (
        ("A.14",), "selector(s) of the constitution check match nothing", "compare the field the step selects on with "
        "the frontmatter the layer has"),
    "core-bloat": (
        ("F.6",), "sign that compression is eroding", "decide which core principles follow from another one"),
    "cognitive-axes-malformed": (("F.8",), "principle(s) have `cognitive_axes` that is not a list of slugs", _AXES),
    "cognitive-axes-unknown-slug": (("F.8",), "principle(s) name an axis that does not exist", _AXES),
    "cognitive-axes-duplicate": (("F.8",), "principle(s) name an axis twice", _AXES),
    "cognitive-hub-sensitivity-mismatch": (
        ("F.8",), "sensitive principle(s) stand in a hub that is not marked sensitive",
        "set `is_sensitive: true` and `audience_tags: []` on the hub"),
})
# Classes whose members a model weighed: those it could not clear go to the owner.
_JUDGED = {"B.1": ("stale", "unknown"), "B.2": ("raise", "unknown"), "D.4": ("raise", "unknown")}

# Findings and answers the owner decides one at a time.
SINGLE_FINDINGS = {
    "evidence-trail-compact": (
        "The Evidence Trail of this principle has grown too long to read: {detail}. Compacting folds entries older "
        "than a year into a summary.", "/minder:mem:resolve-clarifications compacts it, or leaves it as it is."),
    "principle-automerge-llm": (
        "This principle candidate {detail}. Nothing has been merged: only what the owner said in person merges by "
        "itself, and only into a principle of the same type and scope.", "decide with /minder:mem:resolve-clarifications whether the two are one."),
    "agent-lens-compatibility": (
        "Every output of this lens is being turned down by the validator, so the schedule passes it over: {detail}. "
        "What it wrote, and the reason each time, is in `_system/state/agent-lens-rejected/` and "
        "`_system/state/log_agent_lens.md`.",
        "nothing has to be done: the lens rests, and an answer with `suppress-until` quiets the question. "
        "`/minder:mem:agent-lens --lens <id>` runs it once by hand, and one accepted run puts it back on schedule and "
        "closes the question. A lens that came with the engine is repaired upstream; "
        "`/minder:mem:resolve-clarifications` drafts the note about it. The prompt of a lens of your own is yours to "
        "correct."),
}
SINGLE_ANSWERS = {
    "D.1": (("same", "unknown"), "These two notes look like one told twice. Nothing has been merged."),
    "E.1": (("raise", "unknown"), "The focus in SOUL.md and what the last two weeks were about have come apart."),
    "F.2": (("raise", "unknown"), "The constitution has changed, and what was decided or observed no longer clearly "
                                  "agrees with it."),
    "F.5": (("raise", "unknown"), "This principle candidate seems to repeat a principle or an edge case of one. "
                                  "Nothing has been merged."),
}

STEP_SKIPPED = "routine-step-skipped"


def _body(source: str, action: str, context: list, resolve: str) -> str:
    return "\n".join([f"**Source:** /minder:mem:lint {source}", f"**Suggested action:** {action}",
                      "**Confidence tier:** surfaced", "", "**Context:** " + context[0], "", *context[1:], "",
                      f"**To resolve:** {resolve}"])


def members(state: dict, cls: str) -> list:
    """Everything of a class the run found, newest first: findings, and what the
    model could not clear."""
    out = [f for f in state["findings"] if f["class"] == cls]
    for answer in state["answers"].values():
        about, scan = answer["question"]["about"], answer["question"]["scan"]
        if about["class"] == cls and scan in _JUDGED and answer["verdict"] in _JUDGED[scan]:
            unsure = " (not certain)" if answer["verdict"] == "unknown" else ""
            out.append({"class": cls, "scan": scan, "subject": about["subject"], "date": about["date"],
                        "detail": f"{about.get('detail', '')} — {one_line(answer['evidence'], 240)}{unsure}",
                        "question": answer["question"]})
    return sorted(sorted(out, key=lambda f: f["subject"]), key=lambda f: f.get("date", ""), reverse=True)


def line_of(member: dict) -> str:
    said = one_line(member["detail"], 1200)
    return f"- `{member['subject'].replace('`', '')}`" + (f" — {said}" if said else "")


def told(member: dict) -> str:
    """The same line for whoever runs the checks: with the repair it offers."""
    return line_of(member) + (f" ⇒ {member['repair']}" if member.get("repair") else "")


def _publish_class(base: Base, state: dict, cls: str) -> str | None:
    scans, what, resolve = AGGREGATES[cls]
    results = [state["results"].get(scan, {}) for scan in scans]
    looked = [r for r in results if r.get("status") in LOOKED]
    found = [m for m in members(state, cls) if not base.covered(cls, m["subject"])
             and not ("question" in m and _already_done(base, m["question"]))]
    subject = f"lint-{scans[0].lower()}"
    if len(looked) < len(scans):
        # Half a look can neither close the question nor shorten its list: both
        # would read as progress nobody made.
        return None
    if not found:
        done = standing_items.close(base.root, cls, subject, f"the last look found none left: {', '.join(scans)}",
                                    "dismiss")
        return "closed" if done else None
    if (cls, subject) in base.suppressed:
        return None  # the owner asked not to hear about the whole class for now
    rest = len(found) - LISTED
    listed = [line_of(m) for m in found[:LISTED]] + ([f"- … and {rest} more"] if rest > 0 else [])
    notes = [r["note"] for r in results if cls in ("orphan-clarification-escalate", "applied-pending") and r.get("note")]
    body = _body(f"scan {', '.join(scans)}", "dismiss", [f"{len(found)} {what}. Newest first:", *listed]
                 + (["", f"By age: {notes[0]}."] if notes else []),
                 f"{resolve}. The question follows the base by itself and leaves the queue when nothing is left; an "
                 f"answer with `suppress-until` on one subject takes it off the list. The whole list, inside a lint "
                 f"run: `python3 _system/scripts/lint_scans.py run --only {','.join(scans)}`, then `{SHOW} {cls}`.")
    return standing_items.upsert(base.root, cls, subject, body, str(base.today))


def _already_done(base: Base, question: dict) -> bool:
    """The skill merged the pair, or gave the thread its hub, after the answer."""
    about = question["about"]
    if question["scan"] == "D.1":
        texts = [base.text(rel) for rel in about["paths"]]
        return any(not text or re.search(r"(?m)^status:\s*[\"']?(merged-into|archived)\b", text.split("\n---", 1)[0])
                   for text in texts)
    if question["scan"] == "B.2":
        thread = next((t for t in base.threads[0] if t.id == about["subject"]), None)
        return thread is None or bool(thread.fields.get("hub", "").strip("`_()[] -—"))
    return False


def _publish_singles(base: Base, state: dict) -> Counter:
    done: Counter = Counter()
    standing = set()

    def raise_one(cls: str, subject: str, scan: str, context: list, resolve: str) -> None:
        standing.add((cls, standing_items.plain(subject)))
        if not base.covered(cls, subject):
            done[standing_items.upsert(base.root, cls, subject, _body(f"scan {scan}", "dismiss", context, resolve),
                                       str(base.today))] += 1

    for finding in state["findings"]:
        text, resolve = SINGLE_FINDINGS.get(finding["class"], ("", ""))
        if text and state["results"].get(finding["scan"], {}).get("status") in LOOKED:
            raise_one(finding["class"], finding["subject"], finding["scan"],
                      [text.format(detail=finding["detail"])], resolve)
    for answer in state["answers"].values():
        question = answer["question"]
        verdicts, text = SINGLE_ANSWERS.get(question["scan"], ((), ""))
        if answer["verdict"] not in verdicts or _already_done(base, question):
            continue
        about = question["about"]
        # F.2 is one question about many decisions, and only the evidence names them.
        said = " ".join(answer["evidence"].split()) if question["scan"] == "F.2" else one_line(answer["evidence"], 600)
        context = [f"{text} Judged {'uncertain' if answer['verdict'] == 'unknown' else answer['verdict']}: {said}"]
        # A question against many notes shows the one it is about; the evidence names the rest that matter.
        context += [f"- `{ref}`" for ref in question["refs"][:about.get("shown", LISTED)]]
        raise_one(about["class"], about["subject"], question["scan"], context,
                  "decide with /minder:mem:resolve-clarifications.")
    for cls, subject, why in _over(state):
        item = next((i for i in base.standing(cls) if i.subject == subject), None)
        # The owner's words on it are a conversation, and not the program's to end.
        if item and not item.written_in and (cls, subject) not in standing:
            done["closed"] += standing_items.close(base.root, cls, subject, why, "dismiss")
            standing.add((cls, subject))
    return done


def _over(state: dict) -> list:
    """(type, subject, why) of the questions whose reason is gone, by the checks that looked."""
    out = [(each["scan"], each["class"], each["subject"], each["why"]) for each in state["over"]]
    for answer in state["answers"].values():
        scan, about = answer["question"]["scan"], answer["question"]["about"]
        if scan in SINGLE_ANSWERS and answer["verdict"] in SETTLING:
            out.append((scan, about["class"], about["subject"], f"looked at again: {one_line(answer['evidence'], 600)}"))
    return [(cls, standing_items.plain(subject), why) for scan, cls, subject, why in out
            if state["results"].get(scan, {}).get("status") in LOOKED]


def _remember_tasks(base: Base, state: dict) -> None:
    """A task is seen coming in only once, so that it was reported is written down."""
    base.remember([{"scan": "G.3", "subject": f["subject"], "verdict": "reported"} for f in state["findings"]
                   if f["scan"] == "G.3" and ("G.3", f["subject"]) not in base.judgements])


# --- the question about a routine that skipped a step ---------------------------------------


def _routine_steps(base: Base) -> dict:
    """Routine -> [(moment, steps missing in it)] of the measured ticks, oldest first."""
    registry = (base.repo or base.root.parent) / "scripts/scheduler/run-steps.json"
    try:
        ticks = json.loads(Path(registry).read_text(encoding="utf-8"))["ticks"]
    except (OSError, ValueError, KeyError):
        return {}
    out: dict = {}
    for row in base.jsonl("_system/state/tick-telemetry.jsonl"):
        at = moment_of(row.get("ts"))
        if at is None or not isinstance(row.get("steps_complete"), bool):
            continue
        missing = [str(step) for step in row.get("steps_missing") or []]
        for routine in ticks.get(row.get("tick"), []):
            own = [step.partition("/")[2] for step in missing if step.startswith(routine + "/")]
            # Incomplete with no step named: the check itself broke, for every routine of the tick.
            unverified = not row["steps_complete"] and not missing
            out.setdefault(routine, []).append((at, own or (["unverified"] if unverified else [])))
    return {routine: sorted(rows, key=lambda r: r[0]) for routine, rows in out.items()}


def settle_routines(base: Base) -> Counter:
    """Archive the question when a later tick did every step, and raise it again
    from the telemetry when the tick could not write it itself."""
    done: Counter = Counter()
    for routine, rows in _routine_steps(base).items():
        item = next((i for i in base.queue if i.type == STEP_SKIPPED and not i.resolved and i.subject == routine), None)
        at, missing = rows[-1]
        if item is None:
            if missing and not base.covered(STEP_SKIPPED, routine):
                body = _body("scan A.13", "fix-process",
                             [f"The latest measured run of `{routine}`, at {at:%Y-%m-%d %H:%M} UTC, ended without proof "
                              f"of every mandatory step. Not proven:", *(f"- `{step}`" for step in missing)],
                             "nothing by hand if the next run is complete — the nightly lint then archives this "
                             "question. If it stays, the named step is what to look at.")
                done[standing_items.upsert(base.root, STEP_SKIPPED, routine, body, str(at.date()))] += 1
            continue
        as_of = next((day_of(line) for line in item.lines if line.startswith(standing_items.AS_OF)), None)
        if missing or as_of is None:
            continue
        # The question carries a day, not an hour: on that day itself a clean tick
        # proves something only when it came after the one that skipped the step.
        later = any(was < at and lost and was.date() >= as_of for was, lost in rows[:-1])
        if later or at.date() > as_of:
            done["closed"] += standing_items.close(
                base.root, STEP_SKIPPED, routine, f"the run of {at:%Y-%m-%d %H:%M} UTC did every mandatory step",
                "fix-process")
    return done


def publish(base: Base, state: dict) -> list:
    """Bring the queue up to date; what was done, one line each."""
    said = []
    _remember_tasks(base, state)
    for cls in AGGREGATES:
        outcome = _publish_class(base, state, cls)
        if outcome and outcome != "unchanged":
            said.append(f"{cls}: {outcome}")
    counts = _publish_singles(base, state)
    if state["results"].get("A.13", {}).get("status") in LOOKED:
        counts += Counter({f"{STEP_SKIPPED} {k}": v for k, v in settle_routines(base).items()})
    said += [f"one by one: {n} {what}" for what, n in sorted(counts.items()) if n]
    return said


def shown_state(state: dict) -> str:
    """What a publication was made from. The gate compares it with what the run holds
    now: an answer or a finding that came later makes another one due."""
    told_from = [state["findings"], state["answers"], state["over"],
                 {scan: result.get("status") for scan, result in state["results"].items()}]
    return hashlib.sha1(json.dumps(told_from, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def left_to_the_skill(state: dict) -> Counter:
    """Findings that reach the owner only through the skill's own routing."""
    return Counter((f["scan"], f["class"]) for f in state["findings"]
                   if f["class"] not in AGGREGATES and f["class"] not in SINGLE_FINDINGS)
