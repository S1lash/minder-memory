#!/usr/bin/env python3
"""The people backfill (SDD §16): what the old people pipeline left — schema-1
buffer lines, weekly archives, bare-name clarifications, stray `people:` values,
a registry with tiers — brought into the candidate lifecycle.

Each stage takes its units one at a time and skips a unit that is already done,
so a run stopped anywhere continues where it stopped; the core operations it
calls are idempotent and write ahead.

    python3 people_backfill.py status [--json] [--require-done] [--root PATH]
    python3 people_backfill.py run --stage {B1|B2|B3|B4|B5|B6|all} --lock lint [--root PATH]

`status` exits 1 under `--require-done` while any stage has work left.
`run` exits 3 without `_sources/.lint.lock`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from _common import configure_std_streams, owner_identity, parse_people_registry
import people_core as core
import people_lib as pl

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
STAGES = ("B1", "B2", "B3", "B4", "B5", "B6")
ALL_ORDER = ("B1", "B2", "B3", "B5", "B4", "B6")
WEEKLY_REL = "_system/state/lint-context/weekly"
STALE_REASON = "stale-single-mention-90d"
SUPERSEDED_TYPES = ("people-bare-name", "person-identity")
REMOVED_TYPES = ("tier-promote-suggested", "tier-demote-candidate", "tier-promote-auto-profile",
                 "mention-count-drift", "mention-count-drift-surfaced", "person-unknown-in-frontmatter")
OBSOLETE_SECTIONS = ("## ID Generation Rules", "## Profile Template")
TIER_COLUMN = "Tier"

_MERGED_RE = re.compile(r"^merged-into:([a-z0-9][a-z0-9-]*)")
_PARENTHESIS_RE = re.compile(r"\s*\([^)]*\)")
_RECORD_ID_RE = re.compile(r"[0-9]{8}-[a-z0-9][a-z0-9-]*")
_ITEM_DATE_RE = re.compile(r"^### ([0-9]{4}-[0-9]{2}-[0-9]{2})")
_FIELD_RE = re.compile(r"^\*\*([A-Za-z -]+):\*\*\s*(.*)$")
_LABEL_RE = re.compile(rf"\[\[{pl._PID_CHARS}\\?\|([^\]\n]+)\]\]")


# ---------------------------------------------------------------------------
# The corpus: records, their sources, the notes derived from them
# ---------------------------------------------------------------------------

@dataclass
class Corpus:
    records: dict[str, str] = field(default_factory=dict)       # record id -> path
    notes: dict[str, str] = field(default_factory=dict)         # any note id -> path
    by_source: dict[str, str] = field(default_factory=dict)     # normalised source -> record id
    derived: dict[str, list[str]] = field(default_factory=dict)  # record id -> derived note paths
    created: dict[str, str] = field(default_factory=dict)       # path -> created


def load_corpus(root: Path) -> Corpus:
    corpus = Corpus()
    for rel in pl._corpus_files(root):
        text = pl._safe_text(root, rel)
        if text is None or pl._split_frontmatter(text) is None:
            continue
        note_id = pl.fm_scalar(text, "id") or Path(rel).stem
        corpus.notes.setdefault(note_id, rel)
        created = pl._frontmatter_created(text)
        if created:
            corpus.created[rel] = created
        if rel.startswith("_records/"):
            corpus.records.setdefault(note_id, rel)
            source = pl.fm_scalar(text, "source")
            if source:
                corpus.by_source.setdefault(pl.normalize_source(source), note_id)
            continue
        # A note derived from a record names it in `extracted_from` (D79).
        values = [pl.fm_scalar(text, "extracted_from") or ""] + pl._safe_items(text, "extracted_from")
        for record_id in sorted({rid for value in values for rid in _RECORD_ID_RE.findall(value)}):
            corpus.derived.setdefault(record_id, []).append(rel)
    return corpus


def record_for(corpus: Corpus, note_id: str | None, source: str | None) -> str | None:
    if note_id and note_id in corpus.records:
        return note_id
    if source:
        return corpus.by_source.get(pl.normalize_source(source))
    return None


def files_for(corpus: Corpus, record_id: str | None, note_id: str | None) -> list[str]:
    if record_id:
        return [corpus.records[record_id]] + corpus.derived.get(record_id, [])
    if note_id and note_id in corpus.notes:
        return [corpus.notes[note_id]]
    return []


def historical_occurrence(corpus: Corpus, taken: set[str], *, name: str, from_slug: bool,
                          note_id: str | None, source: str | None, date: str | None,
                          quote: str, quote_origin: str, role_hint=None, related_people=(),
                          suggested_ids=(), captured_at: str | None = None,
                          candidate: str | None = None, legacy_sha1: str | None = None,
                          key_fallback: str) -> dict | None:
    """One `schema 2` historical occurrence, or None when its fields cannot make one."""
    written = _PARENTHESIS_RE.sub("", name).strip() or name.strip()
    display = core.historical_name(written) if from_slug else written
    tokens = display.split()
    record_id = record_for(corpus, note_id, source)
    files = files_for(corpus, record_id, note_id)
    record_date = date if isinstance(date, str) and pl._DATE_RE.match(date) else None
    if record_date is None and files:
        record_date = corpus.created.get(files[0])
    if not tokens or record_date is None:
        return None
    if candidate and (pl.LEGACY_RE.match(candidate) or pl.NEW_RE.match(candidate)) and candidate not in taken:
        cid = candidate
    else:
        key = record_id or note_id or key_fallback
        ordinal = 1
        cid = pl.candidate_id(key, record_date, display, ordinal)
        while cid in taken:
            ordinal += 1
            cid = pl.candidate_id(key, record_date, display, ordinal)
    quote = (quote or "").strip()
    occ = {
        "schema": 2, "candidate_id": cid, "record_id": record_id, "record_date": record_date,
        "source": pl.normalize_source(source) if source else None, "files": files,
        "name_written": written, "name_display": display,
        # The surname is the LAST token: in a full Russian name the second one is
        # the patronymic, and two people who share a first name and a patronymic
        # are not one person — `occurrence_name` reads the surname the same way.
        "surname_display": tokens[-1] if len(tokens) >= 2 else None,
        "quote": quote, "quote_origin": quote_origin if quote else "none",
        "role_hint": role_hint if isinstance(role_hint, str) and role_hint.strip() else None,
        "org_hint": None, "domain": None,
        "related_people": [p for p in related_people if isinstance(p, str)],
        "suggested_ids": [p for p in suggested_ids if isinstance(p, str)],
        "proposed_id": None, "proposal_evidence": None, "exclude_ids": [],
        "flags": {name_: False for name_ in pl.FLAG_NAMES},
        "captured_at": captured_at if isinstance(captured_at, str) and pl._TS_RE.match(captured_at)
                       else f"{record_date}T00:00:00Z",
        "captured_by": "backfill", "legacy_sha1": legacy_sha1,
    }
    return occ if not pl.validate_occurrence(occ) else None


# ---------------------------------------------------------------------------
# B1 — schema-1 lines
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LegacyRow:
    sha1: str
    obj: dict
    dismissed: bool

    @property
    def reason(self) -> str | None:
        return self.obj.get("dismissal_reason") if self.dismissed else None


def legacy_rows(root: Path) -> list[LegacyRow]:
    """Every schema-1 line of the weekly archives (by file name), then of the
    buffer; identical lines once."""
    weekly = root / WEEKLY_REL
    paths = sorted(weekly.glob("*people-candidates*.jsonl")) if weekly.is_dir() else []
    paths.append(root / pl.BUFFER_REL)
    seen: set[str] = set()
    rows: list[LegacyRow] = []
    for path in paths:
        if not path.is_file():
            continue
        dismissed = path.name.endswith("-dismissed.jsonl")
        for raw in pl._lf(path.read_bytes().decode("utf-8")).split("\n"):
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict) or obj.get("schema") == 2:
                continue
            digest = hashlib.sha1(line.encode("utf-8")).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            rows.append(LegacyRow(digest, obj, dismissed))
    return rows


def _legacy_name(obj: dict) -> tuple[str | None, bool]:
    for key in ("name_as_transcribed", "name", "candidate"):
        if isinstance(obj.get(key), str) and obj[key].strip():
            return obj[key].strip(), False
    if isinstance(obj.get("slug"), str) and obj["slug"].strip():
        return obj["slug"].strip(), True
    return None, False


def _group_key(obj: dict) -> tuple:
    """(note, name, quote) of a schema-1 line, read by the same fields the line
    moves by: a line of an older shape names its record by `source`/`transcript`,
    itself by `name`/`slug` and quotes by `context`."""
    name, _ = _legacy_name(obj)
    quote = obj.get("quote") if isinstance(obj.get("quote"), str) else obj.get("context")
    note = obj.get("note_id") if isinstance(obj.get("note_id"), str) else (obj.get("source") or obj.get("transcript"))
    return note, name, quote


@dataclass(frozen=True)
class LegacyGroup:
    """One logical occurrence: the schema-1 lines with the same (note, name, quote),
    in reading order — one line kept in the buffer and in several weekly archives."""

    rows: tuple[LegacyRow, ...]

    @property
    def first(self) -> LegacyRow:
        return self.rows[0]

    @property
    def sha1s(self) -> tuple[str, ...]:
        return tuple(row.sha1 for row in self.rows)

    @property
    def needs_decision(self) -> bool:
        return all(row.dismissed and row.reason != STALE_REASON for row in self.rows)

    @property
    def merged_reason(self) -> str | None:
        return next((row.reason for row in self.rows if _MERGED_RE.match(row.reason or "")), None)


def legacy_groups(root: Path) -> list[LegacyGroup]:
    groups: dict[tuple, list[LegacyRow]] = {}
    for row in legacy_rows(root):
        groups.setdefault(_group_key(row.obj), []).append(row)
    return [LegacyGroup(tuple(rows)) for rows in groups.values()]


def _moved(by_sha: dict, group: LegacyGroup) -> dict | None:
    return next((by_sha[sha] for sha in group.sha1s if sha in by_sha), None)


def occurrence_from_row(row: LegacyRow, corpus: Corpus, taken: set[str]) -> dict | None:
    obj = row.obj
    name, from_slug = _legacy_name(obj)
    if name is None:
        return None
    if isinstance(obj.get("quote"), str):
        quote, origin = obj["quote"], "transcript"
    else:
        quote, origin = obj.get("context") if isinstance(obj.get("context"), str) else "", "summary"
    source = obj.get("source") if isinstance(obj.get("source"), str) else obj.get("transcript")
    suggested = obj.get("suggested_id")
    return historical_occurrence(
        corpus, taken, name=name, from_slug=from_slug,
        note_id=obj.get("note_id") if isinstance(obj.get("note_id"), str) else None,
        source=source if isinstance(source, str) else None, date=obj.get("date"),
        quote=quote, quote_origin=origin, role_hint=obj.get("role_hint"),
        related_people=obj.get("related_people") if isinstance(obj.get("related_people"), list) else (),
        suggested_ids=[suggested] if isinstance(suggested, str) and suggested else (),
        captured_at=obj.get("captured_at"),
        candidate=obj.get("candidate_id") if isinstance(obj.get("candidate_id"), str) else None,
        legacy_sha1=row.sha1, key_fallback=f"legacy-{row.sha1[:12]}")


def _live_pid(root: Path, pid: str) -> str | None:
    resolve = pl.successor_resolver(root)
    try:
        target = resolve(pid)
    except pl.PeopleError:
        return None
    return target if any(row.id == target for row in pl.live_registry_rows(root)) else None


def legacy_attach(root: Path, cid: str, pid: str) -> None:
    """`attach basis legacy`: only the missing `people:`/`tags:` entries; no markers (T8).
    The caller recounts once, after its last attach."""
    snapshot = core.journal_snapshot(root)  # before the plan, or it guards nothing
    state = core.load_state(root)
    edits: list[dict] = []
    for rel in state.files(cid):
        text = pl._safe_text(root, rel)
        if text is None or pl._split_frontmatter(text) is None:
            continue
        for field_name, item in (("people", pid), ("tags", f"person/{pid}")):
            if item not in pl._safe_items(text, field_name):
                edit = {"kind": "fm-add", "path": rel, "field": field_name, "item": item,
                        "field_lines_before": pl.fm_field_lines(text, field_name)}
                text = pl.apply_text_edit(text, edit)
                edits.append(edit)
    decision = core.make_decision("attach", cid, pid, "legacy", "backfill", core.utc_now(), edits)
    core.commit(root, [decision], snapshot, count=False)


def legacy_dismiss(root: Path, cid: str) -> None:
    snapshot = core.journal_snapshot(root)
    decision = core.make_decision("dismiss", cid, None, "legacy", "backfill", core.utc_now(), [],
                                  reason="one_off")
    core.commit(root, [decision], snapshot)


def _b1_state(root: Path):
    state = core.load_state(root)
    by_sha = {o["legacy_sha1"]: o for o in state.occurrences if o.get("legacy_sha1")}
    return state, by_sha


def _undecided(state, cid: str) -> bool:
    """An open mention the conversion may still decide: never one whose answer
    the owner took back (§6)."""
    cstate = state.candidate_state(cid)
    return cstate.state == "OPEN" and not cstate.undone


def b1_units(root: Path) -> tuple[int, int]:
    state, by_sha = _b1_state(root)
    groups = legacy_groups(root)
    undone = 0
    for group in groups:
        occ = _moved(by_sha, group)
        if occ is None or (group.needs_decision and _undecided(state, occ["candidate_id"])):
            undone += 1
    return len(groups), undone


def run_b1(root: Path) -> dict:
    corpus = load_corpus(root)
    moved = decided = skipped = 0
    # Read once and kept current by hand: nothing else writes under the lock, and
    # reading everything again for every line made the stage quadratic.
    state, by_sha = _b1_state(root)
    taken = set(state.by_cid)
    for group in legacy_groups(root):
        occ = _moved(by_sha, group)
        if occ is None:
            # A number is taken only by another logical occurrence: this group has none yet.
            occ = occurrence_from_row(group.first, corpus, taken)
            if occ is None:
                skipped += 1
                continue
            pl.append_jsonl(root / pl.BUFFER_REL, occ)
            moved += 1
            taken.add(occ["candidate_id"])
            by_sha[occ["legacy_sha1"]] = occ
        if not group.needs_decision:
            continue
        if not _undecided(core.load_state(root), occ["candidate_id"]):
            continue
        m = _MERGED_RE.match(group.merged_reason or "")
        pid = _live_pid(root, m.group(1)) if m else None
        if pid:
            legacy_attach(root, occ["candidate_id"], pid)
        else:
            legacy_dismiss(root, occ["candidate_id"])
        decided += 1
    if decided:
        core.recount(root)
    return {"stage": "B1", "moved": moved, "decided": decided, "skipped": skipped}


# ---------------------------------------------------------------------------
# B2 — history attached where the name or the record decides
# ---------------------------------------------------------------------------

def _open_historical(state) -> list[str]:
    return sorted(cid for cid, occs in state.by_cid.items()
                  if occs and occs[0].get("captured_by") == "backfill"
                  and state.candidate_state(cid).state == "OPEN")


B2_PROPOSE_EVIDENCE = "единственный человек с этим именем в people: записи"


def b2_decision(root: Path, state, cid: str, records=None, owner=None) -> tuple[str, str] | None:
    """What B2 writes for an open historical occurrence: `("owner", "")` when the
    name is the owner's own — nobody to ask about; `("attach", pid)`,
    `("propose", pid)` for a bare name — the one person of the record's `people:`
    with that first key may stand for another mention of the record — or None.
    A mention whose answer the owner took back gets nothing."""
    if not _undecided(state, cid):
        return None
    occ = state.first(cid)
    first, surname, _ = pl.occurrence_name(occ)
    if core.names_owner(owner if owner is not None else core.registry_people(root, state), first, surname):
        return "owner", ""
    records = records if records is not None else core.person_records(root, state)
    verdict = pl.recognize(records, occ["name_display"], surname)
    if len(verdict["exact"]) == 1:
        return "attach", verdict["exact"][0]
    if not first or not occ.get("record_id") or not occ.get("files"):
        return None
    text = pl._safe_text(root, occ["files"][0]) or ""
    key = pl.first_key(first)
    names = {row.id: row.cells.get("Name", "") for row in state.rows}
    same = [pid for pid in pl._safe_items(text, "people")
            if pid in names and names[pid].split() and pl.first_key(names[pid].split()[0]) == key]
    if len(set(same)) != 1:
        return None
    target = same[0]
    if surname is None:
        return "propose", target
    # With a surname: only a close stem, and nobody in the registry with the same
    # first key as close or closer (§16.2 B2). Stems compare after `norm`.
    target_tokens = names[target].split()
    if len(target_tokens) < 2:
        return None
    stem = pl.surname_stem(surname)
    distance = pl.levenshtein(stem, pl.surname_stem(target_tokens[-1]))
    if distance > pl.SURNAME_DISTANCE_MAX:
        return None
    for pid, name in names.items():
        tokens = name.split()
        if pid == target or len(tokens) < 2 or pl.first_key(tokens[0]) != key:
            continue
        if pl.levenshtein(stem, pl.surname_stem(tokens[-1])) <= distance:
            return None
    return "attach", target


def _b2_pending(state, cid: str, decision: tuple[str, str] | None) -> bool:
    """A decision is left to write: an attach, or a proposal the candidate does not hold yet."""
    if decision is None:
        return False
    action, pid = decision
    return action in ("attach", "owner") or state.candidate_state(cid).proposal != pid


def b2_units(root: Path) -> tuple[int, int]:
    state = core.load_state(root)
    if history_settled_at(root) is not None:
        return len(_open_historical(state)), 0
    records = core.person_records(root, state)
    owner = core.registry_people(root, state)
    units = _open_historical(state)
    return len(units), sum(1 for cid in units
                           if _b2_pending(state, cid, b2_decision(root, state, cid, records, owner)))


def run_b2(root: Path, only: list[str] | None = None) -> dict:
    attached = proposed = own = 0
    if only is None and history_settled_at(root) is not None:
        only = []  # linking the history is one pass; what is linkable later is the nightly scan's
    state = core.load_state(root)
    owner = core.registry_people(root, state)
    records, written = core.person_records(root, state), False
    for cid in (only if only is not None else _open_historical(state)):
        if written:  # only a decision changes the state; nothing else writes under the lock
            state, written = core.load_state(root), False
            records = core.person_records(root, state)
        if state.candidate_state(cid).state != "OPEN":
            continue
        decision = b2_decision(root, state, cid, records, owner)
        if not _b2_pending(state, cid, decision):
            continue
        action, pid = decision
        if action == "owner":
            if _b3_pairs(root, state, [cid]) or not state.files(cid):
                legacy_dismiss(root, cid)
            else:  # B3 has been here: its markers leave with the answer
                snapshot = core.journal_snapshot(root)
                core.commit(root, core.plan_dismiss(root, [cid], "one_off", "backfill", "legacy"), snapshot)
            own += 1
            written = True
            continue
        if action == "attach":
            legacy_attach(root, cid, pid)
            attached += 1
            written = True
            continue
        snapshot = core.journal_snapshot(root)  # before the plan, or it guards nothing
        try:
            decisions = core.plan_propose(root, cid, pid, "legacy", "backfill", B2_PROPOSE_EVIDENCE)
        except core.CoreError:
            continue  # the text excludes the person, or the person is no longer live: stays open
        if decisions:
            core.commit(root, decisions, snapshot)
            proposed += 1
            written = True
    if attached:
        core.recount(root)
    return {"stage": "B2", "attached": attached, "proposed": proposed, "owner": own}


# ---------------------------------------------------------------------------
# B3 — markers in history, unless the form labels another person's link
# ---------------------------------------------------------------------------

def _b3_pairs(root: Path, state, only: list[str] | None = None) -> list[tuple[str, str]]:
    pairs = []
    for cid in (only if only is not None else _open_historical(state)):
        if state.candidate_state(cid).state != "OPEN":
            continue
        for rel in state.files(cid):
            text = pl._safe_text(root, rel)
            if text is not None and cid not in pl._safe_items(text, "people_pending"):
                pairs.append((cid, rel))
    return pairs


def b3_units(root: Path) -> tuple[int, int]:
    state = core.load_state(root)
    total = sum(1 for cid in _open_historical(state) for rel in state.files(cid)
                if (root / rel).is_file())
    return total, len(_b3_pairs(root, state))


def _heard_surnames(occ: dict) -> list[str]:
    """Surnames the occurrence itself gives the name it was heard by."""
    out = [s for s in (pl.occurrence_name(occ)[1],) if s]
    for heard in (occ.get("name_written") or "", occ.get("quote") or ""):
        out += [word for m in pl.name_pattern(occ["name_display"]).finditer(heard)
                if (word := pl.next_surname(heard, m.end(1)))]
    return out


def _common_word(word: str, occ: dict) -> bool:
    """Whether a match of the name is an ordinary word that only looks like one of
    its forms: the text writes it with a small letter, and the mention does not —
    neither as its name nor as the only spelling in its quote."""
    if not word[:1].islower():
        return False
    if any(name[:1].islower() for name in (occ["name_display"], occ.get("name_written") or "")):
        return False
    heard = [m.group(1) for m in pl.name_pattern(occ["name_display"]).finditer(occ.get("quote") or "")]
    return not heard or any(not name[:1].islower() for name in heard)


def _names_mixed(root: Path, state, cid: str) -> bool:
    """Whether a name stands in the candidate's files both bare and before a
    surname, or before two surnames: «Саша» and «Саша Плиткин» may be two people,
    and one answer must not sign both. Spellings of one surname are one."""
    seen: list[str | None] = []
    for rel in state.files(cid):
        text = pl._safe_text(root, rel)
        if text is None:
            continue
        for end in core.placeable_matches(state, text, cid).values():
            word = pl.next_surname(pl._lf(text), end)
            if not any(word == other or (word and other and pl.spells(word, other)) for other in seen):
                seen.append(word)
    return len(seen) > 1


_LINKED_PID_RE = re.compile(rf"\[\[({pl._PID_CHARS})(?:\\?\||\]\])|\*\*@({pl._PID_CHARS})\*\*")


def _line_links(text: str, at: int, pids: set[str]) -> bool:
    """Whether the line around `at` links one of `pids`."""
    line = text[text.rfind("\n", 0, at) + 1:].split("\n", 1)[0]
    return any((m.group(1) or m.group(2)) in pids for m in _LINKED_PID_RE.finditer(line))


def run_b3(root: Path, only: list[str] | None = None) -> dict:
    placed = 0
    # One reading for the whole stage: a marker is not a decision, so nothing
    # written here changes what the buffer and the journal say.
    state = core.load_state(root)
    keys: dict[str, set[str]] = {}
    for person in core.registry_people(root, state):
        keys.setdefault(pl.person_keys(person.name)[0], set()).add(person.id)
    mixed: dict[str, bool] = {}
    for cid, rel in _b3_pairs(root, state, only):
        occ = state.first(cid)
        if cid not in mixed:
            mixed[cid] = _names_mixed(root, state, cid)
        heard = _heard_surnames(occ)
        namesakes = keys.get(pl.person_keys(occ["name_display"])[0], set())
        text = pl._lf(pl._safe_text(root, rel))
        labels = {pl._label_key(m.group(1)) for m in _LABEL_RE.finditer(text)}

        def this_person(start: int, end: int) -> bool:
            word = pl.next_surname(text, end)
            if word and any(pl.spells(word, s) for s in heard):
                return True
            if word and mixed[cid]:
                return False
            return not _line_links(text, start, namesakes)

        marks = [{"offset": start, "verdict": "this"}
                 for start, end in core.placeable_matches(state, text, cid).items()
                 if pl._label_key(text[start:end]) not in labels
                 and not _common_word(text[start:end], occ) and this_person(start, end)]
        out = core.place_markers_op(root, [{"candidate_id": cid, "path": rel, "marks": marks}], state)
        placed += out["placed"]
    return {"stage": "B3", "placed": placed}


# ---------------------------------------------------------------------------
# B5 — `people:` values that name no identity
# ---------------------------------------------------------------------------

def b5_units(root: Path) -> tuple[int, int]:
    registry = parse_people_registry(root)
    owner = owner_identity(root)
    wrong = 0
    for rel in pl._corpus_files(root):
        text = pl._safe_text(root, rel)
        if text is None:
            continue
        # A value that carries its id is fixed as it stands; any other needs a day.
        dated = core.note_date(rel, text) is not None
        wrong += sum(1 for v in core.unknown_people_values(text, {*registry, owner})
                     if dated or core.carries_person_id(v, registry))
    return wrong, wrong


def run_b5(root: Path) -> dict:
    return dict({"stage": "B5"}, **core.fix_people_values(root))


# ---------------------------------------------------------------------------
# B4 — open clarifications of the retired people mechanisms
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class QueueItem:
    section: str | None
    start: int
    end: int
    type: str | None
    fields: dict


def queue_items(lines: list[str]) -> list[QueueItem]:
    """Every `###` item of the queue, to the next heading outside fenced blocks."""
    fenced = pl.fenced_lines(lines)
    heads = [i for i, line in enumerate(lines)
             if not fenced[i] and (line.startswith("## ") or line.startswith("### "))]
    section = None
    items: list[QueueItem] = []
    for n, i in enumerate(heads):
        if lines[i].startswith("## "):
            if lines[i].strip() in (core.OPEN_ITEMS, core.RESOLVED_ITEMS):
                section = lines[i].strip()
            continue
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        fields: dict[str, str] = {}
        for line in lines[i + 1:end]:
            m = _FIELD_RE.match(line)
            if m and m.group(1) not in fields:
                fields[m.group(1)] = m.group(2).strip()
        items.append(QueueItem(section, i, end, fields.get("Type"), fields))
    return items


def _b4_items(lines: list[str]) -> list[QueueItem]:
    """The items of the two known sections, and only those. A queue file also
    holds its own explanation above them, and whatever the owner keeps there is
    not a question to archive."""
    return [item for item in queue_items(lines)
            if item.type in SUPERSEDED_TYPES + REMOVED_TYPES
            and item.section in (core.OPEN_ITEMS, core.RESOLVED_ITEMS)]


def _queue_lines(root: Path) -> list[str] | None:
    text = pl._safe_text(root, core.QUEUE_REL)
    return None if text is None else text.split("\n")


def b4_units(root: Path) -> tuple[int, int]:
    lines = _queue_lines(root)
    n = len(_b4_items(lines)) if lines is not None else 0
    return n, n


def _item_quote(lines: list[str], item: QueueItem) -> str:
    quote = item.fields.get("Quote", "")
    if not quote:
        for line in lines[item.start:item.end]:
            if line.startswith("- ") and " > " in line:
                quote = line.split(" > ", 1)[1]
                break
    return quote.lstrip("> ").strip()


_WORD = r"[^\W\d_]+(?:[-'’.][^\W\d_]+)*\.?"
_WRITTEN_NAME_RE = re.compile(rf"{_WORD}(?:\s+{_WORD}){{0,2}}")
_WRAPPED_RE = re.compile(r"«([^«»]+)»|“([^“”]+)”|\"([^\"]+)\"|`([^`]+)`|\[\[([^\[\]|]+)(?:\|[^\[\]]*)?\]\]")
# What joins a wrapped name to a second one: the subject is then about several
# people, or about which of two it was.
_JOINED_RE = re.compile(r"[,;|/↔+&]|(?:и|and|vs|против|или|or)\b", re.IGNORECASE)
# The words the retired mechanism wrote where a name was missing.
_NO_NAME_WORDS = {"unresolved", "unknown", "unnamed", "speaker"}


def _written_name(value: str) -> str | None:
    """`value` when it is one person's name — one to three words of letters."""
    value = value.strip()
    if not _WRITTEN_NAME_RE.fullmatch(value):
        return None
    words = value.split()
    if any(part.lower() in _NO_NAME_WORDS for word in words for part in word.split("-")):
        return None
    # «Коля с Петей», «a vs b», «internship candidate»: a word that starts small
    # inside a phrase is not part of anyone's name.
    return None if len(words) > 1 and any(w[0].islower() for w in words) else value


