"""Checks that read the notes themselves: links, frontmatter, lists, references.

Each check says what it found and, for the few defects with exactly one right
answer, puts it right. A repair is a targeted edit of the lines concerned — the
owner's file is never dumped back from its parsed form.
"""

from __future__ import annotations

import re
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import lint_retired_doc_links as moved
import people_lib as pl
from _common import fenced_lines, find_evidence_trail_bounds, repair_misplaced_fence
from lint_scans_base import (HUB, KNOWLEDGE, PERSON, RECORD, Note, day_of, digest, folder_from, link_folder, link_target,
                             moment_of, norm, one_line, replace_links, run_git)
from lint_scans_pairs import CANDIDATE, likeliest, likeness, pair_names
from lint_scans_run import DEGRADED, SETTLING, STRONG, Run, waiting_note

# The day the archive contract began to ask for a reason; what was archived
# before it is history. Stated in _system/docs/lifecycle.md → Archive Contract.
ARCHIVE_CONTRACT_ADOPTED = day_of("2026-05-04")

LINKING = (RECORD, KNOWLEDGE, HUB, PERSON)
_LAYER_OF = {RECORD: "record", KNOWLEDGE: "knowledge", HUB: "hub", PERSON: "person"}
_SHOWN = 5


def names(stems) -> str:
    stems = list(stems)
    more = f" and {len(stems) - _SHOWN} more" if len(stems) > _SHOWN else ""
    return ", ".join(stems[:_SHOWN]) + more


def newest(notes) -> list:
    return sorted(notes, key=lambda n: (str(n.modified or ""), n.rel), reverse=True)


# --- A.2 frontmatter ------------------------------------------------------------


def _fence_misplaced(note: Note) -> bool:
    lines = note.text.split("\n")
    if lines[0].rstrip() != "---":
        return False
    for line in lines[1:]:
        if line.rstrip() == "---":
            return False
        if line.startswith("## "):
            return True
    return True


def _refenced(note: Note) -> str | None:
    """The note's text with the fence moved above the body, or None when the
    place is ambiguous. Tried on a copy: the note is written only by `rewrite`."""
    with tempfile.TemporaryDirectory(prefix="lint-fence-") as folder:
        copy = Path(folder) / "note.md"
        copy.write_bytes(note.text.encode("utf-8"))
        return copy.read_bytes().decode("utf-8").replace("\r\n", "\n") if repair_misplaced_fence(copy) else None


def _raw_value(note: Note, key: str) -> str:
    m = re.search(rf"^{key}:[ \t]*(\S.*?)[ \t]*$", note.text.split("\n---", 1)[0], re.M)
    return m.group(1) if m else ""


def _births(run: Run) -> dict:
    """Profile file name -> the day the person came into the base: the day of the
    decision that wrote the profile, else of the commit that brought the file. A short
    clone's oldest commit seems to bring every file it holds, so what is in it is older
    than anything seen here and has no day; nothing is fetched to look further."""
    base = run.base
    shallow = base.root / (run_git(base.root, "rev-parse", "--git-path", "shallow").stdout.strip() or "shallow")
    boundary = set(shallow.read_text(encoding="utf-8").split()) if shallow.is_file() else set()
    log = run_git(base.root, "log", "--no-renames", "--diff-filter=A", "--name-only", "-z",
                  "--format=%x01%H %ct", "--", "3_resources/people", "4_archive")
    days, older = {}, set()
    for part in log.stdout.split("\x01")[1:] if not log.returncode else ():     # newest first
        head, *added = [word.strip("\n") for word in part.split("\0")]
        commit, when = head.split()
        for rel in added:
            folder, _, name = unicodedata.normalize("NFC", rel).rpartition("/")
            if "people" not in folder.split("/"):
                continue
            if commit in boundary:
                older.add(name)
            days[name] = datetime.fromtimestamp(int(when), timezone.utc).date()
    days = {name: born for name, born in days.items() if name not in older}
    for row in base.jsonl(pl.JOURNAL_REL):
        moment = moment_of(row.get("ts"))
        # Taking a decision back may write a profile again; nobody is born of that.
        for edit in (row.get("edits") or []) if moment and row.get("action") != "detach" else ():
            if edit.get("kind") == "profile-create":
                days[_name(edit["path"]) + ".md"] = moment.astimezone(timezone.utc).date()
    return days