def subject_name(subject: str) -> str | None:
    """The one name an item's `Subject` is about, or None.

    The retired mechanism let the subject be a phrase: a name in quotes with a
    remark after it, a list of people, «who is speaking here». Taken whole, a
    phrase became a person of its own, and the buffer it lands in never forgets."""
    text = _PARENTHESIS_RE.sub("", subject).strip()
    if pl.is_candidate_id(text) or text.startswith("cand-"):
        return None
    name = _written_name(text)
    wrapped = _WRAPPED_RE.match(text)
    if name is not None or wrapped is None or _JOINED_RE.match(text[wrapped.end():].strip()):
        return name
    return _written_name(next(g for g in wrapped.groups() if g))


def _item_occurrence(lines: list[str], item: QueueItem, corpus: Corpus, taken: set[str],
                     heard: dict[str, set]) -> tuple[dict | None, bool]:
    """The occurrence an item's mention becomes, and whether its subject names
    anybody. `(None, True)` — the mention is already in the buffer (D83), or
    there is nothing to anchor it to. `heard` maps a name to the records it is
    known from; it and `taken` grow with every occurrence returned."""
    subject = item.fields.get("Subject", "")
    name = subject_name(subject)
    if name is None:
        return None, _PARENTHESIS_RE.sub("", subject).strip() in taken
    from_slug = bool(pl.REGISTRY_ID_SHAPE.match(name))
    source = item.fields.get("Source", "")
    note_id = None
    if source.startswith("_records/") and source.endswith(".md"):
        note_id = next((rid for rid, rel in corpus.records.items() if rel == source), Path(source).stem)
        source_value = None
    else:
        source_value = source if source.startswith("_sources/") else None
    display = core.historical_name(name) if from_slug else name
    record_id = record_for(corpus, note_id, source_value)
    records = heard.get(pl._norm_words(display), set())
    if records and (record_id is None or records & {None, record_id}):
        return None, True
    m = _ITEM_DATE_RE.match(lines[item.start])
    digest = hashlib.sha1("\n".join(lines[item.start:item.end]).encode("utf-8")).hexdigest()
    occ = historical_occurrence(
        corpus, taken, name=name, from_slug=from_slug, note_id=note_id, source=source_value,
        date=m.group(1) if m else None, quote=_item_quote(lines, item), quote_origin="transcript",
        key_fallback=f"clarification-{digest[:12]}")
    if occ is not None:
        taken.add(occ["candidate_id"])
        heard.setdefault(pl._norm_words(occ["name_display"]), set()).add(occ.get("record_id"))
    return occ, True