def _completed(note: Note, born=None) -> tuple:
    """(text with the keys filled in, what was filled in). `born` is the day of a
    profile that does not say its own."""
    text, said = note.text, []

    def put(key: str, value: str) -> None:
        nonlocal text
        text = pl.fm_replace_field(text, key, [f"{key}: {value}"])
        said.append(f"{key}: {value}")

    if born:
        put("created", str(born))
    created = str(born or "") or (_raw_value(note, "created") if note.get("created") else "")
    if not note.get("modified") and created:
        put("modified", created)
    if not note.get("layer"):
        put("layer", _LAYER_OF[note.kind])
    if note.get("tags") is None:
        put("tags", "[]")
    elif isinstance(note.get("tags"), str):
        put("tags", f"[{pl.yaml_scalar(note.get('tags'), flow=True)}]")
    return text, said


def frontmatter(run: Run) -> None:
    births = None                       # the history is read only when a profile has no date
    for note in run.base.of(*LINKING):
        if _fence_misplaced(note):
            text = _refenced(note)
            if text is None:
                run.finding("A.2", "frontmatter-fence-misplaced", note.stem,
                            f"a body heading stands inside the frontmatter, and where the fence belongs is "
                            f"ambiguous: {note.rel}", key=f"frontmatter:{note.rel}", date=note.modified)
                continue
            if not _apply(run, "A.2", note, text, "fence", "frontmatter-fence-repairable",
                          "the closing fence moves above the first body heading"):
                continue
        if note.fm is None:
            run.finding("A.2", "frontmatter-unfixable-schema", note.stem,
                        f"the frontmatter does not parse: {note.rel}", key=f"frontmatter:{note.rel}",
                        date=note.modified)
            continue
        born = None
        if note.kind == PERSON and not note.get("created"):
            births = _births(run) if births is None else births
            born = births.get(note.stem + ".md")
        asked = ("created",) if note.kind == PERSON else ("id", "created")
        missing = [k for k in asked if not note.get(k) and not (k == "created" and born)]
        if missing:
            run.finding("A.2", "frontmatter-unfixable-schema", note.stem,
                        f"no {' and no '.join(missing)}, and nothing to take it from: {note.rel}",
                        key=f"frontmatter:{note.rel}", date=note.modified)
        text, said = _completed(note, born)
        if said:
            _apply(run, "A.2", note, text, "keys", "frontmatter-incomplete", "; ".join(said))
    run.finish("A.2")


def _apply(run: Run, scan: str, note: Note, text: str, what: str, cls: str, repair: str) -> bool:
    """Write a repair under `--fix`, offer it otherwise. True when it was written."""
    if run.fix:
        if run.base.rewrite(note, text):
            run.repaired(scan, f"{what}:{note.rel}", note.rel, repair)
            return True
        run.finding(scan, cls, note.stem, f"{note.rel}: the repair could not be written cleanly and was taken back",
                    key=f"{cls}:{note.rel}", date=note.modified)
        return False
    run.finding(scan, cls, note.stem, f"{note.rel}: {repair}", key=f"{cls}:{note.rel}", floor=STRONG,
                repair=repair, date=note.modified)
    return False


# --- A.1 links ---------------------------------------------------------------------


def _moved_documents(run: Run) -> tuple:
    """One finding per retired engine document the notes still link, with the homes
    of its content. Answers which link targets those are, and what kept it from
    looking: such a link is then a broken one like any other."""
    read = {note.rel for note in run.base.of(*LINKING)}
    try:
        documents = moved.documents(run.base.root.parent)
        events = moved.scan(run.base.root, run.base.root.parent)
    except moved.CouldNotLook as why:
        return (lambda target: False), one_line(str(why), 300)
    for event in events:
        where = sorted(s for s in event["sources"] if s.rsplit(":", 1)[0] in read)
        if where:
            homes = "; ".join(event["new_homes"]) or "nowhere"
            run.finding("A.1", moved.CLASS, _name(event["doc"]), f"its content now lives in {homes}; linked at "
                        f"{names(where)}", key=f"{moved.CLASS}:{event['doc']}")
    return (lambda target: any(doc.named_by_wikilink(target) for doc in documents)), ""