def run_b4(root: Path) -> dict:
    lines = _queue_lines(root)
    if lines is None:
        return {"stage": "B4", "archived": 0, "superseded": 0, "attached": 0,
                "proposed": 0, "owner": 0, "placed": 0, "unnamed": 0}
    corpus = load_corpus(root)
    items = _b4_items(lines)
    state = core.load_state(root)
    taken = set(state.by_cid)
    heard: dict[str, set] = {}
    for occs in state.by_cid.values():
        heard.setdefault(pl._norm_words(occs[0]["name_display"]), set()).add(occs[0].get("record_id"))
    replaced: set[int] = set()  # items whose mention lives on as a candidate
    unnamed, new = 0, []
    for item in items:
        if item.section == core.OPEN_ITEMS and item.type in SUPERSEDED_TYPES:
            occ, named = _item_occurrence(lines, item, corpus, taken, heard)
            if named:
                replaced.add(item.start)
            else:
                unnamed += 1
            if occ is not None:
                pl.append_jsonl(root / pl.BUFFER_REL, occ)
                new.append(occ["candidate_id"])
    # The new mentions are history like any other. Read once for all of them, not
    # once per item; a run cut before this point is finished by B2 and B3 of the next.
    b2, b3 = run_b2(root, only=new), run_b3(root, only=new)
    settled = {"superseded": len(new), "attached": b2["attached"], "proposed": b2["proposed"], "owner": b2["owner"],
               "placed": b3["placed"], "unnamed": unnamed}
    blocks: list[list[str]] = []
    for item in items:
        body = core._core(lines[item.start:item.end])
        if item.section == core.OPEN_ITEMS:
            action = ("superseded-by person-cluster" if item.start in replaced
                      else "mechanism-removed")
            body = body + [f"**Resolution-action:** {action}"]
        blocks.append(body + ["", "---", ""])
    _remove_items(root, lines, items)
    if blocks:
        _append_archive(root, blocks)
    return dict({"stage": "B4", "archived": len(items)}, **settled)


def _remove_items(root: Path, lines: list[str], items: list[QueueItem]) -> None:
    if not items:
        return
    fenced = pl.fenced_lines(lines)
    heads = [i for i, line in enumerate(lines) if not fenced[i] and line.startswith("## ")]
    out = list(lines)
    by_segment: dict[int, list[QueueItem]] = {}
    for item in items:
        segment = max((h for h in heads if h < item.start), default=None)
        by_segment.setdefault(segment, []).append(item)
    for head in sorted(by_segment, key=lambda h: -1 if h is None else h, reverse=True):
        start = 0 if head is None else head
        end = next((h for h in heads if h > start), len(lines)) if head is not None else len(lines)
        segment = out[start:end]
        for item in sorted(by_segment[head], key=lambda it: it.start, reverse=True):
            del segment[item.start - start:item.end - start]
        if head is not None and lines[head].strip() not in (core.OPEN_ITEMS, core.RESOLVED_ITEMS):
            segment[0] = core._counted_header(segment)
            if all(line.strip() in ("", "---") for line in segment[1:]):
                segment = []
        out[start:end] = segment
    text = "\n".join(out)
    pl._write_text(root / core.QUEUE_REL, text if text.endswith("\n") else text + "\n")


def _append_archive(root: Path, blocks: list[list[str]]) -> None:
    path = root / core.ARCHIVE_REL
    text = pl._safe_text(root, core.ARCHIVE_REL) or "# Clarifications Archive\n"
    lines = text.split("\n")
    at = next((i for i, line in enumerate(lines) if line.strip() == core.RESOLVED_ITEMS), None)
    if at is None:
        lines = core._core(lines) + ["", core.RESOLVED_ITEMS, ""]
        at = len(lines) - 2
    insert_at = at + 2 if at + 1 < len(lines) and lines[at + 1] == "" else at + 1
    for block in reversed(blocks):
        lines[insert_at:insert_at] = block
    new = "\n".join(lines)
    pl._write_text(path, new if new.endswith("\n") else new + "\n")