def _name(path: str) -> str:
    return Path(path).stem


def links(run: Run) -> None:
    base = run.base
    is_moved, blind = _moved_documents(run)
    unknown: dict = {}                  # name -> folder the link means -> (note, folder as it is written)
    for note in base.of(*LINKING):
        for folder, target in {(link_folder(raw), link_target(raw)) for raw in note.links}:
            place = folder_from(note, folder)
            # An id stands in for a file name only where no file has that name.
            if target and not base.holds(place, target) \
                    and (target in base.names or target not in base.known_ids) \
                    and (target in base.names or not is_moved(target)):
                unknown.setdefault(target, {}).setdefault(place, []).append((note, folder))
    renames, repairs = {}, {}
    for target, folders in sorted(unknown.items()):
        unclear, could, said_in = {}, {}, set()
        for place, links_ in folders.items():
            notes, found = [note for note, _ in links_], base.fitting(place, target)
            if len(found) != 1:
                unclear.update((n.rel, n) for n in notes)
                could.update((n.rel, n.stem) for n in found)
                said_in.update({place.strip("/")} - {""})
                continue
            new, where = found[0].stem, newest(notes)
            for note, folder in links_:
                renames.setdefault(note.rel, {})[folder, target] = new
                repairs.setdefault(note.rel, (note, []))[1].append(f"[[{target}]] → [[{new}]]")
            if not run.fix:
                run.finding("A.1", "link-case-variant", target, f"the note is called {new}; linked from "
                            f"{names(n.stem for n in where)}", key=f"link:{f'{place}/' if place else ''}{target}",
                            floor=STRONG, repair=f"[[{target}]] → [[{new}]]", date=where[0].modified)
        if unclear:
            where = newest(unclear.values())
            said = f"linked from {names(n.stem for n in where)}" \
                + (f", as a file of {names(sorted(said_in))}" if said_in else "")
            # Two files of one name are told apart only by where they lie.
            called = sorted(could.values() if len(set(could.values())) == len(could) else could)
            run.finding("A.1", f"link-broken-{'2plus-candidates' if could else 'unresolvable'}", target,
                        f"{said}; could be {names(called)}" if could else said, key=f"link:{target}",
                        date=where[0].modified)
    if run.fix:
        for note, said in repairs.values():
            _apply(run, "A.1", note, replace_links(note.text, renames[note.rel]), "links", "link-case-variant",
                   "; ".join(sorted(set(said))))
    # Without the record nothing is unknown while every link leads somewhere.
    run.finish("A.1", *((DEGRADED, blind) if blind and unknown else (None, "")))


# --- A.3, A.4 repeated list entries ---------------------------------------------------


_BULLET_RE = re.compile(r"[-*] ")


def _without_repeated_questions(text: str) -> tuple:
    """A question is its bullet and all that hangs on it, and goes only when the same
    whole stands higher under the same heading. One that holds a code block stays."""
    lines = text.split("\n")
    fenced = fenced_lines(lines)
    level, seen, gone, i = 0, set(), set(), 0
    dropped = 0
    while i < len(lines):
        head = None if fenced[i] else re.match(r"^(#+)\s+(.*?)\s*$", lines[i])
        if head:
            depth, seen = len(head.group(1)), set()
            if depth in (2, 3) and head.group(2) == "Открытые вопросы":
                level = depth
            elif level and depth <= level:
                level = 0
        if not level or fenced[i] or not _BULLET_RE.match(lines[i]):
            i += 1
            continue
        start, last = i, i
        i += 1
        while i < len(lines):
            line = lines[i]
            # An unindented line right below continues the paragraph above it.
            if line[:1] in (" ", "\t") and line.strip() or line.strip() and last == i - 1 and not (
                    fenced[i] or line.startswith("#") or _BULLET_RE.match(line)):
                last = i
            elif line.strip():
                break
            i += 1
        block = tuple(line.rstrip() for line in lines[start:last + 1])
        if any(fenced[start:last + 1]):
            continue
        if block in seen:
            gone.update(range(start, last + 1))
            dropped += 1
        seen.add(block)
    return "\n".join(line for n, line in enumerate(lines) if n not in gone), dropped


def repeated_questions(run: Run) -> None:
    for note in run.base.of(HUB):
        text, dropped = _without_repeated_questions(note.text)
        if dropped:
            _apply(run, "A.3", note, text, "questions", "hub-duplicate-bullet",
                   f"{dropped} repeated open question(s) removed, the first of each kept")
    run.finish("A.3")


def repeated_threads(run: Run) -> None:
    for note in run.base.of(RECORD, KNOWLEDGE):
        threads = note.items("threads")
        once = list(dict.fromkeys(threads))
        if len(once) == len(threads) or not isinstance(note.get("threads"), list):
            continue
        text = pl.fm_replace_field(note.text, "threads",
                                   [f"threads: [{', '.join(pl.yaml_scalar(t, flow=True) for t in once)}]"])
        _apply(run, "A.4", note, text, "threads", "threads-duplicate",
               f"{len(threads) - len(once)} repeated thread id(s) removed")
    run.finish("A.4")


# --- A.5, D.3 nothing points here -------------------------------------------------------


def orphan_files(run: Run) -> None:
    """Notes and records. A day of metrics is found by its date and a draft by the
    content map, so neither is expected to be linked."""
    base = run.base
    for note in base.of(RECORD, KNOWLEDGE):
        if not base.named_in(note) and norm(note.stem) not in base.processed:
            run.finding("A.5", "orphan-file", note.stem, f"nothing refers to {note.rel}",
                        key=f"orphan-file:{note.rel}", date=note.created)
    run.finish("A.5")


def orphan_notes(run: Run) -> None:
    base = run.base
    for note in base.of(KNOWLEDGE):
        if not note.archived and not base.named_in(note):
            run.finding("D.3", "orphan-note", note.stem, f"no hub, record, thread or note links to {note.rel}",
                        key=f"orphan:{note.stem}", date=note.created)
    run.finish("D.3")


# --- D.1, D.2 -----------------------------------------------------------------------------


DEDUP = "dedup-surfaced"


def _settled_pairs(run: Run, names_of: dict, alike: set) -> None:
    """Questions about a pair that is a pair no longer."""
    where = {name: rel for rel, name in names_of.items()}
    notes = {n.rel: n for n in run.base.notes}
    for item in run.base.standing(DEDUP):
        a, _, b = item.subject.partition(" + ")
        pair = [notes.get(where.get(name, name)) or next(iter(run.base.by_name.get(norm(name), ())), None)
                for name in (a, b)]
        row = run.base.judgements.get(("D.1", f"{a}|{b}"), {})
        for name, note in zip((a, b), pair):
            if note is None or note.archived or note.get("status") in ("archived", "merged-into"):
                run.close("D.1", DEDUP, item.subject, f"{name} is no longer a note of its own")
                break
        else:
            same = row.get("hash") == digest(*(n.text for n in pair))
            if same and row.get("verdict") in SETTLING:
                run.close("D.1", DEDUP, item.subject, "the two were judged to be different")
            elif row and not same and (a, b) not in alike and likeness(*pair) < CANDIDATE:
                run.close("D.1", DEDUP, item.subject, "edited since, the two are no longer alike")


def duplicates(run: Run) -> None:
    if "scope=fast" in run.modes:
        return run.close_gate("D.1", "left out under scope=fast")
    pairs = likeliest(run.base)
    _settled_pairs(run, pair_names(run.base), {pair[:2] for pair in pairs})
    remaining = run.weigh("D.1", [
        dict(name=f"{a}|{b}", ask="Do these two notes tell the same thing? Read both. same: one could be merged "
             "into the other with nothing lost; different: each says something of its own.", refs=[a, b],
             cls=DEDUP, subject=f"{a} + {b}", date=max(str(note_a.created), str(note_b.created)),
             state=digest(note_a.text, note_b.text), paths=[note_a.rel, note_b.rel], likeness=score)
        for a, b, score, note_a, note_b in pairs
        if not run.base.covered(DEDUP, f"{a} + {b}")])
    run.finish("D.1", detail=waiting_note(remaining, "pair(s) of similar notes"), remaining=remaining)