# ---------------------------------------------------------------------------
# B6 — the registry: no tier, a create for every row, sections of the old pipeline gone
# ---------------------------------------------------------------------------

def _registry_lines(root: Path) -> list[str] | None:
    text = pl._safe_text(root, pl.REGISTRY_REL)
    return None if text is None else text.split("\n")


def _rows_without_create(root: Path) -> list[str]:
    created = {d.get("target") for d in pl.read_jsonl(root / pl.JOURNAL_REL)
               if d.get("schema") == 1 and d.get("action") == "create"}
    return [row.id for row in pl.live_registry_rows(root) if row.id not in created]


COMPLETED_REL = "_system/state/people-backfill.json"


def _recorded(root: Path) -> dict:
    """What the conversion wrote down about itself.

    Recorded facts, not derived ones: both were once computed from the live
    base, where ordinary use changes the answer. A row nobody could explain made
    the registry look unconverted, and a person the owner made turned an old
    mention into «unfinished history»."""
    try:
        facts = json.loads(pl._safe_text(root, COMPLETED_REL) or "{}")
    except ValueError:
        return {}
    return facts if isinstance(facts, dict) else {}


def _record(root: Path, fact: str) -> None:
    facts = _recorded(root)
    if fact not in facts:
        facts[fact] = core.utc_now()
        pl._write_text(root / COMPLETED_REL, json.dumps(facts, ensure_ascii=False) + "\n")