def source_file(run: Run, note: Note) -> Path | None:
    """The file `source:` names, when it is one and it is there."""
    value = note.get("source")
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip().replace("\\", "/")
    for rel in (value, value.split("/", 1)[-1] if value.startswith(run.base.root.name + "/") else value):
        path = run.base.root / rel
        if path.is_file():
            return path
    return None


def trails(run: Run) -> None:
    if "scope=fast" in run.modes:
        return run.close_gate("D.2", "left out under scope=fast")
    for note in run.base.of(KNOWLEDGE):
        if note.fm is None or note.created is None or find_evidence_trail_bounds(note.body):
            continue
        source = source_file(run, note)
        if source is None:
            continue
        line = (f"- **{note.created}** | original insight captured — source: `{source.name}` "
                f"(backfilled retroactively)")
        _apply(run, "D.2", note, f"{note.text.rstrip()}\n\n## Evidence Trail\n\n{line}\n", "trail",
               "evidence-trail-missing", f"an Evidence Trail that names the source, {source.name}")
    run.finish("D.2")


# --- D.4 hubs behind their notes --------------------------------------------------------------


HUB_LAG_DAYS = 60
HUB_QUIET_DAYS = 30
BEHIND = "hub-stale-vs-material"


def _last_answer(run: Run, hub: str):
    """The day the owner last answered about this hub, by itself or among others."""
    days = [day for item in run.base.queue + run.base.archive
            if item.resolved and item.type == BEHIND
            and (item.subject == hub or re.search(rf"(?<![\w-]){re.escape(hub)}(?![\w-])", "\n".join(item.lines)))
            for day in [day_of(item.fields.get("Resolution-date"))] if day]
    return max(days, default=None)


def stale_hubs(run: Run) -> None:
    base, quiet, offered = run.base, 0, []
    named: dict = {}
    for note in base.of(KNOWLEDGE):
        for target in note.targets:
            named.setdefault(target, []).append(note)
    for hub in base.of(HUB):
        if hub.archived or hub.modified is None:
            continue
        material = {n.rel: n for name in {norm(hub.stem), norm(hub.id)} for n in named.get(name, ())}
        material.update((n.rel, n) for t in hub.targets for n in base.by_name.get(t, ()) if n.kind == KNOWLEDGE)
        fresh = newest(n for n in material.values() if n.modified and n.modified > hub.modified)
        if len(fresh) < 2 or (fresh[0].modified - hub.modified).days <= HUB_LAG_DAYS:
            continue
        answered = _last_answer(run, hub.stem)
        lately = answered and answered >= base.today - timedelta(days=HUB_QUIET_DAYS)
        if base.covered(BEHIND, hub.stem) or (lately and sum(n.modified > answered for n in fresh) < 2):
            quiet += 1
            continue
        offered.append(dict(
            name=hub.stem, ask=f"The hub was last edited on {hub.modified}; {len(fresh)} linked notes are newer, the "
            f"latest of {fresh[0].modified}. Does its synthesis already say what they add? raise: no, it lags "
            f"behind; clear: yes.", refs=[hub.stem] + [n.stem for n in fresh[:_SHOWN]], cls=BEHIND, subject=hub.stem,
            date=fresh[0].modified, state=digest(hub.text), paths=[hub.rel],
            detail=f"edited {hub.modified}, {len(fresh)} newer notes, the latest {fresh[0].modified}: "
                   f"{names(n.stem for n in fresh)}"))
    remaining = run.weigh("D.4", offered)
    run.finish("D.4", detail="; ".join(filter(None, [
        f"{quiet} hub(s) already asked about or answered" if quiet else "", waiting_note(remaining, "hub(s)")])),
        remaining=remaining)


# --- G.1 archived without a word ----------------------------------------------------------------


def archive_notes(run: Run) -> None:
    for note in run.base.of(KNOWLEDGE, HUB):
        if note.kind == HUB and not note.archived or note.kind == KNOWLEDGE and note.get("status") != "archived":
            continue
        when = day_of(note.get("archived_at"))
        if when is None or when < ARCHIVE_CONTRACT_ADOPTED:
            continue
        if not re.search(r"^## Archive Note\b", note.body, re.M):
            run.finding("G.1", "archive-note-missing", note.stem,
                        f"archived on {when} without an Archive Note: {note.rel}",
                        key=f"archive-note:{note.rel}", date=when)
    run.finish("G.1")