def completed_at(root: Path) -> str | None:
    """When the registry stage finished: rows older than the lifecycle have
    their `create`, and any row without one appeared since."""
    return _recorded(root).get("registry_converted_at")


def history_settled_at(root: Path) -> str | None:
    """When a whole run went through every stage. Linking the history is one
    pass; a mention that becomes linkable later is the nightly scan's work."""
    return _recorded(root).get("history_converted_at")


def settle_profiles(root: Path) -> tuple[list[str], list[str]]:
    """A person is a row and a profile. A live row without one gets back the
    profile that was archived, or a new one made of what the row says. Two
    archived profiles, or no template, decide nothing: `profile-missing` stays."""
    created, restored = [], []
    template = pl._safe_text(root, core.TEMPLATE_REL)
    for row in pl.live_registry_rows(root):
        path = root / core.profile_rel(row.id)
        if path.exists():
            continue
        archived = core.archived_profiles(root, row.id)
        if len(archived) == 1:
            path.parent.mkdir(parents=True, exist_ok=True)
            (root / archived[0]).replace(path)
            restored.append(row.id)
        elif not archived and template is not None:
            pl._write_text(path, core.profile_from_row(template, row))
            created.append(row.id)
    return created, restored


def b6_units(root: Path) -> tuple[int, int]:
    if completed_at(root) is not None:
        return 1, 0  # done once; a row written later is the check's business, not a stage's
    lines = _registry_lines(root)
    if lines is None or not pl.live_registry_rows(root):
        return 0, 0
    tier = any((t := pl.registry_table(lines, s)) is not None and TIER_COLUMN in t.headers
               for s in pl.LIVE_PERSON_SECTIONS)
    sections = any(pl.section_bounds(lines, s) is not None for s in OBSOLETE_SECTIONS)
    # Mention counts are set by the run's `recount`; drift after the backfill is the
    # `mentions-stale` class of check, never unfinished backfill work.
    undone = tier or sections or bool(_rows_without_create(root))
    return 1, int(undone)


def _drop_column(lines: list[str], section: str, column: str) -> None:
    table = pl.writable_registry_table(lines, section)
    if table is None or column not in table.headers:
        return
    index = table.headers.index(column)
    for i in [table.header_index, table.header_index + 1] + list(table.row_indexes):
        cells = pl.table_cells(lines[i])
        if index < len(cells):
            del cells[index]
        if i == table.header_index + 1:
            lines[i] = "|" + "|".join("---" for _ in cells) + "|"
        else:
            lines[i] = "| " + " | ".join(cells) + " |"


def run_b6(root: Path) -> dict:
    lines = _registry_lines(root)
    if lines is None:
        # No registry at all: nothing to convert, and the stage is as finished as
        # it will ever be. The mark has to be written here too — a base with
        # nothing to convert is exactly where the first unexplained row shows up.
        _record(root, "registry_converted_at")
        return {"stage": "B6", "created": 0}
    if completed_at(root) is not None:
        # Already converted: a row that appeared since is not history to explain,
        # and writing it a `create` would make it legitimate for good.
        return {"stage": "B6", "created": 0}
    for section in pl.LIVE_PERSON_SECTIONS:
        _drop_column(lines, section, TIER_COLUMN)
    for section in OBSOLETE_SECTIONS:
        bounds = pl.section_bounds(lines, section)
        if bounds is not None:
            del lines[bounds[0]:bounds[1]]
    new = "\n".join(lines)
    if new != pl._safe_text(root, pl.REGISTRY_REL):
        pl._write_text(root / pl.REGISTRY_REL, new)
    created, restored = settle_profiles(root)
    missing = _rows_without_create(root)
    if missing:
        snapshot = core.journal_snapshot(root)
        ts = core.utc_now()
        decisions = [core.make_decision("create", None, pid, "legacy", "backfill", ts, []) for pid in missing]
        core.commit(root, decisions, snapshot)
    core.recount(root)
    _record(root, "registry_converted_at")
    return {"stage": "B6", "created": len(missing), "profiles_created": created, "profiles_restored": restored}


# ---------------------------------------------------------------------------
# status and run
# ---------------------------------------------------------------------------

UNITS = {"B1": b1_units, "B2": b2_units, "B3": b3_units, "B4": b4_units, "B5": b5_units, "B6": b6_units}
RUNS = {"B1": run_b1, "B2": run_b2, "B3": run_b3, "B4": run_b4, "B5": run_b5, "B6": run_b6}


@dataclass
class Status:
    done: bool
    stages: dict

    @property
    def registry_converted(self) -> bool:
        """Every row older than the lifecycle has its `create`. The provenance
        check asks this and not `done`: what is left of other stages says
        nothing about where a row came from."""
        return self.stages["B6"]["undone"] == 0

    def as_json(self) -> dict:
        return {"done": self.done, "stages": self.stages}


def status(root: Path) -> Status:
    stages = {}
    for name in STAGES:
        total, undone = UNITS[name](Path(root))
        stages[name] = {"total": total, "undone": undone}
    return Status(all(s["undone"] == 0 for s in stages.values()), stages)


PENDING_TYPE = "people-backfill-pending"
# Вопросами становятся только эти два типа старых пунктов; остальные людские
# типы механизм снял, они уходят в архив и вопросов не порождают.
PEOPLE_ITEM_TYPES = SUPERSEDED_TYPES


def estimate(root: Path) -> dict:
    """What the base holds, in numbers only — no name, no quote, no identifier.

    A friend runs this before updating and may forward the result to whoever
    maintains the engine; the output has to be safe to forward, so it counts and
    says nothing about who is in there."""
    root = Path(root)
    rows = len(pl.live_registry_rows(root))
    buffer = [o for o in pl.read_jsonl(root / pl.BUFFER_REL)]
    legacy = sum(1 for o in buffer if o.get("schema") != 2)
    occurrences = [o for o in buffer if o.get("schema") == 2]
    # B1 переносит не только живой буфер, но и недельные архивы — иначе прогноз
    # занижает ровно на ту историю, ради которой разбор и затевается.
    weekly = root / WEEKLY_REL
    archived = [o for path in (sorted(weekly.glob("*people-candidates*.jsonl")) if weekly.is_dir() else [])
                for o in pl.read_jsonl(path)]
    lines = _queue_lines(root)
    open_items = people_items = 0
    if lines is not None:
        open_at, _ = core.parse_queue(lines)
        # Only what is still open: below `## Resolved Items` sit the questions the
        # owner has already answered, and counting those would promise a friend
        # work that is behind them.
        if open_at is None:
            section = []
        else:
            end = next((i for i in range(open_at + 1, len(lines))
                        if lines[i].strip() == core.RESOLVED_ITEMS), len(lines))
            section = lines[open_at:end]
        for line in section:
            if line.startswith("**Type:** "):
                open_items += 1
                if line[len("**Type:** "):].strip() in PEOPLE_ITEM_TYPES:
                    people_items += 1
    # Одно упоминание одного человека в одной записи — один вопрос при `all`
    # (стадия B1 склеивает одинаковые строки в одно логическое вхождение).
    # При `recurring` спрашивают про имя, а не про написание: очередь считает
    # семьями (§8.1 C.2 п. 6a), и «Саша Иванов» с «Саше» — одно имя. Считать
    # здесь иначе — назвать владельцу число, которого он потом не увидит.
    mentions: set[tuple[str, str]] = set()
    for o in buffer + archived:
        name = (o.get("name_display") or o.get("name_as_transcribed") or "").strip()
        note = (o.get("record_id") or o.get("note_id") or "").strip()
        if name:
            mentions.add((name.lower(), note))
    by_family: dict[str, int] = {}
    for name, _ in mentions:  # по упоминаниям, а не по строкам: одна строка лежит
        family = pl.first_key(name.split()[0])  # сразу в нескольких архивах
        by_family[family] = by_family.get(family, 0) + 1
    all_questions = len(mentions)
    recurring = sum(1 for n in by_family.values() if n > 1)
    forecast = (f"после разбора очередь получит примерно {all_questions} вопросов при all "
                f"и примерно {recurring} при recurring; сверх этого часть старых людских "
                f"пунктов ({people_items}) тоже станет вопросами — те, чьё упоминание ещё "
                f"не записано. Точные числа зависят от того, сколько упоминаний окажутся "
                f"одним человеком")
    return {"people_rows": rows, "candidates": legacy + len(occurrences),
            "weekly_archived": len(archived),
            "legacy_candidates": legacy, "occurrences": len(occurrences),
            "open_items": open_items, "open_people_items": people_items,
            "questions_all": all_questions, "questions_recurring": recurring,
            "forecast": forecast}


# What each stage does, in the owner's words. The item is read by them, and a
# stage code is a word only this repository knows.
_STAGE_WORDS = {
    "B1": "перенести упоминания в новый вид",
    "B2": "связать упоминания с уже заведёнными людьми",
    "B3": "отметить имена в самих записях",
    "B4": "заменить старые вопросы о людях новыми",
    "B5": "разобрать чужие значения в заметках",
    "B6": "дописать, откуда взялись люди в реестре",
}


def _pending_item(date: str, st: Status) -> list[str]:
    left = "; ".join(f"{_STAGE_WORDS.get(name, name)} — {counts['undone']} из {counts['total']}"
                     for name, counts in st.stages.items() if counts["undone"])
    return [f"### {date} — {PENDING_TYPE}: история людей ещё не разобрана", "",
            f"**Type:** {PENDING_TYPE}", "**Subject:** people-backfill",
            "**Source:** people_backfill.py status", "**Suggested action:** run-people-backfill",
            "**Confidence tier:** surfaced", "**Applied:** no",
            f"**Осталось:** {left}", "",
            "**Что это значит:** часть людей из прошлого ещё лежит в старом виде, "
            "поэтому вопросов о них пока нет. Новые имена уже собираются по-новому; разбор "
            "можно запустить в любой момент.", "",
            "**Как закончить:** `/minder:mem:lint --people-backfill`", "", "---", ""]


def set_historical(root: Path, value: str) -> dict:
    """Write the friend's answer about how completely to go through the history.

    Written once: a later run never overwrites an answer already given, and a run
    with nobody to ask writes nothing at all — silence is not an answer. The key
    is set through the file's own lines, so everything else the owner keeps in
    `insights-config.yaml` stays where it is."""
    root = Path(root)
    policy, _ = pl.load_policy(root)
    path = root / pl.POLICY_REL
    text = pl._safe_text(root, pl.POLICY_REL)
    if text is not None and _answered(text):
        return {"historical": policy["historical"], "written": False}
    lines = (text or "").replace("\r\n", "\n").split("\n") if text else []
    at = next((i for i, line in enumerate(lines) if line.strip() == "people:"), None)
    if at is None:
        lines += ([""] if lines and lines[-1].strip() else []) + ["people:", f"  historical: {value}"]
    else:
        lines.insert(at + 1, f"  historical: {value}")
    pl._write_text(path, "\n".join(lines).rstrip("\n") + "\n")
    return {"historical": value, "written": True}


def _answered(text: str) -> bool:
    """Whether `historical` already carries an answer inside `people:`.

    Only a live key inside that block counts: a commented line is the shipped
    explanation of the default, and an indented `historical:` in some other
    section belongs to that section."""
    inside = False
    for line in text.replace("\r\n", "\n").split("\n"):
        if not line[:1].isspace() and line.strip():
            inside = line.strip() == "people:"
            continue
        if inside and re.match(r"\s+historical:\s*\S", line):
            return True
    return False


def queue_item(root: Path, today: str | None = None) -> dict:
    """Write, refresh or archive the one item that says the history is not
    converted yet.

    The core owns it because a friend may never run the conversion: a run that
    writes the item as free text adds another identical question every night,
    and a year later the queue is a wall of the same sentence. Here there is
    always exactly one, carrying today's numbers."""
    root = Path(root)
    date = today or core.utc_now()[:10]
    st = status(root)
    path = root / core.QUEUE_REL
    text = pl._safe_text(root, core.QUEUE_REL) or "# Clarifications\n\n## Open Items\n\n"
    lines = text.replace("\r\n", "\n").split("\n")
    start = next((i for i, line in enumerate(lines)
                  if line.startswith("### ") and f"— {PENDING_TYPE}:" in line), None)
    end = None
    if start is not None:
        close = next((k for k in range(start + 1, len(lines)) if lines[k].strip() == "---"), None)
        end = (close + 1) if close is not None else len(lines)

    if st.done:
        if start is None:
            return {"written": False, "archived": False}
        block = [line for line in lines[start:end] if line.strip() != "---"]
        del lines[start:end]
        while start < len(lines) and lines[start].strip() == "":
            del lines[start]
        pl._write_text(path, "\n".join(lines).rstrip("\n") + "\n")
        archive = pl._safe_text(root, core.ARCHIVE_REL) or "# Clarifications Archive\n\n## Resolved Items\n\n"
        block = block + ["**Applied:** yes", "**Resolution-action:** backfill-done",
                         "**Rationale:** история разобрана полностью", "", "---", ""]
        pl._write_text(root / core.ARCHIVE_REL, archive.rstrip("\n") + "\n\n" + "\n".join(block))
        return {"written": False, "archived": True}

    block = _pending_item(date, st)
    if start is not None:
        lines[start:end] = block
    else:
        at = next((i for i, line in enumerate(lines) if line.strip() == core.OPEN_ITEMS), None)
        if at is None:
            lines += ["", core.OPEN_ITEMS, ""]
            at = len(lines) - 2
        lines[at + 1:at + 1] = [""] + block
    pl._write_text(path, "\n".join(lines).rstrip("\n") + "\n")
    return {"written": True, "archived": False}


def run(root: Path, stage: str) -> dict:
    root = Path(root)
    if stage == "all":
        out = {"stages": [RUNS[name](root) for name in ALL_ORDER]}
        _record(root, "history_converted_at")
        return out
    return RUNS[stage](root)


def main(argv: list[str] | None = None) -> int:
    configure_std_streams()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("status", help="units per stage and whether the backfill is done")
    p.add_argument("--json", action="store_true")
    p.add_argument("--require-done", action="store_true")
    p.add_argument("--root", default=str(DEFAULT_ROOT))
    p = sub.add_parser("run", help="run one stage, or all of them in order")
    p.add_argument("--stage", required=True, choices=STAGES + ("all",))
    p.add_argument("--lock", required=True, choices=("lint",))
    p.add_argument("--root", default=str(DEFAULT_ROOT))
    p = sub.add_parser("set-historical", help="write the answer about how completely to go through the history")
    p.add_argument("--value", required=True, choices=pl.HISTORICAL_VALUES)
    p.add_argument("--lock", required=True, choices=("lint",))
    p.add_argument("--root", default=str(DEFAULT_ROOT))
    p = sub.add_parser("estimate", help="counts only: what the base holds and how many questions follow")
    p.add_argument("--json", action="store_true")
    p.add_argument("--root", default=str(DEFAULT_ROOT))
    p = sub.add_parser("queue-item", help="write, refresh or archive the one «not converted yet» item")
    p.add_argument("--lock", required=True, choices=("lint",))
    p.add_argument("--root", default=str(DEFAULT_ROOT))
    args = parser.parse_args(argv)
    root = Path(args.root)

    if args.command == "set-historical":
        if not (root / "_sources" / core.LOCK_FILES[args.lock]).exists():
            print(json.dumps({"error": "E_LOCK_NOT_HELD",
                              "message": f"_sources/{core.LOCK_FILES[args.lock]} is not held"}))
            return core.EXIT_LOCK
        print(json.dumps(set_historical(root, args.value), ensure_ascii=False))
        return 0

    if args.command == "estimate":
        data = estimate(root)
        if args.json:
            print(json.dumps(data, ensure_ascii=False))
        else:
            print(f"людей в реестре: {data['people_rows']}")
            print(f"кандидатов в буфере: {data['candidates']}")
            print(f"кандидатов в недельных архивах: {data['weekly_archived']}")
            print(f"неразобранных вопросов: {data['open_items']}, из них про людей: {data['open_people_items']}")
            print(data["forecast"])
        return 0

    if args.command == "queue-item":
        if not (root / "_sources" / core.LOCK_FILES[args.lock]).exists():
            print(json.dumps({"error": "E_LOCK_NOT_HELD",
                              "message": f"_sources/{core.LOCK_FILES[args.lock]} is not held"}))
            return core.EXIT_LOCK
        print(json.dumps(queue_item(root), ensure_ascii=False))
        return 0

    if args.command == "run":
        if not (root / "_sources" / core.LOCK_FILES[args.lock]).exists():
            print(json.dumps({"error": "E_LOCK_NOT_HELD",
                              "message": f"_sources/{core.LOCK_FILES[args.lock]} is not held"}))
            return core.EXIT_LOCK
        print(json.dumps(run(root, args.stage), ensure_ascii=False))
        return 0

    result = status(root)
    if args.json:
        print(json.dumps(result.as_json(), ensure_ascii=False))
    else:
        for name, counts in result.stages.items():
            print(f"{name}: {counts['undone']} of {counts['total']} left")
        print("done" if result.done else "not done")
    return 1 if args.require_done and not result.done else 0


if __name__ == "__main__":
    sys.exit(main())
